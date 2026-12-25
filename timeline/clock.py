"""One clock for every radio.

Each program stamps its reports with its own clock, or not at all, and the reports then wait in pipes and
USB buffers. Three facts sort that out:

1. The collector notes when each report arrived on a clock that nobody can set (`mono`, seconds since boot).
2. A report can arrive late but never early. So for any other clock, arrival minus stamp = offset + delay with
   delay >= 0, and the smallest value seen over a few minutes is the offset, plus the shortest delay.
3. The GPS fix carries UTC. By the same rule it ties `mono` to UTC, also when the computer's own clock is wrong.

A stamp is therefore mapped stamp -> mono -> UTC. The result is worked out again as more samples arrive, so
reports from before the first GPS fix are corrected too. Nothing here changes the computer's clock."""
import bisect
import subprocess
import sys
import time

WINDOW = 300.0        # s; the shortest delay within this window counts
SETTLE = 60.0         # s; a stall shorter than this is a delay, a change that lasts longer is a clock that was set
FEW = 3               # samples needed to call a longer wait a clock that was set
STEP = 0.5            # s; smaller jumps of a clock are not told apart from delays
DRIFT = 50e-6         # s/s; worst drift of a computer's crystal
SYS_ERR = 2.0         # s; assumed error of a computer clock that GPS has not checked
GNSS_LAG = 0.3        # s; the modem's shortest delay between a fix and its answer lies between 0 and this (assumed)


def mono():
    """Seconds since boot, counting on while the computer sleeps, and never set by anyone."""
    return time.clock_gettime(time.CLOCK_BOOTTIME if hasattr(time, "CLOCK_BOOTTIME") else time.CLOCK_MONOTONIC)


def boot_id():
    """Name of this run of the computer: `mono` values only compare within one."""
    if sys.platform == "darwin":
        return subprocess.run(["sysctl", "-n", "kern.bootsessionuuid"], capture_output=True, text=True, check=True).stdout.strip()
    with open("/proc/sys/kernel/random/boot_id") as f:
        return f.read().strip()


class Offsets:
    """mono = stamp + offset, from samples (arrival, stamp). Splits where the stamping clock was set."""

    def __init__(self, ticks):
        ticks = sorted(ticks)
        self.m = [a for a, _ in ticks]
        self.d = [a - s for a, s in ticks]
        n = len(ticks)
        cuts = [0]
        for i in range(1, n - FEW + 1):
            lo = max(cuts[-1], min(i - FEW, bisect.bisect_left(self.m, self.m[i - 1] - SETTLE)))
            hi = max(i + FEW, bisect.bisect_right(self.m, self.m[i] + SETTLE))
            before, after = self._low(lo, i), self._low(i, hi)
            # Down: the clock was set forward, because no report arrives early. Up: a delay, unless it outlasts SETTLE
            if self.d[i] < before - STEP or (after > before + STEP and self.m[-1] - self.m[i] > SETTLE):
                cuts.append(i)
        self.cuts = cuts

    def _low(self, i, j):
        return min(self.d[i:j])

    def _segment(self, k, at):
        lo, hi = self.cuts[k], self.cuts[k + 1] if k + 1 < len(self.cuts) else len(self.m)
        i = max(lo, bisect.bisect_left(self.m, at - WINDOW / 2, lo, hi))
        j = min(hi, bisect.bisect_right(self.m, at + WINDOW / 2, lo, hi))
        if i >= j:                                      # no sample near: the nearest one there is
            i = min(max(lo, i - 1), hi - 1)
            j = i + 1
        near = min(abs(self.m[i] - at), abs(self.m[j - 1] - at)) if not self.m[i] <= at <= self.m[j - 1] else 0.0
        return self._low(i, j), near

    def offset(self, at, stamp=None):
        """Offset for a report that arrived at `at`, and seconds to the nearest sample. Beside a jump the report's own
        stamp decides: the right offset gives the smallest delay that is not negative."""
        if not self.m:
            return None
        k = bisect.bisect_right(self.cuts, bisect.bisect_right(self.m, at) - 1) - 1
        k = max(k, 0)
        if stamp is None or len(self.cuts) == 1:
            return self._segment(k, at)
        opts = [self._segment(q, at) for q in range(max(0, k - 1), min(len(self.cuts), k + 2))
                if q == k or abs(self.m[self.cuts[max(q, k)]] - at) < SETTLE]
        return min(opts, key=lambda o: (at - stamp - o[0] < -0.05, abs(at - stamp - o[0])))


class Utc:
    """mono -> UTC for one boot, from GPS samples (arrival, UTC of the fix) and system clock samples (mono, system UTC)."""

    def __init__(self, gnss, system):
        self.g = Offsets(gnss) if gnss else None
        self.s = sorted(system)

    def __call__(self, m):
        """UTC and its error bound, s."""
        best = None
        if self.g:
            off, gap = self.g.offset(m)
            best = m - off + GNSS_LAG / 2, GNSS_LAG / 2 + 0.05 + DRIFT * gap
        if self.s:
            a, u = self.s[-1]                           # the latest sample: if the clock was set meanwhile, it was set for a reason
            err = SYS_ERR + DRIFT * abs(m - a)
            if best is None or err < best[1]:
                best = m - a + u, err
        return best
