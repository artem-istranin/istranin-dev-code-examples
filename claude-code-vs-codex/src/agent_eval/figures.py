"""Publication-style figures as inline SVG (matplotlib look, no plotting library).

Every figure is plain SVG text: axes with left/bottom spines, outward ticks, a light
grid, bold lower-case panel letters. Agents keep the same colour and marker everywhere.
"""

from html import escape

INK, MUTED, GRID = "#1a1a1a", "#5f5f5a", "#e6e6e1"
FONT = "'STIX Two Text', 'Times New Roman', serif"

# Colour + marker per agent (marker = second encoding, so colour is never the only cue).
AGENT_STYLE = {
    "claude": {"label": "Claude Code", "color": "#c2603b", "marker": "circle"},
    "codex": {"label": "Codex", "color": "#3d8bc4", "marker": "square"},
}
FALLBACK = {"label": "?", "color": "#7a7a74", "marker": "circle"}


def style(agent: str) -> dict:
    return AGENT_STYLE.get(agent, {**FALLBACK, "label": agent})


def scale(v: float, d0: float, d1: float, r0: float, r1: float) -> float:
    return r0 + (v - d0) * (r1 - r0) / (d1 - d0)


def text(x, y, s, size=12, anchor="middle", color=INK, weight="normal", style_="normal", extra="") -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" fill="{color}" '
            f'font-weight="{weight}" font-style="{style_}" {extra}>{escape(str(s))}</text>')


def marker(kind: str, x: float, y: float, color: str, r: float = 4.2, tip: str = "") -> str:
    title = f"<title>{escape(tip)}</title>" if tip else ""
    common = f'fill="{color}" stroke="#ffffff" stroke-width="0.9"'
    if kind == "square":
        return f'<rect x="{x - r:.1f}" y="{y - r:.1f}" width="{2 * r:.1f}" height="{2 * r:.1f}" {common}>{title}</rect>'
    return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" {common}>{title}</circle>'


def axes(x0, y0, x1, y1, yticks, ylo, yhi, ylabel="", fmt="{:g}", xlabels=()) -> str:
    """Left + bottom spines, y ticks with light grid, optional categorical x labels.
    (x0, y0) is the top-left of the plot area, (x1, y1) the bottom-right."""
    out = []
    for t in yticks:
        y = scale(t, ylo, yhi, y1, y0)
        out.append(f'<line x1="{x0}" x2="{x1}" y1="{y:.1f}" y2="{y:.1f}" stroke="{GRID}" stroke-width="0.8"/>')
        out.append(f'<line x1="{x0 - 4}" x2="{x0}" y1="{y:.1f}" y2="{y:.1f}" stroke="{INK}" stroke-width="0.8"/>')
        out.append(text(x0 - 7, y + 4, fmt.format(t), 14, "end"))
    out.append(f'<line x1="{x0}" x2="{x0}" y1="{y0}" y2="{y1}" stroke="{INK}" stroke-width="0.9"/>')
    out.append(f'<line x1="{x0}" x2="{x1}" y1="{y1}" y2="{y1}" stroke="{INK}" stroke-width="0.9"/>')
    for x, label in xlabels:
        out.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{y1}" y2="{y1 + 4}" stroke="{INK}" stroke-width="0.8"/>')
        out.append(text(x, y1 + 21, label, 14.5))
    if ylabel:
        cy = (y0 + y1) / 2
        out.append(text(x0 - 44, cy, ylabel, 15, extra=f'transform="rotate(-90 {x0 - 44} {cy:.1f})"'))
    return "\n".join(out)


def panel_letter(x, y, letter) -> str:
    return text(x, y, letter, 17, "start", weight="bold")


def svg(width, height, body, label) -> str:
    return (f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{escape(label)}" '
            f'font-family="{FONT}" xmlns="http://www.w3.org/2000/svg">{body}</svg>')


