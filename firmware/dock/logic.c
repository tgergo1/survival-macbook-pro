#include "logic.h"

#define HAS(s, b) (((s) >> (b)) & 1u)
#define BITM(b) ((set_t)(1u << (b)))
#define LEN(a) (sizeof(a) / sizeof *(a))
#define NO_CAP 2000000000

static int32_t pm(int32_t x, int32_t per_mille) { return (int32_t)((int64_t)x * per_mille / 1000); }

typedef struct { set_t in, shed; int32_t budget, peak; bool battery; } load_t;     /* peak 0: no limit */

static int32_t watts(const load_t *l, uint8_t b) { return b == B_FANS && l->battery ? FANS_BATTERY_UW : LOAD_UW[b]; }

static int32_t sum(const load_t *l, set_t s) {
    int32_t t = 0;
    for (uint8_t b = 0; b < N_BOARDS; b++)
        if (HAS(s, b)) t += watts(l, b);
    return t;
}

static bool fits(const load_t *l, set_t s) {
    int32_t t = sum(l, s), big = 0;
    if (t > l->budget) return false;
    if (!l->peak) return true;
    for (uint8_t i = 0; i < LEN(SHED_ORDER); i++) {       /* the biggest start-up surge: a board and the companions that start with it */
        if (!HAS(s, SHED_ORDER[i])) continue;
        int32_t w = watts(l, SHED_ORDER[i]);
        for (uint8_t k = 0; k < LEN(COMPANION); k++)
            if (COMPANION[k][1] == SHED_ORDER[i] && HAS(s, COMPANION[k][0])) w += watts(l, COMPANION[k][0]);
        if (w > big) big = w;
    }
    return t + pm(t, RIPPLE_PM) + pm(big, SURGE_PM) <= l->peak;
}

static void drop(load_t *l, set_t s) { l->in &= (set_t)~s; l->shed |= s; }

static void orphans(load_t *l) {                          /* a board that is useless without its host goes with it */
    for (uint8_t i = 0; i < LEN(COMPANION); i++)
        if (HAS(l->in, COMPANION[i][0]) && !HAS(l->in, COMPANION[i][1])) drop(l, BITM(COMPANION[i][0]));
}

static void shed_to(load_t *l) {
    orphans(l);
    for (uint8_t i = 0; i < LEN(SHED_ORDER) && !fits(l, l->in); i++)
        if (HAS(l->in, SHED_ORDER[i])) { drop(l, BITM(SHED_ORDER[i])); orphans(l); }
    for (int8_t i = LEN(SHED_ORDER) - 1; i >= 0; i--) {   /* what still finds room comes back, last shed first */
        uint8_t b = SHED_ORDER[i];
        if (!HAS(l->shed, b)) continue;
        set_t group = BITM(b);
        for (uint8_t k = 0; k < LEN(COMPANION); k++)
            if (COMPANION[k][1] == b && HAS(l->shed, COMPANION[k][0])) group |= BITM(COMPANION[k][0]);
        if (fits(l, l->in | group)) { l->in |= group; l->shed &= (set_t)~group; }
    }
}

static void plan(int32_t charger_w, set_t want, const int32_t port_uw[2], int32_t cap_uw, set_t *on, contract_t *c) {
    load_t l = {.in = want | M_ALWAYS, .battery = charger_w == 0};
    c->mv = c->ma = 0;
    if (charger_w == 0) {
        int32_t all = port_uw[0] + port_uw[1];
        l.budget = pm(all - pm(all, HEADROOM_PM), EFF_BACK_PM);
        l.peak = pm(all, EFF_BACK_PM);
        shed_to(&l);
        *on = l.in;
        return;
    }
    int32_t limit = charger_w * (1000000 / 1000) * (1000 - HEADROOM_PM);
    l.budget = pm(limit - OVERHEAD_UW, EFF_5V_PM);
    shed_to(&l);
    *on = l.in;
    int32_t avail = limit - OVERHEAD_UW - (int32_t)((int64_t)sum(&l, l.in) * 1000 / EFF_5V_PM);
    int32_t most = cap_uw < MAC_MAX_UW ? cap_uw : MAC_MAX_UW;
    int32_t give = pm(avail, EFF_MAC_PM);
    if (give > most) give = most;
    for (uint8_t i = 0; i < LEN(MAC_V); i++) {            /* highest voltage first */
        int32_t v = MAC_V[i];
        if (v > 20 && (charger_w < 140 || most <= 100000000)) continue;
        int32_t steps = give < 0 ? 0 : give / (v * 50000), top = v >= 20 ? 100 : 60;      /* 50 mA each */
        if (steps > top) steps = top;
        if (steps >= 20) { c->mv = (uint16_t)(v * 1000); c->ma = (uint16_t)(steps * 50); return; }
    }
}

