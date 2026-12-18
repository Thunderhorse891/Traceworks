"""TraceWorks Scout. All working state lives in this application instance."""

from __future__ import annotations
import queue
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from urllib.parse import urlsplit
import webbrowser
import sys
import os
import json
import research as r
import brief

NAVY = "#10263b"
DEEP = "#193950"
TEAL = "#00695f"
MINT = "#63e5c5"
PALE = "#e1f5ef"
BG = "#f2f5f7"
LINE = "#d8e0e6"
MUTED = "#506779"
WHITE = "#ffffff"
AMBER = "#965317"
FONT = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"
DATES = {
    "tx": "Chartered",
    "lei": "Updated",
    "court": "Filed",
    "bluesky": "Created",
    "mastodon": "Created",
    "stack": "Created",
}
LABELS = {"Search": "Search", "Leads": "Leads", "Records": "Records", "Brief": "Brief"}


def wipe(box):
    for w in box.winfo_children():
        w.destroy()


def frame(parent, bg=None, **opts):
    return tk.Frame(parent, bg=bg or parent["bg"], **opts)


def label(parent, text, size=10, color=NAVY, bold=False, **kw):
    return tk.Label(
        parent,
        text=text,
        bg=parent["bg"],
        fg=color,
        anchor="w",
        justify="left",
        font=(FONT, size, "bold" if bold else "normal"),
        bd=0,
        padx=0,
        pady=0,
        **kw,
    )


def btn(parent, text, cmd, bg=TEAL, fg=WHITE, padx=12, pady=7, size=10):
    return tk.Button(
        parent,
        text=text,
        command=cmd,
        bg=bg,
        fg=fg,
        activebackground=DEEP,
        activeforeground=WHITE,
        font=(FONT, size, "bold"),
        padx=padx,
        pady=pady,
        cursor="hand2",
        relief="flat",
        overrelief="flat",
        bd=0,
        highlightthickness=0,
    )


def field(parent, var, secret=False):
    w = tk.Entry(
        parent,
        textvariable=var,
        bg=WHITE,
        fg=NAVY,
        relief="flat",
        font=(FONT, 11),
        bd=5,
        highlightthickness=1,
        highlightbackground="#adc1cc",
        highlightcolor=TEAL,
        show="*" if secret else "",
    )
    w.pack(fill="x", pady=(4, 8))
    return w


def card(parent, bg=WHITE):
    outline = frame(parent, LINE)
    outline.pack(fill="x", pady=(0, 8))
    body = frame(outline, bg, padx=14, pady=12)
    body.pack(fill="x", padx=1, pady=1)
    return body


def wrap(box, text, size=10, color=MUTED, bold=False, pady=(0, 5)):
    w = label(box, text, size, color, bold, wraplength=450)
    w.pack(fill="x", pady=pady)
    w.bind(
        "<Configure>",
        lambda e: (
            w.configure(wraplength=max(60, e.width - 4))
            if abs(int(w["wraplength"]) - e.width) > 5
            else None
        ),
    )
    return w


def workflow(query, mode, runs, saved):
    """Portable subset of makeSourceResult. Only explicitly selected evidence crosses the boundary."""
    sources = []
    for item in saved:
        source = item["source"]
        sources.append(
            dict(
                sourceId=source,
                sourceLabel=r.SOURCES.get(source, "Manual review"),
                sourceUrl=item["url"],
                queryUsed=query,
                queriedAt=item["when"],
                status=r.STATUS["FOUND"],
                confidence=r.TW["confidence"]["NOT_VERIFIED"],
                errorDetail=None,
                screenshot=None,
                rawHtml=None,
                data={k: item[k] for k in ("title", "text", "date", "match", "note")},
            )
        )
    return dict(
        schema="traceworks.review.v1",
        tier="desktop",
        mode=mode,
        query=query,
        generatedAt=r.now(),
        sources=sources,
        coverage=[
            dict(
                sourceId=x.source,
                status=x.status,
                queriedAt=x.when,
                detail=x.detail,
                responseSha256=x.digest,
            )
            for x in runs
        ],
    )


