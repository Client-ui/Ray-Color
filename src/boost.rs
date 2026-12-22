//! Reversible Windows tweaks. Every old value is written to disk before it is changed.
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

pub const CV: &str = r"Software\Microsoft\Windows\CurrentVersion";
/// key, title, hint
pub const TWEAKS: [(&str, &str, &str); 16] = [
    ("power_plan", "High performance power plan", "Keeps the CPU from downclocking."), ("game_mode", "Windows Game Mode", "Prioritises the game."),
    ("dvr", "Turn off background recording", "Stops Game DVR."), ("capture", "Turn off game captures", "Disables Game Bar capture."),
    ("pad", "No Game Bar on controller button", "Avoids accidental overlays."), ("transparency", "Turn off transparency", "Less desktop GPU work."),
    ("visuals", "Performance visual effects", "May need a sign-out."), ("taskbar", "Turn off taskbar animations", "May need a sign-out."),
    ("minimize", "Turn off minimize animations", "May need a sign-out."), ("shadows", "Turn off icon label shadows", "May need a sign-out."),
    ("peek", "Turn off Aero Peek", "A small desktop saving."), ("menus", "Instant menus", "Snappier, not more FPS."),
    ("apps", "Limit background Store apps", "Mostly Windows 10."), ("toasts", "Silence notifications", "No pop-ups mid-game."),
    ("mouse", "Turn off mouse acceleration", "Aim consistency, after sign-out."), ("sticky", "No Sticky Keys shortcut", "After sign-out."),
];

#[derive(Serialize, Deserialize, Default)]
struct Undo { values: Vec<(String, String, Option<(u32, Vec<u8>)>)>, plan: Option<String>, made: Option<String> }
fn marker() -> std::path::PathBuf { crate::folder().join("ray_color_rust_boost.json") }
pub fn active() -> bool { marker().exists() }

#[cfg(windows)]
mod win {
    use super::*;
    use std::os::windows::process::CommandExt;
    use winreg::{enums::*, RegKey, RegValue};

    fn changes(key: &str) -> Vec<(String, &'static str, Result<u32, &'static str>)> {
        let cv = |s: &str| format!(r"{CV}\{s}");
        let adv = cv(r"Explorer\Advanced");
        let desk = r"Control Panel\Desktop".to_string();
        match key {
            "game_mode" => vec![(r"Software\Microsoft\GameBar".into(), "AutoGameModeEnabled", Ok(1))],
            "dvr" => vec![(r"System\GameConfigStore".into(), "GameDVR_Enabled", Ok(0))],
            "capture" => vec![(cv("GameDVR"), "AppCaptureEnabled", Ok(0))],
            "pad" => vec![(r"Software\Microsoft\GameBar".into(), "UseNexusForGameBarEnabled", Ok(0))],
            "transparency" => vec![(cv(r"Themes\Personalize"), "EnableTransparency", Ok(0))],
            "visuals" => vec![(cv(r"Explorer\VisualEffects"), "VisualFXSetting", Ok(2))],
            "taskbar" => vec![(adv, "TaskbarAnimations", Ok(0))],
            "minimize" => vec![(desk + r"\WindowMetrics", "MinAnimate", Err("0"))],
            "shadows" => vec![(adv, "ListviewShadow", Ok(0))],
            "peek" => vec![(r"Software\Microsoft\Windows\DWM".into(), "EnableAeroPeek", Ok(0))],
            "menus" => vec![(desk, "MenuShowDelay", Err("0"))],
            "apps" => vec![(cv("BackgroundAccessApplications"), "GlobalUserDisabled", Ok(1))],
            "toasts" => vec![(cv("PushNotifications"), "ToastEnabled", Ok(0))],
            "mouse" => ["MouseSpeed", "MouseThreshold1", "MouseThreshold2"].map(|n| (r"Control Panel\Mouse".to_string(), n, Err("0"))).to_vec(),
            "sticky" => vec![(r"Control Panel\Accessibility\StickyKeys".into(), "Flags", Err("506"))],
            _ => vec![],
        }
    }
    fn powercfg(args: &[&str]) -> Option<String> {
        let o = std::process::Command::new("powercfg").args(args).creation_flags(0x0800_0000).output().ok()?;
        o.status.success().then(|| String::from_utf8_lossy(&o.stdout).into_owned())
    }
    fn guid(text: &str) -> Option<String> {
        text.split_whitespace().find(|w| w.len() == 36 && w.matches('-').count() == 4).map(str::to_lowercase)
    }
    fn save(u: &Undo) -> bool {
        std::fs::create_dir_all(crate::folder()).and_then(|_| std::fs::write(marker(), serde_json::to_vec(u).unwrap_or_default())).is_ok()
    }

