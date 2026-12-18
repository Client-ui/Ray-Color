"""Two small warm-up tests: reaction time and click speed. Each is a window you click in; the
best results are kept in your settings."""

import random
import time
import tkinter as tk

from . import stats
from .theme import T, font, mix, px


class TrainerWindow(tk.Toplevel):
    def __init__(self, app, kind):
        super().__init__(app.root)
        self.app, self.kind = app, kind
        self.title("Reaction test" if kind == "reaction" else "Click speed test")
        self.configure(bg=T.BG)
        width, height = px(780), px(500)
        x = (self.winfo_screenwidth() - width) // 2
        y = (self.winfo_screenheight() - height) // 3
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.minsize(px(520), px(360))
        self.canvas = tk.Canvas(self, bg=T.BG, highlightthickness=0, bd=0, cursor="hand2")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", lambda _e: self.click())
        self.bind("<space>", lambda _e: self.click())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.canvas.bind("<Configure>", lambda _e: self.redraw())
        self.after_id = None
        self.bind("<Destroy>", self._cancel, add="+")
        self.reset()
        self.focus_force()

    # ------------------------------------------------------------ shared drawing
    def show(self, background, title, subtitle="", hint=""):
        self._frame = (background, title, subtitle, hint)
        self.redraw()

    def redraw(self):
        background, title, subtitle, hint = self._frame
        c = self.canvas
        c.configure(bg=background)
        c.delete("all")
        w, h = max(c.winfo_width(), px(300)), max(c.winfo_height(), px(200))
        c.create_text(w / 2, h * 0.40, text=title, fill=T.TEXT, font=font(34, True), width=w - px(60),
                      justify="center")
        if subtitle:
            c.create_text(w / 2, h * 0.58, text=subtitle, fill=mix(T.TEXT, background, 0.25),
                          font=font(13), width=w - px(80), justify="center")
        best = self._best_text()
        c.create_text(w / 2, h - px(26), text=(hint + "   \u00b7   " if hint else "") + best +
                      "   \u00b7   Esc closes", fill=mix(T.TEXT, background, 0.45), font=font(10))

    def _cancel(self, *_args):
        if self.after_id:
            try:
                self.after_cancel(self.after_id)
            except tk.TclError:
                pass
            self.after_id = None

    def _records(self):
        return self.app.config["trainer"]

    def _best_text(self):
        rec = self._records()
        if self.kind == "reaction":
            return f"Best: {rec['reaction_best']} ms" if rec["reaction_best"] else "No record yet"
        return f"Best: {rec['cps_best']:g} clicks/s" if rec["cps_best"] else "No record yet"

    def reset(self):
        self._cancel()
        getattr(self, f"_{self.kind}_reset")()

    def click(self):
        getattr(self, f"_{self.kind}_click")()

    # ------------------------------------------------------------ reaction time
    def _reaction_reset(self):
        self.state, self.times = "idle", []
        self.show(T.SURFACE, "Reaction test",
                  f"Click to start. When the screen turns green, click as fast as you can. {stats.ROUNDS} rounds.")

    def _reaction_click(self):
        if self.state in ("idle", "between", "early"):
            self.state = "wait"
            self.show(mix(T.BG, T.ERROR, 0.40), "Wait for green...", "", f"Round {len(self.times) + 1} of {stats.ROUNDS}")
            self.after_id = self.after(int(random.uniform(1500, 4200)), self._reaction_go)
        elif self.state == "wait":
            self._cancel()
            self.state = "early"
            self.show(mix(T.BG, T.WARN, 0.35), "Too soon", "Wait for the green screen. Click to try this round again.")
        elif self.state == "go":
            ms = (time.perf_counter() - self.t0) * 1000
            self.times.append(ms)
            if len(self.times) < stats.ROUNDS:
                self.state = "between"
                self.show(T.SURFACE, f"{round(ms)} ms", "Click for the next round.",
                          f"Round {len(self.times)} of {stats.ROUNDS} done")
            else:
                self._reaction_finish()
        elif self.state == "done":
            self.reset()
            self._reaction_click()

    def _reaction_go(self):
        self.after_id = None
        self.state = "go"
        self.show(mix(T.BG, T.OK, 0.55), "CLICK!")
        self.canvas.update_idletasks()
        self.t0 = time.perf_counter()

    def _reaction_finish(self):
        average, best = stats.summarize(self.times)
        rec = self._records()
        record = stats.better_reaction(rec["reaction_best"], best)
        new_record = record != rec["reaction_best"]
        rec["reaction_best"] = record
        self.app.schedule_save()
        self.app.emit("trainer")
        self.state = "done"
        self.show(T.SURFACE, f"{average} ms average",
                  f"Fastest round: {best} ms." + ("  New personal best!" if new_record else "") +
                  "  Click to play again. This includes your monitor and mouse delay, not only you.")

    # ------------------------------------------------------------ click speed
    DURATION = 5.0

    def _cps_reset(self):
        self.state, self.count, self.ready_at = "idle", 0, 0.0
        self.show(T.SURFACE, "Click speed test",
                  f"Click to start, then click as fast as you can for {self.DURATION:g} seconds.")

    def _cps_click(self):
        now = time.perf_counter()
        if self.state == "idle":
            self.state, self.count, self.t0 = "run", 1, now
            self._cps_tick()
        elif self.state == "run":
            self.count += 1
            self._cps_draw()
        elif self.state == "done" and now >= self.ready_at:
            self.reset()
            self._cps_click()

    def _cps_tick(self):
        left = self.DURATION - (time.perf_counter() - self.t0)
        if left <= 0:
            self._cps_finish()
            return
        self._cps_draw()
        self.after_id = self.after(50, self._cps_tick)

    def _cps_draw(self):
        left = max(0.0, self.DURATION - (time.perf_counter() - self.t0))
        self.show(T.SURFACE, f"{self.count}", f"{left:0.1f} s left. Keep clicking.")

    def _cps_finish(self):
        self.after_id = None
        value = stats.clicks_per_second(self.count, self.DURATION)
        rec = self._records()
        record = stats.better_cps(rec["cps_best"], value)
        new_record = record != rec["cps_best"]
        rec["cps_best"] = record
        self.app.schedule_save()
        self.app.emit("trainer")
        self.state, self.ready_at = "done", time.perf_counter() + 0.7
        self.show(T.SURFACE, f"{value:g} clicks/s",
                  f"{self.count} clicks in {self.DURATION:g} seconds." + ("  New personal best!" if new_record else "")
                  + "  Click to try again.")
