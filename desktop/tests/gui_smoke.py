"""Run separately in a graphical session. No real index calls or desktop changes."""

from pathlib import Path
import json
import sys
import tempfile
import time
import tkinter as tk
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import desktop as d
import research as r


def all_widgets(root):
    for child in root.winfo_children():
        yield child
        yield from all_widgets(child)


def press(parent, text):
    next(w for w in all_widgets(parent) if isinstance(w, tk.Button) and w["text"] == text).invoke()
    root.update()


def simulate(s, q, key):
    assert q == "Example"
    results = [
        dict(title="Example", url="https://example.org/" + s, text="Filing date 2024", date="", source=s)
    ]
    return r.Run(s, q, r.now(), "found", "1 returned", results, "a" * 64)


def run():
    app = d.App(root)
    errors = []
    root.report_callback_exception = lambda *e: errors.append(e)
    root.update()
    app.q.set("@Example")
    app.goal.set("Profiles and public mentions localOnly")
    assert len(app.selected()) == 4
    app.vars["stack"].set(False)
    app.page("Records")
    app.page("Search")
    assert not app.vars["stack"].get()
    with patch.object(r, "search", side_effect=simulate):
        app.run()
        start = time.time()
        while app.pending and time.time() - start < 4:
            root.update()
            time.sleep(0.01)
    assert app.current == "Leads" and len(app.rows) == 3 and not app.pending
    app.focus.set("what is the filing date?")
    press(app.body, "Find passages")
    press(app.body, "+ Add to brief")
    app.page("Brief")
    assert len(app.saved) == 1
    press(app.body, "Edit note")
    dialog = root.grab_current()
    next(w for w in all_widgets(dialog) if isinstance(w, tk.Text)).insert("1.0", "Verify in source")
    press(dialog, "Save")
    with tempfile.TemporaryDirectory() as folder:
        for ext in ["html", "json"]:
            target = Path(folder) / ("review." + ext)
            with patch.object(d.filedialog, "asksaveasfilename", return_value=str(target)):
                app.export(ext == "json")
            text = target.read_text(encoding="utf8")
            assert (
                "localOnly" not in text
                and "Verify in source" in text
                and "what is the filing date?" not in text
            )
            if ext == "json":
                report = json.loads(text)
                assert len(report["sources"]) == 1 and len(report["coverage"]) == 3
                assert report["sources"][0]["confidence"] == "not_verified"
    app.collapse()
    root.update()
    assert app.icon.winfo_viewable() and not root.winfo_viewable()
    app.show()
    root.update()
    assert root.winfo_viewable()
    with patch.object(d.messagebox, "askyesno", return_value=True):
        app.clear()
    assert not app.saved and not app.rows
    app.q.set("info@example.org")
    assert app.mode == "Web only" and app.selected() == []
    app.manual()
    root.update()
    dlg = root.grab_current()
    entries = [w for w in all_widgets(dlg) if isinstance(w, tk.Entry)]
    entries[0].insert(0, "Example")
    entries[1].insert(0, "https://example.org/record")
    press(dlg, "Save")
    assert app.saved["https://example.org/record"]["source"] == "manual"
    app.page("Search")
    app.q.set("Company LLC")
    with patch.object(d.messagebox, "askyesno", return_value=False):
        assert not app.activate("Company LLC")
        assert len(app.saved) == 1
    assert not errors, errors
    print("GUI checks passed")


if __name__ == "__main__":
    root = tk.Tk()
    try:
        run()
    finally:
        root.destroy()
