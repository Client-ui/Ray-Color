"""Custom-drawn widgets. Everything is a canvas or a plain frame so the whole interface shares
one look, with rounded shapes, gradients and eased hover and press animations."""

import colorsys
import tkinter as tk

from .core import clamp, draw_crosshair, is_hex, scale_crosshair
from .theme import (T, ease_back, ease_in_out, animate, draw_icon, font, gradient_h, gradient_v, mix,
                    mono, px, rrect, text_width)
from . import theme


# ---------------------------------------------------------------- small helpers

def label(parent, text="", size=10, color=None, bold=False, **kw):
    return tk.Label(parent, text=text, bg=kw.pop("bg", parent["bg"]), fg=color or T.TEXT,
                    anchor="w", justify="left", font=font(size, bold), **kw)


def note(parent, text, color=None, size=9, **kw):
    """Wrapping label. It re-wraps to its own width, so pack it with fill='x'."""
    widget = label(parent, text, size, color or T.MUTED, **kw)

    def rewrap(event):
        # Hysteresis: a 1 px wobble in width must not re-wrap, or two columns can flip-flop forever.
        wanted = max(event.width - 2, 60)
        if abs(wanted - int(event.widget.cget("wraplength") or 0)) > 3:
            event.widget.configure(wraplength=wanted)

    widget.bind("<Configure>", rewrap)
    return widget


def divider(parent, pady=0):
    frame = tk.Frame(parent, bg=T.HAIR, height=1)
    frame.pack(fill="x", pady=pady)
    return frame


def kbd(parent, text):
    return tk.Label(parent, text=text, bg=T.RAISED, fg=T.MUTED, font=mono(9), padx=px(6),
                    pady=px(1))


def scaled_crosshair(cfg, factor):
    """A copy of cfg with every pixel measure multiplied (used by previews and tiles)."""
    return scale_crosshair(cfg, factor)


def crosshair_extent(cfg):
    return cfg["size"] + cfg["gap"] + cfg["thickness"] + cfg["outline_width"]


class Tooltip:
    def __init__(self, widget, text):
        self.widget, self.text, self.tip, self.job = widget, text, None, None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event):
        self._hide()
        self.job = self.widget.after(450, self._show)

    def _show(self):
        if not self.text:
            return
        try:
            x = self.widget.winfo_rootx() + self.widget.winfo_width() // 2
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + px(6)
            self.tip = tk.Toplevel(self.widget)
            self.tip.overrideredirect(True)
            self.tip.attributes("-topmost", True)
            self.tip.configure(bg=T.BORDER)
            tk.Label(self.tip, text=self.text, bg=T.RAISED, fg=T.TEXT, font=font(9),
                     padx=px(9), pady=px(5)).pack(padx=1, pady=1)
            self.tip.update_idletasks()
            self.tip.geometry(f"+{x - self.tip.winfo_reqwidth() // 2}+{y}")
        except tk.TclError:
            self.tip = None

    def _hide(self, _event=None):
        if self.job:
            try:
                self.widget.after_cancel(self.job)
            except tk.TclError:
                pass
            self.job = None
        if self.tip is not None:
            try:
                self.tip.destroy()
            except tk.TclError:
                pass
            self.tip = None


# ---------------------------------------------------------------- scrolling

class ThinScrollbar(tk.Canvas):
    """Slim rounded scrollbar (the native one ignores the theme)."""

    def __init__(self, parent, command, bg):
        super().__init__(parent, width=px(12), bg=bg, highlightthickness=0, bd=0)
        self.command, self.first, self.last, self.grab, self.hot = command, 0.0, 1.0, 0, 0.0
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<Enter>", lambda _e: self._glow(1.0))
        self.bind("<Leave>", lambda _e: self._glow(0.0))

    def _glow(self, target):
        start = self.hot

        def step(t):
            self.hot = start + (target - start) * t
            self.redraw()

        animate(self, "glow", 150, step)

    def set(self, first, last):
        self.first, self.last = float(first), float(last)
        self.redraw()

    def _thumb(self):
        height = max(self.winfo_height(), 1)
        top, bottom = self.first * height, self.last * height
        if bottom - top < px(32):
            bottom = top + px(32)
        return top, bottom, height

    def redraw(self):
        self.delete("all")
        if self.last - self.first >= 0.999:
            return
        top, bottom, _height = self._thumb()
        x, half = self.winfo_width() / 2, px(2.5) + px(1.5) * self.hot
        rrect(self, x - half, top + 2, x + half, bottom - 2, half,
              fill=mix(T.RAISED, T.A1, 0.65 * self.hot), outline="")

    def _press(self, event):
        top, bottom, _height = self._thumb()
        if top <= event.y <= bottom:
            self.grab = event.y - top
        else:
            self.grab = (bottom - top) / 2
            self._drag(event)

    def _drag(self, event):
        _top, _bottom, height = self._thumb()
        self.command("moveto", clamp((event.y - self.grab) / height, 0.0, 1.0))


class ScrollFrame(tk.Frame):
    """Vertically scrolling page with smooth wheel scrolling. Put children in .body."""

    def __init__(self, parent, bg=None):
        bg = bg or T.BG
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.bar = ThinScrollbar(self, self.canvas.yview, bg)
        self.body = tk.Frame(self.canvas, bg=bg)
        self.window = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.bar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.resize_callbacks = []
        self.body.bind("<Configure>", lambda _e: self._region())
        self.canvas.bind("<Configure>", self._resize)

    def _region(self):
        height = max(self.body.winfo_reqheight(), self.canvas.winfo_height())
        self.canvas.configure(scrollregion=(0, 0, self.canvas.winfo_width(), height))

    def _resize(self, event):
        self.canvas.itemconfigure(self.window, width=event.width)
        self._region()
        for callback in self.resize_callbacks:
            callback(event.width)

    def scroll(self, event):
        total, view = self.body.winfo_reqheight(), self.canvas.winfo_height()
        if total <= view:
            return
        start = self.canvas.yview()[0] * total
        pending = getattr(self, "_target", None)
        base = pending if (pending is not None and theme.ANIMATIONS) else start
        target = clamp(base - (event.delta / 120.0) * px(110), 0, total - view)
        self._target = target

        def step(t):
            self.canvas.yview_moveto((start + (target - start) * t) / total)

        def done():
            self._target = None

        animate(self.canvas, "scroll", 170, step, done=done)

    def to_top(self):
        self.canvas.yview_moveto(0)


