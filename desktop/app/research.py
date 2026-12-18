"""TraceWorks desktop. Public sources are opt-in, isolated from the local model."""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import math
import re
import ssl
import struct
import unicodedata
import urllib.request as http
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlencode
from providers import SOURCES as SOURCES, request, parse

HERE = Path(__file__).resolve().parent
TW = json.loads((HERE / "traceworks.json").read_text(encoding="utf8"))
STATUS = TW["status"]
PROFILES = ("bluesky", "mastodon", "github", "stack")
MODES = ("Auto", "Profiles", "Business", "Courts", "Property", "General", "Web only")
KEYED = ("court", "brave")
TOPICS = {topic["id"]: topic for topic in TW["topics"]}
TOPIC_ID = {
    "Property": "ownership_encumbrance",
    "Courts": "probate_heirship",
    "Business": "asset_network",
}
DEFAULTS = {
    "Profiles": PROFILES,
    "Business": ("tx", "lei", "federal", "news"),
    "Courts": ("news",),
    "Property": (),
    "General": ("wiki", "bluesky", "mastodon", "news"),
    "Web only": (),
}
TIPS = {
    "Profiles": "Compare the spelling and public links. Two people can use the same handle.",
    "Business": "Compare file numbers and jurisdiction. A similar business name is only a lead.",
    "Courts": "Check the clerk’s index by name or cause number. DOJ releases are not court filings.",
    "Property": "Use the county index. Confirm the instrument number and date in the original record.",
    "General": "Check the original source, its date and the context of each mention.",
    "Web only": "Use a quoted web search. No sign-in or registration checks are made.",
}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normal(s):
    return " ".join(
        "".join(
            c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn"
        ).split()
    )


def term(value):
    q = " ".join(value.strip().split()).strip('“”"')
    if q.startswith("@"):
        q = q[1:]
    if not 2 <= len(q) <= 120 or not any(c.isalnum() for c in q):
        raise ValueError("Enter a public search term of 2 to 120 characters.")
    if any(not c.isprintable() or c in '"<>|{}\\' for c in q) or "://" in q:
        raise ValueError("Enter just the name, handle or search phrase. Use Add source for a link.")
    return q


def public_url(url):
    """Only open explicit HTTPS web destinations in the system browser, never in the crawler."""
    try:
        p = urlsplit(url)
        h = p.hostname or ""
        return (
            0 < len(url) <= 4096
            and url.startswith("https://")
            and p.port in (None, 443)
            and p.username is None
            and p.password is None
            and re.fullmatch(r"(?i)(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}", h) is not None
            and not h.endswith((".local", ".localhost", ".internal", ".lan", ".home", ".invalid"))
            and not re.search(r'[\s"<>\\\x00-\x1f\x7f]', url)
            and all(c.isprintable() for c in url)
        )
    except (ValueError, TypeError, AttributeError):
        return False


def portals():
    all_rows = json.loads((HERE / "portals.json").read_text(encoding="utf8"))
    by_url = {p["url"]: p for p in all_rows}
    for item in TW["portals"]:
        kind = {
            "countyProperty": "Property",
            "countyRecorder": "Property",
            "entitySearch": "Business",
            "probateIndex": "Courts",
        }[item["family"]]
        row = by_url.setdefault(
            item["url"],
            dict(
                name=item["name"],
                url=item["url"],
                category=kind,
                note="Open the official index and check its coverage before searching.",
            ),
        )
        row["family"] = item["family"]
    return [p for p in by_url.values() if public_url(p["url"])]


PORTALS = portals()


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


