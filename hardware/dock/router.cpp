// Grid router for the dock board: every net is routed again and again while places that two nets want get dearer (PathFinder), until no two nets meet.
// build_board.py writes the problem as text, compiles this file and reads the tracks and vias back. Lengths in mm.
//
// Input:  grid x0 y0 nx ny step | layers n | pairs apart split | class k width clearance via(0|1|2|3) [layermask] | net id name class kind(0 plain, 1 pair P, 2 pair N) mate owner viacost
//         poly owner layermask n x y ...      copper that is there: pads, vias, tracks (owner -1: nobody may come near)
//         hole x y r                          a drilled hole no via may stand near
//         target net comp layer n x y ...     copper of a net that a track may end on; equal comp = already joined; layer -1 = the ground planes, reached by any via,
//                                              -2 = the copper given as piece 1 of any net with the same owner
//         away owner layer n x y ...          comes after the targets: here the owner's plane does not count as reached
//         cost layer owner factor n x y ...   an area where tracks of others cost more (factor 0: forbidden); layer -1: vias of others
//         ban layermask n x y ...             no tracks here (vias too if the mask holds bit 7)
//         was name seg layer x y x y | was name via x y     an earlier solution to start from; what no longer fits is routed anew
// Output: seg net layer x y x y width | via net x y class | fail net
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <cstdint>
#include <deque>
#include <fstream>
#include <iostream>
#include <map>
#include <queue>
#include <random>
#include <sstream>
#include <string>
#include <vector>
using namespace std;

struct P { double x, y; };
typedef vector<P> Poly;
struct Class { double w, c; int via, on = ~0; };        // on: the layers it may use, a bit each
struct Target { int comp, layer; Poly p; };
struct Seg { int l, a, b; };
struct Net {
    string name; int cls, kind, mate, owner; double viacost;           // owner: the copper that is its own
    vector<Target> t; vector<vector<int>> cells;      // grid places on each target
    vector<Seg> path; vector<int> vias; vector<vector<int>> stamp; bool ok = true; P stuck{0, 0};
};

static double X0, Y0, S; static int NX, NY, NL, N;
static vector<Class> C; static vector<Net> net;
static const int VK = 4;                                // kinds of via
static const double VR[VK] = {0.2, 0.25, 0.2, 0.25}, VC[VK] = {0.12, 0.14, 0.14, 0.2}, MARGIN = 0.006;       // vias: radius and clearance of each kind
static double FAT, APART = 1, SPLIT = 2;                // pairs: how much dearer it is to leave the partner, and to go where the partner has no room beside
static int K, FATK;                                   // maps: one per class, one for a whole pair, one for each kind of via
static vector<vector<int16_t>> fixedOwner;                // [map*NL+layer][cell]: -1 free, net, -2 nobody. Via maps use layer 0
static vector<vector<uint8_t>> use_; static vector<vector<float>> hist, area; static vector<vector<int16_t>> areaOwner; static vector<uint8_t> viaBan; static vector<float> viaDear; static vector<int16_t> viaDearOwner;

// Parts of one plane net (twelve at most: ground and the supplies, and what join.py finds in pieces) do not stand in each other's way. shared[owner]: how many parts of it hold a place.
static vector<int> planeOf; static vector<vector<uint8_t>> shared[12]; static vector<uint8_t> nearVia[12], atVia[12];
static map<int, vector<uint8_t>> planeGoal;           // owner: all places where a part of the plane net has arrived
static inline int others(const Net& n, int id, int map, int c) { int p = planeOf[id]; (void)n; return use_[map][c] - (p >= 0 && shared[p][map][c] ? 1 : 0); }

static double inside(const Poly& p, double x, double y) {
    bool in = false; double d = 1e9;
    for (size_t i = 0, j = p.size() - 1; i < p.size(); j = i++) {
        double ax = p[j].x, ay = p[j].y, bx = p[i].x, by = p[i].y;
        if ((ay > y) != (by > y) && x < (bx - ax) * (y - ay) / (by - ay) + ax) in = !in;
        double dx = bx - ax, dy = by - ay, L = dx * dx + dy * dy, t = L > 0 ? max(0., min(1., ((x - ax) * dx + (y - ay) * dy) / L)) : 0;
        d = min(d, hypot(x - ax - t * dx, y - ay - t * dy));
    }
    return in ? -d : d;
}
template <class F> static void around(const Poly& p, double r, F f) {
    double x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9;
    for (auto& q : p) x0 = min(x0, q.x), x1 = max(x1, q.x), y0 = min(y0, q.y), y1 = max(y1, q.y);
    int i0 = max(0, (int)floor((x0 - r - X0) / S)), i1 = min(NX - 1, (int)ceil((x1 + r - X0) / S)), j0 = max(0, (int)floor((y0 - r - Y0) / S)), j1 = min(NY - 1, (int)ceil((y1 + r - Y0) / S));
    for (int j = j0; j <= j1; j++) for (int i = i0; i <= i1; i++) if (inside(p, X0 + i * S, Y0 + j * S) < r) f(j * NX + i);
}
static void own(vector<int16_t>& m, int c, int o) { if (m[c] == -1) m[c] = o < 0 ? -2 : o; else if (m[c] != o) m[c] = -2; }
static double halfOf(int k) { return k == FATK ? FAT / 2 : C[k].w / 2; }
static double clearOf(int k) { return k == FATK ? 0.12 : C[k].c; }

