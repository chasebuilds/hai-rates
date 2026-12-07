"""Self-contained HTML report: no CDN, no external assets, inline SVG control charts."""

from __future__ import annotations

from html import escape

from hai_rates import __version__
from hai_rates.analysis import Analysis
from hai_rates.model import EVENT_LABELS, EVENT_TYPES
from hai_rates.quality import RULES
from hai_rates.rates import ALL_UNITS, RateRow, SirRow
from hai_rates.reports import (
    NOTE,
    SIR_HEADERS,
    chart_name,
    monitoring_signals,
    rate_headers,
    rate_line,
    signal_text,
    sir_line,
    spc_counts,
)
from hai_rates.spc import Chart
from hai_rates.util import num

CSS = """
:root{--ink:#2b1d16;--muted:#6f5648;--panel:rgba(255,250,244,.58);--edge:rgba(255,255,255,.7);
--shadow:0 10px 40px rgba(120,60,20,.18);--accent:#c2551f;--accent2:#e08a2c;--ok:#4f8a4b;
--warn:#c98a12;--bad:#b8322a;--track:rgba(80,40,20,.12);--pill:rgba(255,255,255,.55);
--pill-on:#2b1d16;--pill-on-ink:#fff7ef;
--bg:radial-gradient(1200px 700px at 8% 0%,#ffd3a8 0,transparent 60%),
radial-gradient(900px 600px at 95% 10%,#ffb3a1 0,transparent 55%),
radial-gradient(1000px 800px at 60% 100%,#ffe2a6 0,transparent 60%),
radial-gradient(700px 500px at 0% 90%,#f7b7c8 0,transparent 55%),#fbe9da}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--ink:#f6e8dc;--muted:#c9ab98;
--panel:rgba(40,24,22,.55);--edge:rgba(255,220,190,.14);--shadow:0 10px 40px rgba(0,0,0,.45);
--accent:#ff9a5c;--accent2:#ffc36b;--ok:#8fd28a;--warn:#ffcf5c;--bad:#ff7a6e;
--track:rgba(255,230,210,.12);--pill:rgba(255,235,220,.08);--pill-on:#ffe3cc;--pill-on-ink:#2b1d16;
--bg:radial-gradient(1200px 700px at 8% 0%,#5a2a1c 0,transparent 60%),
radial-gradient(900px 600px at 95% 10%,#4a1f33 0,transparent 55%),
radial-gradient(1000px 800px at 60% 100%,#55361a 0,transparent 60%),#1d1210}}
:root[data-theme=dark]{--ink:#f6e8dc;--muted:#c9ab98;--panel:rgba(40,24,22,.55);
--edge:rgba(255,220,190,.14);--shadow:0 10px 40px rgba(0,0,0,.45);--accent:#ff9a5c;
--accent2:#ffc36b;--ok:#8fd28a;--warn:#ffcf5c;--bad:#ff7a6e;--track:rgba(255,230,210,.12);
--pill:rgba(255,235,220,.08);--pill-on:#ffe3cc;--pill-on-ink:#2b1d16;
--bg:radial-gradient(1200px 700px at 8% 0%,#5a2a1c 0,transparent 60%),
radial-gradient(900px 600px at 95% 10%,#4a1f33 0,transparent 55%),
radial-gradient(1000px 800px at 60% 100%,#55361a 0,transparent 60%),#1d1210}
*{box-sizing:border-box}
html{background:var(--bg);background-attachment:fixed;min-height:100%}
body{margin:0;min-height:100vh;color:var(--ink);background:transparent;
font:15px/1.5 "Segoe UI",system-ui,-apple-system,Roboto,sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:24px 16px 48px}
header{display:flex;flex-wrap:wrap;gap:12px 24px;align-items:center;justify-content:space-between;
margin-bottom:18px}
h1{font-size:26px;margin:0;letter-spacing:-.01em}
h2{font-size:18px;margin:0 0 12px}
.sub{color:var(--muted);font-size:13px}
nav{display:flex;flex-wrap:wrap;gap:6px;padding:6px;border-radius:999px;background:var(--panel);
border:1px solid var(--edge);backdrop-filter:blur(16px) saturate(140%);
-webkit-backdrop-filter:blur(16px) saturate(140%);box-shadow:var(--shadow)}
nav a,nav button{border:0;font:inherit;font-size:13px;padding:6px 14px;border-radius:999px;
color:var(--ink);background:transparent;text-decoration:none;cursor:pointer}
nav a.on{background:var(--pill-on);color:var(--pill-on-ink)}
.panel{background:var(--panel);border:1px solid var(--edge);border-radius:22px;padding:20px;
margin-bottom:18px;backdrop-filter:blur(18px) saturate(140%);
-webkit-backdrop-filter:blur(18px) saturate(140%);box-shadow:var(--shadow)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:12px}
.tile{padding:14px 16px;border-radius:18px;background:var(--pill);border:1px solid var(--edge)}
.tile .k{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.06em}
.tile .v{font-size:22px;font-weight:650;margin-top:2px;font-variant-numeric:tabular-nums}
.tile.hi .v{color:var(--accent)}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{padding:7px 8px;text-align:left;border-bottom:1px solid var(--track);vertical-align:top}
th{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
td.id{white-space:nowrap}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.sev{display:inline-block;padding:1px 9px;border-radius:999px;font-size:11px;font-weight:600;
color:#fff}
.sev.error{background:var(--bad)}.sev.warning{background:var(--warn);color:#2b1d16}
.sig-above{color:var(--bad);font-weight:600}.sig-below{color:var(--ok);font-weight:600}
.note{color:var(--muted);font-size:13px;margin:0 0 10px}
.mono{font-family:Consolas,"Cascadia Mono",ui-monospace,monospace;font-size:12px}
.detail{color:var(--muted);font-size:12px}
.filters{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px}
.filters button{border:1px solid var(--edge);background:var(--pill);color:var(--ink);
border-radius:999px;padding:4px 12px;font:inherit;font-size:12px;cursor:pointer}
.filters button.on{background:var(--pill-on);color:var(--pill-on-ink)}
svg text{fill:var(--ink);font:12px "Segoe UI",system-ui,sans-serif}
svg .muted{fill:var(--muted)}
.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:12px;color:var(--muted);margin-top:8px}
.sw{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:5px;
vertical-align:-1px}
footer{color:var(--muted);font-size:12px;text-align:center;margin-top:24px}
@media (max-width:640px){h1{font-size:21px}.tile .v{font-size:20px}}
.line{fill:none;stroke:var(--accent);stroke-width:1.8}
.lim{fill:none;stroke:var(--bad);stroke-width:1.3;stroke-dasharray:5 3}
.ctr{stroke:var(--muted);stroke-width:1.2}
.axis{stroke:var(--track);stroke-width:1}
.band{fill:var(--accent2);opacity:.12}
.dot{fill:var(--accent)}.dot.sig{fill:var(--bad)}
.ci{stroke:var(--muted);stroke-width:2}
.ref{stroke:var(--bad);stroke-width:1;stroke-dasharray:4 3}
.chartbox{margin-bottom:14px}
.chartbox h3{font-size:14px;margin:0 0 4px}
.scroll>svg{display:block;min-width:640px}
"""

