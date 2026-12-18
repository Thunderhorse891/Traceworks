"""Synthetic contract tests for the public indexes. No requests or credentials needed."""

import json
from pathlib import Path
import sys
import unittest
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from providers import SOURCES, parse, request

URL = "https://example.org/entry/123"
SOS = "secretary_of_state_sos_or_coa_file_number"
LEI = "ABCD1234EFGH5678IJKL"


def data(value):
    return json.dumps(value).encode()


def query(url):
    return parse_qs(urlsplit(url).query)


class Requests(unittest.TestCase):
    def test_search_only(self):
        for source in SOURCES:
            with self.subTest(source=source):
                url, headers = request(source, "A&B Research", "test-marker")
                parts = urlsplit(url)
                self.assertEqual(parts.scheme, "https")
                self.assertNotIn("test-marker", url)
                self.assertNotIn("A&B", url)
                if source not in ("brave", "court"):
                    self.assertFalse(headers)
        self.assertEqual(
            request("brave", "Example", "test-marker")[1], {"X-Subscription-Token": "test-marker"}
        )
        self.assertEqual(
            request("court", "Example", "test-marker")[1], {"Authorization": "Token test-marker"}
        )
        self.assertEqual(query(request("court", "Example", "test-marker")[0])["type"], ["o"])

    def test_key_and_query_errors(self):
        for key in ["", "invalid\r\nheader", "white space"]:
            for source in ["brave", "court"]:
                with self.assertRaises(ValueError):
                    request(source, "Example", key)
        for source, term in [("unknown", "a"), ("tx", "  "), ("github", "a in:email")]:
            with self.assertRaises(ValueError):
                request(source, term)

    def test_profile_search_fields(self):
        self.assertEqual(query(request("github", "hello")[0])["q"], ["hello in:login"])
        self.assertEqual(query(request("github", "Alpha Labs")[0])["q"], ['"Alpha Labs" in:name'])
        self.assertEqual(query(request("mastodon", "example")[0])["resolve"], ["false"])

    def test_tx_prefix_literal(self):
        params = query(request("tx", "A's & B")[0])
        self.assertEqual(params["$where"], ["starts_with(taxpayer_name, 'A''S & B')"])
        self.assertNotIn("address", params["$select"][0])
        self.assertNotIn("taxpayer_number", params["$select"][0])


class Responses(unittest.TestCase):
    def test_complete_contract(self):
        samples = {
            "github": {"items": [{"login": "example", "html_url": URL}]},
            "bluesky": {"actors": [{"handle": "example.test", "description": "Research"}]},
            "mastodon": {"accounts": [{"acct": "sample", "url": URL}]},
            "stack": {"items": [{"display_name": "Lab", "link": URL}]},
            "tx": [{"taxpayer_name": "LAB LLC", SOS: "000000001"}],
            "lei": {
                "data": [
                    {
                        "id": LEI,
                        "attributes": {
                            "entity": {"legalName": {"name": "Lab LLC"}, "jurisdiction": "US-TX"}
                        },
                    }
                ]
            },
            "news": {"results": [{"title": "Announcement", "date": "86400", "url": URL}]},
            "wiki": {"pages": [{"title": "Lab", "key": "Lab & Tech"}]},
            "federal": {
                "results": [
                    {"title": "Notice", "html_url": URL, "abstract": None, "excerpts": "Notice excerpt"}
                ]
            },
            "brave": {"web": {"results": [{"title": "Article", "url": URL}]}},
            "court": {
                "results": [
                    {
                        "caseName": "A v. B",
                        "absolute_url": "/opinion/123/a-v-b/",
                        "opinions": [{"snippet": "<b>Excerpt</b>"}],
                    }
                ]
            },
        }
        self.assertEqual(set(samples), set(SOURCES))
        rows = {}
        for source, sample in samples.items():
            with self.subTest(source=source):
                (row,) = parse(source, data(sample))
                rows[source] = row
                self.assertEqual(set(row), {"title", "url", "text", "date"})
                self.assertTrue(all(isinstance(value, str) for value in row.values()))
                self.assertTrue(row["url"].startswith("https://"))
        self.assertIn("Excerpt", rows["court"]["text"])
        self.assertIn("Lab%20%26%20Tech", rows["wiki"]["url"])
        self.assertEqual(rows["news"]["date"], "1970-01-02")
        self.assertEqual(rows["federal"]["text"], "Notice excerpt")

    def test_false_zero_prevention(self):
        for source in SOURCES:
            for raw in (
                b"<html>Hold on</html>",
                b'{"error":"denied"}',
                b"{}",
                b"null",
                b'{"results":{"x":1}}',
                b'{"items":[{}]}',
                b'{"results":[{}]}',
            ):
                with self.subTest(source=source, raw=raw):
                    with self.assertRaises(ValueError):
                        parse(source, raw)
        self.assertEqual(parse("tx", b"[]"), [])
        self.assertEqual(parse("github", b'{"items":[]}'), [])
        self.assertEqual(parse("brave", b'{"web":{"results":[]}}'), [])

    def test_public_only(self):
        account = {"acct": "sample", "url": URL}
        self.assertEqual(
            len(
                parse(
                    "mastodon",
                    data(
                        {
                            "accounts": [
                                account,
                                dict(account, locked=True),
                                dict(account, discoverable=False),
                                dict(account, suspended=True),
                            ]
                        }
                    ),
                )
            ),
            1,
        )
        self.assertFalse(
            parse(
                "bluesky",
                data(
                    {
                        "actors": [
                            {"handle": "hidden.example", "labels": [{"val": "!no-unauthenticated"}]}
                        ]
                    }
                ),
            )
        )

    def test_html_and_limits(self):
        sample = {
            "title": "X" * 512,
            "url": URL,
            "age": "Z" * 120,
            "description": "<script>discard</script><p>A &amp; B</p><b>entry</b>" + "Y" * 900,
        }
        rows = parse("brave", data({"web": {"results": [sample] * 70}}))
        self.assertEqual(len(rows), 8)
        self.assertTrue(rows[0]["text"].startswith("A & B entry"))
        for key, cap in (("title", 160), ("text", 420), ("date", 50)):
            self.assertLessEqual(len(rows[0][key]), cap)

    def test_business_record_link_and_minimization(self):
        sample = {
            "taxpayer_name": "A&B LLC",
            SOS: "001234",
            "sos_charter_date": "2024-03-11",
            "taxpayer_address": "do not include",
            "taxpayer_number": "do not include",
        }
        (record,) = parse("tx", data([sample]))
        self.assertNotIn("do not include", str(record))
        self.assertEqual(query(record["url"])[SOS], ["001234"])
        self.assertEqual(query(record["url"])["taxpayer_name"], ["A&B LLC"])
        self.assertEqual(record["date"], "2024-03-11")

    def test_external_opinion_links_rejected(self):
        with self.assertRaises(ValueError):
            parse("court", data({"results": [{"caseName": "Example", "absolute_url": "//example.org"}]}))


if __name__ == "__main__":
    unittest.main()