static vector<pair<int, int>> discCache[64]; static double discR[64]; static int discs = 0;
static const vector<pair<int, int>>& disc(double r) {
    for (int i = 0; i < discs; i++) if (fabs(discR[i] - r) < 1e-9) return discCache[i];
    int m = ceil(r / S); auto& v = discCache[discs]; discR[discs++] = r;
    for (int j = -m; j <= m; j++) for (int i = -m; i <= m; i++) if (hypot(i, j) * S < r - 1e-9) v.push_back({i, j});
    return v;
}
static vector<int> seen; static int epoch = 0;
static void stampAt(double r, int c, vector<int>& out) {
    int x = c % NX, y = c / NX;
    for (auto& d : disc(r)) { int i = x + d.first, j = y + d.second; if (i < 0 || j < 0 || i >= NX || j >= NY) continue; int q = j * NX + i; if (seen[q] != epoch) seen[q] = epoch, out.push_back(q); }
}
// the same along a straight piece: after the first disc only the rim that comes new with every step
static const vector<pair<int, int>>& rim(double r, int dx, int dy) {
    static map<array<int, 3>, vector<pair<int, int>>> cache; array<int, 3> key{(int)lround(r * 1e6), dx, dy}; auto it = cache.find(key); if (it != cache.end()) return it->second;
    vector<pair<int, int>> v; for (auto& d : disc(r)) if (hypot(d.first + dx, d.second + dy) * S >= r - 1e-9) v.push_back(d);
    return cache[key] = v;
}
static void stampSeg(double r, const Seg& s, vector<int>& out) {
    stampAt(r, s.a, out);
    int x = s.a % NX, y = s.a / NX, X = s.b % NX, Y = s.b / NX, dx = (X > x) - (X < x), dy = (Y > y) - (Y < y), n = max(abs(X - x), abs(Y - y));
    if (!n) return;
    auto& v = rim(r, dx, dy);
    for (int k = 1; k <= n; k++) { x += dx, y += dy; for (auto& d : v) { int i = x + d.first, j = y + d.second; if (i < 0 || j < 0 || i >= NX || j >= NY) continue; int q = j * NX + i; if (seen[q] != epoch) seen[q] = epoch, out.push_back(q); } }
}
static vector<int> cellsOf(const Seg& s) {
    int x = s.a % NX, y = s.a / NX, X = s.b % NX, Y = s.b / NX, n = max(abs(X - x), abs(Y - y)); vector<int> v;
    for (int i = 0; i <= n; i++) v.push_back((y + (n ? (Y - y) * i / n : 0)) * NX + x + (n ? (X - x) * i / n : 0));
    return v;
}
static void put(Net& n, int sign) {
    if (sign > 0) {
        n.stamp.assign((K + 1) * NL + VK, {});
        double cn = C[n.cls].c, hw = C[n.cls].w / 2, vr = VR[C[n.cls].via];
        for (int k = 0; k <= K; k++) for (int l = 0; l < NL; l++) {
            epoch++; auto& out = n.stamp[k * NL + l]; double r = halfOf(k) + max(cn, clearOf(k)) + MARGIN;
            for (auto& s : n.path) if (s.l == l) stampSeg(r + hw, s, out);
            for (int c : n.vias) stampAt(r + vr, c, out);
        }
        for (int v = 0; v < VK; v++) {
            epoch++; auto& out = n.stamp[(K + 1) * NL + v]; double r = VR[v] + max(cn, VC[v]) + MARGIN;
            for (auto& s : n.path) stampSeg(r + hw, s, out);
            for (int c : n.vias) stampAt(r + vr, c, out);
        }
    }
    int p = planeOf[&n - net.data()];
    if (p < 0) for (size_t m = 0; m < n.stamp.size(); m++) for (int c : n.stamp[m]) use_[m][c] += sign;
    else {
        for (size_t m = 0; m < n.stamp.size(); m++) for (int c : n.stamp[m]) { auto& s = shared[p][m][c]; if (sign > 0 ? s++ == 0 : --s == 0) use_[m][c] += sign; }
        for (int v : n.vias) { atVia[p][v] += sign; for (auto& d : disc(0.52)) { int i = v % NX + d.first, j = v / NX + d.second; if (i >= 0 && j >= 0 && i < NX && j < NY) nearVia[p][j * NX + i] += sign; } }
    }
    if (sign < 0) n.stamp.clear();
}

static vector<float> best; static vector<int> from, mark, goal, goalMark, hug; static int run = 0, hugRun = 0;
static const double RT2 = sqrt(2.0);

