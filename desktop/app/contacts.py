"""Read user-requested public mentions. No account checks, login data or private APIs."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from queue import Empty, Queue
import re
from threading import Thread
from time import monotonic
from urllib.parse import urlencode, urlsplit, unquote

import contact_terms as terms
import providers
import research as r

LABELS = {
    "filings": "Federal Register",
    "archive": "Internet Archive",
    "gh_public": "GitHub public profiles",
    "web": "Brave Search",
}
AGENT = "TraceWorks-Rook/2.1 (public record search; local model potion-base-8M; https://github.com/Thunderhorse891/Traceworks)"
_LIMIT = 8
_OMIT = re.compile(
    r"(?i)\b(?:passwords?|credentials?|data leak|data breach|combos? list|combolist|db dump|breached|pastebin|doxbin)\b"
)
_ADDRESS = re.compile(r"(?i)[\w.%+'-]+@[\w.-]+\.[a-z]{2,}|(?:\+?\d[ .()–-]*){8,}")


@dataclass(frozen=True)
class ContactPlan:
    contact: terms.Term = field(repr=False)
    sources: tuple[str, ...]
    mode: str = "Contact"
    local: bool = False

    @property
    def query(self):
        return self.contact.masked


@dataclass(frozen=True)
class Result:
    rows: tuple = ()
    partial: bool = False


def plan(text):
    contact = terms.parse(text)
    if not contact:
        return None
    sources = ["filings", "archive"]
    if contact.kind == "email":
        sources.insert(0, "gh_public")
    if os.environ.get("ROOK_BRAVE_API_KEY", "").strip():
        sources.insert(0, "web")
    return ContactPlan(contact, tuple(sources))


def _json(url, headers=None):
    obj = json.loads(r.fetch(url, {"User-Agent": AGENT, **(headers or {})}))
    if not isinstance(obj, dict) or any(obj.get(k) for k in ("error", "errors", "errorMessage")):
        raise ValueError("Unexpected provider response")
    return obj


def _list(obj, key):
    rows = obj[key]
    if not isinstance(rows, list) or not all(isinstance(x, dict) for x in rows):
        raise ValueError("Invalid result list")
    return rows


def _text(raw):
    if isinstance(raw, list):
        return " ".join(_text(x) for x in raw[:4] if isinstance(x, str))
    if not isinstance(raw, str):
        return ""
    return providers._clean(raw, 5000)


def _variants(term):
    if term.kind == "phone" and term.value.startswith("+1"):
        digits = term.value[2:]
        return (f"{digits[:3]}-{digits[3:6]}-{digits[6:]}", digits, term.value)
    return term.variants[:3]


def _record(term, source, title, excerpt, url):
    """A provider ranking or a search URL alone is never evidence of a mention."""
    if not r.public_url(url):
        return None
    title = _text(title)
    excerpt = _text(excerpt)
    if not any(terms.matches(term, s) for s in (title, excerpt)):
        return None
    if _OMIT.search(title + " " + excerpt + " " + url):
        return None
    # Federal Register document IDs (YYYY-NNNNN) resemble short phone numbers.
    # Screen query echoes and avoid external links that contain contact details.
    decoded = unquote(url)
    if terms.matches(term, decoded) or "@" in decoded or (source == "web" and _ADDRESS.search(decoded)):
        return None
    clean = _ADDRESS.sub("[contact]", title)
    if terms.matches(term, clean) or "@" in clean or not clean:
        clean = urlsplit(url).hostname
    label = LABELS[source] + " · " + clean[:110]
    return dict(title=label, url=url, text="Exact public mention", source=source)


def _filings(term):
    params = {
        "conditions[term]": '"' + _variants(term)[0] + '"',
        "fields[]": ["title", "html_url", "publication_date", "excerpts"],
        "per_page": _LIMIT,
    }
    data = _json(
        "https://www.federalregister.gov/api/v1/documents.json?" + urlencode(params, doseq=True)
    )
    # A successful zero-hit response can omit "results" entirely.
    # Never interpret a missing count, challenge or nonzero count this way.
    if type(data.get("count")) is not int or data["count"] < 0:
        raise ValueError("Invalid Federal Register result count")
    count = data["count"]
    if count == 0 and "results" not in data:
        return Result()
    entries = _list(data, "results")
    found = []
    partial = count != len(entries)
    for row in entries[:_LIMIT]:
        url = row.get("html_url", "")
        if not isinstance(url, str) or not url.startswith("https://www.federalregister.gov/documents/"):
            partial = True
            continue
        result = _record(term, "filings", row.get("title"), row.get("excerpts"), url)
        if result:
            found.append(result)
        elif not row.get("excerpts"):
            partial = True
    return Result(tuple(found), partial)


def _archive(term):
    query = " OR ".join('description:"' + v + '"' for v in _variants(term))
    params = {
        "q": query,
        "fl[]": ["identifier", "title", "description"],
        "rows": _LIMIT,
        "output": "json",
    }
    data = _json("https://archive.org/advancedsearch.php?" + urlencode(params, doseq=True))["response"]
    docs = _list(data, "docs")
    partial = int(data["numFound"]) != len(docs)
    found = []
    for row in docs[:_LIMIT]:
        key = row.get("identifier", "")
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-][a-zA-Z0-9._-]{0,160}", key):
            partial = True
            continue
        desc = row.get("description")
        if not isinstance(desc, str) or len(desc) > 5000:
            partial = True
        result = _record(term, "archive", row.get("title"), desc, "https://archive.org/details/" + key)
        if result:
            found.append(result)
    return Result(tuple(found), partial)


def _github(term):
    """Only the email field deliberately published on a public profile can qualify."""
    if term.kind != "email":
        raise ValueError("Email required")
    params = {"q": '"' + term.value + '" in:email', "per_page": 2}
    base = "https://api.github.com/"
    data = _json(base + "search/users?" + urlencode(params))
    items = _list(data, "items")
    partial = data.get("incomplete_results") is not False or int(data["total_count"]) != len(items)
    found = []
    for item in items[:2]:
        user = item.get("login", "")
        if not isinstance(user, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}", user):
            partial = True
            continue
        try:
            profile = _json(base + "users/" + user)
        except Exception:
            partial = True
            continue
        if profile.get("login") != user or profile.get("html_url") != "https://github.com/" + user:
            partial = True
            continue
        if str(profile.get("email", "")).casefold() == term.value.casefold():
            found.append(
                dict(
                    title="GitHub · " + user,
                    url="https://github.com/" + user,
                    text="Published email field",
                    source="gh_public",
                )
            )
    return Result(tuple(found), partial)


def _web(term):
    key = os.environ.get("ROOK_BRAVE_API_KEY", "").strip()
    if not key or not key.isascii() or not key.isprintable():
        raise ValueError("Brave key unavailable")
    params = {
        "q": " OR ".join('"' + v + '"' for v in _variants(term)),
        "count": _LIMIT,
        "text_decorations": "false",
    }
    data = _json(
        "https://api.search.brave.com/res/v1/web/search?" + urlencode(params),
        {"X-Subscription-Token": key},
    )
    if data.get("type") == "search" and data.get("query") and "web" not in data:
        return Result()
    items = _list(data["web"], "results")
    found = []
    for item in items[:_LIMIT]:
        result = _record(term, "web", item.get("title"), item.get("description"), item.get("url"))
        if result:
            found.append(result)
    return Result(tuple(found), len(items) >= _LIMIT)


def _search(name, contact):
    return {"filings": _filings, "archive": _archive, "gh_public": _github, "web": _web}[name](contact)


def answer(request, timeout=15):
    """Bound the wait for independent sources. Never convert a failure into a negative result."""
    mailbox = Queue()
    until = monotonic() + timeout

    def collect(key):
        try:
            value = _search(key, request.contact)
        except Exception:
            value = None
        mailbox.put((key, value))

    for key in request.sources:
        Thread(target=collect, args=(key,), daemon=True).start()
    completed = {}
    for _ in request.sources:
        try:
            name, result = mailbox.get(timeout=max(0, until - monotonic()))
        except Empty:
            break
        if result is not None:
            completed[name] = result
    missing = [LABELS[k] for k in request.sources if k not in completed]
    checked = [
        LABELS[k] + (" (partial)" if completed[k].partial else "")
        for k in request.sources
        if k in completed
    ]
    rows = {}
    # Show a citation from each responding index before a second from the same one.
    batches = [completed[key].rows for key in request.sources if key in completed]
    for idx in range(max((len(batch) for batch in batches), default=0)):
        for batch in batches:
            if idx < len(batch):
                item = batch[idx]
                rows.setdefault(item["url"], item)
    if rows:
        n = len(rows)
        first = next(iter(rows.values()))
        contact_name = "address" if request.contact.kind == "email" else "number"
        text = f"I found {n} public {'result' if n == 1 else 'results'} with an exact match. {first['title']} is one. A mention alone cannot verify who uses the {contact_name}."
        if n > 5:
            text += " Showing five links."
    elif completed:
        text = "I found no exact mention in the public results I could check."
    else:
        text = "The public indexes were unavailable. I couldn’t check for an exact mention."
    if checked:
        text += "\nChecked " + ", ".join(checked) + "."
    if missing:
        text += "\nUnavailable — " + ", ".join(missing) + "."
    if "web" not in completed:
        text += "\nThe broader web search below opens in your browser."
    manual = "https://www.google.com/search?" + urlencode(
        {"q": " OR ".join('"' + v + '"' for v in _variants(request.contact))}
    )
    refs = list(rows.values())[:5]
    refs.append(
        dict(
            title="Search Google for this " + request.contact.kind,
            url=manual,
            text="Manual search",
            manual=True,
        )
    )
    return text, tuple(refs)
