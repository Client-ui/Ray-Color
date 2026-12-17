"""Floating pieces: toasts, modal dialogs, the command palette, break reminders and the
full-screen test patterns."""

import time
import tkinter as tk

from .theme import T, animate, draw_icon, ease_out, font, gradient_h, mix, mono, px, rrect
from .widgets import Button, Card, kbd, label, note
from . import theme


class Toast:
    """A short message that slides up in the bottom-right corner of the main window."""

    COLORS = {"info": "MUTED", "ok": "OK", "warn": "WARN", "error": "ERROR"}

    def __init__(self, root):
        self.root, self.frame, self.job = root, None, None

    def show(self, message, level="info", ms=2800):
        self.hide(now=True)
        color = getattr(T, self.COLORS.get(level, "MUTED"))
        frame = self.frame = tk.Canvas(self.root, bg=T.BG, highlightthickness=0, bd=0)
        width = px(380)
        probe = tk.Label(self.root, text=message, font=font(10), wraplength=width - px(60))
        probe.update_idletasks()
        height = max(px(52), probe.winfo_reqheight() + px(26))
        probe.destroy()
        frame.configure(width=width, height=height)
        rrect(frame, 0.5, 0.5, width - 0.5, height - 0.5, px(12), fill=T.RAISED,
              outline=mix(T.BORDER, color, 0.5))
        frame.create_oval(px(16), height / 2 - px(4), px(24), height / 2 + px(4), fill=color,
                          outline="")
        frame.create_text(px(38), height / 2, text=message, anchor="w", fill=T.TEXT,
                          font=font(10), width=width - px(56))
        base_y = -px(52)

        def slide(t):
            if self.frame is frame:
                frame.place(relx=1.0, rely=1.0, x=-px(24), y=base_y + int((1 - t) * px(24)),
                            anchor="se")

        animate(frame, "in", 240, slide)
        tk.Misc.lift(frame)
        self.job = self.root.after(ms, self.hide)

    def hide(self, now=False):
        if self.job:
            try:
                self.root.after_cancel(self.job)
            except tk.TclError:
                pass
            self.job = None
        if self.frame is not None:
            try:
                self.frame.destroy()
            except tk.TclError:
                pass
            self.frame = None


class Dialog(tk.Toplevel):
    """A themed, modal window with a title, a message and buttons. buttons is a list of
    (text, kind, callback); the dialog closes after any button."""

    def __init__(self, root, title, message, buttons, icon="info", width=420, topmost=False):
        super().__init__(root)
        self.withdraw()
        self.overrideredirect(True)
        self.configure(bg=T.BORDER)
        if topmost:
            self.attributes("-topmost", True)
        shell = tk.Frame(self, bg=T.SURFACE)
        shell.pack(padx=1, pady=1, fill="both", expand=True)
        body = tk.Frame(shell, bg=T.SURFACE)
        body.pack(padx=px(24), pady=px(22), fill="both", expand=True)
        head = tk.Frame(body, bg=T.SURFACE)
        head.pack(fill="x")
        badge = tk.Canvas(head, width=px(36), height=px(36), bg=T.SURFACE, highlightthickness=0)
        badge.pack(side="left", padx=(0, px(14)))
        gradient_h(badge, 0, 0, px(36), px(36), T.A1, T.A2, r=px(11), step=2)
        draw_icon(badge, icon, px(18), px(18), px(9), T.ON)
        label(head, title, 13, T.TEXT, True).pack(side="left")
        self.message = note(body, message, T.MUTED, 10)
        self.message.pack(fill="x", pady=(px(14), px(18)))
        self.message.configure(wraplength=width - px(48))
        self.extra = tk.Frame(body, bg=T.SURFACE)
        self.extra.pack(fill="x")
        row = tk.Frame(body, bg=T.SURFACE)
        row.pack(fill="x", pady=(px(4), 0))
        self.buttons = []
        for text, kind, callback in reversed(buttons):
            button = Button(row, text, lambda cb=callback: self._run(cb), kind=kind)
            button.pack(side="right", padx=(px(8), 0))
            self.buttons.append(button)
        self.update_idletasks()
        self.geometry(f"{width}x{self.winfo_reqheight()}")
        self.place_center(root)
        self.deiconify()
        self.bind("<Escape>", lambda _e: self.destroy())
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self.focus_force()

    def place_center(self, root):
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        w = max(w, int(self.geometry().split("x")[0]))
        x = root.winfo_rootx() + (root.winfo_width() - w) // 2
        y = root.winfo_rooty() + (root.winfo_height() - h) // 3
        if not root.winfo_viewable():
            x = (root.winfo_screenwidth() - w) // 2
            y = (root.winfo_screenheight() - h) // 3
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    def _run(self, callback):
        self.destroy()
        if callback:
            callback()