// one net: grow from its first piece until every piece is joined
static bool routeWithin(int id, double press, bool hugging, double reach) {
    Net& n = net[id]; n.path.clear(), n.vias.clear(); n.ok = true;
    int G = NL * N, comps = 0; for (auto& t : n.t) comps = max(comps, t.comp + 1);
    if (comps < 2) return true;
    int vc = C[n.cls].via, vm = (K + 1) * NL + vc;
    bool plane = false, ground = false; int start = 0;
    for (auto& t : n.t) if (t.layer < 0) plane = true, ground = t.layer == -1, start = t.comp;
    const vector<uint8_t>* arrived = plane ? &planeGoal[n.owner] : nullptr;
    vector<int> size(comps, 0); for (size_t i = 0; i < n.t.size(); i++) size[n.t[i].comp] += n.cells[i].size();
    if (!plane) { for (int i = 1; i < comps; i++) if (size[i] > size[start]) start = i; }
    vector<vector<int>> compCells(comps);
    for (size_t i = 0; i < n.t.size(); i++) for (int c : n.cells[i]) if (n.t[i].layer >= 0) compCells[n.t[i].comp].push_back(n.t[i].layer * N + c);
    // search from every piece still open towards all others; the piece that holds the planes never searches, so the frontier starts small
    vector<int> order; for (int i = 0; i < comps; i++) if (i != start && !compCells[i].empty()) order.push_back(i);
    typedef array<double, 4> Box;
    auto box = [&](int i) { Box b{1e9, 1e9, -1e9, -1e9}; for (int c : compCells[i]) { double x = c % N % NX, y = c % N / NX; b = {min(b[0], x), min(b[1], y), max(b[2], x), max(b[3], y)}; } return b; };
    vector<Box> bx(comps); for (int i = 0; i < comps; i++) bx[i] = box(i);
    auto gap = [&](int a, int b) { return max(0., max(bx[a][0] - bx[b][2], bx[b][0] - bx[a][2])) + max(0., max(bx[a][1] - bx[b][3], bx[b][1] - bx[a][3])); };
    double low = hugging ? 0.35 : 1.0; bool all = true;
    // nobody goes further than this round his own pads: that keeps the search short where the best way is a clash
    int wx0 = 1 << 30, wy0 = wx0, wx1 = -1, wy1 = -1, far_ = lround(reach / S);
    for (int i = 0; i < comps; i++) for (int c : compCells[i]) { int x = c % N % NX, y = c % N / NX; wx0 = min(wx0, x - far_), wx1 = max(wx1, x + far_), wy0 = min(wy0, y - far_), wy1 = max(wy1, y + far_); }
    while (!order.empty()) {
        // nearest open piece first
        int bi = 0; double bg = 1e18;
        for (size_t o = 0; o < order.size(); o++) { double g = plane ? 0 : 1e17; for (int i = 0; i < comps; i++) if (i != order[o] && !compCells[i].empty()) g = min(g, gap(order[o], i)); if (g < bg) bg = g, bi = o; }
        int cur = order[bi]; order.erase(order.begin() + bi);
        run++;
        Box gb{1e9, 1e9, -1e9, -1e9};
        for (int i = 0; i < comps; i++) if (i != cur && !compCells[i].empty()) { for (int c : compCells[i]) goalMark[c] = run, goal[c] = i; gb = {min(gb[0], bx[i][0]), min(gb[1], bx[i][1]), max(gb[2], bx[i][2]), max(gb[3], bx[i][3])}; }
        auto H = [&](int c) -> double {
            if (plane) return 0;
            double x = c % N % NX, y = c % N / NX, dx = max(0., max(gb[0] - x, x - gb[2])), dy = max(0., max(gb[1] - y, y - gb[3]));
            return 1.2 * low * (max(dx, dy) + (RT2 - 1) * min(dx, dy));
        };
        typedef pair<float, int> Q; priority_queue<Q, vector<Q>, greater<Q>> pq;
        for (int c : compCells[cur]) { best[c] = 0, from[c] = -1, mark[c] = run; pq.push({(float)H(c), c}); }
        int end = -1; bool viaEnd = false;
        while (!pq.empty()) {
            auto [f, c] = pq.top(); pq.pop();
            if (mark[c] == -run) continue;
            if (c >= G) { end = from[c]; viaEnd = true; break; }
            float g = best[c]; mark[c] = -run;
            if (goalMark[c] == run || (plane && (*arrived)[c])) { end = c; break; }
            int l = c / N, q = c % N, x = q % NX, y = q / NX, base = n.cls * NL + l, fat = FATK * NL + l;
            if (C[n.cls].on >> l & 1) for (int d = 0; d < 8; d++) {
                static const int DX[8] = {1, -1, 0, 0, 1, 1, -1, -1}, DY[8] = {0, 0, 1, -1, 1, -1, 1, -1};
                int i = x + DX[d], j = y + DY[d]; if (i < 0 || j < 0 || i >= NX || j >= NY || i < wx0 || i > wx1 || j < wy0 || j > wy1) continue;
                int r = j * NX + i, e = l * N + r; if (mark[e] == -run) continue;
                int o = fixedOwner[base][r]; if (o != -1 && o != n.owner) continue;
                float ar = area[l][r]; if (ar != 1 && areaOwner[l][r] == n.owner) ar = 1; if (ar == 0) continue;
                double w = ar * (1 + hist[l][r]) * (1 + press * others(n, id, base, r));
                if (n.kind == 1) { int fo = fixedOwner[fat][r]; if ((fo != -1 && fo != n.owner && fo != n.mate) || others(n, id, fat, r)) w *= SPLIT; }
                if (hugging) w = hug[e] == hugRun ? w * 0.35 : w * APART;
                float ng = g + w * (d < 4 ? 1 : RT2);
                // a small price for turning
                if (from[c] >= 0 && from[c] / N == l) { int pq_ = from[c] % N; if (x - pq_ % NX != DX[d] || y - pq_ / NX != DY[d]) ng += 0.15; }
                if (mark[e] != run || ng < best[e] - 1e-5) best[e] = ng, from[e] = c, mark[e] = run, pq.push({(float)(ng + H(e)), e});
            }
            int vo = fixedOwner[(K + 1) * NL + vc][q];
            if ((vo == -1 || vo == n.owner) && !viaBan[q]) {
                bool ok = true, same = false; int pl = planeOf[id];
                if (pl >= 0 && nearVia[pl][q]) { if (atVia[pl][q]) same = true; else ok = false; }
                for (int v : n.vias) { double dd = hypot(v % NX - x, v / NX - y) * S; if (dd < 1e-9) same = true; else if (dd < 0.52) ok = false; }
                if (from[c] >= 0 && from[c] % N == q) ok = false;
                if (ok) {
                    double w = (same ? 0 : n.viacost / S * (viaDearOwner[q] == n.owner ? 1 : viaDear[q])) * (1 + press * others(n, id, vm, q)) + 5 * hist[NL][q] + 0.01 + press * others(n, id, vm, q) * 8;
                    for (int k = 0; k < NL; k++) {
                        int e = k * N + q; if (k == l || !(C[n.cls].on >> k & 1) || mark[e] == -run) continue;
                        float ng = g + w; if (mark[e] != run || ng < best[e] - 1e-5) best[e] = ng, from[e] = c, mark[e] = run, pq.push({(float)(ng + H(e)), e});
                    }
                    if (ground) { int e = G + q; float ng = g + w; if (mark[e] != run || ng < best[e]) best[e] = ng, from[e] = c, mark[e] = run, pq.push({ng, e}); }
                }
            }
        }
        if (end < 0) { if (all) { int c = compCells[cur][0]; n.stuck = {X0 + c % N % NX * S, Y0 + c % N / NX * S}; } all = false; continue; }
        int hit = viaEnd || goalMark[end] != run ? start : goal[end]; vector<int> way{end}, drilled;
        if (viaEnd) drilled.push_back(end % N);
        for (int c = end; from[c] >= 0; c = from[c]) {
            int p = from[c]; way.push_back(p);
            if (p / N != c / N) drilled.push_back(c % N); else n.path.push_back({c / N, c % N, p % N});
        }
        for (int v : drilled) { if (find(n.vias.begin(), n.vias.end(), v) == n.vias.end()) n.vias.push_back(v); for (int k = 0; k < NL; k++) way.push_back(k * N + v); }
        auto& h = compCells[hit]; h.insert(h.end(), way.begin(), way.end()), h.insert(h.end(), compCells[cur].begin(), compCells[cur].end());
        compCells[cur].clear(); bx[hit] = box(hit);
    }
    // straight runs into long segments
    vector<Seg> out;
    for (auto& s : n.path) {
        if (!out.empty() && out.back().l == s.l && out.back().b == s.a) {
            auto& o = out.back(); int ux = (s.b % NX) - (s.a % NX), uy = s.b / NX - s.a / NX, vx = o.b % NX - o.a % NX, vy = o.b / NX - o.a / NX, m = max(abs(vx), abs(vy));
            if (vx == ux * m && vy == uy * m) { o.b = s.b; continue; }
        }
        out.push_back(s);
    }
    n.path = out; n.ok = all; return all;
}
static bool route(int id, double press, bool hugging) { return routeWithin(id, press, hugging, 8) || routeWithin(id, press, hugging, 200); }
static void makeHug(const Net& n) {
    hugRun++;
    for (auto& s : n.path) for (int c : cellsOf(s)) for (auto& d : disc(0.351)) if (hypot(d.first, d.second) * S > 0.27) { int i = c % NX + d.first, j = c / NX + d.second; if (i >= 0 && j >= 0 && i < NX && j < NY) hug[s.l * N + j * NX + i] = hugRun; }
}
static int clashes(const Net& n) {
    int k = 0, id = &n - net.data(), own_ = planeOf[id] >= 0 ? 0 : 1;
    for (auto& s : n.path) for (int c : cellsOf(s)) if (others(n, id, n.cls * NL + s.l, c) > own_) k++;
    for (int c : n.vias) if (others(n, id, (K + 1) * NL + C[n.cls].via, c) > own_) k += 3;
    return k;
}

