//! Crosshair settings and the pixel renderer shared by the overlay and the preview.
use serde::{Deserialize, Serialize};

pub const SHAPES: [&str; 14] = ["Cross", "Dot", "Circle", "Cross + Dot", "T-Shape", "Circle + Dot", "Square", "X",
    "Diamond", "Chevron", "Corners", "Circle + Cross", "Triangle", "Image"];

#[derive(Clone, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Cross {
    pub shape: String, pub size: i32, pub thickness: i32, pub gap: i32, pub opacity: i32,
    pub outline: bool, pub color: String, pub enabled: bool, pub dot: i32, pub outline_width: i32,
    pub offset_x: i32, pub offset_y: i32, pub monitor: i32, pub outline_color: String,
    pub scale: i32, pub auto_scale: bool, pub image: String, pub top: bool, pub bottom: bool,
    pub left: bool, pub right: bool, pub force_dot: bool, pub rainbow: bool, pub hide_ads: bool,
    pub bloom: bool, pub v_len: i32, pub dot_color: String,
}
impl Default for Cross {
    fn default() -> Self {
        Cross { shape: "Cross".into(), size: 8, thickness: 2, gap: 4, opacity: 100, outline: true,
            color: "#22E5FF".into(), enabled: false, dot: 2, outline_width: 1, offset_x: 0, offset_y: 0,
            monitor: 0, outline_color: "#000000".into(), scale: 100, auto_scale: false, image: String::new(),
            top: true, bottom: true, left: true, right: true, force_dot: false, rainbow: false,
            hide_ads: false, bloom: false, v_len: 100, dot_color: String::new() }
    }
}

pub fn rgb(hex: &str) -> Option<[u8; 3]> {
    let h = hex.strip_prefix('#')?;
    if h.len() != 6 || !h.bytes().all(|b| b.is_ascii_hexdigit()) { return None; }
    let v = u32::from_str_radix(h, 16).ok()?;
    Some([(v >> 16) as u8, (v >> 8) as u8, v as u8])
}

impl Cross {
    pub fn sanitize(&mut self) {
        for (v, lo, hi) in [(&mut self.size, 2, 60), (&mut self.thickness, 1, 10), (&mut self.gap, 0, 30),
            (&mut self.opacity, 10, 100), (&mut self.scale, 25, 400), (&mut self.dot, 1, 20),
            (&mut self.outline_width, 1, 4), (&mut self.offset_x, -300, 300), (&mut self.offset_y, -300, 300),
            (&mut self.v_len, 25, 300), (&mut self.monitor, 0, 15)] { *v = (*v).clamp(lo, hi); }
        if !SHAPES.contains(&self.shape.as_str()) { self.shape = "Cross".into(); }
        // Python stored a custom picture as a path alongside any shape.
        if !self.image.is_empty() { self.shape = "Image".into(); }
        if rgb(&self.color).is_none() { self.color = "#22E5FF".into(); }
        if rgb(&self.outline_color).is_none() { self.outline_color = "#000000".into(); }
    }
    /// Per-frame repair that never changes the chosen shape.
    pub fn sanitize_live(&mut self) {
        self.offset_x = self.offset_x.clamp(-300, 300);
        self.offset_y = self.offset_y.clamp(-300, 300);
    }
    pub fn factor(&self, monitor_height: i32) -> f32 {
        let mut f = self.scale as f32 / 100.0;
        if self.auto_scale { f *= monitor_height.max(480) as f32 / 1080.0; }
        f.clamp(0.25, 8.0)
    }
    pub fn scaled(&self, f: f32) -> Cross {
        let s = |v: i32| (v as f32 * f + 0.5).floor() as i32;
        let mut c = self.clone();
        c.size = s(self.size).max(1); c.thickness = s(self.thickness).max(1); c.gap = s(self.gap);
        c.dot = s(self.dot).max(1); c.outline_width = s(self.outline_width).max(1);
        c.offset_x = s(self.offset_x); c.offset_y = s(self.offset_y);
        c
    }
}

/// Square RGBA image; the screen centre is the corner at (side / 2, side / 2).
pub struct Frame { pub side: usize, pub rgba: Vec<u8> }

