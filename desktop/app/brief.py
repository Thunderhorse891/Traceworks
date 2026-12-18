"""Offline, printable review of explicitly selected sources. No model or web calls."""

from __future__ import annotations

from datetime import datetime, timezone
from html import escape
import re

from research import Run, SOURCES, STATUS, TOPICS, TOPIC_ID, now, public_url

_STATE = {
    STATUS["FOUND"]: "Results returned",
    STATUS["PARTIAL"]: "Partial",
    STATUS["NOT_FOUND"]: "No results returned",
    STATUS["SKIPPED"]: "Skipped",
    STATUS["BLOCKED"]: "Blocked",
    STATUS["UNAVAILABLE"]: "Unavailable",
    STATUS["ERROR"]: "Error",
}
_DATE_LABELS = {
    "tx": "Charter date",
    "lei": "LEI updated",
    "court": "Filed",
    "news": "Published",
    "federal": "Published",
    "brave": "Reported age",
    "bluesky": "Profile created",
    "mastodon": "Profile created",
    "stack": "Profile created",
}
# These are review prompts only. The desktop search does not complete these steps.
_CHECKS = {
    "Profiles": (
        "Compare the full handle and the site domain.",
        "Look for a link to the profile from an independent public source.",
    ),
    "Business": (
        "Compare the exact registered name, jurisdiction and filing number.",
        "Check the filing date and current status in the original registry.",
    ),
    "Courts": (
        "Verify the court, cause number and parties in the clerk’s index.",
        "Check the latest docket entry and any signed order.",
    ),
    "Property": (
        "Match the parcel identifier to the county appraisal record.",
        "Compare the deed index, recording dates and instrument numbers.",
    ),
}
_DEFAULT = (
    "Open each original record and check its date and context.",
    "Compare independent sources and document any conflicting details.",
)

_CSS = """
* {box-sizing:border-box}
body {margin:0;background:#edf2f4;color:#192f41;font:15px/1.5 'Segoe UI',Arial,sans-serif}
main {max-width:910px;margin:32px auto;padding:40px 56px;background:white;border-top:6px solid #04796f;
      box-shadow:0 4px 22px #192f4110;overflow-wrap:anywhere}
header {border-bottom:1px solid #bdccd1;padding-bottom:17px}
.brand {display:flex;align-items:baseline;justify-content:space-between;gap:12px;flex-wrap:wrap}
.brand strong {color:#006f66;font-size:17px;letter-spacing:-.3px}
h1,h2,h3,p {margin:0}
h1 {font-size:30px;letter-spacing:-.5px;line-height:1.25;margin:4px 0 10px}
h2 {font-size:18px;margin:26px 0 6px;break-after:avoid}
h3 {font-size:17px;line-height:1.3;margin:4px 0 6px;break-after:avoid}
.small,.meta,footer {font-size:13px;color:#4a6171}
.kicker,.source {font-weight:700;font-size:12px;letter-spacing:1.1px;text-transform:uppercase;color:#006f66}
.kicker {margin-top:25px}
.meta {display:flex;gap:5px 20px;flex-wrap:wrap}
.warning {border-left:3px solid #128b7c;padding:9px 14px;margin-top:16px;font-size:14px;background:#f3f9f8}
article {padding:15px 0;border-bottom:1px solid #d6e0e4}
article,aside,tr {break-inside:avoid}
.num {display:inline-block;min-width:28px;color:#576c7a}
.extract,.note {white-space:pre-wrap}
.extract {margin:8px 0}
.note {margin:9px 0;padding:8px 12px;border-left:2px solid #93afa9;background:#f5f8f8}
.note strong {display:block;font-size:12px;color:#125f59}
a {display:block;margin-top:8px;color:#006f66;text-decoration:underline;text-underline-offset:2px;
   font-size:13px;overflow-wrap:anywhere;word-break:break-word}
ul {margin:4px 0 0;padding-left:21px}
li::marker {color:#006f66}
table {border-collapse:collapse;width:100%;font-size:13px;table-layout:fixed}
th,td {text-align:left;vertical-align:top;padding:7px 5px;border-bottom:1px solid #dbe4e8}
th {font-weight:600;background:#f2f6f7;color:#3b5365}
th:first-child {width:7%}
th:nth-child(2) {width:25%}
th:nth-child(3) {width:23%}
th:last-child {width:22%}
footer {border-top:1px solid #b7c7ce;margin-top:24px;padding-top:12px;font-size:12px}
footer p {margin-bottom:5px}
code {font:11px/1.6 Consolas,monospace;word-break:break-all}
@media screen and (max-width:650px) {
  main {margin:0;padding:22px 18px}
  .scroll {overflow:auto}
  table {min-width:580px}
}
@page {size:letter;margin:.58in .65in}
@media print {
  main {margin:0;padding:12px 0 0;box-shadow:none;max-width:none;border-top-width:3px}
  body {background:white;font-size:10pt}
  h1 {font-size:19pt}
  h2 {font-size:13pt;margin:11px 0 3px}
  h3 {font-size:12pt}
  table,.small,.meta,a,.warning {font-size:9pt}
  footer,code {font-size:8pt}
  .kicker {margin-top:12px}
  header {padding-bottom:9px}
  .warning {padding:5px 10px;margin-top:10px}
  article {padding:8px 0}
  .note {padding:5px 10px;margin:6px 0 0}
  .extract {margin:4px 0}
  a {margin-top:5px}
  th,td {padding:4px}
  footer {padding-top:6px;margin-top:10px}
  footer p {margin-bottom:2px}
  .brand,.meta {break-inside:avoid}
  footer p {break-inside:avoid}
  thead {display:table-header-group}
}
"""


