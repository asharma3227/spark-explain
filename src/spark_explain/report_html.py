"""Self-contained HTML reports: one analysis, or a dashboard of many (``--each``).

The pages need nothing from the network: styles and the small tooltip script
are inline, so a report can be attached to a ticket or published as a CI
artifact. Everything taken from a log is escaped. Colours follow the system
setting (light or dark), and status is always an icon and a word, never
colour alone.
"""

from __future__ import annotations

import html
import json
from typing import Iterable

from . import __version__
from .analysis import Analysis
from .batch import LogResult, group_causes
from .matcher import Explained, MatchResult
from .report import MAX_FRAMES, STATUS_EXPLAINED, STATUS_NO_FAILURE, STATUS_UNEXPLAINED, status

_STATUS = {
    STATUS_EXPLAINED: ("good", "\u2713", "Explained"),
    STATUS_UNEXPLAINED: ("warning", "!", "Not in the catalog"),
    STATUS_NO_FAILURE: ("neutral", "\u2013", "No failure found"),
}

_CSS = """
.sx{color-scheme:light;--surface:#ffffff;--plane:#f9f9f9;--ink:#191919;--ink-2:#666666;--grid:#e7e7e7;
 --axis:#c2c2c2;--ring:rgba(11,11,11,.10);--bar:#257de0;--good:#0aac23;--warning:#fbb315;--neutral:#c2c2c2;
 --link:#1b64be;--code:#f3f3f3}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .sx{color-scheme:dark;--surface:#191919;
 --plane:#0b0b0b;--ink:#efefef;--ink-2:#9c9c9c;--grid:#303030;--axis:#474747;--ring:rgba(255,255,255,.10);
 --bar:#338ced;--neutral:#474747;--link:#84b9f3;--code:#242424}}
:root[data-theme="dark"] .sx{color-scheme:dark;--surface:#191919;--plane:#0b0b0b;--ink:#efefef;--ink-2:#9c9c9c;
 --grid:#303030;--axis:#474747;--ring:rgba(255,255,255,.10);--bar:#338ced;--neutral:#474747;--link:#84b9f3;--code:#242424}
body{margin:0}
.sx{font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--plane);color:var(--ink);
 min-height:100vh;padding:24px 16px;box-sizing:border-box}
.sx main{max-width:1040px;margin:0 auto}
.sx h1{font-size:20px;margin:0 0 4px}.sx h2{font-size:16px;margin:0 0 12px}.sx h3{font-size:14px;margin:16px 0 6px}
.sx .sub{color:var(--ink-2);margin:0 0 20px}
.sx .card{background:var(--surface);border-radius:8px;box-shadow:0 0 0 1px var(--ring);padding:16px 20px;margin:0 0 16px}
.sx code,.sx pre{font:12px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace;background:var(--code);border-radius:4px}
.sx code{padding:1px 4px}.sx pre{padding:10px 12px;overflow-x:auto;margin:8px 0 0}
.sx a{color:var(--link)}
.sx .chip{display:inline-flex;align-items:center;gap:6px;font-weight:600;font-size:13px}
.sx .chip i{font-style:normal;display:inline-grid;place-items:center;width:18px;height:18px;border-radius:50%;
 font-size:12px;color:#fff;background:var(--neutral)}
.sx .chip.good i{background:var(--good)}.sx .chip.warning i{background:var(--warning);color:#0b0b0b}
.sx .meta{color:var(--ink-2);font-size:13px}
.sx .tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:16px;margin:0 0 16px}
.sx .tile{background:var(--surface);border-radius:8px;box-shadow:0 0 0 1px var(--ring);padding:14px 18px}
.sx .tile .label{color:var(--ink-2);font-size:13px}.sx .tile .value{font-size:32px;font-weight:600;line-height:1.2}
.sx table{border-collapse:collapse;width:100%;font-size:13px}
.sx th,.sx td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--grid);vertical-align:top}
.sx th{color:var(--ink-2);font-weight:600;font-size:12px}
.sx td.num{font-variant-numeric:tabular-nums;text-align:right}
.sx .bars{display:grid;grid-template-columns:minmax(160px,34%) 1fr;gap:8px 12px;align-items:center}
.sx .bars .name{font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.sx .bars .name b{font-weight:600}
.sx .track{position:relative;display:flex;align-items:center;gap:6px;min-height:28px;border-left:1px solid var(--axis);
 cursor:default;outline:none}
.sx .track:focus-visible{box-shadow:0 0 0 2px var(--link);border-radius:2px}
.sx .bar{height:20px;background:var(--bar);border-radius:0 4px 4px 0;min-width:2px}
.sx .track:hover .bar,.sx .track:focus .bar{filter:brightness(1.12)}
.sx .bars .val{font-variant-numeric:tabular-nums;font-size:13px}
.sx .tip{position:fixed;pointer-events:none;background:var(--surface);color:var(--ink);box-shadow:0 0 0 1px var(--ring),
 0 4px 16px rgba(0,0,0,.16);border-radius:6px;padding:8px 10px;font-size:12px;max-width:420px;display:none;z-index:2}
.sx .tip strong{font-size:13px}.sx .tip ul{margin:4px 0 0;padding-left:16px}
.sx footer{color:var(--ink-2);font-size:12px;margin-top:20px}
"""

