"""Test-wide setup.

Matplotlib's backend is forced to Agg before any test imports pyplot. Without
it matplotlib picks an interactive backend (TkAgg on this machine) and
`plot_radar` tries to open a real window: `tk.Tk(className="matplotlib")`.
That makes the day-7 radar tests fail intermittently depending on whether a
usable desktop context happens to be available, which is a flake that looks
like a code defect.

It belongs here rather than in `football_ai.scouting.radar`: a library should
not force a rendering backend on whoever imports it. Day 12 serves these
figures from FastAPI/Streamlit and will need its own headless-safe choice at
the process entry point, not as an import side effect.
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg", force=True)
