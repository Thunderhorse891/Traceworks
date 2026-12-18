"""Human-initiated public name and author searches, with one request per index.

Wikidata items can refer to people, works or other entities with the same label.
Open Library is used for book discovery. Neither index verifies an identity.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import zlib
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode

import research as r

LABELS = {"wikidata": "Wikidata", "authors": "Open Library"}
_AGENT = "TraceWorks-Rook/1.0 (https://github.com/Thunderhorse891/Traceworks)"
_LIMIT = 8
_LIBRARY_LOCK = threading.Lock()
_next_book_request = 0.0
_CONTACT = re.compile(
    r"@|://|www\.|(?:\d[.() +\-]*){7}|"
    r"\b\d+\s+(?:[\w.'-]+\s+){1,4}(?:road|street|avenue|drive|lane|boulevard|rd|st|ave|ln|blvd)\b",
    re.I,
)


def _clean(value: object, limit: int = 360) -> str:
    if not isinstance(value, str) or len(value) > 4096:
        return ""
    text = " ".join("".join(c for c in value if c.isprintable() or c.isspace()).split())
    text = re.sub(r"\(([12]\d{3}) *- *([12]\d{3})\)", r"(\1–\2)", text)
    if "<" in text or ">" in text or _CONTACT.search(text):
        return ""
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _year(value: object) -> str:
    match = re.search(r"\b[12]\d{3}\b", _clean(value))
    return match.group() if match else ""


def _row(source: str, item: dict) -> dict:
    if source == "wikidata":
        qid = item.get("id")
        if not isinstance(qid, str) or not re.fullmatch(r"Q[1-9][0-9]{0,16}", qid):
            raise ValueError("Invalid item identifier")
        title = _clean(item.get("label"), 160)
        url = "https://www.wikidata.org/wiki/" + qid
        text = _clean(item.get("description")) or "Wikidata item " + qid
    else:
        key = item.get("key")
        if not isinstance(key, str) or not re.fullmatch(r"(?:/authors/)?OL[1-9][0-9]{0,16}A", key):
            raise ValueError("Invalid author identifier")
        title = _clean(item.get("name"), 160)
        url = "https://openlibrary.org/authors/" + key.removeprefix("/authors/")
        count = item.get("work_count")
        work = _clean(item.get("top_work"), 260)
        fields = []
        if type(count) is int and 0 <= count < 100_000_000:
            fields.append(f"Catalog lists {count} work" + ("s" if count != 1 else ""))
        if work:
            fields.append("Featured title: " + work)
        born, died = _year(item.get("birth_date")), _year(item.get("death_date"))
        if born and died and born <= died:
            fields.append(f"{born}–{died}")
        text = " · ".join(fields) or "Open Library author record"
    if not title or not r.public_url(url):
        raise ValueError("Invalid record")
    # A lifespan is biographical context, not the source's publication date.
    return dict(source=source, title=title, url=url, text=text, date="")


def _parse(source: str, raw: bytes) -> tuple[list[dict], int]:
    payload = json.loads(raw.decode("utf-8-sig"))
    if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
        if payload["error"].get("code") == "ratelimited":
            raise _RateLimited()
    if not isinstance(payload, dict) or payload.get("error") or payload.get("errors"):
        raise ValueError("Provider error")
    items = payload.get("search" if source == "wikidata" else "docs")
    if not isinstance(items, list) or (source == "wikidata" and payload.get("success", 1) != 1):
        raise ValueError("Malformed response")
    if not items and source == "authors" and payload.get("numFound", 0) != 0:
        raise ValueError("Incomplete response")
    rows, omitted = {}, 0
    for item in items[:_LIMIT]:
        if not isinstance(item, dict):
            omitted += 1
            continue
        try:
            record = _row(source, item)
        except ValueError:
            omitted += 1
            continue
        # Deduplicate by primary source, never by display name.
        rows.setdefault(record["url"], record)
    return list(rows.values()), omitted


class _RateLimited(Exception):
    """The provider returned a rate limit error in a successful HTTP response."""


def _book_request_allowed() -> bool:
    """Respect Open Library's default per-second limit without queuing requests."""
    global _next_book_request
    with _LIBRARY_LOCK:
        moment = time.monotonic()
        if moment < _next_book_request:
            return False
        _next_book_request = moment + 1.0
        return True


def search(source: str, query: str) -> r.Run:
    """Look up a single public term. Only project vetted fields into the returned run."""
    if source not in LABELS:
        raise ValueError("Unsupported public index")
    if not isinstance(query, str) or "@" in query:
        return r.Run(source, "", r.now(), r.STATUS["SKIPPED"], "Use a public name only", [])
    try:
        q = r.term(query)
        if _CONTACT.search(q) or not any(c.isalpha() for c in q):
            raise ValueError("Use a public name only")
    except ValueError:
        return r.Run(source, "", r.now(), r.STATUS["SKIPPED"], "Use a public name only", [])
    if source == "wikidata":
        url = "https://www.wikidata.org/w/api.php?" + urlencode(
            dict(action="wbsearchentities", search=q, language="en", format="json", limit=_LIMIT)
        )
    else:
        if not _book_request_allowed():
            return r.Run(source, q, r.now(), r.STATUS["SKIPPED"], "Please wait before retrying", [])
        url = "https://openlibrary.org/search/authors.json?" + urlencode(dict(q=q, limit=_LIMIT))
    try:
        raw = r.fetch(url, {"User-Agent": _AGENT})
        rows, omitted = _parse(source, raw)
        if omitted:
            status = r.STATUS["PARTIAL"] if rows else r.STATUS["ERROR"]
            detail = f"{len(rows)} returned · {omitted} entries omitted"
        elif rows:
            status, detail = r.STATUS["FOUND"], f"{len(rows)} returned"
        else:
            status, detail = r.STATUS["NOT_FOUND"], "No public results returned"
        return r.Run(source, q, r.now(), status, detail, rows, hashlib.sha256(raw).hexdigest())
    except HTTPError as exc:
        status = r.STATUS["BLOCKED"] if exc.code in {401, 403, 429} else r.STATUS["UNAVAILABLE"]
        detail = "Rate limited" if exc.code == 429 else "Source unavailable"
        exc.close()
    except _RateLimited:
        status, detail = r.STATUS["BLOCKED"], "Rate limited"
    except (TimeoutError, URLError, OSError, EOFError, HTTPException):
        status, detail = r.STATUS["UNAVAILABLE"], "Connection failed or timed out"
    except (ValueError, RecursionError, zlib.error):
        status, detail = r.STATUS["ERROR"], "Could not validate response"
    return r.Run(source, q, r.now(), status, detail, [])