def legend_row(x, y, agents: list[str], counts: dict[str, int]) -> str:
    out, cx = [], x
    for agent in agents:
        s = style(agent)
        label = f'{s["label"]} (n = {counts.get(agent, 0)})'
        out.append(marker(s["marker"], cx + 6, y - 4, s["color"]))
        out.append(text(cx + 16, y, label, 14, "start"))
        cx += 30 + len(label) * 7.1
    return "\n".join(out)


# ---------------------------------------------------------------- Fig. pipeline

def pipeline(steps: list[tuple[str, str, str]]) -> str:
    """The contract every benchmark follows, drawn as a TikZ-like flow: (name, line 1, line 2) per box."""
    w, h, gap, top = 136, 78, 20, 14
    out = []
    for i, (name, line1, line2) in enumerate(steps):
        x = 8 + i * (w + gap)
        out.append(f'<rect x="{x}" y="{top}" width="{w}" height="{h}" rx="5" fill="#ffffff" '
                   f'stroke="{INK}" stroke-width="0.9"/>')
        out.append(f'<rect x="{x + 0.5}" y="{top + 0.5}" width="{w - 1}" height="22" rx="4.5" fill="#eef4f3"/>')
        out.append(text(x + w / 2, top + 17, name, 16, style_="italic"))
        out.append(text(x + w / 2, top + 45, line1, 14.5))
        out.append(text(x + w / 2, top + 64, line2, 13, color=MUTED))
        if i < len(steps) - 1:
            ax = x + w + 3
            out.append(f'<line x1="{ax}" x2="{ax + gap - 7}" y1="{top + h / 2}" y2="{top + h / 2}" '
                       f'stroke="{INK}" stroke-width="0.9" marker-end="url(#arrow)"/>')
    defs = ('<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
            f'orient="auto"><path d="M0,1 L9,5 L0,9" fill="none" stroke="{INK}" stroke-width="1.2"/></marker></defs>')
    return svg(8 + len(steps) * w + (len(steps) - 1) * gap + 8, top + h + 12, defs + "\n".join(out),
               "Pipeline: " + ", ".join(s[0].lower() for s in steps))


# ---------------------------------------------------------------- Fig. scores

def _bar_with_runs(cx, bw, values, color, kind, y_of, base_y, fmt, tip_prefix) -> str:
    """Mean bar (light fill), min-max whisker, and one marker per run."""
    out = []
    mean = sum(values) / len(values)
    top = y_of(mean)
    out.append(f'<rect x="{cx - bw / 2:.1f}" y="{top:.1f}" width="{bw:.1f}" height="{base_y - top:.1f}" '
               f'fill="{color}" fill-opacity="0.28" stroke="{color}" stroke-width="1.1">'
               f'<title>{escape(tip_prefix)}: mean {fmt.format(mean)}, n = {len(values)}</title></rect>')
    lo, hi = y_of(min(values)), y_of(max(values))
    if len(values) > 1:
        out.append(f'<line x1="{cx:.1f}" x2="{cx:.1f}" y1="{hi:.1f}" y2="{lo:.1f}" stroke="{INK}" stroke-width="0.9"/>')
        for yy in (hi, lo):
            out.append(f'<line x1="{cx - 4:.1f}" x2="{cx + 4:.1f}" y1="{yy:.1f}" y2="{yy:.1f}" stroke="{INK}" stroke-width="0.9"/>')
    for i, v in enumerate(values):
        dx = (i - (len(values) - 1) / 2) * 5
        out.append(marker(kind, cx + dx, y_of(v), color, 3.4, f"{tip_prefix}: run {i + 1} = {fmt.format(v)}"))
    out.append(text(cx, min(top, hi) - 6, fmt.format(mean), 13.5, color=MUTED))
    return "\n".join(out)


