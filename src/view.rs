//! The interface: theme, widgets and pages.
use crate::{vibrance, boost, colors, crosshair::{self, Cross, SHAPES}, display, keys, profiles, App, STYLES};
use eframe::egui::{self, pos2, vec2, Align2, Color32 as C, FontFamily, FontId, Rect, RichText, Sense, Stroke, StrokeKind};

const RED: C = C::from_rgb(225, 29, 72);
const FIRE: C = C::from_rgb(255, 122, 24);
const BG: C = C::from_rgb(13, 8, 10);
const CARD: C = C::from_rgb(25, 15, 18);
const LINE: C = C::from_rgb(54, 27, 33);
const MUTED: C = C::from_rgb(165, 140, 146);

fn head(size: f32) -> FontId { FontId::new(size, FontFamily::Name("head".into())) }

pub fn theme(ctx: &egui::Context) {
    let mut f = egui::FontDefinitions::default();
    f.font_data.insert("inter".into(), egui::FontData::from_static(include_bytes!("../assets/Inter-Medium.otf")).into());
    f.font_data.insert("poppins".into(), egui::FontData::from_static(include_bytes!("../assets/Poppins-Bold.ttf")).into());
    f.families.get_mut(&FontFamily::Proportional).unwrap().insert(0, "inter".into());
    f.families.insert(FontFamily::Name("head".into()), vec!["poppins".into(), "inter".into()]);
    ctx.set_fonts(f);
    let mut v = egui::Visuals::dark();
    v.panel_fill = C::TRANSPARENT;
    v.window_fill = CARD;
    v.extreme_bg_color = BG;
    v.override_text_color = Some(C::from_rgb(244, 232, 234));
    v.selection.bg_fill = C::from_rgb(150, 24, 52);
    for w in [&mut v.widgets.inactive, &mut v.widgets.hovered, &mut v.widgets.active, &mut v.widgets.open] {
        w.corner_radius = 10.into();
        w.weak_bg_fill = C::from_rgb(42, 23, 28);
        w.bg_fill = C::from_rgb(58, 30, 37);
    }
    v.widgets.hovered.weak_bg_fill = C::from_rgb(84, 29, 40);
    v.widgets.hovered.bg_stroke = Stroke::new(1.0_f32, FIRE);
    ctx.set_visuals(v);
    ctx.style_mut(|s| {
        s.animation_time = 0.0;
        s.spacing.button_padding = vec2(14.0, 8.0);
        s.spacing.item_spacing = vec2(10.0, 10.0);
        for font in s.text_styles.values_mut() { font.size += 1.0; }
    });
}

/// Horizontal crimson-to-orange fill with rounded ends.
fn flame(p: &egui::Painter, r: Rect, round: f32) {
    let mix = |t: f32| C::from_rgb((225.0 + 30.0 * t) as u8, (29.0 + 93.0 * t) as u8, (72.0 - 48.0 * t) as u8);
    let round = round.min(r.height() / 2.0).min(r.width() / 2.0);
    let steps = r.width().ceil() as usize / 2 + 1;
    let mut mesh = egui::Mesh::default();
    for i in 0..=steps {
        let x = r.left() + r.width() * i as f32 / steps as f32;
        let edge = (x - r.left()).min(r.right() - x).min(round);
        let inset = round - (round * round - (round - edge) * (round - edge)).max(0.0).sqrt();
        let col = mix(i as f32 / steps as f32);
        mesh.colored_vertex(pos2(x, r.top() + inset), col);
        mesh.colored_vertex(pos2(x, r.bottom() - inset), col);
        if i > 0 { let n = i as u32 * 2; mesh.add_triangle(n - 2, n - 1, n); mesh.add_triangle(n - 1, n + 1, n); }
    }
    p.add(mesh);
}

fn card<R>(ui: &mut egui::Ui, title: &str, body: impl FnOnce(&mut egui::Ui) -> R) -> R {
    let r = egui::Frame::new().fill(CARD).stroke(Stroke::new(1.0_f32, LINE)).corner_radius(18).inner_margin(18).show(ui, |ui| {
        ui.set_width(ui.available_width());
        ui.label(RichText::new(title).font(head(16.0)));
        body(ui)
    }).inner;
    ui.add_space(6.0);
    r
}

