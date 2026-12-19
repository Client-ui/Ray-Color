"""The pages of the Ray Color window."""

import os
import random
import sys
import time
import tkinter as tk

from . import core, hotkeys, icons, sensitivity, stats, theme
from .core import (COLOR_DEFAULTS, COLOR_PRESETS, COLOR_RANGES, CROSS_PRESETS, CROSS_RANGES,
                   CROSS_ADVANCED, DEFAULT_CONFIG, SHAPES, SWATCHES, RES_PRESETS, ScalingControl,
                   VibranceControl, aspect_text, build_ramp, clamp, clock_text, draw_crosshair,
                   linear_ramp, parse_clock, percent_to_saturation, saturation_matrix,
                   profile_summary, stretch_text)
from .overlays import PATTERNS
from .theme import (T, animate, draw_icon, draw_logo, font, gradient_h, gradient_v, mix, mono,
                    px, rrect, text_width)
from .boost import heavy_apps
from .widgets import (Badge, Button, Card, ColorPicker, Field, Meter, ScrollFrame, Segmented, Select,
                      Slider, Tile, Toggle, crosshair_painter, divider, kbd, label, note,
                      scaled_crosshair, crosshair_extent)

PAGE_ORDER = ("Home", "Crosshair", "Colors", "Display", "Games", "Boost", "Profiles", "Tools",
              "Settings")


def make_page(name, app, parent):
    return {"Home": HomePage, "Crosshair": CrosshairPage, "Colors": ColorsPage,
            "Display": DisplayPage, "Games": GamesPage, "Boost": BoostPage, "Profiles": ProfilesPage, "Tools": ToolsPage,
            "Settings": SettingsPage}[name](app, parent)


def row_frame(parent, **pack):
    frame = tk.Frame(parent, bg=parent["bg"])
    if pack is not None:
        frame.pack(**({"fill": "x"} | pack))
    return frame


def grid_of(parent, widgets, columns, gap=6):
    for index, widget in enumerate(widgets):
        widget.grid(row=index // columns, column=index % columns, sticky="ew",
                    padx=px(gap / 2), pady=px(gap / 2))
    for column in range(columns):
        parent.columnconfigure(column, weight=1, uniform="g" + str(id(parent)))


def draw_tagged(canvas, tag, painter):
    canvas.delete(tag)
    before = set(canvas.find_all())
    painter()
    for item in set(canvas.find_all()) - before:
        canvas.addtag_withtag(tag, item)