class CommandPalette:
    """Ctrl+K: type to find any page or action. Up/Down choose, Enter runs, Esc closes."""

    def __init__(self, app):
        self.app, self.panel, self.rows, self.index, self.items = app, None, [], 0, []
        self.click_id = None

    def toggle(self):
        if self.panel is not None:
            self.close()
        else:
            self.open()

    def open(self):
        app, root = self.app, self.app.root
        self.items = app.commands()
        panel = self.panel = tk.Frame(root, bg=T.BORDER)
        shell = tk.Frame(panel, bg=T.SURFACE)
        shell.pack(padx=1, pady=1)
        top = tk.Frame(shell, bg=T.SURFACE)
        top.pack(fill="x", padx=px(16), pady=px(14))
        icon = tk.Canvas(top, width=px(22), height=px(22), bg=T.SURFACE, highlightthickness=0)
        icon.pack(side="left")
        draw_icon(icon, "search", px(11), px(11), px(8), T.MUTED)
        self.query = tk.StringVar()
        self.entry = tk.Entry(top, textvariable=self.query, relief="flat", bd=0, bg=T.SURFACE,
                              fg=T.TEXT, insertbackground=T.A1, font=font(12),
                              highlightthickness=0, width=44)
        self.entry.pack(side="left", padx=px(10), fill="x", expand=True, ipady=px(4))
        kbd(top, "Esc").pack(side="right")
        tk.Frame(shell, bg=T.HAIR, height=1).pack(fill="x")
        self.list = tk.Frame(shell, bg=T.SURFACE)
        self.list.pack(fill="x", padx=px(8), pady=px(8))
        panel.place(relx=0.5, y=px(70), anchor="n")
        panel.lift()
        self.query.trace_add("write", lambda *_a: self._filter())
        self.entry.bind("<Down>", lambda _e: self._move(1))
        self.entry.bind("<Up>", lambda _e: self._move(-1))
        self.entry.bind("<Return>", lambda _e: self._run())
        self.entry.bind("<Escape>", lambda _e: self.close())
        self.entry.focus_set()
        self.click_id = root.bind("<Button-1>", self._click, add="+")
        self._filter()

    def _click(self, event):
        widget = event.widget
        while widget is not None:
            if widget is self.panel:
                return
            widget = getattr(widget, "master", None)
        self.close()

    def close(self):
        if self.click_id:
            try:
                self.app.root.unbind("<Button-1>", self.click_id)
            except tk.TclError:
                pass
            self.click_id = None
        if self.panel is not None:
            self.panel.destroy()
            self.panel = None

    def _filter(self):
        words = self.query.get().lower().split()
        self.shown = [item for item in self.items
                      if all(w in (item[0] + " " + item[1]).lower() for w in words)][:8]
        self.index = 0
        self._paint()

    def _move(self, delta):
        if self.shown:
            self.index = (self.index + delta) % len(self.shown)
            self._paint()
        return "break"

    def _paint(self):
        for child in self.list.winfo_children():
            child.destroy()
        if not self.shown:
            label(self.list, "Nothing matches that.", 10, T.DIM).pack(
                fill="x", padx=px(12), pady=px(12))
            return
        for number, (title, group, icon, _callback) in enumerate(self.shown):
            active = number == self.index
            row = tk.Canvas(self.list, height=px(40), bg=T.SURFACE, highlightthickness=0, bd=0,
                            cursor="hand2")
            row.pack(fill="x", pady=1)

            def draw(_e=None, row=row, title=title, group=group, icon=icon, active=active):
                row.delete("all")
                w = max(row.winfo_width(), 10)
                if active:
                    rrect(row, 0.5, 0.5, w - 0.5, px(40) - 0.5, px(9), fill=T.ACCENT_SOFT,
                          outline=T.ACCENT_LINE)
                draw_icon(row, icon, px(22), px(20), px(8), T.A2 if active else T.MUTED)
                row.create_text(px(44), px(20), text=title, anchor="w", font=font(10, active),
                                fill=T.TEXT)
                row.create_text(w - px(14), px(20), text=group, anchor="e", font=font(9),
                                fill=T.DIM)

            row.bind("<Configure>", draw)
            row.bind("<Button-1>", lambda _e, n=number: self._run(n))
            row.bind("<Enter>", lambda _e, n=number: self._hover(n))

    def _hover(self, number):
        if number != self.index:
            self.index = number
            self._paint()

    def _run(self, number=None):
        number = self.index if number is None else number
        if not self.shown:
            return
        callback = self.shown[number][3]
        self.close()
        self.app.root.after(10, callback)