fn big_button(ui: &mut egui::Ui, text: &str, size: egui::Vec2, lit: bool) -> bool {
    let (r, resp) = ui.allocate_exact_size(size, Sense::click());
    if lit { flame(ui.painter(), r, 14.0); } else {
        ui.painter().rect(r, 14.0, C::from_rgb(42, 23, 28), Stroke::new(1.0_f32, if resp.hovered() { FIRE } else { LINE }), StrokeKind::Inside);
    }
    if resp.hovered() && lit { ui.painter().rect_stroke(r, 14.0, Stroke::new(1.5_f32, C::WHITE), StrokeKind::Inside); }
    ui.painter().text(r.center(), Align2::CENTER_CENTER, text, head(15.0), C::WHITE);
    resp.clicked()
}

fn toggle(ui: &mut egui::Ui, on: &mut bool, text: &str) -> egui::Response {
    let (r, mut resp) = ui.allocate_exact_size(vec2(ui.available_width(), 28.0), Sense::click());
    if resp.clicked() { *on = !*on; resp.mark_changed(); }
    ui.painter().text(r.left_center(), Align2::LEFT_CENTER, text, FontId::proportional(14.5), ui.visuals().text_color());
    let pill = Rect::from_min_size(pos2(r.right() - 42.0, r.center().y - 11.0), vec2(42.0, 22.0));
    if *on { flame(ui.painter(), pill, 11.0); } else { ui.painter().rect_filled(pill, 11.0, C::from_rgb(60, 36, 42)); }
    ui.painter().circle_filled(pos2(if *on { pill.right() - 11.0 } else { pill.left() + 11.0 }, pill.center().y), 8.0, C::WHITE);
    resp
}

fn slider<N: egui::emath::Numeric>(ui: &mut egui::Ui, text: &str, v: &mut N, lo: f64, hi: f64, step: f64) -> bool {
    let (r, resp) = ui.allocate_exact_size(vec2(ui.available_width(), 40.0), Sense::click_and_drag());
    let before = v.to_f64();
    let mut now = before;
    if let Some(p) = resp.interact_pointer_pos() { now = lo + ((p.x - r.left() - 8.0) / (r.width() - 16.0)).clamp(0.0, 1.0) as f64 * (hi - lo); }
    if resp.hovered() {
        let keys = ui.input(|i| i.key_pressed(egui::Key::ArrowRight) as i32 - i.key_pressed(egui::Key::ArrowLeft) as i32);
        now += keys as f64 * step;
    }
    if now != before { now = ((now / step).round() * step).clamp(lo, hi); *v = N::from_f64(now); }
    let p = ui.painter();
    p.text(r.left_top(), Align2::LEFT_TOP, text, FontId::proportional(14.0), MUTED);
    let shown = if step < 1.0 { format!("{now:.2}") } else { format!("{now:.0}") };
    p.text(r.right_top(), Align2::RIGHT_TOP, shown, head(14.0), FIRE);
    let track = Rect::from_min_max(pos2(r.left() + 8.0, r.bottom() - 11.0), pos2(r.right() - 8.0, r.bottom() - 5.0));
    p.rect_filled(track, 3.0, C::from_rgb(52, 30, 36));
    let x = track.left() + track.width() * ((now - lo) / (hi - lo)) as f32;
    flame(p, Rect::from_min_max(track.min, pos2(x, track.bottom())), 3.0);
    p.circle(pos2(x, track.center().y), 7.5, C::WHITE, Stroke::new(3.0_f32, RED));
    now != before
}

fn color_row(ui: &mut egui::Ui, label: &str, hex: &mut String) {
    ui.horizontal(|ui| {
        ui.label(RichText::new(label).color(MUTED));
        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
            let mut c = crosshair::rgb(hex).unwrap_or([255; 3]);
            if ui.color_edit_button_srgb(&mut c).changed() { *hex = format!("#{:02X}{:02X}{:02X}", c[0], c[1], c[2]); }
            for s in ["#FFFFFF", "#FFE600", "#2DFF7A", "#22E5FF", "#FF00E5", "#FF2D3D"] {
                let [r, g, b] = crosshair::rgb(s).unwrap_or([255; 3]);
                let (rect, resp) = ui.allocate_exact_size(vec2(20.0, 20.0), Sense::click());
                ui.painter().circle(rect.center(), 9.0, C::from_rgb(r, g, b), Stroke::new(2.0_f32, if hex == s { C::WHITE } else { LINE }));
                if resp.clicked() { *hex = s.into(); }
            }
        });
    });
}