# ---------------------------------------------------------------- cards

class Card(tk.Frame):
    """Rounded surface. Add content to .body; put header widgets (badges, toggles) in .actions."""

    def __init__(self, parent, title=None, subtitle=None, pad=26, radius=26, surface=None,
                 clickable=None, accent=False):
        self.accent = accent
        self.parent_bg = parent["bg"]
        super().__init__(parent, bg=self.parent_bg)
        self.pad, self.radius = px(pad), px(radius)
        self.surface = surface or T.SURFACE
        self.border = T.HAIR
        self.canvas = tk.Canvas(self, bg=self.parent_bg, highlightthickness=0, bd=0)
        self.canvas.place(x=0, y=0, relwidth=1, relheight=1)
        self.inner = tk.Frame(self, bg=self.surface)
        self.inner.pack(fill="both", expand=True, padx=self.pad, pady=self.pad)
        self.bind("<Configure>", lambda e: self._paint(e.width, e.height))
        self.actions = None
        if title:
            head = tk.Frame(self.inner, bg=self.surface)
            head.pack(fill="x")
            # The actions (badge, toggle) are packed first so the title text can never squeeze them.
            self.actions = tk.Frame(head, bg=self.surface)
            self.actions.pack(side="right", anchor="n", padx=(px(10), 0))
            texts = tk.Frame(head, bg=self.surface)
            texts.pack(side="left", fill="x", expand=True)
            self.title_label = label(texts, title, 14, T.TEXT, True)
            self.title_label.pack(fill="x")
            pip = tk.Canvas(self, width=px(3), height=px(14), bg=self.surface, highlightthickness=0, bd=0)
            gradient_v(pip, 0, 0, px(3), px(14), T.A1, T.A2, step=1)
            pip.place(x=px(pad) - px(10), y=px(pad) + px(3))
            if subtitle:
                self.subtitle_label = note(texts, subtitle, T.MUTED, 9)
                self.subtitle_label.pack(fill="x", pady=(px(2), 0))
        self.body = tk.Frame(self.inner, bg=self.surface)
        self.body.pack(fill="x", pady=(px(14) if title else 0, 0))
        if clickable:
            self.make_clickable(clickable)

    def make_clickable(self, command):
        def enter(_e):
            self.set_border(T.ACCENT_LINE)

        def leave(_e):
            self.set_border(T.HAIR)

        def click(_e):
            command()

        def wire(widget):
            if isinstance(widget, (Button, Toggle, Slider)):
                return
            try:
                widget.configure(cursor="hand2")
            except tk.TclError:
                pass
            widget.bind("<Enter>", enter, add="+")
            widget.bind("<Leave>", leave, add="+")
            widget.bind("<Button-1>", click, add="+")
            for child in widget.winfo_children():
                wire(child)

        self.after(10, lambda: wire(self))

    def set_border(self, color):
        start = self.border

        def step(t):
            self.border = mix(start, color, t)
            self._paint()

        animate(self, "border", 130, step)

    def _paint(self, w=None, h=None):
        c = self.canvas
        c.delete("bg")
        w, h = w or self.winfo_width(), h or self.winfo_height()
        if w < 4 or h < 4:
            return
        rrect(c, 0.5, 0.5, w - 0.5, h - 0.5, self.radius, fill=self.surface, outline=self.border,
              width=1, tags="bg")
        if self.accent:  # a thin gradient line along the top edge
            gradient_h(c, self.radius, 1, w - self.radius, 4, T.A1, T.A2, step=3, tags="bg")
        c.tag_lower("bg")


class Badge(tk.Canvas):
    """Small rounded status pill."""

    def __init__(self, parent, text="", color=None):
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, bd=0, height=px(22))
        self.text, self.color = text, color or T.MUTED
        self.redraw()

    def set(self, text, color=None):
        self.text = text
        if color:
            self.color = color
        self.redraw()

    def redraw(self):
        self.delete("all")
        w = text_width(self.text, 8, True) + px(18)
        h = px(22)
        self.configure(width=w, height=h)
        rrect(self, 0.5, 0.5, w - 0.5, h - 0.5, h / 2, fill=mix(self["bg"], self.color, 0.14),
              outline=mix(self["bg"], self.color, 0.35))
        self.create_text(w / 2, h / 2 + 0.5, text=self.text, fill=self.color, font=font(8, True))


# ---------------------------------------------------------------- buttons

