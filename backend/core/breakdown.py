"""
"How we got here": a projection explained as the steps that produced it.

    Recent average        61.4
    Recency & role       + 3.2
    Vs this opponent     − 1.0
    Home / away          + 0.6
    Opposing defence      ×0.92   − 5.3
    Wind                  ×0.96   − 2.4
    Projection            56.5

The engines record each step AS THEY COMPUTE IT, via `Waterfall.to()`, which
takes the running value after the step rather than a delta worked out
separately. So the breakdown reconciles with the projection by construction:
start + sum(deltas) == final, including the clamps at zero, with no second
calculation that could drift from the real one. (The two-calculations problem
is the whole reason the old breakdown rows - recent avg, vs opponent avg,
home/away avg - never added up to the headline number: they were raw
averages, not the terms the engine actually used.)
"""

from typing import List, Optional

EPS = 1e-9


class Waterfall:
    def __init__(self, label: str, value: float, key: str = "recent"):
        self.current = float(value)
        self.steps: List[dict] = [
            {"key": key, "label": label, "kind": "start", "value": round(self.current, 2)}
        ]

    def to(self, key: str, label: str, new_value: float, factor: Optional[float] = None,
           note: Optional[str] = None):
        """Record a step that takes the running value to `new_value`."""
        new_value = float(new_value)
        delta = new_value - self.current
        step = {"key": key, "label": label, "kind": "mult" if factor is not None else "add",
                "delta": round(delta, 2)}
        if factor is not None:
            step["factor"] = round(float(factor), 3)
        if note:
            step["note"] = note
        # Steps that did nothing are dropped - a wall of "+0.0" rows buries the
        # two that mattered. Their absence is the information.
        if abs(delta) > EPS or (factor is not None and abs(factor - 1.0) > EPS):
            self.steps.append(step)
        self.current = new_value
        return new_value

    def result(self, final_label: str = "Projection") -> List[dict]:
        return self.steps + [
            {"key": "final", "label": final_label, "kind": "final",
             "value": round(self.current, 2)}
        ]
