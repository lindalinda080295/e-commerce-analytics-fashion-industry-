"""The project's shared colour palette and chart style.

Every chart uses it: the EDA and analysis notebooks and the Dash dashboard (phase 14).
So a market, a year or a measure has the same colour everywhere, and the whole project looks like one piece.

The 8 colours have names, so text can refer to them ("the teal line is Spain").
Their ORDER matters: it was tested with a colour-blind simulation (protanopia and deuteranopia)
and a normal-vision check, so that colours next to each other in the list are always easy to tell apart.
Add a colour at the end, never in the middle, and never more than 8: fold the rest into "other".
"""
import plotly.graph_objects as go
import plotly.io as pio

# ---- the palette ----------------------------------------------------------------------------
COLORS = {
    "teal": "#099eab",
    "berry": "#99085a",
    "olive": "#7c9d30",
    "sea_blue": "#4081d2",
    "terracotta": "#b74b21",
    "plum": "#9a66be",
    "saffron": "#d9a514",      # light on a white background: use it for lines and bars, not for text
    "sage": "#04764c",
}
SERIES = list(COLORS.values())

# ink and chart lines
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_2 = "#52514e"          # secondary text, tick labels
MUTED = "#898781"          # reference lines (index = 1), "other"
GRID = "#e1e0d9"
AXIS = "#c3c2b7"

# one hue, light to dark, for amounts (heatmaps): the teal of slot 1
SEQUENTIAL = ["#d8f5f8", "#93d8e0", "#45b3bf", "#088792", "#02585f"]
# below normal (teal) - normal (grey) - above normal (berry), for indexes centred on 1
DIVERGING = [[0.0, "#097689"], [0.5, "#f0efec"], [1.0, "#a43068"]]

# ---- fixed colour per entity ----------------------------------------------------------------
# markets in the order of the brief (home market first). A market keeps its colour in every chart,
# even when some markets are filtered out
MARKETS = ["ES", "FR", "DE", "IT", "GB", "PT", "PL", "IE"]
MARKET_COLORS = dict(zip(MARKETS, SERIES))
YEAR_COLORS = {"2025": COLORS["teal"], "2024": COLORS["berry"]}

# ---- Plotly template ------------------------------------------------------------------------
pio.templates["retail"] = go.layout.Template(
    layout=dict(
        font=dict(family="system-ui, Segoe UI, Arial, sans-serif", size=13, color=INK),
        title=dict(font=dict(size=16), x=0.015, xanchor="left"),
        paper_bgcolor=SURFACE,
        plot_bgcolor=SURFACE,
        colorway=SERIES,
        xaxis=dict(gridcolor=GRID, linecolor=AXIS, zeroline=False, tickfont=dict(color=INK_2)),
        yaxis=dict(gridcolor=GRID, linecolor=AXIS, zeroline=False, tickfont=dict(color=INK_2)),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, title_text=""),
        hovermode="x unified",
        bargap=0.25,
        margin=dict(l=60, r=20, t=70, b=50),
    ),
    data=dict(
        scatter=[go.Scatter(line=dict(width=2), marker=dict(size=8))],
        bar=[go.Bar(marker=dict(line=dict(width=0)))],
    ),
)
pio.templates.default = "plotly_white+retail"
