"""Public search indexes only. No network I/O, accounts, scraping or persistent state."""

from __future__ import annotations

from datetime import datetime, timezone
from html.parser import HTMLParser
import json
import re
from urllib.parse import quote, urlencode

SOURCES = {
    "github": "GitHub",
    "bluesky": "Bluesky",
    "mastodon": "Mastodon",
    "stack": "Stack Overflow",
    "tx": "Texas franchise tax",
    "lei": "GLEIF",
    "news": "DOJ press releases",
    "wiki": "Wikipedia",
    "federal": "Federal Register",
    "brave": "Brave Search",
    "court": "CourtListener",
}

LIMIT = 8
_TX = "https://data.texas.gov/resource/9cir-efmm.json"
_SOS = "secretary_of_state_sos_or_coa_file_number"
_TX_FIELDS = f"taxpayer_name,sos_charter_date,{_SOS}"


def request(source: str, query: str, key: str = "") -> tuple[str, dict[str, str]]:
    """Build one bounded search. Vendor tokens never go in the URL."""
    q = query.strip()
    if not q:
        raise ValueError("Search term required")
    headers = {}
    if source in ("brave", "court"):
        if not key or not key.isascii() or not key.isprintable() or " " in key:
            raise ValueError("A valid API key is required")
    if source == "github":
        url = "https://api.github.com/search/users"
        # Keep user-entered terms from introducing additional query qualifiers.
        if ":" in q or '"' in q:
            raise ValueError("Use a GitHub login or name")
        term = f'"{q}" in:name' if len(q.split()) > 1 else f"{q} in:login"
        params = {"q": term, "per_page": LIMIT}
    elif source == "bluesky":
        url = "https://public.api.bsky.app/xrpc/app.bsky.actor.searchActors"
        params = {"q": q, "limit": LIMIT}
    elif source == "mastodon":
        # Only accounts already indexed by this server. No remote resolution.
        url = "https://mastodon.social/api/v2/search"
        params = {"q": q, "type": "accounts", "limit": LIMIT, "resolve": "false"}
    elif source == "stack":
        url = "https://api.stackexchange.com/2.3/users"
        params = {"site": "stackoverflow", "inname": q, "pagesize": LIMIT}
    elif source == "tx":
        # Active franchise taxpayers only. The source uses upper-case business names.
        url = _TX
        term = q.upper().replace("'", "''")
        params = {
            "$select": _TX_FIELDS,
            "$where": f"starts_with(taxpayer_name, '{term}')",
            "$order": "taxpayer_name",
            "$limit": LIMIT,
        }
    elif source == "lei":
        url = "https://api.gleif.org/api/v1/lei-records"
        params = {"filter[entity.legalName]": q, "page[size]": LIMIT}
    elif source == "news":
        # DOJ release titles only. A release is not a finding or a case disposition.
        # https://www.justice.gov/developer/api-documentation/api_v1
        url = "https://www.justice.gov/api/v1/press_releases.json"
        params = {
            "parameters[title]": q,
            "fields": "date,title,url,teaser",
            "pagesize": LIMIT,
            "sort": "date",
            "direction": "DESC",
        }
    elif source == "wiki":
        url = "https://en.wikipedia.org/w/rest.php/v1/search/page"
        params = {"q": q, "limit": LIMIT}
    elif source == "federal":
        url = "https://www.federalregister.gov/api/v1/documents.json"
        params = {"conditions[term]": q, "per_page": LIMIT}
    elif source == "brave":
        url = "https://api.search.brave.com/res/v1/web/search"
        params = {"q": q, "count": LIMIT, "text_decorations": "false"}
        headers["X-Subscription-Token"] = key
    elif source == "court":
        url = "https://www.courtlistener.com/api/rest/v4/search/"
        params = {"q": q, "type": "o"}
        headers["Authorization"] = "Token " + key
    else:
        raise ValueError("Unknown source")
    return url + "?" + urlencode(params), headers