/* plan() is the expensive part, and its question rarely changes: remember the last answers. */
void dock_target(int32_t charger_w, set_t want, const int32_t port_uw[2], int32_t cap_uw, set_t *on, contract_t *c) {
    static struct { int32_t w, p0, p1, cap; set_t want, on; contract_t c; bool used; } memo[4];
    static uint8_t next;
    for (uint8_t i = 0; i < LEN(memo); i++)
        if (memo[i].used && memo[i].w == charger_w && memo[i].want == want && memo[i].p0 == port_uw[0] && memo[i].p1 == port_uw[1] && memo[i].cap == cap_uw) {
            *on = memo[i].on, *c = memo[i].c;
            return;
        }
    plan(charger_w, want, port_uw, cap_uw, on, c);
    memo[next].w = charger_w, memo[next].want = want, memo[next].p0 = port_uw[0], memo[next].p1 = port_uw[1], memo[next].cap = cap_uw;
    memo[next].on = *on, memo[next].c = *c, memo[next].used = true;
    next = (uint8_t)((next + 1) % LEN(memo));
}

static bool same(contract_t a, contract_t b) { return a.mv == b.mv && a.ma == b.ma; }
static int32_t power(contract_t c) { return (int32_t)c.mv * c.ma; }

void dock_init(dock_t *d) {
    *d = (dock_t){.charger_w = -1, .fan_pm = 200, .port_uw = {15000000, 15000000}};
}

void dock_step(dock_t *d, const input_t *in) {
    set_t want = in->want, goal;
    contract_t contract;
    if (in->silent) { want &= (set_t)~M_SILENCED; d->on &= (set_t)~M_SILENCED; }
    bool less = in->charger_w == 0 && in->port_uw[0] + in->port_uw[1] < d->port_uw[0] + d->port_uw[1];
    if (in->charger_w != d->charger_w || less) {          /* a vanished charger or port comes first, in this same tick */
        if (in->charger_w == 0 || (d->charger_w > 0 && in->charger_w < d->charger_w)) {
            dock_target(in->charger_w, want & (set_t)~(d->hot | d->cold), in->port_uw, NO_CAP, &goal, &contract);
            d->on &= goal;
            d->offer = (contract_t){0, 0};
        }
        d->charger_w = in->charger_w;
        d->settle = 40;                                   /* 200 ms before growing again */
    }
    d->port_uw[0] = in->port_uw[0], d->port_uw[1] = in->port_uw[1];
    /* heat: first comfort, then safety */
    if (in->plate_cc > T_TRIM) {
        if (d->trim < 2 && !d->trim_wait) { d->trim++; d->trim_wait = 24000; }
    } else if (in->plate_cc < T_TRIM_BACK) d->trim = 0, d->trim_wait = 0;
    if (d->trim_wait) d->trim_wait--;
    if (in->plate_cc > T_SHED) {
        for (uint8_t i = 0; i < LEN(HEAT_ORDER) && !d->wait; i++)
            if (HAS(d->on, HEAT_ORDER[i])) { d->hot |= BITM(HEAT_ORDER[i]); d->wait = 6000; }
    } else if (in->plate_cc < T_BACK) d->hot = 0;
    if (d->wait) d->wait--;
    for (uint8_t b = 0; b < N_BOARDS; b++)                /* cold: a board waits until the plate is warm enough for it */
        if (in->plate_cc < COLD_MIN[b]) d->cold |= BITM(b);
        else if (in->plate_cc >= COLD_MIN[b] + COLD_GAP) d->cold &= (set_t)~BITM(b);
    set_t off = d->hot | d->cold | (d->trim == 2 ? BITM(B_LTE) : 0);
    dock_target(in->charger_w, want & (set_t)~off, in->port_uw, d->trim ? TRIM_MAC_UW : NO_CAP, &goal, &contract);
    d->on &= goal;
    if (d->settle) d->settle--;
    else {
        set_t fresh = goal & (set_t)~d->on;
        if (fresh && !same(contract, d->offer) && power(contract) < power(d->offer)) d->offer = contract;     /* shrink the Mac's share first ... */
        else if (fresh && ((!in->accepted.mv && !contract.mv) || same(in->accepted, d->offer))) {
            for (uint8_t i = 0; i < N_BOARDS; i++)        /* ... then add one board at a time */
                if (HAS(fresh, START_ORDER[i])) { d->on |= BITM(START_ORDER[i]); break; }
            d->settle = 40;
        } else if (!fresh && !same(contract, d->offer)) d->offer = contract;
    }
    /* fans: PI on the plate temperature */
    int32_t e = in->plate_cc - T_FAN, top = in->charger_w ? 1000 : FAN_BATTERY_PM;
    d->integ += e * 5000 / 6;                             /* e/100 * 5 ms / 60 s, in 1e-9: 833.3 per 0.01 C */
    if (d->integ < 0) d->integ = 0;
    if (d->integ > 1000000000) d->integ = 1000000000;
    int32_t f = e * 8 / 10 + d->integ / 1000000;
    d->still = in->plate_cc < T_STILL || (d->still && in->plate_cc < T_AIR);
    d->fan_pm = (uint16_t)(d->still ? 0 : f > top ? top : f < 200 ? 200 : f);
    bool exposed = in->hackrf_exposed && (M_VICTIMS & d->on);
    d->tx_ok = exposed ? 0 : in->tx_requests & d->on;
    d->amplifier = HAS(d->on, B_HACKRF) && !d->tx_ok && !HAS(d->on, B_WI_FI_ADAPTER);
}