class BreakWindow(tk.Toplevel):
    """20-20-20 reminder: bottom-right, always on top, never takes keyboard focus."""

    def __init__(self, root, seconds, on_snooze, on_done):
        super().__init__(root)
        self.withdraw()
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg=T.BORDER)
        self.on_snooze, self.on_done, self.seconds, self.left = on_snooze, on_done, seconds, seconds
        shell = tk.Frame(self, bg=T.SURFACE)
        shell.pack(padx=1, pady=1)
        body = tk.Frame(shell, bg=T.SURFACE)
        body.pack(padx=px(20), pady=px(18))
        row = tk.Frame(body, bg=T.SURFACE)
        row.pack(fill="x")
        icon = tk.Canvas(row, width=px(40), height=px(40), bg=T.SURFACE, highlightthickness=0)
        icon.pack(side="left", padx=(0, px(14)))
        gradient_h(icon, 0, 0, px(40), px(40), T.A1, T.A2, r=px(12), step=2)
        draw_icon(icon, "eye", px(20), px(20), px(10), T.ON)
        texts = tk.Frame(row, bg=T.SURFACE)
        texts.pack(side="left")
        label(texts, "Eye break", 12, T.TEXT, True).pack(fill="x")
        self.hint = label(texts, "", 10, T.MUTED)
        self.hint.pack(fill="x")
        self.bar = tk.Canvas(body, width=px(300), height=px(6), bg=T.SURFACE, highlightthickness=0)
        self.bar.pack(pady=(px(14), px(12)))
        actions = tk.Frame(body, bg=T.SURFACE)
        actions.pack(fill="x")
        Button(actions, "Skip", self.finish, kind="ghost", small=True).pack(side="right")
        Button(actions, "Snooze 5 min", self.snooze, small=True).pack(side="right", padx=px(6))
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        self.geometry(f"+{self.winfo_screenwidth() - w - px(24)}+{self.winfo_screenheight() - h - px(64)}")
        self.deiconify()
        self.closed = False
        self._tick()

    def _tick(self):
        if self.closed:
            return
        self.hint.configure(text=f"Look at something about 6 m away for {self.left} s.")
        fraction = self.left / max(self.seconds, 1)
        self.bar.delete("all")
        w = px(300)
        rrect(self.bar, 0, 0, w, px(6), px(3), fill=T.RAISED, outline="")
        if fraction > 0.01:
            gradient_h(self.bar, 0, 0, w * fraction, px(6), T.A1, T.A2, r=px(3), step=3)
        if self.left <= 0:
            self.finish()
            return
        self.left -= 1
        self.after(1000, self._tick)

    def snooze(self):
        self._close()
        self.on_snooze()

    def finish(self):
        self._close()
        self.on_done()

    def _close(self):
        self.closed = True
        try:
            self.destroy()
        except tk.TclError:
            pass


PATTERNS = ("Black level", "White level", "Gradient", "Color bars", "Gamma check", "Geometry",
            "Solid colors")