def scores(agents: list[str], golden: dict[str, list[float]], metrics: list[str],
           metric_values: dict[str, dict[str, list[float]]], counts: dict[str, int],
           ylabel_a: str = "Golden score S", ylabel_b: str = "Rubric score (1–5)", fmt_a: str = "{:.1f}") -> str:
    """(a) a 0-100 score per agent, (b) metrics scored 1-5 per agent. Bars = mean, markers = runs."""
    H, top, bottom = 320, 52, 270
    out = []

    # panel a
    ax0, ax1 = 58, 210
    y_a = lambda v: scale(v, 0, 100, bottom, top)  # noqa: E731
    xs = {a: scale(i + 0.5, 0, len(agents), ax0, ax1) for i, a in enumerate(agents)}
    out.append(axes(ax0, top, ax1, bottom, [0, 25, 50, 75, 100], 0, 100, ylabel_a,
                    xlabels=[(xs[a], style(a)["label"]) for a in agents]))
    for a in agents:
        s = style(a)
        if golden.get(a):
            out.append(_bar_with_runs(xs[a], 34, golden[a], s["color"], s["marker"], y_a, bottom, fmt_a, s["label"]))
        else:
            out.append(text(xs[a], bottom - 10, "no runs", 13.5, color=MUTED, style_="italic"))
    out.append(panel_letter(ax0 - 52, top - 12, "a"))

    # panel b
    bx0, bx1 = 300, 772
    y_b = lambda v: scale(v, 0, 5, bottom, top)  # noqa: E731
    group = (bx1 - bx0) / len(metrics)
    bw = min(26, group / (len(agents) + 1.4))
    centers = [bx0 + group * (i + 0.5) for i in range(len(metrics))]
    out.append(axes(bx0, top, bx1, bottom, [0, 1, 2, 3, 4, 5], 0, 5, ylabel_b,
                    xlabels=list(zip(centers, metrics))))
    for gi, m in enumerate(metrics):
        for ai, a in enumerate(agents):
            s = style(a)
            vals = metric_values.get(a, {}).get(m, [])
            if vals:
                cx = centers[gi] + (ai - (len(agents) - 1) / 2) * (bw + 4)
                out.append(_bar_with_runs(cx, bw, vals, s["color"], s["marker"], y_b, bottom, "{:.2f}",
                                          f'{s["label"]} · {m}'))
    out.append(panel_letter(bx0 - 52, top - 12, "b"))
    out.append(legend_row(bx0 + 10, 16, agents, counts))
    return svg(790, H, "\n".join(out), f"{ylabel_a} and {ylabel_b} per agent")


# ---------------------------------------------------------------- Fig. judges

