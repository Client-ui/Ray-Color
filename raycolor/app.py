"""The Ray Color application: window shell, navigation and every action the pages call."""

import atexit
import queue
import re
import random
import os
import sys
import time
import tkinter as tk
from tkinter import filedialog

from . import core, hotkeys, icons, theme
from .backups import backup_config, keep_unreadable, label as backup_label, list_backups
from .boost import GameBoost, LoadMeter, close_app, heavy_apps
from .core import (APP_NAME, APP_VERSION, BUILTIN_PROFILES, COLOR_DEFAULTS, COLOR_PRESETS,
                   BOOST_MARKER_PATH, CONFIG_PATH, CROSS_PRESETS, DISPLAY_MARKER_PATH, ICON_DIR, RECOVERY_PATH, SHAPES,
                   VIBRANCE_RECOVERY_PATH, ScalingControl, VibranceControl, build_ramp,
                   clamp, clean_profile, effective_scale, scale_crosshair, clock_text, decode_profile, encode_profile, in_window,
                   linear_ramp, merge_config, parse_clock, percent_from_level,
                   profile_from_config, read_json, resource_path, valid_profile_name,
                   valid_ramp, write_json)
from .overlays import (CommandPalette, Dialog, EyeDropper, Osd, TestPattern, Toast, PATTERNS)
from .stretch import ScreenStretch
from .stats import add_playtime
from .trainers import TrainerWindow
from .theme import (T, animate, draw_icon, draw_logo, ease_back, font, gradient_h, gradient_v,
                    init_fonts, init_scale,
                    mix, px, rrect, set_accent, set_animations)
from .widgets import Badge, Button, Card, Toggle, kbd, label, note, Tooltip
from .pages import PAGE_ORDER, make_page

STATUS_LEVEL = {"info": "MUTED", "ok": "OK", "warn": "WARN", "error": "ERROR"}


class NavItem(tk.Canvas):
    """Sidebar entry: icon, label, animated active pill and an optional status dot."""

    def __init__(self, parent, name, icon, command, shortcut):
        super().__init__(parent, height=px(50), bg=parent["bg"], highlightthickness=0, bd=0,
                         cursor="hand2", takefocus=1)
        self.name, self.icon, self.command, self.shortcut = name, icon, command, shortcut
        self.active, self.hot, self.dot, self.focused = 0.0, 0.0, None, False
        self.compact = False
        self.tip = Tooltip(self, "")           # filled in only while the sidebar shows icons alone
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Enter>", lambda _e: self._anim("hot", 1.0))
        self.bind("<Leave>", lambda _e: self._anim("hot", 0.0))
        self.bind("<Button-1>", lambda _e: (self.focus_set(), command()))
        self.bind("<space>", lambda _e: command())
        self.bind("<Return>", lambda _e: command())
        self.bind("<Down>", lambda _e: self._step(1))
        self.bind("<Up>", lambda _e: self._step(-1))
        self.bind("<FocusIn>", lambda _e: self._focus(True))
        self.bind("<FocusOut>", lambda _e: self._focus(False))

    def _step(self, delta):
        """Arrow keys move through the sidebar and open each page as they go."""
        siblings = [w for w in self.master.winfo_children() if isinstance(w, NavItem)]
        index = siblings.index(self) + delta
        if 0 <= index < len(siblings):
            siblings[index].focus_set()
            siblings[index].command()
        return "break"

    def _focus(self, flag):
        self.focused = flag
        self.redraw()

    def _anim(self, attr, target):
        start = getattr(self, attr)

        def step(t):
            setattr(self, attr, start + (target - start) * t)
            self.redraw()

        animate(self, attr, 160, step)

    def set_active(self, flag):
        self._anim("active", 1.0 if flag else 0.0)

    def set_dot(self, color):
        self.dot = color
        self.redraw()

    def redraw(self):
        self.delete("all")
        w, h = max(self.winfo_width(), 20), max(self.winfo_height(), px(30))
        a, hot = self.active, self.hot
        # active page: a solid accent-gradient pill with dark text; hover: a soft pill
        if hot > 0.01 and a < 0.5:
            rrect(self, px(2), 2, w - px(2), h - 2, (h - 4) / 2,
                  fill=mix(T.SIDEBAR, T.SURFACE2, hot), outline="")
        if a > 0.02:
            gradient_h(self, px(2), 2, w - px(2), h - 2, mix(T.SIDEBAR, T.A1, a),
                       mix(T.SIDEBAR, T.A2, a), r=(h - 4) / 2, step=3)
        if self.focused:
            rrect(self, px(2), 2, w - px(2), h - 2, (h - 4) / 2, fill="", outline=T.A1, width=2)
        color = mix(mix(T.DIM, T.TEXT, hot), T.ON, a)
        if self.compact:
            draw_icon(self, self.icon, w / 2, h / 2, px(8.5), color)
            if self.dot:
                self.create_oval(w - px(18), px(8), w - px(10), px(16), fill=self.dot, outline="")
            return
        draw_icon(self, self.icon, px(30), h / 2, px(8.5), color)
        self.create_text(px(54), h / 2 + 0.5, text=self.name, anchor="w", fill=color,
                         font=font(11, True))
        if self.dot:
            self.create_oval(w - px(26), h / 2 - px(4), w - px(18), h / 2 + px(4), fill=self.dot,
                             outline="")


