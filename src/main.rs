#![cfg_attr(not(test), windows_subsystem = "windows")]
mod boost;
mod colors;
mod crosshair;
mod display;
mod overlay;
mod profiles;
use crosshair::{Cross, SHAPES};
use eframe::egui::{self, Color32, RichText};
use serde::{Deserialize, Serialize};
use std::path::PathBuf;

#[derive(Serialize, Deserialize, Default)]
#[serde(default)]
struct Saved { crosshair: Cross, slots: [Option<Cross>; 3], hotkey: String, color: colors::Color, boost: std::collections::BTreeSet<String>, profiles: profiles::Profiles }

// name, shape, size, thickness, gap, color, dot
const STYLES: [(&str, &str, i32, i32, i32, &str, i32); 16] = [
    ("Classic", "Cross", 8, 2, 4, "#2DFF7A", 2), ("Tight", "Cross", 5, 1, 3, "#22E5FF", 2),
    ("Dot", "Dot", 4, 2, 0, "#FF3D3D", 2), ("Micro Dot", "Dot", 2, 1, 0, "#FFE600", 2),
    ("Ring", "Circle", 6, 2, 2, "#FFFFFF", 2), ("Ring + Dot", "Circle + Dot", 8, 2, 2, "#B26BFF", 3),
    ("T-Shape", "T-Shape", 7, 2, 3, "#FFE600", 2), ("Big & Bold", "Cross + Dot", 14, 3, 6, "#FF00E5", 4),
    ("X Mark", "X", 6, 2, 3, "#FF3D3D", 2), ("Diamond", "Diamond", 6, 2, 2, "#FF3D81", 2),
    ("Chevron", "Chevron", 8, 3, 0, "#A3FF12", 2), ("Corners", "Corners", 8, 2, 5, "#FFFFFF", 2),
    ("Scope", "Circle + Cross", 8, 1, 3, "#2DFF7A", 2), ("Delta", "Triangle", 5, 2, 3, "#22E5FF", 2),
    ("Hairline", "Cross", 12, 1, 2, "#FFFFFF", 2), ("Block", "Square", 4, 2, 1, "#FFE600", 2),
];

pub fn folder() -> PathBuf {
    std::env::var_os("APPDATA").map(PathBuf::from).unwrap_or_else(|| ".".into()).join("Ray Color")
}
fn keys() -> Vec<(String, u32)> {
    let mut k: Vec<(String, u32)> = ('A'..='Z').chain('0'..='9').map(|c| (c.to_string(), c as u32)).collect();
    k.extend((1..=12).map(|n| (format!("F{n}"), 0x6F + n)));
    k
}

struct App { data: Saved, shared: overlay::Handle, undo: Vec<Cross>, zoom: f32, written: String, tab: usize, note: String, modes: Vec<display::Mode>, new_name: String }