def judges(points_golden: list[tuple], points_rubric: list[tuple], agents: list[str], counts: dict[str, int]) -> str:
    """Claude judge (x) vs OpenAI judge (y). Points above the diagonal: OpenAI judge more lenient.
    points_*: (agent, claude_score, openai_score, tooltip)"""
    H, top, bottom = 320, 52, 270
    out = []

    def scatter(x0, x1, lo, hi, ticks, pts, letter, xlabel, ylabel, bubbles):
        sx = lambda v: scale(v, lo, hi, x0, x1)  # noqa: E731
        sy = lambda v: scale(v, lo, hi, bottom, top)  # noqa: E731
        res = [axes(x0, top, x1, bottom, ticks, lo, hi, ylabel)]
        for t in ticks:  # x ticks
            res.append(f'<line x1="{sx(t):.1f}" x2="{sx(t):.1f}" y1="{bottom}" y2="{bottom + 4}" stroke="{INK}" stroke-width="0.8"/>')
            res.append(text(sx(t), bottom + 21, f"{t:g}", 14))
        res.append(text((x0 + x1) / 2, bottom + 44, xlabel, 15))
        res.append(f'<line x1="{sx(lo):.1f}" y1="{sy(lo):.1f}" x2="{sx(hi):.1f}" y2="{sy(hi):.1f}" '
                   f'stroke="{MUTED}" stroke-width="0.9" stroke-dasharray="4 3"/>')
        mx, my = sx(lo + (hi - lo) * 0.3), sy(lo + (hi - lo) * 0.3)
        res.append(text(mx - 6, my - 6, "agreement", 13, "middle", MUTED, style_="italic",
                        extra=f'transform="rotate(-45 {mx - 6:.1f} {my - 6:.1f})"'))
        if not bubbles:  # continuous scores: one marker per point
            for agent, cx, cy, tip in pts:
                s = style(agent)
                res.append(marker(s["marker"], sx(cx), sy(cy), s["color"], 3.8, tip))
        else:  # discrete scores: one marker per agent and score pair, area = number of scores, count inside
            cells: dict[tuple, list] = {}
            for p in pts:
                cells.setdefault((p[1], p[2], p[0]), []).append(p)
            most = max((len(v) for v in cells.values()), default=1)
            for (cx, cy, agent), group in cells.items():
                n = len(group)
                r = 3.8 if n == 1 else 6 + 7 * ((n - 1) / max(most - 1, 1)) ** 0.5
                both = sum(k[:2] == (cx, cy) for k in cells) > 1  # both agents here: put them side by side
                dx = (-1 if agent == agents[0] else 1) * (r + 1) if both else 0
                s = style(agent)
                tip = f"{n} score{'s' if n > 1 else ''} at Claude {cx:g}, OpenAI {cy:g}:\n" + "\n".join(p[3] for p in group)
                res.append(marker(s["marker"], sx(cx) + dx, sy(cy), s["color"], r, tip))
                if n > 1:
                    res.append(text(sx(cx) + dx, sy(cy) + 4, n, 11.5, color="#ffffff", weight="bold",
                                    extra='pointer-events="none"'))
        res.append(panel_letter(x0 - 52, top - 12, letter))
        return "\n".join(res)

    out.append(scatter(70, 290, 0, 100, [0, 25, 50, 75, 100], points_golden, "c",
                       "Claude judge (golden %)", "OpenAI judge (golden %)", False))
    out.append(scatter(420, 690, 1, 5, [1, 2, 3, 4, 5], points_rubric, "d",
                       "Claude scorer (1–5)", "OpenAI scorer (1–5)", True))
    out.append(legend_row(430, 16, agents, counts))
    return svg(790, H + 12, "\n".join(out), "Agreement between Claude and OpenAI judges")


def memorization(rows: list[dict], agents: list[str], verbatim: float) -> str:
    """Strip plot: one row per probe group, one dot per function and agent, the agent's mean as a large marker.
    rows = [{"title": ..., "note": ..., "scores": {agent: [0..1, ...]}}]"""
    W, x0, x1, top, band = 720, 262, 640, 26, 62
    H = top + band * len(rows) + 52
    xs = lambda v: scale(v, 0, 1, x0, x1)
    out = []
    # x axis: grid, ticks, verbatim threshold
    for t in (0, .2, .4, .6, .8, 1):
        out.append(f'<line x1="{xs(t):.1f}" x2="{xs(t):.1f}" y1="{top}" y2="{H - 52}" stroke="{GRID}" stroke-width="0.8"/>')
        out.append(f'<line x1="{xs(t):.1f}" x2="{xs(t):.1f}" y1="{H - 52}" y2="{H - 48}" stroke="{INK}" stroke-width="0.8"/>')
        out.append(text(xs(t), H - 32, f"{t:g}", 14))
    out.append(f'<line x1="{x0}" x2="{x1}" y1="{H - 52}" y2="{H - 52}" stroke="{INK}" stroke-width="0.9"/>')
    out.append(f'<line x1="{xs(verbatim):.1f}" x2="{xs(verbatim):.1f}" y1="{top - 8}" y2="{H - 52}" stroke="{MUTED}" '
               f'stroke-width="0.9" stroke-dasharray="3 3"/>')
    out.append(text(xs(verbatim) - 4, top - 12, "verbatim", 12.5, "end", MUTED, style_="italic"))
    out.append(text((x0 + x1) / 2, H - 8, "Similarity of the recalled body to the real one", 15))
    for i, row in enumerate(rows):
        cy = top + band * i + band / 2
        if i:
            out.append(f'<line x1="18" x2="{x1}" y1="{cy - band / 2:.1f}" y2="{cy - band / 2:.1f}" stroke="{GRID}" stroke-width="0.8"/>')
        out.append(text(20, cy - 3, row["title"], 14.5, "start", weight="bold" if row.get("bold") else "normal"))
        out.append(text(20, cy + 14, row["note"], 12.5, "start", MUTED, style_="italic"))
        for j, agent in enumerate(agents):
            s, y = style(agent), cy + (j - (len(agents) - 1) / 2) * 17
            scores = row["scores"].get(agent) or []
            for k, v in enumerate(scores):  # small dots, nudged apart so equal values stay visible
                out.append(marker(s["marker"], xs(v), y + ((k % 3) - 1) * 2.2, s["color"], 2.4).replace(
                    'stroke="#ffffff"', 'fill-opacity="0.45" stroke="none"'))
            if scores:
                m = sum(scores) / len(scores)
                out.append(marker(s["marker"], xs(m), y, s["color"], 5.6))
                out.append(text(x1 + 12, y + 4.5, f"{m:.2f}", 13.5, "start", s["color"]))
    out.append(text(x1 + 12, top - 12, "mean", 12.5, "start", MUTED, style_="italic"))
    lx = 20  # legend, top left
    for agent in agents:
        s = style(agent)
        out.append(marker(s["marker"], lx + 5, top - 16, s["color"]))
        out.append(text(lx + 15, top - 12, s["label"], 13.5, "start"))
        lx += 30 + len(s["label"]) * 7
    return svg(W, H, "\n".join(out), "Memorization probe: recall similarity per group and agent")