class App:
    def __init__(self, win):
        self.win = win
        self.ai = r.Encoder()
        self.q = tk.StringVar()
        self.goal = tk.StringVar()
        self.kind = tk.StringVar(value="Auto")
        self.focus = tk.StringVar()
        self.vars = {s: tk.BooleanVar() for s in r.SOURCES}
        self.keys = {}
        self.current = None
        self.mode = "General"
        self.plan = None
        self.new_session()
        self.inbox = queue.Queue()
        self.runid = 0
        self.pending = set()
        self.small = tk.PhotoImage(file=str(r.HERE / "small.png"))
        self.owl = tk.PhotoImage(file=str(r.HERE / "owl.png"))
        self.icon = None
        win.title("TraceWorks   ·   Scout")
        win.iconphoto(True, self.owl)
        self.scale = max(0.88, min(2, win.winfo_fpixels("1i") / 96))
        w, h = win.winfo_screenwidth(), win.winfo_screenheight()
        width = min(int(614 * self.scale), w - 30)
        height = min(int(774 * self.scale), h - int(110 * self.scale))
        self.width = width
        win.geometry(
            f"{width}x{height}+{max(0, w - width - 32)}+{max(10, h - height - int(76 * self.scale))}"
        )
        win.minsize(min(width, 455), min(height, 448))
        win.config(bg=BG)
        win.protocol("WM_DELETE_WINDOW", self.quit)
        win.report_callback_exception = self.fail
        head = frame(win, NAVY, padx=16, pady=11)
        head.pack(fill="x")
        label(head, "", image=self.small).pack(side="left", padx=(0, 7))
        label(head, "TraceWorks", 15, WHITE, True).pack(side="left")
        label(head, "  /  Scout", 12, MINT, True).pack(side="left")
        btn(head, "Float", self.collapse, MINT, NAVY, 12, 5).pack(side="right")
        btn(head, "New", self.clear, DEEP, WHITE, 10, 5).pack(side="right", padx=8)
        tabs = frame(win, WHITE)
        tabs.pack(fill="x")
        self.tabs = {}
        for key in LABELS:
            b = btn(tabs, key, lambda key=key: self.page(key), WHITE, MUTED, 6, 11)
            b.pack(side="left", expand=True, fill="x")
            self.tabs[key] = b
        self.foot = frame(win, WHITE, padx=16, pady=10)
        self.foot.pack(fill="x", side="bottom")
        self.info = label(self.foot, "", 9, MUTED)
        self.info.pack(side="bottom", anchor="w")
        self.actions = frame(self.foot)
        self.actions.pack(fill="x", pady=(0, 6))
        self.view = frame(win)
        self.view.pack(fill="both", expand=True)
        self.scroll = ttk.Scrollbar(self.view, orient="vertical")
        self.canvas = tk.Canvas(
            self.view, bg=BG, highlightthickness=0, bd=0, yscrollcommand=self.scroll.set
        )
        self.scroll.configure(command=self.canvas.yview)
        self.scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = frame(self.canvas, BG, padx=17, pady=15)
        self.window = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.window, width=e.width))
        self.body.bind(
            "<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )
        win.bind_all("<MouseWheel>", self.wheel, add="+")
        if sys.platform != "win32":
            win.bind_all("<Button-4>", self.wheel, add="+")
            win.bind_all("<Button-5>", self.wheel, add="+")
        win.bind("<Control-n>", lambda e: self.clear())
        win.bind("<Escape>", lambda e: self.collapse())
        win.bind("<Control-l>", lambda e: self.page("Search"))
        for var in (self.q, self.goal, self.kind):
            var.trace_add("write", self.edited)
        self.page("Search")
        win.after(100, self.poll)

    def new_session(self):
        self.active = ""
        self.active_mode = "General"
        self.history = []
        self.rows = []
        self.saved = {}
        self.focus.set("")
        self.completed = []

    def fail(self, kind, value, trace):
        if sys.stderr is not None:
            import traceback

            traceback.print_exception(kind, value, trace)
        messagebox.showerror(
            "TraceWorks",
            f"Could not complete this action ({kind.__name__}). Please check the input and try again.",
            parent=self.win,
        )

    def wheel(self, e):
        if self.win.grab_current() is not None or self.canvas.yview() == (0.0, 1.0):
            return
        if isinstance(e.widget, ttk.Combobox):
            return "break"
        up = e.num == 4 or e.delta > 0
        self.canvas.yview_scroll(-2 if up else 2, "units")
        return "break"

    def counts(self):
        if self.icon is not None:
            self.tag.configure(
                text="Looking…"
                if self.pending
                else (str(len(self.rows)) + " found" if self.rows else "SCOUT")
            )
        for key, name in LABELS.items():
            n = {"Brief": len(self.saved), "Leads": len(self.rows)}.get(key)
            self.tabs[key].configure(
                text=name + (f"  {n}" if n else ""),
                bg=PALE if self.current == key else WHITE,
                fg=TEAL if self.current == key else MUTED,
            )

    def page(self, key, keep=False):
        y = self.canvas.yview()[0] if keep else 0
        self.current = key
        wipe(self.body)
        wipe(self.actions)
        self.counts()
        self.info.configure(
            text="Working in memory   ·   Only exported files persist in Scout", fg=MUTED
        )
        {"Search": self.home, "Leads": self.leads, "Records": self.records, "Brief": self.brief}[key]()
        self.canvas.update_idletasks()
        self.canvas.yview_moveto(y)

    def home(self):
        top = frame(self.body)
        top.pack(fill="x", pady=(0, 10))
        label(top, "Find public sources", 16, NAVY, True).pack(side="left")
        label(top, "Local AI on" if self.ai.ready else "Keyword mode", 9, TEAL, True).pack(
            side="right", pady=4
        )
        c = card(self.body)
        label(c, "Public search term", 10, NAVY, True).pack(anchor="w")
        self.entry = field(c, self.q)
        wrap(c, "Use one name, company, @handle or public phrase. Leave out case details.", 9)
        label(c, "What should Scout look for?   ·   Optional, stays here", 10, NAVY, True).pack(
            anchor="w", pady=(4, 0)
        )
        field(c, self.goal)
        row = frame(c)
        row.pack(fill="x", pady=(2, 0))
        choice = ttk.Combobox(
            row, values=r.MODES, textvariable=self.kind, state="readonly", width=13, font=(FONT, 10)
        )
        choice.pack(side="left")
        choice.bind("<MouseWheel>", lambda e: "break")
        self.guess = label(row, "", 10, TEAL, True)
        self.guess.pack(side="left", padx=10)
        self.planbox = card(self.body)
        self.entry.focus_set()
        self.edited()

    def edited(self, *args):
        if self.current != "Search":
            return
        raw = self.q.get()
        mode = self.kind.get()
        if mode == "Auto":
            mode = self.ai.suggest(raw, self.goal.get())
        if "@" in raw.strip()[1:]:
            mode = "Web only"
        self.mode = mode
        self.guess.configure(
            text=("Suggested   ·   " if self.kind.get() == "Auto" else "Selected   ·   ") + mode
        )
        if self.plan != mode:
            self.plan = mode
            defaults = set(r.DEFAULTS[mode])
            for s, var in self.vars.items():
                var.set(s in defaults)
            self.source_box()
        elif not self.planbox.winfo_children():
            self.source_box()
        self.update_actions()

    def source_box(self):
        c = self.planbox
        wipe(c)
        top = frame(c)
        top.pack(fill="x")
        label(top, "Search in Scout", 11, NAVY, True).pack(side="left")
        btn(top, "API keys", self.settings, PALE, TEAL, 9, 4, 9).pack(side="right")
        grid = frame(c)
        grid.pack(fill="x", pady=(7, 6))
        allowed = tuple(s for s in r.SOURCES if self.mode != "Web only" or s == "brave")
        for i, s in enumerate(allowed):
            locked = s in r.KEYED and not self.keys.get(s)
            if locked:
                self.vars[s].set(False)
            check = tk.Checkbutton(
                grid,
                text=r.SOURCES[s] + ("   · key" if locked else ""),
                variable=self.vars[s],
                onvalue=True,
                offvalue=False,
                bg=WHITE,
                activebackground=PALE,
                fg=NAVY,
                anchor="w",
                highlightthickness=0,
                padx=0,
                pady=3,
                disabledforeground="#728393",
                font=(FONT, 10),
                command=self.update_actions,
                state="disabled" if locked else "normal",
            )
            check.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0, 6))
        for j in (0, 1):
            grid.columnconfigure(j, weight=1)
        wrap(c, r.TIPS[self.mode], 9, MUTED, pady=(4, 0))
        if self.mode in ("Courts", "Property", "Web only"):
            btn(c, "Open records & web links", lambda: self.page("Records"), PALE, TEAL, 10, 5, 9).pack(
                anchor="w", pady=(8, 0)
            )

    def selected(self):
        return [
            s
            for s, v in self.vars.items()
            if v.get()
            and (s not in r.KEYED or self.keys.get(s))
            and (self.mode != "Web only" or s == "brave")
        ]

    def update_actions(self):
        wipe(self.actions)
        sel = self.selected()
        if self.pending:
            btn(self.actions, "View progress", lambda: self.page("Leads")).pack(side="right")
            self.info.configure(text="Search in progress. Stop in Leads to start over.")
            return
        n = len(sel)
        if not n:
            btn(self.actions, "View web & records", lambda: self.page("Records")).pack(side="right")
            self.info.configure(text="Pick an index above or open the browser options.", fg=MUTED)
            return
        btn(self.actions, "Web & records", lambda: self.page("Records"), PALE, TEAL).pack(side="left")
        b = btn(self.actions, f"Search {n} source" + ("s" if n != 1 else ""), self.run)
        b.pack(side="right")
        try:
            q = r.term(self.q.get())
            self.info.configure(
                text=f"Checked services receive “{q[:42] + ('…' if len(q) > 42 else '')}” and may log it.",
                fg=MUTED,
            )
        except ValueError:
            b.configure(state="disabled")
            self.info.configure(
                text="Only the public term goes to checked services. They may log it.", fg=MUTED
            )

    def settings(self):
        d = self.dialog("Optional API keys")
        wrap(
            d,
            "Use only approved provider keys. They stay in memory until you clear them or quit. Provider usage may cost money.",
            10,
        )
        fields = {}
        for s in r.KEYED:
            label(
                d,
                r.SOURCES[s] + ("   ·   opinions" if s == "court" else "   ·   web index"),
                10,
                NAVY,
                True,
            ).pack(anchor="w", pady=(8, 0))
            fields[s] = tk.StringVar(value=self.keys.get(s, ""))
            field(d, fields[s], True)

        def save():
            self.keys = {s: v.get().strip() for s, v in fields.items() if v.get().strip()}
            d.master.destroy()
            self.source_box()
            self.update_actions()

        def forget():
            for v in fields.values():
                v.set("")
            save()

        row = frame(d)
        row.pack(fill="x", pady=(10, 0))
        btn(row, "Clear keys", forget, PALE, TEAL).pack(side="left")
        btn(row, "Use this session", save).pack(side="right")

    def dialog(self, title):
        d = tk.Toplevel(self.win)
        d.title(title)
        d.configure(bg=WHITE)
        d.transient(self.win)
        d.grab_set()
        d.bind("<Escape>", lambda e: d.destroy())
        width = min(self.win.winfo_screenwidth() - 30, int(490 * self.scale))
        x = max(0, min(self.win.winfo_rootx() + 22, d.winfo_screenwidth() - width - 15))
        y = max(10, min(self.win.winfo_rooty() + 50, d.winfo_screenheight() - int(550 * self.scale)))
        d.geometry(f"+{x}+{y}")
        d.minsize(width, 120)
        box = frame(d, WHITE, padx=22, pady=18)
        box.pack(fill="both", expand=True)
        label(box, title, 15, NAVY, True).pack(anchor="w", pady=(0, 12))
        return box

    def discard(self):
        return not self.saved or messagebox.askyesno(
            "New research",
            "Clear your selected leads and notes? Export your brief first if you want to keep it.",
            parent=self.win,
        )

    def clear(self):
        if not self.discard():
            return
        self.cancel(False)
        self.new_session()
        self.current = None
        self.plan = None
        self.q.set("")
        self.goal.set("")
        self.kind.set("Auto")
        self.page("Search")

    def activate(self, query):
        if self.active != query:
            if not self.discard():
                return False
            self.new_session()
            self.active = query
        self.active_mode = self.mode
        return True

    def run(self):
        chosen = self.selected()
        if self.pending or not chosen:
            return
        try:
            query = r.term(self.q.get())
        except ValueError as err:
            return messagebox.showinfo("Search", str(err), parent=self.win)
        if not self.activate(query):
            return
        self.runid += 1
        self.pending = set(chosen)
        self.rows = []
        for previous in self.history:
            previous.rows.clear()
        self.completed.extend(self.history)
        self.history = []
        self.focus.set("")
        self.page("Leads")

        def work(runid, s, key):
            response = r.search(s, query, key)
            self.inbox.put((runid, response))

        for s in chosen:
            threading.Thread(
                target=work, args=(self.runid, s, self.keys.get(s, "")), daemon=True
            ).start()
        self.win.after(24000, lambda token=self.runid: self.expire(token))

    def expire(self, token):
        if self.pending and self.runid == token:
            self.cancel()

    def cancel(self, render=True):
        self.runid += 1
        for s in self.pending:
            self.history.append(
                r.Run(
                    s,
                    self.active,
                    r.now(),
                    r.STATUS["UNAVAILABLE"],
                    "Stopped · request may have reached service",
                    [],
                )
            )
        self.pending.clear()
        if render:
            self.page("Leads")

    def poll(self):
        changed = False
        try:
            while True:
                token, run = self.inbox.get_nowait()
                if token != self.runid or run.source not in self.pending:
                    continue
                self.pending.remove(run.source)
                self.history.append(run)
                seen = {row["url"] for row in self.rows}
                for item in run.rows:
                    if item["url"] not in seen:
                        self.rows.append(dict(item, when=run.when, note=""))
                        seen.add(item["url"])
                changed = True
        except queue.Empty:
            pass
        self.win.after(110, self.poll)
        if changed:
            if self.current == "Leads":
                self.page("Leads", True)
            elif self.current == "Search":
                self.update_actions()
            elif self.current == "Brief":
                self.page("Brief", True)
            self.counts()

    def leads(self):
        if not self.active:
            return self.empty(
                "No search yet",
                "Pick the indexes to search or open a record portal. You can add links directly to your brief.",
            )
        top = frame(self.body)
        top.pack(fill="x")
        label(
            top,
            "Looking up sources…"
            if self.pending
            else f"{len(self.rows)} lead" + ("s" if len(self.rows) != 1 else ""),
            16,
            NAVY,
            True,
        ).pack(side="left")
        btn(top, "Source log", self.log, WHITE, TEAL, 9, 5, 9).pack(side="right")
        wrap(self.body, self.active, 11, TEAL, True, (4, 6))
        errors = sum(x.status not in ("found", "not_found") for x in self.history)
        summary = f"{len(self.history)} of {len(self.history) + len(self.pending)} checked"
        if errors:
            summary += f"    ·    {errors} incomplete"
        wrap(self.body, summary, 10, AMBER if errors else MUTED, False, (0, 8))
        if self.pending:
            btn(self.actions, "Stop waiting", self.cancel, DEEP, WHITE).pack(side="right")
            self.info.configure(text="Requests already sent cannot be recalled.")
        else:
            btn(self.actions, "Review brief", lambda: self.page("Brief")).pack(side="right")
            self.info.configure(text="Matches are leads. Check the source before relying on it.")
        btn(self.actions, "Web & records", lambda: self.page("Records"), PALE, TEAL).pack(side="left")
        if not self.rows:
            wrap(
                self.body,
                (
                    "Waiting for responses…"
                    if self.pending
                    else "No usable leads returned. Check the source log for failures or try the official portals. A limited index cannot establish absence."
                ),
                11,
            )
            return
        if not self.pending:
            c = card(self.body)
            label(c, "Ask Scout about these results   ·   Local only", 10, NAVY, True).pack(anchor="w")
            bar = frame(c)
            bar.pack(fill="x", pady=(5, 0))
            btn(bar, "Find passages", lambda: self.page("Leads"), PALE, TEAL, 10, 5, 9).pack(
                side="right", padx=(8, 0)
            )
            w = field(bar, self.focus)
            w.bind("<Return>", lambda e: self.page("Leads"))
        ranked = self.ai.rank(self.rows, self.active, self.focus.get() or self.goal.get())
        if self.focus.get().strip():
            box = card(self.body, PALE)
            answers = self.ai.passages(ranked, self.focus.get())
            wrap(box, "Closest source passages", 11, TEAL, True)
            if not answers:
                wrap(box, "No close passage in these results. Try a more specific term.", 10)
            for quote, item in answers:
                wrap(box, quote, 10, NAVY, pady=(4, 3))
                btn(
                    box,
                    "Open " + r.SOURCES[item["source"]],
                    lambda u=item["url"]: self.open(u),
                    WHITE,
                    TEAL,
                    8,
                    4,
                    9,
                ).pack(anchor="w", pady=(0, 5))
            wrap(self.body, "All leads", 12, NAVY, True, (6, 8))
        for row in ranked:
            self.result(row)

    def log(self):
        d = self.dialog("Source log")
        wrap(
            d,
            "Up to eight leads per index. No result means only that this search returned no eligible entries.",
            10,
        )
        for run in self.history:
            wrap(
                d,
                r.SOURCES[run.source] + "    ·    " + run.detail,
                10,
                TEAL if run.status in ("found", "not_found") else AMBER,
            )
        for s in sorted(self.pending):
            wrap(d, r.SOURCES[s] + "    ·    Waiting", 10)
        btn(d, "Close", d.master.destroy).pack(anchor="e", pady=(8, 0))

    def result(self, row, review=False):
        c = card(self.body)
        url = row["url"]
        source = row["source"]
        meta = r.SOURCES.get(source, "Manually added") + "    /    " + row["match"]
        if row["date"]:
            meta += "    ·    " + DATES.get(source, "Date") + " " + row["date"]
        wrap(c, meta, 9, TEAL, True)
        wrap(c, row["title"], 11, NAVY, True)
        if row["text"]:
            wrap(c, row["text"], 10)
        if review and row.get("note"):
            wrap(c, "Note   ·   " + row["note"], 10, NAVY)
        wrap(c, urlsplit(url).hostname or "", 9, MUTED)
        bar = frame(c)
        bar.pack(fill="x", pady=(4, 0))
        btn(bar, "Open source", lambda: self.open(url), DEEP, WHITE, 10, 5, 9).pack(side="left")
        if review:
            btn(bar, "Remove", lambda: self.remove(url), BG, MUTED, 9, 5, 9).pack(side="right")
            btn(bar, "Edit note", lambda: self.manual(row), PALE, TEAL, 9, 5, 9).pack(
                side="right", padx=7
            )
        else:

            def toggle():
                if url in self.saved:
                    if self.saved[url]["note"] and not messagebox.askyesno(
                        "Remove lead", "Remove this lead and its note?", parent=self.win
                    ):
                        return
                    del self.saved[url]
                else:
                    self.saved[url] = row.copy()
                pick.configure(text="Selected" if url in self.saved else "+ Add to brief")
                self.counts()

            pick = btn(
                bar, "Selected" if url in self.saved else "+ Add to brief", toggle, PALE, TEAL, 10, 5, 9
            )
            pick.pack(side="right")

    def remove(self, url):
        if self.saved[url]["note"] and not messagebox.askyesno(
            "Remove lead", "Remove this lead and its note?", parent=self.win
        ):
            return
        del self.saved[url]
        self.page("Brief", True)

    def empty(self, title, desc):
        label(self.body, title, 16, NAVY, True).pack(anchor="w", pady=(2, 10))
        wrap(self.body, desc, 11)
        btn(self.actions, "Go to search", lambda: self.page("Search")).pack(side="left")

    def open(self, url):
        if not r.public_url(url):
            return messagebox.showwarning(
                "Unsupported link", "Only public HTTPS links can be opened.", parent=self.win
            )
        try:
            if sys.platform == "win32":
                os.startfile(url)
            elif not webbrowser.open(url, new=2):
                raise OSError()
        except OSError:
            messagebox.showinfo(
                "Browser unavailable",
                "Open the following URL in your browser.\n\n" + url,
                parent=self.win,
            )

    def records(self):
        label(self.body, "Web & official records", 16, NAVY, True).pack(anchor="w", pady=(0, 9))
        c = card(self.body)
        try:
            q = r.term(self.q.get())
        except ValueError:
            q = ""
        if q:
            wrap(c, "Exact phrase   ·   “" + q + "”", 11, NAVY, True)
            wrap(
                c,
                "These buttons open browser searches. Topic buttons use Google. Check the original page before adding a source.",
                9,
            )
            grid = frame(c)
            grid.pack(fill="x")
            for i, (name, url) in enumerate(r.web_links(q, self.mode)):
                b = btn(grid, name, lambda u=url: self.open(u), PALE, TEAL, 6, 6, 9)
                b.grid(row=i // 3, column=i % 3, sticky="ew", padx=(0, 5), pady=3)
            for j in range(3):
                grid.columnconfigure(j, weight=1)
        else:
            wrap(
                c,
                "Enter a term on Search for direct web searches. Official portals below open without sending your term.",
                10,
            )
        wrap(self.body, "Official portals   /   Open and search manually", 11, NAVY, True, (7, 4))
        wrap(
            self.body,
            "Ranked for your topic. Portals receive no search term from Scout. Some require an account or fees.",
            9,
            MUTED,
            False,
            (0, 9),
        )
        for p in self.ai.prioritize(self.mode, self.goal.get()):
            c = card(self.body)
            btn(c, "Open", lambda u=p["url"]: self.open(u), PALE, TEAL, 10, 5, 9).pack(
                side="right", padx=(12, 0)
            )
            col = frame(c)
            col.pack(side="left", expand=True, fill="x")
            wrap(col, p["name"], 11, NAVY, True)
            wrap(col, p["note"], 9, pady=(0, 4))
            wrap(col, urlsplit(p["url"]).hostname, 9, TEAL, pady=0)
        btn(self.actions, "+ Add a source", self.manual).pack(side="right")
        btn(self.actions, "Back to search", lambda: self.page("Search"), PALE, TEAL).pack(side="left")
        self.info.configure(text="Browser history and website logging may retain your searches.")

    def brief(self):
        if not self.saved:
            self.empty(
                "Build a review brief",
                "Select a lead or add a public source. You can attach notes and export the selected material for review.",
            )
            btn(self.actions, "+ Add a source", self.manual).pack(side="right")
            return
        label(self.body, "Review brief", 16, NAVY, True).pack(anchor="w")
        wrap(self.body, self.active or "Manual sources", 11, TEAL, True, (4, 8))
        wrap(
            self.body,
            "Only selected leads, your notes and the search log are exported. Treat the file as sensitive.",
            10,
            MUTED,
            False,
            (0, 12),
        )
        for row in self.saved.values():
            self.result(row, True)
        btn(self.actions, "+ Source", self.manual, PALE, TEAL).pack(side="left")
        btn(self.actions, "Export brief", self.export).pack(side="right")
        btn(self.actions, "JSON", lambda: self.export(True), BG, TEAL).pack(side="right", padx=7)
        self.info.configure(text="Open the saved HTML in your browser to print or save a PDF.")

    def manual(self, row=None):
        if not row and self.pending:
            return messagebox.showinfo(
                "Search running",
                "Please let the current search finish or use Stop waiting in Leads.",
                parent=self.win,
            )
        d = self.dialog("Review note" if row else "Add a public source")
        if not row:
            try:
                query = r.term(self.q.get())
            except ValueError:
                query = self.active
            title = tk.StringVar()
            address = tk.StringVar()
            wrap(d, "For this brief   ·   " + (query or "Manual sources"), 10, TEAL, True)
            label(d, "Page or record title", 10, NAVY, True).pack(anchor="w")
            field(d, title).focus_set()
            label(d, "Public HTTPS link", 10, NAVY, True).pack(anchor="w")
            field(d, address)
        else:
            wrap(d, row["title"], 10, TEAL, True)
        label(d, "Your note   ·   Included in the export", 10, NAVY, True).pack(anchor="w")
        note = tk.Text(
            d, width=33, height=5, wrap="word", bg=BG, fg=NAVY, bd=0, padx=9, pady=8, font=(FONT, 10)
        )
        note.pack(fill="both", expand=True, pady=7)
        if row:
            note.insert("1.0", row["note"])
            note.focus_set()
        msg = label(
            d, "Use a public link without access tokens or private IDs.", 9, MUTED, wraplength=385
        )
        msg.pack(fill="x")

        def commit():
            memo = note.get("1.0", "end-1c").strip()
            if len(memo) > 5000:
                return msg.configure(text="Limit the note to 5,000 characters.", fg=AMBER)
            if row:
                row["note"] = memo
            else:
                link = address.get().strip()
                name = " ".join(title.get().split())
                if not r.public_url(link) or not 1 <= len(name) <= 220:
                    return msg.configure(
                        text="Enter a valid HTTPS URL and a title of 1 to 220 characters.", fg=AMBER
                    )
                if query == self.active and link in self.saved:
                    return msg.configure(text="Already selected. Use Edit note in Brief.", fg=AMBER)
                if not self.activate(query):
                    return
                self.saved[link] = dict(
                    source="manual",
                    title=name,
                    url=link,
                    text="",
                    date="",
                    match="User supplied",
                    note=memo,
                    when=r.now(),
                )
            d.master.destroy()
            self.page("Brief", bool(row))

        btn(d, "Save", commit).pack(anchor="e", pady=(10, 0))

    def export(self, as_json=False):
        if not self.saved:
            return
        if self.pending:
            return messagebox.showinfo(
                "Still searching",
                "Finish the search or stop waiting in Leads before exporting.",
                parent=self.win,
            )
        ext = ".json" if as_json else ".html"
        name = filedialog.asksaveasfilename(
            parent=self.win,
            title="Save review locally",
            initialfile="TraceWorks-review" + ext,
            defaultextension=ext,
            filetypes=[("Research data" if as_json else "Printable review", "*" + ext)],
        )
        if not name:
            return
        if not name.lower().endswith(ext):
            return messagebox.showwarning(
                "File type", "Choose a filename ending in " + ext, parent=self.win
            )
        inputs = (
            self.active or "Manual sources",
            self.active_mode,
            self.completed + self.history,
            list(self.saved.values()),
        )
        content = (
            json.dumps(workflow(*inputs), ensure_ascii=False, indent=2)
            if as_json
            else brief.render(*inputs)
        )
        try:
            from pathlib import Path

            Path(name).write_text(content, encoding="utf8")
        except OSError:
            return messagebox.showerror(
                "Save failed", "The file could not be saved. Choose a writable folder.", parent=self.win
            )
        self.info.configure(text="Saved   ·   " + os.path.basename(name), fg=TEAL)

    def collapse(self):
        if self.win.grab_current() is not None:
            return
        if self.icon is None:
            f = self.icon = tk.Toplevel(self.win)
            f.withdraw()
            f.overrideredirect(True)
            f.attributes("-topmost", True)
            f.configure(bg=NAVY)
            width, height = 100, 65 + int(23 * self.scale)
            self.pos = (
                max(0, f.winfo_screenwidth() - width - 35),
                max(0, f.winfo_screenheight() - height - int(92 * self.scale)),
            )
            f.geometry(f"{width}x{height}+{self.pos[0]}+{self.pos[1]}")
            face = label(f, "", image=self.owl, cursor="hand2")
            face.pack(anchor="center", pady=(0, 0))
            self.tag = label(f, "SCOUT", 9, MINT, True, cursor="hand2")
            self.tag.configure(padx=5, pady=1)
            self.tag.pack(anchor="center")
            if sys.platform == "win32":
                f.configure(bg="#ff00ff")
                face.configure(bg="#ff00ff")
                f.attributes("-transparentcolor", "#ff00ff")
            menu = tk.Menu(f, tearoff=False)
            menu.add_command(label="Open TraceWorks", command=self.show)
            menu.add_command(label="Quit", command=self.quit)

            def press(e):
                self.startdrag = (e.x_root, e.y_root, *self.pos)
                self.moved = False

            def motion(e):
                x, y, ox, oy = self.startdrag
                dx, dy = e.x_root - x, e.y_root - y
                if max(abs(dx), abs(dy)) > 4:
                    self.moved = True
                    self.pos = (
                        max(0, min(f.winfo_screenwidth() - width, ox + dx)),
                        max(0, min(f.winfo_screenheight() - height, oy + dy)),
                    )
                    f.geometry(f"+{self.pos[0]}+{self.pos[1]}")

            f.bind("<ButtonPress-1>", press)
            f.bind("<B1-Motion>", motion)
            f.bind("<ButtonRelease-1>", lambda e: None if self.moved else self.show())
            f.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))
        self.counts()
        self.win.withdraw()
        self.icon.deiconify()
        self.icon.lift()

    def show(self):
        if self.icon is not None:
            self.icon.withdraw()
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()

    def quit(self):
        self.show()
        if self.saved and not messagebox.askyesno(
            "Close TraceWorks",
            "Close and clear this session? Only exported files will remain.",
            parent=self.win,
        ):
            return
        self.runid += 1
        self.keys.clear()
        self.win.destroy()