JS = """
(function(){
var p=new URLSearchParams(location.search),t=p.get('theme');
if(t==='dark'||t==='light'){document.documentElement.setAttribute('data-theme',t);}
var tabs=['overview','rates','sir','spc','flags'];
function show(id){if(tabs.indexOf(id)<0)id='overview';
tabs.forEach(function(x){var s=document.getElementById(x);if(s)s.hidden=(x!==id);
var a=document.querySelector('nav a[href="#'+x+'"]');if(a)a.classList.toggle('on',x===id);});}
window.addEventListener('hashchange',function(){show(location.hash.slice(1));});
show(location.hash.slice(1));window.scrollTo(0,0);
setTimeout(function(){window.scrollTo(0,0);},0);
document.getElementById('theme').addEventListener('click',function(){
var r=document.documentElement,d=r.getAttribute('data-theme');
var dark=d?d==='dark':matchMedia('(prefers-color-scheme: dark)').matches;
r.setAttribute('data-theme',dark?'light':'dark');});
function wire(box,table,attr){document.querySelectorAll(box+' button').forEach(function(b){
b.addEventListener('click',function(){var r=b.getAttribute('data-k');
document.querySelectorAll(box+' button').forEach(function(x){x.classList.toggle('on',x===b);});
document.querySelectorAll(table+' tbody tr').forEach(function(tr){
tr.hidden=!(r==='all'||tr.getAttribute(attr)===r);});});});}
wire('#rfilter','#flagtable','data-rule');
})();
"""