# ---------------------------------------------------------------- Fig. detection (code benchmarks)

def detection(agents: list[str], overall: dict[str, list[float]], groups: list[tuple[str, dict[str, list[float]]]],
              counts: dict[str, int], ylabel: str = "Bugs caught (%)") -> str:
    """(a) share of seeded bugs caught per agent, (b) the same per group of bugs. Bars = mean, markers = runs."""
    H, top, bottom = 330, 52, 270
    y = lambda v: scale(v, 0, 100, bottom, top)  # noqa: E731
    out = []
    ax0, ax1 = 58, 210
    xs = {a: scale(i + 0.5, 0, len(agents), ax0, ax1) for i, a in enumerate(agents)}
    out.append(axes(ax0, top, ax1, bottom, [0, 25, 50, 75, 100], 0, 100, ylabel,
                    xlabels=[(xs[a], style(a)["label"]) for a in agents]))
    for a in agents:
        s = style(a)
        if overall.get(a):
            out.append(_bar_with_runs(xs[a], 34, overall[a], s["color"], s["marker"], y, bottom, "{:.0f}", s["label"]))
        else:
            out.append(text(xs[a], bottom - 10, "no runs", 13.5, color=MUTED, style_="italic"))
    out.append(panel_letter(ax0 - 52, top - 12, "a"))

    bx0, bx1 = 300, 772
    group = (bx1 - bx0) / len(groups)
    bw = min(24, group / (len(agents) + 1.6))
    centers = [bx0 + group * (i + 0.5) for i in range(len(groups))]
    out.append(axes(bx0, top, bx1, bottom, [0, 25, 50, 75, 100], 0, 100, ylabel))
    for c, (label, _) in zip(centers, groups):
        first, _, second = label.partition("\n")
        out.append(text(c, bottom + 19, first, 13.5))
        if second:
            out.append(text(c, bottom + 35, second, 12.5, color=MUTED, style_="italic"))
    for gi, (label, values) in enumerate(groups):
        for ai, a in enumerate(agents):
            s = style(a)
            if values.get(a):
                cx = centers[gi] + (ai - (len(agents) - 1) / 2) * (bw + 4)
                out.append(_bar_with_runs(cx, bw, values[a], s["color"], s["marker"], y, bottom, "{:.0f}",
                                          f'{s["label"]} · {label}'))
    out.append(panel_letter(bx0 - 52, top - 12, "b"))
    out.append(legend_row(bx0 + 10, 16, agents, counts))
    return svg(790, H, "\n".join(out), "Share of seeded bugs caught per agent and per group of bugs")
