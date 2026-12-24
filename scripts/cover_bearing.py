"""Bearing from the five whips in the antenna cover.

The KrakenSDR's own software takes the antennas for an ideal circle in free space. Beside a laptop's metal that is wrong by tens of
degrees, so this uses a table instead: what each whip really receives from every direction, for several angles of the lid. The Mac
reports that angle itself (its lid angle sensor). The table comes from sim/s12_cover.py until it is measured on the real sled:
turn the sled once round in front of a steady transmitter, for each band and lid angle.

A bearing is counted from the sled's right edge (+x) towards its rear (+y), in degrees."""
import numpy as np


class Table:
    """responses: {lid angle in degrees: complex array, five whips x directions}, directions evenly spaced over the full circle."""

    def __init__(self, responses, fine=360):
        self.angles = sorted(responses)
        self.data = np.array([self._resample(np.asarray(responses[a]), fine) for a in self.angles])

    @staticmethod
    def _resample(a, n):
        """Band-limited interpolation round the circle."""
        m = a.shape[1]
        f, g, h = np.fft.fft(a, axis=1), np.zeros((a.shape[0], n), complex), (m + 1) // 2
        g[:, :h], g[:, n - (h - 1):] = f[:, :h], f[:, m - (h - 1):]
        return np.fft.ifft(g, axis=1) * n / m

    def at(self, lid):
        """Responses for a lid angle between the measured ones. Outside them there is no answer."""
        if not self.angles[0] <= lid <= self.angles[-1]:
            raise ValueError(f"lid at {lid:.0f} degrees: the table covers {self.angles[0]:.0f} to {self.angles[-1]:.0f}")
        k = min(int(np.searchsorted(self.angles, lid, side="right")) - 1, len(self.angles) - 2)
        w = (lid - self.angles[k]) / (self.angles[k + 1] - self.angles[k])
        return self.data[k] * (1 - w) + self.data[k + 1] * w


def covariance(samples):
    """samples: five channels x time, complex, already phase aligned by the KrakenSDR's own calibration."""
    return samples @ samples.conj().T / samples.shape[1]


def bearing(cov, table, lid):
    """(bearing in degrees, confidence 0 to 1) of the strongest signal: the direction whose response explains most of the power."""
    a = table.at(lid)
    a = a / np.linalg.norm(a, axis=0)
    p = np.einsum("ij,ik,kj->j", a.conj(), cov, a).real / np.trace(cov).real
    k = int(np.argmax(p))
    return k * 360 / a.shape[1], float(p[k])