impl App {
    fn load() -> Saved {
        let own = folder().join("ray_color_rust.json");
        let mut data: Saved = match std::fs::read_to_string(&own) {
            Ok(text) => serde_json::from_str(&text).unwrap_or_else(|_| {
                let _ = std::fs::copy(&own, own.with_extension("unreadable.json"));
                Saved::default()
            }),
            Err(_) => { // first run: import from the Python app without changing its file
                let old: serde_json::Value = std::fs::read_to_string(folder().join("ray_color_config.json"))
                    .ok().and_then(|t| serde_json::from_str(&t).ok()).unwrap_or_default();
                let mut d = Saved::default();
                if let Ok(c) = serde_json::from_value(old["crosshair"].clone()) { d.crosshair = c; }
                for (i, slot) in d.slots.iter_mut().enumerate() {
                    *slot = serde_json::from_value(old["slots"][(i + 1).to_string()].clone()).ok();
                }
                d.hotkey = old["hotkeys"]["crosshair"].as_str().unwrap_or("X").into();
                d
            }
        };
        // color and boost choices come from the Python app the first time this version sees them
        let read = |name: &str| std::fs::read_to_string(folder().join(name)).ok().and_then(|t| serde_json::from_str::<serde_json::Value>(&t).ok()).unwrap_or_default();
        let (mine, old) = (read("ray_color_rust.json"), read("ray_color_config.json"));
        if mine.get("color").is_none() { if let Ok(c) = serde_json::from_value(old["color"].clone()) { data.color = c; } }
        if mine.get("boost").is_none() {
            data.boost = boost::TWEAKS.iter().map(|t| t.0).filter(|k| old["boost"][*k].as_bool().unwrap_or(matches!(*k, "power_plan" | "game_mode"))).map(String::from).collect();
        }
        if mine.get("profiles").is_none() { if let Ok(p) = serde_json::from_value(old["profiles"].clone()) { data.profiles = p; } }
        profiles::clean(&mut data.profiles);
        data.color.sanitize();
        data.crosshair.sanitize();
        data.slots.iter_mut().flatten().for_each(Cross::sanitize);
        if !keys().iter().any(|k| k.0 == data.hotkey) { data.hotkey = "X".into(); }
        data
    }
    fn save(&mut self) {
        let text = serde_json::to_string_pretty(&self.data).unwrap_or_default();
        if text == self.written { return; }
        let dir = folder();
        let tmp = dir.join("ray_color_rust.tmp");
        if std::fs::create_dir_all(&dir).and_then(|_| std::fs::write(&tmp, &text))
            .and_then(|_| std::fs::rename(&tmp, dir.join("ray_color_rust.json"))).is_ok() { self.written = text; }
    }
    fn remember(&mut self) {
        self.undo.push(self.data.crosshair.clone());
        if self.undo.len() > 20 { self.undo.remove(0); }
    }
    /// Replace the look, keeping on/off and monitor.
    fn use_look(&mut self, mut c: Cross) {
        self.remember();
        c.enabled = self.data.crosshair.enabled;
        c.monitor = self.data.crosshair.monitor;
        self.data.crosshair = c;
    }
}