class Button(tk.Canvas):
    """kinds: primary (gradient), secondary, ghost, danger. selected=True shows the accent
    state used by preset tiles. Methods: set_text, set_kind, set_selected, set_enabled."""

    def __init__(self, parent, text="", command=None, kind="secondary", icon=None, small=False,
                 selected=False, tip=None):
        self.small = small
        self.height = px(36 if small else 48)
        super().__init__(parent, height=self.height, bg=parent["bg"], highlightthickness=0, bd=0,
                         cursor="hand2", takefocus=1)
        self.text, self.command, self.kind, self.icon = text, command, kind, icon
        self.selected, self.enabled, self.hot, self.pressed, self.focused = selected, True, 0.0, False, False
        self.configure(width=self._wanted_width())
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Enter>", lambda _e: self._glow(1.0))
        self.bind("<Leave>", lambda _e: self._leave())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<FocusIn>", lambda _e: self._focus(True))
        self.bind("<FocusOut>", lambda _e: self._focus(False))
        self.bind("<space>", self._invoke)
        self.bind("<Return>", self._invoke)
        if tip:
            Tooltip(self, tip)

    def _size(self):
        return 9 if self.small else 10

    def _wanted_width(self):
        pad = px(12 if self.small else 18)
        icon = (px(26) if self.text else px(18)) if self.icon else 0
        return text_width(self.text, self._size(), True) + 2 * pad + icon

    def _glow(self, target):
        if not self.enabled:
            return
        start = self.hot

        def step(t):
            self.hot = start + (target - start) * t
            self.redraw()

        animate(self, "hot", 130, step)

    def _leave(self):
        self.pressed = False
        self._glow(0.0)

    def _press(self, _event):
        if self.enabled:
            self.pressed = True
            self.redraw()

    def _release(self, event):
        was = self.pressed
        self.pressed = False
        self.redraw()
        if was and self.enabled and 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.height:
            self.focus_set()
            if self.command:
                self.command()

    def _invoke(self, _event=None):
        if self.enabled and self.command:
            self.command()

    def _focus(self, flag):
        self.focused = flag
        self.redraw()

    def set_text(self, text):
        self.text = text
        self.configure(width=max(self._wanted_width(), 1))
        self.redraw()

    def set_kind(self, kind):
        self.kind = kind
        self.redraw()

    def set_selected(self, flag):
        if flag != self.selected:
            self.selected = flag
            self.redraw()

    def set_enabled(self, flag):
        self.enabled = flag
        self.configure(cursor="hand2" if flag else "arrow")
        self.redraw()

    def redraw(self):
        self.delete("all")
        w, h = max(self.winfo_width(), 4), self.height
        hot, r = self.hot, h / 2
        text_color, weight = T.TEXT, True
        if not self.enabled:
            rrect(self, 0.5, 0.5, w - 0.5, h - 0.5, r, fill=T.SURFACE2, outline=T.HAIR)
            text_color = T.DIM
        elif self.kind == "primary" and not self.selected:
            lift = 0.16 * hot - (0.14 if self.pressed else 0)
            tone = (lambda col: mix(col, "#FFFFFF", lift)) if lift >= 0 else (
                lambda col: mix(col, "#000000", -lift))
            gradient_h(self, 0, 0, w, h, tone(T.A1), tone(T.A2), r=r, step=max(1, px(2)))
            text_color = T.ON
        elif self.selected:
            rrect(self, 0.5, 0.5, w - 0.5, h - 0.5, r, fill=mix(T.ACCENT_SOFT, T.A1, 0.18 * hot),
                  outline=mix(T.ACCENT_LINE, T.A1, 0.5))
        elif self.kind == "danger":
            rrect(self, 0.5, 0.5, w - 0.5, h - 0.5, r, fill=mix(T.SURFACE, T.ERROR, 0.12 + 0.1 * hot),
                  outline=mix(T.SURFACE, T.ERROR, 0.4))
            text_color = T.ERROR
        elif self.kind == "ghost":
            if hot > 0.01:
                rrect(self, 0.5, 0.5, w - 0.5, h - 0.5, r, fill=mix(self["bg"], T.SURFACE2, hot),
                      outline="")
            text_color, weight = mix(T.MUTED, T.TEXT, hot), False
        else:
            rrect(self, 0.5, 0.5, w - 0.5, h - 0.5, r,
                  fill=mix(T.SURFACE2, T.RAISED, hot - (0.4 if self.pressed else 0)),
                  outline=mix(T.BORDER, T.ACCENT_LINE, hot))
        if self.focused:
            rrect(self, 1.5, 1.5, w - 1.5, h - 1.5, r, fill="", outline=T.A1, width=2)
        size = self._size()
        total = text_width(self.text, size, weight) if self.text else 0
        icon_w = px(18) if self.icon else 0
        gap = px(8) if (self.icon and self.text) else 0
        x = (w - total - icon_w - gap) / 2
        if self.icon:
            draw_icon(self, self.icon, x + icon_w / 2, h / 2, px(7.5), text_color)
        if self.text:
            self.create_text(x + icon_w + gap, h / 2 + 0.5, text=self.text, anchor="w",
                             fill=text_color, font=font(size, weight))


# ---------------------------------------------------------------- toggle