def _e(v: object) -> str:
    return escape(str(v), quote=True)


def _tile(k: str, v: str, hi: bool = False) -> str:
    return (f'<div class="tile{" hi" if hi else ""}"><div class="k">{_e(k)}</div>'
            f'<div class="v">{_e(v)}</div></div>')


def _rows(cells: list[list[str]], left: int = 1) -> str:
    return "".join("<tr>" + "".join(
        f'<td class="{"" if i < left else "n"}">{_e(c)}</td>' for i, c in enumerate(r)) + "</tr>"
        for r in cells)


def _table(headers: list[str], cells: list[list[str]], left: int = 1) -> str:
    head = "".join(f'<th scope="col" class="{"" if i < left else "n"}">{_e(h)}</th>'
                   for i, h in enumerate(headers))
    return (f'<div class="scroll"><table><thead><tr>{head}</tr></thead>'
            f"<tbody>{_rows(cells, left)}</tbody></table></div>")


def _tiles(an: Analysis) -> str:
    t = an.totals
    sc = spc_counts(an)
    by = {r.etype: r for r in an.hospital}
    items = [
        ("Events counted", f"{t['events_counted']:,}", False),
        ("Present on admission", f"{t['events_poa_excluded']:,}", False),
        ("CLABSI rate", num(by["CLABSI"].rate), True),
        ("CAUTI rate", num(by["CAUTI"].rate), True),
        ("VAE rate", num(by["VAE"].rate), True),
        ("C. diff rate", num(by["CDIFF"].rate), False),
        ("MRSA rate", num(by["MRSA"].rate), False),
        ("Units / months", f"{t['units']} / {t['months']}", False),
        ("Charts with a signal", f"{sc['with_monitoring_signal']} of {sc['computed']}", True),
        ("Flags", f"{t['flags']:,}", False),
    ]
    return "".join(_tile(k, v, hi) for k, v, hi in items)


def _axis_max(c: Chart) -> float:
    top = max([p.value for p in c.points] + [p.ucl for p in c.points] + [1e-9])
    return top * 1.1