class RayColorApp:
    @property
    def HOTKEYS(self):
        return hotkeys.bindings(self.config["hotkeys"])

    def hotkey_text(self, name):
        return hotkeys.text(self.config["hotkeys"], name)

    @property
    def HOTKEY_HELP(self):
        k = self.config["hotkeys"]
        rows = [(f"Ctrl+Alt+{k['crosshair']}", "Toggle the crosshair"),
                (f"Ctrl+Alt+{k['reset']}", "Reset display colors"),
                (f"Ctrl+Alt+{k['native']}", "Back to native resolution"),
                (f"Ctrl+Alt+{k['profile']}", "Next profile"),
                (f"Ctrl+Alt+{k['bright_up']} / {k['bright_down']}", "Brightness up / down"),
                (f"Ctrl+Alt+{k['window']}", "Show or hide this window"),
                (f"Ctrl+Alt+{k['stretch']}", "Toggle screen stretch"),
                (f"Ctrl+Alt+{k['boost']}", "Toggle game boost")]
        return tuple(rows) + (("Ctrl+K", "Search commands (in this window)"),
                              ("F8", "Toggle the crosshair (in this window)"))

    def __init__(self, root, api, start_hidden=False):
        self.root, self.api = root, api
        backup_config(CONFIG_PATH, core.BACKUP_DIR)   # keep a copy of last session's settings
        loaded = read_json(CONFIG_PATH)
        self.unreadable_copy = keep_unreadable(CONFIG_PATH) if loaded is None else None
        self.config = merge_config(loaded)
        init_scale(root, self.config["ui"]["zoom"])
        init_fonts(root)
        set_accent(self.config["ui"]["accent"], self.config["ui"]["surface"])
        self.overlay = self.overlay_canvas = None
        self.crosshair_on = False
        self.resolution_changed = self.colors_changed = self.vibrance_changed = False
        self.confirm_window = None
        self.closed = False
        self.native_size = None
        self.save_job = self.color_job = self.confirm_job = self.vibrance_job = None
        self.events = queue.Queue()
        self.tray_ok = False
        self.listeners, self.log_entries = {}, []
        self.pages, self.current = {}, None
        self.status_level = "info"
        self.night_active, self.night_snapshot = False, None
        self.recovered = False
        self.test_window = None
        self.stretch = ScreenStretch(root, api, on_fail=self._stretch_failed,
                                     on_fallback=self._stretch_fell_back)
        self.rule_active = None
        self._image_cache = {}
        self.boost = GameBoost(BOOST_MARKER_PATH)
        self.boost_by_rule = False
        self.load_meter = LoadMeter()
        self.boost_recovered = self.boost.recover()   # undo a boost left on by a crash
        theme.LOGO["style"] = self.config["ui"]["icon"] if self.config["ui"]["icon"] in icons.STYLES else "Crosshair"

        self._apply_animation_pref()
        self._load_original_ramp()
        self._probe_vibrance()
        self.toast_box = Toast(root)
        self._last_toast = None
        self.osd = Osd(root, api, lambda: self.overlay_monitor()[1], self._osd_changed)
        self.palette = CommandPalette(self)
        self._build_shell()

        failed = api.start_hotkeys(self.HOTKEYS, self.events)
        root.bind("<Configure>", self._on_root_configure, add="+")
        root.bind("<F8>", lambda _e: self.toggle_crosshair())
        root.bind("<Control-k>", lambda _e: self.palette.toggle())
        for number, name in enumerate(PAGE_ORDER, 1):
            root.bind(f"<Control-Key-{number}>", lambda _e, n=name: self.go(n))
        root.protocol("WM_DELETE_WINDOW", self.close_window)
        root.bind_all("<MouseWheel>", self._wheel)
        atexit.register(self.cleanup)
        if failed:
            self.status("Hotkey already used by another app: " + ", ".join(failed), "warn")
        if self.unreadable_copy:
            self.status(f"Your settings file could not be read. A copy was kept as {self.unreadable_copy.name}.", "warn")
        if self.recovered:
            self.status("Restored display colors left over from the previous session.", "ok")
        if self.boost_recovered:
            self.status("Put your power plan and Game Mode back after an unexpected exit.", "ok")
        launch = self.config["ui"]["default_profile"]
        if launch and launch in self.profile_names():
            self.apply_profile(launch, quiet=True)
        elif self.config["color"]["apply_on_start"]:
            self.apply_colors()
            self.apply_vibrance()
        if self.config["crosshair"]["enabled"]:
            self.toggle_crosshair()
        self.tray_ok = api.create_tray(
            self.icon_file(), APP_NAME,
            lambda: self.events.put(10), lambda: self.events.put(11),
            [("Toggle crosshair", lambda: self.events.put(1)),
             ("Reset display colors", lambda: self.events.put(2)),
             ("Next profile", lambda: self.events.put(4)),
             ("Toggle screen stretch", lambda: self.events.put(8)),
             ("Toggle game boost", lambda: self.events.put(9))])
        self.log("Ray Color started.", "info")
        if not self.config["ui"]["welcomed"] and not start_hidden:
            root.after(700, self._welcome)
        self._poll_events()
        self._keep_overlay()
        self._second_tick()
        if start_hidden and self.tray_ok:
            root.withdraw()

    # ------------------------------------------------------------ events and notices
    def on(self, topic, callback):
        self.listeners.setdefault(topic, []).append(callback)

    def emit(self, topic, **kw):
        for callback in list(self.listeners.get(topic, [])):
            try:
                callback(**kw)
            except tk.TclError:
                pass  # a widget from a page that was rebuilt

    def log(self, message, level="info"):
        now = time.strftime("%H:%M:%S")
        if self.log_entries and self.log_entries[0][1] == message:
            self.log_entries[0] = (now, message, level)
        else:
            self.log_entries.insert(0, (now, message, level))
            del self.log_entries[60:]
        self.emit("log")

    def status(self, message, level="info", toast=False):
        self.status_label.configure(text=message)
        if toast:
            self._last_toast = (message, level)
        before = getattr(T, STATUS_LEVEL[self.status_level])
        after = getattr(T, STATUS_LEVEL[level])
        self.status_level = level
        dot, size = self.status_dot, px(12)

        def draw(t):
            dot.delete("all")
            c = size / 2
            if t < 1.0:
                grow = size / 2 * (0.4 + 0.6 * t)
                dot.create_oval(c - grow, c - grow, c + grow, c + grow, width=1,
                                outline=mix(after, T.SIDEBAR, t))
            r = size / 2 - 2.5
            dot.create_oval(c - r, c - r, c + r, c + r, fill=mix(before, after, t), outline="")

        animate(dot, "pulse", 450, draw)
        self.log(message, level)
        if toast or level in ("warn", "error"):
            self.toast_box.show(message, level)

    def toast(self, message, level="ok"):
        self._last_toast = (message, level)
        self.toast_box.show(message, level)

    # ------------------------------------------------------------ shell
    def _saved_geometry(self, default_w, default_h, screen_w, screen_h):
        """The window size and place from last time, if it still fits on a connected monitor."""
        match = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", self.config["ui"]["geometry"])
        if not match:
            return None
        w, h, x, y = (int(v) for v in match.groups())
        w, h = max(px(760), min(w, screen_w - 20)), max(px(520), min(h, screen_h - 50))
        corner = (x + 80, y + 40)       # the title area must be reachable on some monitor
        if not any(mx <= corner[0] < mx + mw and my <= corner[1] < my + mh
                   for mx, my, mw, mh, _p in self.api.monitors()):
            return f"{w}x{h}"
        return f"{w}x{h}+{x}+{y}"

    def _remember_geometry(self):
        try:
            if self.root.state() == "normal":
                self.config["ui"]["geometry"] = self.root.geometry()
        except tk.TclError:
            pass

    def _want_compact(self):
        width = self.root.winfo_width()
        return 1 < width < px(1080)

    def _check_compact(self):
        self._compact_job = None
        if self.closed:
            return
        want = self._want_compact()
        if want != self.compact:
            self._apply_compact(want)
        self._fit_nav()

    def _fit_nav(self):
        """On a short window (a 768 px laptop at 125% scaling, say) shrink the sidebar rows, and
        as a last resort hide the bottom cards, so every page stays reachable."""
        height = self.root.winfo_height()
        if height <= 1 or not self.nav:
            return
        count = len(self.nav)
        base = px(105) + px(44)                          # logo block and the status bar
        if self.compact:
            row = int((height - base) / count) - 4
        else:
            heads = px(80)
            with_bottom = int((height - base - heads - self.side_bottom.winfo_reqheight()) / count) - 4
            show = with_bottom >= px(34)
            if show != self._bottom_shown:
                self._bottom_shown = show
                if show:
                    self.side_bottom.pack(side="bottom", fill="x", padx=px(12), pady=(0, px(14)))
                else:
                    self.side_bottom.pack_forget()
            row = with_bottom if show else int((height - base - heads) / count) - 4
        row = max(px(34), min(px(50), row))
        for item in self.nav.values():
            if int(item.cget("height")) != row:
                item.configure(height=row)

    def _on_root_configure(self, event):
        if event.widget is not self.root:
            return
        if getattr(self, "_compact_job", None):
            self.root.after_cancel(self._compact_job)
        self._compact_job = self.root.after(120, self._check_compact)

    def _apply_compact(self, flag):
        """A narrow window gets an icon-only sidebar so the pages keep their room."""
        self.compact = flag
        self.side.configure(width=px(84) if flag else px(268))
        if flag:
            self.brand_words.pack_forget()
            self.side_bottom.pack_forget()
            self._bottom_shown = False
            for widget in self.nav_sections:
                widget.pack_forget()
        else:
            self.brand_words.pack(side="left", padx=px(12))
            self.side_bottom.pack(side="bottom", fill="x", padx=px(12), pady=(0, px(14)))
            self._bottom_shown = True
        if not flag:
            for widget, before in self.nav_sections_order:
                widget.pack(fill="x", padx=px(16), pady=(px(20), px(6)), before=before)
        for item in self.nav.values():
            item.compact = flag
            item.tip.text = f"{item.name}  ({item.shortcut})" if flag else ""
            item.redraw()
        self._fit_nav()

    def _build_shell(self):
        root = self.root
        self.compact = False
        self._bottom_shown = True
        root.title(APP_NAME)
        root.configure(bg=T.BG)
        self._apply_window_icon()
        if not getattr(self, "sized", False):
            screen_w, screen_h = self.api.screen_size()
            width, height = min(px(1280), screen_w - 40), min(px(840), screen_h - 90)
            root.geometry(self._saved_geometry(width, height, screen_w, screen_h)
                          or f"{width}x{height}")
            root.minsize(min(px(760), width), min(px(520), height))
            self.sized = True
        self.shell = shell = tk.Frame(root, bg=T.BG)
        shell.pack(fill="both", expand=True)

        side = self.side = tk.Frame(shell, bg=T.SIDEBAR, width=px(268))
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Frame(shell, bg=T.HAIR, width=1).pack(side="left", fill="y")
        brand = tk.Frame(side, bg=T.SIDEBAR)
        brand.pack(fill="x", padx=px(20), pady=(px(30), px(24)))
        logo = tk.Canvas(brand, width=px(48), height=px(48), bg=T.SIDEBAR, highlightthickness=0)
        logo.pack(side="left")
        draw_logo(logo, px(24), px(24), px(46))
        words = self.brand_words = tk.Frame(brand, bg=T.SIDEBAR)
        words.pack(side="left", padx=px(12))
        label(words, "Ray Color", 17, T.TEXT, True).pack(fill="x")
        label(words, "Display studio", 9, T.DIM).pack(fill="x")

        self.nav = {}
        nav_box = tk.Frame(side, bg=T.SIDEBAR)
        nav_box.pack(fill="x", padx=px(14))
        icons = {"Home": "home", "Crosshair": "crosshair", "Colors": "colors",
                 "Display": "display", "Games": "bolt", "Boost": "gauge", "Profiles": "profiles",
                 "Tools": "tools", "Settings": "settings"}
        sections = {"Crosshair": "CUSTOMIZE", "Tools": "SYSTEM"}
        self.nav_sections, self.nav_sections_order = [], []
        for number, name in enumerate(PAGE_ORDER, 1):
            heading = None
            if name in sections:
                heading = label(nav_box, sections[name], 8, T.DIM, True)
                heading.pack(fill="x", padx=px(16), pady=(px(20), px(6)))
                self.nav_sections.append(heading)
            item = NavItem(nav_box, name, icons[name], lambda n=name: self.go(n), f"Ctrl+{number}")
            item.pack(fill="x", pady=2)
            self.nav[name] = item
            if heading is not None:
                self.nav_sections_order.append((heading, item))

        bottom = self.side_bottom = tk.Frame(side, bg=T.SIDEBAR)
        bottom.pack(side="bottom", fill="x", padx=px(12), pady=(0, px(14)))
        label(bottom, f"v{APP_VERSION}  ·  Ctrl+K search", 8, T.DIM).pack(
            fill="x", padx=px(4), pady=(px(10), 0))
        Button(bottom, "Undo display changes", self.reset_all, kind="secondary", icon="reset",
               small=True).pack(fill="x", pady=(px(8), 0))
        quick = Card(bottom, pad=16, radius=22)
        quick.pack(fill="x")
        row = tk.Frame(quick.body, bg=T.SURFACE)
        row.pack(fill="x")
        texts = tk.Frame(row, bg=T.SURFACE)
        texts.pack(side="left", fill="x", expand=True)
        label(texts, "Crosshair", 10, T.TEXT, True).pack(fill="x")
        self.quick_state = label(texts, "Off", 9, T.MUTED)
        self.quick_state.pack(fill="x")
        self.cross_var = tk.BooleanVar(value=self.crosshair_on)
        self.quick_toggle = Toggle(row, "", self.cross_var, self.toggle_crosshair)
        self.quick_toggle.pack(side="right")

        main = tk.Frame(shell, bg=T.BG)
        main.pack(side="left", fill="both", expand=True)
        top = tk.Frame(main, bg=T.BG)
        top.pack(fill="x", padx=px(34), pady=(px(30), px(10)))
        titles = tk.Frame(top, bg=T.BG)
        self.title_label = label(titles, "", 32, T.TEXT, True)
        self.title_label.pack(fill="x")
        self.subtitle_label = note(titles, "", T.MUTED, 11)    # wraps instead of being cut off
        self.subtitle_label.pack(fill="x")
        quit_button = Button(top, "", self.quit_app, kind="ghost", icon="power", small=True,
                             tip="Quit and undo every change")
        quit_button.pack(side="right", padx=(px(4), 0))
        Button(top, "Search", self.palette.toggle, kind="secondary", icon="search",
               small=True).pack(side="right", padx=px(4))
        self.header_badge = Badge(top, "")
        self.header_badge.pack(side="right", padx=px(10))
        titles.pack(side="left", fill="x", expand=True)

        footer = tk.Frame(main, bg=T.SIDEBAR)
        footer.pack(side="bottom", fill="x")
        tk.Frame(footer, bg=T.HAIR, height=1).pack(fill="x")
        line = tk.Frame(footer, bg=T.SIDEBAR)
        line.pack(fill="x", padx=px(24), pady=px(9))
        self.status_dot = tk.Canvas(line, width=px(12), height=px(12), bg=T.SIDEBAR,
                                    highlightthickness=0)
        self.status_dot.pack(side="left", padx=(0, px(10)))
        for text, tip in ((self.hotkey_text("reset"), "reset colors"),
                          (self.hotkey_text("crosshair"), "crosshair")):
            tk.Label(line, text=tip, bg=T.SIDEBAR, fg=T.DIM, font=font(8)).pack(side="right",
                                                                                padx=(px(4), 0))
            kbd(line, text).pack(side="right", padx=(px(10), 0))
        self.status_label = label(line, "Ready.", 10, T.TEXT)
        self.status_label.pack(side="left", fill="x", expand=True)
        self.status("Ready.")

        self.holder = tk.Frame(main, bg=T.BG)
        self.holder.pack(fill="both", expand=True)
        self.pages, self.listeners = {}, {}
        self.current = None
        self.go(self._first_page(), animate=False)
        self._sync_cross_widgets()
        self._fade_in()

    def _first_page(self):
        return getattr(self, "restore_page", "Home")

    def rebuild(self, keep=None):
        """Recreate the whole interface (used when the accent color changes)."""
        keep = keep or self.current or "Home"
        self.restore_page = keep
        self.palette.close()
        self.toast_box.hide()
        self.shell.destroy()
        self._build_shell()

    def go(self, name, animate=True):
        page = self.pages.get(name)
        if page is None:
            page = self.pages[name] = make_page(name, self.app_ref(), self.holder)
            page.scroll.place(relwidth=1, relheight=1)
        old = self.pages.get(self.current)
        self.current = name
        page.scroll.tkraise()
        if animate and old is not None and old is not page and theme.ANIMATIONS:
            order = list(PAGE_ORDER)
            direction = 1 if order.index(name) > order.index(page_name(old, self.pages)) else -1
            offset = px(26) * direction

            def slide(t):
                page.scroll.place_configure(x=round(offset * (1 - t)))

            def settle():
                page.scroll.place_configure(x=0)

            animate_fn = theme.animate
            animate_fn(page.scroll, "slide", 240, slide, done=settle)
        page.scroll.to_top()
        page.refresh()
        self.title_label.configure(text=page.title)
        self.subtitle_label.configure(text=page.subtitle)
        for key, item in self.nav.items():
            item.set_active(key == name)

    def app_ref(self):
        return self

    def _sync_cross_widgets(self):
        on = self.crosshair_on
        self.cross_var.set(on)
        self.quick_state.configure(text=f"{'On' if on else 'Off'} · {self.hotkey_text('crosshair')}",
                                  fg=T.OK if on else T.MUTED)
        self.nav["Crosshair"].set_dot(T.OK if on else None)
        self._update_header_badge()

    def _update_header_badge(self):
        profile = self.config["ui"]["active_profile"]
        if profile and profile in self.profile_names():
            self.header_badge.set(f"Profile: {profile}", T.A2)
        else:
            self.header_badge.set("No profile", T.DIM)

    def _fade_in(self):
        try:
            self.root.attributes("-alpha", 0.0 if theme.ANIMATIONS else 1.0)
        except tk.TclError:
            return

        def step(t):
            self.root.attributes("-alpha", t)

        def finish():
            try:
                self.root.attributes("-alpha", 1.0)
            except tk.TclError:
                pass

        animate(self.root, "fade", 260, step, done=finish)
        self.root.after(900, finish)

    def _wheel(self, event):
        page = self.pages.get(self.current)
        if page is not None and str(event.widget).startswith(str(page.scroll)):
            page.scroll.scroll(event)

    def _apply_animation_pref(self):
        system = getattr(self.api, "animations_enabled", lambda: True)()
        set_animations(self.config["ui"]["animations"] and system)

    def set_animations(self, flag):
        self.config["ui"]["animations"] = flag
        self._apply_animation_pref()
        self.schedule_save()

    def set_accent(self, name):
        self.config["ui"]["accent"] = name
        set_accent(name)
        self._apply_window_icon()           # styles that follow the accent change color too
        self.api.set_tray_icon(self.icon_file())
        self.schedule_save()
        self.rebuild("Settings")

    def set_zoom(self, percent):
        self.config["ui"]["zoom"] = percent
        theme.set_zoom(percent)
        self.schedule_save()
        self.rebuild("Settings")

    def schedule_save(self):
        if self.save_job:
            self.root.after_cancel(self.save_job)
        self.save_job = self.root.after(500, self.save)

    def save(self):
        self.save_job = None
        if not write_json(CONFIG_PATH, self.config):
            self.status(f"Could not save settings to {CONFIG_PATH}", "warn")

    # ------------------------------------------------------------ commands (palette)
    def commands(self):
        items = []
        icons = {"Home": "home", "Crosshair": "crosshair", "Colors": "colors", "Display": "display",
                 "Games": "bolt", "Boost": "gauge", "Profiles": "profiles", "Tools": "tools",
                 "Settings": "settings"}
        for name in PAGE_ORDER:
            items.append((f"Go to {name}", "Page", icons[name], lambda n=name: self.go(n)))
        items += [
            ("Toggle crosshair", "Crosshair", "crosshair", self.toggle_crosshair),
            ("Randomize crosshair", "Crosshair", "dice", self.randomize_crosshair),
            ("Re-center crosshair", "Crosshair", "crosshair", self.recenter_crosshair),
            ("Locate crosshair", "Crosshair", "search", self.locate_crosshair),
            ("Reset display colors", "Colors", "reset", self.reset_colors),
            ("Undo display changes", "Panic", "reset", self.reset_all),
            ("Revert to native resolution", "Display", "display", self.revert_resolution),
            ("Toggle screen stretch", "Games", "bolt", self.toggle_stretch),
            ("Undo crosshair change", "Crosshair", "reset", self.undo_crosshair),
            ("Toggle game boost", "Boost", "gauge", self.toggle_boost),
            ("Reaction time test", "Tools", "bolt", lambda: self.open_trainer("reaction")),
            ("Click speed test", "Tools", "bolt", lambda: self.open_trainer("cps")),
            ("Pick a color from the screen", "Crosshair", "eye", self.pick_screen_color),
            ("Use an image as the crosshair", "Crosshair", "folder", self.choose_crosshair_image),
            ("Hide to tray", "Window", "power", self.hide_window),
            ("Quit and undo changes", "Window", "power", self.quit_app),
        ]
        for name in COLOR_PRESETS:
            items.append((f"Color preset: {name}", "Colors", "colors",
                          lambda n=name: self.use_preset(n)))
        for name in CROSS_PRESETS:
            items.append((f"Crosshair style: {name}", "Crosshair", "crosshair",
                          lambda n=name: self.use_cross_preset(n)))
        for name in self.profile_names():
            items.append((f"Apply profile: {name}", "Profiles", "profiles",
                          lambda n=name: self.apply_profile(n)))
        for name in PATTERNS:
            items.append((f"Test pattern: {name}", "Tools", "pattern",
                          lambda n=name: self.open_pattern(n)))
        return items

    # ------------------------------------------------------------ crosshair
    def toggle_crosshair(self):
        self.crosshair_on = not self.crosshair_on
        if self.crosshair_on:
            self._show_overlay()
            self._gate_hidden = False
            self._sync_crosshair_visibility()
        elif self.overlay is not None:
            self.overlay.withdraw()
        self.config["crosshair"]["enabled"] = self.crosshair_on
        self.schedule_save()
        self._sync_cross_widgets()
        self.emit("crosshair")
        on = self.crosshair_on
        if on or not self.status_label["text"].startswith("Windows would not"):
            self.status(f"Crosshair {'on' if on else 'off'}.", "ok" if on else "info",
                        toast=True)

    def _show_overlay(self):
        previous = self.api.foreground_window()
        self._ensure_overlay()
        self.draw_overlay()
        self.overlay.deiconify()
        self.overlay.update_idletasks()
        ok = self._style_overlay()
        self.stretch.refresh_exclusions(self._overlay_ids())
        self.api.focus_window(previous)
        if not ok:
            self.status("Windows would not make the crosshair click-through. See "
                        "'Crosshair not showing?' on the Crosshair page.", "warn")

    def _sync_crosshair_visibility(self):
        """'Only in my games': hide the crosshair unless a game from the rules is in front.
        crosshair_on keeps meaning 'the user wants it'; only the window is shown or hidden."""
        if not self.crosshair_on or self.overlay is None:
            return
        hidden = getattr(self, "_gate_hidden", False)
        if not self.config["automation"]["crosshair_only_in_games"]:
            want = True
        else:
            front = self.api.foreground_exe()
            if not front or front in self._own_exes():
                return  # unknown, or Ray Color itself: keep what is showing now
            want = any(r["exe"] == front for r in self.config["rules"])
        if want and hidden:
            self._gate_hidden = False
            self._show_overlay()
        elif not want and not hidden:
            self._gate_hidden = True
            self.overlay.withdraw()

    def set_osd(self, flag):
        self.config["ui"]["osd"] = bool(flag)
        self.schedule_save()
        if flag:
            self.osd.show("Shortcut notices are on")
        else:
            self.osd.hide()

    def set_crosshair_only_in_games(self, flag):
        self.config["automation"]["crosshair_only_in_games"] = bool(flag)
        self.schedule_save()
        self._sync_crosshair_visibility()
        self.emit("automation")

    def set_cross(self, key, value, quiet=True):
        self.config["crosshair"][key] = value
        self.config["ui"]["active_profile"] = ""
        self.draw_overlay()
        self.schedule_save()
        self.emit("crosshair", source=key)

    def add_recent_color(self, color):
        recent = self.config["ui"]["recent_colors"]
        color = color.upper()
        if color in recent:
            recent.remove(color)
        recent.insert(0, color)
        del recent[core.MAX_RECENT:]
        self.schedule_save()

    def use_cross_preset(self, name):
        self.remember_crosshair()
        self.config["crosshair"].update(CROSS_PRESETS[name])
        self.config["ui"]["active_profile"] = ""
        self.draw_overlay()
        self.schedule_save()
        self.emit("crosshair", animate=True)
        self.status(f"Crosshair style: {name}.", "ok")

    def remember_crosshair(self):
        """Keep the crosshair as it is, so a style, a random roll or a profile can be undone."""
        self._cross_undo = dict(self.config["crosshair"])

    def undo_crosshair(self):
        saved = getattr(self, "_cross_undo", None)
        if not saved:
            self.status("Nothing to undo yet.", "info")
            return
        current = dict(self.config["crosshair"])
        keep = {k: current[k] for k in ("enabled",)}
        self.config["crosshair"].update(saved)
        self.config["crosshair"].update(keep)
        self._cross_undo = current          # undo again to redo
        self.draw_overlay()
        self.schedule_save()
        self.emit("crosshair", animate=True)
        self.status("Crosshair change undone.", "ok", toast=True)

    def randomize_crosshair(self):
        self.remember_crosshair()
        cfg = self.config["crosshair"]
        shape = random.choice(SHAPES)
        cfg.update(shape=shape, size=random.randint(4, 16), thickness=random.randint(1, 4),
                   gap=random.randint(0, 8), dot=random.randint(1, 5),
                   color=random.choice([c for c, _ in core.SWATCHES]))
        self.draw_overlay()
        self.schedule_save()
        self.emit("crosshair", animate=True)
        self.status(f"Surprise: {shape}.", "ok")

    def recenter_crosshair(self):
        for key in ("offset_x", "offset_y"):
            self.config["crosshair"][key] = 0
        self.draw_overlay()
        self.schedule_save()
        self.emit("crosshair", animate=True)
        self.status("Crosshair re-centered.", "ok")

    def copy_text(self, text, message):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update_idletasks()
        self.status(message, "ok", toast=True)

    def copy_crosshair_code(self):
        profile = profile_from_config(self.config)
        profile["color"] = {k: self.config["color"][k] for k in core.PROFILE_COLOR_KEYS}
        self.copy_text(encode_profile("Shared crosshair", profile),
                       "Share code copied. Paste it into chat; friends import it on Profiles.")

    def _ensure_overlay(self):
        if self.overlay is None:
            self.overlay = tk.Toplevel(self.root)
            self.overlay.withdraw()
            self.overlay.overrideredirect(True)
            self.overlay.configure(bg=core.OVERLAY_KEY)
            self.overlay.attributes("-topmost", True)
            self.overlay_canvas = tk.Canvas(self.overlay, bg=core.OVERLAY_KEY,
                                            highlightthickness=0, bd=0)
            self.overlay_canvas.pack(fill="both", expand=True)
            self.overlay.update_idletasks()

    def overlay_monitor(self):
        monitors = self.api.monitors()
        index = min(self.config["crosshair"]["monitor"], len(monitors) - 1)
        return index, monitors[index]

    def crosshair_factor(self):
        """The total multiplier applied to the real overlay (scale slider x auto scale)."""
        return effective_scale(self.config["crosshair"], self.overlay_monitor()[1][3])

    def image_for(self, path, factor):
        """A cached, scaled PhotoImage for the custom crosshair, or None."""
        if core.image_problem(path):
            return None
        try:
            stamp = os.path.getmtime(path)
        except OSError:
            return None
        key = (path, stamp, round(factor, 3))
        if key not in self._image_cache:
            if len(self._image_cache) > 6:
                self._image_cache.clear()
            self._image_cache[key] = core.attach_image(
                {"image": path}, factor, self.root).get("_image")
        return self._image_cache[key]

    def effective_crosshair(self):
        factor = self.crosshair_factor()
        cfg = scale_crosshair(self.config["crosshair"], factor)
        image = self.image_for(cfg.get("image", ""), factor)
        if image is not None:
            cfg["_image"] = image
        return cfg

    def overlay_geometry(self):
        cfg = self.effective_crosshair()
        size = 2 * (cfg["size"] + cfg["gap"] + cfg["thickness"] + cfg["outline_width"] + 4)
        if cfg.get("_image") is not None:
            size = max(cfg["_image"].width(), cfg["_image"].height()) + 8
        left, top, width, height = self.overlay_monitor()[1][:4]
        return (size, left + width // 2 - size // 2 + cfg["offset_x"],
                top + height // 2 - size // 2 + cfg["offset_y"])

    def overlay_info(self):
        size, x, y = self.overlay_geometry()
        index, mon = self.overlay_monitor()
        return (f"Overlay window {size}\u00d7{size} px at ({x}, {y})  \u00b7  monitor {index + 1}, "
                f"{mon[2]}\u00d7{mon[3]}  \u00b7  Windows scale {self.api.dpi_percent()}%  \u00b7  "
                f"crosshair \u00d7{self.crosshair_factor():.2f}")

    def match_display_scale(self):
        percent = int(clamp(self.api.dpi_percent(), 25, 400))
        self.set_cross("scale", percent)
        self.emit("crosshair", animate=True)
        self.status(f"Crosshair scale set to {percent}% to match Windows display scaling.", "ok")

    def draw_overlay(self):
        if self.overlay is None:
            return
        size, x, y = self.overlay_geometry()
        self._last_geometry = (size, x, y, self.config["crosshair"]["scale"],
                               self.config["crosshair"]["image"])
        self.overlay_canvas.delete("all")
        core.draw_crosshair(self.overlay_canvas, size // 2, self.effective_crosshair())
        self.overlay.geometry(f"{size}x{size}+{x}+{y}")
        self._style_overlay()

    def _style_overlay(self):
        size, x, y = self.overlay_geometry()
        return self.api.make_overlay(self.overlay_canvas.winfo_id(), x, y, size, core.OVERLAY_KEY,
                                     self.config["crosshair"]["opacity"])

    def _keep_overlay(self):
        """Once a second: follow monitor changes, undo any resize Windows did to the overlay
        (mixed-DPI setups) and keep it on top. Cheap when nothing changed."""
        if self.crosshair_on and self.overlay is not None:
            size, x, y = self.overlay_geometry()
            wid = self.overlay_canvas.winfo_id()
            if (size, x, y, self.config["crosshair"]["scale"], self.config["crosshair"]["image"]) != getattr(self, "_last_geometry", None):
                self.draw_overlay()
            elif not self.api.overlay_matches(wid, x, y, size):
                self._style_overlay()
            else:
                self.api.keep_on_top(wid)
        if self.stretch.running:
            self._stretch_front()
        self.root.after(1000, self._keep_overlay)

    def locate_crosshair(self):
        size0, x0, y0 = self.overlay_geometry()
        size = px(240)
        window = tk.Toplevel(self.root)
        window.withdraw()
        window.overrideredirect(True)
        window.configure(bg=core.OVERLAY_KEY)
        window.attributes("-topmost", True)
        canvas = tk.Canvas(window, bg=core.OVERLAY_KEY, highlightthickness=0, bd=0)
        canvas.pack(fill="both", expand=True)
        mid, ring = size // 2, size // 2 - px(8)
        canvas.create_oval(mid - ring, mid - ring, mid + ring, mid + ring, outline="#000000",
                           width=px(10))
        canvas.create_oval(mid - ring, mid - ring, mid + ring, mid + ring, outline=T.A2,
                           width=px(6))
        x, y = x0 + size0 // 2 - mid, y0 + size0 // 2 - mid
        window.geometry(f"{size}x{size}+{x}+{y}")
        window.update_idletasks()
        self.api.make_overlay(canvas.winfo_id(), x, y, size, core.OVERLAY_KEY, 100)
        window.deiconify()
        self.api.make_overlay(canvas.winfo_id(), x, y, size, core.OVERLAY_KEY, 100)
        self.root.after(1600, window.destroy)
        self.status("Flashing a ring where the crosshair is. Nothing visible? Check the "
                    "monitor choice under Position.", "info")

    # ------------------------------------------------------------ profiles
    def profile_names(self):
        return list(self.config["profiles"]) + [n for n in BUILTIN_PROFILES
                                                if n not in self.config["profiles"]]

    def get_profile(self, name):
        return self.config["profiles"].get(name) or BUILTIN_PROFILES.get(name)

    def is_builtin(self, name):
        return name in BUILTIN_PROFILES and name not in self.config["profiles"]

    def save_profile(self, name):
        name = (name or "").strip()
        if not valid_profile_name(name):
            self.status("Give the profile a name (up to 32 characters).", "warn")
            return False
        if name not in self.config["profiles"] and len(self.config["profiles"]) >= core.MAX_PROFILES:
            self.status(f"You can keep up to {core.MAX_PROFILES} profiles.", "warn")
            return False
        self.config["profiles"][name] = profile_from_config(self.config)
        self.config["ui"]["active_profile"] = name
        self.schedule_save()
        self._update_header_badge()
        self.emit("profiles")
        self.status(f"Profile saved: {name}.", "ok", toast=True)
        return True

    def apply_profile(self, name, quiet=False):
        profile = self.get_profile(name)
        if not profile:
            return
        if not quiet:
            self.remember_crosshair()
        self.config["crosshair"].update(profile["crosshair"])
        self.config["color"].update(profile["color"])
        self.config["ui"]["active_profile"] = name
        self.draw_overlay()
        self.apply_colors()
        self.apply_vibrance()
        self.schedule_save()
        self._update_header_badge()
        self.emit("crosshair", animate=True)
        self.emit("color", animate=True)
        self.emit("profiles")
        if not quiet:
            self.status(f"Profile applied: {name}.", "ok", toast=True)

    def ask_delete_profile(self, name):
        Dialog(self.root, f"Delete \"{name}\"?", "This profile is removed from this PC. Copy its share "
               "code first if you may want it back.", [
                   ("Cancel", "secondary", None),
                   ("Delete", "danger", lambda: self.delete_profile(name))], icon="reset")

    def delete_profile(self, name):
        if name in self.config["profiles"]:
            del self.config["profiles"][name]
            if self.config["ui"]["active_profile"] == name:
                self.config["ui"]["active_profile"] = ""
            if self.config["ui"]["default_profile"] == name:
                self.config["ui"]["default_profile"] = ""
            self.schedule_save()
            self._update_header_badge()
            self.emit("profiles")
            self.status(f"Profile deleted: {name}.", "info", toast=True)

    def set_default_profile(self, name):
        current = self.config["ui"]["default_profile"]
        self.config["ui"]["default_profile"] = "" if current == name else name
        self.schedule_save()
        self.emit("profiles")
        self.status(f"{name} will be applied on launch." if not current == name
                    else "No profile will be applied on launch.", "ok")

    def cycle_profile(self):
        names = self.profile_names()
        if not names:
            return
        current = self.config["ui"]["active_profile"]
        index = (names.index(current) + 1) % len(names) if current in names else 0
        self.apply_profile(names[index])

    def copy_profile_code(self, name):
        profile = self.get_profile(name)
        if profile:
            self.copy_text(encode_profile(name, profile), f"Share code for {name} copied.")

    def import_code(self, text):
        decoded = decode_profile(text)
        if decoded is None:
            self.status("That is not a valid Ray Color share code.", "warn")
            return False
        name, profile = decoded
        base, number = name, 2
        while name in self.config["profiles"] or name in BUILTIN_PROFILES:
            name, number = f"{base} {number}", number + 1
        if len(self.config["profiles"]) >= core.MAX_PROFILES:
            self.status(f"You can keep up to {core.MAX_PROFILES} profiles.", "warn")
            return False
        self.config["profiles"][name] = profile
        self.schedule_save()
        self.emit("profiles")
        self.status(f"Imported profile: {name}.", "ok", toast=True)
        return True

    # ------------------------------------------------------------ settings data
    def export_settings(self):
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".json",
                                            initialfile="ray_color_settings.json",
                                            filetypes=[("JSON", "*.json")])
        if path and write_json(path, self.config):
            self.status("Settings exported.", "ok", toast=True)
        elif path:
            self.status("Could not write that file.", "warn")

    def import_settings(self):
        path = filedialog.askopenfilename(parent=self.root, filetypes=[("JSON", "*.json")])
        if not path:
            return
        data = read_json(path)
        if not isinstance(data, dict):
            self.status("That file is not a Ray Color settings file.", "warn")
            return
        enabled = self.config["crosshair"]["enabled"]
        old_keys = self.config["hotkeys"]
        backup_config(CONFIG_PATH, core.BACKUP_DIR)
        self.config = merge_config(data)
        self.config["crosshair"]["enabled"] = enabled
        self._rebind_hotkeys(old_keys)
        set_accent(self.config["ui"]["accent"], self.config["ui"]["surface"])
        self.save()
        self.apply_colors()
        self.apply_vibrance()
        self.draw_overlay()
        self.rebuild("Settings")
        self.status("Settings imported.", "ok", toast=True)

    def _rebind_hotkeys(self, old_keys):
        """After the config was replaced: register the new shortcuts, or keep the old ones."""
        if self.config["hotkeys"] == old_keys:
            return
        self.api.stop_hotkeys()
        if self.api.start_hotkeys(self.HOTKEYS, self.events):
            self.config["hotkeys"] = old_keys
            self.api.stop_hotkeys()
            self.api.start_hotkeys(self.HOTKEYS, self.events)

    def set_hotkey(self, name, key):
        """Rebind one shortcut. Returns an error text, or None when it worked."""
        old = dict(self.config["hotkeys"])
        if key not in hotkeys.KEYS:
            return "That key can't be used."
        clash = hotkeys.conflict(old, name, key)
        if clash:
            return f"Ctrl+Alt+{key} is already used for: {clash}."
        if old[name] == key:
            return None
        new = dict(old, **{name: key})
        self.api.stop_hotkeys()
        failed = self.api.start_hotkeys(hotkeys.bindings(new), self.events)
        if failed:   # another app owns it: put everything back
            self.api.stop_hotkeys()
            self.api.start_hotkeys(hotkeys.bindings(old), self.events)
            return f"Windows says another app already uses Ctrl+Alt+{key}."
        self.config["hotkeys"] = new
        self.save()
        self.root.after(30, lambda: self.rebuild("Settings"))   # not while the dropdown is closing
        self.status(f"Shortcut changed to Ctrl+Alt+{key}.", "ok", toast=True)
        return None

    def reset_hotkeys(self):
        self.api.stop_hotkeys()
        failed = self.api.start_hotkeys(hotkeys.bindings(hotkeys.defaults()), self.events)
        self.config["hotkeys"] = hotkeys.defaults()
        self.save()
        self.rebuild("Settings")
        if failed:
            self.status("Hotkey already used by another app: " + ", ".join(failed), "warn")
        else:
            self.status("Shortcuts are back to the defaults.", "ok", toast=True)

    def backup_list(self):
        return [(backup_label(p), p) for p in list_backups(core.BACKUP_DIR)]

    def restore_backup(self, path):
        data = read_json(path)
        if not isinstance(data, dict):
            self.status("That backup could not be read.", "warn")
            return
        self.save()
        backup_config(CONFIG_PATH, core.BACKUP_DIR)   # so restoring can be undone too
        enabled = self.config["crosshair"]["enabled"]
        old_keys = self.config["hotkeys"]
        self.config = merge_config(data)
        self.config["crosshair"]["enabled"] = enabled
        self._rebind_hotkeys(old_keys)
        set_accent(self.config["ui"]["accent"], self.config["ui"]["surface"])
        self.save()
        self.apply_colors()
        self.apply_vibrance()
        self.draw_overlay()
        self.rebuild("Settings")
        self.status("Settings restored from backup.", "ok", toast=True)

    def ask_reset_settings(self):
        Dialog(self.root, "Reset all settings?",
               "Crosshair, colors, profiles and preferences go back to their defaults. "
               "Your display is also reset.", [
                   ("Cancel", "secondary", None),
                   ("Reset settings", "danger", self.reset_settings)], icon="reset")

    def reset_settings(self):
        self.reset_all()
        enabled = self.crosshair_on
        old_keys = self.config["hotkeys"]
        backup_config(CONFIG_PATH, core.BACKUP_DIR)
        self.config = merge_config(None)
        self.config["crosshair"]["enabled"] = enabled
        self._rebind_hotkeys(old_keys)
        set_accent(self.config["ui"]["accent"], self.config["ui"]["surface"])
        self._apply_animation_pref()
        self.save()
        self.draw_overlay()
        self.rebuild("Settings")
        self.status("Settings are back to defaults.", "ok", toast=True)

    def set_autostart(self, flag):
        ok = core.set_autostart(flag)
        if not ok:
            self.status("Windows would not change the startup entry.", "warn")
        return ok

    def diagnostics(self):
        monitors = self.api.monitors()
        current, native = self.api.current_mode(), self.api.native_mode()
        scaling, _err = self.api.scaling.current()
        lines = [f"{APP_NAME} {APP_VERSION}", f"Python {sys.version.split()[0]}",
                 f"Display scale: {theme._SCALE:.2f}x",
                 f"Monitors: {', '.join(f'{m[2]}x{m[3]} at ({m[0]},{m[1]})' + (' main' if m[4] else '') for m in monitors)}",
                 f"Current mode: {current}", f"Native mode: {native}",
                 f"Scaling: {ScalingControl.NAMES.get(scaling, scaling)}",
                 f"Vibrance backend: {self.vibrance.backend}",
                 f"Gamma ramp available: {self.original_ramp is not None}",
                 f"Tray icon: {self.tray_ok}", f"Config: {CONFIG_PATH}"]
        return "\n".join(lines)

    # ------------------------------------------------------------ resolution
    def refresh_modes(self):
        current, native = self.api.current_mode(), self.api.native_mode()
        if native:
            self.native_size = (native[0], native[1])
        self.emit("display")
        return current, native

    def apply_resolution(self, width, height, hertz=0):
        if self.confirm_window is not None:
            return
        ok, message = self.api.set_mode(width, height, hertz)
        if not ok:
            self.status(message, "warn")
            return
        self.resolution_changed = True
        self._sync_marker()
        self.status(message, "ok")
        self.root.after(450, lambda: self._finish_apply(message))

    def _finish_apply(self, message):
        extra = ""
        stretch = self.config.get("_stretch_wanted")
        if stretch is not None:
            ok, scaling_message = self.api.scaling.apply(
                ScalingControl.STRETCHED if stretch else self.api.scaling.restore_target())
            if not ok:
                extra = " " + scaling_message
        self.refresh_modes()
        self.reapply_vibrance()
        if extra:
            self.status(message + extra, "warn")
        if self.config["resolution"]["confirm"]:
            self.ask_keep_display()

    def ask_keep_display(self):
        state = {"left": 10}
        window = self.confirm_window = Dialog(
            self.root, "Keep these display settings?", "", [
                ("Keep", "secondary", self.keep_resolution),
                ("Revert now", "primary", self.revert_resolution)], icon="display", topmost=True)
        window.bar = tk.Canvas(window.extra, height=px(6), bg=T.SURFACE, highlightthickness=0)
        window.bar.pack(fill="x", pady=(0, px(14)))
        window.bind("<Escape>", lambda _e: self.revert_resolution())
        window.update_idletasks()

        def draw_bar(fraction):
            if self.confirm_window is not window:
                return
            window.bar.delete("all")
            w = max(window.bar.winfo_width(), 10)
            rrect(window.bar, 0, 0, w, px(6), px(3), fill=T.RAISED, outline="")
            if fraction > 0.01:
                rrect(window.bar, 0, 0, w * fraction, px(6), px(3),
                      fill=mix(T.ERROR, T.A1, fraction), outline="")

        def countdown():
            if self.confirm_window is not window:
                return
            if state["left"] <= 0:
                self.revert_resolution()
                return
            window.message.configure(text=f"Your screen will go back to normal in "
                                          f"{state['left']} seconds unless you keep it.")
            if not theme.ANIMATIONS:
                draw_bar(state["left"] / 10)
            state["left"] -= 1
            self.confirm_job = self.root.after(1000, countdown)

        draw_bar(1.0)
        if theme.ANIMATIONS:
            animate(window.bar, "count", 10000, lambda t: draw_bar(1 - t), ease=theme.linear)
        countdown()
        window.attributes("-topmost", True)
        window.lift()

    def close_confirm(self):
        if self.confirm_job:
            self.root.after_cancel(self.confirm_job)
            self.confirm_job = None
        window, self.confirm_window = self.confirm_window, None
        if window is not None:
            try:
                window.destroy()
            except tk.TclError:
                pass

    def keep_resolution(self):
        self.close_confirm()
        self.status("Display settings kept until you revert or exit Ray Color.", "ok")

    def revert_resolution(self):
        self.close_confirm()
        if self.api.restore_mode():
            self.resolution_changed = False
            self.status("Native resolution restored.", "ok", toast=True)
        else:
            self.status("Could not restore automatically. Use Windows Settings > System > "
                        "Display.", "error")
        self.root.after(500, self._restore_scaling)
        self.root.after(700, self.refresh_modes)

    def toggle_scaling(self, want):
        self.config["_stretch_wanted"] = want
        target = ScalingControl.STRETCHED if want else self.api.scaling.restore_target()
        ok, message = self.api.scaling.apply(target)
        self._sync_marker()
        self.emit("display")
        if ok:
            self.status(("Stretched scaling on. " if want else "Stretched scaling off. ")
                        + f"{self.hotkey_text('native')} puts everything back.", "ok")
        else:
            self.status(message, "warn")

    def _restore_scaling(self):
        ok, message = self.api.scaling.put_back()
        if not ok:
            self.status(message, "warn")
        self.emit("display")
        self._sync_marker()

    def add_favorite_resolution(self, width, height):
        favorites = self.config["resolution"]["favorites"]
        item = [width, height]
        if item in favorites:
            favorites.remove(item)
            self.status(f"Removed {width}x{height} from favorites.", "info")
        else:
            favorites.insert(0, item)
            del favorites[core.MAX_FAVORITES:]
            self.status(f"Saved {width}x{height} to favorites.", "ok")
        self.schedule_save()
        self.emit("display")

    # ------------------------------------------------------------ colors
    def _load_original_ramp(self):
        saved = read_json(RECOVERY_PATH)
        self.recovered = False
        if valid_ramp(saved):
            self.original_ramp = saved
            if self.api.set_ramp(saved):
                self.recovered = True
                self._remove_recovery()
            else:
                self.colors_changed = True
        else:
            self.original_ramp = self.api.get_ramp()

    def _probe_vibrance(self):
        self.vibrance = self.api.vibrance
        self.vibrance.probe()
        saved = read_json(VIBRANCE_RECOVERY_PATH)
        if self.vibrance.backend == VibranceControl.NVIDIA and isinstance(saved, dict):
            level = saved.get("nvidia_level")
            if isinstance(level, int) and not isinstance(level, bool):
                percent = percent_from_level(level, *self.vibrance.level_range)
                ok, _message = self.vibrance.set_percent(percent, exact_level=level)
                if ok:
                    self.vibrance.original_level = level
                    self.vibrance.baseline = percent
                    self.recovered = True
        if self.vibrance.backend == VibranceControl.NVIDIA or saved is not None:
            self._remove_vibrance_recovery()
        cfg = self.config["color"]
        if not cfg["apply_on_start"]:
            cfg["vibrance"] = self.vibrance.baseline

    def current_preset(self):
        cfg = self.config["color"]
        for name, preset in COLOR_PRESETS.items():
            match = all(abs(cfg[key] - preset[key]) < 0.005 for key in COLOR_DEFAULTS)
            if match and self.vibrance.backend:
                wanted = self.vibrance.baseline if preset["vibrance"] is None else preset["vibrance"]
                match = cfg["vibrance"] == wanted
            if match:
                return name
        return None

    def set_color(self, key, value):
        self.config["color"][key] = value
        self.config["ui"]["active_profile"] = ""
        if self.color_job is None:
            self.color_job = self.root.after(30, self.apply_colors)
        self.schedule_save()
        self.emit("color", source=key)

    def set_apply_on_start(self, flag):
        self.config["color"]["apply_on_start"] = flag
        self.schedule_save()

    def use_preset(self, name):
        preset = COLOR_PRESETS[name]
        for key in COLOR_DEFAULTS:
            self.config["color"][key] = preset[key]
        if self.vibrance.backend:
            target = self.vibrance.baseline if preset["vibrance"] is None else preset["vibrance"]
            self.config["color"]["vibrance"] = target
            self.apply_vibrance()
        self.config["ui"]["active_profile"] = ""
        self.schedule_save()
        if name == "Default":
            self.restore_colors()
        else:
            self.apply_colors()
        self.emit("color", animate=True)
        self.status(f"Color preset: {name}.", "ok", toast=True)

    def adjust_brightness(self, delta):
        cfg = self.config["color"]
        low, high = core.COLOR_RANGES["brightness"][1:3]
        cfg["brightness"] = int(clamp(cfg["brightness"] + delta, low, high))
        self.apply_colors()
        self.schedule_save()
        self.emit("color", animate=False)
        self.toast(f"Brightness {cfg['brightness']:+d}", "info")

    def apply_colors(self):
        if self.color_job:
            self.root.after_cancel(self.color_job)
            self.color_job = None
        values = {key: self.config["color"][key] for key in COLOR_DEFAULTS}
        if values == COLOR_DEFAULTS:
            self.restore_colors()
            return
        if self.original_ramp is None:
            self.status("This display does not allow gamma adjustment (common with HDR or "
                        "remote desktop).", "warn")
            return
        if not self.colors_changed and not write_json(RECOVERY_PATH, self.original_ramp):
            self.status("Cannot write the recovery file, so colors were left unchanged.", "warn")
            return
        if self.api.set_ramp(build_ramp(self.original_ramp, **values)):
            self.colors_changed = True
            self.status("Display colors applied.", "ok")
        else:
            if not self.colors_changed:
                self._remove_recovery()
            self.status("Windows refused those values. Try settings closer to default.", "warn")

    def _remove_recovery(self):
        try:
            RECOVERY_PATH.unlink()
        except OSError:
            pass

    def _remove_vibrance_recovery(self):
        try:
            VIBRANCE_RECOVERY_PATH.unlink()
        except OSError:
            pass

    def restore_colors(self):
        if self.color_job:
            self.root.after_cancel(self.color_job)
            self.color_job = None
        if not self.colors_changed:
            self.status("Display colors are at their original values.", "ok")
            return True
        if self.api.set_ramp(self.original_ramp):
            self.colors_changed = False
            self._remove_recovery()
            self.status("Original display colors restored.", "ok")
            return True
        self.status("Could not restore colors. Restarting Windows will reset them.", "error")
        return False

    def reset_colors(self):
        for key, value in COLOR_DEFAULTS.items():
            self.config["color"][key] = value
        self.config["ui"]["active_profile"] = ""
        self.schedule_save()
        self.reset_vibrance(quiet=True)
        if self.colors_changed:
            self.restore_colors()
        elif self.api.set_ramp(self.original_ramp or linear_ramp()):
            self.status("Original display colors restored.", "ok")
        else:
            self.status("Windows did not accept the reset. Restarting Windows will reset "
                        "colors.", "error")
        self.night_active = False
        self.emit("color", animate=True)

    def set_vibrance(self, value):
        self.config["color"]["vibrance"] = value
        self.config["ui"]["active_profile"] = ""
        if self.vibrance_job is None:
            self.vibrance_job = self.root.after(30, self.apply_vibrance)
        self.schedule_save()
        self.emit("color", source="vibrance")

    def apply_vibrance(self):
        if self.vibrance_job:
            self.root.after_cancel(self.vibrance_job)
            self.vibrance_job = None
        if self.vibrance.backend is None:
            return
        percent = self.config["color"]["vibrance"]
        if percent == self.vibrance.baseline:
            if self.vibrance_changed and self.restore_vibrance():
                self.status(f"Digital vibrance back to {percent}%.", "ok")
            return
        if (self.vibrance.backend == VibranceControl.NVIDIA and not self.vibrance_changed
                and not write_json(VIBRANCE_RECOVERY_PATH,
                                   {"nvidia_level": self.vibrance.original_level})):
            self.status("Cannot write the recovery file, so vibrance was left unchanged.", "warn")
            return
        ok, message = self.vibrance.set_percent(percent)
        if ok:
            self.vibrance_changed = True
            self.status(message, "ok")
        else:
            self.status(message, "warn")

    def reapply_vibrance(self):
        if self.vibrance_changed and self.vibrance.backend == VibranceControl.WINDOWS:
            self.vibrance.set_percent(self.config["color"]["vibrance"])

    def restore_vibrance(self):
        if not self.vibrance_changed:
            return True
        ok, message = self.vibrance.restore()
        if ok:
            self.vibrance_changed = False
            self._remove_vibrance_recovery()
        else:
            self.status(message, "warn")
        return ok

    def reset_vibrance(self, quiet=False):
        if self.vibrance_job:
            self.root.after_cancel(self.vibrance_job)
            self.vibrance_job = None
        self.config["color"]["vibrance"] = self.vibrance.baseline
        self.schedule_save()
        if self.vibrance.backend is None:
            if not quiet:
                self.status(self.vibrance.notice, "warn")
            return
        if self.restore_vibrance() and not quiet:
            self.status(f"Digital vibrance back to {self.vibrance.baseline}%.", "ok")
        self.emit("color", animate=True)

    def reset_all(self):
        self.reset_colors()
        if self.stretch.running:
            self.toggle_stretch(False)
        if self.resolution_changed or self.api.scaling.changed:
            self.revert_resolution()
        if self.boost.active:
            self.toggle_boost(False, quiet=True)
        self.status("Colors, stretch, resolution and boost are back to normal.", "ok", toast=True)

    # ------------------------------------------------------------ custom crosshair image
    def choose_crosshair_image(self):
        path = filedialog.askopenfilename(
            parent=self.root, title="Choose a crosshair image",
            filetypes=[("PNG or GIF image", "*.png *.gif")])
        if path:
            self.set_crosshair_image(path)

    def set_crosshair_image(self, path):
        problem = core.image_problem(path)
        if problem:
            self.status(problem, "warn", toast=True)
            return False
        factor = self.crosshair_factor()
        if core.attach_image({"image": path}, 1.0, self.root).get("_image") is None:
            self.status(f"Could not use that image. PNG or GIF up to {core.MAX_IMAGE_SIDE} px.",
                        "warn", toast=True)
            return False
        self.set_cross("image", path)
        self.status(f"Using your image as the crosshair (scale {factor:.2f}\u00d7).", "ok", toast=True)
        return True

    def clear_crosshair_image(self):
        if self.config["crosshair"]["image"]:
            self.set_cross("image", "")
            self.status("Back to the built-in crosshair shapes.", "info", toast=True)

    # ------------------------------------------------------------ screen eyedropper
    def pick_screen_color(self, on_pick=None):
        """Let the user click any pixel on screen; by default it becomes the crosshair color."""
        if getattr(self, "dropper", None) is not None:
            return
        hidden = self.root.state() == "normal"

        def done(color):
            self.dropper = None
            if hidden:
                self.root.deiconify()
            if color:
                (on_pick or self._eyedrop_to_crosshair)(color)
            else:
                self.status("Color picking cancelled.", "info")

        if hidden:
            self.root.withdraw()
        self.dropper = EyeDropper(self.root, self.api, done, self.api.monitors())

    def _eyedrop_to_crosshair(self, color):
        self.set_cross("color", color)
        self.add_recent_color(color)
        self.emit("crosshair", animate=True)
        self.status(f"Crosshair color set to {color}.", "ok", toast=True)

    # ------------------------------------------------------------ screen stretch
    def stretch_rect(self):
        left, top, width, height = self.overlay_monitor()[1][:4]
        return left, top, width, height

    def _overlay_ids(self):
        """Windows that must stay sharp: the crosshair and this app. They are left out of the
        stretched picture and kept above it, so the controls here stay where they look."""
        ids = [self.root.winfo_id()]
        if self.overlay is not None:
            ids.append(self.overlay_canvas.winfo_id())
        if getattr(self, "osd", None) is not None and self.osd.canvas is not None:
            ids.append(self.osd.canvas.winfo_id())
        return ids

    def _stretch_front(self):
        """Stack order while stretching: stretch picture, then this app, then the crosshair."""
        self.stretch.raise_host()
        self.api.keep_on_top(self.root.winfo_id())
        if self.crosshair_on and self.overlay is not None:
            self.api.keep_on_top(self.overlay_canvas.winfo_id())

    def _stretch_failed(self, message):
        self.config["stretch"]["enabled"] = False
        self.api.drop_topmost(self.root.winfo_id())
        self.status(f"Screen stretch stopped: {message}", "warn", toast=True)
        self.emit("stretch")

    def _stretch_fell_back(self, message):
        """The self-check saw a black picture and moved to compatibility mode on its own."""
        self.config["stretch"]["compat"] = True
        self.schedule_save()
        self._stretch_front()
        self.log(message, "warn")
        self.status(message, "warn", toast=True)
        self.emit("stretch")

    def set_stretch_compat(self, flag):
        self.config["stretch"]["compat"] = bool(flag)
        self.schedule_save()
        if self.stretch.running:
            self.toggle_stretch(False)
            self.toggle_stretch(True)
        self.emit("stretch")

    def toggle_stretch(self, force=None):
        want = (not self.stretch.running) if force is None else force
        if want:
            cfg = self.config["stretch"]
            if not self.stretch.start(self.stretch_rect(), cfg["x"], cfg["y"], self._overlay_ids(),
                                      compat=cfg["compat"]):
                cfg["enabled"] = False
                self.status(self.stretch.error or "Screen stretch could not start.", "warn", toast=True)
            else:
                cfg["enabled"] = True
                self._stretch_front()
                self.status(f"Screen stretch on: {cfg['x']}% wide, {cfg['y']}% tall.", "ok", toast=True)
        else:
            self.stretch.stop()
            self.api.drop_topmost(self.root.winfo_id())
            self.config["stretch"]["enabled"] = False
            if force is None:
                self.status("Screen stretch off.", "info", toast=True)
        self.schedule_save()
        self.emit("stretch")

    def set_stretch(self, key, value):
        cfg = self.config["stretch"]
        cfg[key] = int(clamp(value, *core.STRETCH_RANGE))
        if self.stretch.running:
            self.stretch.set_factor(cfg["x"], cfg["y"])
        self.schedule_save()
        self.emit("stretch", source=key)

    def use_stretch_preset(self, name):
        x, y = core.STRETCH_PRESETS[name]
        cfg = self.config["stretch"]
        cfg["x"], cfg["y"] = x, y
        if name == "Off":
            self.toggle_stretch(False)
            self.status("Screen stretch off.", "info", toast=True)
        else:
            if self.stretch.running:
                self.stretch.set_factor(x, y)
            else:
                self.toggle_stretch(True)
        self.schedule_save()
        self.emit("stretch", animate=True)

    # ------------------------------------------------------------ game rules
    def add_rule(self, exe, profile, stretch, boost=False):
        rule = core.clean_rule({"exe": exe, "profile": profile, "stretch": stretch, "boost": boost})
        if rule is None:
            self.status("Enter the program name like cs2.exe (letters, numbers and .exe).", "warn", toast=True)
            return False
        rules = self.config["rules"]
        rules[:] = [r for r in rules if r["exe"] != rule["exe"]]
        if len(rules) >= core.MAX_RULES:
            self.status(f"You can keep up to {core.MAX_RULES} game rules.", "warn", toast=True)
            return False
        rules.append(rule)
        self.schedule_save()
        self.emit("rules")
        self.status(f"Rule saved for {rule['exe']}.", "ok", toast=True)
        return True

    def delete_rule(self, exe):
        self.config["rules"][:] = [r for r in self.config["rules"] if r["exe"] != exe]
        if self.rule_active and self.rule_active["exe"] == exe:
            self._rule_end()
        self.schedule_save()
        self.emit("rules")

    def detect_game(self, done, seconds=5):
        """After a few seconds, report which program is in front (switch to the game first)."""
        def grab():
            done(self.api.foreground_exe())
            self.show_window()
        self.hide_window()
        self.root.after(seconds * 1000, grab)

    # ------------------------------------------------------------ appearance: icon and background
    def icon_file(self):
        """Path of the .ico for the current icon choice (drawn the first time it is used)."""
        ui = self.config["ui"]
        try:
            if ui["icon"] == "Custom" and not icons.custom_problem(ui["icon_path"]):
                return str(icons.custom_ico(ICON_DIR, ui["icon_path"]))
            name = ui["icon"] if ui["icon"] in icons.STYLES else "Crosshair"
            return str(icons.ensure_icon(ICON_DIR, name, (T.A1, T.A2)))
        except OSError:
            return str(resource_path("ray_color.ico"))

    def _apply_window_icon(self):
        try:
            self.root.iconbitmap(default=self.icon_file())
        except tk.TclError:
            try:
                self.root.iconbitmap(default=str(resource_path("ray_color.ico")))
            except tk.TclError:
                pass

    def set_icon_style(self, name):
        if name not in icons.STYLES:
            return
        ui = self.config["ui"]
        ui["icon"], ui["icon_path"] = name, ""
        theme.LOGO["style"] = name
        self._icon_changed()
        self.status(f"App icon: {name}.", "ok", toast=True)

    def choose_custom_icon(self):
        path = filedialog.askopenfilename(
            parent=self.root, title="Choose an app icon",
            filetypes=[("Icon or PNG image", "*.ico *.png")])
        if not path:
            return
        problem = icons.custom_problem(path)
        if problem:
            self.status(problem, "warn", toast=True)
            return
        ui = self.config["ui"]
        ui["icon"], ui["icon_path"] = "Custom", path
        self._icon_changed()
        self.status("Custom app icon set.", "ok", toast=True)

    def _icon_changed(self):
        self._apply_window_icon()
        if not self.api.set_tray_icon(self.icon_file()):
            self.log("Could not update the tray icon; it will change at the next start.", "warn")
        self.schedule_save()
        self.rebuild("Settings")

    def set_surface(self, name):
        if name not in core.SURFACE_NAMES:
            return
        self.config["ui"]["surface"] = name
        set_accent(self.config["ui"]["accent"], name)
        self.schedule_save()
        self.rebuild("Settings")

    # ------------------------------------------------------------ game boost
    def boost_options(self):
        cfg = self.config["boost"]
        return {key: cfg[key] for key in ("power_plan", "game_mode", "priority")}

    def toggle_boost(self, want=None, quiet=False):
        """Turn the game boost on or off. Safe to call with the current state."""
        want = (not self.boost.active) if want is None else bool(want)
        if want:
            if any(self.boost_options().values()) is False:
                self.status("Pick at least one boost option first.", "warn", toast=True)
                self.emit("boost")
                return
            self.boost.start(self.boost_options())
            self.config["boost"]["enabled"] = self.boost.active
            if not quiet:
                if self.boost.problems:
                    self.status(" ".join(self.boost.problems), "warn", toast=True)
                else:
                    self.status("Game boost on. Everything is undone when you turn it off or quit.",
                                "ok", toast=True)
        else:
            self.boost_by_rule = False
            self.boost.stop()
            self.config["boost"]["enabled"] = False
            if not quiet:
                self.status("Game boost off. Your settings are back as they were.", "ok", toast=True)
        self.schedule_save()
        self.emit("boost")

    def set_boost_option(self, key, value):
        self.config["boost"][key] = bool(value)
        self.schedule_save()
        if self.boost.active:                       # re-apply with the new choice
            self.boost.start(self.boost_options())
        self.emit("boost")

    def _boost_tick(self):
        """Raise the priority of a game from your rules while it is in front (opt-in)."""
        if not (self.boost.active and self.config["boost"]["priority"]):
            return
        front = self.api.foreground_exe()
        if front and any(rule["exe"] == front for rule in self.config["rules"]):
            if self.boost.raise_priority(self.api.foreground_pid(), front):
                self.log(f"Raised priority for {front}.", "info")
                self.emit("boost")

    # ------------------------------------------------------------ trainers and playtime
    def open_trainer(self, kind):
        window = getattr(self, "trainer_window", None)
        try:
            if window is not None and window.winfo_exists():
                window.destroy()
        except tk.TclError:
            pass
        self.trainer_window = TrainerWindow(self, kind)

    def _playtime_tick(self):
        """Every 2 seconds: count time for a game from your rules while it is in front."""
        front = self.api.foreground_exe()
        allowed = {rule["exe"] for rule in self.config["rules"]}
        if front and add_playtime(self.config["playtime"], front, 2, allowed):
            if self._ticks % 60 == 0:          # save and refresh about once a minute
                self.schedule_save()
                self.emit("playtime")

    def reset_playtime(self):
        self.config["playtime"].clear()
        self.schedule_save()
        self.emit("playtime")

    def close_background_app(self, exe):
        ok, message = close_app(exe)
        self.status(message, "ok" if ok else "warn", toast=True)
        return ok

    def _own_exes(self):
        name = os.path.basename(sys.executable).lower()
        return {name, "python.exe", "pythonw.exe", "ray color.exe", "raycolor.exe", "ray_color.exe"}

    def _check_rules(self):
        self._sync_crosshair_visibility()
        if not self.config["automation"]["rules_enabled"] or not self.config["rules"]:
            if self.rule_active:
                self._rule_end()
            return
        front = self.api.foreground_exe()
        if not front or front in self._own_exes():
            return  # unknown, or the user is looking at Ray Color itself: keep the current state
        match = next((r for r in self.config["rules"] if r["exe"] == front), None)
        if match and (not self.rule_active or self.rule_active["exe"] != front):
            if self.rule_active:
                self._rule_end(quiet=True)
            self._rule_start(match)
        elif not match and self.rule_active:
            self._rule_end()

    def _rule_start(self, rule):
        self.rule_active = {
            "exe": rule["exe"], "profile": self.config["ui"]["active_profile"],
            "crosshair": dict(self.config["crosshair"]), "color": dict(self.config["color"]),
            "stretch_was": self.stretch.running}
        if rule["profile"] and self.get_profile(rule["profile"]):
            self.apply_profile(rule["profile"], quiet=True)
        if rule["stretch"] and not self.stretch.running:
            self.toggle_stretch(True)
        elif not rule["stretch"] and self.stretch.running:
            self.rule_active["stretch_was"] = True
        if rule.get("boost") and not self.boost.active:
            self.boost_by_rule = True
            self.toggle_boost(True, quiet=True)
        self.log(f"Game rule on: {rule['exe']}", "ok")
        self.toast(f"Game profile on: {rule['exe']}")
        self.emit("rules")

    def _rule_end(self, quiet=False):
        saved, self.rule_active = self.rule_active, None
        if not saved:
            return
        # keep whatever the user changed on purpose in the game; only undo the rule's own effects
        self.config["crosshair"].update({k: v for k, v in saved["crosshair"].items()
                                         if k != "enabled"})
        self.config["color"].update(saved["color"])
        self.config["ui"]["active_profile"] = saved["profile"]
        self.draw_overlay()
        self.apply_colors()
        self.apply_vibrance()
        if self.stretch.running and not saved["stretch_was"]:
            self.toggle_stretch(False)
        if self.boost_by_rule:
            self.boost_by_rule = False
            self.toggle_boost(False, quiet=True)
        self._update_header_badge()
        self.emit("crosshair", animate=True)
        self.emit("color", animate=True)
        self.emit("profiles")
        self.log(f"Game rule off: {saved['exe']}", "info")
        if not quiet:
            self.toast("Back to your normal setup.")
        self.emit("rules")

    # ------------------------------------------------------------ automation
    def set_auto(self, key, value):
        self.config["automation"][key] = value
        self.schedule_save()
        self._check_night(force=True)
        self.emit("auto")

    def _check_night(self, force=False):
        auto = self.config["automation"]
        now = time.localtime()
        minute = now.tm_hour * 60 + now.tm_min
        inside = auto["night_enabled"] and in_window(minute, parse_clock(auto["night_start"]),
                                                     parse_clock(auto["night_end"]))
        if inside and not self.night_active:
            self.night_snapshot = dict(self.config["color"])
            self.night_active = True
            self.use_preset(auto["night_preset"])
            self.status(f"Night schedule on ({auto['night_preset']}).", "ok", toast=True)
        elif not inside and self.night_active:
            snapshot, self.night_snapshot = self.night_snapshot, None
            self.night_active = False
            if snapshot:
                self.config["color"].update(snapshot)
                self.apply_colors()
                self.apply_vibrance()
                self.emit("color", animate=True)
            self.status("Night schedule off. Your colors are back.", "ok", toast=True)
        self.emit("auto")

    def _second_tick(self):
        if self.closed:
            return
        self._ticks = getattr(self, "_ticks", 0) + 1
        if self._ticks % 2 == 0:
            self._check_rules()
        self._boost_tick()
        if self._ticks % 2 == 0:
            self._playtime_tick()
        if self._ticks % 20 == 1:
            self._check_night()
        self.root.after(1000, self._second_tick)

    def open_pattern(self, name):
        if self.test_window is not None:
            try:
                self.test_window.destroy()
            except tk.TclError:
                pass
        self.test_window = TestPattern(self.root, self.api, name)

    # ------------------------------------------------------------ lifecycle
    def _osd_changed(self, _window_id):
        self.stretch.refresh_exclusions(self._overlay_ids())
        if self.stretch.running:
            self._stretch_front()

    def _window_in_use(self):
        """True while the person is looking at this window, where toasts already tell them."""
        try:
            return self.root.state() == "normal" and self.root.focus_displayof() is not None
        except tk.TclError:
            return False

    def _poll_events(self):
        actions = {1: self.toggle_crosshair, 2: self.reset_colors, 3: self.revert_resolution,
                   4: self.cycle_profile, 5: lambda: self.adjust_brightness(2),
                   6: lambda: self.adjust_brightness(-2), 7: self.toggle_window,
                   8: self.toggle_stretch, 9: self.toggle_boost,
                   10: self.show_window, 11: self.quit_app}
        while True:
            try:
                ident = self.events.get_nowait()
            except queue.Empty:
                break
            self._last_toast = None
            actions[ident]()
            if (ident < 10 and self._last_toast and self.config["ui"]["osd"]
                    and not self._window_in_use()):
                self.osd.show(*self._last_toast)
        self.root.after(50, self._poll_events)

    def cleanup(self):
        if self.closed:
            return
        self.closed = True
        if self.colors_changed and self.api.set_ramp(self.original_ramp):
            self.colors_changed = False
            self._remove_recovery()
        self.stretch.stop()
        self.boost.stop()
        self.restore_vibrance()
        self.vibrance.close()
        if self.resolution_changed and self.api.restore_mode():
            self.resolution_changed = False
        self.api.scaling.put_back()
        self._sync_marker()
        self.api.stop_hotkeys()

    def _sync_marker(self):
        if self.resolution_changed or self.api.scaling.changed:
            write_json(DISPLAY_MARKER_PATH, {"mode": self.resolution_changed,
                                             "scaling": self.api.scaling.original})
        else:
            try:
                DISPLAY_MARKER_PATH.unlink()
            except OSError:
                pass

    def close_window(self):
        """The X button: hide to tray (or quit, if the user chose that)."""
        if self.config["ui"]["close_to_tray"]:
            self.hide_window()
        else:
            self.quit_app()

    def _welcome(self):
        self.config["ui"]["welcomed"] = True
        self.schedule_save()
        k = self.config["hotkeys"]
        Dialog(self.root, "Welcome to Ray Color",
               "Everything here is temporary and safe to try. Nothing is changed on your PC for good, "
               "and \"Undo display changes\" in the sidebar puts it all back.\n\n"
               f"\u2022 Crosshair: design it, then {hotkeys.text(k, 'crosshair')} shows it over your game "
               "(windowed or borderless).\n"
               "\u2022 Colors: pick a preset or tune gamma and vibrance.\n"
               "\u2022 Games: add your game once and it switches setups by itself.\n"
               "\u2022 Closing the window keeps it running in the tray.\n\n"
               "Press Ctrl+K any time to search every action.",
               [("Got it", "primary", None), ("Show games page", "secondary", lambda: self.go("Games"))],
               icon="info", width=520)

    def hide_window(self):
        self._remember_geometry()
        self.save()
        if self.tray_ok:
            self.root.withdraw()
        else:
            self.root.iconify()
        self.status("Running in the background. Use the tray icon or "
                    f"{self.hotkey_text('window')} to reopen.")

    def toggle_window(self):
        if self.root.state() in ("withdrawn", "iconic"):
            self.show_window()
        else:
            self.hide_window()

    def show_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self._fade_in()

    def quit_app(self):
        try:
            self._remember_geometry()
            self.save()
        finally:
            self.cleanup()
            self.api.remove_tray()
            self.root.destroy()

    close = quit_app


def page_name(page, pages):
    return next((k for k, v in pages.items() if v is page), "Home")


def main(argv=None):
    from tkinter import messagebox
    argv = list(sys.argv[1:] if argv is None else argv)
    if sys.platform != "win32":
        print(f"{APP_NAME} runs on Windows only.")
        return 1
    if len(argv) == 2 and argv[0] == "--watchdog" and argv[1].isdigit():
        return core.run_watchdog(int(argv[1]))
    core.WinAPI.enable_dpi_awareness()
    core.WinAPI.set_app_id(core.APP_ID)
    api = core.WinAPI()
    root = tk.Tk()
    if not api.single_instance():
        root.withdraw()
        messagebox.showinfo(APP_NAME, "Ray Color is already running. Look for its icon in the "
                                      "taskbar or the hidden-icons tray, then choose Show.")
        root.destroy()
        return 0
    hidden = "--minimized" in argv or core.merge_config(core.read_json(CONFIG_PATH))["ui"]["start_minimized"]
    app = RayColorApp(root, api, start_hidden=hidden and "--minimized" in argv or hidden)
    core.start_watchdog()
    try:
        root.mainloop()
    finally:
        app.cleanup()
    return 0
