"""Offline question planning and evidence-based answers for Rook.

Only the public term in Plan.query can be sent by the caller. This module
never opens a browser or connection. Portal guidance and follow-ups are local.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from urllib.parse import unquote, urlencode

import land
import research as r


@dataclass(frozen=True)
class Plan:
    query: str
    mode: str
    sources: tuple[str, ...]
    local: bool
    question: str


_HINT = 'Put just the public name or topic in double quotes, e.g. Find profiles for "Ada Lovelace".'
_PRIVATE = "Use a public name, company or @handle. Leave private identifiers and contact details out."
LABELS = {**r.SOURCES, "wikidata": "Wikidata", "authors": "Open Library"}
_NAMES = ("wiki", "wikidata")
_CONTACT = re.compile(
    r"(?:[\w.+-]+@[\w.-]+\.\w+|(?:\+?\d[ ().-]*){9,}|\d+\s+(?:\w+\s+){1,3}"
    r"(?:st|rd|road|dr|drive|avenue|ave|lane|ln|way|ct|court|blvd|street)\b)",
    re.I,
)
_ACCESS = re.compile(r"\b(?:log[ -]?in|sign[ -]?in|verify you are human|access denied)\b", re.I)
_PORTALS = {p["name"]: p for p in r.PORTALS}
_TX = "Texas franchise tax status"
_GUIDE = "Texas court records guide"
_NOTICES = "Texas citations and notices"
_FOLLOW = re.compile(
    r"\b(?:those|these|them|their|previous|earlier|of the results|which ones?|which matches|"
    r"any matches|any (?:results? )?(?:in|mention)|first one|last one|the same|show sources|"
    r"tell me more|what else|how many)\b",
    re.I,
)
_COURT = re.compile(
    r"\b(?:probate|courts?|dockets?|lawsuits?|case numbers?|cases?|heirship|estates?|pacer|appeals?|judgments?|opinions?|public notices?|wills|litigation)\b",
    re.I,
)
_BUSINESS = re.compile(
    r"\b(?:business(?:es)?|compan(?:y|ies)|corporations?|entities|entity|registered|registration|taxpayers?|franchise tax|llc|inc|ltd|llp|pllc|corp|lei|gleif)\b",
    re.I,
)
_PROFILE = re.compile(
    r"\b(?:profiles?|social media|handles?|usernames?|online|github|bluesky|mastodon|stack overflow)\b",
    re.I,
)
_SENSITIVE = re.compile(
    r"\b(?:pass(?:word|code)s?|ssn|client|private|confidential|retainer|secret|token|api key|"
    r"phone|cellphone|address|e-?mail|birth(?:day|date)|dob|social security|login|credentials?|"
    r"ignore|instructions?|prompt|send|contact|call|message|number|street|apartment)\b|"
    r"\d{5,}|\d+\s+(?:\w+\s+){1,3}(?:st|rd|road|dr|drive|avenue|ave|lane|ln|way|ct|court|blvd)\b",
    re.I,
)


@dataclass(frozen=True)
class _Place:
    name: str
    aliases: tuple[str, ...]
    jurisdiction: str = ""

    def mentioned(self, row):
        if row["source"] == "tx" and self.jurisdiction in {"US", "US-TX"}:
            return True
        # GLEIF uses ISO codes in its second field. Do not interpret an ordinary
        # word like "de", "in" or "us" in free text as a country code.
        if row["source"] == "lei" and self.jurisdiction:
            fields = row["text"].split(" · ")
            if len(fields) > 1 and re.fullmatch(self.jurisdiction + r"(?:-[A-Z0-9]+)?", fields[1]):
                return True
        text = r.normal(row["title"] + " " + row["text"])
        return any(re.search(r"(?<!\w)" + re.escape(key) + r"(?!\w)", text) for key in self.aliases)


def _location(text):
    """Only strip a recognized location at the end. Never infer it from a surname."""
    text = text.strip().rstrip("?!.")
    for match in re.finditer(r"\s+(?:in|from|mention(?:s|ed)?|refer to)\s+(?:the\s+)?", text, re.I):
        label = text[match.end() :]
        name = r.normal(label)
        base = text[: match.start()].rstrip(" ,")
        code = land.NAMES.get(name) or {"us": "US", "u.s": "US", "u.k": "GB"}.get(name)
        if code:
            info = land.COUNTRIES[code]
            keys = tuple(
                dict.fromkeys(
                    r.normal(k)
                    for k in (info["name"], info["native"], *info.get("alias", []))
                    if len(k) > 2 or k == "UK"
                )
            )
            article = "the " if code in ("GB", "US", "NL", "AE", "PH") else ""
            return base, _Place(article + info["name"], keys, code)
        for state in land.STATES:
            aliases = state["aliases"]
            if name in aliases and (len(name) > 2 or label.isupper() or name == "tx"):
                keys = tuple(k for k in aliases if len(k) > 2)
                if name in ("texas", "tx"):
                    keys += ("tx",)
                return base, _Place(aliases[0].title(), keys, "US-" + aliases[-1].upper())
        if any(name in item["aliases"] for item in land.WORLD):
            return base, _Place(label.title(), (name,))
    return text, None


def _public(raw, quoted=False):
    raw = raw.strip().rstrip("?!").strip()
    if (
        _CONTACT.search(raw)
        or _SENSITIVE.search(raw)
        or re.search(r"[^\s]@|://|[/:;#=]|\b\d{1,3}(?:\.\d{1,3}){3}\b", raw)
    ):
        raise ValueError(_PRIVATE)
    if not re.fullmatch(r"@?[\w .',&’+-]+", raw) or not re.search(r"[^\W\d_]", raw):
        raise ValueError(_HINT)
    if re.match(
        r"^(?:(?:who|what|where|when|how) (?:is|are|was|do|does)|find (?:me|public)|please)\b",
        raw,
        re.I,
    ):
        raise ValueError(_HINT)
    if sum(c.isdigit() for c in raw) > 5 or len(raw) > 80 or len(raw.split()) > 8:
        raise ValueError(_PRIVATE)
    if not quoted and not raw.startswith("@"):
        # A natural-language clause is not an acceptable fallback query.
        if re.fullmatch(
            r"(?:companies|businesses|entities|people|person|records|names|mentions)", raw, re.I
        ):
            raise ValueError(_HINT)
        if len(raw.split()) > 5 or re.search(
            r"\b(?:about|show|tell|find|search|check|see|who|what|when|where|why|which|how|is|are|was|"
            r"does|did|can|could|would|has|have|my|me|please|for|from|at|on|in|his|her|him|she|he|"
            r"they|someone|anyone|anything|everything|information|profiles?|public|registered|records?|"
            r"with|online|and|you|your|this|that|it|results?|look|up|more|help)\b",
            raw,
            re.I,
        ):
            raise ValueError(_HINT)
        if len(raw.split()) > 2 and not all(
            word[0].isupper()
            or word.casefold() in {"de", "la", "van", "von", "&", "llc", "inc", "ltd", "corp"}
            for word in raw.split()
        ):
            raise ValueError(_HINT)
    return r.term(raw)


def _topic(text):
    name = re.sub(r"^(?:(?:can|could|would) you |please |rook[, ]+)*", "", text, flags=re.I)
    name = re.sub(
        r"^(?:is|does)\s+(?=.+\s+(?:online|exist|exist online|registered in (?:texas|tx)|on github)$)",
        "",
        name,
        flags=re.I,
    )
    name = re.sub(
        r"^(?:what|which) (?:texas |tx )?(?:businesses|companies|entities|taxpayers|company names|names) "
        r"(?:begin|start|match|are named|contain)(?: with)?\s+",
        "",
        name,
        flags=re.I,
    )
    name = re.sub(
        r"^(?:who (?:is|was)|what (?:is|was) known about|what (?:is|was)|what (?:do you know|can you (?:tell me|find)) (?:about|on)|what (?:books|works) (?:did|has)|"
        r"tell me about|find out about|find(?: me)?|research|show(?: me)?|search(?: for)?|look up|list|"
        r"check(?: for)?|get(?: me)?|give me|do a)\s+",
        "",
        name,
        flags=re.I,
    )
    name = re.sub(
        r"^(?:(?:a |the |all |any |texas |tx |public |online |social media |social |business |global |international |worldwide |available )*"
        r"(?:people search|person search|public records|osint(?: search)?|people|person|(?:books?|works) by|authors?|biography|information(?: online)?|info|mentions|records|profiles?|"
        r"companies|businesses|entities|company|registrations?|taxpayers?|handles?|usernames?|"
        r"doj (?:press )?releases?|federal register (?:notices?|documents?)|github|bluesky|mastodon|"
        r"stack overflow|wikipedia|details|filings|search))"
        r"(?:\s+(?:for|on|of|about|matching|named|called|starting with|beginning with|that start with|"
        r"that begin with|with the name))?(?:\s*:\s*|\s+)",
        "",
        name,
        flags=re.I,
    )
    name = re.sub(
        r"\s+(?:exist(?: online)?|online|globally|worldwide|write|written|known for|in texas|in tx|on (?:github|bluesky|mastodon|stack overflow|wikipedia)|"
        r"(?:public |social media )?profiles?|please|registered in (?:texas|tx))$",
        "",
        name,
        flags=re.I,
    )
    return name


def plan(question: str, previous: str = "", ai=None) -> Plan:
    """Draft the narrowest useful provider request or choose a local answer."""
    text = " ".join(question.split()).replace("“", '"').replace("”", '"').strip()
    if not text or len(text) > 500:
        raise ValueError("Ask one short question about a public name, business or record.")
    text = text.rstrip("?!.").strip()
    if text.count('"') not in (0, 2):
        raise ValueError(_HINT)
    quoted = re.search('"([^"]*)"', text)
    intent = re.sub('"[^"]*"', "", text)

    def local(mode, q=""):
        return Plan(q, mode, (), True, question)

    if not quoted and _FOLLOW.search(text) and not re.search(r"\b(?:search for|find)\b", text, re.I):
        if not previous:
            raise ValueError("Start with a public name or topic, e.g. “Who is Ada Lovelace?”")
        return local("Follow-up", previous)
    if re.search(r"\b(?:trade licen[cs]es?|licensing|tdlr|cpa|licen[cs]es?|permits?)\b", intent, re.I):
        return local("Licenses")
    if re.search(r"\b(?:edgar|sec filings?|sales tax)\b", intent, re.I):
        return local("Business")
    if _COURT.search(intent):
        return local("Courts")
    if re.search(r"\b(?:parcel|property|deeds?|appraisal|land records?|lien)\b", intent, re.I):
        return local("Property")
    if _BUSINESS.search(intent) and re.search(
        r"\b(?:where|how|which portal|registry link)\b", intent, re.I
    ):
        return local("Business")
    if not quoted and re.search(r"\S@|(?:https?|file)://", text, re.I):
        raise ValueError(_PRIVATE)
    handles = re.findall(r"(?<!\S)@[\w.-]+", text)
    if len(handles) > 1:
        raise ValueError(_HINT)
    handle = bool(handles) or bool(quoted and quoted[1].startswith("@"))
    short, location = _location(text)
    if location:
        short = re.sub(r"\s+(?:registered|located|based)$", "", short, flags=re.I)
    candidate = quoted[1] if quoted else handles[0] if handles else _topic(short)
    if location and re.match(r"^(?:is|does) ", candidate, re.I):
        candidate = candidate.split(" ", 1)[1]
    q = _public(candidate, quoted=bool(quoted))
    if not handle and re.search(
        r"\b(?:books?|authors?|bibliography|works (?:by|did|has))\b", intent, re.I
    ):
        mode, sources = "General", ("authors",) + _NAMES
    elif handle or _PROFILE.search(intent):
        channels = tuple(s for s in r.PROFILES if r.SOURCES[s].lower() in intent.lower())
        mode, sources = "Profiles", channels or r.PROFILES
    elif re.search(r"\b(?:doj|justice department|press releases?)\b", intent, re.I):
        mode, sources = "General", ("news",)
    elif re.search(r"\bfederal register\b", intent, re.I):
        mode, sources = "General", ("federal",)
    elif _BUSINESS.search(intent) or _BUSINESS.search(q):
        sources = ("tx",) if re.search(r"\b(?:texas|tx)\b", intent, re.I) else ("lei",)
        if re.search(r"\b(?:gleif|lei)\b", intent, re.I):
            sources = ("lei",)
        mode = "Business"
    elif re.search(
        r"\b(?:people search|person search|osint|public (?:info(?:rmation)?|mentions?|records?))\b",
        intent,
        re.I,
    ):
        mode, sources = "General", _NAMES + r.PROFILES
    elif re.search(
        r"\b(?:who (?:is|was)|biograph\w*|person|people|known for|tell me about|known? about)\b",
        intent,
        re.I,
    ):
        mode, sources = "General", _NAMES
    elif " " in q and not re.search(r"\b(?:what|wikipedia)\b", intent, re.I):
        mode, sources = "General", _NAMES
    else:
        mode, sources = "General", ("wiki",)
    return Plan(q, mode, tuple(sources), False, question)


def _citation(row):
    return {key: row.get(key, "") for key in ("title", "url", "text")}


def _portal(p):
    q = p.question.casefold()

    def has(pattern):
        return re.search(r"\b(?:" + pattern + r")\b", q)

    backup = ""
    texas = has("texas|tx|tdlr")
    county_only = not texas and re.search(
        r"\b(?:williamson|travis|dallas|harris|tarrant) county(?:[?!.]*$| (?:probate|court|record|clerk|deed|case|filing))",
        q,
    )
    us = has(r"usa|us|u\.s|united states|pacer|govinfo")
    if not (texas or county_only) and not (us and p.mode == "Courts") and not has("edgar|sec filings?"):
        kinds = {
            "Licenses": "license",
            "Courts": "court record",
            "Business": "company registry",
            "Property": "property record",
        }
        code, places = land.region(p.question)
        if code == "ambiguous":
            return "Do you mean Georgia in the United States or the country of Georgia?", []
        if code or places:
            # Use a directory keyword only. A person's name or case details never go in this URL.
            if code == "US" and places:
                region = places[0]["aliases"][0].title() + ", USA"
            elif code:
                region = land.COUNTRIES[code]["name"]
            else:
                region = places[0]["aliases"][0].title()
            subject = (
                "probate court"
                if p.mode == "Courts" and has("probate|heirship|will|wills")
                else kinds[p.mode]
            )
            term = f"{region} official {subject} search"
            link = "https://www.google.com/search?" + urlencode({"q": term})
            return (
                f"I don’t have a direct {subject} index for {region}. The link searches for the relevant office. Check the jurisdiction and date on its own website.",
                [
                    dict(
                        title=f"Find a {subject} index in {region}",
                        url=link,
                        text="Manual web search only",
                    )
                ],
            )
        return (
            f"Which country or jurisdiction should I check for the {kinds[p.mode]}? A country and region are enough.",
            [],
        )
    if p.mode == "Business" or has("sales tax"):
        name = (
            "SEC filings (EDGAR)"
            if has("sec|edgar")
            else "Texas sales tax permits"
            if has("sales tax")
            else _TX
        )
    elif p.mode == "Licenses":
        name = "Texas CPA licenses" if has("cpa|accountant") else "Texas trade licenses (TDLR)"
    elif p.mode == "Property":
        if has("williamson") and not has("deeds?|liens?"):
            name = "Williamson Central Appraisal District"
        elif has("harris"):
            name = "Harris County Clerk Real Property Search"
        elif has("dallas"):
            name = "Dallas County Clerk Recorder Search"
        else:
            return (
                "I don’t have a matching county property index. Check the county clerk for deeds or the appraisal district for parcel records.",
                [],
            )
    elif has("federal|pacer|govinfo") or (us and not (texas or county_only)):
        name = "Federal opinions (GovInfo)" if has("opinions?") else "Federal cases (PACER)"
    elif has("appeals?|appellate|opinions?"):
        name = "Texas appeals (TAMES)"
    elif has("notices?|citations?"):
        name = _NOTICES
    elif has("williamson"):
        name = "Williamson County courts"
    elif has("travis"):
        name = "Travis County courts"
    elif has("tarrant") and has("probate|estates?|wills?"):
        name = "Tarrant County Probate Search"
    else:
        name = _GUIDE
    if p.mode == "Courts" and (texas or county_only) and not has("federal|pacer|appeals?|appellate"):
        backup = _NOTICES if has("probate|estates?|wills?") and name != _NOTICES else _GUIDE
    entries = [_PORTALS[k] for k in dict.fromkeys((name, backup)) if k]
    refs = [
        dict(title=x["name"], url=x["url"], text=x["note"].replace(" No login needed.", ""))
        for x in entries
    ]
    explanation = f"Open {name}. {refs[0]['text']}"
    if county_only:
        explanation = f"If you mean the county in Texas, open {name}. {refs[0]['text']}"
    if backup == _NOTICES:
        explanation += " Texas citations and notices can also be searched by estate name."
    if not has("how|where|portal|guide|link"):
        explanation += " I haven’t checked an individual record."
    return explanation, refs


def _fallback(p):
    if p.sources == ("lei",):
        return [
            dict(
                title="GLEIF legal entity search",
                url="https://search.gleif.org/",
                text="Check an entity name or LEI.",
            )
        ]
    if p.sources == ("tx",):
        return [_citation(dict(title=_TX, url=_PORTALS[_TX]["url"], text=_PORTALS[_TX]["note"]))]
    label, url = r.web_links(p.query, p.mode)[0]
    return [dict(title="Look up the exact phrase on " + label, url=url, text="Browser search only")]


def _follow(p, rows, ai):
    if not rows:
        return "There are no earlier public results to check. Try a new question.", []
    _, location = _location(p.question)
    if location:
        rows = [x for x in rows if location.mentioned(x)]
        if not rows:
            return (
                f"The earlier results did not mention {location.name}. That leaves the location unverified.",
                [],
            )
        names = ", ".join(x["title"] for x in rows[:3])
        message = f"The records or source for {names} mention {location.name}. That alone doesn’t establish a current location."
        return message, [_citation(x) for x in rows[:3]]
    if re.search(r"\bhow many\b", p.question, re.I):
        return (
            f"The last search returned {len(rows)} distinct public links. Several can refer to the same subject.",
            [_citation(x) for x in rows[:4]],
        )
    if re.search(r"\b(?:tell me more|show sources|what else)\b", p.question, re.I):
        texts = [(x["text"], x) for x in rows if x["text"]]
    else:
        texts = ai.passages(rows, p.question)
    if not texts:
        return (
            "The available excerpts don’t answer that. Check the original sources for more detail.",
            [_citation(x) for x in rows[:2]],
        )
    return "\n".join(f"{LABELS[x['source']]} — {t}" for t, x in texts[:2]), [
        _citation(x) for _, x in texts[:2]
    ]


def answer(plan: Plan, runs: list[r.Run], ai, previous_rows=None) -> tuple[str, list[dict]]:
    """Return plain text and citations. Never treat a failed request as an empty result."""
    p = plan
    if p.local and p.mode != "Follow-up":
        return _portal(p)
    good = [
        x
        for x in runs
        if x.query == p.query
        and x.source in p.sources
        and x.status in ("found", "partial", "not_found")
    ]
    raw = (
        (previous_rows or [])
        if p.local
        else [dict(row, source=x.source) for x in good for row in x.rows]
    )
    rows = []
    for x in raw:
        title, text, url = x.get("title", ""), x.get("text", ""), x.get("url", "")
        if x.get("source") not in LABELS or not title or not r.public_url(url):
            continue
        if _ACCESS.search(title) or _CONTACT.search(title):
            continue
        # Registry responses project public file numbers and dates only.
        # A long SOS file number is not a personal contact.
        if x["source"] not in ("tx", "lei"):
            if "?" in url and _CONTACT.search(unquote(url.split("?", 1)[1])):
                continue
            text = _CONTACT.sub("[omitted]", text)
        rows.append(dict(x, text="" if _ACCESS.search(text) else text))
    ai = ai or r.Encoder()
    rows = ai.rank(rows, p.query, p.question)
    if p.local:
        return _follow(p, rows, ai)
    partial = set(p.sources) != {x.source for x in good if x.status != "partial"}
    suffix = " Coverage was incomplete." if partial else ""
    _, location = _location(p.question)
    if not rows:
        note = f" I couldn’t verify a connection to {location.name}." if location else ""
        if not good:
            return (
                "The selected indexes were unavailable." + note + " Try the public search link below.",
                _fallback(p),
            )
        return "No usable public matches came back." + (
            note or " That leaves the question open."
        ) + suffix, _fallback(p)
    q = r.normal(p.query)
    matched = [
        x for x in rows if re.search(r"(?<!\w)" + re.escape(q) + r"(?!\w)", r.normal(x["title"]))
    ]
    if p.mode == "Business":
        matched = [x for x in rows if r.normal(x["title"]).startswith(q)]
    if location and p.sources != ("tx",):
        regional = [x for x in matched if location.mentioned(x)]
        if regional:
            matched = regional
            suffix = (
                f" The records mention {location.name}. That alone doesn’t confirm a current location."
                + suffix
            )
        else:
            suffix = f" I couldn’t verify a connection to {location.name}." + suffix
    if p.mode == "Business" and matched:
        refs = [_citation(x) for x in matched[:4]]
        intro = (
            "The Texas active franchise taxpayer list returned"
            if p.sources == ("tx",)
            else "GLEIF’s legal entity index returned"
        )
        names = ", ".join(x["title"] for x in matched[:3])
        detail = (
            matched[0]["text"].removeprefix("Active franchise taxpayer list · ")
            if len(matched) == 1
            else ""
        )
        if detail == "Active franchise taxpayer list":
            detail = ""
        return f"{intro} {names}." + (" " + detail + "." if detail else "") + suffix, refs
    order = ("authors",) + _NAMES
    references = [x for x in matched if x["source"] in order and x["text"]]
    if references:
        references.sort(key=lambda x: (r.normal(x["title"]) != q, order.index(x["source"])))
        first = references[0]
        excerpt = first["text"].strip()
        if first["source"] == "wiki" and not excerpt.endswith((".", "!", "?", "…")):
            excerpt += "…"
        label = LABELS[first["source"]]
        response = f"{label} lists {first['title']} — {excerpt}"
        if first["source"] == "wiki":
            response = f"According to Wikipedia, “{excerpt}”"
        if (
            first["source"] == "authors"
            or sum(
                1 for x in references if x["source"] == first["source"] and r.normal(x["title"]) == q
            )
            > 1
        ):
            response += " Check the context to distinguish people with similar names."
        return response + suffix, [_citation(first)] + [_citation(x) for x in matched if x != first][:3]
    profiles = [x for x in matched if x["source"] in r.PROFILES]
    if profiles:
        examples = {}
        for x in profiles:
            examples.setdefault(LABELS[x["source"]], x)
        services = ", ".join(f"{label} ({x['title']})" for label, x in examples.items())
        return (
            f"I found matching public labels on {services}. A label alone can’t establish who controls a profile."
            + suffix,
            [_citation(x) for x in examples.values()],
        )
    if matched and p.sources[0] in ("news", "federal"):
        x = matched[0]
        date = f" on {x['date']}" if x.get("date") else ""
        prefix = "The DOJ published" if x["source"] == "news" else "The Federal Register published"
        return f"{prefix} “{x['title']}”{date}." + suffix, [_citation(y) for y in matched[:4]]
    return "I found related results, but I can’t verify a direct match." + suffix, [
        _citation(x) for x in rows[:3]
    ]
