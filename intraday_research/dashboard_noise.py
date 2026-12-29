"""The dashboard's Noise band tab: the registered study's status, gates, cost scenarios,
measured costs and charts, read only from local result files; it makes no request.

Inputs: `runs/noise-band/` (development.json, development-fixed.json, heldout.json and
series.json, the daily returns `noise_band series` replays without touching the receipt),
`config/noise_band.json` and `config/noise_band_costs.json`. A missing or unreadable file is
named on the tab, and charts are left out if only the series are missing.
"""

import html
import json
import math
from pathlib import Path

RUNS = Path("runs/noise-band")
REGISTRATION = Path("config/noise_band.json")
COSTS = Path("config/noise_band_costs.json")
DOC = "../../docs/protocols/noise-band.md"  # from runs/dashboard/index.html
VARIANTS = {"N1-noise-band-SPY": "N1 · SPY", "N2-noise-band-QQQ": "N2 · QQQ"}
SCENARIOS = ["gross", "base", "stress", "harsh", "delay"]
W, H, L, R, T, B = 720, 230, 52, 12, 12, 26  # chart viewBox and margins


def esc(x):
    return html.escape(str(x))


def pct(x, digits=1, signed=True):
    if x is None:
        return "–"
    s = f"{x * 100:+.{digits}f}%" if signed else f"{x * 100:.{digits}f}%"
    return s.replace("-", "−")


def num(x, digits=2):
    return "–" if x is None else f"{x:.{digits}f}".replace("-", "−")


def load(folder=RUNS, registration=REGISTRATION, costs=COSTS):
    """The tab's inputs, and the names of any required file that is missing or unreadable."""
    files = {"development": folder / "development.json",
             "development_fixed": folder / "development-fixed.json",
             "heldout": folder / "heldout.json", "series": folder / "series.json",
             "registration": registration, "costs": costs}  # fmt: skip
    data, missing = {}, []
    for key, path in files.items():
        try:
            data[key] = json.loads(Path(path).read_text())
        except (OSError, ValueError):
            if key != "series":  # without the series the tables still show
                missing.append(str(path))
    return data, missing


def annual(s):
    return (1 + s["total_return"]) ** (252 / s["sessions"]) - 1 if s.get("sessions") else None


def scenario_table(summary):
    rows = "".join(
        f'<tr><td>{sc}</td><td class="num">{pct(annual(summary[sc]))}</td>'
        f'<td class="num">{num(summary[sc]["sharpe"])}</td>'
        f'<td class="num">{pct(summary[sc]["max_drawdown"], 1, False)}</td>'
        f'<td class="num">{pct(summary[sc]["alpha"])}</td>'
        f'<td class="num">{num(summary[sc]["alpha_t"])}</td></tr>'
        for sc in SCENARIOS if sc in summary)  # fmt: skip
    return ('<div class="scroll"><table><thead><tr><th>Costs</th><th class="num">A year</th>'
            '<th class="num">Sharpe</th><th class="num">Max drawdown</th>'
            '<th class="num">Alpha a year</th><th class="num">Alpha t</th></tr></thead>'
            f"<tbody>{rows}</tbody></table></div>")  # fmt: skip


def gate_table(held):
    s, g = held["stress"], held["gates"]
    halves = list(s["halves"].items())
    rows = [("Sharpe", f"≥ SPY's {num(s['spy_sharpe'])} + 0.2 = {num(s['spy_sharpe'] + 0.2)}",
             num(s["sharpe"]), g["sharpe_above_spy"]),
            ("Alpha t", "≥ 2.0", num(s["alpha_t"]), g["alpha_t"])]  # fmt: skip
    for span, h in halves:
        lo, hi = span.split("..")
        rows.append((f"Alpha, {lo} to {hi}", "> 0", f"{pct(h['alpha'])} (t {num(h['alpha_t'])})",
                     h["alpha"] > 0))  # fmt: skip
    body = "".join(
        f'<tr><td>{esc(a)}</td><td>{esc(b)}</td><td class="num">{esc(c)}</td>'
        f'<td><span class="{"pos" if ok else "neg"}">{"pass" if ok else "fail"}</span></td></tr>'
        for a, b, c, ok in rows)  # fmt: skip
    verdict = ('<span class="pos">passes</span>' if g["pass"]
               else '<span class="neg">fails</span>')  # fmt: skip
    return ('<div class="scroll"><table><thead><tr><th>Gate (stress costs)</th><th>Needed</th>'
            f'<th class="num">Result</th><th></th></tr></thead><tbody>{body}</tbody></table></div>'
            f'<p class="small">Held-out verdict: {verdict}.</p>')  # fmt: skip


def cumulative(returns):
    out, level = [], 1.0
    for d in sorted(returns):
        level *= 1 + returns[d]
        out.append((d, level - 1))
    return out


