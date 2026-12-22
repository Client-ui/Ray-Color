//! Gamma, brightness, contrast and warmth. The original ramp is saved to disk before any change.
use serde::{Deserialize, Serialize};

#[derive(Clone, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Color { pub gamma: f32, pub brightness: f32, pub contrast: f32, pub warmth: f32, pub apply_on_start: bool, pub vibrance: Option<f32> }
impl Default for Color {
    fn default() -> Self { Color { gamma: 1.0, brightness: 0.0, contrast: 100.0, warmth: 0.0, apply_on_start: true, vibrance: None } }
}
impl Color {
    pub fn sanitize(&mut self) {
        self.gamma = self.gamma.clamp(0.7, 1.5); self.brightness = self.brightness.clamp(-25.0, 25.0);
        self.contrast = self.contrast.clamp(80.0, 125.0); self.warmth = self.warmth.clamp(0.0, 100.0);
        self.vibrance = self.vibrance.map(|v| v.clamp(0.0, 100.0));
    }
}
pub const PRESETS: [(&str, f32, f32, f32, f32); 9] = [("Default", 1.0, 0.0, 100.0, 0.0), ("Night", 1.0, -8.0, 94.0, 80.0),
    ("High Clarity", 1.12, 0.0, 110.0, 0.0), ("FPS Competitive", 1.25, 4.0, 108.0, 0.0), ("Shadow Lift", 1.35, 6.0, 112.0, 0.0),
    ("Vivid", 1.05, 0.0, 108.0, 0.0), ("Cinema", 0.92, -3.0, 112.0, 12.0), ("Sunset", 1.0, -2.0, 104.0, 45.0), ("Muted", 1.0, 0.0, 96.0, 0.0)];
type Ramp = [[u16; 256]; 3];

fn build(original: &Ramp, c: &Color) -> Ramp {
    let w = c.warmth / 100.0;
    let mut out = [[0u16; 256]; 3];
    for (ch, scale) in [1.0, 1.0 - 0.15 * w, 1.0 - 0.40 * w].into_iter().enumerate() {
        let mut previous = 0u16;
        for i in 0..256 {
            let y = ((i as f32 / 255.0).powf(1.0 / c.gamma) - 0.5) * (c.contrast / 100.0) + 0.5 + c.brightness / 200.0;
            let pos = y.clamp(0.0, 1.0) * 255.0;
            let low = pos as usize;
            let (a, b) = (original[ch][low] as f32, original[ch][(low + 1).min(255)] as f32);
            previous = previous.max(((a + (b - a) * (pos - low as f32)) * scale).round().clamp(0.0, 65535.0) as u16);
            out[ch][i] = previous;
        }
    }
    out
}

#[cfg(windows)]
fn device(ramp: &mut Ramp, write: bool) -> bool {
    use windows_sys::Win32::{Graphics::Gdi::*, UI::ColorSystem::*};
    unsafe {
        let dc = GetDC(std::ptr::null_mut());
        let ok = if write { SetDeviceGammaRamp(dc, ramp.as_ptr() as _) } else { GetDeviceGammaRamp(dc, ramp.as_mut_ptr() as _) };
        ReleaseDC(std::ptr::null_mut(), dc);
        ok != 0
    }
}
#[cfg(not(windows))]
fn device(_: &mut Ramp, _: bool) -> bool { false }

fn backup() -> std::path::PathBuf { crate::folder().join("ray_color_rust_ramp.bin") }

/// Put the saved original back. Also used at startup to recover after a crash.
pub fn restore() -> bool {
    let Ok(bytes) = std::fs::read(backup()) else { return true };
    if bytes.len() != 1536 { return false; }
    let mut r: Ramp = [[0; 256]; 3];
    for (v, b) in r.iter_mut().flatten().zip(bytes.chunks_exact(2)) { *v = u16::from_le_bytes([b[0], b[1]]); }
    let ok = device(&mut r, true);
    if ok { let _ = std::fs::remove_file(backup()); }
    ok
}

pub fn apply(c: &Color) -> bool {
    if !restore() { return false; }
    let mut original: Ramp = [[0; 256]; 3];
    if !device(&mut original, false) { return false; }
    let bytes: Vec<u8> = original.iter().flatten().flat_map(|v| v.to_le_bytes()).collect();
    if std::fs::create_dir_all(crate::folder()).and_then(|_| std::fs::write(backup(), bytes)).is_err() { return false; }
    let ok = device(&mut build(&original, c), true);
    if !ok { restore(); }
    ok
}
