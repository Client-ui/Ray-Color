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
    pub fn set(m: Mode) -> bool {
        let mut d = blank();
        d.dmPelsWidth = m.0; d.dmPelsHeight = m.1; d.dmDisplayFrequency = m.2; d.dmBitsPerPel = 32;
        d.dmFields = DM_PELSWIDTH | DM_PELSHEIGHT | DM_DISPLAYFREQUENCY | DM_BITSPERPEL;
        unsafe {
            ChangeDisplaySettingsW(&d, CDS_TEST) == DISP_CHANGE_SUCCESSFUL
                && ChangeDisplaySettingsW(&d, CDS_FULLSCREEN) == DISP_CHANGE_SUCCESSFUL
        }
    }
    /// Back to what Windows has saved, including scaling.
    pub fn native() -> bool {
        unsafe {
            let a = !super::marker().exists() || SetDisplayConfig(0, std::ptr::null(), 0, std::ptr::null(), SDC_USE_DATABASE_CURRENT | SDC_APPLY) == 0;
            let b = ChangeDisplaySettingsW(std::ptr::null(), 0) == DISP_CHANGE_SUCCESSFUL;
            let _ = std::fs::remove_file(super::marker());
            a && b
        }
    }

    type Config = (Vec<DISPLAYCONFIG_PATH_INFO>, Vec<DISPLAYCONFIG_MODE_INFO>, usize);

    /// Active display setup plus the index of the primary monitor's path.
    unsafe fn config() -> Option<Config> {
        let (mut np, mut nm) = (0, 0);
        if GetDisplayConfigBufferSizes(QDC_ONLY_ACTIVE_PATHS, &mut np, &mut nm) != 0 { return None; }
        let mut paths: Vec<DISPLAYCONFIG_PATH_INFO> = vec![std::mem::zeroed(); np as usize];
        let mut modes: Vec<DISPLAYCONFIG_MODE_INFO> = vec![std::mem::zeroed(); nm as usize];
        if QueryDisplayConfig(QDC_ONLY_ACTIVE_PATHS, &mut np, paths.as_mut_ptr(), &mut nm, modes.as_mut_ptr(), std::ptr::null_mut()) != 0 { return None; }
        paths.truncate(np as usize);
        modes.truncate(nm as usize);
        let primary = paths.iter().position(|p| modes.get(p.sourceInfo.Anonymous.modeInfoIdx as usize).is_some_and(|m|
            m.infoType == DISPLAYCONFIG_MODE_INFO_TYPE_SOURCE && m.Anonymous.sourceMode.position.x == 0 && m.Anonymous.sourceMode.position.y == 0))?;
        Some((paths, modes, primary))
    }

    /// (desktop size, size actually sent to the monitor, scaling)
    unsafe fn current() -> Option<((u32, u32), (u32, u32), i32)> {
        let (paths, modes, i) = config()?;
        let path = &paths[i];
        let source = modes.get(path.sourceInfo.Anonymous.modeInfoIdx as usize)?.Anonymous.sourceMode;
        let signal = modes.get(path.targetInfo.Anonymous.modeInfoIdx as usize)?.Anonymous.targetMode.targetVideoSignalInfo;
        Some(((source.width, source.height), (signal.activeSize.cx, signal.activeSize.cy), path.targetInfo.scaling))
    }

    /// Stretched full screen on the primary monitor. The monitor keeps receiving its normal
    /// signal and the GPU scales the smaller desktop up to it, so there are no black bars.
    /// Not saved to the Windows database, so it is temporary.
    pub fn stretched(width: u32, height: u32) -> Result<(), String> {
        unsafe {
            native(); // start from the normal desktop, so the output timing is the native one
            let (mut paths, mut modes, i) = config().ok_or("Could not read the display setup.")?;
            let s = paths[i].sourceInfo.Anonymous.modeInfoIdx as usize;
            let t = paths[i].targetInfo.Anonymous.modeInfoIdx as usize;
            let output = modes.get(t).ok_or("Could not read the monitor timing.")?.Anonymous.targetMode.targetVideoSignalInfo.activeSize;
            if width > output.cx || height > output.cy { return Err("That is larger than your monitor.".into()); }
            modes[s].Anonymous.sourceMode.width = width;
            modes[s].Anonymous.sourceMode.height = height;
            paths[i].targetInfo.scaling = DISPLAYCONFIG_SCALING_STRETCHED;
            let base = SDC_USE_SUPPLIED_DISPLAY_CONFIG | SDC_APPLY;
            let mut code = 0;
            // strict first; only then let the driver adjust the request
            for extra in [0, SDC_ALLOW_CHANGES] {
                code = SetDisplayConfig(paths.len() as u32, paths.as_ptr(), modes.len() as u32, modes.as_ptr(), base | extra);
                match current() {
                    Some((desk, signal, scaling)) if code == 0 && desk == (width, height) && signal == (output.cx, output.cy)
                        && scaling == DISPLAYCONFIG_SCALING_STRETCHED => {
                        let _ = std::fs::create_dir_all(crate::folder()).and_then(|_| std::fs::write(super::marker(), "on"));
                        return Ok(());
                    }
                    _ => {}
                }
            }
            native();
            Err(format!("Your graphics driver refused stretching (code {code}). Turn on GPU scaling in its control panel, then try again."))
        }
    }
}
#[cfg(windows)]
pub use win::*;

/// Exists while a stretched mode is on, so a crash can be undone at the next start.
pub fn marker() -> std::path::PathBuf { crate::folder().join("ray_color_rust_scaling.txt") }
pub fn recover() { if marker().exists() { native(); } }
#[cfg(not(windows))]
pub fn modes() -> Vec<Mode> { Vec::new() }
#[cfg(not(windows))]
pub fn set(_: Mode) -> bool { false }
#[cfg(not(windows))]
pub fn stretched(_: u32, _: u32) -> Result<(), String> { Ok(()) }
#[cfg(not(windows))]
pub fn native() -> bool { false }