def scale(lo, hi):
    """Axis limits and ticks on a round step (1, 2, 2.5 or 5 times a power of ten)."""
    lo, hi = min(lo, 0.0), max(hi, 0.0)
    raw = max((hi - lo) / 4, 1e-4)
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    lo, hi = math.floor(lo / step - 1e-9) * step, math.ceil(hi / step + 1e-9) * step
    return lo, hi, [lo + k * step for k in range(round((hi - lo) / step) + 1)]


def line_chart(lines, title):
    """Inline SVG: return since the window's start for each (label, css class, points)."""
    vals = [v for _, _, pts in lines for _, v in pts]
    dates = sorted({d for _, _, pts in lines for d, _ in pts})
    if not vals or len(dates) < 2:
        return ""
    lo, hi, ticks = scale(min(vals), max(vals))
    pos = {d: i for i, d in enumerate(dates)}

    def x(d):
        return L + pos[d] * (W - L - R) / (len(dates) - 1)

    def y(v):
        return T + (hi - v) * (H - T - B) / (hi - lo)

    grid = []
    for v in ticks:
        grid.append(f'<line class="grid" x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}"/>'
                    f'<text x="{L - 6}" y="{y(v) + 4:.1f}" text-anchor="end">{pct(v, 0)}</text>')  # fmt: skip
    years = sorted({d[:4] for d in dates})
    for yr in years:
        first = next(d for d in dates if d[:4] == yr)
        grid.append(f'<text x="{x(first):.1f}" y="{H - 8}" text-anchor="middle">{yr}</text>')
    paths = []
    for label, cls, pts in lines:
        step = max(1, len(pts) // 600)  # about 600 points a line is plenty at this width
        keep = pts[::step] + ([pts[-1]] if (len(pts) - 1) % step else [])
        d = "M" + "L".join(f"{x(a):.1f},{y(v):.1f}" for a, v in keep)
        paths.append(f'<path class="{cls}" d="{d}"><title>{esc(label)}</title></path>')
    legend = "".join(
        f'<span><i class="sw {cls}"></i>{esc(label)}</span>' for label, cls, _ in lines
    )
    return (f'<h3>{esc(title)}</h3><div class="nchart"><svg viewBox="0 0 {W} {H}" role="img" '
            f'aria-label="{esc(title)}">{"".join(grid)}'
            f'<line class="zero" x1="{L}" x2="{W - R}" y1="{y(0):.1f}" y2="{y(0):.1f}"/>'
            f'{"".join(paths)}</svg></div><div class="legend">{legend}</div>')  # fmt: skip


def monthly_alpha(returns, spy, beta):
    """Per month, the sum of daily return less beta times SPY's: the month's alpha."""
    out = {}
    for d, r in returns.items():
        out[d[:7]] = out.get(d[:7], 0.0) + r - beta * spy.get(d, 0.0)
    return dict(sorted(out.items()))


def bar_chart(groups, title):
    """Inline SVG bars: for each month, one bar per (label, css class, {month: value})."""
    months = sorted({m for _, _, vals in groups for m in vals})
    vals = [v for _, _, g in groups for v in g.values()]
    if not months:
        return ""
    lo, hi, ticks = scale(min(vals), max(vals))
    slot = (W - L - R) / len(months)
    bw = slot * 0.8 / len(groups)

    def y(v):
        return T + (hi - v) * (H - T - B) / (hi - lo)

    parts = []
    for v in ticks:
        parts.append(f'<line class="grid" x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}"/>'
                     f'<text x="{L - 6}" y="{y(v) + 4:.1f}" text-anchor="end">{pct(v, 0)}</text>')  # fmt: skip
    for i, m in enumerate(months):
        x0 = L + i * slot + slot * 0.1
        for j, (label, cls, g) in enumerate(groups):
            v = g.get(m, 0.0)
            top, bottom = (y(v), y(0)) if v >= 0 else (y(0), y(v))
            parts.append(f'<rect class="bar {cls}" x="{x0 + j * bw:.1f}" y="{top:.1f}" '
                         f'width="{bw:.1f}" height="{max(bottom - top, 0.5):.1f}">'
                         f"<title>{esc(label)} {m}: {pct(v)}</title></rect>")  # fmt: skip
        if m.endswith("-01") or i == 0 or m == "2025-03":
            lab = m if m != "2025-03" else "Mar 2025"
            parts.append(f'<text x="{L + (i + 0.5) * slot:.1f}" y="{H - 8}" '
                         f'text-anchor="middle">{esc(lab)}</text>')  # fmt: skip
    if "2025-03" in months:
        xm = L + months.index("2025-03") * slot
        parts.append(f'<line class="mark" x1="{xm:.1f}" x2="{xm:.1f}" y1="{T}" y2="{H - B}"/>')
    legend = "".join(
        f'<span><i class="sw {cls}"></i>{esc(label)}</span>' for label, cls, _ in groups
    )
    return (f'<h3>{esc(title)}</h3><div class="nchart"><svg viewBox="0 0 {W} {H}" role="img" '
            f'aria-label="{esc(title)}">{"".join(parts)}'
            f'<line class="zero" x1="{L}" x2="{W - R}" y1="{y(0):.1f}" y2="{y(0):.1f}"/></svg>'
            f'</div><div class="legend">{legend}</div>')  # fmt: skip


def charts(data):
    s = data.get("series")
    if not s:
        return (
            '<p class="muted small">Charts need runs/noise-band/series.json '
            "(<code>uv run python -m intraday_research.noise_band series</code>).</p>"
        )
    spy = s["spy"]
    out = []
    for phase, title in [("development", "Development, Feb 2016 to May 2024: return since start"),
                         ("heldout", "Held out, Jun 2024 to Dec 2025: return since start")]:  # fmt: skip
        days = s[phase][next(iter(VARIANTS))]["base"]
        first, last = min(days), max(days)
        lines = [(f"{VARIANTS[v]}, base", "n1" if v.startswith("N1") else "n2",
                  cumulative(s[phase][v]["base"])) for v in VARIANTS if v in s[phase]]  # fmt: skip
        lines.append(
            ("SPY", "spy", cumulative({d: r for d, r in spy.items() if first <= d <= last}))
        )
        out.append(line_chart(lines, title))
    held = data["heldout"]
    groups = [(f"{VARIANTS[v]}, base", "n1" if v.startswith("N1") else "n2",
               monthly_alpha(s["heldout"][v]["base"], spy, held[v]["summary"]["base"]["beta"]))
              for v in VARIANTS if v in s["heldout"]]  # fmt: skip
    out.append(bar_chart(groups, "Held out: monthly alpha against SPY at base costs (turns "
                                 "negative from March 2025)"))  # fmt: skip
    return "".join(out)


def tab(folder=RUNS, registration=REGISTRATION, costs=COSTS):
    data, missing = load(folder, registration, costs)
    if missing:
        return ('<section class="panel full"><h2>Noise band</h2><p class="error">Couldn\'t read '
                + esc(", ".join(missing)) + ".</p></section>")  # fmt: skip
    fixed, held, cost = data["development_fixed"], data["heldout"], data["costs"]
    passed = all(fixed[v]["passes_development"] for v in VARIANTS)
    failed = not any(held[v]["gates"]["pass"] for v in VARIANTS)
    status = ("Passed development (both variants beat all 20 coin-flip controls) and failed the "
              "held-out gates (June 2024 to December 2025, at stress costs), so it is not "
              "trading and has no paper account. Round 2's best variant, X3 (SPY and QQQ must "
              "agree), also failed development; it is booked forward without orders as the "
              "noise_band_x3_watch book in Ledger books, reviewed after 250 sessions."
              if passed and failed else
              "See the results below.")  # fmt: skip
    friction = cost["friction_bps_per_side"]
    costs_line = (f"Measured friction per side, from historical quotes: "
                  f"SPY {friction['SPY']['base']:.2f} bp base "
                  f"({friction['SPY']['stress']:.2f} stress), QQQ {friction['QQQ']['base']:.2f} bp "
                  f"base ({friction['QQQ']['stress']:.2f} stress). Development used the "
                  "registered 2 bp base and 4 bp stress.")  # fmt: skip
    head = (f'<section class="panel full"><div class="panel-head"><h2>Noise band</h2>'
            f'<span class="muted">Zarattini, Aziz and Barbon (2024), SPY and QQQ intraday</span>'
            f'</div><p>{esc(status)} <a href="{DOC}">Protocol and results</a></p>'
            f'<p class="muted small">{esc(costs_line)}</p>{charts(data)}</section>')  # fmt: skip
    cards = []
    for v, name in VARIANTS.items():
        cards.append(
            f'<section class="panel"><div class="panel-head"><h2>{esc(name)}</h2>'
            f'<span class="muted">development '
            f"{'passed' if fixed[v]['passes_development'] else 'failed'} · held out "
            f"{'passed' if held[v]['gates']['pass'] else 'failed'}</span></div>"
            f"<h3>Held-out gates</h3>{gate_table(held[v])}"
            f"<h3>Held out, Jun 2024 to Dec 2025 (measured costs)</h3>"
            f"{scenario_table(held[v]['summary'])}"
            f"<h3>Development, Feb 2016 to May 2024 (registered costs)</h3>"
            f"{scenario_table(data['development'][v]['summary'])}</section>"
        )
    return head + "".join(cards)
