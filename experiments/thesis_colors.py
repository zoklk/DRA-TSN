"""Thesis figure palette — one source for every experiments/*/plot.py.

The meanings are fixed so the figures match the diagrams in the manuscript:

    BLUE       DRA-TSN, protected path, declared/registered flow
    GREY       the comparison arm (baseline, vanilla, static), unprotected
               path, undeclared flow
    RED        fault interval / violation marks ONLY — never a series colour
    BLUE_BG    light-blue background band (e.g. a reserved time window)
    GREY_BG    light-grey background band / grid

Grey series additionally carry a hatch (bars), a dashed line or a different
marker so the figures survive black-and-white printing.
"""

BLUE = "#1565D8"
GREY = "#7F7F7F"
RED = "#C00000"
BLUE_BG = "#D2E6FF"
GREY_BG = "#D9D9D9"

INK = "#000000"      # text, tick labels
EDGE = GREY_BG       # axes spines, legend frame
GRID = GREY_BG       # grid lines

# black-and-white safety for grey series
HATCH = "///"        # grey bars
GREY_LS = "--"       # grey lines
GREY_MARKER = "s"    # grey line markers (blue lines use "o")
GREY_PT = "^"        # grey scatter points (blue points use "o")

DPI = 600

RC = {
    "axes.edgecolor": EDGE, "axes.linewidth": 0.8,
    "text.color": INK, "axes.labelcolor": INK,
    "xtick.color": INK, "ytick.color": INK,
    "figure.facecolor": "white", "axes.facecolor": "white",
    "hatch.linewidth": 0.6,
    "savefig.dpi": DPI,
    # savefig takes its own facecolor from rcParams and defaults to "auto",
    # which some backends resolve to an off-white. Pinning it keeps every
    # exported figure on a pure #FFFFFF ground, same as the diagram PNGs.
    "savefig.facecolor": "white", "savefig.edgecolor": "white",
    "savefig.transparent": False,
}