static map<int, vector<int>> wasVias;                   // owner: where the earlier solution has its vias
// Does what an earlier solution gave this net still join all its pieces, on places where it may be?
static bool stands(int id) {
    Net& n = net[id]; map<int, int> up; int G = NL * N, comps = 0; for (auto& t : n.t) comps = max(comps, t.comp + 1);
    if (comps < 2) return true;
    auto top = [&](int a) { while (up.count(a) && up[a] != a) a = up[a]; up.emplace(a, a); return a; };
    auto join = [&](int a, int b) { a = top(a), b = top(b); up[a] = b; };       // cells, and pieces as G + number
    for (auto& s : n.path) { int last = -1; for (int c : cellsOf(s)) {
        int o = fixedOwner[n.cls * NL + s.l][c]; if ((o != -1 && o != n.owner) || (area[s.l][c] == 0 && areaOwner[s.l][c] != n.owner)) return false;
        if (last >= 0) join(last, s.l * N + c);
        last = s.l * N + c;
    } }
    for (int v : n.vias) {
        int o = fixedOwner[(K + 1) * NL + C[n.cls].via][v]; if ((o != -1 && o != n.owner) || viaBan[v] || (viaDear[v] >= 1000 && viaDearOwner[v] != n.owner)) return false;
        for (int k = 1; k < NL; k++) join(v, k * N + v);
    }
    if (n.owner != id && planeGoal[n.owner].empty()) planeGoal[n.owner].assign(NL * N, 0);
    vector<int> cells; for (auto& u : up) cells.push_back(u.first);
    for (size_t i = 0; i < n.t.size(); i++) {
        auto& t = n.t[i];
        if (t.layer >= 0) { for (int c : n.cells[i]) { int e = t.layer * N + c; join(e, G + t.comp); if (n.owner != id && planeGoal[n.owner][e]) join(e, G + 1); } continue; }
        if (t.layer == -1) {
            for (int v : n.vias) join(v, G + t.comp);
            for (int c : cells) if (auto& w = wasVias[n.owner]; find(w.begin(), w.end(), c % N) != w.end()) join(c, G + t.comp);      // ends on another part's via
        }
        for (int c : cells) if (planeGoal[n.owner][c]) join(c, G + t.comp);
    }
    for (int i = 1; i < comps; i++) if (top(G + i) != top(G)) return false;
    return true;
}