def control_chart(c: Chart) -> str:
    """One u-chart or g-chart as inline SVG; baseline months are shaded, signals are red."""
    title = chart_name(c)
    if not c.computed:
        return f'<p class="note">{_e(title)}: not computed. {_e(c.note)}.</p>'
    pts = c.points
    w, h, left, right, top, bottom = 1080, 250, 52, 16, 26, 34
    pw, ph = w - left - right, h - top - bottom
    ymax = _axis_max(c)
    n = len(pts)

    def x(i: int) -> float:
        return left + (pw * i / (n - 1) if n > 1 else pw / 2)

    def y(v: float) -> float:
        return top + ph * (1 - v / ymax)

    unit = "days between events" if c.kind == "g" else (
        "per 10,000 patient days" if c.scale == 10000 else "per 1,000 device days")
    flagged = c.monitoring_signals
    # Signals are named in text as well as drawn in red, so colour is not the only cue.
    listed = "; ".join(f"{p.label} ({', '.join(f'{r} {s}' for r, s in p.signals)})"
                       for p in flagged)
    sig = (f" {len(flagged)} signal{'s' if len(flagged) != 1 else ''} after the baseline: "
           f"{listed}." if flagged else "")
    label = f"{title}, {n} points.{sig or ' No signals after the baseline.'}"
    parts = [f'<div class="scroll"><svg viewBox="0 0 {w} {h}" width="100%" role="img" '
             f'aria-label="{_e(label)}" xmlns="http://www.w3.org/2000/svg">']
    base_idx = [i for i, p in enumerate(pts) if p.baseline]
    if base_idx:
        x0, x1 = x(base_idx[0]), x(base_idx[-1])
        parts.append(f'<rect class="band" x="{x0:.1f}" y="{top}" width="{max(x1 - x0, 2):.1f}" '
                     f'height="{ph}"><title>baseline period</title></rect>')
    for k in range(5):
        v = ymax * k / 4
        parts.append(f'<line class="axis" x1="{left}" x2="{w - right}" y1="{y(v):.1f}" '
                     f'y2="{y(v):.1f}"/><text class="muted" x="{left - 6}" y="{y(v) + 4:.1f}" '
                     f'text-anchor="end">{v:.1f}</text>')
    step = max(1, n // 8)
    for i in range(0, n, step):
        parts.append(f'<text class="muted" x="{x(i):.1f}" y="{h - 14}" text-anchor="middle">'
                     f'{_e(pts[i].label[2:] if c.kind == "u" else pts[i].label[2:7])}</text>')

    def stepline(vals: list[float], cls: str) -> str:
        d = "M" + " L".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(vals))
        return f'<path class="{cls}" d="{d}"/>'

    parts.append(stepline([p.ucl for p in pts], "lim"))
    if any(p.lcl > 0 for p in pts):
        parts.append(stepline([p.lcl for p in pts], "lim"))
    parts.append(f'<line class="ctr" x1="{left}" x2="{w - right}" y1="{y(c.center):.1f}" '
                 f'y2="{y(c.center):.1f}"/>')
    parts.append(stepline([p.value for p in pts], "line"))
    for i, p in enumerate(pts):
        cls = "dot sig" if p.signals else "dot"
        tip = f"{p.label}: {p.value:.2f}"
        if p.signals:
            tip += f" ({signal_text(p, c)})"
        parts.append(f'<circle class="{cls}" cx="{x(i):.1f}" cy="{y(p.value):.1f}" '
                     f'r="{4 if p.signals else 2.6}"><title>{_e(tip)}</title></circle>')
    parts.append(f'<text class="muted" x="{left}" y="12">{_e(unit)}</text></svg></div>')
    note = (f"center {c.center:.2f}, limits {c.points[0].lcl:.2f} to {c.points[0].ucl:.2f} "
            f"({c.baseline[0]:%Y-%m} to {c.baseline[1]:%Y-%m} baseline shaded)"
            if c.kind == "g" else
            f"center {c.center:.2f}; limits are drawn per month because exposure changes; "
            f"baseline {c.baseline[0]:%Y-%m} to {c.baseline[1]:%Y-%m} is shaded")
    return (f'<div class="chartbox"><h3>{_e(title)}</h3>{"".join(parts)}'
            f'<p class="note">{_e(note)}.{_e(sig)}</p></div>')


def sir_chart(rows: list[SirRow]) -> str:
    """Dot and whisker plot of SIR with its interval; unreliable rows are left out."""
    rows = [r for r in rows if r.reliable and r.sir is not None and r.ci_high is not None]
    if not rows:
        return '<p class="note">No SIR with a predicted count of at least the minimum.</p>'
    left, plot_w, bh = 190, 820, 22
    width, height = left + plot_w + 30, 26 + bh * len(rows)
    top = max(2.0, max(r.ci_high or 0 for r in rows) * 1.05)

    def x(v: float) -> float:
        return left + plot_w * min(v, top) / top

    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" '
             'aria-label="SIR with interval by unit and event" '
             'xmlns="http://www.w3.org/2000/svg">',
             f'<line class="ref" x1="{x(1):.1f}" x2="{x(1):.1f}" y1="14" y2="{height - 4}"/>',
             f'<text class="muted" x="{x(1):.1f}" y="10" text-anchor="middle">SIR 1.0</text>']
    for i, r in enumerate(rows):
        yy = 24 + i * bh
        cls = "dot sig" if r.signal == "above" else "dot"
        label = f"{r.key} {EVENT_LABELS[r.etype]}"
        tip = (f"{label}: observed {r.observed}, predicted {r.predicted:.2f}, SIR "
               f"{num(r.sir)} ({num(r.ci_low)} to {num(r.ci_high)})")
        parts.append(
            f'<text x="{left - 8}" y="{yy + 4}" text-anchor="end">{_e(label)}</text>'
            f'<line class="ci" x1="{x(r.ci_low or 0):.1f}" x2="{x(r.ci_high or 0):.1f}" '
            f'y1="{yy}" y2="{yy}"/><circle class="{cls}" cx="{x(r.sir or 0):.1f}" cy="{yy}" '
            f'r="4"><title>{_e(tip)}</title></circle>')
    parts.append("</svg>")
    return f'<div class="scroll">{"".join(parts)}</div>'