class TestPattern(tk.Toplevel):
    """Full-screen calibration screen. Left/Right switch pattern, Esc or a right click leaves."""

    def __init__(self, root, api, name):
        super().__init__(root)
        self.withdraw()
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg="#000000")
        self.index = PATTERNS.index(name) if name in PATTERNS else 0
        self.solid = 0
        left, top, width, height, _main = api.monitors()[0]
        self.geometry(f"{width}x{height}+{left}+{top}")
        self.canvas = tk.Canvas(self, bg="#000000", highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.deiconify()
        self.update_idletasks()
        self.canvas.focus_force()
        self.canvas.bind("<Escape>", lambda _e: self.destroy())
        self.canvas.bind("<Button-3>", lambda _e: self.destroy())
        self.canvas.bind("<Left>", lambda _e: self.step(-1))
        self.canvas.bind("<Right>", lambda _e: self.step(1))
        self.canvas.bind("<Button-1>", lambda _e: self.click())
        self.canvas.bind("<Configure>", lambda _e: self.paint())
        self.paint()

    def step(self, delta):
        self.index = (self.index + delta) % len(PATTERNS)
        self.solid = 0
        self.paint()

    def click(self):
        if PATTERNS[self.index] == "Solid colors":
            self.solid += 1
            self.paint()

    def paint(self):
        c = self.canvas
        c.delete("all")
        w, h = max(c.winfo_width(), 100), max(c.winfo_height(), 100)
        name = PATTERNS[self.index]
        gray = lambda v: "#%02x%02x%02x" % (v, v, v)
        if name in ("Black level", "White level"):
            low = 0 if name == "Black level" else 240
            count = 16
            for i in range(count):
                c.create_rectangle(i * w / count, 0, (i + 1) * w / count + 1, h,
                                   fill=gray(low + i), width=0)
                c.create_text((i + 0.5) * w / count, h * 0.92, text=str(low + i),
                              fill="#808080" if name == "Black level" else "#707070",
                              font=mono(12))
            hint = ("Every bar should be distinguishable from its neighbor. If the first few "
                    "merge, raise gamma or brightness a little." if name == "Black level" else
                    "If the last bars merge into pure white, lower contrast or brightness.")
        elif name == "Gradient":
            for x in range(0, w, 3):
                c.create_rectangle(x, 0, x + 3, h * 0.5, width=0, fill=gray(int(255 * x / w)))
            for x in range(0, w, 3):
                v = int(255 * x / w)
                c.create_rectangle(x, h * 0.5, x + 3, h, width=0, fill="#%02x%02x%02x" % (v, v // 3, 255 - v))
            hint = "Smooth transitions are good. Visible stripes mean banding from a strong adjustment."
        elif name == "Color bars":
            colors = ("#FFFFFF", "#FFFF00", "#00FFFF", "#00FF00", "#FF00FF", "#FF0000",
                      "#0000FF", "#000000")
            for i, color in enumerate(colors):
                c.create_rectangle(i * w / 8, 0, (i + 1) * w / 8 + 1, h * 0.75, fill=color, width=0)
            for x in range(0, w, 4):
                v = int(255 * x / w)
                c.create_rectangle(x, h * 0.75, x + 4, h, width=0, fill=gray(v))
            hint = "Check that every color bar looks pure and the gray ramp stays neutral."
        elif name == "Gamma check":
            tones = (64, 96, 128, 160, 186, 210)
            cell = w / len(tones)
            for i, tone in enumerate(tones):
                x0 = i * cell + cell * 0.12
                x1 = (i + 1) * cell - cell * 0.12
                c.create_rectangle(x0, h * 0.2, x1, h * 0.8, fill=gray(tone), width=0)
                half = (x1 - x0) / 2
                c.create_rectangle(x0, h * 0.2, x0 + half, h * 0.8, fill="#000000", width=0)
                for y in range(int(h * 0.2), int(h * 0.8), 2):
                    c.create_line(x0, y, x0 + half, y, fill="#FFFFFF")
                c.create_text((x0 + x1) / 2, h * 0.86, text=str(tone), fill="#909090", font=mono(12))
            hint = ("Step back: the striped half should look as bright as the solid half at "
                    "exactly one tone. That tone shows your effective gamma.")
        elif name == "Geometry":
            for x in range(0, w, 60):
                c.create_line(x, 0, x, h, fill="#2A2A44")
            for y in range(0, h, 60):
                c.create_line(0, y, w, y, fill="#2A2A44")
            r = h * 0.35
            c.create_oval(w / 2 - r, h / 2 - r, w / 2 + r, h / 2 + r, outline="#F0F0FF", width=3)
            s = h * 0.3
            c.create_rectangle(w / 2 - s, h / 2 - s, w / 2 + s, h / 2 + s, outline=T.A2, width=3)
            c.create_line(0, 0, w, h, fill="#505070")
            c.create_line(0, h, w, 0, fill="#505070")
            hint = ("The circle should be round and the orange square should be square. If not, "
                    "stretching or a non-native shape is active.")
        else:
            palette = ("#000000", "#FFFFFF", "#FF0000", "#00FF00", "#0000FF")
            c.configure(bg=palette[self.solid % len(palette)])
            c.create_rectangle(0, 0, w, h, fill=palette[self.solid % len(palette)], width=0)
            hint = "Click to change color. Look for stuck or dead pixels."
        c.create_rectangle(w / 2 - px(330), px(18), w / 2 + px(330), px(70), fill="#0C0C14",
                           outline="#33334D")
        c.create_text(w / 2, px(32), text=f"{name}   ({self.index + 1}/{len(PATTERNS)})",
                      fill="#FFFFFF", font=font(11, True))
        c.create_text(w / 2, px(56), text=hint + "  Left/Right: switch.  Esc: close.",
                      fill="#B0B0C8", font=font(9), width=px(640))


class EyeDropper:
    """Full-screen, almost invisible click catcher with a small color readout next to the cursor.
    Click picks the color under the pointer, Esc or right click cancels."""

    def __init__(self, root, api, done, monitors):
        self.root, self.api, self.done, self.color = root, api, done, None
        left = min(m[0] for m in monitors)
        top = min(m[1] for m in monitors)
        right = max(m[0] + m[2] for m in monitors)
        bottom = max(m[1] + m[3] for m in monitors)
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.geometry(f"{right - left}x{bottom - top}+{left}+{top}")
        self.win.configure(bg="#000000", cursor="crosshair")
        self.win.attributes("-topmost", True)
        try:
            self.win.attributes("-alpha", 0.01)
        except tk.TclError:
            pass
        self.tip = tk.Toplevel(root)
        self.tip.overrideredirect(True)
        self.tip.attributes("-topmost", True)
        self.tip.configure(bg=T.BORDER)
        box = tk.Frame(self.tip, bg=T.SURFACE)
        box.pack(padx=1, pady=1)
        self.chip = tk.Canvas(box, width=px(34), height=px(34), highlightthickness=0, bd=0, bg=T.SURFACE)
        self.chip.pack(side="left", padx=px(8), pady=px(8))
        words = tk.Frame(box, bg=T.SURFACE)
        words.pack(side="left", padx=(0, px(12)))
        self.hex = tk.Label(words, text="#------", bg=T.SURFACE, fg=T.TEXT, font=mono(11))
        self.hex.pack(anchor="w")
        tk.Label(words, text="Click to pick  \u00b7  Esc to cancel", bg=T.SURFACE, fg=T.DIM,
                 font=font(8)).pack(anchor="w")
        for sequence, handler in (("<Motion>", self._move), ("<Button-1>", self._click),
                                  ("<Button-3>", self._cancel), ("<Escape>", self._cancel)):
            self.win.bind(sequence, handler)
        self.win.update_idletasks()
        self.win.focus_force()
        self._update(*api.cursor_pos())

    def _update(self, x, y):
        color = self.api.pixel_at(x, y)
        if color:
            self.color = color
            self.chip.delete("all")
            rrect(self.chip, 1, 1, px(33), px(33), px(8), fill=color, outline=T.BORDER)
            self.hex.configure(text=color)
        self.tip.geometry(f"+{x + px(22)}+{y + px(22)}")

    def _move(self, event):
        self._update(event.x_root, event.y_root)

    def _click(self, event):
        self._update(event.x_root, event.y_root)
        self._finish(self.color)

    def _cancel(self, _event=None):
        self._finish(None)

    def _finish(self, color):
        for window in (self.tip, self.win):
            try:
                window.destroy()
            except tk.TclError:
                pass
        self.done(color)