// what stands now, as text; nets that still meet another one are listed with the place
static void dump(const string& file) {
    FILE* f = fopen(file.c_str(), "w");
    for (size_t i = 0; i < net.size(); i++) {
        Net& n = net[i];
        for (auto& s : n.path) fprintf(f, "seg %zu %d %.3f %.3f %.3f %.3f %.3f\n", i, s.l, X0 + s.a % NX * S, Y0 + s.a / NX * S, X0 + s.b % NX * S, Y0 + s.b / NX * S, C[n.cls].w);
        for (int c : n.vias) fprintf(f, "via %zu %.3f %.3f %d\n", i, X0 + c % NX * S, Y0 + c / NX * S, C[n.cls].via);
        if (!n.ok) fprintf(f, "fail %zu\n", i);
        if (clashes(n)) { fprintf(f, "clash %zu", i); for (size_t m = 0; m < net.size(); m++) if (m != i && net[m].owner != n.owner) { bool h = false; for (auto& s : n.path) { if (h) break; auto& st = net[m].stamp[n.cls * NL + s.l]; vector<int> v = cellsOf(s); for (int c : v) if (use_[n.cls * NL + s.l][c] > 1 && find(st.begin(), st.end(), c) != st.end()) { h = true; fprintf(f, " %zu@%.1f,%.1f,%d", m, X0 + c % NX * S, Y0 + c / NX * S, s.l); break; } } } fprintf(f, "\n"); }
    }
    fclose(f);
}

