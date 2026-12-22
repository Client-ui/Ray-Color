//! App settings, shown on the Settings page.
use serde::{Deserialize, Serialize};

/// name, main colour, gradient partner
pub const ACCENTS: [(&str, [u8; 3], [u8; 3]); 4] = [("Crimson", [225, 29, 72], [255, 122, 24]), ("Violet", [124, 77, 255], [214, 70, 239]),
    ("Emerald", [5, 150, 105], [34, 190, 170]), ("Ocean", [37, 99, 235], [14, 165, 233])];

#[derive(Clone, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Settings {
    pub close_to_tray: bool, pub minimize_to_tray: bool, pub start_with_windows: bool, pub start_minimized: bool,
    pub always_on_top: bool, pub remember_crosshair: bool, pub hotkeys_in_app: bool,
    pub accent: usize, pub ui_scale: u32, pub animations: bool,
}
impl Default for Settings {
    fn default() -> Self {
        Settings { close_to_tray: false, minimize_to_tray: false, start_with_windows: false, start_minimized: false,
            always_on_top: false, remember_crosshair: true, hotkeys_in_app: true, accent: 0, ui_scale: 100, animations: true }
    }
}
impl Settings {
    pub fn sanitize(&mut self) {
        self.accent = self.accent.min(ACCENTS.len() - 1);
        self.ui_scale = self.ui_scale.clamp(85, 130);
    }
}

/// Add or remove Ray Color from the current user's startup list.
#[cfg(windows)]
pub fn autostart(on: bool) -> bool {
    use winreg::{enums::HKEY_CURRENT_USER, RegKey};
    let run = format!(r"{}\Run", crate::boost::CV);
    let Ok((key, _)) = RegKey::predef(HKEY_CURRENT_USER).create_subkey(run) else { return false };
    if on {
        let Ok(exe) = std::env::current_exe() else { return false };
        key.set_value("Ray Color", &format!("\"{}\"", exe.display())).is_ok()
    } else {
        match key.delete_value("Ray Color") { Ok(()) => true, Err(e) => e.kind() == std::io::ErrorKind::NotFound }
    }
}
#[cfg(not(windows))]
pub fn autostart(_: bool) -> bool { true }