fn draw(ctx: &egui::Context, p: &egui::Painter, name: &str, f: &crosshair::Frame, center: egui::Pos2, zoom: f32, alpha: u8) {
    let img = egui::ColorImage::from_rgba_unmultiplied([f.side, f.side], &f.rgba);
    let tex = ctx.load_texture(name, img, egui::TextureOptions::NEAREST);
    let size = egui::Vec2::splat(f.side as f32 * zoom / ctx.pixels_per_point());
    p.image(tex.id(), Rect::from_center_size(center, size), Rect::from_min_max(pos2(0.0, 0.0), pos2(1.0, 1.0)), C::from_white_alpha(alpha));
}

const PAGES: [(&str, &str); 5] = [("Crosshair", "Your aim, your style."), ("Colors", "Make enemies easier to see."),
    ("FPS Boost", "One click, fully reversible."), ("Display", "Resolution and stretched scaling."), ("Profiles", "Whole setups, one click.")];

impl App {
    fn crosshair_page(&mut self, ui: &mut egui::Ui, monitors: &[[i32; 4]]) {
        let ctx = ui.ctx().clone();
        ui.columns(2, |col| {
            let ui = &mut col[0];
            card(ui, "Preview", |ui| {
                let c = &self.data.crosshair;
                let factor = c.factor(monitors.get(c.monitor as usize).map_or(1080, |m| m[3]));
                let frame = if c.shape == "Image" { crosshair::picture(&c.image, factor) } else {
                    Ok(crosshair::render(&c.scaled(factor), crosshair::rgb(&c.color).unwrap_or([255; 3]), 0, 0))
                };
                let (r, _) = ui.allocate_exact_size(vec2(ui.available_width(), 210.0), Sense::hover());
                ui.painter().rect_filled(r, 14.0, C::from_rgb(52, 54, 66));
                match frame {
                    Ok(f) => draw(&ctx, &ui.painter().with_clip_rect(r), "preview", &f, r.center(), self.zoom, (c.opacity * 255 / 100) as u8),
                    Err(e) => { ui.label(e); }
                }
                ui.horizontal(|ui| for z in [1.0, 2.0, 4.0] { ui.selectable_value(&mut self.zoom, z, format!("{z}x")); });
                let on = self.data.crosshair.enabled;
                if big_button(ui, if on { "CROSSHAIR ON" } else { "TURN ON" }, vec2(ui.available_width(), 46.0), on) { self.data.crosshair.enabled = !on; }
                ui.horizontal(|ui| {
                    ui.label(RichText::new("Shortcut  Ctrl+Alt+").color(MUTED));
                    egui::ComboBox::from_id_salt("key").selected_text(&self.data.hotkey).width(56.0).show_ui(ui, |ui| {
                        for (name, _) in keys() { ui.selectable_value(&mut self.data.hotkey, name.clone(), name); }
                    });
                });
            });
            card(ui, "Styles", |ui| {
                ui.horizontal_wrapped(|ui| for (name, shape, size, t, gap, color, dot) in STYLES {
                    let look = Cross { shape: shape.into(), size, thickness: t, gap, color: color.into(), dot, image: String::new(), ..self.data.crosshair.clone() };
                    let (r, resp) = ui.allocate_exact_size(vec2(58.0, 58.0), Sense::click());
                    ui.painter().rect(r, 12.0, BG, Stroke::new(1.0_f32, if resp.hovered() { FIRE } else { LINE }), StrokeKind::Inside);
                    let thumb = crosshair::render(&look, crosshair::rgb(color).unwrap_or([255; 3]), 0, 0);
                    draw(&ctx, &ui.painter().with_clip_rect(r), name, &thumb, r.center(), 1.3, 255);
                    if resp.on_hover_text(name).clicked() { self.use_look(look); }
                });
                ui.horizontal(|ui| {
                    if ui.button("Randomize").clicked() {
                        let mut n = std::time::UNIX_EPOCH.elapsed().map_or(7, |d| d.as_nanos() as u64);
                        let mut pick = |m: u64| { n = n.wrapping_mul(6364136223846793005).wrapping_add(1); ((n >> 33) % m) as i32 };
                        let color = STYLES[pick(16) as usize].5.into();
                        let look = Cross { shape: SHAPES[pick(13) as usize].into(), size: 3 + pick(14), thickness: 1 + pick(4), gap: pick(9), color, image: String::new(), ..self.data.crosshair.clone() };
                        self.use_look(look);
                    }
                    if ui.add_enabled(!self.undo.is_empty(), egui::Button::new("Undo")).clicked() {
                        if let Some(c) = self.undo.pop() { self.data.crosshair = Cross { enabled: self.data.crosshair.enabled, ..c }; }
                    }
                });
                ui.horizontal_wrapped(|ui| for i in 0..3 {
                    if ui.button(format!("Save {}", i + 1)).clicked() { self.data.slots[i] = Some(self.data.crosshair.clone()); }
                    let saved = self.data.slots[i].clone();
                    if ui.add_enabled(saved.is_some(), egui::Button::new("Load")).clicked() { if let Some(c) = saved { self.use_look(c); } }
                });
            });
            let ui = &mut col[1];
            let c = &mut self.data.crosshair;
            card(ui, "Shape and color", |ui| {
                egui::ComboBox::from_id_salt("shape").selected_text(&c.shape).width(ui.available_width() - 8.0).show_ui(ui, |ui| {
                    for s in SHAPES { if ui.selectable_label(c.shape == s, s).clicked() { c.shape = s.into(); if s != "Image" { c.image.clear(); } } }
                });
                if c.shape == "Image" { ui.add(egui::TextEdit::singleline(&mut c.image).hint_text("Drop a PNG or GIF here")); }
                if let Some(p) = ctx.input(|i| i.raw.dropped_files.first().and_then(|f| f.path.clone())) { c.image = p.display().to_string(); c.shape = "Image".into(); }
                color_row(ui, "Color", &mut c.color);
                color_row(ui, "Outline", &mut c.outline_color);
                let mut own = !c.dot_color.is_empty();
                if toggle(ui, &mut own, "Separate extra-dot color").changed() { c.dot_color = if own { "#FFFFFF".into() } else { String::new() }; }
                if own { color_row(ui, "Dot", &mut c.dot_color); }
            });
            card(ui, "Size", |ui| {
                for (v, lo, hi, name) in [(&mut c.size, 2, 60, "Size"), (&mut c.thickness, 1, 10, "Thickness"), (&mut c.gap, 0, 30, "Gap"), (&mut c.opacity, 10, 100, "Opacity %"),
                    (&mut c.scale, 25, 400, "Overlay scale %"), (&mut c.v_len, 25, 300, "Vertical length %"), (&mut c.dot, 1, 20, "Dot size"), (&mut c.outline_width, 1, 4, "Outline width")] {
                    slider(ui, name, v, lo as f64, hi as f64, 1.0);
                }
            });
            card(ui, "Options", |ui| {
                for (v, name) in [(&mut c.outline, "Outline"), (&mut c.force_dot, "Extra center dot"), (&mut c.top, "Top arm"), (&mut c.bottom, "Bottom arm"),
                    (&mut c.left, "Left arm"), (&mut c.right, "Right arm"), (&mut c.auto_scale, "Scale with resolution"), (&mut c.hide_ads, "Hide while aiming"),
                    (&mut c.bloom, "Expand when firing"), (&mut c.rainbow, "Rainbow color")] {
                    toggle(ui, v, name);
                }
            });
            card(ui, "Position", |ui| {
                slider(ui, "Left / right", &mut c.offset_x, -300.0, 300.0, 1.0);
                slider(ui, "Up / down", &mut c.offset_y, -300.0, 300.0, 1.0);
                if ui.button("Re-center").clicked() { c.offset_x = 0; c.offset_y = 0; }
                if monitors.len() > 1 { ui.horizontal(|ui| { ui.label("Monitor"); for i in 0..monitors.len() as i32 { ui.selectable_value(&mut c.monitor, i, (i + 1).to_string()); } }); }
            });
        });
    }