class Toggle(tk.Frame):
    """Switch with an optional caption and hint, bound to a tk.BooleanVar. command fires on
    user clicks only."""

    def __init__(self, parent, text, variable, command=None, hint=None):
        super().__init__(parent, bg=parent["bg"])
        self.variable, self.command, self.enabled = variable, command, True
        self.pos = 1.0 if variable.get() else 0.0
        self.w, self.h = px(46), px(26)
        self.canvas = tk.Canvas(self, width=self.w, height=self.h, bg=self["bg"], bd=0,
                                highlightthickness=0, takefocus=1, cursor="hand2")
        self.caption = None
        if text:
            self.canvas.pack(side="right")
            words = tk.Frame(self, bg=self["bg"])
            words.pack(side="left", fill="x", expand=True, padx=(0, px(12)))
            self.caption = label(words, text, 10, T.TEXT)
            self.caption.pack(fill="x")
            if hint:
                note(words, hint, T.MUTED).pack(fill="x", pady=(px(1), 0))
            self.caption.bind("<Button-1>", self._toggle)
            words.bind("<Button-1>", self._toggle)
        else:
            self.canvas.pack()
        self.focused = False
        self.canvas.bind("<Button-1>", self._toggle)
        self.canvas.bind("<space>", self._toggle)
        self.canvas.bind("<Return>", self._toggle)
        self.canvas.bind("<FocusIn>", lambda _e: self._focus(True))
        self.canvas.bind("<FocusOut>", lambda _e: self._focus(False))
        variable.trace_add("write", lambda *_a: self._sync())
        self.redraw()

    def _focus(self, flag):
        self.focused = flag
        self.redraw()

    def _sync(self):
        target = 1.0 if self.variable.get() else 0.0
        start = self.pos

        def step(t):
            self.pos = start + (target - start) * t
            self.redraw()

        animate(self.canvas, "pos", 220, step, ease=ease_back)

    def set_enabled(self, enabled):
        self.enabled = enabled
        self.canvas.configure(cursor="hand2" if enabled else "arrow", takefocus=1 if enabled else 0)
        if self.caption:
            self.caption.configure(fg=T.TEXT if enabled else T.DIM)
        self.redraw()

    def _toggle(self, _event=None):
        if not self.enabled:
            return "break"
        self.canvas.focus_set()
        self.variable.set(not self.variable.get())
        if self.command:
            self.command()
        return "break"

    def redraw(self):
        c, p = self.canvas, clamp(self.pos, 0.0, 1.0)
        c.delete("all")
        w, h = self.w, self.h
        if self.enabled:
            if p > 0.02:
                gradient_h(c, 1, 1, w - 1, h - 1, mix(T.RAISED, T.A1, p), mix(T.RAISED, T.A2, p),
                           r=(h - 2) / 2, step=2)
            else:
                rrect(c, 1, 1, w - 1, h - 1, (h - 2) / 2, fill=T.RAISED, outline=T.BORDER)
        else:
            rrect(c, 1, 1, w - 1, h - 1, (h - 2) / 2, fill=T.SURFACE2, outline=T.HAIR)
        if self.focused:
            rrect(c, 0.5, 0.5, w - 0.5, h - 0.5, h / 2, fill="", outline=T.A1, width=2)
        r = (h - px(8)) / 2
        cx = h / 2 + (w - h) * self.pos
        c.create_oval(cx - r, h / 2 - r + 1, cx + r, h / 2 + r + 1, fill="#05050A", outline="")
        c.create_oval(cx - r, h / 2 - r, cx + r, h / 2 + r,
                      fill="#FFFFFF" if self.enabled else T.DIM, outline="")


# ---------------------------------------------------------------- slider

class Slider(tk.Frame):
    """Gradient slider with a value pill. on_change fires only for user input, never for set().
    Click the pill to type a value, double-click the track to reset, arrow keys nudge."""

    def __init__(self, parent, text, low, high, step, value, on_change, fmt=None, default=None):
        super().__init__(parent, bg=parent["bg"])
        self.low, self.high, self.step, self.on_change = low, high, step, on_change
        self.default, self.enabled = default, True
        self.fmt = fmt or ((lambda v: f"{v:.2f}") if step < 1 else str)
        self.pad = px(10)
        self.hot, self.inside, self.dragging = 0.0, False, False
        top = tk.Frame(self, bg=self["bg"])
        top.pack(fill="x")
        self.top = top
        self.caption = label(top, text, 10, T.MUTED)
        self.caption.pack(side="left")
        self.readout = tk.Label(top, bg=T.SURFACE2, fg=T.TEXT, font=font(10, True), width=7,
                                padx=px(6), pady=px(2), cursor="xterm")
        self.readout.pack(side="right")
        self.readout.bind("<Button-1>", self._edit)
        self.entry = None
        self.canvas = tk.Canvas(self, height=px(30), bg=self["bg"], highlightthickness=0,
                                takefocus=1, cursor="hand2")
        self.canvas.pack(fill="x", pady=(px(4), px(2)))
        c = self.canvas
        c.bind("<Configure>", lambda _e: self.redraw())
        c.bind("<Button-1>", self._press)
        c.bind("<B1-Motion>", self._click)
        c.bind("<ButtonRelease-1>", self._release)
        c.bind("<Double-Button-1>", self._reset)
        c.bind("<Enter>", lambda _e: self._hover(True))
        c.bind("<Leave>", lambda _e: self._hover(False))
        c.bind("<FocusIn>", lambda _e: self.redraw())
        c.bind("<FocusOut>", lambda _e: self.redraw())
        for key, delta in (("<Left>", -1), ("<Down>", -1), ("<Right>", 1), ("<Up>", 1),
                           ("<Prior>", 10), ("<Next>", -10)):
            c.bind(key, lambda _e, d=delta: self._user(self.value + d * self.step))
        c.bind("<Home>", lambda _e: self._user(self.low))
        c.bind("<End>", lambda _e: self._user(self.high))
        self.value = self._quantize(value)
        self.shown = float(self.value)
        self.readout.configure(text=self.fmt(self.value))

    def _quantize(self, value):
        value = clamp(value, self.low, self.high)
        value = round(round(value / self.step) * self.step, 2)
        return value if self.step < 1 else int(value)

    def set(self, value, animate_it=False):
        self.value = self._quantize(value)
        if animate_it:
            start, target = self.shown, float(self.value)

            def step(t):
                self.shown = start + (target - start) * t
                self.readout.configure(text=self.fmt(self._quantize(self.shown)))
                self.redraw()

            animate(self.canvas, "glide", 260, step)
        else:
            self.shown = float(self.value)
            self.readout.configure(text=self.fmt(self.value))
            self.redraw()

    def set_enabled(self, enabled):
        self.enabled = enabled
        self.caption.configure(fg=T.MUTED if enabled else T.DIM)
        self.readout.configure(fg=T.TEXT if enabled else T.DIM)
        self.canvas.configure(cursor="hand2" if enabled else "arrow", takefocus=1 if enabled else 0)
        self.redraw()

    # ----- typing a value
    def _edit(self, _event):
        if not self.enabled or self.entry is not None:
            return
        shown = self.fmt(self.value)
        number = "".join(ch for ch in shown if ch in "0123456789.-")
        self.entry = tk.Entry(self.top, width=7, justify="center", relief="flat", bd=0,
                              bg=T.SURFACE2, fg=T.TEXT, insertbackground=T.A1,
                              font=font(10, True), highlightthickness=1,
                              highlightbackground=T.ACCENT_LINE, highlightcolor=T.A1)
        self.readout.pack_forget()
        self.entry.pack(side="right", ipady=px(2))
        self.entry.insert(0, number)
        self.entry.select_range(0, "end")
        self.entry.focus_set()
        self.entry.bind("<Return>", lambda _e: self._commit(True))
        self.entry.bind("<Escape>", lambda _e: self._commit(False))
        self.entry.bind("<FocusOut>", lambda _e: self._commit(True))

    def _commit(self, accept):
        entry, self.entry = self.entry, None
        if entry is None:
            return
        text = entry.get()
        entry.destroy()
        self.readout.pack(side="right")
        if accept:
            try:
                self._user(float(text))
            except ValueError:
                pass

    # ----- drawing and input
    def _hover(self, inside):
        self.inside = inside
        self._grow(1.0 if inside or self.dragging else 0.0)

    def _grow(self, target):
        start = self.hot

        def step(t):
            self.hot = start + (target - start) * t
            self.redraw()

        animate(self.canvas, "hot", 140, step)

    def _x(self, value, width):
        return self.pad + (width - 2 * self.pad) * (value - self.low) / (self.high - self.low)

    def redraw(self):
        c = self.canvas
        c.delete("all")
        width = max(c.winfo_width(), px(60))
        mid = px(15)
        track = px(6)
        x = self._x(self.shown, width)
        live = self.enabled
        rrect(c, self.pad - track / 2, mid - track / 2, width - self.pad + track / 2,
              mid + track / 2, track / 2, fill=T.RAISED, outline="")
        if x - self.pad > 1:
            if live:
                gradient_h(c, self.pad - track / 2, mid - track / 2, x, mid + track / 2, T.A1,
                           mix(T.A1, T.A2, (x - self.pad) / max(width - 2 * self.pad, 1)),
                           r=track / 2, step=px(3))
            else:
                rrect(c, self.pad - track / 2, mid - track / 2, x, mid + track / 2, track / 2,
                      fill=T.DIM, outline="")
        if self.default is not None and live:
            tick = self._x(self.default, width)
            c.create_line(tick, mid + px(7), tick, mid + px(11), fill=T.DIM, width=2)
        r = px(8) + px(1.5) * self.hot
        if live:
            focused = c.focus_displayof() == c
            if focused or self.hot > 0.02:
                halo = T.A1 if focused else mix(self["bg"], T.A1, self.hot * 0.7)
                c.create_oval(x - r - px(4), mid - r - px(4), x + r + px(4), mid + r + px(4),
                              outline=halo, width=2)
        c.create_oval(x - r, mid - r, x + r, mid + r, fill="#FFFFFF" if live else T.MUTED,
                      outline=mix(T.A1, T.A2, (x - self.pad) / max(width - 2 * self.pad, 1))
                      if live else T.BORDER, width=px(3) if live else 1)

    def _press(self, event):
        self.dragging = True
        self._grow(1.0)
        self._click(event)

    def _release(self, _event):
        self.dragging = False
        self._grow(1.0 if self.inside else 0.0)

    def _click(self, event):
        if not self.enabled:
            return
        self.canvas.focus_set()
        span = max(self.canvas.winfo_width() - 2 * self.pad, 1)
        fraction = clamp((event.x - self.pad) / span, 0.0, 1.0)
        self._user(self.low + fraction * (self.high - self.low))

    def _reset(self, _event):
        if self.enabled and self.default is not None:
            self._user(self.default, True)

    def _user(self, value, animate_it=False):
        if not self.enabled:
            return
        before = self.value
        self.set(value, animate_it)
        if self.value != before:
            self.on_change(self.value)


