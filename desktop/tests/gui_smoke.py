"""Run in a Tk session. Exercise the real chat window without querying a live service."""

import os
from pathlib import Path
import sys
import tempfile
from threading import Event
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
if sys.platform == "win32" and (ROOT / "runtime/tcl").exists():
    os.environ["TCL_LIBRARY"] = str(ROOT / "runtime/tcl/tcl8.6")
    os.environ["TK_LIBRARY"] = str(ROOT / "runtime/tcl/tk8.6")

import tkinter as tk  # noqa: E402
import desktop as d  # noqa: E402
import research as r  # noqa: E402


def fixture(source, query):
    assert query == "Example"
    if source == "mastodon":
        return r.Run(source, query, r.now(), "blocked", "Login screen", [])
    row = dict(
        title="Example", url="https://example.org/" + source, text="Example mention in Canada", date=""
    )
    return r.Run(source, query, r.now(), "found", "", [row])


def exercise(root):
    app = d.App(root)
    errors = []
    root.report_callback_exception = lambda *e: errors.append(e)
    root.update()

    def ask(q):
        app.fill(q)
        app.describe()
        app.ask()
        start = time.monotonic()
        while app.busy and time.monotonic() - start < 4:
            root.update()
            time.sleep(0.01)
        root.update()
        assert not app.busy and not errors, errors
        return app.body.get("1.0", "end")

    assert app.visible and app.pane.winfo_ismapped()
    assert app.entry.winfo_width() > 200 and app.body.winfo_height() > 65
    assert app.ai.ready == (ROOT / "app/model/model.safetensors").exists()
    if (ROOT / "runtime").exists():
        assert (ROOT / "runtime/pythonw.exe").is_file()
        assert (ROOT / "app/start.py").is_file()
        assert app.ai.ready
    with patch.object(r, "search", side_effect=fixture) as calls:
        app.fill("@Example")
        app.describe()
        assert "GitHub" in app.hint.get() and not calls.called
        reply = ask("@Example")
        assert "GitHub" in reply and "incomplete" in reply and "login screen" not in reply.lower(), (
            reply
        )
        assert len(app.last.rows) == 3
        assert "Canada" in ask("Which of those mention Canada?")
        assert calls.call_count == 4
        app.copy()
        assert "example.org" in root.clipboard_get()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "answer.txt"
            with patch.object(d.filedialog, "asksaveasfilename", return_value=str(path)):
                app.save()
                assert "https://example.org" in path.read_text(encoding="utf-8")
        assert "OnLand" in ask("Where do I check deeds in Ontario, Canada?")
        assert "locally" in ask("Decode 849VCWC8+R9")
        assert not app.last.rows
        from contacts import Result

        with patch("contacts._search", return_value=Result()) as run:
            app.fill("test@example.org")
            app.describe()
            assert "full email" in app.hint.get() and not run.called
            for value in ("test@example.org", "202-555-0146"):
                output = ask(value)
                assert "no exact mention" in output
                assert value not in output and value not in app.last.plain()
                assert "google.com" not in app.last.plain() and "Search Google" in output
                assert not app.last.term and not app.last.rows
            assert run.call_count in (5, 7)
        assert calls.call_count == 4
    app.toggle(False)
    root.update()
    assert root.winfo_width() == 158 and not app.pane.winfo_ismapped()
    app.toggle()
    root.update()
    assert root.winfo_width() == app.width and app.pane.winfo_ismapped()
    gate = Event()

    def wait(*args):
        gate.wait(2)
        return d.assistant.Reply("Obsolete reply")

    with patch.object(d.assistant, "reply", side_effect=wait):
        app.fill("help")
        app.ask()
        assert app.busy
        app.clear()
        gate.set()
        root.after(150, root.quit)
        root.mainloop()
        assert not app.last and not app.busy
        assert d.GREETING in app.body.get("1.0", "end")
    assert not errors, errors
    print("Rook GUI OK · chat, preview, links, cancellation, follow-ups, local lookup, copy and save")


if __name__ == "__main__":
    root = tk.Tk()
    try:
        exercise(root)
    finally:
        root.destroy()
