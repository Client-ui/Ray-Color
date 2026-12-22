//! Click-through overlay and global hotkey, on their own thread so they keep working when minimised.
use crate::crosshair::{self, Cross};
use std::sync::{Arc, Mutex};

#[derive(Default)]
pub struct Shared { pub cross: Cross, pub key: u32, pub warning: String, pub monitors: Vec<[i32; 4]>, pub quit: bool }
pub type Handle = Arc<Mutex<Shared>>;

#[cfg(not(windows))]
pub fn start(_: Handle, _: eframe::egui::Context) {}

#[cfg(windows)]
pub fn start(shared: Handle, ctx: eframe::egui::Context) { std::thread::spawn(move || unsafe { win::run(shared, ctx) }); }

#[cfg(windows)]
mod win {
    use super::*;
    use std::ptr::{null, null_mut};
    use std::time::Instant;
    use windows_sys::Win32::{Foundation::*, Graphics::Gdi::*, System::LibraryLoader::GetModuleHandleW,
        UI::Input::KeyboardAndMouse::*, UI::WindowsAndMessaging::*};

    unsafe extern "system" fn collect(m: HMONITOR, _: HDC, _: *mut RECT, data: LPARAM) -> BOOL {
        let list = &mut *(data as *mut Vec<(bool, [i32; 4])>);
        let mut i: MONITORINFO = std::mem::zeroed();
        i.cbSize = std::mem::size_of::<MONITORINFO>() as u32;
        if GetMonitorInfoW(m, &mut i) != 0 {
            let r = i.rcMonitor;
            list.push((i.dwFlags & 1 != 0, [r.left, r.top, r.right - r.left, r.bottom - r.top]));
        }
        1
    }
    unsafe fn monitors() -> Vec<[i32; 4]> {
        let mut list: Vec<(bool, [i32; 4])> = Vec::new();
        EnumDisplayMonitors(null_mut(), null(), Some(collect), &mut list as *mut _ as LPARAM);
        list.sort_by_key(|m| !m.0); // primary first
        list.into_iter().map(|m| m.1).collect()
    }

    unsafe fn show(hwnd: HWND, f: &crosshair::Frame, x: i32, y: i32, opacity: i32) {
        let side = f.side as i32;
        let screen = GetDC(null_mut());
        let dc = CreateCompatibleDC(screen);
        let mut info: BITMAPINFO = std::mem::zeroed();
        info.bmiHeader = BITMAPINFOHEADER { biSize: std::mem::size_of::<BITMAPINFOHEADER>() as u32,
            biWidth: side, biHeight: -side, biPlanes: 1, biBitCount: 32, ..std::mem::zeroed() };
        let mut bits = null_mut();
        let bmp = CreateDIBSection(dc, &info, DIB_RGB_COLORS, &mut bits, null_mut(), 0);
        if !bmp.is_null() {
            let out = std::slice::from_raw_parts_mut(bits as *mut u8, f.rgba.len());
            for (d, s) in out.chunks_exact_mut(4).zip(f.rgba.chunks_exact(4)) {
                let a = s[3] as u16;
                d.copy_from_slice(&[(s[2] as u16 * a / 255) as u8, (s[1] as u16 * a / 255) as u8,
                    (s[0] as u16 * a / 255) as u8, s[3]]);
            }
            let old = SelectObject(dc, bmp);
            let blend = BLENDFUNCTION { BlendOp: 0, BlendFlags: 0, SourceConstantAlpha: (opacity * 255 / 100) as u8, AlphaFormat: 1 };
            let (pos, size, src) = (POINT { x, y }, SIZE { cx: side, cy: side }, POINT { x: 0, y: 0 });
            UpdateLayeredWindow(hwnd, screen, &pos, &size, dc, &src, 0, &blend, ULW_ALPHA);
            SelectObject(dc, old);
            DeleteObject(bmp);
        }
        DeleteDC(dc);
        ReleaseDC(null_mut(), screen);
    }