# ---------------------------------------------------------------- segmented control

class Segmented(tk.Canvas):
    """Single-row choice with a sliding highlight."""

    def __init__(self, parent, options, value, command, height=34):
        self.options = list(options)
        self.height = px(height)
        longest = max((text_width(o, 9, True) for o in self.options), default=40)
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, bd=0, height=self.height,
                         width=len(self.options) * (longest + px(26)) + px(8), cursor="hand2",
                         takefocus=1)
        self.command, self.value, self.hover = command, value, -1
        self.pos = float(self._index(value))
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._move)
        self.bind("<Leave>", lambda _e: self._set_hover(-1))
        self.bind("<Left>", lambda _e: self._step(-1))
        self.bind("<Right>", lambda _e: self._step(1))
        self.bind("<FocusIn>", lambda _e: self.redraw())
        self.bind("<FocusOut>", lambda _e: self.redraw())

    def _index(self, value):
        return self.options.index(value) if value in self.options else 0

    def _slot(self, x):
        inset = px(4)
        span = max(self.winfo_width() - 2 * inset, 1) / len(self.options)
        return int(clamp((x - inset) // span, 0, len(self.options) - 1))

    def _move(self, event):
        self._set_hover(self._slot(event.x))

    def _set_hover(self, index):
        if index != self.hover:
            self.hover = index
            self.redraw()

    def _click(self, event):
        self.focus_set()
        self._pick(self.options[self._slot(event.x)])

    def _step(self, delta):
        index = clamp(self._index(self.value) + delta, 0, len(self.options) - 1)
        self._pick(self.options[index])

    def _pick(self, option):
        if option == self.value:
            return
        self.set(option, True)
        self.command(option)

    def set(self, value, animate_it=False):
        self.value = value
        target = float(self._index(value))
        start = self.pos
        if animate_it:
            def step(t):
                self.pos = start + (target - start) * t
                self.redraw()
            animate(self, "slide", 240, step, ease=ease_back)
        else:
            self.pos = target
            self.redraw()

    def redraw(self):
        self.delete("all")
        w, h = max(self.winfo_width(), 10), self.height
        rrect(self, 0.5, 0.5, w - 0.5, h - 0.5, px(10), fill=T.SURFACE2, outline=T.HAIR)
        inset = px(4)
        span = (w - 2 * inset) / len(self.options)
        x = inset + span * self.pos
        rrect(self, x + 1, inset, x + span - 1, h - inset, px(7), fill=T.ACCENT_SOFT,
              outline=T.ACCENT_LINE)
        for index, option in enumerate(self.options):
            active = option == self.value
            color = T.TEXT if active else (T.TEXT if index == self.hover else T.MUTED)
            self.create_text(inset + span * (index + 0.5), h / 2 + 0.5, text=option, fill=color,
                             font=font(9, active))
        if self.focus_displayof() == self:
            rrect(self, 1.5, 1.5, w - 1.5, h - 1.5, px(10), fill="", outline=T.A1, width=2)


# ---------------------------------------------------------------- text field and dropdown

class Field(tk.Canvas):
    """Rounded text entry. The tk.Entry lives in .entry; bind to .variable."""

    def __init__(self, parent, variable=None, width=8, align="left", on_enter=None, mono_font=False,
                 height=36):
        self.height = px(height)
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, bd=0, height=self.height)
        self.variable = variable or tk.StringVar()
        self.entry = tk.Entry(self, textvariable=self.variable, width=width, relief="flat", bd=0,
                              bg=T.SURFACE2, fg=T.TEXT, insertbackground=T.A1,
                              selectbackground=T.ACCENT_LINE, selectforeground=T.TEXT,
                              highlightthickness=0, justify=align,
                              font=mono(10) if mono_font else font(10))
        self.pad = px(12)
        self.window = self.create_window(self.pad, self.height / 2, window=self.entry, anchor="w")
        self.configure(width=self.entry.winfo_reqwidth() + 2 * self.pad)
        self.focused = False
        self.entry.bind("<FocusIn>", lambda _e: self._focus(True))
        self.entry.bind("<FocusOut>", lambda _e: self._focus(False))
        if on_enter:
            self.entry.bind("<Return>", lambda _e: on_enter())
        self.bind("<Configure>", self._resize)
        self.bind("<Button-1>", lambda _e: self.entry.focus_set())

    def _resize(self, event):
        self.itemconfigure(self.window, width=max(event.width - 2 * self.pad, 10))
        self.redraw()

    def _focus(self, flag):
        self.focused = flag
        self.redraw()

    def redraw(self):
        self.delete("bg")
        w = max(self.winfo_width(), 10)
        rrect(self, 0.5, 0.5, w - 0.5, self.height - 0.5, px(9), fill=T.SURFACE2,
              outline=T.A1 if self.focused else T.BORDER, width=2 if self.focused else 1, tags="bg")
        self.tag_lower("bg")


class PopupList:
    """A themed drop-down list under a widget. Click an item to choose it."""

    def __init__(self, anchor, options, current, on_pick, width=None, labels=None, rows=8):
        self.anchor, self.on_pick = anchor, on_pick
        top = self.top = tk.Toplevel(anchor)
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        top.configure(bg=T.BORDER)
        width = width or anchor.winfo_width()
        row_h = px(34)
        shown = min(len(options), rows)
        shell = tk.Frame(top, bg=T.SURFACE2)
        shell.pack(padx=1, pady=1, fill="both", expand=True)
        self.canvas = tk.Canvas(shell, bg=T.SURFACE2, highlightthickness=0, bd=0, width=width,
                                height=row_h * shown)
        self.canvas.pack(fill="both", expand=True)
        for index, option in enumerate(options):
            y = index * row_h
            current_row = option == current
            self.canvas.create_rectangle(0, y, width, y + row_h, fill=T.SURFACE2, width=0,
                                         tags=(f"row{index}",))
            text = labels[index] if labels else str(option)
            self.canvas.create_text(px(14), y + row_h / 2, text=text, anchor="w",
                                    fill=T.A2 if current_row else T.TEXT,
                                    font=font(10, current_row), tags=(f"row{index}",))
            self.canvas.tag_bind(f"row{index}", "<Enter>",
                                 lambda _e, i=index: self._hover(i, row_h, width))
            self.canvas.tag_bind(f"row{index}", "<Button-1>", lambda _e, o=option: self._pick(o))
        self.canvas.configure(scrollregion=(0, 0, width, row_h * len(options)))
        self.row_h, self.count, self.rows = row_h, len(options), shown
        self.canvas.bind("<MouseWheel>", self._wheel)
        top.update_idletasks()
        x = anchor.winfo_rootx()
        y = anchor.winfo_rooty() + anchor.winfo_height() + px(4)
        if y + top.winfo_reqheight() > top.winfo_screenheight() - px(20):
            y = anchor.winfo_rooty() - top.winfo_reqheight() - px(4)
        top.geometry(f"+{x}+{y}")
        top.bind("<Escape>", lambda _e: self.close())
        top.bind("<ButtonPress-1>", self._outside)
        top.focus_force()
        try:
            top.grab_set()
        except tk.TclError:
            pass

    def _hover(self, index, row_h, width):
        for i in range(self.count):
            self.canvas.itemconfigure(f"row{i}&&rectangle", fill=T.SURFACE2)
        self.canvas.itemconfigure(f"row{index}&&rectangle", fill=T.RAISED)

    def _wheel(self, event):
        if self.count > self.rows:
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def _outside(self, event):
        top = self.top
        inside = (top.winfo_rootx() <= event.x_root <= top.winfo_rootx() + top.winfo_width()
                  and top.winfo_rooty() <= event.y_root <= top.winfo_rooty() + top.winfo_height())
        if not inside:
            self.close()

    def _pick(self, option):
        self.close()
        self.on_pick(option)

    def close(self):
        try:
            self.top.grab_release()
            self.top.destroy()
        except tk.TclError:
            pass


class Select(tk.Canvas):
    """Dropdown. options are values; labels (optional) are what is shown for each."""

    def __init__(self, parent, options, value, command, labels=None, width=180, placeholder="Choose",
                 height=36):
        self.height = px(height)
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, bd=0, height=self.height,
                         width=px(width), cursor="hand2", takefocus=1)
        self.options, self.labels, self.value = list(options), labels, value
        self.command, self.placeholder, self.hot, self.popup = command, placeholder, 0.0, None
        self.enabled = True
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Enter>", lambda _e: self._glow(1.0))
        self.bind("<Leave>", lambda _e: self._glow(0.0))
        self.bind("<Button-1>", self._open)
        self.bind("<space>", self._open)
        self.bind("<Return>", self._open)

    def _glow(self, target):
        start = self.hot

        def step(t):
            self.hot = start + (target - start) * t
            self.redraw()

        animate(self, "hot", 130, step)

    def set_options(self, options, labels=None, value=None):
        self.options, self.labels = list(options), labels
        if value is not None or self.value not in self.options:
            self.value = value
        self.redraw()

    def set(self, value):
        self.value = value
        self.redraw()

    def set_enabled(self, flag):
        self.enabled = flag
        self.configure(cursor="hand2" if flag else "arrow")
        self.redraw()

    def _text(self):
        if self.value in self.options:
            i = self.options.index(self.value)
            return self.labels[i] if self.labels else str(self.value)
        return self.placeholder

    def _open(self, _event=None):
        if not self.enabled or not self.options:
            return
        if self.popup is not None:
            self.popup.close()
            self.popup = None
            return
        self.popup = PopupList(self, self.options, self.value, self._chosen, labels=self.labels)
        self.popup.top.bind("<Destroy>", lambda _e: setattr(self, "popup", None), add="+")

    def _chosen(self, option):
        self.value = option
        self.redraw()
        self.command(option)

    def redraw(self):
        self.delete("all")
        w, h = max(self.winfo_width(), 10), self.height
        rrect(self, 0.5, 0.5, w - 0.5, h - 0.5, px(9), fill=mix(T.SURFACE2, T.RAISED, self.hot * 0.6),
              outline=mix(T.BORDER, T.ACCENT_LINE, self.hot))
        color = T.TEXT if self.value in self.options and self.enabled else T.DIM
        self.create_text(px(12), h / 2 + 0.5, text=self._text(), anchor="w", fill=color,
                         font=font(10))
        draw_icon(self, "chevron_down", w - px(18), h / 2, px(5), T.MUTED)