fn color_row(ui: &mut egui::Ui, label: &str, hex: &mut String) {
    ui.horizontal(|ui| {
        let mut c = crosshair::rgb(hex).unwrap_or([255; 3]);
        if ui.color_edit_button_srgb(&mut c).changed() { *hex = format!("#{:02X}{:02X}{:02X}", c[0], c[1], c[2]); }
        ui.label(label);
    });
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
        // the rounded window body, painted behind every panel
        let body = ctx.layer_painter(egui::LayerId::background());
        body.rect(ctx.screen_rect().shrink(1.0), 24.0, Color32::from_rgb(17, 9, 11), egui::Stroke::new(1.5_f32, Color32::from_rgb(150, 28, 44)), egui::StrokeKind::Inside);
        let c = &mut self.data.crosshair;
        if f8 { c.enabled = !c.enabled; }
        c.offset_x += nudge.0;
        c.offset_y += nudge.1;

        let fire = [Color32::from_rgb(220, 20, 60), Color32::from_rgb(255, 122, 24)];
        egui::TopBottomPanel::top("title").exact_height(54.0).frame(egui::Frame::new().inner_margin(12)).show(ctx, |ui| {
            let bar = ui.max_rect();
            let drag = ui.interact(bar, ui.id().with("drag"), egui::Sense::click_and_drag());
            if drag.drag_started() { ctx.send_viewport_cmd(egui::ViewportCommand::StartDrag); }
            ui.horizontal_centered(|ui| {
                ui.label(RichText::new("RAY COLOR").size(22.0).strong().color(fire[1]));
                ui.add_space(24.0);
                for (i, name) in ["Crosshair", "Colors", "FPS Boost", "Display", "Profiles"].into_iter().enumerate() {
                    ui.selectable_value(&mut self.tab, i, RichText::new(name).size(15.0));
                }
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if ui.button(" X ").clicked() { ctx.send_viewport_cmd(egui::ViewportCommand::Close); }
                    if ui.button(" _ ").clicked() { ctx.send_viewport_cmd(egui::ViewportCommand::Minimized(true)); }
                });
            });
            // flame line under the title bar
            let y = bar.bottom() + 8.0;
            let mut mesh = egui::Mesh::default();
            for (x, col) in [(bar.left(), fire[0]), (bar.right(), fire[1])] { mesh.colored_vertex(egui::pos2(x, y), col); mesh.colored_vertex(egui::pos2(x, y + 3.0), col); }
            mesh.add_triangle(0, 1, 2); mesh.add_triangle(1, 3, 2);
            ui.painter().with_clip_rect(ctx.screen_rect()).add(mesh);
        });
        egui::TopBottomPanel::bottom("foot").frame(egui::Frame::new().inner_margin(egui::Margin::symmetric(16, 6))).show(ctx, |ui| {
            ui.horizontal(|ui| {
                ui.label(&self.note);
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if ui.label("◢").interact(egui::Sense::drag()).drag_started() {
                        ctx.send_viewport_cmd(egui::ViewportCommand::BeginResize(egui::ResizeDirection::SouthEast));
                    }
                });
            });
        });

        if self.tab == 0 { egui::SidePanel::right("preview").frame(egui::Frame::new().inner_margin(8)).exact_width(330.0).show(ctx, |ui| {
            ui.add_space(12.0);
            let on = &mut self.data.crosshair.enabled;
            if ui.add_sized([314.0, 40.0], egui::SelectableLabel::new(*on, if *on { "Crosshair is ON" } else { "Turn crosshair on" })).clicked() { *on = !*on; }
            let c = &self.data.crosshair;
            let factor = c.factor(monitors.get(c.monitor as usize).map_or(1080, |m| m[3]));
            let frame = if c.shape == "Image" { crosshair::picture(&c.image, factor) } else {
                Ok(crosshair::render(&c.scaled(factor), crosshair::rgb(&c.color).unwrap_or([255; 3]), 0, 0))
            };
            let (rect, _) = ui.allocate_exact_size(egui::vec2(314.0, 260.0), egui::Sense::hover());
            ui.painter().rect_filled(rect, 12.0, Color32::from_rgb(58, 62, 76));
            match frame {
                Ok(f) => {
                    let img = egui::ColorImage::from_rgba_unmultiplied([f.side, f.side], &f.rgba);
                    let tex = ctx.load_texture("preview", img, egui::TextureOptions::NEAREST);
                    let side = f.side as f32 * self.zoom / ctx.pixels_per_point();
                    let alpha = (c.opacity * 255 / 100) as u8;
                    ui.painter().with_clip_rect(rect).image(tex.id(), egui::Rect::from_center_size(rect.center(), egui::Vec2::splat(side)),
                        egui::Rect::from_min_max(egui::pos2(0.0, 0.0), egui::pos2(1.0, 1.0)), Color32::from_white_alpha(alpha));
                }
                Err(e) => { ui.label(e); }
            }
            ui.horizontal(|ui| for z in [1.0, 2.0, 4.0] { ui.selectable_value(&mut self.zoom, z, format!("{z}x")); });
            ui.separator();
            ui.horizontal(|ui| {
                ui.label("Shortcut: Ctrl+Alt+");
                egui::ComboBox::from_id_salt("key").selected_text(&self.data.hotkey).width(60.0).show_ui(ui, |ui| {
                    for (name, _) in keys() { ui.selectable_value(&mut self.data.hotkey, name.clone(), name); }
                });
            });
            ui.colored_label(Color32::YELLOW, warning);
            ui.label("F8 toggles and Shift+arrows nudge while this window is focused.");
        }); }

        egui::CentralPanel::default().frame(egui::Frame::new().inner_margin(16)).show(ctx, |ui| egui::ScrollArea::vertical().id_salt(self.tab).auto_shrink(false).show(ui, |ui| {
            if self.tab == 1 {
                let c = &mut self.data.color;
                let before = c.clone();
                let mut apply = false;
                ui.heading("Colors");
                ui.horizontal_wrapped(|ui| for (name, g, b, k, w) in colors::PRESETS {
                    if ui.button(name).clicked() { *c = colors::Color { gamma: g, brightness: b, contrast: k, warmth: w, apply_on_start: c.apply_on_start }; apply = true; }
                });
                ui.add(egui::Slider::new(&mut c.gamma, 0.7..=1.5).text("Gamma"));
                ui.add(egui::Slider::new(&mut c.brightness, -25.0..=25.0).step_by(1.0).text("Brightness"));
                ui.add(egui::Slider::new(&mut c.contrast, 80.0..=125.0).step_by(1.0).text("Contrast %"));
                ui.add(egui::Slider::new(&mut c.warmth, 0.0..=100.0).step_by(1.0).text("Warmth %"));
                ui.checkbox(&mut c.apply_on_start, "Apply when Ray Color starts");
                if apply || (before.gamma, before.brightness, before.contrast, before.warmth) != (c.gamma, c.brightness, c.contrast, c.warmth) {
                    self.note = if colors::apply(c) { "Colors applied.".into() } else { "Windows refused those values. Try milder ones, or turn HDR off.".into() };
                }
                if ui.button("Restore original colors").clicked() {
                    self.note = if colors::restore() { "Original colors restored.".into() } else { "Could not restore colors.".into() };
                }
                return;
            }
            if self.tab == 3 {
                ui.heading("Resolution");
                ui.label("Changes are temporary. Ctrl+Alt+N or closing Ray Color brings your normal resolution back.");
                if ui.button("Back to native resolution").clicked() { self.note = if display::native() { "Native resolution restored.".into() } else { "Windows refused.".into() }; }
                let mut on = display::stretched();
                if ui.checkbox(&mut on, "Stretched scaling (fills the screen at 4:3)").changed() {
                    self.note = match display::stretch(on) { Ok(()) => "Scaling changed.".into(), Err(e) => e };
                }
                ui.separator();
                for &(w, h, hz) in &self.modes {
                    if ui.button(format!("{w} x {h}  at {hz} Hz")).clicked() {
                        self.note = if display::set((w, h, hz)) { format!("Now {w} x {h}.") } else { "Windows refused that mode.".into() };
                    }
                }
                return;
            }
            if self.tab == 4 {
                ui.heading("Profiles");
                ui.label("A profile stores your crosshair and colors together.");
                ui.horizontal(|ui| {
                    ui.add(egui::TextEdit::singleline(&mut self.new_name).hint_text("Profile name").char_limit(32));
                    let name = self.new_name.trim().to_string();
                    let room = self.data.profiles.len() < 24 || self.data.profiles.contains_key(&name);
                    if ui.add_enabled(!name.is_empty() && room, egui::Button::new("Save current")).clicked() {
                        self.data.profiles.insert(name.clone(), profiles::Profile { crosshair: self.data.crosshair.clone(), color: self.data.color.clone() });
                        self.note = format!("Saved {name}.");
                    }
                });
                let mut chosen = None;
                let mut remove = None;
                for (name, p) in profiles::builtin() {
                    if !self.data.profiles.contains_key(&name) && ui.button(&name).clicked() { chosen = Some((name, p)); }
                }
                for (name, p) in &self.data.profiles {
                    ui.horizontal(|ui| {
                        if ui.button(name).clicked() { chosen = Some((name.clone(), p.clone())); }
                        ui.menu_button("Delete", |ui| if ui.button("Yes, delete it").clicked() { remove = Some(name.clone()); ui.close_menu(); });
                    });
                }
                if let Some(name) = remove { self.data.profiles.remove(&name); }
                if let Some((name, p)) = chosen {
                    self.use_look(p.crosshair);
                    self.data.color = colors::Color { apply_on_start: self.data.color.apply_on_start, ..p.color };
                    self.note = if colors::apply(&self.data.color) { format!("Profile {name} applied.") } else { format!("{name}: crosshair applied, colors refused.") };
                }
                return;
            }
            if self.tab == 2 {
                ui.heading("FPS Boost");
                ui.label("Everything is put back when you turn Boost off or close the app. Gains depend on your PC.");
                let on = boost::active();
                if ui.add_sized([220.0, 44.0], egui::Button::new(RichText::new(if on { "Turn Boost OFF" } else { "Turn Boost ON" }).size(18.0).strong()).fill(fire[0])).clicked() {
                    self.note = if !on { boost::apply(&self.data.boost) } else if boost::restore() { "Boost off. Settings restored.".into() } else { "Some settings could not be restored. Try again.".into() };
                }
                ui.add_enabled_ui(!on, |ui| for (key, title, hint) in boost::TWEAKS {
                    let mut ticked = self.data.boost.contains(key);
                    if ui.checkbox(&mut ticked, title).on_hover_text(hint).changed() {
                        if ticked { self.data.boost.insert(key.into()); } else { self.data.boost.remove(key); }
                    }
                });
                return;
            }
            ui.label(RichText::new("Styles").strong());
            ui.horizontal_wrapped(|ui| for (name, shape, size, t, gap, color, dot) in STYLES {
                if ui.button(name).clicked() {
                    let c = Cross { shape: shape.into(), size, thickness: t, gap, color: color.into(), dot, image: String::new(), ..self.data.crosshair.clone() };
                    self.use_look(c);
                }
            });
            ui.horizontal(|ui| {
                if ui.button("Randomize").clicked() {
                    let mut n = std::time::UNIX_EPOCH.elapsed().map_or(7, |d| d.as_nanos() as u64);
                    let mut pick = |m: u64| { n = n.wrapping_mul(6364136223846793005).wrapping_add(1); ((n >> 33) % m) as i32 };
                    let s = STYLES[pick(16) as usize];
                    let c = Cross { shape: SHAPES[pick(13) as usize].into(), size: 3 + pick(14), thickness: 1 + pick(4), gap: pick(9), color: s.5.into(), image: String::new(), ..self.data.crosshair.clone() };
                    self.use_look(c);
                }
                if ui.add_enabled(!self.undo.is_empty(), egui::Button::new("Undo")).clicked() {
                    if let Some(c) = self.undo.pop() { self.data.crosshair = Cross { enabled: self.data.crosshair.enabled, ..c }; }
                }
                for i in 0..3 {
                    ui.separator();
                    if ui.button(format!("Save {}", i + 1)).clicked() { self.data.slots[i] = Some(self.data.crosshair.clone()); }
                    let saved = self.data.slots[i].clone();
                    if ui.add_enabled(saved.is_some(), egui::Button::new("Load")).clicked() { if let Some(c) = saved { self.use_look(c); } }
                }
            });
            let c = &mut self.data.crosshair;
            ui.separator();
            egui::ComboBox::from_label("Shape").selected_text(&c.shape).show_ui(ui, |ui| {
                for s in SHAPES { if ui.selectable_label(c.shape == s, s).clicked() { c.shape = s.into(); if s != "Image" { c.image.clear(); } } }
            });
            if c.shape == "Image" {
                ui.label("Picture path (PNG or GIF). You can also drop the file onto this window.");
                ui.text_edit_singleline(&mut c.image);
            }
            if let Some(p) = ctx.input(|i| i.raw.dropped_files.first().and_then(|f| f.path.clone())) {
                c.image = p.display().to_string();
                c.shape = "Image".into();
            }
            for (v, lo, hi, name) in [(&mut c.size, 2, 60, "Size"), (&mut c.thickness, 1, 10, "Line thickness"), (&mut c.gap, 0, 30, "Center gap"),
                (&mut c.opacity, 10, 100, "Opacity %"), (&mut c.scale, 25, 400, "Overlay scale %"), (&mut c.v_len, 25, 300, "Vertical arm length %"),
                (&mut c.dot, 1, 20, "Center dot size"), (&mut c.outline_width, 1, 4, "Outline width"),
                (&mut c.offset_x, -300, 300, "Move left / right"), (&mut c.offset_y, -300, 300, "Move up / down")] {
                ui.add(egui::Slider::new(v, lo..=hi).text(name));
            }
            if ui.button("Re-center").clicked() { c.offset_x = 0; c.offset_y = 0; }
            color_row(ui, "Color", &mut c.color);
            color_row(ui, "Outline color", &mut c.outline_color);
            ui.horizontal(|ui| {
                let mut own = !c.dot_color.is_empty();
                if ui.checkbox(&mut own, "Separate extra-dot color").changed() { c.dot_color = if own { "#FFFFFF".into() } else { String::new() }; }
                if own { color_row(ui, "", &mut c.dot_color); }
            });
            ui.horizontal_wrapped(|ui| {
                for (v, name) in [(&mut c.outline, "Outline"), (&mut c.force_dot, "Extra center dot"), (&mut c.top, "Top arm"),
                    (&mut c.bottom, "Bottom arm"), (&mut c.left, "Left arm"), (&mut c.right, "Right arm"), (&mut c.auto_scale, "Scale with resolution"),
                    (&mut c.hide_ads, "Hide while aiming"), (&mut c.bloom, "Expand when firing"), (&mut c.rainbow, "Rainbow color")] {
                    ui.checkbox(v, name);
                }
            });
            if monitors.len() > 1 {
                ui.horizontal(|ui| { ui.label("Monitor"); for i in 0..monitors.len() as i32 { ui.selectable_value(&mut c.monitor, i, (i + 1).to_string()); } });
            }
        }));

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
        boost::restore();
        display::native();
        let _ = display::stretch(false);
    }
    fn clear_color(&self, _: &egui::Visuals) -> [f32; 4] { [0.0; 4] }
}

