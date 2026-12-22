//! Temporary resolution changes and GPU scaling for the primary monitor. Nothing is saved to the registry.
pub type Mode = (u32, u32, u32); // width, height, hertz

#[cfg(windows)]
mod win {
    use super::Mode;
    use windows_sys::Win32::{Devices::Display::*, Graphics::Gdi::*};

    fn blank() -> DEVMODEW {
        let mut d: DEVMODEW = unsafe { std::mem::zeroed() };
        d.dmSize = std::mem::size_of::<DEVMODEW>() as u16;
        d
    }
    pub fn modes() -> Vec<Mode> {
        let (mut d, mut out) = (blank(), Vec::new());
        let mut i = 0;
        while unsafe { EnumDisplaySettingsW(std::ptr::null(), i, &mut d) } != 0 {
            if d.dmBitsPerPel == 32 { out.push((d.dmPelsWidth, d.dmPelsHeight, d.dmDisplayFrequency)); }
            i += 1;
        }
        out.sort_by(|a, b| b.cmp(a));
        out.dedup();
        out
    }
    /// Tested first. CDS_FULLSCREEN makes it temporary: Windows drops it if the app dies.
    pub fn set(m: Mode, stretch: bool) -> bool {
        let mut d = blank();
        d.dmPelsWidth = m.0; d.dmPelsHeight = m.1; d.dmDisplayFrequency = m.2; d.dmBitsPerPel = 32;
        d.dmFields = DM_PELSWIDTH | DM_PELSHEIGHT | DM_DISPLAYFREQUENCY | DM_BITSPERPEL;
        unsafe {
            if stretch { // ask for full-screen scaling with the mode itself, if the driver allows it
                let mut s = d;
                s.dmFields |= DM_DISPLAYFIXEDOUTPUT;
                s.Anonymous1.Anonymous2.dmDisplayFixedOutput = DMDFO_STRETCH;
                if ChangeDisplaySettingsW(&s, CDS_TEST) == DISP_CHANGE_SUCCESSFUL && ChangeDisplaySettingsW(&s, CDS_FULLSCREEN) == DISP_CHANGE_SUCCESSFUL { return true; }
            }
            ChangeDisplaySettingsW(&d, CDS_TEST) == DISP_CHANGE_SUCCESSFUL
                && ChangeDisplaySettingsW(&d, CDS_FULLSCREEN) == DISP_CHANGE_SUCCESSFUL
        }
    }
    pub fn native() -> bool { unsafe { ChangeDisplaySettingsW(std::ptr::null(), 0) == DISP_CHANGE_SUCCESSFUL } }

    fn current_scaling() -> Option<i32> {
        unsafe {
            let (mut np, mut nm) = (0, 0);
            if GetDisplayConfigBufferSizes(QDC_ONLY_ACTIVE_PATHS, &mut np, &mut nm) != 0 { return None; }
            let mut paths: Vec<DISPLAYCONFIG_PATH_INFO> = vec![std::mem::zeroed(); np as usize];
            let mut modes: Vec<DISPLAYCONFIG_MODE_INFO> = vec![std::mem::zeroed(); nm as usize];
            if QueryDisplayConfig(QDC_ONLY_ACTIVE_PATHS, &mut np, paths.as_mut_ptr(), &mut nm, modes.as_mut_ptr(), std::ptr::null_mut()) != 0 { return None; }
            paths.iter().take(np as usize).find(|p| modes.get(p.sourceInfo.Anonymous.modeInfoIdx as usize)
                .is_some_and(|m| m.infoType == DISPLAYCONFIG_MODE_INFO_TYPE_SOURCE && m.Anonymous.sourceMode.position.x == 0 && m.Anonymous.sourceMode.position.y == 0))
                .map(|p| p.targetInfo.scaling)
        }
    }
    /// Sets the primary monitor's scaling and returns the previous value.
    pub fn scaling(wanted: i32) -> Result<i32, String> {
        unsafe {
            let (mut np, mut nm) = (0, 0);
            if GetDisplayConfigBufferSizes(QDC_ONLY_ACTIVE_PATHS, &mut np, &mut nm) != 0 { return Err("Could not read the display setup.".into()); }
            let mut paths: Vec<DISPLAYCONFIG_PATH_INFO> = vec![std::mem::zeroed(); np as usize];
            let mut modes: Vec<DISPLAYCONFIG_MODE_INFO> = vec![std::mem::zeroed(); nm as usize];
            if QueryDisplayConfig(QDC_ONLY_ACTIVE_PATHS, &mut np, paths.as_mut_ptr(), &mut nm, modes.as_mut_ptr(), std::ptr::null_mut()) != 0 {
                return Err("Could not read the display setup.".into());
            }
            let primary = paths.iter().take(np as usize).position(|p| {
                modes.get(p.sourceInfo.Anonymous.modeInfoIdx as usize).is_some_and(|m| {
                    m.infoType == DISPLAYCONFIG_MODE_INFO_TYPE_SOURCE && m.Anonymous.sourceMode.position.x == 0 && m.Anonymous.sourceMode.position.y == 0
                })
            }).ok_or("Could not find the primary monitor.")?;
            let before = paths[primary].targetInfo.scaling;
            paths[primary].targetInfo.scaling = wanted;
            for step in [SDC_VALIDATE, SDC_APPLY] {
                let code = SetDisplayConfig(np, paths.as_ptr(), nm, modes.as_ptr(), SDC_USE_SUPPLIED_DISPLAY_CONFIG | SDC_ALLOW_CHANGES | step);
                if code != 0 { return Err(format!("The graphics driver refused (error {code}). Use your GPU control panel.")); }
            }
            // read it back: some drivers accept the call and then keep their own mode
            if wanted == 3 && current_scaling() != Some(3) {
                return Err("Your graphics driver ignored stretching. Turn on full-screen GPU scaling in its control panel (see the note on the Display page).".into());
            }
            Ok(before)
        }
    }
}
#[cfg(windows)]
pub use win::*;

fn marker() -> std::path::PathBuf { crate::folder().join("ray_color_rust_scaling.txt") }
/// Stretched on, remembering what Windows had. Off (or exit, or next launch) puts it back.
pub fn stretch(on: bool) -> Result<(), String> {
    #[cfg(windows)]
    {
        let saved = std::fs::read_to_string(marker()).ok().and_then(|s| s.trim().parse::<i32>().ok());
        if on {
            let before = scaling(3)?; // 3 = stretched
            if saved.is_none() {
                if let Err(e) = std::fs::create_dir_all(crate::folder()).and_then(|_| std::fs::write(marker(), before.to_string())) {
                    let _ = scaling(before); // no undo record, so do not keep the change
                    return Err(e.to_string());
                }
            }
        } else if let Some(before) = saved {
            scaling(before)?;
            let _ = std::fs::remove_file(marker());
        }
    }
    let _ = on;
    Ok(())
}
#[cfg(not(windows))]
pub fn modes() -> Vec<Mode> { Vec::new() }
#[cfg(not(windows))]
pub fn set(_: Mode, _: bool) -> bool { false }
#[cfg(not(windows))]
pub fn native() -> bool { false }
