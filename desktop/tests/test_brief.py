"""The review export is an offline selection, never a dump of the full session."""

from html.parser import HTMLParser
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from brief import render
from research import STATUS, Run

WHEN = "2026-03-08T19:41:26+00:00"
URL = "https://example.org/record?a=1&b=2"
HASH = "7b" * 32


def entry(**fields):
    values = dict(
        source="tx",
        title="Example & Co",
        url=URL,
        text="An excerpt",
        date="2020-01-01",
        match="Term in title",
        note="Check filing",
        when=WHEN,
    )
    return {**values, **fields}


def run(**fields):
    values = dict(
        source="tx",
        query="this-query-field-is-private-to-the-run",
        when=WHEN,
        status=STATUS["FOUND"],
        detail="2 returned",
        rows=[entry(), entry(title="not selected", note="unsaved note")],
        digest=HASH,
    )
    return Run(**{**values, **fields})


class Document(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.links = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        if tag == "a":
            self.links.append(dict(attrs))


class TestBrief(unittest.TestCase):
    def test_only_saved_rows_and_summary(self):
        html = render("Example", "Business", [run()], [entry()])
        for expected in [
            "Example &amp; Co",
            "Check filing",
            "Texas franchise tax",
            "2 returned",
            "2026-03-08 19:41:26 UTC",
            "Charter date 2020-01-01",
            "Term in title",
        ]:
            self.assertIn(expected, html)
        for private in ["not selected", "unsaved note", "private-to-the-run"]:
            self.assertNotIn(private, html)
        self.assertNotIn(HASH, html.partition("<footer>")[0])
        self.assertEqual(html.count(HASH), 1)
        self.assertIn(HASH, html.partition("<footer>")[2])
        doc = Document(html)
        self.assertEqual([link["href"] for link in doc.links], [URL])
        self.assertEqual(doc.links[0]["referrerpolicy"], "no-referrer")

    def test_manual_entry_only(self):
        html = render("", "Property", [], [entry(source="manual")])
        self.assertIn("Manual entry", html)
        self.assertIn("Recorded 2026-03-08", html)
        self.assertIn("No automated source checks", html)
        self.assertIn("grantor and grantee", html)
        self.assertNotIn("Term in title", html)
        self.assertNotIn("<footer>", html)

    def test_escaping_and_no_assets(self):
        payload = '"><img src="https://example.org/tracker"><script>alert(1)</script>'
        record = entry(title=payload, text=payload, match=payload, note=payload, date=payload)
        html = render(payload, payload, [run(detail=payload, digest=payload)], [record])
        doc = Document(html)
        self.assertFalse(set(doc.tags) & {"script", "img", "iframe", "link", "object", "form"})
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn(payload, html)
        self.assertNotIn("<footer>", html)
        self.assertIn("default-src 'none'", html)
        self.assertIn("@media print", html)

    def test_rejects_invalid_links(self):
        for link in (
            "javascript:alert(1)",
            "http://example.org",
            "https://127.0.0.1",
            "https://a:b@example.org/",
            "file:///C:/record",
            "https://a.local/",
        ):
            with self.subTest(link=link):
                html = render("Example", "General", [], [entry(url=link)])
                self.assertFalse(Document(html).links)
                self.assertNotIn(link, html)
                self.assertIn("Link omitted", html)

    def test_statuses_and_limits(self):
        checks = [
            run(status=STATUS[s], digest="", detail="", rows=[])
            for s in ["PARTIAL", "NOT_FOUND", "UNAVAILABLE", "BLOCKED", "SKIPPED", "ERROR"]
        ]
        html = render("Example", "Courts", checks, [])
        for text in [
            "Partial",
            "No results returned",
            "Unavailable",
            "Blocked",
            "Skipped",
            "Error",
            "No sources were selected",
            "cannot establish identity",
            "cannot establish absence",
            "probate case index",
        ]:
            self.assertIn(text, html)
        self.assertNotIn("SHA-256", html)


if __name__ == "__main__":
    unittest.main()