class Page:
    title, subtitle = "", ""

    def __init__(self, app, parent):
        self.app = app
        self.scroll = ScrollFrame(parent)
        body = self.scroll.body
        pad = px(34)
        self.top = tk.Frame(body, bg=T.BG)
        self.top.pack(fill="x", padx=pad)
        self.cols = tk.Frame(body, bg=T.BG)
        self.cols.pack(fill="x", padx=pad)
        self.col = [tk.Frame(self.cols, bg=T.BG), tk.Frame(self.cols, bg=T.BG)]
        tk.Frame(body, bg=T.BG, height=px(28)).pack()
        self.items, self.mode = [], None
        self.scroll.resize_callbacks.append(self._width)
        self.build()
        self.relayout(2)

    def card(self, title=None, subtitle=None, col=0, **kw):
        card = Card(self.scroll.body, title, subtitle, **kw)
        self.items.append((card, col))
        return card

    def _width(self, width):
        mode = 2 if width >= px(860) else 1
        if mode != self.mode:
            self.relayout(mode)

    def relayout(self, mode):
        self.mode = mode
        gap = px(22)
        for card, _col in self.items:
            card.pack_forget()
        for frame in self.col:
            frame.grid_forget()
        self.cols.columnconfigure(0, weight=1, uniform="cols")
        self.cols.columnconfigure(1, weight=1 if mode == 2 else 0, uniform="cols" if mode == 2 else "")
        if mode == 2:
            self.col[0].grid(row=0, column=0, sticky="new", padx=(0, gap // 2))
            self.col[1].grid(row=0, column=1, sticky="new", padx=(gap // 2, 0))
        else:
            self.col[0].grid(row=0, column=0, sticky="new")
        for card, col in self.items:
            if col < 0:
                card.pack(in_=self.top, fill="x", pady=(0, gap))
            elif mode == 2:
                card.pack(in_=self.col[col], fill="x", pady=(0, gap))
            else:
                card.pack(in_=self.col[0], fill="x", pady=(0, gap))
        if mode == 1:  # keep declared order: left column first, then the right one
            ordered = [c for c, k in self.items if k == 0] + [c for c, k in self.items if k == 1]
            for card in ordered:
                card.pack_forget()
                card.pack(in_=self.col[0], fill="x", pady=(0, gap))

    def build(self):
        raise NotImplementedError

    def refresh(self):
        pass


# ================================================================ Home

class HomePage(Page):

    def build(self):
        app = self.app
        hs = mix(T.SURFACE, T.A1, 0.16)
        hero = self.card(col=-1, pad=32, radius=30, accent=True, surface=hs)
        row = tk.Frame(hero.body, bg=hs)
        row.pack(fill="x")
        art = tk.Canvas(row, width=px(150), height=px(150), bg=hs, highlightthickness=0)
        art.pack(side="right", padx=(px(20), 0))
        for i, radius in enumerate((72, 54, 36)):
            art.create_oval(px(75 - radius), px(75 - radius), px(75 + radius), px(75 + radius),
                            outline=mix(hs, T.A2, 0.18 + 0.14 * i), width=1)
        draw_logo(art, px(75), px(75), px(84))
        words = tk.Frame(row, bg=hs)
        words.pack(side="left", fill="x", expand=True)
        hour = time.localtime().tm_hour
        greeting = "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"
        label(words, greeting + ".", 30, T.TEXT, True, bg=hs).pack(fill="x")
        self.summary = note(words, "", T.MUTED, 11)
        self.summary.pack(fill="x", pady=(px(4), px(16)))
        buttons = tk.Frame(words, bg=hs)
        buttons.pack(fill="x")
        self.hero_toggle = Button(buttons, "Turn crosshair on", app.toggle_crosshair,
                                  kind="primary", icon="crosshair")
        self.hero_toggle.pack(side="left")
        Button(buttons, "Search commands", app.palette.toggle, icon="search").pack(
            side="left", padx=px(8))

        self.tile_box = tk.Frame(self.top, bg=T.BG)
        self.tiles = {}
        specs = (("Crosshair", "crosshair"), ("Colors", "colors"), ("Display", "display"),
                 ("Profiles", "profiles"))
        for name, icon in specs:
            card = Card(self.tile_box, pad=20, radius=22, clickable=lambda n=name: app.go(n))
            head = tk.Frame(card.body, bg=T.SURFACE)
            head.pack(fill="x")
            ic = tk.Canvas(head, width=px(22), height=px(22), bg=T.SURFACE, highlightthickness=0)
            ic.pack(side="left")
            draw_icon(ic, icon, px(11), px(11), px(8), T.A2)
            label(head, name.upper(), 8, T.DIM, True).pack(side="left", padx=px(8))
            value = label(card.body, "", 18, T.TEXT, True)
            value.pack(fill="x", pady=(px(10), 0))
            sub = label(card.body, "", 9, T.MUTED)
            sub.pack(fill="x")
            self.tiles[name] = (card, value, sub)
        self.items.append((self.tile_box, -1))
        self.tile_cols = 0
        self.scroll.resize_callbacks.append(self._tiles_layout)

        actions = self.card("Quick actions", col=0)
        grid = tk.Frame(actions.body, bg=T.SURFACE)
        grid.pack(fill="x")
        self.night_button = Button(grid, "Night preset", self._night, icon="moon")
        buttons = [
            Button(grid, "Random crosshair", app.randomize_crosshair, icon="dice"),
            self.night_button,
            Button(grid, "Reset colors", app.reset_colors, icon="reset"),
            Button(grid, "Native resolution", app.revert_resolution, icon="display"),
            Button(grid, "Screen stretch", app.toggle_stretch, icon="bolt"),
            Button(grid, "Game boost", app.toggle_boost, icon="gauge"),
        ]
        grid_of(grid, buttons, 2)

        self.activity = self.card("Activity", col=0)
        self.log_box = tk.Frame(self.activity.body, bg=T.SURFACE)
        self.log_box.pack(fill="x")

        keys = self.card("Hotkeys", "Work from anywhere, even in games, while Ray Color runs.", col=1)
        for combo, text in app.HOTKEY_HELP:
            line = tk.Frame(keys.body, bg=T.SURFACE)
            line.pack(fill="x", pady=px(3))
            kbd(line, combo).pack(side="left")
            label(line, text, 10, T.MUTED).pack(side="left", padx=px(12))

        for topic in ("crosshair", "color", "display", "profiles"):
            app.on(topic, self.refresh)
        app.on("log", self.refresh_log)

    def _night(self):
        self.app.use_preset(self.app.config["automation"]["night_preset"])

    def _tiles_layout(self, width):
        cols = 4 if width >= px(780) else 2
        if cols == self.tile_cols:
            return
        self.tile_cols = cols
        cards = [t[0] for t in self.tiles.values()]
        for card in cards:
            card.grid_forget()
        for column in range(4):
            self.tile_box.columnconfigure(column, weight=0, uniform="")
        for index, card in enumerate(cards):
            card.grid(row=index // cols, column=index % cols, sticky="nsew",
                      padx=px(6) if cols == 2 else (0 if index == 0 else px(8), 0 if index == 3 else px(8)),
                      pady=px(6) if cols == 2 else 0)
        for column in range(cols):
            self.tile_box.columnconfigure(column, weight=1, uniform="tiles")

    def refresh(self, **_kw):
        app, cfg = self.app, self.app.config
        cross, color = cfg["crosshair"], cfg["color"]
        on = app.crosshair_on
        self.hero_toggle.set_text("Turn crosshair off" if on else "Turn crosshair on")
        profile = cfg["ui"]["active_profile"]
        bits = [f"Crosshair is {'on' if on else 'off'}"]
        bits.append(f"colors: {app.current_preset() or 'custom'}")
        if profile:
            bits.append(f"profile: {profile}")
        self.summary.configure(text="  \u00b7  ".join(bits) + ".")
        _card, value, sub = self.tiles["Crosshair"]
        value.configure(text="On" if on else "Off", fg=T.OK if on else T.TEXT)
        sub.configure(text=f"{cross['shape']} \u00b7 {cross['size']} px")
        _card, value, sub = self.tiles["Colors"]
        value.configure(text=app.current_preset() or "Custom")
        sub.configure(text=f"\u03b3 {color['gamma']:.2f} \u00b7 vib {color['vibrance']}%")
        _card, value, sub = self.tiles["Display"]
        current = app.api.current_mode()
        value.configure(text=f"{current[0]}\u00d7{current[1]}" if current else "Unknown")
        scaling, _err = app.api.scaling.current()
        stretched = scaling == ScalingControl.STRETCHED
        sub.configure(text=(f"{current[2]} Hz" if current else "") + (" \u00b7 stretched" if stretched else ""))
        _card, value, sub = self.tiles["Profiles"]
        value.configure(text=profile or "None")
        sub.configure(text=f"{len(cfg['profiles'])} saved \u00b7 {len(core.BUILTIN_PROFILES)} starters")
        self.refresh_log()

    def refresh_log(self, **_kw):
        for child in self.log_box.winfo_children():
            child.destroy()
        colors = {"info": T.DIM, "ok": T.OK, "warn": T.WARN, "error": T.ERROR}
        for stamp, message, level in self.app.log_entries[:7]:
            line = tk.Frame(self.log_box, bg=T.SURFACE)
            line.pack(fill="x", pady=px(3))
            dot = tk.Canvas(line, width=px(10), height=px(10), bg=T.SURFACE, highlightthickness=0)
            dot.pack(side="left", pady=px(2), anchor="n")
            dot.create_oval(px(1), px(1), px(9), px(9), fill=colors[level], outline="")
            label(line, stamp, 9, T.DIM).pack(side="left", padx=px(8), anchor="n")
            note(line, message, T.TEXT, 9).pack(side="left", fill="x", expand=True)


# ================================================================ Crosshair

SCENES = ("Dark", "Gray", "Bright", "Scene", "Day", "Foliage")


class SwatchRow(tk.Canvas):
    """Round color chips; click one to pick it."""

    def __init__(self, parent, colors, on_pick, columns=6, size=28, empty_text=""):
        self.size, self.columns, self.on_pick = px(size), columns, on_pick
        self.colors, self.selected, self.empty_text = list(colors), None, empty_text
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, bd=0, cursor="hand2")
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Button-1>", self._click)
        self.redraw()

    def set(self, colors=None, selected=None):
        if colors is not None:
            self.colors = list(colors)
        self.selected = selected
        self.redraw()

    def _cell(self):
        width = max(self.winfo_width(), self.size * self.columns)
        return width / self.columns

    def _click(self, event):
        cell = self._cell()
        index = int(event.y // (self.size + px(10))) * self.columns + int(event.x // cell)
        if 0 <= index < len(self.colors):
            self.on_pick(self.colors[index])

    def redraw(self):
        self.delete("all")
        rows = max(1, -(-len(self.colors) // self.columns))
        self.configure(height=rows * (self.size + px(10)) if self.colors else px(24))
        if not self.colors:
            self.create_text(0, px(12), anchor="w", text=self.empty_text, fill=T.DIM, font=font(9))
            return
        cell = self._cell()
        for i, color in enumerate(self.colors):
            cx = (i % self.columns + 0.5) * cell
            cy = (i // self.columns) * (self.size + px(10)) + self.size / 2 + px(4)
            r = self.size / 2 - px(2)
            if self.selected and color.lower() == self.selected.lower():
                self.create_oval(cx - r - px(5), cy - r - px(5), cx + r + px(5), cy + r + px(5),
                                 outline=T.TEXT, width=2)
            self.create_oval(cx - r, cy - r, cx + r, cy + r, fill=color, outline=T.BORDER)


def paint_scene(c, w, h, name):
    c.delete("scene")
    tag = ("scene",)
    if name == "Scene":
        horizon = h * 0.52
        top = c.create_rectangle(0, 0, 0, 0, width=0)
        c.delete(top)
        gradient_v(c, 0, 0, w, horizon, "#1B2A5A", "#F0845C", step=4, tags=tag)
        c.create_rectangle(0, horizon, w, h, fill="#16161F", width=0, tags=tag)
        for i in range(-8, 9):
            c.create_line(w / 2 + i * w * 0.02, horizon, w / 2 + i * w * 0.16, h,
                          fill="#24243A", tags=tag)
        for k in range(1, 6):
            y = horizon + (h - horizon) * (k / 5) ** 2
            c.create_line(0, y, w, y, fill="#24243A", tags=tag)
        for x, s in ((0.2, 0.9), (0.78, 1.2), (0.62, 0.6)):
            cx, base = w * x, horizon + (h - horizon) * 0.35 * s
            body = h * 0.16 * s
            rrect(c, cx - body * 0.32, base - body, cx + body * 0.32, base, body * 0.1,
                  fill="#0B0B12", outline="", tags=tag)
            c.create_oval(cx - body * 0.16, base - body * 1.3, cx + body * 0.16, base - body * 0.98,
                          fill="#0B0B12", outline="", tags=tag)
        return
    if name in ("Day", "Foliage"):
        horizon = h * 0.5
        if name == "Day":
            gradient_v(c, 0, 0, w, horizon, "#5AA6F0", "#CFE8FF", step=4, tags=tag)
            c.create_rectangle(0, horizon, w, h, fill="#8A8F98", width=0, tags=tag)
            for k in range(1, 6):
                y = horizon + (h - horizon) * (k / 5) ** 2
                c.create_line(0, y, w, y, fill="#9BA0A9", tags=tag)
            c.create_oval(w * 0.8, h * 0.08, w * 0.8 + h * 0.14, h * 0.08 + h * 0.14,
                          fill="#FFF4C2", outline="", tags=tag)
            for x in (0.18, 0.52, 0.7):
                bw, bh = w * 0.09, h * 0.3
                c.create_rectangle(w * x, horizon - bh, w * x + bw, horizon, fill="#6C7686", width=0, tags=tag)
        else:
            gradient_v(c, 0, 0, w, horizon, "#2E4A3A", "#A9C79A", step=4, tags=tag)
            c.create_rectangle(0, horizon, w, h, fill="#2B4A2B", width=0, tags=tag)
            for i, x in enumerate((0.08, 0.22, 0.4, 0.58, 0.74, 0.9)):
                tx, th = w * x, h * (0.34 + 0.06 * (i % 3))
                c.create_rectangle(tx - px(3), horizon - th * 0.3, tx + px(3), horizon + px(8),
                                   fill="#3B2A1C", width=0, tags=tag)
                c.create_oval(tx - th * 0.28, horizon - th, tx + th * 0.28, horizon - th * 0.2,
                              fill="#1F6B34" if i % 2 else "#3C8F3F", outline="", tags=tag)
        return
    bg, grid, axis = {"Dark": ("#0B0B14", "#15152A", "#202040"),
                      "Gray": ("#6E6E78", "#7A7A85", "#8E8E9A"),
                      "Bright": ("#EDEDF4", "#DFDFEA", "#CBCBDA")}[name]
    c.create_rectangle(0, 0, w, h, fill=bg, width=0, tags=tag)
    step = px(24)
    for x in range(0, int(w), step):
        c.create_line(x, 0, x, h, fill=grid, tags=tag)
    for y in range(0, int(h), step):
        c.create_line(0, y, w, y, fill=grid, tags=tag)
    c.create_line(w / 2, 0, w / 2, h, fill=axis, tags=tag)
    c.create_line(0, h / 2, w, h / 2, fill=axis, tags=tag)


class CrosshairPage(Page):
    title, subtitle = "Crosshair", "Design an overlay that sits on top of everything, click-through."

    def build(self):
        app, cfg = self.app, self.app.config["crosshair"]
        self.scene, self.zoom = "Scene", 1
        self.updating = False

        preview = self.card("Preview", col=0)
        self.on_var = tk.BooleanVar(value=app.crosshair_on)
        Toggle(preview.actions, "", self.on_var, app.toggle_crosshair).pack()
        self.canvas = tk.Canvas(preview.body, height=px(230), bg=T.SURFACE, highlightthickness=0)
        self.canvas.pack(fill="x")
        self.canvas.bind("<Configure>", lambda _e: self.paint(full=True))
        controls = row_frame(preview.body, pady=(px(12), 0))
        Select(controls, SCENES, self.scene, self._set_scene, width=130, height=34).pack(side="left")
        Segmented(controls, ("1\u00d7", "2\u00d7", "4\u00d7"), "1\u00d7", self._set_zoom).pack(side="right")
        more = row_frame(preview.body, pady=(px(10), 0))
        Button(more, "Locate", app.locate_crosshair, kind="ghost", small=True, icon="search").pack(side="left")
        Button(more, "Re-center", app.recenter_crosshair, kind="ghost", small=True, icon="crosshair").pack(side="left", padx=px(4))
        Button(more, "Randomize", app.randomize_crosshair, kind="ghost", small=True, icon="dice").pack(side="left")
        Button(more, "Undo", app.undo_crosshair, kind="ghost", small=True, icon="reset",
               tip="Undo the last style, random roll or profile").pack(side="left", padx=px(4))
        note(preview.body, f"Shortcut: {app.hotkey_text('crosshair')} from anywhere. Shows over the desktop and "
                           "windowed or borderless games, not exclusive fullscreen.",
             T.DIM).pack(fill="x", pady=(px(10), 0))
        divider(preview.body, px(12))
        self.only_games_var = tk.BooleanVar(value=app.config["automation"]["crosshair_only_in_games"])
        Toggle(preview.body, "Only show it in my games", self.only_games_var,
               lambda: app.set_crosshair_only_in_games(self.only_games_var.get()),
               "Hides the crosshair on the desktop and in other apps. It appears when a game from "
               "Games > Game rules is in front.").pack(fill="x")

        styles = self.card("Quick styles", "Start from a look, then tweak it.", col=0)
        grid = tk.Frame(styles.body, bg=T.SURFACE)
        grid.pack(fill="x")
        self.style_tiles = {}
        for name, preset in CROSS_PRESETS.items():
            base = dict(DEFAULT_CONFIG["crosshair"], **preset)
            tile = Tile(grid, name, lambda n=name: app.use_cross_preset(n),
                        crosshair_painter(lambda b=base: b), height=84)
            self.style_tiles[name] = tile
        grid_of(grid, list(self.style_tiles.values()), 4)

        shapes = self.card("Shape", col=0)
        grid = tk.Frame(shapes.body, bg=T.SURFACE)
        grid.pack(fill="x")
        self.shape_tiles = {}
        for shape in SHAPES:
            tile = Tile(grid, shape, lambda s=shape: app.set_cross("shape", s),
                        crosshair_painter(lambda s=shape: dict(app.config["crosshair"], shape=s)),
                        height=84)
            self.shape_tiles[shape] = tile
        grid_of(grid, list(self.shape_tiles.values()), 4)

        share = self.card("Share", "Send your crosshair to a friend as a short text code.", col=0)
        line = row_frame(share.body)
        Button(line, "Copy share code", app.copy_crosshair_code, icon="copy").pack(side="left")
        Button(line, "Import a code", lambda: app.go("Profiles"), kind="ghost").pack(side="left", padx=px(6))

        look = self.card("Size and look", "Click the number to type a value. Double-click a slider to reset it.", col=1)
        self.sliders = {}
        for key, (text, low, high, step) in CROSS_RANGES.items():
            slider = Slider(look.body, text, low, high, step, cfg[key],
                            lambda v, k=key: app.set_cross(k, v), default=DEFAULT_CONFIG["crosshair"][key])
            slider.pack(fill="x", pady=px(6))
            self.sliders[key] = slider

        scaling = self.card("Scaling", "Same crosshair on every monitor, even at 4K or high Windows scaling.", col=1)
        self.auto_var = tk.BooleanVar(value=cfg.get("auto_scale", False))
        Toggle(scaling.body, "Scale with resolution", self.auto_var,
               lambda: app.set_cross("auto_scale", self.auto_var.get()),
               "Looks the same on 1080p, 1440p and 4K screens.").pack(fill="x")
        row_s = row_frame(scaling.body, pady=(px(10), 0))
        self.match_button = Button(row_s, "Match Windows scale", app.match_display_scale,
                                   kind="secondary", small=True, icon="display")
        self.match_button.pack(side="left")
        Button(row_s, "Reset to 100%", lambda: app.set_cross("scale", 100) or app.emit("crosshair", animate=True),
               kind="ghost", small=True, icon="reset").pack(side="left", padx=px(6))
        self.info = note(scaling.body, app.overlay_info(), T.DIM)
        self.info.pack(fill="x", pady=(px(10), 0))

        image = self.card("Custom image", "Use your own PNG or GIF as the crosshair. Transparent "
                          "areas stay see-through.", col=1)
        row_i = row_frame(image.body)
        Button(row_i, "Choose image", app.choose_crosshair_image, kind="secondary", icon="folder").pack(side="left")
        Button(row_i, "Use shapes again", app.clear_crosshair_image, kind="ghost", icon="reset").pack(
            side="left", padx=px(6))
        self.image_note = note(image.body, "", T.DIM)
        self.image_note.pack(fill="x", pady=(px(8), 0))

        color = self.card("Color", col=1)
        self.picker = ColorPicker(color.body, cfg["color"], self._picked)
        self.picker.pack(anchor="w")
        for widget in (self.picker.sv, self.picker.hue_bar):
            widget.bind("<ButtonRelease-1>", lambda _e: self._remember(), add="+")
        Button(color.body, "Pick from screen", app.pick_screen_color, kind="secondary",
               icon="eye", tip="Click any pixel on screen to copy its color").pack(
            anchor="w", pady=(px(12), 0))
        label(color.body, "Swatches", 9, T.DIM, True).pack(fill="x", pady=(px(14), px(4)))
        self.swatches = SwatchRow(color.body, [c for c, _ in SWATCHES], self._swatch)
        self.swatches.pack(fill="x")
        label(color.body, "Recent", 9, T.DIM, True).pack(fill="x", pady=(px(8), px(4)))
        self.recents = SwatchRow(color.body, app.config["ui"]["recent_colors"], self._swatch,
                                 empty_text="Colors you pick show up here.")
        self.recents.pack(fill="x")

        outline = self.card("Outline", col=1)
        self.outline_var = tk.BooleanVar(value=cfg["outline"])
        Toggle(outline.body, "Outline", self.outline_var,
               lambda: app.set_cross("outline", self.outline_var.get()),
               "Keeps the crosshair readable on bright scenes.").pack(fill="x")
        self.outline_slider = Slider(outline.body, CROSS_ADVANCED["outline_width"][0], 1, 4, 1,
                                     cfg["outline_width"], lambda v: app.set_cross("outline_width", v),
                                     default=1)
        self.outline_slider.pack(fill="x", pady=(px(10), 0))
        self.sliders["outline_width"] = self.outline_slider
        label(outline.body, "Outline color", 10, T.MUTED).pack(fill="x", pady=(px(8), px(4)))
        self.outline_choice = Segmented(outline.body, ("Black", "White", "Dark violet"),
                                        self._outline_name(), self._set_outline)
        self.outline_choice.pack(anchor="w")

        position = self.card("Position and dot", col=1)
        monitors = app.api.monitors()
        if len(monitors) > 1:
            label(position.body, "Show the crosshair on", 10, T.MUTED).pack(fill="x", pady=(0, px(4)))
            names = [f"Monitor {i + 1}" + (" (main)" if m[4] else "") for i, m in enumerate(monitors)]
            Select(position.body, list(range(len(names))), min(cfg["monitor"], len(names) - 1),
                   lambda v: app.set_cross("monitor", v), labels=names, width=220).pack(anchor="w", pady=(0, px(8)))
        else:
            note(position.body, "One monitor detected. A second one adds a chooser here.", T.DIM).pack(
                fill="x", pady=(0, px(6)))
        for key in ("dot", "offset_x", "offset_y"):
            text, low, high, step = CROSS_ADVANCED[key]
            slider = Slider(position.body, text, low, high, step, cfg[key],
                            lambda v, k=key: app.set_cross(k, v), default=DEFAULT_CONFIG["crosshair"][key])
            slider.pack(fill="x", pady=px(6))
            self.sliders[key] = slider

        help_card = self.card("Crosshair not showing?", col=1)
        tips = (
            "Click Locate above. If the ring shows on the desktop but not in the game, the game draws over overlays.",
            "Exclusive fullscreen hides every overlay. Use Borderless or Windowed. Windows 'Fullscreen optimizations' can also hide overlays.",
            "Game on another monitor? Pick that monitor under Position and dot.",
            "Game running as administrator? Run Ray Color as administrator too, or Windows may block the shortcuts.",
        )
        self.tips_box = tk.Frame(help_card.body, bg=T.SURFACE)
        for tip in tips:
            note(self.tips_box, "\u2022  " + tip, T.MUTED).pack(fill="x", pady=px(3))
        self.tips_open = False
        self.tips_button = Button(help_card.actions, "Show", self._tips, kind="ghost", small=True)
        self.tips_button.pack()

        app.on("crosshair", self.refresh)

    def _tips(self):
        self.tips_open = not self.tips_open
        if self.tips_open:
            self.tips_box.pack(fill="x")
        else:
            self.tips_box.pack_forget()
        self.tips_button.set_text("Hide" if self.tips_open else "Show")

    def _outline_name(self):
        return {"#000000": "Black", "#FFFFFF": "White", "#1A0F33": "Dark violet"}.get(
            self.app.config["crosshair"]["outline_color"].upper(), "Black")

    def _set_outline(self, name):
        color = {"Black": "#000000", "White": "#FFFFFF", "Dark violet": "#1A0F33"}[name]
        self.app.set_cross("outline_color", color)

    def _set_scene(self, name):
        self.scene = name
        self.paint(full=True)

    def _set_zoom(self, text):
        self.zoom = int(text[0])
        self.paint()

    def _picked(self, color):
        self.app.set_cross("color", color)

    def _remember(self):
        self.app.add_recent_color(self.app.config["crosshair"]["color"])
        self.recents.set(self.app.config["ui"]["recent_colors"], self.app.config["crosshair"]["color"])

    def _swatch(self, color):
        self.app.set_cross("color", color)
        self.picker.set_color(color)
        self.app.add_recent_color(color)
        self.recents.set(self.app.config["ui"]["recent_colors"], color)

    def paint(self, full=False):
        c = self.canvas
        w, h = max(c.winfo_width(), 50), max(c.winfo_height(), 50)
        if full:
            paint_scene(c, w, h, self.scene)
        cfg = scaled_crosshair(self.app.config["crosshair"], self.zoom * self.app.crosshair_factor())
        sample = {"Dark": "#0B0B14", "Gray": "#6E6E78", "Bright": "#EDEDF4", "Scene": "#3A3050",
                  "Day": "#8A8F98", "Foliage": "#2B4A2B"}[self.scene]
        image = self.app.image_for(cfg.get("image", ""), self.zoom * self.app.crosshair_factor())
        shown = dict(cfg, **({"_image": image} if image is not None else {}), color=mix(sample, cfg["color"], cfg["opacity"] / 100),
                     outline_color=mix(sample, cfg["outline_color"], cfg["opacity"] / 100))
        draw_tagged(c, "xh", lambda: draw_crosshair(c, int(w / 2), shown, int(h / 2)))

    def refresh(self, source=None, animate=False, **_kw):
        app, cfg = self.app, self.app.config["crosshair"]
        self.on_var.set(app.crosshair_on)
        for key, slider in self.sliders.items():
            if source != key:
                slider.set(cfg[key], animate)
        self.auto_var.set(cfg.get("auto_scale", False))
        path = cfg.get("image", "")
        self.image_note.config(text=("Using: " + path.replace("\\", "/").split("/")[-1]) if path else
                               "Using the built-in shapes. Images up to 512 px, 2 MB.")
        self.info.config(text=app.overlay_info())
        self.paint()
        self.outline_var.set(cfg["outline"])
        self.outline_choice.set(self._outline_name())
        if source != "color":
            self.picker.set_color(cfg["color"])
        self.swatches.set(selected=cfg["color"])
        self.recents.set(app.config["ui"]["recent_colors"], cfg["color"])
        for name, tile in self.style_tiles.items():
            tile.set_selected(all(cfg[k] == v for k, v in CROSS_PRESETS[name].items()))
            tile.redraw()
        for shape, tile in self.shape_tiles.items():
            tile.set_selected(cfg["shape"] == shape)
            tile.redraw()
        self.paint(full=self.canvas.find_withtag("scene") == ())


# ================================================================ Colors

SAMPLE_COLORS = ("#E53935", "#FB8C00", "#FDD835", "#43A047", "#00ACC1", "#1E88E5",
                 "#8E24AA", "#EC407A", "#E0AC94", "#8D5524", "#87CEEB", "#4C8C2B")


def simulate(values, vibrance, baseline=50):
    """Returns f(hex) -> hex showing roughly what the display will do to a color."""
    ramp = build_ramp(linear_ramp(), values["gamma"], values["brightness"], values["contrast"],
                      values["warmth"])
    sat = percent_to_saturation(vibrance) / percent_to_saturation(baseline)
    matrix = saturation_matrix(sat)

    def apply(color):
        rgb = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
        rgb = [ramp[c][v] / 257.0 for c, v in enumerate(rgb)]
        mixed = [sum(rgb[i] * matrix[i * 5 + j] for i in range(3)) for j in range(3)]
        return "#%02X%02X%02X" % tuple(int(clamp(v, 0, 255)) for v in mixed)
    return apply


class ColorsPage(Page):
    title, subtitle = "Colors", "Gamma, vibrance and temperature, applied to the whole display."

    def build(self):
        app, cfg = self.app, self.app.config["color"]
        presets = self.card("Presets", "One click. Presets also set vibrance when it is available.", col=0)
        grid = tk.Frame(presets.body, bg=T.SURFACE)
        grid.pack(fill="x")
        self.preset_tiles = {}
        for name, preset in COLOR_PRESETS.items():
            tile = Tile(grid, name, lambda n=name: app.use_preset(n), self._preset_painter(name), height=84)
            self.preset_tiles[name] = tile
        grid_of(grid, list(self.preset_tiles.values()), 3)

        preview = self.card("Live preview", "An approximation of what your settings do to colors.", col=0)
        self.preview = tk.Canvas(preview.body, height=px(176), bg=T.SURFACE, highlightthickness=0)
        self.preview.pack(fill="x")
        self.preview.bind("<Configure>", lambda _e: self.paint_preview())

        vib = self.card("Digital vibrance", "Boosts or mutes color intensity without changing brightness.", col=0)
        self.vib_badge = Badge(vib.actions, "")
        self.vib_badge.pack()
        self.vib_slider = Slider(vib.body, "Vibrance level", 0, 100, 1, cfg["vibrance"], app.set_vibrance,
                                 fmt=lambda v: f"{v}%", default=app.vibrance.baseline)
        self.vib_slider.pack(fill="x")
        line = row_frame(vib.body, pady=(px(8), 0))
        Button(line, "Reset vibrance", app.reset_vibrance, kind="ghost", small=True).pack(side="left")
        self.vib_note = note(vib.body, "", T.DIM)
        self.vib_note.pack(fill="x", pady=(px(8), 0))

        tune = self.card("Fine tuning", "Primary display. Brightness here adjusts the image, not the backlight.", col=1)
        self.sliders = {}
        for key, (text, low, high, step) in COLOR_RANGES.items():
            slider = Slider(tune.body, text, low, high, step, cfg[key], lambda v, k=key: app.set_color(k, v),
                            default=COLOR_DEFAULTS[key])
            slider.pack(fill="x", pady=px(6))
            self.sliders[key] = slider
        Button(tune.body, "Reset display colors", app.reset_colors, kind="primary", icon="reset").pack(
            fill="x", pady=(px(12), 0))
        self.start_var = tk.BooleanVar(value=cfg["apply_on_start"])
        Toggle(tune.body, "Apply my saved colors at launch", self.start_var,
               lambda: app.set_apply_on_start(self.start_var.get()),
               "Includes gamma, brightness, contrast, warmth and vibrance.").pack(fill="x", pady=(px(14), 0))
        note(tune.body, f"Emergency hotkey: {app.hotkey_text('reset')}. Everything is undone when you exit. HDR, Night light, "
                        "f.lux or GPU software can override these.", T.DIM).pack(fill="x", pady=(px(10), 0))

        auto = app.config["automation"]
        night = self.card("Night schedule", "Switch to a warmer preset automatically, then restore your colors.", col=1)
        self.night_var = tk.BooleanVar(value=auto["night_enabled"])
        Toggle(night.actions, "", self.night_var, lambda: app.set_auto("night_enabled", self.night_var.get())).pack()
        times = row_frame(night.body)
        self.start_var_t, self.end_var_t = tk.StringVar(value=auto["night_start"]), tk.StringVar(value=auto["night_end"])
        for text, var, key in (("From", self.start_var_t, "night_start"), ("Until", self.end_var_t, "night_end")):
            label(times, text, 10, T.MUTED).pack(side="left", padx=(0, px(8)))
            field = Field(times, var, width=6, align="center", mono_font=True,
                          on_enter=lambda v=var, k=key: self._time(v, k))
            field.pack(side="left", padx=(0, px(16)))
            field.entry.bind("<FocusOut>", lambda _e, v=var, k=key: self._time(v, k), add="+")
        line = row_frame(night.body, pady=(px(12), 0))
        label(line, "Preset", 10, T.MUTED).pack(side="left", padx=(0, px(8)))
        names = [n for n in COLOR_PRESETS if n != "Default"]
        Select(line, names, auto["night_preset"], lambda v: app.set_auto("night_preset", v), width=180).pack(side="left")
        self.night_status = note(night.body, "", T.MUTED)
        self.night_status.pack(fill="x", pady=(px(10), 0))

        app.on("color", self.refresh)
        app.on("auto", self.refresh_night)

    def _time(self, var, key):
        minutes = parse_clock(var.get(), -1)
        if minutes < 0:
            var.set(self.app.config["automation"][key])
            self.app.status("Use the 24-hour format, like 22:30.", "warn")
            return
        var.set(clock_text(minutes))
        if var.get() != self.app.config["automation"][key]:
            self.app.set_auto(key, var.get())

    def _preset_painter(self, name):
        preset = COLOR_PRESETS[name]

        def paint(canvas, cx, cy, w, h):
            values = {k: preset[k] for k in COLOR_DEFAULTS}
            vib = self.app.vibrance.baseline if preset["vibrance"] is None else preset["vibrance"]
            apply = simulate(values, vib, self.app.vibrance.baseline)
            colors = SAMPLE_COLORS[:2] + SAMPLE_COLORS[3:6] + SAMPLE_COLORS[7:8]
            n, gap = len(colors), px(3)
            total = w - px(28)
            size = (total - gap * (n - 1)) / n
            x = cx - total / 2
            for color in colors:
                rrect(canvas, x, cy - size / 2, x + size, cy + size / 2, px(5), fill=apply(color), outline="")
                x += size + gap
        return paint

    def paint_preview(self):
        c, app = self.preview, self.app
        c.delete("all")
        w, h = max(c.winfo_width(), 100), px(176)
        cfg = app.config["color"]
        apply = simulate({k: cfg[k] for k in COLOR_DEFAULTS}, cfg["vibrance"], app.vibrance.baseline)
        half = (w - px(12)) / 2
        for side in (0, 1):
            x0 = side * (half + px(12))
            func = (lambda col: col) if side == 0 else apply
            cell = half / 16
            for i in range(16):
                v = int(255 * i / 15)
                c.create_rectangle(x0 + i * cell, px(26), x0 + (i + 1) * cell + 1, px(52),
                                   fill=func("#%02X%02X%02X" % (v, v, v)), width=0)
            block = (half - px(5) * 5) / 6
            for i, color in enumerate(SAMPLE_COLORS):
                bx = x0 + (i % 6) * (block + px(5))
                by = px(62) + (i // 6) * px(52)
                rrect(c, bx, by, bx + block, by + px(46), px(8), fill=func(color), outline="")
            c.create_text(x0, px(10), text="Original" if side == 0 else "Adjusted", anchor="w",
                          fill=T.MUTED if side == 0 else T.A2, font=font(9, True))

    def refresh(self, source=None, animate=False, **_kw):
        app, cfg = self.app, self.app.config["color"]
        for key, slider in self.sliders.items():
            if source != key:
                slider.set(cfg[key], animate)
        if source != "vibrance":
            self.vib_slider.set(cfg["vibrance"], animate)
        backend = app.vibrance.backend
        text, color = {VibranceControl.NVIDIA: ("NVIDIA DRIVER", T.OK),
                       VibranceControl.WINDOWS: ("SOFTWARE", T.WARN), None: ("UNAVAILABLE", T.WARN)}[backend]
        self.vib_badge.set(text, color)
        self.vib_note.configure(text=app.vibrance.notice, fg=T.DIM if backend else T.WARN)
        self.vib_slider.set_enabled(backend is not None)
        current = app.current_preset()
        for name, tile in self.preset_tiles.items():
            tile.set_selected(name == current)
        self.paint_preview()
        self.refresh_night()

    def refresh_night(self, **_kw):
        auto = self.app.config["automation"]
        if not auto["night_enabled"]:
            text = "Off. Turn it on to switch colors automatically."
        elif self.app.night_active:
            text = f"Active now: {auto['night_preset']} until {auto['night_end']}."
        else:
            text = f"Waiting for {auto['night_start']}."
        self.night_status.configure(text=text)
        self.night_var.set(auto["night_enabled"])


# ================================================================ Display

class StretchDiagram(tk.Canvas):
    """Before / after: the same scene normal and stretched by the chosen factors."""

    def __init__(self, parent, factors):
        super().__init__(parent, height=px(120), bg=parent["bg"], highlightthickness=0)
        self.factors = factors
        self.bind("<Configure>", lambda _e: self.redraw())

    def show(self, sx, sy):
        self.factors = (sx, sy)
        self.redraw()

    def redraw(self):
        self.delete("all")
        total = self.winfo_width()
        if total < px(120):
            return
        sx, sy = self.factors
        half = (total - px(20)) // 2
        h = min(px(86), int(half / (16 / 9)))
        w = int(h * 16 / 9)
        for index, (title, fx, fy) in enumerate((("Normal", 1.0, 1.0), ("Stretched", sx / 100, sy / 100))):
            left = index * (half + px(20)) + (half - w) // 2
            active = index == 1
            rrect(self, left, 0, left + w, h, px(8), fill="#07070D",
                  outline=T.A1 if active else T.BORDER, width=2 if active else 1)
            gradient_h(self, left + 3, 3, left + w - 3, h - 3, mix(T.SURFACE, T.A1, 0.45),
                       mix(T.SURFACE, T.A2, 0.45), r=px(5), step=3)
            cx, cy = left + w / 2, h / 2
            rx, ry = min(h * 0.26 * fx, w / 2 - 4), min(h * 0.26 * fy, h / 2 - 4)
            self.create_oval(cx - rx, cy - ry, cx + rx, cy + ry, fill="#FFFFFF", outline="")
            self.create_text(left + w / 2, h + px(16), text=title,
                             fill=T.TEXT if active else T.DIM, font=font(9, active))


class GamesPage(Page):
    title, subtitle = "Games", "Stretch your screen without changing resolution, and switch setups per game."

    def build(self):
        app = self.app
        cfg = app.config["stretch"]

        stretch = self.card("Screen stretch", "Fill the screen with a 4:3 look while Windows stays at native resolution.", col=0)
        self.stretch_var = tk.BooleanVar(value=app.stretch.running)
        Toggle(stretch.body, "Enable screen stretch", self.stretch_var,
               lambda: app.toggle_stretch(self.stretch_var.get()),
               f"{app.hotkey_text('stretch')} from anywhere.").pack(fill="x", pady=(0, px(10)))
        self.diagram = StretchDiagram(stretch.body, (cfg["x"], cfg["y"]))
        self.diagram.pack(fill="x", pady=(0, px(8)))
        self.stretch_sliders = {}
        for key, text in (("x", "Horizontal stretch %"), ("y", "Vertical stretch %")):
            slider = Slider(stretch.body, text, *core.STRETCH_RANGE, 1, cfg[key],
                            lambda v, k=key: app.set_stretch(k, v), default=core.DEFAULT_CONFIG["stretch"][key])
            slider.pack(fill="x", pady=px(6))
            self.stretch_sliders[key] = slider
        label(stretch.body, "Presets", 9, T.DIM, True).pack(fill="x", pady=(px(10), px(4)))
        grid = tk.Frame(stretch.body, bg=T.SURFACE)
        grid.pack(fill="x")
        grid_of(grid, [Button(grid, name, lambda n=name: app.use_stretch_preset(n), small=True)
                       for name in core.STRETCH_PRESETS], 3)
        divider(stretch.body, px(12))
        self.compat_var = tk.BooleanVar(value=cfg["compat"])
        Toggle(stretch.body, "Compatibility mode", self.compat_var,
               lambda: app.set_stretch_compat(self.compat_var.get()),
               "Use this if the screen goes black. Slower, needs Windows 10 version 2004 or newer. "
               "Ray Color switches to it by itself when it sees a black picture.").pack(fill="x")
        self.stretch_note = note(stretch.body, "", T.DIM)
        self.stretch_note.pack(fill="x", pady=(px(12), 0))

        how = self.card("How it works", col=0)
        for text in ("Shows the middle of your screen, enlarged. Your display mode never changes, so "
                     "alt-tab stays instant.",
                     "Works with windowed and borderless games. Exclusive fullscreen bypasses it; switch the "
                     "game to borderless.",
                     "It is a picture: the mouse still works on the normal screen, which suits shooters that "
                     "use raw input. Your crosshair and this window stay sharp and on top, never stretched.",
                     f"Shortcut {app.hotkey_text('stretch')}. If Windows ever stops the stretch, it switches itself off instead "
                     "of leaving the screen blank. Some anti-cheat systems dislike overlays; check your game's rules."):
            line = row_frame(how.body, pady=(0, px(6)))
            tk.Canvas(line, width=px(6), height=px(6), bg=T.SURFACE, highlightthickness=0).pack(
                side="left", anchor="n", pady=px(6))
            line.winfo_children()[0].create_oval(0, 0, px(6), px(6), fill=T.A1, outline="")
            note(line, text, T.MUTED).pack(side="left", fill="x", expand=True, padx=(px(8), 0))

        rules = self.card("Game rules", "When one of these programs is in front, its setup switches on. Switch away and "
                                        "your normal setup returns.", col=1)
        self.rules_var = tk.BooleanVar(value=app.config["automation"]["rules_enabled"])
        Toggle(rules.body, "Switch automatically", self.rules_var,
               lambda: app.set_auto("rules_enabled", self.rules_var.get())).pack(fill="x", pady=(0, px(8)))
        self.rules_box = tk.Frame(rules.body, bg=T.SURFACE)
        self.rules_box.pack(fill="x")

        add = self.card("Add a game", "Type the program name, or let Ray Color detect it.", col=1)
        label(add.body, "Program", 9, T.DIM, True).pack(fill="x", pady=(0, px(4)))
        self.exe_var = tk.StringVar()
        line = row_frame(add.body)
        Field(line, self.exe_var, width=16, mono_font=True, on_enter=self._add).pack(side="left", fill="x", expand=True)
        Button(line, "Detect (5 s)", self._detect, kind="secondary", icon="search").pack(
            side="left", padx=(px(8), 0))
        note(add.body, "Click Detect, then switch to the game. After 5 seconds Ray Color reads which program "
                       "is in front.", T.DIM).pack(fill="x", pady=(px(6), 0))
        label(add.body, "Setup to use", 9, T.DIM, True).pack(fill="x", pady=(px(12), px(4)))
        names = app.profile_names()
        self.profile_value = names[0] if names else ""
        self.profile_select = Select(add.body, names, self.profile_value,
                                     lambda v: setattr(self, "profile_value", v), width=220,
                                     placeholder="Choose a profile")
        self.profile_select.pack(anchor="w")
        self.rule_boost_var = tk.BooleanVar(value=False)
        Toggle(add.body, "Also turn on game boost", self.rule_boost_var, None,
               "Uses your choices on the Boost page.").pack(fill="x", pady=(px(10), 0))
        self.rule_stretch_var = tk.BooleanVar(value=False)
        Toggle(add.body, "Also turn on screen stretch", self.rule_stretch_var, None,
               "Uses your stretch values from the left.").pack(fill="x", pady=(px(12), 0))
        Button(add.body, "Add game rule", self._add, kind="primary", icon="plus").pack(
            anchor="w", pady=(px(12), 0))

        play = self.card("Playtime", "How long each game from your rules has been in front. Stored only on this PC.", col=1)
        self.play_box = tk.Frame(play.body, bg=T.SURFACE)
        self.play_box.pack(fill="x")
        Button(play.body, "Reset playtime", self._reset_playtime, kind="ghost", small=True,
               icon="reset").pack(anchor="w", pady=(px(10), 0))

        app.on("stretch", self.refresh)
        app.on("rules", self.refresh_rules)
        app.on("rules", self.refresh_playtime)
        app.on("playtime", self.refresh_playtime)
        self.refresh()
        self.refresh_rules()
        self.refresh_playtime()

    def refresh_playtime(self, **_kw):
        app = self.app
        for child in self.play_box.winfo_children():
            child.destroy()
        rows = sorted(((rule["exe"], app.config["playtime"].get(rule["exe"], 0)) for rule in app.config["rules"]),
                      key=lambda item: item[1], reverse=True)
        if not rows:
            note(self.play_box, "Add a game rule and its playtime shows up here.", T.DIM).pack(fill="x")
            return
        total = sum(seconds for _exe, seconds in rows)
        for exe, seconds in rows:
            line = tk.Frame(self.play_box, bg=T.SURFACE)
            line.pack(fill="x", pady=px(3))
            label(line, exe, 10, T.MUTED).pack(side="left")
            label(line, stats.format_duration(seconds) if seconds else "none yet", 10, T.TEXT, True).pack(side="right")
        if len(rows) > 1:
            divider(self.play_box, px(6))
            line = tk.Frame(self.play_box, bg=T.SURFACE)
            line.pack(fill="x")
            label(line, "Total", 10, T.DIM, True).pack(side="left")
            label(line, stats.format_duration(total), 10, T.TEXT, True).pack(side="right")

    def _reset_playtime(self):
        self.app.reset_playtime()

    def _add(self):
        if self.app.add_rule(self.exe_var.get(), self.profile_value, self.rule_stretch_var.get(),
                             self.rule_boost_var.get()):
            self.exe_var.set("")

    def _detect(self):
        def got(exe):
            self.exe_var.set(exe or "")
            self.app.toast(f"Detected {exe}" if exe else "Could not read the program in front.",
                           "ok" if exe else "warn")
        self.app.detect_game(got)

    def refresh(self, source=None, animate=False, **_kw):
        app, cfg = self.app, self.app.config["stretch"]
        self.stretch_var.set(app.stretch.running)
        self.compat_var.set(cfg["compat"])
        for key, slider in self.stretch_sliders.items():
            if source != key:
                slider.set(cfg[key], animate)
        self.diagram.show(cfg["x"], cfg["y"])
        if app.stretch.running:
            self.stretch_note.config(text="On. The picture is stretched; your display mode is unchanged.", fg=T.OK)
        elif app.stretch.error:
            self.stretch_note.config(text=app.stretch.error, fg=T.WARN)
        else:
            self.stretch_note.config(text=f"Off. Turn it on with the switch or {self.app.hotkey_text('stretch')}.", fg=T.DIM)

    def refresh_rules(self, **_kw):
        app = self.app
        for child in self.rules_box.winfo_children():
            child.destroy()
        if not app.config["rules"]:
            note(self.rules_box, "No rules yet. Add your first game below.", T.DIM).pack(fill="x")
            return
        for rule in app.config["rules"]:
            active = bool(app.rule_active and app.rule_active["exe"] == rule["exe"])
            card = Card(self.rules_box, pad=10, radius=12, surface=T.SURFACE2)
            card.pack(fill="x", pady=px(6))
            line = tk.Frame(card.body, bg=T.SURFACE2)
            line.pack(fill="x")
            texts = tk.Frame(line, bg=T.SURFACE2)
            texts.pack(side="left", fill="x", expand=True)
            label(texts, rule["exe"], 10, T.TEXT, True, bg=T.SURFACE2).pack(fill="x")
            extra = (rule["profile"] or "no profile") + ("  \u00b7  stretch on" if rule["stretch"] else "") + ("  \u00b7  boost on" if rule.get("boost") else "")
            label(texts, extra, 9, T.MUTED, bg=T.SURFACE2).pack(fill="x")
            Button(line, "", lambda e=rule["exe"]: app.delete_rule(e), kind="ghost", small=True,
                   icon="trash", tip="Remove rule").pack(side="right")
            if active:
                Badge(line, "ACTIVE", T.OK).pack(side="right", padx=px(6))


class ScalingDiagram(tk.Canvas):
    """Two mini screens: the picture with black bars versus stretched to fill the panel."""

    def __init__(self, parent):
        super().__init__(parent, height=px(130), bg=parent["bg"], highlightthickness=0)
        self.image_aspect, self.screen_aspect, self.stretched = 4 / 3, 16 / 9, False
        self.bind("<Configure>", lambda _e: self.redraw())

    def show(self, image_aspect, screen_aspect, stretched):
        self.image_aspect, self.screen_aspect, self.stretched = image_aspect, screen_aspect, stretched
        self.redraw()

    def redraw(self):
        self.delete("all")
        total = self.winfo_width()
        if total < px(120):
            return
        half = (total - px(20)) // 2
        screen_h = min(px(92), int(half / self.screen_aspect))
        screen_w = int(screen_h * self.screen_aspect)
        for index, (title, stretch) in enumerate((("Black bars", False), ("Stretched", True))):
            left = index * (half + px(20)) + (half - screen_w) // 2
            active = stretch == self.stretched
            rrect(self, left, 0, left + screen_w, screen_h, px(8), fill="#07070D",
                  outline=T.A1 if active else T.BORDER, width=2 if active else 1)
            fit_w = min(screen_w - 4, int(screen_h * self.image_aspect))
            image_w = screen_w - 4 if stretch else fit_w
            x0 = left + (screen_w - image_w) // 2
            gradient_h(self, x0, 3, x0 + image_w, screen_h - 3, mix(T.SURFACE, T.A1, 0.6),
                       mix(T.SURFACE, T.A2, 0.6), r=px(5), step=3)
            cx, cy, r = x0 + image_w / 2, screen_h / 2, screen_h * 0.26
            rx = r * (image_w / fit_w) if stretch else r
            self.create_oval(cx - rx, cy - r, cx + rx, cy + r, fill="#FFFFFF", outline="")
            self.create_text(left + screen_w / 2, screen_h + px(16), text=title,
                             fill=T.TEXT if active else T.DIM, font=font(9, active))


class DisplayPage(Page):
    title, subtitle = "Display", "Resolution, refresh rate and stretched scaling for the primary monitor."

    def build(self):
        app, cfg = self.app, self.app.config["resolution"]
        mode = self.card("Display mode", "Changes are temporary and undone when you exit Ray Color.", col=0)
        stats = row_frame(mode.body)
        self.cur_value = self._stat(stats, "CURRENT")
        self.nat_value = self._stat(stats, "NATIVE")
        Button(mode.body, "Revert to native resolution", app.revert_resolution, kind="primary",
               icon="display").pack(fill="x", pady=(px(14), 0))
        note(mode.body, f"Emergency hotkey: {app.hotkey_text('native')}. It also puts scaling back.", T.DIM).pack(
            fill="x", pady=(px(8), 0))

        choose = self.card("Choose a resolution", col=0)
        self.modes = app.api.list_modes()
        resolutions = []
        for w, h, _hz in self.modes:
            if (w, h) not in resolutions:
                resolutions.append((w, h))
        self.detected = Select(choose.body, resolutions, None, self._detected_pick,
                               labels=[f"{w} \u00d7 {h}    {aspect_text(w, h).split()[0]}" for w, h in resolutions],
                               width=240, placeholder="Detected modes" if resolutions else "No modes found")
        label(choose.body, "Detected by your driver", 9, T.DIM, True).pack(fill="x", pady=(0, px(4)))
        self.detected.pack(anchor="w")
        label(choose.body, "Presets", 9, T.DIM, True).pack(fill="x", pady=(px(14), px(4)))
        grid = tk.Frame(choose.body, bg=T.SURFACE)
        grid.pack(fill="x")
        self.preset_buttons = {}
        for w, h in RES_PRESETS:
            button = Button(grid, f"{w}\u00d7{h}", lambda a=w, b=h: self.select(a, b), small=True)
            self.preset_buttons[(w, h)] = button
        grid_of(grid, list(self.preset_buttons.values()), 3)
        self.fav_label = label(choose.body, "Favorites", 9, T.DIM, True)
        self.fav_box = tk.Frame(choose.body, bg=T.SURFACE)

        self.custom_label = label(choose.body, "Custom", 9, T.DIM, True)
        self.custom_label.pack(fill="x", pady=(px(14), px(4)))
        line = row_frame(choose.body)
        self.width_var, self.height_var = tk.StringVar(value=str(cfg["width"])), tk.StringVar(value=str(cfg["height"]))
        Field(line, self.width_var, width=6, align="center", mono_font=True).pack(side="left")
        label(line, "\u00d7", 12, T.DIM).pack(side="left", padx=px(10))
        Field(line, self.height_var, width=6, align="center", mono_font=True).pack(side="left")
        self.star = Button(line, "", self._favorite, kind="ghost", icon="star", small=True, tip="Save as favorite")
        self.star.pack(side="left", padx=px(8))
        self.hz_select = Select(line, [0], 0, self._hz_pick, labels=["Auto Hz"], width=120)
        self.hz_select.pack(side="right")
        self.aspect_label = label(choose.body, "", 11, T.A2, True)
        self.aspect_label.pack(fill="x", pady=(px(8), px(10)))
        self.width_var.trace_add("write", lambda *_a: self.update_aspect())
        self.height_var.trace_add("write", lambda *_a: self.update_aspect())
        self.confirm_var = tk.BooleanVar(value=cfg["confirm"])
        Toggle(choose.body, "Auto-revert after 10 seconds unless I confirm", self.confirm_var, self._confirm,
               "Recommended: a wrong mode can never leave you stuck.").pack(fill="x")
        Button(choose.body, "Test and apply", self.apply, kind="primary", icon="check").pack(fill="x", pady=(px(14), 0))

        stretch = self.card("Stretched scaling", "Fill the screen with a 4:3 or lower resolution instead of black bars.", col=1)
        self.stretch_badge = Badge(stretch.actions, "CHECKING")
        self.stretch_badge.pack()
        self.stretch_var = tk.BooleanVar(value=False)
        self.stretch_toggle = Toggle(stretch.body, "Stretch the image to fill the screen", self.stretch_var,
                                     lambda: app.toggle_scaling(self.stretch_var.get()),
                                     "Applied right away and again after every resolution change.")
        self.stretch_toggle.pack(fill="x")
        self.diagram = ScalingDiagram(stretch.body)
        self.diagram.pack(fill="x", pady=(px(16), 0))
        self.stretch_info = note(stretch.body, "", T.A2, 10)
        self.stretch_info.pack(fill="x", pady=(px(8), 0))
        self.scaling_status = note(stretch.body, "", T.MUTED)
        self.scaling_status.pack(fill="x", pady=(px(6), 0))
        note(stretch.body, "Stretching widens the picture so targets look bigger. Only a Windows display "
                           "setting changes; no game file or process is touched.", T.DIM).pack(fill="x", pady=(px(8), 0))

        blocked = self.card("If your driver blocks stretching", col=1)
        for tip in ("NVIDIA: NVIDIA App > System > Displays. Scaling: Full-screen, performed on the GPU.",
                    "AMD: Adrenalin > display settings. GPU Scaling on, Scaling Mode: Full panel.",
                    "Intel: Intel Graphics Software > Display. Scaling Mode: GPU Scaling, then Stretched.",
                    "Menu names change between driver versions. Some games need the same resolution in their own video menu."):
            note(blocked.body, "\u2022  " + tip, T.MUTED).pack(fill="x", pady=px(3))

        notes = self.card("My notes", col=1)
        self.notes = tk.Text(notes.body, height=4, bg=T.SURFACE2, fg=T.TEXT, insertbackground=T.A1, relief="flat",
                             wrap="word", font=font(10), padx=px(10), pady=px(8), highlightthickness=1,
                             highlightbackground=T.BORDER, highlightcolor=T.A1)
        self.notes.insert("1.0", cfg["notes"])
        self.notes.pack(fill="x")
        self.notes.bind("<KeyRelease>", lambda _e: self._save_notes())
        app.on("display", self.refresh)
        self.update_aspect()
        self.rebuild_favorites()

    def _stat(self, parent, title):
        cell = tk.Frame(parent, bg=T.SURFACE2, padx=px(12), pady=px(10))
        cell.pack(side="left", fill="x", expand=True, padx=(0, px(8)) if title == "CURRENT" else 0)
        label(cell, title, 8, T.DIM, True, bg=T.SURFACE2).pack(fill="x")
        value = label(cell, "", 10, T.TEXT, True, bg=T.SURFACE2)
        value.pack(fill="x")
        return value

    def _save_notes(self):
        self.app.config["resolution"]["notes"] = self.notes.get("1.0", "end-1c")
        self.app.schedule_save()

    def _confirm(self):
        self.app.config["resolution"]["confirm"] = self.confirm_var.get()
        self.app.schedule_save()

    def select(self, width, height):
        self.width_var.set(str(width))
        self.height_var.set(str(height))

    def _detected_pick(self, size):
        self.select(*size)

    def _hz_pick(self, hz):
        self.app.config["resolution"]["refresh"] = hz
        self.app.schedule_save()

    def entered(self):
        try:
            width, height = int(self.width_var.get()), int(self.height_var.get())
        except ValueError:
            return None
        return (width, height) if 320 <= width <= 16384 and 200 <= height <= 16384 else None

    def update_aspect(self):
        size = self.entered()
        for preset, button in self.preset_buttons.items():
            button.set_selected(preset == size)
        if size is None:
            self.aspect_label.configure(text="Enter a valid width and height.")
            self.stretch_info.configure(text="")
            return
        res = self.app.config["resolution"]
        res["width"], res["height"] = size
        self.app.schedule_save()
        self.aspect_label.configure(text=f"Aspect ratio  {aspect_text(*size)}")
        rates = sorted({hz for w, h, hz in self.modes if (w, h) == size}, reverse=True)
        self.hz_select.set_options([0] + rates, ["Auto Hz"] + [f"{r} Hz" for r in rates],
                                   res["refresh"] if res["refresh"] in rates else 0)
        if res["refresh"] not in rates:
            res["refresh"] = 0
        self.star.icon = "star_fill" if list(size) in res["favorites"] else "star"
        self.star.redraw()
        self.refresh_diagram()

    def refresh_diagram(self):
        size = self.entered()
        if size is None:
            return
        native = self.app.native_size or self.app.api.screen_size()
        self.diagram.show(size[0] / size[1], native[0] / native[1], self.stretch_var.get())
        self.stretch_info.configure(text=stretch_text(size[0], size[1], native))

    def _favorite(self):
        size = self.entered()
        if size:
            self.app.add_favorite_resolution(*size)

    def rebuild_favorites(self):
        for child in self.fav_box.winfo_children():
            child.destroy()
        favorites = self.app.config["resolution"]["favorites"]
        if not favorites:
            self.fav_label.pack_forget()
            self.fav_box.pack_forget()
            return
        self.fav_label.pack(fill="x", pady=(px(14), px(4)), before=self.custom_label)
        self.fav_box.pack(fill="x", before=self.custom_label)
        buttons = [Button(self.fav_box, f"\u2605 {w}\u00d7{h}", lambda a=w, b=h: self.select(a, b), small=True)
                   for w, h in favorites]
        grid_of(self.fav_box, buttons, 3)

    def apply(self):
        size = self.entered()
        if size is None:
            self.app.status("Enter a valid width and height first.", "warn")
            return
        self.app.config["_stretch_wanted"] = self.stretch_var.get() if self.stretch_toggle.enabled else None
        self.app.apply_resolution(*size, self.app.config["resolution"]["refresh"])

    def refresh(self, **_kw):
        app = self.app
        current, native = app.api.current_mode(), app.api.native_mode()
        self.cur_value.configure(text=f"{current[0]}\u00d7{current[1]} @ {current[2]} Hz" if current else "Unavailable")
        self.nat_value.configure(text=f"{native[0]}\u00d7{native[1]} @ {native[2]} Hz" if native else "Unavailable")
        if native:
            app.native_size = (native[0], native[1])
        value, error = app.api.scaling.current()
        if value is None:
            self.stretch_toggle.set_enabled(False)
            self.stretch_var.set(False)
            self.stretch_badge.set("UNAVAILABLE", T.WARN)
            self.scaling_status.configure(
                text=f"Windows would not report the scaling mode ({error}) Use your GPU software instead.", fg=T.WARN)
        else:
            on = value == ScalingControl.STRETCHED
            self.stretch_toggle.set_enabled(True)
            self.stretch_var.set(on)
            self.stretch_badge.set("STRETCHED" if on else "OFF", T.OK if on else T.MUTED)
            self.scaling_status.configure(
                text="Windows scaling mode right now: " + ScalingControl.NAMES.get(value, str(value)) + ".", fg=T.MUTED)
        self.rebuild_favorites()
        self.update_aspect()


# ================================================================ Boost
class BoostPage(Page):
    title = "Boost"
    subtitle = "Smoother games: a few safe, reversible Windows settings and a look at what is using your PC."
    OPTIONS = (
        ("power_plan", "High performance power plan",
         "Stops Windows from slowing your CPU to save power. The biggest win on laptops and Balanced desktops."),
        ("game_mode", "Windows Game Mode",
         "Asks Windows to favor your game over background tasks."),
        ("priority", "Raise priority of games in my game rules",
         "Touches the game's own process, so it is off by default. Check your game's anti-cheat rules first."),
    )

    def build(self):
        app = self.app
        main = self.card("Game boost", "Turn it on before you play. It is undone when you turn it off or quit.", col=0)
        self.badge = Badge(main.actions, "OFF", T.DIM)
        self.badge.pack()
        self.boost_var = tk.BooleanVar(value=app.boost.active)
        Toggle(main.body, "Game boost", self.boost_var, lambda: app.toggle_boost(self.boost_var.get()),
               f"{app.hotkey_text('boost')} from anywhere. You can also tie it to a game in Games > Game rules.").pack(fill="x")
        divider(main.body, px(12))
        self.option_vars = {}
        for key, text, hint in self.OPTIONS:
            var = tk.BooleanVar(value=app.config["boost"][key])
            self.option_vars[key] = var
            Toggle(main.body, text, var, lambda k=key: app.set_boost_option(k, self.option_vars[k].get()),
                   hint).pack(fill="x", pady=(0, px(10)))
        self.result_box = tk.Frame(main.body, bg=T.SURFACE)
        self.result_box.pack(fill="x")

        know = self.card("Good to know", col=0)
        for text in (
                "Boost cannot raise FPS beyond what your hardware can do. Expect steadier frame times, not magic.",
                "The biggest gains usually come from closing heavy apps, the High performance plan on laptops, "
                "and current graphics drivers.",
                "Ray Color never reads or writes game memory or game files. If Ray Color is closed unexpectedly, "
                "the next start puts your power plan back."):
            note(know.body, text, T.MUTED, 10).pack(fill="x", pady=(0, px(8)))

        load = self.card("Live load", "How busy your PC is right now.", col=1)
        self.cpu = Meter(load.body, "CPU")
        self.cpu.pack(fill="x", pady=(0, px(10)))
        self.ram = Meter(load.body, "Memory")
        self.ram.pack(fill="x")

        apps = self.card("Heavy background apps",
                         "The biggest memory users. Close asks an app to quit politely, so save your work first.", col=1)
        Button(apps.actions, "Refresh", self.refresh_apps, kind="ghost", small=True, icon="reset").pack()
        self.apps_box = tk.Frame(apps.body, bg=T.SURFACE)
        self.apps_box.pack(fill="x")
        note(self.apps_box, "Press Refresh to look.", T.DIM).pack(fill="x")
        app.on("boost", self.refresh)
        self.refresh()
        self._scanned = False
        self._tick()

    def refresh(self, **_kw):
        app = self.app
        self.boost_var.set(app.boost.active)
        for key, var in self.option_vars.items():
            var.set(app.config["boost"][key])
        self.badge.set("ON" if app.boost.active else "OFF", T.OK if app.boost.active else T.DIM)
        for child in self.result_box.winfo_children():
            child.destroy()
        lines = [("\u2713  " + text, T.OK) for text in app.boost.applied]
        lines += [("!  " + text, T.WARN) for text in app.boost.problems]
        lines += [("\u2713  Priority raised: " + ", ".join(app.boost.prioritized), T.OK)] if app.boost.prioritized else []
        for text, color in lines:
            label(self.result_box, text, 10, color).pack(fill="x", pady=1)

    def _tick(self):
        try:
            if self.scroll.winfo_ismapped():
                self.cpu.set(self.app.load_meter.cpu_percent())
                percent, used, total = self.app.load_meter.memory()
                self.ram.set(percent, f"{used:.1f} of {total:.1f} GB")
                if not self._scanned:
                    self._scanned = True
                    self.refresh_apps()
            self.scroll.after(1000, self._tick)
        except tk.TclError:
            pass                      # the page was rebuilt

    def refresh_apps(self):
        for child in self.apps_box.winfo_children():
            child.destroy()
        rows = heavy_apps(8, keep=self.app._own_exes())
        if not rows:
            note(self.apps_box, "Nothing to show right now.", T.DIM).pack(fill="x")
            return
        for exe, count, megabytes in rows:
            card = Card(self.apps_box, pad=10, radius=14, surface=T.SURFACE2)
            card.pack(fill="x", pady=px(4))
            line = tk.Frame(card.body, bg=T.SURFACE2)
            line.pack(fill="x")
            texts = tk.Frame(line, bg=T.SURFACE2)
            texts.pack(side="left", fill="x", expand=True)
            label(texts, exe, 10, T.TEXT, True, bg=T.SURFACE2).pack(fill="x")
            detail = f"{megabytes:,} MB" + (f"  \u00b7  {count} processes" if count > 1 else "")
            label(texts, detail, 9, T.MUTED, bg=T.SURFACE2).pack(fill="x")
            Button(line, "Close", lambda e=exe: self._close(e), kind="danger", small=True).pack(side="right")

    def _close(self, exe):
        self.app.close_background_app(exe)
        self.scroll.after(1500, self.refresh_apps)


# ================================================================ Profiles

class ProfilesPage(Page):
    title, subtitle = "Profiles", "Save crosshair and color setups, switch with the profile hotkey, share as a code."

    def build(self):
        app = self.app
        save = self.card("Save current setup", "Stores your crosshair, colors and vibrance under a name.", col=0)
        line = row_frame(save.body)
        self.name_var = tk.StringVar()
        field = Field(line, self.name_var, width=20, on_enter=self._save)
        field.pack(side="left", fill="x", expand=True)
        Button(line, "Save profile", self._save, kind="primary", icon="plus").pack(side="left", padx=(px(10), 0))
        self.mine = self.card("Your profiles", col=0)
        self.mine_box = tk.Frame(self.mine.body, bg=T.SURFACE)
        self.mine_box.pack(fill="x")

        self.starters = self.card("Starter profiles", "Ready-made setups. Apply one, or save a tweaked copy.", col=1)
        self.starter_box = tk.Frame(self.starters.body, bg=T.SURFACE)
        self.starter_box.pack(fill="x")
        share = self.card("Import a share code", "Paste a code that starts with RAY1-.", col=1)
        self.code_var = tk.StringVar()
        Field(share.body, self.code_var, width=24, mono_font=True, on_enter=self._import).pack(fill="x")
        line = row_frame(share.body, pady=(px(10), 0))
        Button(line, "Import", self._import, kind="primary", icon="download").pack(side="left")
        Button(line, "Paste", self._paste, kind="ghost").pack(side="left", padx=px(6))
        app.on("profiles", self.refresh)
        app.on("crosshair", lambda **_k: None)

    def _save(self):
        if self.app.save_profile(self.name_var.get()):
            self.name_var.set("")

    def _import(self):
        if self.app.import_code(self.code_var.get()):
            self.code_var.set("")

    def _paste(self):
        try:
            self.code_var.set(self.app.root.clipboard_get())
        except tk.TclError:
            pass

    def _row(self, parent, name):
        app = self.app
        profile = app.get_profile(name)
        card = Card(parent, pad=12, radius=12, surface=T.SURFACE2)
        card.pack(fill="x", pady=px(6))
        line = tk.Frame(card.body, bg=T.SURFACE2)
        line.pack(fill="x")
        art = Tile(line, "", lambda: app.apply_profile(name),
                   crosshair_painter(lambda p=profile: dict(core.DEFAULT_CONFIG["crosshair"], **p["crosshair"])),
                   height=56)
        art.configure(width=px(56))
        art.pack(side="left", padx=(0, px(12)))
        art.set_selected(app.config["ui"]["active_profile"] == name)
        texts = tk.Frame(line, bg=T.SURFACE2)
        texts.pack(side="left", fill="x", expand=True)
        label(texts, name, 11, T.TEXT, True, bg=T.SURFACE2).pack(fill="x")
        a, b = profile_summary(profile)
        label(texts, a, 9, T.MUTED, bg=T.SURFACE2).pack(fill="x")
        label(texts, b, 9, T.DIM, bg=T.SURFACE2).pack(fill="x")
        tools = tk.Frame(line, bg=T.SURFACE2)
        tools.pack(side="right")
        top = tk.Frame(tools, bg=T.SURFACE2)
        top.pack(anchor="e")
        active = app.config["ui"]["active_profile"] == name
        Button(top, "Active" if active else "Apply", lambda: app.apply_profile(name),
               kind="secondary" if active else "primary", small=True).pack(side="left")
        bottom = tk.Frame(tools, bg=T.SURFACE2)
        bottom.pack(anchor="e", pady=(px(6), 0))
        is_default = app.config["ui"]["default_profile"] == name
        Button(bottom, "", lambda: app.set_default_profile(name), kind="ghost", small=True,
               icon="star_fill" if is_default else "star",
               tip="Applied at launch" if is_default else "Apply at launch").pack(side="left")
        Button(bottom, "", lambda: app.copy_profile_code(name), kind="ghost", small=True, icon="copy",
               tip="Copy share code").pack(side="left")
        if not app.is_builtin(name):
            Button(bottom, "", lambda: app.ask_delete_profile(name), kind="ghost", small=True, icon="trash",
                   tip="Delete").pack(side="left")

    def refresh(self, **_kw):
        app = self.app
        for box in (self.mine_box, self.starter_box):
            for child in box.winfo_children():
                child.destroy()
        mine = list(app.config["profiles"])
        if not mine:
            note(self.mine_box, "Nothing saved yet. Set up a crosshair and colors, give it a name above, "
                                "and press Save profile.", T.DIM).pack(fill="x")
        for name in mine:
            self._row(self.mine_box, name)
        for name in core.BUILTIN_PROFILES:
            if name not in app.config["profiles"]:
                self._row(self.starter_box, name)


# ================================================================ Tools

class ToolsPage(Page):
    title, subtitle = "Tools", "Sensitivity converter, calibration screens and system details."

    def build(self):
        app = self.app
        auto = app.config["automation"]
        patterns = self.card("Test patterns", "Full-screen calibration images. Left/Right switches, Esc closes.", col=0)
        grid = tk.Frame(patterns.body, bg=T.SURFACE)
        grid.pack(fill="x")
        tiles = []
        for name in PATTERNS:
            tiles.append(Tile(grid, name, lambda n=name: app.open_pattern(n), self._pattern_painter(name), height=78))
        grid_of(grid, tiles, 3)

        train = self.card("Warm-up tests", "Two quick tests to get your hands going. Your bests are saved.", col=0)
        self.train_note = tk.Frame(train.body, bg=T.SURFACE)
        self.train_note.pack(fill="x", pady=(0, px(12)))
        line = row_frame(train.body)
        Button(line, "Reaction test", lambda: app.open_trainer("reaction"), icon="bolt").pack(side="left")
        Button(line, "Click speed test", lambda: app.open_trainer("cps"), icon="bolt").pack(side="left", padx=px(8))
        self._train_refresh()
        app.on("trainer", lambda **_kw: self._train_refresh())

        sens = self.card("Sensitivity converter",
                         "Keep the same turn distance when you switch games.", col=1)
        cfg = app.config["sensitivity"]
        self.dpi_var, self.sens_var = tk.StringVar(value=str(cfg["dpi"])), tk.StringVar(value=f"{cfg['sens']:g}")
        self.yaw_var = tk.StringVar(value=f"{cfg['yaw']:g}")
        fields = tk.Frame(sens.body, bg=T.SURFACE)
        fields.pack(fill="x")
        fields.columnconfigure((0, 1), weight=1, uniform="sens")
        for column, (caption, var) in enumerate((("Mouse DPI", self.dpi_var), ("In-game sensitivity", self.sens_var))):
            cell = tk.Frame(fields, bg=T.SURFACE)
            cell.grid(row=0, column=column, sticky="ew", padx=(0 if column == 0 else px(6), px(6) if column == 0 else 0))
            label(cell, caption, 9, T.DIM, True).pack(fill="x", pady=(0, px(4)))
            Field(cell, var, width=8).pack(fill="x")
        names = list(sensitivity.GAMES) + ["Custom"]
        game = cfg["game"] if cfg["game"] in names else names[0]
        cell = tk.Frame(fields, bg=T.SURFACE)
        cell.grid(row=1, column=0, sticky="ew", padx=(0, px(6)), pady=(px(12), 0))
        label(cell, "Game", 9, T.DIM, True).pack(fill="x", pady=(0, px(4)))
        self.game_select = Select(cell, names, game, self._game_picked, width=170)
        self.game_select.pack(fill="x")
        cell = tk.Frame(fields, bg=T.SURFACE)
        cell.grid(row=1, column=1, sticky="ew", padx=(px(6), 0), pady=(px(12), 0))
        label(cell, "Degrees per mouse count (yaw)", 9, T.DIM, True).pack(fill="x", pady=(0, px(4)))
        Field(cell, self.yaw_var, width=8).pack(fill="x")
        for var in (self.dpi_var, self.sens_var, self.yaw_var):
            var.trace_add("write", lambda *_: self._sens_update())
        self.sens_result = tk.Frame(sens.body, bg=T.SURFACE)
        self.sens_result.pack(fill="x", pady=(px(16), 0))
        line = row_frame(sens.body, pady=(px(12), 0))
        Button(line, "Copy results", self._sens_copy, icon="copy").pack(side="left")
        note(sens.body, "Yaw values are the ones the community publishes and can change in game patches. "
                        "Check one result in-game; edit the yaw box if a game differs.",
             T.DIM).pack(fill="x", pady=(px(10), 0))
        self._sens_update()

        system = self.card("System", "What Ray Color found on this PC.", col=1)
        self.info_box = tk.Frame(system.body, bg=T.SURFACE)
        self.info_box.pack(fill="x")
        line = row_frame(system.body, pady=(px(14), 0))
        Button(line, "Copy diagnostics", lambda: app.copy_text(app.diagnostics(), "Diagnostics copied."), icon="copy").pack(side="left")
        Button(line, "Open settings folder", self._open_folder, kind="ghost", icon="folder").pack(side="left", padx=px(6))

    def _train_refresh(self):
        rec = self.app.config["trainer"]
        for child in self.train_note.winfo_children():
            child.destroy()
        reaction = f"{rec['reaction_best']} ms" if rec["reaction_best"] else "not played yet"
        clicks = f"{rec['cps_best']:g} clicks/s" if rec["cps_best"] else "not played yet"
        for caption, value in (("Best reaction time", reaction), ("Best click speed", clicks)):
            row = tk.Frame(self.train_note, bg=T.SURFACE)
            row.pack(fill="x", pady=px(3))
            label(row, caption, 10, T.MUTED).pack(side="left")
            label(row, value, 10, T.TEXT, True).pack(side="right")

    def _game_picked(self, name):
        if name in sensitivity.GAMES:
            self.yaw_var.set(f"{sensitivity.GAMES[name]:g}")
        self.app.config["sensitivity"]["game"] = name
        self._sens_update()

    def _sens_values(self):
        parse = sensitivity.parse_number
        return parse(self.dpi_var.get()), parse(self.sens_var.get()), parse(self.yaw_var.get())

    def _sens_update(self):
        dpi, sens, yaw = self._sens_values()
        for child in self.sens_result.winfo_children():
            child.destroy()
        cm = sensitivity.cm_per_360(dpi, sens, yaw) if None not in (dpi, sens, yaw) else None
        if cm is None:
            note(self.sens_result, "Enter a DPI (100 to 32000), a sensitivity and a yaw to see results.",
                 T.WARN).pack(fill="x")
            return
        cfg = self.app.config["sensitivity"]
        cfg.update(dpi=int(dpi), sens=sens, yaw=yaw)
        self.app.schedule_save()
        head = tk.Frame(self.sens_result, bg=T.SURFACE)
        head.pack(fill="x")
        label(head, f"{cm:.1f} cm", 20, T.TEXT, True).pack(side="left")
        label(head, f"  per 360\u00b0   \u00b7   {cm / 2.54:.1f} in   \u00b7   eDPI {dpi * sens:,.0f}", 10,
              T.MUTED).pack(side="left", pady=(px(8), 0))
        divider(self.sens_result, px(10))
        for name, value in sensitivity.convert(dpi, sens, yaw):
            row = tk.Frame(self.sens_result, bg=T.SURFACE)
            row.pack(fill="x", pady=px(3))
            label(row, name, 10, T.MUTED).pack(side="left")
            label(row, sensitivity.format_sens(value), 11, T.TEXT, True).pack(side="right")

    def _sens_copy(self):
        dpi, sens, yaw = self._sens_values()
        if None in (dpi, sens, yaw) or sensitivity.cm_per_360(dpi, sens, yaw) is None:
            self.app.status("Enter valid numbers first.", "warn", toast=True)
            return
        lines = [f"{dpi:g} DPI, sensitivity {sens:g}: {sensitivity.cm_per_360(dpi, sens, yaw):.1f} cm per 360"]
        lines += [f"{name}: {sensitivity.format_sens(value)}" for name, value in sensitivity.convert(dpi, sens, yaw)]
        self.app.copy_text("\n".join(lines), "Sensitivity results copied.")

    def _pattern_painter(self, name):
        def paint(canvas, cx, cy, w, h):
            x0, x1, y0, y1 = cx - w * 0.36, cx + w * 0.36, cy - h * 0.3, cy + h * 0.3
            if name in ("Black level", "White level"):
                base = 0 if name == "Black level" else 220
                for i in range(8):
                    v = base + i * 4
                    canvas.create_rectangle(x0 + i * (x1 - x0) / 8, y0, x0 + (i + 1) * (x1 - x0) / 8, y1,
                                            fill="#%02x%02x%02x" % (v, v, v), width=0)
            elif name == "Gradient":
                gradient_h(canvas, x0, y0, x1, y1, "#000000", "#FFFFFF", r=px(4), step=3)
            elif name == "Color bars":
                for i, col in enumerate(("#FFFFFF", "#FFFF00", "#00FFFF", "#00FF00", "#FF00FF", "#FF0000", "#0000FF")):
                    canvas.create_rectangle(x0 + i * (x1 - x0) / 7, y0, x0 + (i + 1) * (x1 - x0) / 7, y1, fill=col, width=0)
            elif name == "Gamma check":
                canvas.create_rectangle(x0, y0, x1, y1, fill="#808080", width=0)
                for y in range(int(y0), int(y1), 2):
                    canvas.create_line(x0, y, (x0 + x1) / 2, y, fill="#FFFFFF")
            elif name == "Geometry":
                r = (y1 - y0) / 2
                canvas.create_oval(cx - r, cy - r, cx + r, cy + r, outline=T.TEXT, width=2)
                canvas.create_rectangle(cx - r * 0.7, cy - r * 0.7, cx + r * 0.7, cy + r * 0.7, outline=T.A2, width=2)
            else:
                for i, col in enumerate(("#FF0000", "#00FF00", "#0000FF")):
                    canvas.create_rectangle(x0 + i * (x1 - x0) / 3, y0, x0 + (i + 1) * (x1 - x0) / 3, y1, fill=col, width=0)
        return paint

    def _open_folder(self):
        try:
            os.startfile(str(core.APP_DIR))
        except (AttributeError, OSError):
            self.app.status("Could not open the folder.", "warn")

    def refresh(self, **_kw):
        app = self.app
        for child in self.info_box.winfo_children():
            child.destroy()
        monitors = app.api.monitors()
        scaling, _err = app.api.scaling.current()
        backend = {VibranceControl.NVIDIA: "NVIDIA driver", VibranceControl.WINDOWS: "Windows software effect",
                   None: "Not available"}[app.vibrance.backend]
        rows = [("Monitors", ", ".join(f"{m[2]}\u00d7{m[3]}" + (" (main)" if m[4] else "") for m in monitors)),
                ("Display scaling", f"{theme._SCALE:.0%}"),
                ("Scaling mode", ScalingControl.NAMES.get(scaling, "Unknown")),
                ("Vibrance", backend), ("Gamma control", "Available" if app.original_ramp else "Blocked"),
                ("Tray icon", "Yes" if app.tray_ok else "No"), ("Version", core.APP_VERSION)]
        for key, value in rows:
            line = tk.Frame(self.info_box, bg=T.SURFACE)
            line.pack(fill="x", pady=px(6))
            label(line, key, 10, T.MUTED).pack(side="left")
            label(line, value, 10, T.TEXT, True).pack(side="right")
            divider(self.info_box)


# ================================================================ Settings

class SettingsPage(Page):
    title, subtitle = "Settings", "Appearance, behavior, your data and a few safety notes."

    def build(self):
        app, ui = self.app, self.app.config["ui"]
        look = self.card("Appearance", "Pick an accent. The interface rebuilds instantly.", col=0)
        grid = tk.Frame(look.body, bg=T.SURFACE)
        grid.pack(fill="x")
        tiles = []
        for name, (a, b, _on) in theme.ACCENTS.items():
            tile = Tile(grid, name, lambda n=name: app.set_accent(n), self._accent_painter(a, b), height=72)
            tile.set_selected(name == ui["accent"])
            tiles.append(tile)
        grid_of(grid, tiles, 3)
        label(look.body, "Background", 9, T.DIM, True).pack(fill="x", pady=(px(16), px(4)))
        Segmented(look.body, core.SURFACE_NAMES, ui["surface"], app.set_surface).pack(anchor="w")
        note(look.body, "Classic is the original warm dark. Midnight is a cooler blue-black.",
             T.DIM).pack(fill="x", pady=(px(6), 0))
        label(look.body, "Interface size", 9, T.DIM, True).pack(fill="x", pady=(px(16), px(4)))
        zooms = ("90%", "100%", "115%", "130%")
        current = min(zooms, key=lambda z: abs(int(z[:-1]) - ui.get("zoom", 100)))
        Segmented(look.body, zooms, current, lambda t: app.set_zoom(int(t[:-1]))).pack(anchor="w")
        self.anim_var = tk.BooleanVar(value=ui["animations"])
        Toggle(look.body, "Animations", self.anim_var, lambda: app.set_animations(self.anim_var.get()),
               "Turns off automatically when Windows animation effects are disabled.").pack(fill="x", pady=(px(16), 0))

        icon = self.card("App icon", "Shown in the title bar, taskbar and tray, and as the logo here.", col=0)
        grid = tk.Frame(icon.body, bg=T.SURFACE)
        grid.pack(fill="x")
        tiles = []
        for name in icons.STYLES:
            tile = Tile(grid, name, lambda n=name: app.set_icon_style(n),
                        lambda canvas, cx, cy, w, h, n=name: draw_logo(canvas, cx, cy - px(6), px(40), style=n),
                        height=84)
            tile.set_selected(name == ui["icon"])
            tiles.append(tile)
        grid_of(grid, tiles, 4)
        row = tk.Frame(icon.body, bg=T.SURFACE)
        row.pack(fill="x", pady=(px(12), 0))
        Button(row, "Use my own image", app.choose_custom_icon, icon="folder").pack(side="left")
        if ui["icon"] == "Custom":
            Badge(row, "CUSTOM ICON IN USE", T.OK).pack(side="left", padx=px(10))
        note(icon.body, "Pick an .ico, or a square .png up to 256 px. If the taskbar keeps the old icon, "
                        "restart Ray Color. The program file's own icon in Explorer does not change.",
             T.DIM).pack(fill="x", pady=(px(10), 0))

        behavior = self.card("Behavior", col=0)
        self.tray_var = tk.BooleanVar(value=ui["close_to_tray"])
        Toggle(behavior.body, "Close button hides to tray", self.tray_var, self._tray,
               "Keeps hotkeys, crosshair and colors running. Off: the X button quits.").pack(fill="x")
        divider(behavior.body, px(12))
        self.min_var = tk.BooleanVar(value=ui["start_minimized"])
        Toggle(behavior.body, "Start hidden in the tray", self.min_var, self._min).pack(fill="x")
        divider(behavior.body, px(12))
        self.auto_var = tk.BooleanVar(value=core.autostart_enabled())
        Toggle(behavior.body, "Start with Windows", self.auto_var, self._autostart,
               "Adds a per-user startup entry. No administrator rights needed.").pack(fill="x")
        divider(behavior.body, px(12))
        self.osd_var = tk.BooleanVar(value=ui["osd"])
        Toggle(behavior.body, "Show shortcut notices on screen", self.osd_var,
               lambda: app.set_osd(self.osd_var.get()),
               "A small message over your game when you use a shortcut while Ray Color is in the background.").pack(fill="x")
        divider(behavior.body, px(12))
        self.color_var = tk.BooleanVar(value=app.config["color"]["apply_on_start"])
        Toggle(behavior.body, "Apply saved colors at launch", self.color_var,
               lambda: app.set_apply_on_start(self.color_var.get())).pack(fill="x")

        data = self.card("Your data", "Everything lives in one JSON file next to the app or in %APPDATA%.", col=0)
        grid = tk.Frame(data.body, bg=T.SURFACE)
        grid.pack(fill="x")
        grid_of(grid, [Button(grid, "Export settings", app.export_settings, icon="upload"),
                       Button(grid, "Import settings", app.import_settings, icon="download"),
                       Button(grid, "Open folder", self._folder, icon="folder"),
                       Button(grid, "Reset settings", app.ask_reset_settings, kind="danger", icon="reset")], 2)

        self.backup_card = self.card("Automatic backups", "A copy of your settings is kept each time Ray Color "
                                     "starts, and before an import or reset.", col=0)
        self._fill_backups()

        keys = self.card("Keyboard shortcuts", "Every shortcut is Ctrl+Alt plus a key you choose.", col=1)
        self.key_selects = {}
        for _ident, (name, text, _default) in hotkeys.ACTIONS.items():
            line = tk.Frame(keys.body, bg=T.SURFACE)
            line.pack(fill="x", pady=px(4))
            label(line, text, 10, T.MUTED).pack(side="left")
            sel = Select(line, hotkeys.KEY_NAMES, app.config["hotkeys"][name],
                         lambda key, n=name: self._set_key(n, key), width=96, height=32)
            sel.pack(side="right")
            self.key_selects[name] = sel
            label(line, "Ctrl+Alt+", 9, T.DIM).pack(side="right", padx=(0, px(8)))
        for combo, text in app.HOTKEY_HELP[-2:]:
            line = tk.Frame(keys.body, bg=T.SURFACE)
            line.pack(fill="x", pady=px(5))
            kbd(line, combo).pack(side="left")
            label(line, text, 10, T.MUTED).pack(side="left", padx=px(12))
        Button(keys.body, "Reset shortcuts", app.reset_hotkeys, kind="ghost", small=True,
               icon="reset").pack(anchor="w", pady=(px(10), 0))
        note(keys.body, "If another program owns a shortcut, Ray Color keeps the old one and tells you. "
                        "Windows may block global hotkeys while an app running as administrator has focus.",
             T.DIM).pack(fill="x", pady=(px(10), 0))

        about = self.card("Safety and about", col=1)
        note(about.body, core.DISCLAIMER, T.MUTED, 10).pack(fill="x")
        note(about.body, "Ray Color does not read or write game memory, inject DLLs, hook DirectX or Vulkan, "
                         "simulate input or modify game files. Raising a game's priority on the Boost page is optional and off "
                         "by default. Nothing here is a guarantee against anti-cheat action.",
             T.DIM).pack(fill="x", pady=(px(10), 0))
        label(about.body, f"Ray Color {core.APP_VERSION}", 10, T.TEXT, True).pack(fill="x", pady=(px(14), 0))

        trouble = self.card("Troubleshooting", col=1)
        for tip in ("Colors do not change: turn off HDR and check Night light, f.lux and GPU color settings. Remote desktop blocks gamma.",
                    "'Windows refused those values': use milder settings; Windows limits how far the ramp can move.",
                    f"Screen stuck on a bad mode: press {app.hotkey_text('native')} or wait for the countdown.",
                    "Multiple monitors: color features act on the primary monitor."):
            note(trouble.body, "\u2022  " + tip, T.MUTED).pack(fill="x", pady=px(3))

    def _accent_painter(self, a, b):
        def paint(canvas, cx, cy, w, h):
            gradient_h(canvas, cx - px(22), cy - px(14), cx + px(22), cy + px(14), a, b, r=px(8), step=2)
        return paint

    def _tray(self):
        self.app.config["ui"]["close_to_tray"] = self.tray_var.get()
        self.app.schedule_save()

    def _min(self):
        self.app.config["ui"]["start_minimized"] = self.min_var.get()
        self.app.schedule_save()

    def _autostart(self):
        if not self.app.set_autostart(self.auto_var.get()):
            self.auto_var.set(core.autostart_enabled())

    def _set_key(self, name, key):
        error = self.app.set_hotkey(name, key)
        if error:
            self.key_selects[name].set(self.app.config["hotkeys"][name])
            self.app.status(error, "warn")

    def _fill_backups(self):
        body = self.backup_card.body
        for child in body.winfo_children():
            child.destroy()
        items = self.app.backup_list()
        if not items:
            note(body, "No backups yet. The first one appears the next time Ray Color starts.",
                 T.DIM).pack(fill="x")
            return
        for text, path in items:
            line = tk.Frame(body, bg=T.SURFACE)
            line.pack(fill="x", pady=px(4))
            label(line, text, 10, T.TEXT).pack(side="left")
            Button(line, "Restore", lambda p=path: self.app.restore_backup(p), kind="ghost",
                   small=True, icon="download").pack(side="right")

    def _folder(self):
        try:
            os.startfile(str(core.APP_DIR))
        except (AttributeError, OSError):
            self.app.status("Could not open the folder.", "warn")