    pub fn apply(on: &BTreeSet<String>) -> String {
        if active() && !restore() { return "Could not undo the last boost, so nothing was changed.".into(); }
        let mut u = Undo::default();
        if !save(&u) { return "Could not write the undo file, so nothing was changed.".into(); }
        let (mut done, mut failed) = (0, 0);
        if on.contains("power_plan") {
            const HIGH: &str = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c";
            u.plan = powercfg(&["/getactivescheme"]).as_deref().and_then(guid);
            let mut ok = u.plan.is_some() && save(&u) && powercfg(&["/setactive", HIGH]).is_some();
            if !ok && u.plan.is_some() {
                u.made = powercfg(&["/duplicatescheme", HIGH]).as_deref().and_then(guid);
                save(&u);
                ok = u.made.as_deref().is_some_and(|g| powercfg(&["/setactive", g]).is_some());
            }
            if ok { done += 1 } else { failed += 1 }
        }
        let root = RegKey::predef(HKEY_CURRENT_USER);
        for (key, ..) in TWEAKS.iter().filter(|t| on.contains(t.0)) {
            for (path, name, value) in changes(key) {
                let result = (|| -> std::io::Result<()> {
                    let (k, _) = root.create_subkey(&path)?;
                    let old = match k.get_raw_value(name) {
                        Ok(v) => Some((v.vtype as u32, v.bytes.to_vec())),
                        Err(e) if e.kind() == std::io::ErrorKind::NotFound => None,
                        Err(e) => return Err(e),
                    };
                    u.values.push((path.clone(), name.into(), old));
                    if !save(&u) { return Err(std::io::ErrorKind::Other.into()); }
                    match value { Ok(n) => k.set_value(name, &n), Err(s) => k.set_value(name, &s) }
                })();
                if result.is_ok() { done += 1 } else { failed += 1 }
            }
        }
        format!("Boost on: {done} changes made, {failed} refused.")
    }

    fn kind(n: u32) -> RegType {
        match n { 1 => REG_SZ, 2 => REG_EXPAND_SZ, 3 => REG_BINARY, 4 => REG_DWORD, 7 => REG_MULTI_SZ, 11 => REG_QWORD, _ => REG_NONE }
    }
    pub fn restore() -> bool {
        let Ok(bytes) = std::fs::read(marker()) else { return true };
        let Ok(u) = serde_json::from_slice::<Undo>(&bytes) else { return false };
        let root = RegKey::predef(HKEY_CURRENT_USER);
        let mut ok = true;
        for (path, name, old) in u.values.iter().rev() {
            let Ok((k, _)) = root.create_subkey(path) else { ok = false; continue };
            ok &= match old {
                Some((t, data)) => k.set_raw_value(name, &RegValue { vtype: kind(*t), bytes: data.clone().into() }).is_ok(),
                None => match k.delete_value(name) { Ok(()) => true, Err(e) => e.kind() == std::io::ErrorKind::NotFound },
            };
        }
        if let Some(plan) = &u.plan { ok &= powercfg(&["/setactive", plan]).is_some(); }
        if ok {
            if let Some(made) = &u.made { powercfg(&["/delete", made]); }
            ok = std::fs::remove_file(marker()).is_ok();
        }
        ok
    }
}
#[cfg(windows)]
pub use win::{apply, restore};
#[cfg(not(windows))]
pub fn apply(_: &BTreeSet<String>) -> String { String::new() }
#[cfg(not(windows))]
pub fn restore() -> bool { true }