impl Frame {
    fn new(side: usize) -> Frame { Frame { side, rgba: vec![0; side * side * 4] } }
    fn put(&mut self, x: i32, y: i32, c: [u8; 4]) {
        if x >= 0 && y >= 0 && (x as usize) < self.side && (y as usize) < self.side {
            let i = (y as usize * self.side + x as usize) * 4;
            self.rgba[i..i + 4].copy_from_slice(&c);
        }
    }
    fn rect(&mut self, r: [i32; 4], c: [u8; 4]) {
        for y in r[1]..r[3] { for x in r[0]..r[2] { self.put(x, y, c); } }
    }
    fn paint(&mut self, c: [u8; 4], hit: impl Fn(f32, f32) -> bool) {
        for y in 0..self.side as i32 { for x in 0..self.side as i32 {
            if hit(x as f32 + 0.5, y as f32 + 0.5) { self.put(x, y, c); }
        } }
    }
}

fn distance(x: f32, y: f32, a: (f32, f32), b: (f32, f32)) -> f32 {
    let (dx, dy) = (b.0 - a.0, b.1 - a.1);
    let len = dx * dx + dy * dy;
    let t = if len == 0.0 { 0.0 } else { (((x - a.0) * dx + (y - a.1) * dy) / len).clamp(0.0, 1.0) };
    (x - a.0 - t * dx).hypot(y - a.1 - t * dy)
}

/// `cfg` must already be scaled. `spread` widens the gap (expand when firing).
pub fn render(cfg: &Cross, color: [u8; 3], spread: i32, room: i32) -> Frame {
    let (size, t, gap, dot) = (cfg.size, cfg.thickness, cfg.gap + spread, cfg.dot);
    let tall = (size * cfg.v_len / 100).max(1);
    let ow = if cfg.outline { cfg.outline_width } else { 0 };
    let half = gap + room + size.max(tall).max(dot) + t + ow + 4;
    let mut f = Frame::new(half as usize * 2);
    let c = half;
    let solid = |v: [u8; 3]| [v[0], v[1], v[2], 255];
    let (main, edge) = (solid(color), solid(rgb(&cfg.outline_color).unwrap_or([0; 3])));
    let (lo, hi) = (c - t / 2, c - t / 2 + t);
    let m = lo as f32 + t as f32 / 2.0; // middle of the line, so strokes stay symmetric
    let r = (size + gap) as f32;
    let shape = cfg.shape.as_str();
    let mut rects: Vec<[i32; 4]> = Vec::new();
    let mut lines: Vec<((f32, f32), (f32, f32))> = Vec::new();
    let mut rings: Vec<f32> = Vec::new();
    // centred on the line, not on the frame, so odd thicknesses do not push the dot off to one side
    let square = |d: i32| { let a = lo + (t - d).div_euclid(2); [a, a, a + d, a + d] };
    if matches!(shape, "Cross" | "Cross + Dot" | "T-Shape" | "Circle + Cross") {
        if cfg.left { rects.push([lo - gap - size, lo, lo - gap, hi]); }
        if cfg.right { rects.push([hi + gap, lo, hi + gap + size, hi]); }
        if cfg.bottom { rects.push([lo, hi + gap, hi, hi + gap + tall]); }
        if cfg.top && shape != "T-Shape" { rects.push([lo, lo - gap - tall, hi, lo - gap]); }
    }
    let p = |x: f32, y: f32| (m + x, m + y);
    let g = gap as f32;
    let s = size as f32;
    match shape {
        "Circle" | "Circle + Dot" => rings.push(r),
        "Circle + Cross" => rings.push((gap + size / 2 + t) as f32),
        "Square" => {
            let d = size + gap;
            let (a, b) = (lo - d, hi + d);
            rects.extend([[a, a, b, a + t], [a, b - t, b, b], [a, a, a + t, b], [b - t, a, b, b]]);
        }
        "Corners" => {
            let d = size + gap;
            let (a, b, arm) = (lo - d, hi + d, (size / 2 + 1).max(t * 2) + t / 2);
            for (x0, x1) in [(a, a + arm), (b - arm, b)] { rects.extend([[x0, a, x1, a + t], [x0, b - t, x1, b]]); }
            for (y0, y1) in [(a, a + arm), (b - arm, b)] { rects.extend([[a, y0, a + t, y1], [b - t, y0, b, y1]]); }
        }
        "Diamond" => {
            let q = [p(0.0, -r), p(r, 0.0), p(0.0, r), p(-r, 0.0)];
            for i in 0..4 { lines.push((q[i], q[(i + 1) % 4])); }
        }
        "Triangle" => {
            let q = [p(0.0, -r), p(r, r * 0.75), p(-r, r * 0.75)];
            for i in 0..3 { lines.push((q[i], q[(i + 1) % 3])); }
        }
        "Chevron" => lines.extend([(p(-s, s - g), p(0.0, -g)), (p(0.0, -g), p(s, s - g))]),
        "X" => for (sx, sy) in [(-1.0, -1.0), (1.0, -1.0), (-1.0, 1.0), (1.0, 1.0)] {
            lines.push((p(sx * g, sy * g), p(sx * (g + s), sy * (g + s))));
        },
        _ => {}
    }
    if matches!(shape, "Cross + Dot" | "Circle + Dot") { rects.push(square(dot)); }
    let grow = |r: [i32; 4]| [r[0] - ow, r[1] - ow, r[2] + ow, r[3] + ow];
    let stroke = |f: &mut Frame, col: [u8; 4], w: f32| {
        for &ring in &rings { f.paint(col, |x, y| ((x - m).hypot(y - m) - ring).abs() <= w); }
        for &(a, b) in &lines { f.paint(col, |x, y| distance(x, y, a, b) <= w); }
    };
    // All outlines first, then all fills, so an outline never covers another part.
    if ow > 0 {
        for &r in &rects { f.rect(grow(r), edge); }
        stroke(&mut f, edge, t as f32 / 2.0 + ow as f32);
    }
    stroke(&mut f, main, t as f32 / 2.0);
    for &r in &rects { f.rect(r, main); }
    if shape == "Dot" {
        let rad = (s / 2.0).max(1.0);
        let mid = c as f32 + if size % 2 == 1 { 0.5 } else { 0.0 };
        if ow > 0 { f.paint(edge, |x, y| (x - mid).hypot(y - mid) <= rad + ow as f32); }
        f.paint(main, |x, y| (x - mid).hypot(y - mid) <= rad);
    }
    if cfg.force_dot {
        let col = rgb(&cfg.dot_color).map(solid).unwrap_or(main);
        if ow > 0 { f.rect(grow(square(dot)), edge); }
        f.rect(square(dot), col);
    }
    f
}

