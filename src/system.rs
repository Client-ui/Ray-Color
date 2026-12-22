//! Windows shell pieces: single instance, rounded window corners, hiding to the tray.
use crate::overlay::Handle;

#[cfg(windows)]
mod win {
    use super::*;
    use std::sync::{atomic::{AtomicIsize, Ordering::SeqCst}, OnceLock};
    use windows_sys::{w, Win32::{Foundation::*, Graphics::Dwm::*, System::Threading::*, UI::Shell::*, UI::WindowsAndMessaging::*}};

    const TRAY: u32 = WM_APP + 1;
    static MAIN: AtomicIsize = AtomicIsize::new(0);
    static OVERLAY: AtomicIsize = AtomicIsize::new(0);
    static APP: OnceLock<(Handle, eframe::egui::Context)> = OnceLock::new();

    fn main_window() -> HWND { MAIN.load(SeqCst) as HWND }

    pub fn first_instance() -> bool {
        unsafe {
            // the handle is left open on purpose: it lives as long as the process
            CreateMutexW(std::ptr::null(), 0, w!("RayColorSingleInstance"));
            if GetLastError() != ERROR_ALREADY_EXISTS { return true; }
            let other = FindWindowW(w!("Window Class"), w!("Ray Color"));
            if !other.is_null() { show(other); }
            false
        }
    }
    unsafe fn show(w: HWND) {
        ShowWindow(w, SW_SHOW);
        if IsIconic(w) != 0 { ShowWindow(w, SW_RESTORE); }
        SetForegroundWindow(w);
    }

    /// Find our own window and ask Windows 11 for rounded corners (Windows 10 stays square).
    pub fn setup_window(_: &Handle) {
        unsafe {
            let mut w: HWND = std::ptr::null_mut();
            loop {
                w = FindWindowExW(std::ptr::null_mut(), w, std::ptr::null(), w!("Ray Color"));
                if w.is_null() { return; }
                let mut owner = 0;
                GetWindowThreadProcessId(w, &mut owner);
                if owner == GetCurrentProcessId() { break; }
            }
            MAIN.store(w as isize, SeqCst);
            let round = DWMWCP_ROUND;
            DwmSetWindowAttribute(w, DWMWA_WINDOW_CORNER_PREFERENCE as u32, &round as *const _ as _, std::mem::size_of_val(&round) as u32);
        }
    }
    pub fn hide_window() { if !main_window().is_null() { unsafe { ShowWindow(main_window(), SW_HIDE); } } }

    unsafe fn icon_data(hwnd: HWND) -> NOTIFYICONDATAW {
        let mut d: NOTIFYICONDATAW = std::mem::zeroed();
        d.cbSize = std::mem::size_of::<NOTIFYICONDATAW>() as u32;
        d.hWnd = hwnd;
        d.uID = 1;
        d
    }
    pub unsafe fn tray_add(hwnd: HWND, instance: HINSTANCE, shared: Handle, ctx: eframe::egui::Context) {
        let _ = APP.set((shared, ctx));
        OVERLAY.store(hwnd as isize, SeqCst);
        let mut d = icon_data(hwnd);
        d.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP;
        d.uCallbackMessage = TRAY;
        d.hIcon = LoadIconW(instance, 1 as _); // resource 1 is the exe icon
        if d.hIcon.is_null() { d.hIcon = LoadIconW(std::ptr::null_mut(), IDI_APPLICATION); }
        for (to, from) in d.szTip.iter_mut().zip("Ray Color".encode_utf16()) { *to = from; }
        Shell_NotifyIconW(NIM_ADD, &d);
    }
    pub fn tray_remove() {
        unsafe { Shell_NotifyIconW(NIM_DELETE, &icon_data(OVERLAY.load(SeqCst) as HWND)); }
    }

    pub unsafe extern "system" fn tray_proc(hwnd: HWND, msg: u32, wp: WPARAM, lp: LPARAM) -> LRESULT {
        if msg != TRAY { return DefWindowProcW(hwnd, msg, wp, lp); }
        let Some((shared, ctx)) = APP.get() else { return 0 };
        match lp as u32 {
            WM_LBUTTONUP => show(main_window()),
            WM_RBUTTONUP => {
                let menu = CreatePopupMenu();
                for (id, text) in [(1, w!("Open Ray Color")), (2, w!("Toggle crosshair")), (3, w!("Quit"))] { AppendMenuW(menu, MF_STRING, id, text); }
                let mut p = POINT { x: 0, y: 0 };
                GetCursorPos(&mut p);
                SetForegroundWindow(hwnd); // so the menu closes when clicking elsewhere
                let choice = TrackPopupMenu(menu, TPM_RETURNCMD | TPM_RIGHTBUTTON, p.x, p.y, 0, hwnd, std::ptr::null());
                DestroyMenu(menu);
                match choice {
                    1 => show(main_window()),
                    2 => { let mut s = shared.lock().unwrap(); s.cross.enabled = !s.cross.enabled; }
                    3 => {
                        shared.lock().unwrap().quit = true;
                        show(main_window()); // a hidden window does not process the close
                        PostMessageW(main_window(), WM_CLOSE, 0, 0);
                    }
                    _ => {}
                }
            }
            _ => {}
        }
        ctx.request_repaint();
        0
    }
}
#[cfg(windows)]
pub use win::*;
#[cfg(not(windows))]
pub fn first_instance() -> bool { true }
#[cfg(not(windows))]
pub fn setup_window(_: &Handle) {}
#[cfg(not(windows))]
pub fn hide_window() {}
#[cfg(not(windows))]
pub fn tray_remove() {}
