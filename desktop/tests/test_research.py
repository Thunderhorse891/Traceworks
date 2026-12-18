import hashlib
from pathlib import Path
import sys
import unittest
from urllib.error import HTTPError, URLError
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import research as r


class ResearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ai = r.Encoder()

    def test_local_suggestions(self):
        self.assertEqual(self.ai.suggest("@example", ""), "Profiles")
        self.assertEqual(self.ai.suggest("Example Partners LLC", ""), "Business")
        self.assertEqual(self.ai.suggest("Example", "Probate filings in Travis County"), "Courts")
        self.assertEqual(self.ai.suggest("Example", "parcel and deed"), "Property")
        self.assertEqual(self.ai.suggest("example@example.org", "profiles"), "Web only")
        self.assertEqual(r.term("  @example  "), "example")
        for q in ("", "  ", "@", "https://example.org", "x" * 125):
            with self.assertRaises(ValueError):
                r.term(q)

    def test_portals_and_ranking(self):
        self.assertEqual(len(r.PORTALS), len({p["url"] for p in r.PORTALS}))
        self.assertGreaterEqual(len(r.PORTALS), 16)
        self.assertTrue(all(r.public_url(p["url"]) for p in r.PORTALS))
        self.assertIn("Williamson", self.ai.prioritize("Courts", "Williamson probate")[0]["name"])
        self.assertEqual(self.ai.prioritize("Property", "Williamson")[0]["category"], "Property")

    def test_url_screen(self):
        for url in [
            "http://example.org",
            "file:///tmp/a",
            "https://localhost/",
            "https://127.0.0.1/",
            "https://company.internal/a",
            "https://example.org@bad.site/",
            "https://a.com:88",
            "https://example.org/\n",
            "javascript:alert(1)",
            "https://example.org\\evil",
            "https://[bad/",
        ]:
            self.assertFalse(r.public_url(url), url)
        for k in r.MODES:
            for _, url in r.web_links("A & B", k):
                self.assertTrue(r.public_url(url))
                self.assertIn("%22A+%26+B%22", url)

    def test_malformed_and_blocked_are_not_misses(self):
        for exc, status in [
            (HTTPError("url", 429, "", None, None), "blocked"),
            (TimeoutError(), "unavailable"),
            (URLError("test"), "unavailable"),
            (ValueError("secret"), "error"),
        ]:
            run = r.search("github", "Example", reader=Mock(side_effect=exc))
            self.assertEqual(status, run.status)
            self.assertNotIn("secret", run.detail)
            self.assertFalse(run.rows)
        run = r.search("github", "Example", reader=lambda *a: b'{"items":[]}')
        self.assertEqual("not_found", run.status)
        self.assertEqual(r.search("github", "Example", reader=lambda *a: b"{}").status, "error")

    def test_rejected_links_and_digest(self):
        data = b'{"items":[{"login":"test","html_url":"file:///a"},{"login":"other","html_url":"https://example.org/other"}]}'
        run = r.search("github", "Example", reader=lambda *a: data)
        self.assertEqual("partial", run.status)
        self.assertEqual(len(run.rows), 1)
        self.assertEqual(run.digest, hashlib.sha256(data).hexdigest())

    def test_exact_labels_and_extractive_only(self):
        a = dict(title="Example", text="Supplier in Texas.", url="https://example.org/a")
        b = dict(title="Different", text="Filing date is unknown.", url="https://example.org/b")
        rows = self.ai.rank([b, a, a], "Example", "")
        self.assertEqual(len(rows), 2)
        self.assertEqual("Exact label", rows[0]["match"])
        self.assertEqual(self.ai.passages(rows, "What is the filing date?")[0][1]["url"], b["url"])
        self.assertEqual(self.ai.passages(rows, "   "), [])
        if self.ai.ready:
            self.assertEqual(len(self.ai.vec("hello")), 256)
            self.assertAlmostEqual(r.dot(self.ai.vec("hello"), self.ai.vec("hello")), 1.0, 5)
            self.assertGreater(
                r.dot(self.ai.vec("probate"), self.ai.vec("inheritance")),
                r.dot(self.ai.vec("probate"), self.ai.vec("spaceship")),
            )

    def test_no_secrets_in_reports(self):
        reader = Mock(return_value=b'{"web":{"results":[]}}')
        run = r.search("brave", "example", "fake-secret", reader)
        self.assertNotIn("fake-secret", str(run))
        self.assertNotIn("fake-secret", reader.call_args[0][0])
        self.assertEqual("fake-secret", reader.call_args[0][1]["X-Subscription-Token"])


if __name__ == "__main__":
    unittest.main()