class Encoder:
    """CPU-only, static embeddings. WordPiece + L2 normalized pooling for short English text."""

    def __init__(self, path=HERE / "model"):
        self.ready = False
        if not (path / "model.safetensors").exists():
            return
        raw = (path / "model.safetensors").read_bytes()
        if (
            hashlib.sha256(raw).hexdigest()
            != "f65d0f325faadc1e121c319e2faa41170d3fa07d8c89abd48ca5358d9a223de2"
        ):
            raise ValueError("Model checksum failed. Extract a fresh copy.")
        tokenizer = (path / "tokenizer.json").read_bytes()
        if (
            hashlib.sha256(tokenizer).hexdigest()
            != "e67e803f624fb4d67dea1c730d06e1067e1b14d830e2c2202569e3ef0f70bb50"
        ):
            raise ValueError("Tokenizer checksum failed. Extract a fresh copy.")
        self.vocab = json.loads(tokenizer)["model"]["vocab"]
        self.start = struct.unpack_from("<Q", raw)[0] + 8
        self.raw = raw
        self.ready = True

    def ids(self, text):
        for token in re.findall(r"[^\W_]+|[^\w\s]|_", normal(text)[:700])[:110]:
            pos = 0
            pieces = []
            while pos < len(token):
                for end in range(min(len(token), pos + 100), pos, -1):
                    idx = self.vocab.get(("##" if pos else "") + token[pos:end])
                    if idx is not None:
                        pieces.append(idx)
                        pos = end
                        break
                else:
                    pieces = []
                    break
            yield from pieces

    def vec(self, text):
        if not self.ready or not text.strip():
            return ()
        vectors = (struct.unpack_from("<256f", self.raw, self.start + i * 1024) for i in self.ids(text))
        v = [sum(col) for col in zip(*vectors)]
        length = math.sqrt(dot(v, v)) or 1
        return tuple(x / length for x in v)

    def suggest(self, raw, goal):
        q = raw.strip()
        if "@" in q[1:]:
            return "Web only"
        if q.startswith("@"):
            return "Profiles"
        prompts = {
            "Profiles": "public social media profiles username online presence social account handle author",
            "Courts": "court records lawsuit probate estate case filings legal disputes",
            "Business": "registered business entity corporation company licensing franchise tax",
            "Property": "real estate title property parcel appraisal recorder conveyance deed lien",
        }
        for key, topic in TOPIC_ID.items():
            prompts[key] += " " + " ".join(TOPICS[topic]["keywords"])
        if goal.strip():
            for pat, key in [
                (
                    r"\b(courts?|dockets?|cases?|filings?|probate|heirs?|wills?|suits?|lawsuits?|litigation)\b",
                    "Courts",
                ),
                (r"\b(parcel|real estate|property|title|deed|lien)\b", "Property"),
                (r"\b(online|profile|handle|social|username)\w*", "Profiles"),
                (r"\b(company|business|license|registered|llc|corporat)\w*", "Business"),
            ]:
                if re.search(pat, goal, re.I):
                    return key
            v = self.vec(goal)
            score, mode = max((dot(v, self.vec(desc)), k) for k, desc in prompts.items())
            if score > 0.28:
                return mode
        if re.search(r"\b(llc|inc|ltd|corp|corporation|llp|pllc|lp|company)\b", q, re.I):
            return "Business"
        return "General"

    def prioritize(self, mode, goal):
        v = self.vec(goal or mode)
        families = TOPICS.get(TOPIC_ID.get(mode), {}).get("families", [])

        def rank(p):
            name = p["name"]
            preferred = p["category"] == mode or (mode == "Courts" and p["category"] == "Opinions")
            county = any(
                word in normal(goal).split()
                for word in normal(name).split()
                if word in ("travis", "williamson", "harris", "dallas", "tarrant")
            )
            return (
                county,
                preferred,
                p.get("family") in families,
                dot(v, self.vec(name + " " + p["note"])),
            )

        return sorted(PORTALS, key=rank, reverse=True)

    def passages(self, rows, question):
        """Extract matching text with a citation. A weak match never becomes a made-up answer."""
        stop = set(
            "who whom what where when which how any did does was were are have show give find for about from has had the this its their that there with some more and they them can please tell would could whether which into information evidence".split()
        )
        tokens = {w for w in re.findall(r"\w+", normal(question)) if len(w) > 2 and w not in stop}
        if not tokens:
            return []
        q = self.vec(" ".join(sorted(tokens)))
        candidates = []
        for row in rows:
            value = row["title"] + " · " + row["text"] if row["text"] else row["title"]
            best = None
            for sentence in re.split(r"(?<=[.!?])\s+", value):
                words = set(re.findall(r"\w+", normal(sentence)))
                overlap = len(words.intersection(tokens))
                score = dot(q, self.vec(sentence))
                if not overlap and score < 0.48:
                    continue
                weight = score + 0.65 * overlap / len(tokens)
                if not best or weight > best[0]:
                    best = (weight, sentence, row)
            if best:
                candidates.append(best)
        return [(txt, row) for _, txt, row in sorted(candidates, key=lambda x: x[0], reverse=True)[:3]]

    def rank(self, rows, query, goal):
        q = normal(query)
        target = self.vec(goal.strip() or q)

        def priority(row):
            title = normal(row["title"])
            exact = q == title or title.endswith(" @" + q)
            phrase = re.search(r"(?<!\w)" + re.escape(q) + r"(?!\w)", title)
            label = "Exact label" if exact else "Term in title" if phrase else "Related result"
            semantic = dot(target, self.vec(row["title"] + " " + row["text"]))
            return (int(exact) * 2 + int(bool(phrase)) + semantic, label)

        annotated = [(priority(r), r) for r in rows]
        seen = set()
        out = []
        for (_, label), r in sorted(annotated, key=lambda p: p[0][0], reverse=True):
            if r["url"] not in seen:
                out.append(dict(r, match=label))
                seen.add(r["url"])
        return out