def headline_charts(an: Analysis) -> list[Chart]:
    """Charts with a signal after the baseline first, then the hospital-wide u-charts."""
    sig = [c for c in an.u_charts if c.computed and c.monitoring_signals]
    allu = [c for c in an.u_charts if c.computed and c.scope == ALL_UNITS]
    out: list[Chart] = []
    for c in [*sig, *allu]:
        if c not in out:
            out.append(c)
    return out[:2]


def _rate_table(rows: list[RateRow], name: str, confidence: float) -> str:
    cells = [[r.key, *rate_line(r)] for r in rows if r.events or r.exposure]
    return _table([name, *rate_headers(confidence)], cells, 2)


def _trend_table(an: Analysis) -> str:
    cells = [[label, *(num(r.rate) for r in rows)] for label, rows in an.quarterly]
    return _table(["Quarter", *(EVENT_LABELS[e] for e in EVENT_TYPES)], cells)


def _dur_table(an: Analysis) -> str:
    units = [*sorted({d.key for d in an.utilization if d.key != ALL_UNITS}), ALL_UNITS]
    by = {(d.key, d.device): d for d in an.utilization}
    devs = sorted({d.device for d in an.utilization})
    names = {"central_line_days": "Central line", "urinary_catheter_days": "Urinary catheter",
             "ventilator_days": "Ventilator"}
    cells = [[u, *(num(by[(u, f)].ratio, 3) for f in devs)] for u in units]
    return _table(["Unit", *(names[f] for f in devs)], cells)


def _signal_table(an: Analysis) -> str:
    cells = [[chart_name(c), p.label, num(p.value), f"{num(p.lcl)} to {num(p.ucl)}",
              signal_text(p, c)] for c, p in monitoring_signals(an)]
    if not cells:
        return '<p class="note">No signals after the baseline.</p>'
    return _table(["Chart", "Point", "Value", "Limits", "Signal"], cells, 2)


def _g_table(an: Analysis) -> str:
    cells = []
    for c in an.g_charts:
        last = f"{c.last_event}" if c.last_event else "-"
        cells.append([c.scope, EVENT_LABELS[c.etype], "yes" if c.computed else "no",
                      f"{c.baseline_events}", num(c.center, 1) if c.computed else "-",
                      last, str(len(c.monitoring_signals)), c.note])
    return _table(["Scope", "Event", "Computed", "Baseline events", "Mean days between",
                   "Last event", "Signals", "Note"], cells, 2)


def _rule_table(an: Analysis) -> str:
    rows = []
    for rule, (title, sev) in RULES.items():
        n = sum(1 for f in an.flags if f.rule == rule)
        rows.append(f'<tr><td class="mono">{rule}</td><td>{_e(title)}</td>'
                    f'<td><span class="sev {sev}">{sev}</span></td>'
                    f'<td class="n">{n}</td></tr>')
    return ('<div class="scroll"><table><thead><tr><th scope="col">Rule</th>'
            '<th scope="col">What</th><th scope="col">Severity</th>'
            f'<th scope="col" class="n">Flags</th></tr></thead><tbody>{"".join(rows)}</tbody>'
            "</table></div>")


def _flag_table(an: Analysis) -> str:
    rules = sorted({f.rule for f in an.flags})
    buttons = '<button class="on" data-k="all">All</button>' + "".join(
        f'<button data-k="{r}">{r}</button>' for r in rules)
    rows = "".join(
        f'<tr data-rule="{f.rule}"><td class="mono id">{_e(f.id)}</td>'
        f'<td><span class="sev {f.severity}">{f.severity}</span></td>'
        f'<td>{_e(RULES[f.rule][0])}</td><td class="mono">{_e(f.source)}:{f.row}</td>'
        f'<td class="mono">{_e(f.subject)}</td><td class="detail">{_e(f.message)}</td></tr>'
        for f in an.flags)
    return (f'<div class="filters" id="rfilter">{buttons}</div><div class="scroll">'
            '<table id="flagtable"><thead><tr><th scope="col">ID</th><th scope="col">Severity'
            '</th><th scope="col">Flag</th><th scope="col">Where</th><th scope="col">Subject'
            '</th><th scope="col">Detail</th></tr>'
            f'</thead><tbody>{rows}</tbody></table></div>')


