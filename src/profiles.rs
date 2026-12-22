use crate::{colors::{Color, PRESETS}, crosshair::Cross};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct Profile { pub crosshair: Cross, pub color: Color }
pub type Profiles = BTreeMap<String, Profile>;

pub fn clean(p: &mut Profiles) {
    for v in p.values_mut() { v.crosshair.sanitize(); v.color.sanitize(); }
}
pub fn builtin() -> Vec<(String, Profile)> {
    [("Competitive", "Cross + Dot", 6, 2, 3, "#2DFF7A", 100, "FPS Competitive"), ("Precision", "Cross", 4, 1, 3, "#22E5FF", 100, "Shadow Lift"),
        ("Cinematic", "Dot", 3, 1, 0, "#FFFFFF", 80, "Cinema"), ("Night Owl", "Circle + Dot", 7, 2, 2, "#FF9F1C", 75, "Night")]
        .map(|(name, shape, size, thickness, gap, color, opacity, preset)| {
            let crosshair = Cross { shape: shape.into(), size, thickness, gap, color: color.into(), opacity, ..Cross::default() };
            let (_, gamma, brightness, contrast, warmth) = PRESETS.into_iter().find(|x| x.0 == preset).unwrap_or(PRESETS[0]);
            (name.to_string(), Profile { crosshair, color: Color { gamma, brightness, contrast, warmth, apply_on_start: true, vibrance: None } })
        }).to_vec()
}