fn icon() -> egui::IconData {
    let img = image::load_from_memory(include_bytes!("../assets/icon.png")).expect("bundled icon").to_rgba8();
    egui::IconData { width: img.width(), height: img.height(), rgba: img.into_raw() }
}

fn main() -> eframe::Result {
    #[cfg(windows)]
    unsafe {
        use windows_sys::Win32::UI::HiDpi::*;
        SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    }
    let options = eframe::NativeOptions { viewport: egui::ViewportBuilder::default().with_inner_size([940.0, 680.0]).with_min_inner_size([760.0, 500.0]).with_decorations(false).with_transparent(true).with_icon(icon()), ..Default::default() };
    eframe::run_native("Ray Color", options, Box::new(|cc| {
        let mut v = egui::Visuals::dark();
        v.panel_fill = Color32::TRANSPARENT;
        v.widgets.inactive.weak_bg_fill = Color32::from_rgb(44, 20, 24);
        v.widgets.inactive.bg_fill = Color32::from_rgb(70, 28, 32);
        v.widgets.hovered.weak_bg_fill = Color32::from_rgb(105, 30, 38);
        v.widgets.hovered.bg_stroke = egui::Stroke::new(1.0_f32, Color32::from_rgb(255, 122, 24));
        for w in [&mut v.widgets.inactive, &mut v.widgets.hovered, &mut v.widgets.active] { w.corner_radius = 9.into(); }
        v.selection.bg_fill = Color32::from_rgb(190, 45, 75);
        cc.egui_ctx.set_visuals(v);
        cc.egui_ctx.style_mut(|s| { s.animation_time = 0.0; s.spacing.button_padding = egui::vec2(10.0, 5.0); s.spacing.item_spacing = egui::vec2(8.0, 8.0); s.spacing.slider_width = 260.0; });
        // undo anything a crash or forced close left behind
        colors::restore();
        boost::restore();
        let _ = display::stretch(false);
        let data = App::load();
        let note = if data.color.apply_on_start && !colors::apply(&data.color) { "Could not apply your colors.".into() } else { "Ready.".into() };
        let shared = overlay::Handle::default();
        { let mut s = shared.lock().unwrap(); s.cross = data.crosshair.clone(); s.key = keys().iter().find(|k| k.0 == data.hotkey).map_or('X' as u32, |k| k.1); }
        overlay::start(shared.clone(), cc.egui_ctx.clone());
        Ok(Box::new(App { data, shared, undo: Vec::new(), zoom: 2.0, written: String::new(), tab: 0, note, modes: display::modes(), new_name: String::new() }))
    }))
}
