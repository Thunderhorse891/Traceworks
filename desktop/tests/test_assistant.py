"""End-to-end synthetic provider and conversation tests."""

import sys
from pathlib import Path
from threading import Event
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import research as r
import assistant as a
import people


class Chat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ai = r.Encoder()

    def test_examples_are_valid(self):
        for example in a.EXAMPLES:
            a.prepare(example)
        self.assertIn("Ada", a.reply(a.prepare("help"), self.ai).text)
        p = a.prepare("OSINT on Ada Lovelace")
        self.assertIn("wikidata", p.sources)
        self.assertIn("github", p.sources)
        self.assertEqual(p.query, "Ada Lovelace")

    def test_public_term_only_and_local_followup(self):
        def sample(source, query):
            return r.Run(
                source,
                query,
                r.now(),
                "found",
                "",
                [
                    dict(
                        title="Example",
                        url="https://example.org/" + source,
                        text="An example from Canada",
                    )
                ],
            )

        with (
            patch.object(r, "search", side_effect=sample) as wiki,
            patch.object(people, "search", side_effect=sample) as wd,
        ):
            p = a.prepare('Look up "Example" for our confidential client')
            # A single word general topic uses the encyclopedia only.
            first = a.reply(p, self.ai)
            wiki.assert_called_once_with("wiki", "Example")
            self.assertIn("Canada", first.text)
            more = a.reply(a.prepare("Which of those mention Canada?", first), self.ai, first)
            self.assertIn("Canada", more.text)
            self.assertEqual(wiki.call_count, 1)
            self.assertFalse(wd.called)
            self.assertNotIn("confidential", first.plain())
            self.assertIn("https://example.org/", more.plain())

    def test_blocked_and_timeout_keep_good_results(self):
        gate = Event()

        def sample(source, query):
            if source == "bluesky":
                gate.wait(1)
            if source == "mastodon":
                raise TimeoutError
            if source == "stack":
                return r.Run(source, query, r.now(), "blocked", "I hit a login screen", [])
            return r.Run(
                source,
                query,
                r.now(),
                "found",
                "",
                [dict(title="Example", url="https://example.org/" + source, text="Example")],
            )

        try:
            with patch.object(r, "search", side_effect=sample):
                rep = a.reply(a.prepare("Find @Example online"), self.ai, timeout=0.25)
                self.assertIn("GitHub", rep.text)
                self.assertIn("incomplete", rep.text)
                self.assertNotIn("login", rep.plain())
                self.assertEqual(len(rep.rows), 1)
                self.assertTrue(all(r.public_url(x["url"]) for x in rep.sources))
        finally:
            gate.set()

    def test_failure_is_not_absence(self):
        with patch.object(r, "search", side_effect=OSError):
            rep = a.reply(a.prepare("Find @Example online"), self.ai)
            self.assertIn("unavailable", rep.text)
            self.assertFalse(rep.rows)
            self.assertIn("google.com", rep.plain())

    def test_unrelated_result_is_discarded(self):
        other = r.Run(
            "wiki",
            "Something different",
            r.now(),
            "found",
            "",
            [dict(title="Example", text="Decoy", url="https://example.org/")],
        )
        with patch.object(r, "search", return_value=other):
            self.assertNotIn("Decoy", a.reply(a.prepare("Example"), self.ai).plain())