# ---------------------------------------------------------------- tiles

class Tile(tk.Canvas):
    """Selectable rounded tile with a drawn preview and a caption.
    draw(canvas, cx, cy, w, h) paints the preview; set_selected(True) shows the accent state."""

    def __init__(self, parent, text, command, draw=None, height=84, caption_size=8):
        self.height = px(height)
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, bd=0, height=self.height,
                         width=px(80), cursor="hand2", takefocus=1)
        self.text, self.command, self.draw, self.hot, self.selected = text, command, draw, 0.0, False
        self.caption_size, self.focused = caption_size, False
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Enter>", lambda _e: self._glow(1.0))
        self.bind("<Leave>", lambda _e: self._glow(0.0))
        self.bind("<Button-1>", lambda _e: (self.focus_set(), command()))
        self.bind("<space>", lambda _e: command())
        self.bind("<Return>", lambda _e: command())
        self.bind("<FocusIn>", lambda _e: self._focus(True))
        self.bind("<FocusOut>", lambda _e: self._focus(False))

    def _focus(self, flag):
        self.focused = flag
        self.redraw()

    def _glow(self, target):
        start = self.hot

        def step(t):
            self.hot = start + (target - start) * t
            self.redraw()

        animate(self, "hot", 130, step)

    def set_selected(self, flag):
        if flag != self.selected:
            self.selected = flag
            self.redraw()

    def redraw(self):
        self.delete("all")
        w, h = max(self.winfo_width(), 10), self.height
        if self.selected:
            fill, edge = T.ACCENT_SOFT, mix(T.ACCENT_LINE, T.A1, 0.5)
        else:
            fill, edge = mix(T.SURFACE2, T.RAISED, self.hot * 0.7), mix(T.HAIR, T.BORDER, self.hot)
        rrect(self, 0.5, 0.5, w - 0.5, h - 0.5, px(11), fill=fill, outline=edge,
              width=2 if self.selected else 1)
        if self.focused:
            rrect(self, 2, 2, w - 2, h - 2, px(10), fill="", outline=T.A1, width=2)
        caption_h = px(22) if self.text else 0
        if self.draw:
            self.draw(self, w / 2, (h - caption_h) / 2 + px(2), w, h - caption_h)
        if self.text:
            self.create_text(w / 2, h - px(13), text=self.text, font=font(self.caption_size + 1,
                             self.selected), fill=T.TEXT if self.selected else T.MUTED)