    pub unsafe fn run(shared: Handle, ctx: eframe::egui::Context) {
        let class: Vec<u16> = "RayColorOverlay\0".encode_utf16().collect();
        let instance = GetModuleHandleW(null());
        let wc = WNDCLASSW { lpfnWndProc: Some(crate::system::tray_proc), hInstance: instance, lpszClassName: class.as_ptr(), ..std::mem::zeroed() };
        RegisterClassW(&wc);
        let hwnd = CreateWindowExW(WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
            class.as_ptr(), class.as_ptr(), WS_POPUP, 0, 0, 1, 1, null_mut(), null_mut(), instance, null());
        if hwnd.is_null() { shared.lock().unwrap().warning = "Could not create the overlay window.".into(); return; }
        crate::system::tray_add(hwnd, instance, shared.clone(), ctx.clone());
        SetTimer(hwnd, 1, 15, None);
        RegisterHotKey(null_mut(), 2, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, b'N' as u32);
        let start = Instant::now();
        let (mut key, mut spread, mut tick) = (0u32, 0.0f32, 0u32);
        let mut screens = monitors();
        let mut last: Option<(Cross, [i32; 4], i32, u32)> = None;
        let mut msg: MSG = std::mem::zeroed();
        while GetMessageW(&mut msg, null_mut(), 0, 0) > 0 {
            if msg.message == WM_HOTKEY && msg.wParam == 2 { crate::display::native(); continue; }
            if msg.message == WM_HOTKEY {
                let mut s = shared.lock().unwrap();
                s.cross.enabled = !s.cross.enabled;
                ctx.request_repaint();
                continue;
            }
            if msg.message != WM_TIMER { DispatchMessageW(&msg); continue; }
            tick = tick.wrapping_add(1);
            if tick % 64 == 0 { screens = monitors(); last = None; }
            let (cfg, wanted) = { let mut s = shared.lock().unwrap(); s.monitors = screens.clone(); (s.cross.clone(), s.key) };
            if wanted != key {
                UnregisterHotKey(null_mut(), 1);
                key = wanted;
                let ok = RegisterHotKey(null_mut(), 1, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, key) != 0;
                shared.lock().unwrap().warning = if ok { String::new() } else { "Another app is using that shortcut.".into() };
                ctx.request_repaint();
            }
            let down = |vk: u16| GetAsyncKeyState(vk as i32) as u16 & 0x8000 != 0;
            let target = if cfg.bloom && down(VK_LBUTTON) { 1.0 } else { 0.0 };
            spread = if spread < target { (spread + 0.25).min(1.0) } else { (spread - 0.125f32).max(target) };
            let visible = cfg.enabled && !(cfg.hide_ads && down(VK_RBUTTON));
            let Some(mon) = screens.get(cfg.monitor as usize).or(screens.first()).copied() else { continue };
            if !visible { ShowWindow(hwnd, SW_HIDE); last = None; continue; }
            let factor = cfg.factor(mon[3]);
            let room = if cfg.bloom { ((6.0 * factor).round() as i32).max(3) } else { 0 };
            let extra = (spread * room as f32).round() as i32;
            let hue = if cfg.rainbow { (start.elapsed().as_millis() / 40 % 100) as u32 } else { 0 };
            let state = (cfg.clone(), mon, extra, hue);
            if last.as_ref() == Some(&state) { continue; }
            let scaled = cfg.scaled(factor);
            let color = if cfg.rainbow {
                let [r, g, b, _] = eframe::egui::Color32::from(eframe::egui::ecolor::Hsva::new(hue as f32 / 100.0, 1.0, 1.0, 1.0)).to_array();
                [r, g, b]
            } else { crosshair::rgb(&cfg.color).unwrap_or([0, 255, 255]) };
            let frame = if cfg.shape == "Image" {
                match crosshair::picture(&cfg.image, factor) { Ok(f) => Some(f), Err(e) => { shared.lock().unwrap().warning = e; None } }
            } else { Some(crosshair::render(&scaled, color, extra, room)) };
            last = Some(state);
            let Some(frame) = frame else { ShowWindow(hwnd, SW_HIDE); continue };
            let half = frame.side as i32 / 2;
            show(hwnd, &frame, mon[0] + mon[2] / 2 - half + scaled.offset_x, mon[1] + mon[3] / 2 - half + scaled.offset_y, cfg.opacity);
            ShowWindow(hwnd, SW_SHOWNOACTIVATE);
            SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
        }
    }
}