def _legend() -> str:
    return ('<div class="legend"><span><i class="sw" style="background:var(--accent)"></i>'
            'rate</span><span><i class="sw" style="background:var(--bad)"></i>limit or signal'
            '</span><span><i class="sw" style="background:var(--accent2)"></i>baseline</span>'
            '</div>')


def to_html(an: Analysis) -> str:
    t = an.totals
    span = f"{an.first:%Y-%m} to {an.last:%Y-%m}" if an.first and an.last else "no usable months"
    sub = (f"As of {an.as_of} &middot; {span} &middot; {t['units']} units &middot; "
           f"{t['events_read']:,} events read")
    title = f"HAI rates: {an.org}"
    head = headline_charts(an)
    ucharts = [c for c in an.u_charts if c.scope == ALL_UNITS or c.monitoring_signals]
    sir_rows = [r for r in an.sir if r.key == ALL_UNITS or r.reliable]
    pol = an.policy
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)}</title>
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
<header>
<div><h1>{_e(title)}</h1><div class="sub">{sub}</div></div>
<nav aria-label="Sections"><a href="#overview" class="on">Overview</a>
<a href="#rates">Rates</a><a href="#sir">SIR</a><a href="#spc">Control charts</a>
<a href="#flags">Flags</a>
<button id="theme" type="button" aria-label="Toggle theme">Theme</button></nav>
</header>
<main>
<section id="overview">
<div class="panel"><p class="note">{_e(NOTE)}</p><div class="tiles">{_tiles(an)}</div></div>
<div class="panel"><h2>Control charts to look at first</h2>
{"".join(control_chart(c) for c in head)}{_legend()}</div>
<div class="panel"><h2>Hospital rates</h2>
<p class="note">Device-associated events per 1,000 device days of the matching device; C. diff
and MRSA bacteremia per 10,000 patient days. Intervals are {pol.method}
{pol.confidence:.0%} Poisson.</p>{_rate_table(an.hospital, "Scope", pol.confidence)}</div>
</section>
<section id="rates">
<div class="panel"><h2>By unit</h2>{_rate_table(an.unit_rates, "Unit", pol.confidence)}</div>
<div class="panel"><h2>By unit type</h2>{_rate_table(an.type_rates, "Type", pol.confidence)}</div>
<div class="panel"><h2>Device utilization ratio</h2>
<p class="note">Device days divided by patient days.</p>{_dur_table(an)}</div>
<div class="panel"><h2>Quarterly trend</h2>{_trend_table(an)}</div>
</section>
<section id="sir">
<div class="panel"><h2>Standardized infection ratio</h2>
<p class="note">Observed events divided by predicted events, with a {pol.method}
{pol.confidence:.0%} interval. Predicted rates are illustrative, not NHSN baselines. Rows
with a predicted count under {pol.min_predicted:g} are listed but not plotted: do not
interpret them.</p>{sir_chart(sir_rows)}
{_table(SIR_HEADERS, [sir_line(r) for r in an.sir], 2)}</div>
</section>
<section id="spc">
<div class="panel"><h2>u-charts</h2>
{"".join(control_chart(c) for c in ucharts)}{_legend()}</div>
<div class="panel"><h2>Special-cause signals after the baseline ({len(monitoring_signals(an))})
</h2><p class="note">Rules: point outside {pol.limit_sigma:g} sigma limits; {pol.run_length}
in a row on one side; {pol.trend_length} rising or falling; 2 of 3 beyond {pol.warn_sigma:g}
sigma.</p>{_signal_table(an)}</div>
<div class="panel"><h2>g-charts (days between events)</h2>{_g_table(an)}
{"".join(control_chart(c) for c in an.g_charts if c.computed and c.scope == ALL_UNITS)}</div>
</section>
<section id="flags"><div class="panel"><h2>Data-quality flags ({len(an.flags)})</h2>
{_rule_table(an)}</div><div class="panel"><h2>Flagged rows</h2>{_flag_table(an)}</div>
</section>
</main>
<footer>hai-rates {__version__}. Synthetic data only. Modeled on NHSN-style surveillance
definitions; flags are for review.</footer>
</div>
<script>{JS}</script>
</body>
</html>
"""