// Second stage. Nets that meet are taken off; then one at a time is put back, and whatever stands in its best way comes off and waits its turn.
// The copper on the board is always clean, only the queue has to run empty.
static void settle(const string& out, vector<int> todo, int tries, double learn, double price, mt19937& dice) {
    auto off = [&](int id) { put(net[id], -1), net[id].path.clear(), net[id].vias.clear(), net[id].ok = false; if (net[id].kind == 1) { Net& m = net[net[id].mate]; put(m, -1), m.path.clear(), m.vias.clear(), m.ok = false; } };
    auto lead = [&](int id) { return net[id].kind == 2 ? net[id].mate : id; };
    vector<int> comesOff(net.size(), 0); deque<int> queue;
    while (true) {                            // the net with the most clashes goes first
        int w = -1, k = 0;
        for (int id : todo) if (net[id].kind != 2) { int c = clashes(net[id]) + (net[id].kind == 1 ? clashes(net[net[id].mate]) : 0); if (c > k) k = c, w = id; }
        if (w < 0) break;
        off(w); queue.push_back(w);
    }
    for (int id : todo) if (net[id].kind != 2 && !net[id].ok && find(queue.begin(), queue.end(), id) == queue.end()) off(id), queue.push_back(id);
    size_t least = 1 << 30; vector<int> hot(N, 0); int heat = 0;
    struct Kept { bool ok; vector<Seg> path; vector<int> vias; }; vector<Kept> kept; deque<int> keptQueue; int since = 0;
    for (int t = 0; t < tries && !queue.empty(); t++) {
        if (t - since > 1500 && !kept.empty()) {      // lost its way: back to the best so far, but with the dearer places it has learnt
            for (size_t i = 0; i < net.size(); i++) put(net[i], -1);
            for (size_t i = 0; i < net.size(); i++) net[i].ok = kept[i].ok, net[i].path = kept[i].path, net[i].vias = kept[i].vias, put(net[i], 1);
            queue = keptQueue, since = t;
        }
        if (queue.size() <= least) {
            kept.clear(); for (auto& n : net) kept.push_back({n.ok, n.path, n.vias});
            keptQueue = queue, since = t;
        }
        if (queue.size() < least) { least = queue.size(), dump(out); cerr << "try " << t << " waiting " << least << ":"; for (int q : queue) cerr << " " << net[q].name; cerr << "\n"; }
        if (t % 200 == 199) cerr << "try " << t + 1 << " waiting " << queue.size() << " least " << least << "\n";
        int pick = dice() % min<size_t>(3, queue.size()), id = queue[pick]; queue.erase(queue.begin() + pick);
        Net& n = net[id];
        route(id, price, false); put(n, 1);
        if (n.kind == 1) { makeHug(n); route(n.mate, price, true); put(net[n.mate], 1); }
        vector<int> away;
        for (int me : {id, n.kind == 1 ? n.mate : -1}) if (me >= 0) for (size_t map = 0; map < net[me].stamp.size(); map++) {
            // the places of this net's track or vias that the map speaks of
            Net& a = net[me]; vector<int> cells; int layer = -1, own_ = planeOf[me] >= 0 ? 0 : 1;
            if (map < (size_t)(K + 1) * NL) { if ((int)map / NL != a.cls) continue; layer = map % NL; for (auto& s : a.path) if (s.l == layer) for (int c : cellsOf(s)) if (others(a, me, map, c) > own_) cells.push_back(c); }
            else { if ((int)map - (K + 1) * NL != C[a.cls].via) continue; for (int c : a.vias) if (others(a, me, map, c) > own_) cells.push_back(c); }
            if (cells.empty()) continue;
            heat++; for (int c : cells) hot[c] = heat, hist[layer < 0 ? NL : layer][c] += learn;
            for (size_t m = 0; m < net.size(); m++) if ((int)m != me && net[m].owner != net[me].owner && !net[m].stamp.empty() && find(away.begin(), away.end(), lead(m)) == away.end())
                for (int c : net[m].stamp[map]) if (hot[c] == heat) { away.push_back(lead(m)); break; }
        }
        for (int m : away) if (m != id) off(m), comesOff[m]++, queue.push_back(m);
        if (find(away.begin(), away.end(), id) != away.end() || !n.ok || (n.kind == 1 && !net[n.mate].ok)) off(id), queue.push_back(id);       // a pair that crosses itself
    }
    if (queue.empty()) {                      // all prices back to nothing, and everyone once more on the straightest free way
        for (auto& h : hist) fill(h.begin(), h.end(), 0);
        for (int round = 0; round < 3; round++) for (int id : todo) if (net[id].kind != 2) {
            Net& n = net[id]; Net* m = n.kind == 1 ? &net[n.mate] : nullptr; Net old = n, oldMate = m ? *m : n;
            put(n, -1); if (m) put(*m, -1);
            route(id, 1000, false); put(n, 1); if (m) { makeHug(n), route(n.mate, 1000, true), put(*m, 1); }
            if (!n.ok || clashes(n) || (m && (!m->ok || clashes(*m)))) { put(n, -1); if (m) put(*m, -1); n = old; n.stamp.clear(), put(n, 1); if (m) *m = oldMate, m->stamp.clear(), put(*m, 1); }
        }
    }
    if (queue.empty() || queue.size() < least) dump(out);
    cerr << "still waiting: " << queue.size(); for (int q : queue) cerr << " " << net[q].name; cerr << "\n";
}