# One tooltip for the bar chart. Text goes in with textContent only.
_SCRIPT = """
(function(){
  var tip=document.querySelector('.sx .tip');if(!tip)return;
  function show(el,x,y){
    tip.replaceChildren();
    var s=document.createElement('strong');s.textContent=el.dataset.value+' '+el.dataset.unit;tip.appendChild(s);
    tip.appendChild(document.createTextNode(' '+el.dataset.name));
    var ul=document.createElement('ul');
    JSON.parse(el.dataset.logs).forEach(function(n){var li=document.createElement('li');li.textContent=n;ul.appendChild(li);});
    tip.appendChild(ul);tip.style.display='block';
    var w=tip.offsetWidth,h=tip.offsetHeight;
    tip.style.left=Math.min(x+12,window.innerWidth-w-8)+'px';tip.style.top=Math.max(8,y-h-12)+'px';
  }
  document.querySelectorAll('.sx .track').forEach(function(el){
    el.addEventListener('pointermove',function(e){show(el,e.clientX,e.clientY);});
    el.addEventListener('pointerleave',function(){tip.style.display='none';});
    el.addEventListener('focus',function(){var r=el.getBoundingClientRect();show(el,r.left+40,r.top);});
    el.addEventListener('blur',function(){tip.style.display='none';});
  });
})();
"""


def _e(text: object) -> str:
    return html.escape(str(text), quote=True)


def _page(title: str, body: Iterable[str], script: bool = False) -> str:
    parts = [
        "<!doctype html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        f"<title>{_e(title)}</title>",
        f"<style>{_CSS}</style></head>",
        '<body><div class="sx"><main>',
        *body,
        f"<footer>spark-explain {_e(__version__)}</footer>",
        "</main>",
    ]
    if script:
        parts += ['<div class="tip" role="tooltip"></div>', f"<script>{_SCRIPT}</script>"]
    parts.append("</div></body></html>")
    return "\n".join(parts) + "\n"


def _chip(state: str) -> str:
    tone, icon, label = _STATUS[state]
    return f'<span class="chip {tone}"><i aria-hidden="true">{icon}</i>{_e(label)}</span>'


def _known_issue(match: MatchResult) -> list[str]:
    entry = match.entry
    out = [
        '<section class="card">',
        f"<h2>{_e(entry.id)} \u00b7 {_e(entry.title)}</h2>",
        f'<p class="meta">Category: {_e(entry.category)}</p>',
        f"<p>{_e(match.explanation)}</p>",
    ]
    if match.causes:
        out += ["<h3>Likely causes</h3>", "<ul>", *(f"<li>{_e(c)}</li>" for c in match.causes), "</ul>"]
    out += ["<h3>What to try</h3>", "<ol>", *(f"<li>{_e(f)}</li>" for f in match.fixes), "</ol>"]
    if entry.docs:
        links = (f'<li><a href="{_e(url)}">{_e(url)}</a></li>' for url in entry.docs)
        out += ["<h3>Read more</h3>", "<ul>", *links, "</ul>"]
    out.append("</section>")
    return out


