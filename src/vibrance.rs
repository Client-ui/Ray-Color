//! Digital vibrance: NVIDIA's own control when present, otherwise the Windows color effect.
//! All calls come from the interface thread.

#[cfg(windows)]
mod win {
    use std::cell::RefCell;
    use windows_sys::Win32::{Foundation::POINT, Graphics::Gdi::*, System::LibraryLoader::*, UI::Magnification::*};

    #[repr(C)]
    struct Dvc { version: u32, current: i32, min: i32, max: i32, default: i32 }
    type Handle = *mut core::ffi::c_void;
    type SetFn = unsafe extern "C" fn(Handle, u32, *mut Dvc) -> i32;
    enum Backend { Nvidia { handle: Handle, set: SetFn, min: i32, max: i32, original: i32 }, Windows, None }
    thread_local!(static STATE: RefCell<Option<Backend>> = const { RefCell::new(None) });

    fn marker() -> std::path::PathBuf { crate::folder().join("ray_color_rust_vibrance.txt") }
    fn info() -> Dvc { Dvc { version: std::mem::size_of::<Dvc>() as u32 | 0x10000, current: 0, min: 0, max: 0, default: 0 } }

    unsafe fn nvidia() -> Option<Backend> {
        let dll = LoadLibraryW(windows_sys::w!("nvapi64.dll"));
        if dll.is_null() { return None; }
        let query: unsafe extern "C" fn(u32) -> usize = std::mem::transmute(GetProcAddress(dll, windows_sys::s!("nvapi_QueryInterface"))?);
        let f = |id: u32| Some(query(id)).filter(|a| *a != 0);
        let init: unsafe extern "C" fn() -> i32 = std::mem::transmute(f(0x0150E828)?);
        if init() != 0 { return None; }
        let associated: unsafe extern "C" fn(*const u8, *mut Handle) -> i32 = std::mem::transmute(f(0x35C29134)?);
        let enumerate: unsafe extern "C" fn(u32, *mut Handle) -> i32 = std::mem::transmute(f(0x9ABDD40D)?);
        let get: SetFn = std::mem::transmute(f(0x0E45002D)?);
        let set: SetFn = std::mem::transmute(f(0x4A82C2B1)?);
        let mut m: MONITORINFOEXW = std::mem::zeroed();
        m.monitorInfo.cbSize = std::mem::size_of::<MONITORINFOEXW>() as u32;
        GetMonitorInfoW(MonitorFromPoint(POINT { x: 0, y: 0 }, MONITOR_DEFAULTTOPRIMARY), &mut m.monitorInfo);
        let name: Vec<u8> = m.szDevice.iter().take_while(|c| **c != 0).map(|c| *c as u8).chain([0]).collect();
        let mut handle: Handle = std::ptr::null_mut();
        if associated(name.as_ptr(), &mut handle) != 0 && enumerate(0, &mut handle) != 0 { return None; }
        let mut i = info();
        if handle.is_null() || get(handle, 0, &mut i) != 0 || i.max <= i.min { return None; }
        // a leftover file means we did not exit cleanly: it holds the real original level
        let saved = std::fs::read_to_string(marker()).ok().and_then(|s| s.trim().parse::<i32>().ok());
        Some(Backend::Nvidia { handle, set, min: i.min, max: i.max, original: saved.unwrap_or(i.current) })
    }

    unsafe fn saturate(percent: f32) -> bool {
        // 0% = 0.25x, 50% = unchanged, 100% = 2x
        let s = if percent <= 50.0 { 0.25 + 0.75 * percent / 50.0 } else { 1.0 + (percent - 50.0) / 50.0 };
        let mut e: MAGCOLOREFFECT = std::mem::zeroed();
        for (i, v) in e.transform.iter_mut().enumerate() {
            let (row, col) = (i / 5, i % 5);
            *v = if row < 3 && col < 3 { (1.0 - s) * [0.2126, 0.7152, 0.0722][row] + if row == col { s } else { 0.0 } }
                else if row == col { 1.0 } else { 0.0 };
        }
        MagSetFullscreenColorEffect(&e) != 0
    }

    fn with<R>(use_it: impl FnOnce(&Backend) -> R) -> R {
        STATE.with_borrow_mut(|s| use_it(s.get_or_insert_with(|| unsafe {
            let found = nvidia().unwrap_or_else(|| if MagInitialize() != 0 && saturate(50.0) { Backend::Windows } else { Backend::None });
            if let Backend::Nvidia { handle, set, original, .. } = &found {
                if marker().exists() {
                    let mut i = info();
                    i.current = *original;
                    if set(*handle, 0, &mut i) == 0 { let _ = std::fs::remove_file(marker()); }
                }
            }
            found
        })))
    }

    pub fn set(percent: f32) -> bool {
        let percent = percent.clamp(0.0, 100.0);
        with(|b| unsafe {
            match b {
                Backend::Nvidia { handle, set, min, max, original } => {
                    if std::fs::create_dir_all(crate::folder()).and_then(|_| std::fs::write(marker(), original.to_string())).is_err() { return false; }
                    let mut i = info();
                    i.current = (*min as f32 + (*max - *min) as f32 * percent / 100.0).round() as i32;
                    set(*handle, 0, &mut i) == 0
                }
                Backend::Windows => saturate(percent),
                Backend::None => false,
            }
        })
    }
    pub fn restore() -> bool {
        with(|b| unsafe {
            match b {
                Backend::Nvidia { handle, set, original, .. } => {
                    if !marker().exists() { return true; }
                    let mut i = info();
                    i.current = *original;
                    let ok = set(*handle, 0, &mut i) == 0;
                    if ok { let _ = std::fs::remove_file(marker()); }
                    ok
                }
                Backend::Windows => saturate(50.0),
                Backend::None => true,
            }
        })
    }
    /// The slider position that matches what the screen had before Ray Color.
    pub fn baseline() -> f32 {
        with(|b| match b { Backend::Nvidia { min, max, original, .. } => (100.0 * (original - min) as f32 / (max - min) as f32).round(), _ => 50.0 })
    }
    pub fn describe() -> &'static str {
        with(|b| match b {
            Backend::Nvidia { .. } => "NVIDIA Digital Vibrance: the same setting as the NVIDIA control panel. Works in fullscreen games.",
            Backend::Windows => "No NVIDIA control found, so a Windows saturation effect is used: desktop and borderless games only, not exclusive fullscreen.",
            Backend::None => "Vibrance is not available here. Try your graphics control panel.",
        })
    }
}
#[cfg(windows)]
pub use win::*;
#[cfg(not(windows))]
pub fn set(_: f32) -> bool { true }
#[cfg(not(windows))]
pub fn restore() -> bool { true }
#[cfg(not(windows))]
pub fn baseline() -> f32 { 50.0 }
#[cfg(not(windows))]
pub fn describe() -> &'static str { "NVIDIA Digital Vibrance: the same setting as the NVIDIA control panel. Works in fullscreen games." }