// router task result rounds tries [highest price of a shared place, how fast its price grows, seed]
int main(int argc, char** argv) {
    ifstream in(argv[1]); string line, w, out = argv[2]; int rounds = atoi(argv[3]), tries = atoi(argv[4]), least = 1 << 30; vector<string> rest, was;
    double cap = argc > 5 ? atof(argv[5]) : 20, learn = argc > 6 ? atof(argv[6]) : 2, price2 = argc > 7 ? atof(argv[7]) : 10, learn2 = argc > 8 ? atof(argv[8]) : 0.5; mt19937 dice(argc > 9 ? atoi(argv[9]) : 1);
    auto poly = [](istringstream& s) { int n; s >> n; Poly p(n); for (auto& q : p) s >> q.x >> q.y; return p; };
    while (getline(in, line)) {
        istringstream s(line); s >> w;
        if (w == "grid") { s >> X0 >> Y0 >> NX >> NY >> S; N = NX * NY; }
        else if (w == "layers") s >> NL;
        else if (w == "pairs") s >> APART >> SPLIT;
        else if (w == "class") { int k; Class c; s >> k >> c.w >> c.c >> c.via; if (int m; s >> m) c.on = m; C.push_back(c); }
        else if (w == "net") { int id; Net n; s >> id >> n.name >> n.cls >> n.kind >> n.mate >> n.owner >> n.viacost; net.push_back(n); }
        else if (w == "was") was.push_back(line);
        else rest.push_back(line);
    }
    K = C.size(); FATK = K; FAT = 0.45;
    // maps 0..K-1 classes, K the fat pair, then the via maps
    fixedOwner.assign((K + 1) * NL + VK, vector<int16_t>(N, -1)); use_.assign((K + 1) * NL + VK, vector<uint8_t>(N, 0));
    hist.assign(NL + 1, vector<float>(N, 0)); area.assign(NL, vector<float>(N, 1)); areaOwner.assign(NL, vector<int16_t>(N, -1)); viaBan.assign(N, 0), viaDear.assign(N, 1), viaDearOwner.assign(N, -1);
    seen.assign(N, 0); best.assign(NL * N + N, 0); from.assign(NL * N + N, -1); mark.assign(NL * N + N, 0); goal.assign(NL * N, 0); goalMark.assign(NL * N, 0); hug.assign(NL * N, 0);
    for (auto& r : rest) {
        istringstream s(r); s >> w;
        if (w == "poly") {
            int o, mask; double extra; s >> o >> mask >> extra; Poly p = poly(s); double cn = max(extra, o >= 0 ? C[net[o].cls].c : 0.12);
            for (int k = 0; k <= K; k++) { double r = halfOf(k) + max(cn, clearOf(k)) + MARGIN; around(p, r, [&](int c) { for (int l = 0; l < NL; l++) if (mask >> l & 1) own(fixedOwner[k * NL + l], c, o); }); }
            for (int v = 0; v < VK; v++) around(p, VR[v] + max(cn, VC[v]) + MARGIN, [&](int c) { own(fixedOwner[(K + 1) * NL + v], c, o); });
        } else if (w == "novia") { double g; s >> g; Poly p = poly(s); around(p, g, [&](int c) { viaBan[c] = 1; }); }
        else if (w == "cost") { int l, o; float f; s >> l >> o >> f; Poly p = poly(s); around(p, 0.0, [&](int c) { if (l < 0) viaDear[c] = f, viaDearOwner[c] = o; else area[l][c] = f, areaOwner[l][c] = o; }); }
        else if (w == "target") { int n; Target t; s >> n >> t.comp >> t.layer; t.p = poly(s); vector<int> v; if (t.layer >= 0) { around(t.p, -0.02, [&](int c) { v.push_back(c); }); if (v.empty()) around(t.p, 0.01, [&](int c) { v.push_back(c); }); } 
            if (net[n].owner != n) { auto& g = planeGoal[net[n].owner]; if (g.empty()) g.assign(NL * N, 0); if (t.comp == 1) { for (int c : v) g[t.layer * N + c] = 1; if (t.layer >= 0) continue; } }
            net[n].t.push_back(t); net[n].cells.push_back(v); }
        else if (w == "away") { int o, l; s >> o >> l; auto& g = planeGoal[o]; if (!g.empty()) around(poly(s), 0.0, [&](int c) { g[l * N + c] = 0; }); }
    }
    // a track may only start or end where it keeps its distance to the neighbours
    for (size_t i = 0; i < net.size(); i++) for (size_t j = 0; j < net[i].t.size(); j++) {
        auto& v = net[i].cells[j]; int l = net[i].t[j].layer; if (l < 0) continue;
        vector<int> u; for (int c : v) { int o = fixedOwner[net[i].cls * NL + l][c]; if (o == -1 || o == net[i].owner) u.push_back(c); }
        if (u.empty() && !v.empty()) fprintf(stderr, "tight: a pad of %s at %.2f %.2f\n", net[i].name.c_str(), net[i].t[j].p[0].x, net[i].t[j].p[0].y); else v = u;
    }
    vector<int> planes; planeOf.assign(net.size(), -1);
    for (size_t i = 0; i < net.size(); i++) if (net[i].owner != (int)i) {
        auto it = find(planes.begin(), planes.end(), net[i].owner); planeOf[i] = it - planes.begin();
        if (it == planes.end()) { int p = planes.size(); planes.push_back(net[i].owner), shared[p].assign(use_.size(), vector<uint8_t>(N, 0)), nearVia[p].assign(N, 0), atVia[p].assign(N, 0); }
    }
    vector<int> todo; for (size_t i = 0; i < net.size(); i++) todo.push_back(i);
    auto span = [&](const Net& n) { double x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9; for (auto& t : n.t) if (t.layer >= 0) for (auto& q : t.p) x0 = min(x0, q.x), x1 = max(x1, q.x), y0 = min(y0, q.y), y1 = max(y1, q.y); return x1 - x0 + y1 - y0; };
    stable_sort(todo.begin(), todo.end(), [&](int a, int b) { int ka = net[a].kind ? 0 : 1, kb = net[b].kind ? 0 : 1; if (ka != kb) return ka < kb; if (!ka) { int pa = net[a].kind == 1 ? a : net[a].mate, pb = net[b].kind == 1 ? b : net[b].mate; if (pa != pb) return pa < pb; return net[a].kind < net[b].kind; } return span(net[a]) < span(net[b]); });
    double press = 0.3; int bad = 0;
    if (!was.empty()) {
        map<string, int> number; for (size_t i = 0; i < net.size(); i++) number[net[i].name] = i;
        auto cell = [&](double x, double y) { return (int)lround((y - Y0) / S) * NX + (int)lround((x - X0) / S); };
        for (auto& l : was) {
            istringstream s(l); string name, what; double x, y, u, v; int k; s >> name >> name >> what; auto it = number.find(name); if (it == number.end()) continue;
            if (what == "seg") s >> k >> x >> y >> u >> v, net[it->second].path.push_back({k, cell(x, y), cell(u, v)}); else s >> x >> y, net[it->second].vias.push_back(cell(x, y));
        }
        for (auto& n : net) if (n.owner != &n - net.data()) wasVias[n.owner].insert(wasVias[n.owner].end(), n.vias.begin(), n.vias.end());
        for (int id : todo) { Net& n = net[id]; if (!stands(id) || (n.kind && !stands(n.mate))) n.ok = false; }
        for (int id : todo) { Net& n = net[id]; if (!n.ok) n.path.clear(), n.vias.clear(); put(n, 1); }
        if (!rounds) { settle(out, todo, tries, learn2, price2, dice); return 0; }
        press = max(1.0, cap * .2);               // everybody bargains again, but from where they stand
    }
    for (int it = was.empty() ? 0 : 2; it < rounds; it++) {
        int moved = 0;
        for (int id : todo) {
            Net& n = net[id];
            if (n.kind == 2) continue;      // goes with its mate
            bool again = it < 2 || !n.ok || clashes(n) || (n.kind == 1 && clashes(net[n.mate]));
            if (!again) continue;
            moved++;
            if (it) { put(n, -1); if (n.kind == 1) put(net[n.mate], -1); }
            route(id, press, false); put(n, 1);
            if (n.kind == 1) { makeHug(n); route(n.mate, press, true); put(net[n.mate], 1); }
        }
        bad = 0; int fails = 0, cells = 0;
        for (auto& n : net) {
            int k = clashes(n); if (k) bad++, cells += k; if (!n.ok) fails++;
            if (k) { for (auto& s : n.path) for (int c : cellsOf(s)) if (use_[n.cls * NL + s.l][c] > 1) hist[s.l][c] += learn; for (int c : n.vias) if (use_[(K + 1) * NL + C[n.cls].via][c] > 1) hist[NL][c] += learn; }
        }
        cerr << "round " << it << " routed " << moved << " clashing " << bad << " places " << cells << " unreachable " << fails << "\n";
        if (it == 0) for (auto& n : net) if (!n.ok) cerr << "cannot reach " << n.name << " from " << n.stuck.x << " " << n.stuck.y << "\n";
        if (bad < least) least = bad, dump(out);         // the best so far
        if (!bad && it >= 2) break;
        press = min(press * 1.35, cap);
        if (it > 8) shuffle(todo.begin(), todo.end(), dice);      // no net is always the first to choose
    }
    if (bad) {
        // where it was tight: how much the tracks fought for each square of 3 mm
        std::map<pair<int, int>, double> hot; for (auto& h : hist) for (int c = 0; c < N; c++) if (h[c] > 0) hot[{int(c % NX * S / 3), int(c / NX * S / 3)}] += h[c];
        vector<pair<double, pair<int, int>>> list; for (auto& h : hot) list.push_back({-h.second, h.first}); sort(list.begin(), list.end());
        for (size_t i = 0; i < min<size_t>(list.size(), 12); i++) cerr << "tight around " << X0 + list[i].second.first * 3 + 1.5 << " " << Y0 + list[i].second.second * 3 + 1.5 << ": " << -list[i].first << "\n";
    }
    settle(out, todo, tries, learn2, price2, dice);          // also when all is well: at its end everyone goes once more on the straightest way
    return 0;
}