def _e(value):
    # Remove nonprinting direction overrides and controls from untrusted labels.
    s = str(value or "")
    return escape("".join(c for c in s if c.isprintable() or c in "\n\t"), quote=True)


def _utc(value):
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo is not None:
            return stamp.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError, OverflowError):
        pass
    return "Unavailable"


def _item(n, item):
    source = item["source"]
    manual = source == "manual"
    label = "Manual entry" if manual else SOURCES.get(source, "Unlisted source")
    meta = [f"{'Recorded' if manual else 'Retrieved'} {_utc(item['when'])} UTC"]
    if item["date"] and not (source == "tx" and item["date"] in item["text"]):
        meta.append(_DATE_LABELS.get(source, "Source date") + " " + _e(item["date"]))
    if item["match"] and not manual:
        meta.append(_e(item["match"]))
    link = item["url"]
    if public_url(link):
        url = _e(link)
        anchor = f'<a href="{url}" referrerpolicy="no-referrer" rel="noreferrer noopener">{url}</a>'
    else:
        anchor = '<p class="small">Link omitted because the URL did not pass validation.</p>'
    excerpt = f'<p class="extract">{_e(item["text"])}</p>' if item["text"] else ""
    note = (
        f'<p class="note"><strong>Reviewer note</strong>{_e(item["note"])}</p>' if item["note"] else ""
    )
    return f"""<article>
<div class="source"><span class="num">{n:02}</span>{_e(label)}</div>
<h3>{_e(item["title"])}</h3>
<div class="meta">{"".join("<span>" + m + "</span>" for m in meta)}</div>
{excerpt}{anchor}{note}
</article>"""


def _coverage(runs):
    if not runs:
        return "<p>No automated source checks were recorded.</p>", ""
    checks, hashes = [], []
    for i, run in enumerate(runs, 1):
        provider = _e(SOURCES.get(run.source, "Unlisted source"))
        status = _e(_STATE.get(run.status, "Unknown"))
        checks.append(
            f"<tr><td>{i:02}</td><td>{provider}</td><td>{status}</td>"
            f"<td>{_e(run.detail)}</td><td>{_utc(run.when)}</td></tr>"
        )
        if re.fullmatch(r"[a-fA-F0-9]{64}", run.digest or ""):
            hashes.append(f"<p><b>{i:02}</b> &nbsp; <code>{run.digest}</code></p>")
    table = f"""<div class="scroll"><table><thead><tr><th>#</th><th>Provider</th><th>Status</th>
<th>Detail</th><th>Checked (UTC)</th></tr></thead><tbody>{"".join(checks)}</tbody></table></div>"""
    audit = ""
    if hashes:
        audit = (
            "<footer><p><strong>Response SHA-256</strong></p>"
            "<p>Numbers correspond to the source checks above. Each digest covers the full "
            "decoded API response, including unselected results. It cannot authenticate "
            "a linked page, a manual entry or this report.</p>" + "".join(hashes) + "</footer>"
        )
    return table, audit


def render(query: str, mode: str, runs: list[Run], saved: list[dict]) -> str:
    """Render a single public search session. Never serialize a Run or its result list."""
    entries = "".join(_item(i, item) for i, item in enumerate(saved, 1))
    if not entries:
        entries = "<p>No sources were selected for this review.</p>"
    table, audit = _coverage(runs)
    checks = list(_CHECKS.get(mode, _DEFAULT))
    topic = TOPICS.get(TOPIC_ID.get(mode), {})
    if mode == "Courts" and "Probate Case Index" in topic.get("sections", []):
        checks.append(
            "For probate, confirm the estate name and filing county in the probate case index."
        )
    if mode == "Property" and "Grantor-Grantee Index" in topic.get("sections", []):
        checks.append("Trace the grantor and grantee across consecutive instruments. Flag any gaps.")
    prompts = "".join("<li>" + _e(item) + "</li>" for item in checks)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>TraceWorks | Source review</title><style>{_CSS}</style></head>
<body><main><header>
<div class="brand"><strong>TraceWorks</strong><span class="small">Source review &nbsp; / &nbsp; Exported {_utc(now())} UTC</span></div>
<p class="kicker">Public search term</p>
<h1>{_e(query) or "No search term entered"}</h1>
<div class="meta"><span>Mode &nbsp; {_e(mode)}</span><span>Selected sources &nbsp; {len(saved)}</span>
<span>Automated checks &nbsp; {len(runs)}</span></div></header>
<p class="warning">A matching name or handle cannot establish identity. An empty, blocked or incomplete
search cannot establish absence. Check the original records before relying on any lead.</p>
<section><h2>Selected sources</h2>{entries}</section>
<aside><h2>Checks for the reviewer</h2><ul>{prompts}</ul></aside>
<section><h2>Automated source checks</h2>{table}</section>
{audit}</main></body></html>"""