def web_links(q, mode):
    phrase = '"' + q + '"'
    links = [("Google", phrase), ("Bing", phrase), ("Google News", phrase)]
    if mode in ("Profiles", "Web only", "General"):
        links += [
            (
                "Public profiles",
                phrase
                + " (site:linkedin.com/in OR site:instagram.com OR site:facebook.com OR site:x.com)",
            )
        ]
    if mode == "Profiles":
        links += [
            ("Video & creators", phrase + " (site:youtube.com OR site:tiktok.com OR site:vimeo.com)"),
            ("Posts & forums", phrase + " (site:reddit.com OR site:medium.com OR site:substack.com)"),
        ]
    if mode in ("Courts", "General"):
        links += [
            ("CourtListener", phrase),
            ("Texas courts", phrase + " site:txcourts.gov"),
            ("Public notices", phrase + ' (probate OR "notice to creditors")'),
        ]
    if mode in ("Business", "Property"):
        links += [("Texas records", phrase + " site:texas.gov")]
    urls = {
        "Bing": "https://www.bing.com/search?",
        "CourtListener": "https://www.courtlistener.com/?",
        "Google News": "https://news.google.com/search?",
    }
    return [(k, urls.get(k, "https://www.google.com/search?") + urlencode({"q": v})) for k, v in links]


class NoRedirect(http.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, hdrs, newurl):
        return None


CAP = 3_000_000


def fetch(url, headers):
    """GET a fixed provider endpoint. No cookies, page fetches or forwarded tokens."""
    if not public_url(url):
        raise ValueError("Unsupported endpoint")
    req = http.Request(
        url,
        headers={
            "User-Agent": "TraceWorksDesktop/2.0 (public research)",
            "Accept": "application/json",
            "Accept-Encoding": "identity",
            **headers,
        },
    )
    client = http.build_opener(NoRedirect, http.HTTPSHandler(context=ssl.create_default_context()))
    with client.open(req, timeout=13) as resp:
        data = resp.read(CAP + 1)
        if len(data) > CAP:
            raise ValueError("Oversize response")
        if resp.headers.get("Content-Encoding", "").lower() == "gzip" or data.startswith(b"\x1f\x8b"):
            data = gzip.GzipFile(fileobj=io.BytesIO(data)).read(CAP + 1)
            if len(data) > CAP:
                raise ValueError("Oversize response")
        return data


@dataclass
class Run:
    source: str
    query: str
    when: str
    status: str
    detail: str
    rows: list
    digest: str = ""


def search(source, query, key="", reader=fetch):
    """One provider per task. Failures never become negative findings."""
    status = STATUS["UNAVAILABLE"]
    try:
        url, headers = request(source, query, key)
        raw = reader(url, headers)
        rows = parse(source, raw)
        safe = [dict(r, source=source) for r in rows if public_url(r["url"])]
        missing = len(rows) - len(safe)
        status = STATUS["PARTIAL"] if missing else STATUS["FOUND"] if safe else STATUS["NOT_FOUND"]
        detail = f"{len(safe)} returned" if safe else "No public results returned"
        if missing:
            detail += f" · {missing} link(s) omitted"
        return Run(source, query, now(), status, detail, safe, hashlib.sha256(raw).hexdigest())
    except HTTPError as e:
        if e.code in (401, 403, 429):
            status = STATUS["BLOCKED"]
        detail = {429: "Rate limited", 401: "Key required or invalid", 403: "Access denied"}.get(
            e.code, f"HTTP {e.code}"
        )
        e.close()
    except (TimeoutError, URLError, OSError):
        detail = "Connection failed or timed out"
    except Exception:
        status, detail = STATUS["ERROR"], "Could not validate response"
    return Run(source, query, now(), status, detail, [])