class _Text(HTMLParser):
    """Extract visible text. No links, images, formatting or active elements."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "template", "noscript"):
            self.hidden += 1
        if tag in ("br", "p", "div", "li"):
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "template", "noscript"):
            self.hidden = max(0, self.hidden - 1)
        if tag in ("p", "div", "li"):
            self.parts.append(" ")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def _str(value):
    return value if isinstance(value, str) else ""


def _clean(value, limit=420):
    doc = _Text()
    doc.feed(_str(value)[:5000])
    doc.close()
    s = " ".join("".join(doc.parts).split())
    s = "".join(c for c in s if c.isprintable())
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def _day(value):
    s = _str(value)
    return s[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", s) else ""


def _stamp(value):
    try:
        return datetime.fromtimestamp(int(value), timezone.utc).date().isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def _rows(source, data):
    if source == "tx":
        return data
    if not isinstance(data, dict) or data.get("error") or data.get("errors"):
        raise ValueError("Unexpected provider response")
    if source == "brave":
        if "web" not in data and data.get("type") == "search" and data.get("query"):
            return []
        return data["web"]["results"]
    return data[
        {
            "github": "items",
            "bluesky": "actors",
            "mastodon": "accounts",
            "stack": "items",
            "lei": "data",
            "news": "results",
            "wiki": "pages",
            "federal": "results",
            "court": "results",
        }[source]
    ]


def _entry(source, row):
    """Project only needed fields. Return None for intentionally excluded profiles."""
    get = row.get
    if source == "github":
        return get("login"), get("html_url"), get("type"), ""
    if source == "bluesky":
        labels = get("labels") or []
        if any(label.get("val") in {"!no-unauthenticated", "!hide", "!takedown"} for label in labels):
            return None
        handle = _str(get("handle"))
        if not handle or handle == "handle.invalid":
            return None
        title = (_str(get("displayName")) + " @" + handle).strip()
        url = "https://bsky.app/profile/" + quote(handle, safe="")
        return title, url, get("description"), _day(get("createdAt"))
    if source == "mastodon":
        if get("locked") or get("discoverable") is False or get("suspended"):
            return None
        title = (_str(get("display_name")) + " @" + _str(get("acct"))).strip()
        return title, get("url"), get("note"), _day(get("created_at"))
    if source == "stack":
        return get("display_name"), get("link"), "Stack Overflow profile", _stamp(get("creation_date"))
    if source == "tx":
        name, number = _str(get("taxpayer_name")), _str(get(_SOS))
        fields = {"$select": _TX_FIELDS, "taxpayer_name": name}
        if number:
            fields[_SOS] = number
        elif get("sos_charter_date"):
            fields["sos_charter_date"] = get("sos_charter_date")
        url = _TX + "?" + urlencode(fields)
        day = _day(get("sos_charter_date"))
        text = "Active franchise taxpayer list"
        if number:
            text += " · SOS file " + number
        if day:
            text += " · Charter date " + day
        return name, url, text, day
    if source == "lei":
        attr = row["attributes"]
        ent = attr["entity"]
        lei = _str(attr.get("lei") or get("id"))
        if not re.fullmatch(r"[A-Z0-9]{20}", lei):
            raise ValueError("Invalid LEI")
        reg = attr.get("registration") or {}
        fields = ["LEI " + lei, _str(ent.get("jurisdiction")), _str(ent.get("status"))]
        if reg.get("status"):
            fields.append("LEI registration " + _str(reg["status"]))
        return (
            ent["legalName"]["name"],
            "https://search.gleif.org/#/record/" + lei,
            " · ".join(filter(None, fields)),
            _day(reg.get("lastUpdateDate")),
        )
    if source == "news":
        return get("title"), get("url"), get("teaser"), _stamp(get("date"))
    if source == "wiki":
        slug = _str(get("key"))
        if not slug:
            raise ValueError("No page key")
        return (
            get("title"),
            "https://en.wikipedia.org/wiki/" + quote(slug, safe=""),
            get("excerpt") or get("description"),
            "",
        )
    if source == "federal":
        return (
            get("title"),
            get("html_url"),
            get("abstract") or get("excerpts"),
            _day(get("publication_date")),
        )
    if source == "brave":
        return get("title"), get("url"), get("description"), get("age")
    if source == "court":
        path = _str(get("absolute_url"))
        if not path.startswith("/opinion/"):
            raise ValueError("Unexpected opinion link")
        opinions = get("opinions") or []
        snippet = next((_str(o["snippet"]) for o in opinions if o.get("snippet")), "")
        text = " · ".join(
            filter(
                None, [_str(get("court")), _str(get("docketNumber")), snippet or _str(get("snippet"))]
            )
        )
        return (
            get("caseName") or get("caseNameFull"),
            "https://www.courtlistener.com" + path,
            text,
            _day(get("dateFiled")),
        )
    raise ValueError("Unknown source")


def parse(source: str, raw: bytes) -> list[dict[str, str]]:
    """Validate the provider shape and return up to eight plain-text leads, never filler."""
    if source not in SOURCES:
        raise ValueError("Unknown source")
    out = []
    try:
        rows = _rows(source, json.loads(raw.decode("utf-8-sig")))
        if not isinstance(rows, list):
            raise ValueError("Expected a result list")
        for row in rows[:LIMIT]:
            if not isinstance(row, dict):
                raise ValueError("Malformed search result")
            fields = _entry(source, row)
            if fields is None:
                continue
            title, url, text, date = fields
            title, url = _clean(title, 160), _str(url).strip()
            if not title or not url:
                raise ValueError("Missing title or link")
            out.append(dict(title=title, url=url, text=_clean(text), date=_clean(date, 50)))
    except (ValueError, KeyError, TypeError, AttributeError, AssertionError, RecursionError):
        # Do not expose upstream response content or a user-supplied term via errors.
        raise ValueError("Unexpected response from " + SOURCES[source]) from None
    return out