    fn colors_page(&mut self, ui: &mut egui::Ui) {
        let c = &mut self.data.color;
        let mut changed = false;
        card(ui, "Digital vibrance", |ui| {
            let mut level = c.vibrance.unwrap_or_else(vibrance::baseline);
            if slider(ui, "Vibrance %", &mut level, 0.0, 100.0, 1.0) {
                c.vibrance = Some(level);
                self.note = if vibrance::set(level) { format!("Vibrance {level:.0}%.") } else { "The driver refused that vibrance value.".into() };
            }
            ui.horizontal(|ui| for (name, v) in [("Vivid 70", 70.0), ("Punchy 85", 85.0), ("Max 100", 100.0)] {
                if big_button(ui, name, vec2(120.0, 36.0), c.vibrance == Some(v)) {
                    c.vibrance = Some(v);
                    self.note = if vibrance::set(v) { format!("Vibrance {v:.0}%.") } else { "The driver refused that vibrance value.".into() };
                }
            });
            if ui.button("Reset vibrance").clicked() && vibrance::restore() { c.vibrance = None; }
            ui.label(RichText::new(vibrance::describe()).color(MUTED));
        });
        card(ui, "Presets", |ui| ui.horizontal_wrapped(|ui| for (name, g, b, k, w) in colors::PRESETS {
            let lit = (c.gamma, c.brightness, c.contrast, c.warmth) == (g, b, k, w);
            if big_button(ui, name, vec2(165.0, 48.0), lit) { *c = colors::Color { gamma: g, brightness: b, contrast: k, warmth: w, ..c.clone() }; changed = true; }
        }));
        card(ui, "Fine tune", |ui| {
            changed |= slider(ui, "Gamma", &mut c.gamma, 0.7, 1.5, 0.01);
            changed |= slider(ui, "Brightness", &mut c.brightness, -25.0, 25.0, 1.0);
            changed |= slider(ui, "Contrast %", &mut c.contrast, 80.0, 125.0, 1.0);
            changed |= slider(ui, "Warmth %", &mut c.warmth, 0.0, 100.0, 1.0);
            toggle(ui, &mut c.apply_on_start, "Apply when Ray Color starts");
            if ui.button("Restore original colors").clicked() { c.vibrance = None; self.note = if colors::restore() & vibrance::restore() { "Original colors restored." } else { "Could not restore colors." }.into(); }
        });
        if changed { self.note = if colors::apply(c) { "Colors applied." } else { "Windows refused those values. Try milder ones, or turn HDR off." }.into(); }
    }

