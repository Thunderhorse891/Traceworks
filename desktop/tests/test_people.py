"""Offline public-name search tests using synthetic records."""

import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import people
import research as r


class PublicNameTests(unittest.TestCase):
    def setUp(self):
        gate = patch.object(people, "_next_book_request", 0.0)
        gate.start()
        self.addCleanup(gate.stop)
        mock = patch.object(r, "fetch")
        self.fetch = mock.start()
        self.addCleanup(mock.stop)

    def respond(self, source, data, name="Example Author"):
        self.fetch.return_value = json.dumps(data).encode()
        return people.search(source, name)

    def test_distinguishes_same_name_different_items(self):
        data = {
            "success": 1,
            "search": [
                {
                    "id": "Q13",
                    "label": "Example Author",
                    "description": "author (1826-1895)",
                    "url": "https://bad.test/",
                },
                {"id": "Q26", "label": "Example Author", "description": "novel"},
                {"id": "Q26", "label": "Other name"},
            ],
        }
        run = self.respond("wikidata", data, "Céline & 张")
        url, headers = self.fetch.call_args.args
        self.assertEqual("www.wikidata.org", urlsplit(url).hostname)
        self.assertEqual(["Céline & 张"], parse_qs(urlsplit(url).query)["search"])
        self.assertEqual({"User-Agent"}, set(headers))
        self.assertEqual(run.status, "found")
        self.assertEqual(len(run.rows), 2)
        self.assertEqual("https://www.wikidata.org/wiki/Q13", run.rows[0]["url"])
        self.assertEqual("author (1826–1895)", run.rows[0]["text"])
        self.assertEqual(run.rows[0]["title"], run.rows[1]["title"])
        self.assertEqual(run.digest, hashlib.sha256(self.fetch.return_value).hexdigest())

    def test_author_works_no_full_birth_or_contacts(self):
        author = dict(
            key="/authors/OL12A",
            name="Example Author",
            top_work="Example Book",
            work_count=1,
            birth_date="1 January 1826",
            death_date="May 1895",
            email="staff@example.org",
        )
        with patch.object(people.time, "monotonic", return_value=1234.0):
            run = self.respond("authors", {"numFound": 1, "docs": [author]})
            self.assertEqual(people.search("authors", "Second request").status, "skipped")
        self.assertEqual(run.status, "found")
        expected = dict(
            title="Example Author",
            source="authors",
            date="",
            url="https://openlibrary.org/authors/OL12A",
            text="Catalog lists 1 work · Featured title: Example Book · 1826–1895",
        )
        self.assertEqual(run.rows, [expected])
        self.assertNotIn("staff@example.org", str(run))
        self.fetch.assert_called_once()

    def test_malformed_results_not_misses(self):
        for data in [
            {},
            {"error": "fail", "search": []},
            {"search": {}},
            {"search": [None, {"id": "../Q42", "label": "spoof"}]},
            {"success": 0, "search": []},
        ]:
            self.assertEqual(self.respond("wikidata", data).status, "error")
        self.assertEqual(self.respond("wikidata", {"search": []}).status, "not_found")
        self.assertEqual(self.respond("authors", {"docs": [], "numFound": 1}).status, "error")

    def test_provider_rate_limit_in_body(self):
        run = self.respond("wikidata", {"error": {"code": "ratelimited"}})
        self.assertEqual(run.status, "blocked")
        self.assertEqual(run.detail, "Rate limited")

    def test_partial_data_and_contact_suppression(self):
        items = [
            {"id": "Q42", "label": "Title", "description": "staff@example.org"},
            {"id": "Q45", "label": "<script>"},
            {"id": "Q46", "label": "Title 2", "description": "555-555-5555"},
            {"id": "Q48", "label": "Title 3", "description": "123 Example Street"},
        ]
        run = self.respond("wikidata", {"search": items})
        self.assertEqual(run.status, "partial")
        self.assertEqual(len(run.rows), 3)
        for token in ("@", "<script>", "555", "Street"):
            self.assertNotIn(token, str(run.rows))

    def test_limit_and_no_sensitive_requests(self):
        for value in ("test@example.org", "555-123-1234", "2400 Example Drive", "https://example.org"):
            self.assertEqual("skipped", people.search("wikidata", value).status)
        with self.assertRaises(ValueError):
            people.search("unknown", "Name")
        self.fetch.assert_not_called()
        rows = [{"label": "Title", "id": f"Q{i}"} for i in range(1, 15)]
        self.assertEqual(len(self.respond("wikidata", {"search": rows}).rows), 8)

    def test_network_failures_do_not_become_misses(self):
        for code in (429, 401, 403, 502):
            self.fetch.side_effect = HTTPError("url", code, "secret", {}, None)
            run = people.search("wikidata", "Example")
            self.assertEqual("unavailable" if code == 502 else "blocked", run.status)
            self.assertNotIn("secret", str(run))
        self.fetch.side_effect = TimeoutError()
        self.assertEqual(people.search("wikidata", "Example").status, "unavailable")


if __name__ == "__main__":
    unittest.main()
