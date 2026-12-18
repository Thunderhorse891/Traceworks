"""Rook's single floating question box. Only the Tk thread updates the window."""

from __future__ import annotations

import ctypes
import os
from pathlib import Path
from queue import Queue, Empty
import sys
from threading import Thread
import tkinter as tk
from tkinter import filedialog
from urllib.parse import urlsplit
import webbrowser

import assistant
import research as r

WIN = sys.platform == "win32"
KEY = "#031107" if WIN else "#e3e9ef"
PANEL, INK, LINE = "#111b2c", "#f2f6fb", "#324157"
MINT, MUTED, INPUT = "#70efda", "#a7b7cc", "#202f45"
GREETING = "What would you like to look up?"
IDLE = "Search a name, email, phone or property. Type help for examples."


class App:
    def __init__(self, root):
        self.root = root
        root.withdraw()
        root.title("Rook · TraceWorks")
        root.configure(bg=KEY)
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        if WIN:
            root.wm_attributes("-transparentcolor", KEY)
        self.ai = r.Encoder()
        self.mail = Queue()
        self.busy = False
        self.visible = True
        self.last = None
        self.version = 0
        self.preview = None
        self.drag = None
        self.avatar = tk.PhotoImage(file=str(r.HERE / "rook.png"))
        self.icon = tk.PhotoImage(file=str(r.HERE / "small.png"))
        root.iconphoto(True, self.icon)
        self.face = "Segoe UI" if WIN else "DejaVu Sans"
        self.width = min(445, root.winfo_screenwidth() - 8)
        self.expanded = min(376, max(246, root.winfo_screenheight() - 310))
        self.card = min(310, self.expanded)
        self.base = 190
        self.right = root.winfo_screenwidth() - 24
        self.bottom = root.winfo_screenheight() - 65
        if WIN:
            from ctypes import wintypes

            area = wintypes.RECT()
            if ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(area), 0):
                self.right, self.bottom = area.right - 20, area.bottom - 16
        self.layer = tk.Canvas(root, bg=KEY, highlightthickness=0, bd=0)
        self.layer.pack(fill="both", expand=True)
        self.pane = tk.Frame(root, bg=PANEL)
        self._build()
        self._layout()
        self.display(GREETING, welcome=True)
        root.bind("<Escape>", lambda e: self.toggle(False))
        root.bind("<Control-n>", lambda e: self.clear())
        root.bind("<Control-s>", lambda e: self.save())
        root.bind("<Button-3>", self.options)
        root.bind("<Alt-F4>", lambda e: self.quit())
        root.protocol("WM_DELETE_WINDOW", self.quit)
        root.deiconify()
        root.after(75, self.entry.focus_force)
        root.after(50, self.poll)

    def font(self, size=14, weight="normal"):
        # Negative Tk sizes are pixels, consistent with the pixel art and fixed padding.
        return (self.face, -size, weight)

    def _build(self):
        title = tk.Frame(self.pane, bg=PANEL)
        title.pack(fill="x")
        self._drag_with(title)
        for name, color, font in [
            ("●", MINT, self.font(12)),
            ("Rook", INK, self.font(17, "bold")),
            (" /  TraceWorks", MUTED, self.font(13)),
        ]:
            part = tk.Label(title, text=name, fg=color, bg=PANEL, font=font, padx=2, pady=0)
            part.pack(side="left")
            self._drag_with(part)
        for text, fn in [("−", self.toggle), ("···", self.options)]:
            item = tk.Label(
                title,
                text=text,
                fg=INK,
                bg=PANEL,
                font=self.font(18, "bold"),
                padx=7,
                pady=0,
                cursor="hand2",
            )
            item.pack(side="right")
            item.bind("<Button-1>", lambda e, act=fn: act())
        tk.Frame(self.pane, bg=LINE, height=1).pack(fill="x", pady=(10, 8))
        self.q = tk.StringVar()
        self.hint = tk.StringVar(value=IDLE)
        foot = tk.Frame(self.pane, bg=PANEL)
        foot.pack(side="bottom", fill="x")
        self.status = tk.Label(
            foot,
            textvariable=self.hint,
            bg=PANEL,
            fg=MUTED,
            font=self.font(12),
            justify="left",
            anchor="w",
            wraplength=self.width - 42,
            padx=0,
            pady=0,
        )
        self.status.pack(side="bottom", fill="x", pady=(7, 0))
        bar = tk.Frame(
            foot, bg=INPUT, highlightbackground=LINE, highlightcolor=MINT, highlightthickness=1
        )
        bar.pack(fill="x", pady=(8, 0))
        self.send = tk.Canvas(
            bar, width=34, height=34, highlightthickness=0, bd=0, bg=INPUT, cursor="hand2"
        )
        self.send.pack(side="right", padx=6, pady=6)
        self.send.create_oval(1, 1, 33, 33, fill=MINT, outline="")
        self.send.create_line(17, 25, 17, 10, fill=PANEL, width=2, tags="go")
        self.send.create_line(10, 17, 17, 10, 24, 17, fill=PANEL, width=2, tags="go")
        self.send.create_rectangle(12, 12, 22, 22, fill=PANEL, outline="", tags="stop", state="hidden")
        self.send.bind("<Button-1>", lambda e: self.cancel() if self.busy else self.ask())
        self.entry = tk.Entry(
            bar,
            textvariable=self.q,
            font=self.font(15),
            relief="flat",
            insertbackground=MINT,
            fg=INK,
            bg=INPUT,
            selectbackground="#146d73",
            selectforeground=INK,
            disabledbackground=INPUT,
            disabledforeground=MUTED,
            bd=0,
            highlightthickness=0,
        )
        self.entry.pack(side="left", fill="both", expand=True, padx=(12, 0))
        self.placeholder = tk.Label(
            bar, text="Ask Rook…", bg=INPUT, fg=MUTED, font=self.font(15), cursor="xterm", padx=0
        )
        self.placeholder.place(x=13, rely=0.5, anchor="w")
        self.placeholder.bind("<Button-1>", lambda e: self.entry.focus_force())
        self.entry.bind("<Return>", self.ask)
        self.entry.bind("<KP_Enter>", self.ask)
        self.entry.bind("<Control-a>", self._select)
        self.q.trace_add("write", self.schedule_hint)
        self.body = tk.Text(
            self.pane,
            wrap="word",
            font=self.font(15),
            bg=PANEL,
            fg=INK,
            insertwidth=0,
            bd=0,
            highlightthickness=0,
            cursor="arrow",
            selectbackground="#146d73",
            selectforeground=INK,
            padx=1,
            pady=1,
            spacing1=1,
            spacing3=3,
            width=1,
            height=1,
            takefocus=True,
            exportselection=False,
        )
        self.body.pack(fill="both", expand=True)
        self.body.tag_configure("heading", font=self.font(17, "bold"), spacing3=9)
        self.body.tag_configure("link", foreground=MINT, font=self.font(13), spacing1=3)
        self.body.tag_configure("small", foreground=MUTED, font=self.font(12), spacing3=6)
        self.body.tag_configure("example", foreground=MINT, font=self.font(14), spacing1=6)
        self.body.tag_configure("question", foreground=MUTED, font=self.font(13), spacing3=8)
        self.scroll = tk.Scrollbar(
            self.pane, command=self.body.yview, width=9, bd=0, highlightthickness=0, relief="flat"
        )
        self.body.configure(yscrollcommand=self.scroll_changed)

    def scroll_changed(self, start, end):
        self.scroll.set(start, end)
        if float(start) > 0 or float(end) < 0.9999:
            if not self.scroll.winfo_manager():
                self.scroll.pack(side="right", fill="y", before=self.body)
        elif self.scroll.winfo_manager():
            self.scroll.pack_forget()

    def _select(self, event):
        self.entry.selection_range(0, "end")
        return "break"

    def _drag_with(self, widget):
        widget.configure(cursor="fleur")
        widget.bind("<Button-1>", self._start)
        widget.bind("<B1-Motion>", self._move)

    def _start(self, e):
        self.drag = (e.x_root, e.y_root, self.right, self.bottom)

    def _move(self, e):
        if self.drag:
            x, y, right, bottom = self.drag
            self.right, self.bottom = right + e.x_root - x, bottom + e.y_root - y
            self._position()

    def _click(self, e):
        if self.drag and abs(e.x_root - self.drag[0]) + abs(e.y_root - self.drag[1]) < 5:
            self.toggle()
        self.drag = None

    def _position(self):
        w = self.width if self.visible else 158
        h = self.base + (self.card if self.visible else 0)
        self.right = min(max(w, self.right), self.root.winfo_screenwidth())
        self.bottom = min(max(h, self.bottom), self.root.winfo_screenheight())
        self.root.geometry(f"{w}x{h}+{self.right - w}+{self.bottom - h}")

    def _round(self, x, y, w, h, radius, color, outline=LINE):
        k = min(radius * 2, h, w // 2)
        points = (
            (
                x + k,
                y,
                x + w - k,
                y,
                x + w,
                y,
                x + w,
                y + h // 2,
                x + w,
                y + h,
                x + w - k,
                y + h,
                x + k,
                y + h,
                x,
                y + h,
                x,
                y + h // 2,
                x,
                y,
            )
            if h <= 48
            else (
                x + k,
                y,
                x + w - k,
                y,
                x + w,
                y,
                x + w,
                y + k,
                x + w,
                y + h - k,
                x + w,
                y + h,
                x + w - k,
                y + h,
                x + k,
                y + h,
                x,
                y + h,
                x,
                y + h - k,
                x,
                y + k,
                x,
                y,
            )
        )
        self.layer.create_polygon(*points, smooth=True, splinesteps=24, fill=color, outline=outline)

    def _layout(self):
        self._position()
        c = self.layer
        c.delete("all")
        top = self.card if self.visible else 0
        mid = (self.width if self.visible else 158) - 79
        if self.visible:
            self._round(1, 1, self.width - 3, self.card - 3, 23, PANEL)
            c.create_polygon(mid - 15, top - 3, mid, top + 8, mid + 8, top - 3, fill=PANEL)
            self.pane.place(x=19, y=15, width=self.width - 38, height=self.card - 31)
        else:
            self.pane.place_forget()
        c.create_image(mid, top + 74, image=self.avatar, tags="bird")
        c.tag_bind("bird", "<ButtonPress-1>", self._start)
        c.tag_bind("bird", "<B1-Motion>", self._move)
        c.tag_bind("bird", "<ButtonRelease-1>", self._click)
        c.tag_bind("bird", "<Enter>", lambda e: c.configure(cursor="fleur"))
        c.tag_bind("bird", "<Leave>", lambda e: c.configure(cursor=""))
        y = top + 168
        self._round(mid - 74, y - 21, 148, 42, 21, PANEL)
        for edge in (-24, 24):
            c.create_line(mid + edge, y - 10, mid + edge, y + 10, fill=LINE)
        for delta, fn in [(-48, self.clear), (0, self.options), (48, self.toggle)]:
            tag = f"button{delta}"
            x = mid + delta
            c.create_rectangle(x - 19, y - 17, x + 19, y + 17, fill=PANEL, outline="", tags=tag)
            if delta < 0:
                c.create_line(x - 7, y, x + 7, y, fill=INK, width=2, tags=tag)
                c.create_line(x, y - 7, x, y + 7, fill=INK, width=2, tags=tag)
            elif delta == 0:
                for dx in (-7, 0, 7):
                    c.create_oval(x + dx - 2, y - 2, x + dx + 2, y + 2, fill=MINT, outline="", tags=tag)
            else:
                d = 4 if self.visible else -4
                c.create_line(x - 7, y - d, x, y + d, x + 7, y - d, fill=INK, width=2, tags=tag)
            c.tag_bind(tag, "<Button-1>", lambda e, action=fn: action())
            c.tag_bind(tag, "<Enter>", lambda e: c.configure(cursor="hand2"))
            c.tag_bind(tag, "<Leave>", lambda e: c.configure(cursor=""))

    def toggle(self, show=None):
        self.visible = not self.visible if show is None else show
        self._layout()
        if self.visible and not self.busy:
            self.entry.focus_force()

    def _link(self, text, style, target, idx):
        key = "item" + str(idx)
        self.body.insert("end", text, (style, key))
        self.body.tag_bind(key, "<Button-1>", lambda e: target())
        self.body.tag_bind(key, "<Enter>", lambda e: self.body.configure(cursor="hand2"))
        self.body.tag_bind(key, "<Leave>", lambda e: self.body.configure(cursor="arrow"))

    def display(self, text, refs=(), question="", welcome=False):
        desired = min(310, self.expanded) if welcome else self.expanded
        if self.card != desired:
            self.card = desired
            self._layout()
        box = self.body
        box.configure(state="normal", cursor="arrow")
        box.delete("1.0", "end")
        if question:
            box.insert("end", question[:95] + ("…" if len(question) > 95 else "") + "\n", "question")
        box.insert("end", text, "heading" if welcome else "")
        if welcome:
            box.insert("end", "\nChoose an example or ask your own question.\n", "small")
            for i, question in enumerate(assistant.EXAMPLES[:3]):
                self._link(
                    "↗  " + question + ("\n" if i < 2 else ""),
                    "example",
                    lambda q=question: self.fill(q),
                    i,
                )
        for i, ref in enumerate(refs, 1):
            url = ref["url"]
            label = " ".join(ref["title"].split())
            label = label[:49] + "…" if len(label) > 50 else label
            if i == 1:
                box.insert("end", "\n")
            box.insert("end", "\n")
            self._link(f"[{i}]  {label}  ↗", "link", lambda u=url: self.open_link(u), i)
            box.tag_bind("item" + str(i), "<Enter>", lambda e, u=url: self.show_host(u))
            box.tag_bind("item" + str(i), "<Leave>", lambda e: self.schedule_hint())
        box.configure(state="disabled")
        box.yview_moveto(0)

    def show_host(self, url):
        self.body.configure(cursor="hand2")
        self.hint.set("Open in browser  ·  " + urlsplit(url).hostname)

    def fill(self, question):
        self.q.set(question)
        self.entry.focus_force()
        self.entry.icursor("end")

    def open_link(self, url):
        if r.public_url(url):
            try:
                if WIN:
                    os.startfile(url)
                else:
                    webbrowser.open_new_tab(url)
            except OSError:
                self.hint.set("Couldn’t open the browser. Copy the answer for the link.")

    def schedule_hint(self, *_):
        self.body.configure(cursor="arrow")
        if self.q.get():
            self.placeholder.place_forget()
        else:
            self.placeholder.place(x=13, rely=0.5, anchor="w")
        if self.preview:
            self.root.after_cancel(self.preview)
        self.preview = self.root.after(140, self.describe)

    def describe(self):
        self.preview = None
        if self.busy:
            return
        term = self.q.get().strip()
        if not term:
            self.hint.set(
                "Ask a follow-up or enter another public search."
                if self.last and self.last.rows
                else IDLE
            )
            return
        try:
            plan = assistant.prepare(term, self.last)
            if plan.local:
                msg = "Local answer  ·  No search sent"
            else:
                names = ", ".join(assistant.LABELS[s] for s in plan.sources)
                if plan.mode == "Contact":
                    msg = f"Enter sends the full {plan.contact.kind} to {names}."
                else:
                    msg = f"Send “{plan.query}” to {names}"
            self.hint.set(msg)
        except ValueError:
            self.hint.set("Enter one public name, contact or property question.")

    def _busy(self, value):
        self.busy = value
        self.entry.configure(state="disabled" if value else "normal")
        for tag, visible in (("stop", value), ("go", not value)):
            self.send.itemconfigure(tag, state="normal" if visible else "hidden")
        if not value and self.visible:
            self.entry.focus_force()

    def ask(self, event=None):
        if self.busy:
            return
        question = self.q.get().strip()
        if not question:
            self.display(GREETING, welcome=True)
            return
        try:
            plan = assistant.prepare(question, self.last)
        except ValueError as err:
            self.display(str(err))
            return
        if plan.mode == "Contact":
            question = "Public " + plan.contact.kind + " search  ·  " + plan.query
        before = self.last if plan.mode == "Follow-up" else None
        self.last = None
        self.version += 1
        token = self.version
        self.q.set("")
        self._busy(True)
        self.display(
            "Checking public sources…" if not plan.local else "Checking local references…",
            question=question,
        )
        self.hint.set("Click the square to stop waiting.")

        def work():
            try:
                result = assistant.reply(plan, self.ai, before)
            except Exception:
                result = assistant.Reply(
                    "I couldn’t verify that answer. Try a shorter question with a public name or place."
                )
            self.mail.put((token, question, result))

        Thread(target=work, daemon=True).start()
        self.root.after(19000, lambda: self.expire(token))

    def poll(self):
        try:
            while True:
                token, question, result = self.mail.get_nowait()
                if token != self.version or not self.busy:
                    continue
                self.last = result
                self._busy(False)
                self.display(result.text, result.sources, question)
                self.describe()
        except Empty:
            pass
        self.root.after(50, self.poll)

    def expire(self, token):
        if token == self.version and self.busy:
            self.cancel(
                "The source did not respond in time. Try again or ask where to look up the record."
            )

    def cancel(self, message="Stopped waiting. Any public request already sent may still finish."):
        self.version += 1
        self._busy(False)
        self.display(message)
        self.hint.set(IDLE)

    def clear(self):
        self.version += 1
        self.last = None
        self._busy(False)
        self.q.set("")
        self.toggle(True)
        self.display(GREETING, welcome=True)
        self.hint.set(IDLE)

    def copy(self):
        if self.last:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.last.plain())
            self.hint.set("Answer and links copied.")

    def save(self):
        if not self.last:
            return
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Save answer and links",
            defaultextension=".txt",
            filetypes=[("Plain text", "*.txt")],
            initialfile="Rook-answer.txt",
        )
        if path:
            try:
                Path(path).write_text(self.last.plain() + "\n", encoding="utf-8")
                self.hint.set("Saved a plain-text copy.")
            except OSError:
                self.hint.set("I couldn’t save to this folder. Choose another location.")

    def options(self, event=None):
        if hasattr(self, "popup"):
            self.popup.destroy()
        self.popup = menu = tk.Menu(self.root, tearoff=False, font=self.font(14))
        menu.add_command(label="New question", command=self.clear, accelerator="Ctrl+N")
        state = "normal" if self.last else "disabled"
        menu.add_command(label="Copy answer and links", command=self.copy, state=state)
        menu.add_command(label="Save answer…", command=self.save, state=state, accelerator="Ctrl+S")
        menu.add_separator()
        menu.add_command(label="Hide chat" if self.visible else "Show chat", command=self.toggle)
        menu.add_command(label="Quit Rook", command=self.quit)
        try:
            menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())
        finally:
            if WIN:
                try:
                    menu.grab_release()
                except tk.TclError:
                    pass

    def quit(self):
        self.version += 1
        self.last = None
        self.root.destroy()
