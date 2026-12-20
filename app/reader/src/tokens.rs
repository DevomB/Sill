//! Reader colour tokens, read from the shared design tokens file.
//!
//! GTK CSS has no custom properties, so the reader stylesheet is generated
//! from `design/sill-design/tokens/tokens.css` at runtime. The file is
//! embedded at build time so the reader follows the same token source as the
//! shell palette without a second hardcoded copy.

const TOKENS_CSS: &str = include_str!("../../../design/sill-design/tokens/tokens.css");

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Colors {
    pub ground: &'static str,
    pub plate: &'static str,
    pub raised: &'static str,
    pub sunken: &'static str,
    pub line: &'static str,
    pub line_strong: &'static str,
    pub text: &'static str,
    pub muted: &'static str,
    pub note: &'static str,
    pub note_soft: &'static str,
    pub signal: &'static str,
    pub on_signal: &'static str,
}

fn scope(marker: &str) -> &'static str {
    let start = TOKENS_CSS
        .find(marker)
        .unwrap_or_else(|| panic!("design tokens missing scope {marker}"));
    let rest = &TOKENS_CSS[start..];
    let open = rest.find('{').expect("design token scope has no opening brace");
    let close = rest[open..].find('}').expect("design token scope has no closing brace");
    &rest[open + 1..open + close]
}

fn token(block: &'static str, name: &str) -> &'static str {
    let needle = format!("--{name}:");
    let start = block
        .find(&needle)
        .unwrap_or_else(|| panic!("design tokens missing {needle}"))
        + needle.len();
    let rest = &block[start..];
    let end = rest.find(';').unwrap_or_else(|| panic!("design token {needle} has no semicolon"));
    rest[..end].trim()
}

fn colors(block: &'static str) -> Colors {
    Colors {
        ground: token(block, "ground"),
        plate: token(block, "plate"),
        raised: token(block, "raised"),
        sunken: token(block, "sunken"),
        line: token(block, "line"),
        line_strong: token(block, "line-strong"),
        text: token(block, "text"),
        muted: token(block, "text-muted"),
        note: token(block, "note"),
        note_soft: token(block, "note-soft"),
        signal: token(block, "signal"),
        on_signal: token(block, "on-signal"),
    }
}

pub fn ink() -> Colors {
    colors(scope(":root, [data-theme=\"ink\"]"))
}

pub fn paper() -> Colors {
    colors(scope("[data-theme=\"paper\"]"))
}

/// Parse a `#rrggbb` token into the floating components the prose renderer uses.
pub fn rgb(hex: &str) -> (f32, f32, f32) {
    let hex = hex.strip_prefix('#').expect("colour token must be #rrggbb");
    let component = |range: std::ops::Range<usize>| -> f32 {
        u8::from_str_radix(&hex[range], 16).expect("colour token must be hex") as f32 / 255.0
    };
    (component(0..2), component(2..4), component(4..6))
}
