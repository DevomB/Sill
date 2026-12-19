//! Bundled typefaces for the reader and the shelf.
//!
//! The design's IBM Plex and Newsreader files live beside the app under
//! `app/assets/fonts` with their OFL texts. They are application fonts: each
//! reader process registers them with Pango's font map and never installs
//! anything into the user's system or GNOME session.

use std::path::PathBuf;
use std::sync::Once;

use gtk::glib;
use gtk::prelude::*;
use gtk::pango;

const FONT_FILES: &[&str] = &[
    "IBMPlexSans-Regular.ttf",
    "IBMPlexSans-Medium.ttf",
    "IBMPlexSans-SemiBold.ttf",
    "IBMPlexMono-Regular.ttf",
    "IBMPlexMono-Medium.ttf",
    "Newsreader-Variable.ttf",
    "Newsreader-Italic-Variable.ttf",
];

static INSTALL: Once = Once::new();

/// Register the bundled font files with the process font map. Safe to call
/// repeatedly; the first call does the work.
pub fn install() {
    INSTALL.call_once(|| {
        let dir = font_dir();
        let mut registered = false;
        if let Some(map) = font_map() {
            for name in FONT_FILES {
                let path = dir.join(name);
                if let Err(error) = map.add_font_file(&path) {
                    eprintln!("reader: could not register bundled font {}: {error}", path.display());
                } else {
                    registered = true;
                }
            }
            if registered {
                map.changed();
            }
        }
        let _ = glib::idle_add_local_once(|| {});
    });
}

fn font_map() -> Option<pango::FontMap> {
    let widget = gtk::Label::new(None);
    widget.pango_context().font_map()
}

/// The directory holding the bundled typefaces. The asset lives at
/// `app/assets/fonts` in the source tree and beside the executable when that
/// sibling layout is present.
fn font_dir() -> PathBuf {
    if let Ok(exe) = std::env::current_exe() {
        for ancestor in exe.ancestors().skip(1).take(5) {
            for candidate in [
                ancestor.join("assets").join("fonts"),
                ancestor.join("app").join("assets").join("fonts"),
            ] {
                if candidate.join("IBMPlexSans-Regular.ttf").is_file() {
                    return candidate;
                }
            }
        }
        if let Ok(dir) = std::env::current_dir() {
            for ancestor in dir.ancestors().take(5) {
                for candidate in [
                    ancestor.join("app").join("assets").join("fonts"),
                    ancestor.join("assets").join("fonts"),
                ] {
                    if candidate.join("IBMPlexSans-Regular.ttf").is_file() {
                        return candidate;
                    }
                }
            }
        }
    }
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../assets/fonts")
}

pub fn bundled_files() -> &'static [&'static str] {
    FONT_FILES
}

/// True when Pango's map exposes one of the bundled families.
pub fn available(family: &str) -> bool {
    font_map().and_then(|map| map.family(family)).is_some()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bundled_files_are_present_with_their_licenses() {
        let dir = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../assets/fonts");
        for file in bundled_files() {
            assert!(dir.join(file).is_file(), "missing bundled font {file}");
        }
        assert!(dir.join("IBM-Plex-OFL.txt").is_file());
        assert!(dir.join("Newsreader-OFL.txt").is_file());
    }
}
