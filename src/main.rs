#![cfg_attr(not(test), windows_subsystem = "windows")]
mod boost;
mod colors;
mod crosshair;
mod display;
mod overlay;
mod profiles;
mod settings;
mod system;
mod view;
mod vibrance;
use crosshair::Cross;
use eframe::egui;
use serde::{Deserialize, Serialize};
use std::path::PathBuf;

#[derive(Serialize, Deserialize, Default)]
#[serde(default)]
struct Saved { crosshair: Cross, slots: [Option<Cross>; 3], hotkey: String, color: colors::Color, boost: std::collections::BTreeSet<String>, profiles: profiles::Profiles, settings: settings::Settings }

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

struct App { data: Saved, shared: overlay::Handle, undo: Vec<Cross>, zoom: f32, written: String, tab: usize, note: String, modes: Vec<display::Mode>, new_name: String, look_tab: usize, frames: u32 }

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
        data.settings.sanitize();
        if !data.settings.remember_crosshair { data.crosshair.enabled = false; }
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

fn icon() -> egui::IconData {
    let img = image::load_from_memory(include_bytes!("../assets/icon.png")).expect("bundled icon").to_rgba8();
    egui::IconData { width: img.width(), height: img.height(), rgba: img.into_raw() }
}

fn main() -> eframe::Result {
    // a second launch just brings back the copy that is already running (maybe from the tray)
    if !system::first_instance() { return Ok(()); }
    #[cfg(windows)]
    unsafe {
        use windows_sys::Win32::UI::HiDpi::*;
        SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    }
    let options = eframe::NativeOptions { viewport: egui::ViewportBuilder::default().with_inner_size([1040.0, 680.0]).with_min_inner_size([820.0, 520.0]).with_decorations(false).with_icon(icon()), ..Default::default() };
    eframe::run_native("Ray Color", options, Box::new(|cc| {
                // undo anything a crash or forced close left behind
        colors::restore();
        boost::restore();
        vibrance::restore();
        display::recover();
        let data = App::load();
        view::theme(&cc.egui_ctx, &data.settings);
        let vibrance_ok = match data.color.vibrance.filter(|_| data.color.apply_on_start) { Some(v) => vibrance::set(v), None => true };
        let note = if data.color.apply_on_start && !(colors::apply(&data.color) && vibrance_ok) { "Could not apply your colors.".into() } else { "Ready.".into() };
        let shared = overlay::Handle::default();
        { let mut s = shared.lock().unwrap(); s.cross = data.crosshair.clone(); s.key = keys().iter().find(|k| k.0 == data.hotkey).map_or('X' as u32, |k| k.1); }
        overlay::start(shared.clone(), cc.egui_ctx.clone());
        Ok(Box::new(App { data, shared, undo: Vec::new(), zoom: 2.0, written: String::new(), tab: 0, note, modes: display::modes(), new_name: String::new(), look_tab: 0, frames: 0 }))
    }))
}