    fn boost_page(&mut self, ui: &mut egui::Ui) {
        let on = boost::active();
        if big_button(ui, if on { "BOOST IS ON  -  CLICK TO TURN OFF" } else { "IGNITE BOOST" }, vec2(ui.available_width(), 72.0), true) {
            self.note = if !on { boost::apply(&self.data.boost) } else if boost::restore() { "Boost off. Settings restored.".into() } else { "Some settings could not be restored. Try again.".into() };
        }
        ui.label(RichText::new("Everything is put back when you turn Boost off or close the app. Gains depend on your PC.").color(MUTED));
        ui.add_enabled_ui(!on, |ui| ui.columns(2, |col| for (i, (key, title, hint)) in boost::TWEAKS.into_iter().enumerate() {
            card(&mut col[i % 2], title, |ui| {
                let mut ticked = self.data.boost.contains(key);
                if toggle(ui, &mut ticked, hint).changed() { if ticked { self.data.boost.insert(key.into()); } else { self.data.boost.remove(key); } }
            });
        }));
    }

    /// Change resolution, then put stretching back on top: Windows keeps scaling per mode.
    fn use_mode(&mut self, m: display::Mode, stretch: bool) {
        self.note = if !display::set(m, stretch) { "Windows refused that resolution.".into() } else if !stretch { format!("Now {} x {}.", m.0, m.1) } else {
            match display::stretch(true) { Ok(()) => format!("Now {} x {}, stretched.", m.0, m.1), Err(e) => e }
        };
    }