def render_html(analysis: Analysis, explained: list[Explained], top: int = 5) -> str:
    """One analysis as a page: the root cause, its catalog entry and the other findings."""
    state = status(explained)
    what = analysis.sources[0] if len(analysis.sources) == 1 else f"{len(analysis.sources)} logs"
    body = [
        "<h1>spark-explain report</h1>",
        f'<p class="sub">{_e(what)} \u00b7 {analysis.line_count:,} lines</p>',
    ]
    if not explained:
        body += ['<section class="card">', _chip(state), "<p>No exceptions, container kills or stage failures in the log.</p>",
                 "</section>"]
        return _page("spark-explain: no failure found", body)
    root = explained[0]
    f = root.finding
    body += ['<section class="card">', _chip(state), "<h2 style=\"margin-top:10px\">Root cause</h2>",
             f"<p><code>{_e(f.title)}</code></p>", f'<p class="meta">at {_e(f.line.where)}'
             + (f", seen {f.count} times" if f.count > 1 else "") + "</p>"]
    if len(f.chain) > 1:
        body.append('<p class="meta">via ' + " \u2192 ".join(f"<code>{_e(r.short_type)}</code>" for r in f.chain) + "</p>")
    if f.error_class:
        state_txt = f" (SQLSTATE <code>{_e(f.sqlstate)}</code>)" if f.sqlstate else ""
        body.append(f'<p class="meta">error class <code>{_e(f.error_class)}</code>{state_txt}</p>')
    frames = f.record.frames[:MAX_FRAMES] if f.record is not None else []
    if frames:
        frames_text = _e("\n".join(frames))
        body += ["<details><summary>Top frames</summary>", f"<pre>{frames_text}</pre>", "</details>"]
    body.append("</section>")
    if root.best:
        body += _known_issue(root.best)
    else:
        body += ['<section class="card"><p>No catalog entry matches this failure yet. Draft one with '
                 "<code>spark-explain catalog new</code>.</p></section>"]
    others = explained[1 : 1 + top]
    if others:
        body += ['<section class="card">', "<h2>Other findings</h2>", "<table>",
                 "<thead><tr><th>Finding</th><th>Where</th><th>Known issue</th></tr></thead><tbody>"]
        for item in others:
            known = f"{_e(item.best.entry.id)}: {_e(item.best.entry.title)}" if item.best else ""
            body.append(f"<tr><td><code>{_e(item.finding.title)}</code></td><td>{_e(item.finding.line.where)}</td>"
                        f"<td>{known}</td></tr>")
        body += ["</tbody></table>", "</section>"]
    title = root.best.entry.title if root.best else "unknown failure"
    return _page(f"spark-explain: {title}", body)


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def render_each_html(results: list[LogResult]) -> str:
    """The --each dashboard: counts, a bar chart of logs per root cause, and every log."""
    failed = sum(r.status != STATUS_NO_FAILURE for r in results)
    known = sum(r.status == STATUS_EXPLAINED for r in results)
    body = [
        "<h1>spark-explain dashboard</h1>",
        f'<p class="sub">{_plural(len(results), "log")}, each analysed on its own</p>',
        '<div class="tiles">',
        f'<div class="tile"><div class="label">Logs</div><div class="value">{len(results)}</div></div>',
        f'<div class="tile"><div class="label">With a failure</div><div class="value">{failed}</div></div>',
        f'<div class="tile"><div class="label">Explained by the catalog</div><div class="value">{known}</div></div>',
        "</div>",
    ]
    causes = group_causes(results)
    if causes:
        most = max(len(c.sources) for c in causes)
        body += ['<section class="card">', "<h2>Logs per root cause</h2>",
                 '<div class="bars" role="list" aria-label="Logs per root cause">']
        for c in causes:
            n = len(c.sources)
            label = f"<b>{_e(c.entry_id)}</b> {_e(c.title)}" if c.entry_id else f"<b>unknown</b> {_e(c.title)}"
            name = f"{c.entry_id} {c.title}" if c.entry_id else c.title
            logs = json.dumps(c.sources, ensure_ascii=False)
            body += [
                f'<div class="name" title="{_e(name)}">{label}</div>',
                f'<div class="track" role="listitem" tabindex="0" aria-label="{_e(name)}: {_plural(n, "log")}" '
                f'data-name="{_e(name)}" data-value="{n}" data-unit="{"log" if n == 1 else "logs"}" data-logs="{_e(logs)}">'
                f'<div class="bar" style="width:{max(n / most * 88, 1):.1f}%"></div><span class="val">{n}</span></div>',
            ]
        body += ["</div>", "</section>"]
    body += ['<section class="card">', "<h2>Every log</h2>", "<table>",
             "<thead><tr><th>Log</th><th>Status</th><th>Root cause</th><th>Known issue</th><th class=\"num\">Lines</th>"
             "</tr></thead><tbody>"]
    for r in results:
        root = r.root
        cause = f"<code>{_e(root.finding.title)}</code>" if root else ""
        issue = f"{_e(root.best.entry.id)}: {_e(root.best.entry.title)}" if root and root.best else ""
        body.append(f"<tr><td>{_e(r.source)}</td><td>{_chip(r.status)}</td><td>{cause}</td><td>{issue}</td>"
                    f'<td class="num">{r.analysis.line_count:,}</td></tr>')
    body += ["</tbody></table>", "</section>"]
    heading = f"{failed} of {_plural(len(results), 'log')} failed" if failed else "no failure"
    return _page(f"spark-explain: {heading}", body, script=bool(causes))
