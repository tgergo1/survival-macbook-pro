"""Shared bits: verdict records, plot style, result files."""
import json
from pathlib import Path

RES = Path(__file__).resolve().parent / "results"
RES.mkdir(exist_ok=True)
VERDICTS = ("OK", "RISK", "FAULT", "INFO")


class Report:
    """Collects findings for one simulation. OK = meets its limit; RISK = depends on an
    assumption or has little margin; FAULT = the design as drawn does not meet the limit."""

    def __init__(self, name, title, tool):
        self.name, self.data = name, dict(title=title, tool=tool, findings=[], values={})

    def add(self, verdict, what, result, limit="", note=""):
        assert verdict in VERDICTS
        self.data["findings"].append(dict(verdict=verdict, what=what, result=result, limit=limit, note=note))
        print(f"  {verdict:5s} {what}: {result}" + (f"  [limit {limit}]" if limit else "") + (f"  ({note})" if note else ""))

    def value(self, key, v):
        self.data["values"][key] = v

    def save(self):
        (RES / f"{self.name}.json").write_text(json.dumps(self.data, indent=1, default=float) + "\n")


def plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as m
    m.rcParams.update({"figure.dpi": 130, "savefig.bbox": "tight", "font.size": 9, "axes.grid": True, "grid.color": "#e5e5e2",
                       "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#8a8a85",
                       "axes.prop_cycle": m.cycler(color=["#2a78d6", "#d9622b", "#1a8f6f", "#8b5bd0", "#b8860b", "#c23b6b"]),
                       "legend.frameon": False, "axes.titlesize": 10, "axes.titleweight": "bold", "axes.titlelocation": "left"})
    return m