    fn display_page(&mut self, ui: &mut egui::Ui) {
        let mut pick = None;
        card(ui, "Stretched in one click", |ui| {
            ui.horizontal_wrapped(|ui| {
                let mut seen = Vec::new();
                for &(w, h, hz) in &self.modes {
                    if (w * 3 == h * 4 || w * 4 == h * 5) && h >= 720 && !seen.contains(&(w, h)) {
                        seen.push((w, h));
                        if big_button(ui, &format!("{w} x {h}"), vec2(165.0, 48.0), false) { pick = Some(((w, h, hz), true)); }
                    }
                }
                if seen.is_empty() { ui.label("No 4:3 or 5:4 modes found. Add a custom resolution in your GPU control panel."); }
            });
            ui.label(RichText::new("Still black bars? In NVIDIA Control Panel > Adjust desktop size and position, choose Full-screen, perform scaling on GPU, and tick Override. AMD: turn on GPU Scaling, mode Full panel. Set the same resolution in your game.").color(MUTED));
        });
        card(ui, "All resolutions", |ui| {
            if ui.button("Back to normal  (Ctrl+Alt+N)").clicked() {
                let ok = display::stretch(false).is_ok() & display::native();
                self.note = if ok { "Display restored." } else { "Could not fully restore the display." }.into();
            }
            ui.horizontal_wrapped(|ui| for &(w, h, hz) in &self.modes { if ui.button(format!("{w} x {h} @ {hz}")).clicked() { pick = Some(((w, h, hz), false)); } });
        });
        if let Some((m, s)) = pick { self.use_mode(m, s); }
    }

    fn profiles_page(&mut self, ui: &mut egui::Ui) {
        card(ui, "Save what you have now", |ui| ui.horizontal(|ui| {
            ui.add(egui::TextEdit::singleline(&mut self.new_name).hint_text("Profile name").char_limit(32).margin(vec2(10.0, 8.0)));
            let name = self.new_name.trim().to_string();
            let room = self.data.profiles.len() < 24 || self.data.profiles.contains_key(&name);
            if ui.add_enabled(!name.is_empty() && room, egui::Button::new("Save profile")).clicked() {
                self.data.profiles.insert(name.clone(), profiles::Profile { crosshair: self.data.crosshair.clone(), color: self.data.color.clone() });
                self.note = format!("Saved {name}.");
            }
        }));
        let mut all = self.data.profiles.clone();
        for (name, p) in profiles::builtin() { all.entry(name).or_insert(p); }
        let (mut chosen, mut remove) = (None, None);
        for (name, p) in all {
            let own = self.data.profiles.contains_key(&name);
            card(ui, &name, |ui| ui.horizontal(|ui| {
                ui.label(RichText::new(format!("{}  {}  gamma {:.2}", p.crosshair.shape, p.crosshair.color, p.color.gamma)).color(MUTED));
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if big_button(ui, "Apply", vec2(100.0, 34.0), true) { chosen = Some((name.clone(), p.clone())); }
                    if own { ui.menu_button("Delete", |ui| if ui.button("Yes, delete it").clicked() { remove = Some(name.clone()); ui.close_menu(); }); }
                });
            }));
        }
        if let Some(name) = remove { self.data.profiles.remove(&name); }
        if let Some((name, p)) = chosen {
            self.use_look(p.crosshair);
            self.data.color = colors::Color { apply_on_start: self.data.color.apply_on_start, ..p.color };
            let vivid = match self.data.color.vibrance { Some(x) => vibrance::set(x), None => vibrance::restore() };
            self.note = if colors::apply(&self.data.color) & vivid { format!("Profile {name} applied.") } else { format!("{name}: crosshair applied, colors refused.") };
        }
    }
}