/// A user picture (PNG or GIF, up to 512 px and 2 MB), scaled without blurring.
pub fn picture(path: &str, factor: f32) -> Result<Frame, String> {
    let meta = std::fs::metadata(path).map_err(|_| "Picture not found.".to_string())?;
    if meta.len() > 2_000_000 { return Err("Picture is larger than 2 MB.".into()); }
    let (w, h) = image::image_dimensions(path).map_err(|_| "Use a PNG or GIF file.".to_string())?;
    if w.max(h) > 512 { return Err("Picture is larger than 512 px.".into()); }
    let img = image::open(path).map_err(|e| e.to_string())?.to_rgba8();
    let (nw, nh) = (((w as f32 * factor) as u32).max(1), ((h as f32 * factor) as u32).max(1));
    let img = image::imageops::resize(&img, nw, nh, image::imageops::FilterType::Nearest);
    let side = (nw.max(nh) as usize + 9) / 2 * 2;
    let mut f = Frame::new(side);
    for (x, y, px) in img.enumerate_pixels() {
        f.put((side as i32 - nw as i32) / 2 + x as i32, (side as i32 - nh as i32) / 2 + y as i32, px.0);
    }
    Ok(f)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn alpha(f: &Frame, x: usize, y: usize) -> u8 { f.rgba[(y * f.side + x) * 4 + 3] }
    #[test]
    fn cross_is_symmetric_at_every_thickness() {
        for t in 1..=10 {
            let c = Cross { thickness: t, outline: false, ..Cross::default() };
            let f = render(&c, [255; 3], 0, 0);
            // mirror about the middle of the line, which is half a pixel off for odd widths
            let axis = f.side - t as usize % 2;
            for y in 0..f.side { for x in 0..f.side {
                if alpha(&f, x, y) > 0 { assert!(alpha(&f, axis + (t as usize % 2) * 2 - 1 - x, y) > 0, "t={t}"); }
            } }
        }
    }
    #[test]
    fn every_shape_draws_something_inside_the_frame() {
        for shape in SHAPES.iter().filter(|s| **s != "Image") {
            for (size, gap, t) in [(2, 0, 1), (60, 30, 10)] {
                let c = Cross { shape: shape.to_string(), size, gap, thickness: t, v_len: 300, ..Cross::default() };
                let f = render(&c, [255; 3], 0, 6);
                assert!(f.rgba.iter().skip(3).step_by(4).any(|a| *a > 0), "{shape}");
                for i in 0..f.side { assert_eq!(alpha(&f, i, 0) + alpha(&f, 0, i), 0, "{shape} clipped"); }
            }
        }
    }
    #[test]
    fn bad_values_are_repaired() {
        let mut c: Cross = serde_json::from_str(r#"{"size":999,"shape":"??","color":"red"}"#).unwrap();
        c.sanitize();
        assert_eq!((c.size, c.shape.as_str(), c.color.as_str()), (60, "Cross", "#22E5FF"));
    }
}
