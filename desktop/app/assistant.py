"""One question in, one sourced reply out. No logging or background monitoring."""

from __future__ import annotations

from dataclasses import dataclass
from queue import Queue, Empty
from threading import Thread
from time import monotonic
import re

import answers
import contacts
import land
import people
import research as r

LABELS = {
    **answers.LABELS,
    **contacts.LABELS,
    "photon": "Photon",
    "census": "US Census",
    "metro": "NYC Open Data",
    "sales": "Land Registry",
    "parcel": "County GIS",
}
EXAMPLES = (
    "Who was Ada Lovelace?",
    "Find public profiles for @NASA",
    "Where do I check a deed in Ontario, Canada?",
    "Map “Eiffel Tower, Paris, France”",
    "Who owns 700 Lavaca St, Travis County, TX?",
    "Search public mentions of info@example.org",
    "Search +1 202-555-0146",
)


@dataclass(frozen=True)
class Reply:
    text: str
    sources: tuple = ()
    term: str = ""
    rows: tuple = ()
    stamp: str = ""
    pending: str = ""

    def plain(self):
        lines = [self.text]
        if self.stamp:
            lines.extend(["", "Answered " + self.stamp])
        for i, ref in enumerate(self.sources, 1):
            if ref.get("manual"):
                # Search links contain the original contact. Only export direct citations.
                continue
            lines.extend(["", f"[{i}] {ref['title']}", ref["url"]])
        return "\n".join(lines)


def prepare(question, previous=None):
    if len(question) > 500:
        raise ValueError("Keep the question under 500 characters.")
    if question.strip().rstrip("?!.").lower() in {
        "help",
        "examples",
        "hello",
        "hi",
        "hello rook",
        "hey rook",
        "what can you do",
    }:
        return answers.Plan("", "Help", (), True, question)
    contact = contacts.plan(question)
    if contact:
        return contact
    if previous and previous.pending and len(question) <= 95:
        # A response to a geography clarification is local. Never forward a prior case question.
        code, places = land.region(question)
        if (code or places) and not re.search(
            r"\b(?:find|who|search|where|what|show|map|tell|lookup|look up)\b|[@?]", question, re.I
        ):
            if previous.pending == "Property":
                return land.Request("Property records in " + question)
            return answers.Plan("", previous.pending, (), True, previous.pending + " in " + question)
    return land.plan(question) or answers.plan(question, previous.term if previous else "")


def _collect(plan, timeout):
    """Each provider has a fixed destination. Late and failed results do not block others."""
    pending = Queue()

    def get(source):
        try:
            run = (people.search if source in people.LABELS else r.search)(source, plan.query)
        except Exception:
            run = None
        pending.put((source, run))

    until = monotonic() + timeout
    for source in plan.sources:
        Thread(target=get, args=(source,), daemon=True).start()
    runs = {}
    for _ in plan.sources:
        try:
            source, result = pending.get(timeout=max(0, until - monotonic()))
        except Empty:
            break
        if result and result.query == plan.query and result.source == source:
            runs[source] = result
    return [runs[s] for s in plan.sources if s in runs]


def reply(plan, model, previous=None, timeout=15):
    if plan.mode == "Help":
        return Reply(
            "Try one of these questions\n\n"
            + "\n\n".join(EXAMPLES)
            + "\n\nUse double quotes around a public term. Ask “Tell me more” after a name search."
        )
    if isinstance(plan, contacts.ContactPlan):
        text, sources = contacts.answer(plan, timeout)
        return Reply(text, sources, stamp=r.now())
    term, rows = "", ()
    if isinstance(plan, land.Request):
        text, sources = land.answer(plan)
    else:
        runs = [] if plan.local else _collect(plan, timeout)
        if plan.mode == "Follow-up" and previous:
            term, rows = previous.term, previous.rows
        elif runs:
            term = plan.query
            rows = tuple(
                dict(row, source=run.source)
                for run in runs
                if run.status in (r.STATUS["FOUND"], r.STATUS["PARTIAL"])
                for row in run.rows
            )
        text, sources = answers.answer(plan, runs, model, rows)
        if plan.mode == "Profiles":
            # User-opened web searches are leads only. No automatic page retrieval.
            links = dict(r.web_links(plan.query, plan.mode))
            for label in ("Public profiles", "Video & creators", "Posts & forums"):
                if len(sources) < 5 and label in links:
                    sources.append(
                        dict(title="Search the web · " + label, url=links[label], text="Manual search")
                    )
    refs = tuple(x for x in sources if r.public_url(x.get("url", "")))
    pending = plan.mode if not refs and text.startswith(("Which country", "Do you mean")) else ""
    return Reply(text, refs, term, rows, r.now(), pending)