impl eframe::App for App {
    fn update(&mut self, ctx: &egui::Context, _: &mut eframe::Frame) {
        let (warning, monitors) = {
            let s = self.shared.lock().unwrap();
            self.data.crosshair.enabled = s.cross.enabled; // the hotkey may have changed it
            (s.warning.clone(), s.monitors.clone())
        };
        let (f8, nudge) = ctx.input(|i| {
            use egui::Key::*;
            let axis = |a, b| (i.modifiers.shift && i.key_pressed(b)) as i32 - (i.modifiers.shift && i.key_pressed(a)) as i32;
            (i.key_pressed(F8), (axis(ArrowLeft, ArrowRight), axis(ArrowUp, ArrowDown)))
        });
        if f8 { self.data.crosshair.enabled ^= true; }
        self.data.crosshair.offset_x += nudge.0;
        self.data.crosshair.offset_y += nudge.1;
        let screen = ctx.screen_rect().shrink(1.0);
        let body = ctx.layer_painter(egui::LayerId::background());
        body.rect(screen, 24.0, BG, Stroke::new(1.5_f32, C::from_rgb(120, 25, 42)), StrokeKind::Inside);

        egui::SidePanel::left("nav").resizable(false).show_separator_line(false).exact_width(190.0).frame(egui::Frame::new().inner_margin(16)).show(ctx, |ui| {
            let (r, _) = ui.allocate_exact_size(vec2(158.0, 64.0), Sense::hover());
            ui.painter().text(r.left_center() + vec2(4.0, -9.0), Align2::LEFT_CENTER, "RAY", head(26.0), C::WHITE);
            ui.painter().text(r.left_center() + vec2(4.0, 17.0), Align2::LEFT_CENTER, "COLOR", head(18.0), FIRE);
            ui.add_space(10.0);
            for (i, (name, _)) in PAGES.into_iter().enumerate() {
                let (r, resp) = ui.allocate_exact_size(vec2(158.0, 44.0), Sense::click());
                if self.tab == i { flame(ui.painter(), r, 13.0); } else if resp.hovered() { ui.painter().rect_filled(r, 13.0, CARD); }
                ui.painter().text(r.left_center() + vec2(16.0, 0.0), Align2::LEFT_CENTER, name, head(14.0), if self.tab == i { C::WHITE } else { MUTED });
                if resp.clicked() { self.tab = i; }
            }
            ui.with_layout(egui::Layout::bottom_up(egui::Align::Min), |ui| {
                ui.label(RichText::new(if self.data.crosshair.enabled { "Crosshair on" } else { "Crosshair off" }).color(MUTED));
                if boost::active() { ui.label(RichText::new("Boost on").color(FIRE)); }
            });
        });
        egui::TopBottomPanel::top("title").show_separator_line(false).frame(egui::Frame::new().inner_margin(16)).show(ctx, |ui| {
            let drag = ui.interact(ui.max_rect().expand(16.0), ui.id().with("drag"), Sense::click_and_drag());
            if drag.drag_started() { ctx.send_viewport_cmd(egui::ViewportCommand::StartDrag); }
            ui.horizontal(|ui| {
                ui.vertical(|ui| {
                    ui.label(RichText::new(PAGES[self.tab].0).font(head(26.0)));
                    ui.label(RichText::new(PAGES[self.tab].1).color(MUTED));
                });
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Min), |ui| {
                    for (dot, cmd) in [(RED, egui::ViewportCommand::Close), (FIRE, egui::ViewportCommand::Minimized(true))] {
                        let (r, resp) = ui.allocate_exact_size(vec2(24.0, 24.0), Sense::click());
                        ui.painter().circle_filled(r.center(), if resp.hovered() { 10.0 } else { 8.0 }, dot);
                        if resp.clicked() { ctx.send_viewport_cmd(cmd); }
                    }
                });
            });
        });
        egui::TopBottomPanel::bottom("foot").show_separator_line(false).frame(egui::Frame::new().inner_margin(egui::Margin::symmetric(18, 8))).show(ctx, |ui| {
            ui.horizontal(|ui| {
                ui.label(RichText::new(if warning.is_empty() { &self.note } else { &warning }).color(MUTED));
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if ui.label(RichText::new("///").color(MUTED)).interact(Sense::drag()).drag_started() {
                        ctx.send_viewport_cmd(egui::ViewportCommand::BeginResize(egui::ResizeDirection::SouthEast));
                    }
                });
            });
        });
        egui::CentralPanel::default().frame(egui::Frame::new().inner_margin(egui::Margin { left: 4, right: 16, top: 4, bottom: 4 })).show(ctx, |ui| {
            egui::ScrollArea::vertical().id_salt(self.tab).auto_shrink(false).show(ui, |ui| match self.tab {
                0 => self.crosshair_page(ui, &monitors),
                1 => self.colors_page(ui),
                2 => self.boost_page(ui),
                3 => self.display_page(ui),
                _ => self.profiles_page(ui),
            });
        });

        self.data.crosshair.sanitize_live();
        {
            let mut s = self.shared.lock().unwrap();
            s.cross = self.data.crosshair.clone();
            s.key = keys().iter().find(|k| k.0 == self.data.hotkey).map_or('X' as u32, |k| k.1);
        }
        if !ctx.input(|i| i.pointer.any_down()) { self.save(); }
    }
    fn on_exit(&mut self, _: Option<&eframe::glow::Context>) {
        self.data.crosshair.enabled = self.shared.lock().unwrap().cross.enabled;
        self.save();
        colors::restore();
        vibrance::restore();
        boost::restore();
        display::native();
        let _ = display::stretch(false);
    }
    fn clear_color(&self, _: &egui::Visuals) -> [f32; 4] { [0.0; 4] }
}