def crosshair_painter(get_cfg, backdrop=None):
    """Tile painter that draws a crosshair config scaled to fit the tile."""
    def paint(canvas, cx, cy, w, h):
        cfg = get_cfg()
        extent = crosshair_extent(cfg)
        factor = min(2.4, (min(w, h) * 0.34) / max(extent, 1))
        cfg = scaled_crosshair(cfg, factor)
        draw_crosshair(canvas, int(round(cx)), cfg, int(round(cy)))
    return paint


# ---------------------------------------------------------------- color picker

class ColorPicker(tk.Frame):
    """Saturation/value square, hue strip and hex field. on_change(hex) fires on user input."""

    def __init__(self, parent, color, on_change):
        super().__init__(parent, bg=parent["bg"])
        self.on_change = on_change
        self.w, self.h = px(300), px(150)
        self.zoom = 2
        self.cols, self.rows = self.w // self.zoom, self.h // self.zoom
        self.hue, self.sat, self.val = 0.0, 1.0, 1.0
        self.sv = tk.Canvas(self, width=self.w, height=self.h, bg=self["bg"], highlightthickness=0,
                            cursor="crosshair")
        self.sv.pack(anchor="w")
        self.hue_bar = tk.Canvas(self, width=self.w, height=px(20), bg=self["bg"],
                                 highlightthickness=0, cursor="hand2")
        self.hue_bar.pack(anchor="w", pady=(px(10), 0))
        self.image = None
        self.job = None
        self.sv.bind("<Button-1>", self._sv)
        self.sv.bind("<B1-Motion>", self._sv)
        self.hue_bar.bind("<Button-1>", self._hue)
        self.hue_bar.bind("<B1-Motion>", self._hue)
        row = tk.Frame(self, bg=self["bg"])
        row.pack(fill="x", pady=(px(12), 0))
        self.chip = tk.Canvas(row, width=px(36), height=px(36), bg=self["bg"], highlightthickness=0)
        self.chip.pack(side="left")
        self.hex_var = tk.StringVar()
        self.field = Field(row, self.hex_var, width=9, mono_font=True, on_enter=self._typed)
        self.field.pack(side="left", padx=px(10))
        self.field.entry.bind("<FocusOut>", lambda _e: self._typed(), add="+")
        self.set_color(color)

    @property
    def color(self):
        r, g, b = colorsys.hsv_to_rgb(self.hue, self.sat, self.val)
        return "#%02X%02X%02X" % (round(r * 255), round(g * 255), round(b * 255))

    def set_color(self, color):
        if not is_hex(color):
            return
        r, g, b = (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
        h, s, v = colorsys.rgb_to_hsv(r, g, b)
        if s > 0.02 and v > 0.02:
            self.hue = h
        self.sat, self.val = s, v
        self._refresh()

    def _refresh(self, rebuild=True):
        if rebuild:
            self._paint_sv()
        self._paint_hue()
        self._paint_marker()
        color = self.color
        self.hex_var.set(color)
        self.chip.delete("all")
        rrect(self.chip, 0.5, 0.5, px(36) - 0.5, px(36) - 0.5, px(9), fill=color, outline=T.BORDER)

    def _paint_sv(self):
        rows = []
        for y in range(self.rows):
            v = 1.0 - y / max(self.rows - 1, 1)
            cells = []
            for x in range(self.cols):
                r, g, b = colorsys.hsv_to_rgb(self.hue, x / max(self.cols - 1, 1), v)
                cells.append("#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255)))
            rows.append("{" + " ".join(cells) + "}")
        small = tk.PhotoImage(width=self.cols, height=self.rows)
        small.put(" ".join(rows))
        self.image = small.zoom(self.zoom, self.zoom)
        self.sv.delete("img")
        self.sv.create_image(0, 0, image=self.image, anchor="nw", tags="img")
        self.sv.tag_lower("img")

    def _paint_hue(self):
        self.hue_bar.delete("all")
        w, h = self.w, px(20)
        steps = 90
        for i in range(steps):
            r, g, b = colorsys.hsv_to_rgb(i / steps, 1, 1)
            self.hue_bar.create_rectangle(i * w / steps, px(5), (i + 1) * w / steps + 1, h - px(5),
                                          fill="#%02x%02x%02x" % (int(r * 255), int(g * 255),
                                                                  int(b * 255)), width=0)
        x = self.hue * w
        self.hue_bar.create_oval(x - px(8), h / 2 - px(8), x + px(8), h / 2 + px(8),
                                 fill=self._pure_hue(), outline="#FFFFFF", width=px(3))

    def _pure_hue(self):
        r, g, b = colorsys.hsv_to_rgb(self.hue, 1, 1)
        return "#%02X%02X%02X" % (round(r * 255), round(g * 255), round(b * 255))

    def _paint_marker(self):
        self.sv.delete("marker")
        x, y = self.sat * (self.w - 1), (1 - self.val) * (self.h - 1)
        r = px(8)
        self.sv.create_oval(x - r - 1, y - r - 1, x + r + 1, y + r + 1, outline="#000000", width=1,
                            tags="marker")
        self.sv.create_oval(x - r, y - r, x + r, y + r, outline="#FFFFFF", width=2, tags="marker")

    def _sv(self, event):
        self.sat = clamp(event.x / (self.w - 1), 0, 1)
        self.val = 1 - clamp(event.y / (self.h - 1), 0, 1)
        self._refresh(rebuild=False)
        self.on_change(self.color)

    def _hue(self, event):
        self.hue = clamp(event.x / self.w, 0, 0.9999)
        if self.job is None:
            self.job = self.after(35, self._hue_done)
        self._paint_hue()
        self.hex_var.set(self.color)
        self.on_change(self.color)

    def _hue_done(self):
        self.job = None
        self._refresh()

    def _typed(self):
        text = self.hex_var.get().strip()
        if len(text) == 6 and not text.startswith("#"):
            text = "#" + text
        if is_hex(text):
            self.set_color(text.upper())
            self.on_change(self.color)
        else:
            self.hex_var.set(self.color)


class Meter(tk.Canvas):
    """A labelled horizontal bar for a live percentage (0 to 100)."""

    def __init__(self, parent, text):
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, bd=0, height=px(46))
        self.text, self.value, self.detail = text, 0, ""
        self.bind("<Configure>", lambda _e: self.redraw())

    def set(self, value, detail=""):
        value = max(0, min(100, value))
        if (value, detail) != (self.value, self.detail):
            self.value, self.detail = value, detail
            self.redraw()

    def redraw(self):
        self.delete("all")
        w = max(self.winfo_width(), px(40))
        self.create_text(0, px(9), text=self.text, anchor="w", fill=T.MUTED, font=font(9, True))
        self.create_text(w, px(9), text=self.detail or f"{self.value}%", anchor="e", fill=T.TEXT,
                         font=font(9, True))
        top, bottom = px(24), px(36)
        rrect(self, 0, top, w, bottom, (bottom - top) / 2, fill=T.SURFACE2, outline="")
        fill_w = max(bottom - top, w * self.value / 100)
        hot = self.value >= 90
        gradient_h(self, 0, top, fill_w, bottom, T.WARN if hot else T.A1, T.ERROR if hot else T.A2,
                   r=(bottom - top) / 2, step=2)
