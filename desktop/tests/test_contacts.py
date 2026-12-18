"""End-to-end contact tests using reserved examples, with no live requests."""

import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import assistant
import contacts as c

EMAIL = "agent+demo@example.org"
PHONE = "202-555-0146"
FILING = "https://www.federalregister.gov/documents/2026/01/01/2026-00001/example"


class Contacts(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"ROOK_BRAVE_API_KEY": ""})
        env.start()
        self.addCleanup(env.stop)

    def test_intent_not_broad_fallback(self):
        with patch.object(c.r, "fetch", side_effect=AssertionError) as reader:
            for term in [EMAIL, PHONE]:
                for prompt in [
                    term,
                    "Find public profiles for " + term,
                    'OSINT on "' + term + '"',
                    "Who owns " + term + "?",
                    "Find public information by " + term,
                ]:
                    plan = assistant.prepare(prompt)
                    self.assertEqual(plan.mode, "Contact")
                    self.assertNotIn(term, plan.query + repr(plan))
                    self.assertEqual("gh_public" in plan.sources, term == EMAIL)
                    self.assertNotIn("web", plan.sources)
            for bad in [EMAIL + " and " + PHONE, "client " + EMAIL, "my password " + PHONE]:
                with self.assertRaises(ValueError):
                    assistant.prepare(bad)
            reader.assert_not_called()

    def test_exact_phone_mentions_and_export(self):
        def read(url, headers):
            host = urlsplit(url).hostname
            if host == "www.federalregister.gov":
                data = dict(
                    count=1,
                    results=[
                        dict(
                            title="Notice", html_url=FILING, excerpts="Hotline <em>(202) 555-0146</em>."
                        )
                    ],
                )
            elif host == "archive.org":
                data = dict(
                    response=dict(
                        numFound=2,
                        docs=[
                            dict(title="Other", identifier="miss", description="20255501460"),
                            dict(
                                title="Phone " + PHONE,
                                identifier="hit",
                                description="Line +1 (202) 555-0146",
                            ),
                        ],
                    )
                )
            else:
                raise AssertionError("Unexpected destination")
            return json.dumps(data).encode()

        with patch.object(c.r, "fetch", side_effect=read) as fetch:
            rep = assistant.reply(assistant.prepare("Search " + PHONE), None)
            self.assertEqual(fetch.call_count, 2)
            self.assertIn("2 public results", rep.text)
            self.assertIn(FILING, rep.plain())
            self.assertIn("archive.org/details/hit", rep.plain())
            self.assertNotIn("details/miss", rep.plain())
            self.assertNotIn(PHONE, rep.plain())
            self.assertNotIn("google.com", rep.plain())
            self.assertTrue(rep.sources[-1]["manual"])
            self.assertFalse(rep.rows)
            self.assertFalse(rep.term)

    def test_public_profile_only_after_verification(self):
        def read(url, headers):
            path = urlsplit(url).path
            if path == "/search/users":
                self.assertEqual(parse_qs(urlsplit(url).query)["q"], ['"' + EMAIL + '" in:email'])
                data = dict(
                    incomplete_results=False,
                    total_count=2,
                    items=[{"login": "Exact"}, {"login": "Other"}],
                )
            else:
                self.assertIn(path, ["/users/Exact", "/users/Other"])
                name = path.split("/")[-1]
                data = dict(
                    login=name,
                    email=EMAIL.upper() if name == "Exact" else None,
                    html_url="https://github.com/" + name,
                )
            return json.dumps(data).encode()

        with patch.object(c.r, "fetch", side_effect=read):
            result = c._github(c.terms.parse(EMAIL))
            self.assertEqual(len(result.rows), 1)
            self.assertEqual(result.rows[0]["url"], "https://github.com/Exact")
            self.assertNotIn(EMAIL, str(result))

    def test_federal_register_omits_list_when_zero(self):
        term = c.terms.parse(PHONE)
        with patch.object(c, "_json", return_value={"description": "No documents", "count": 0}):
            self.assertEqual(c._filings(term), c.Result())
        for bad in ({}, {"count": False}, {"count": 1}, {"count": -1}, {"count": 0, "results": None}):
            with (
                self.subTest(bad=bad),
                patch.object(c, "_json", return_value=bad),
                self.assertRaises((ValueError, KeyError)),
            ):
                c._filings(term)

    def test_unavailable_is_not_no_results(self):
        with patch.object(c.r, "fetch", return_value=b"<html>Sign in</html>"):
            rep = assistant.reply(assistant.prepare(EMAIL), None)
            self.assertIn("unavailable", rep.text)
            self.assertNotIn("no exact", rep.text)
            self.assertNotIn("Sign in", rep.text)
            self.assertNotIn(EMAIL, rep.plain())

    def test_no_mentions(self):
        with patch.object(c, "_search", return_value=c.Result()):
            rep = assistant.reply(assistant.prepare(PHONE), None)
            self.assertIn("no exact mention", rep.text)
            self.assertNotIn("unavailable", rep.text.lower())

    def test_missing_sources(self):
        def check(source, term):
            if source == "archive":
                raise TimeoutError
            return c.Result((), True)

        with patch.object(c, "_search", side_effect=check):
            rep = assistant.reply(assistant.prepare(PHONE), None)
            self.assertIn("Federal Register (partial)", rep.text)
            self.assertIn("Unavailable — Internet Archive", rep.text)

    def test_optional_web_no_secret_in_url(self):
        with patch.dict(os.environ, {"ROOK_BRAVE_API_KEY": "fake-test-key"}):
            with patch.object(
                c.r,
                "fetch",
                return_value=json.dumps(
                    {
                        "web": {
                            "results": [
                                {
                                    "url": "https://example.org/page",
                                    "title": "Public listing",
                                    "description": "Contact " + EMAIL,
                                },
                                {
                                    "url": "https://example.org/other",
                                    "title": "Near miss",
                                    "description": "x" + EMAIL,
                                },
                                {
                                    "url": "https://example.org/?q=agent%2Bdemo%40example.org",
                                    "title": "Echo",
                                    "description": EMAIL,
                                },
                            ]
                        }
                    }
                ).encode(),
            ) as reader:
                plan = assistant.prepare(EMAIL)
                self.assertIn("web", plan.sources)
                result = c._web(plan.contact)
                self.assertEqual(len(result.rows), 1)
                url, headers = reader.call_args.args
                self.assertNotIn("fake-test-key", url)
                self.assertEqual(headers["X-Subscription-Token"], "fake-test-key")
                self.assertEqual(result.rows[0]["url"], "https://example.org/page")

    def test_no_false_web_mentions(self):
        term = c.terms.parse(EMAIL)
        for bad in [
            "<script>" + EMAIL + "</script>",
            "leaked credentials " + EMAIL,
            "login " + EMAIL + ".other",
        ]:
            self.assertIsNone(c._record(term, "web", "test", bad, "https://example.org/"))
