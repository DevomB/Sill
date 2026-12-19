//! Ink and Paper, from `design/sill-design/tokens/tokens.css`.
//!
//! GTK CSS has no custom properties, so the stylesheet is generated for the
//! active palette and reloaded when the theme changes.

use std::cell::{Cell, RefCell};
use std::rc::Rc;

use sill_client::doc::Appearance;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Palette {
    pub ground: &'static str,
    pub plate: &'static str,
    pub raised: &'static str,
    pub sunken: &'static str,
    pub line: &'static str,
    pub line_strong: &'static str,
    pub text: &'static str,
    pub text_muted: &'static str,
    pub note: &'static str,
    pub note_soft: &'static str,
    pub signal: &'static str,
    pub on_signal: &'static str,
    pub shadow_window: &'static str,
}

pub const INK: Palette = Palette {
    ground: "#121418",
    plate: "#1a1d23",
    raised: "#23272f",
    sunken: "#0e1013",
    line: "#2f343d",
    line_strong: "#7a8494",
    text: "#ede8dd",
    text_muted: "#a8a498",
    note: "#7fd6c2",
    note_soft: "#16302c",
    signal: "#ff9466",
    on_signal: "#1a0d06",
    shadow_window: "0 24px 64px rgba(0, 0, 0, 0.55), 0 0 0 1px #2f343d",
};

pub const PAPER: Palette = Palette {
    ground: "#f4efe6",
    plate: "#fbf8f1",
    raised: "#ffffff",
    sunken: "#ebe5d8",
    line: "#dcd4c4",
    line_strong: "#857c6a",
    text: "#1d1b18",
    text_muted: "#5a554b",
    note: "#0b6253",
    note_soft: "#dcefe9",
    signal: "#b8431a",
    on_signal: "#ffffff",
    shadow_window: "0 24px 64px rgba(40, 30, 10, 0.28), 0 0 0 1px #dcd4c4",
};

/// The palette currently drawn, for markup that cannot take a CSS class.
pub fn palette(ink: bool) -> Palette {
    if ink { INK } else { PAPER }
}

/// System follows the desktop colour scheme: dark is Ink, light is Paper.
pub fn ink_for(appearance: Appearance, system_dark: bool) -> bool {
    match appearance {
        Appearance::Ink => true,
        Appearance::Paper => false,
        Appearance::System => system_dark,
    }
}

pub struct Theme {
    provider: gtk::CssProvider,
    appearance: RefCell<Appearance>,
    ink: Cell<bool>,
}

impl Theme {
    /// Installs the stylesheet for the display. Call once at startup.
    pub fn install() -> Rc<Theme> {
        let provider = gtk::CssProvider::new();
        let manager = adw::StyleManager::default();
        let ink = ink_for(Appearance::System, manager.is_dark());
        provider.load_from_string(&stylesheet(palette(ink)));
        if let Some(display) = gtk::gdk::Display::default() {
            gtk::style_context_add_provider_for_display(&display, &provider, gtk::STYLE_PROVIDER_PRIORITY_APPLICATION);
        }
        let theme = Rc::new(Theme { provider, appearance: RefCell::new(Appearance::System), ink: Cell::new(ink) });

        let weak = Rc::downgrade(&theme);
        manager.connect_dark_notify(move |_| {
            if let Some(theme) = weak.upgrade() {
                theme.reload();
            }
        });
        theme
    }

    pub fn apply(&self, appearance: Appearance) {
        *self.appearance.borrow_mut() = appearance.clone();
        let scheme = match appearance {
            Appearance::System => adw::ColorScheme::Default,
            Appearance::Ink => adw::ColorScheme::ForceDark,
            Appearance::Paper => adw::ColorScheme::ForceLight,
        };
        let manager = adw::StyleManager::default();
        if manager.color_scheme() != scheme {
            manager.set_color_scheme(scheme);
        }
        self.reload();
    }

    fn reload(&self) {
        let manager = adw::StyleManager::default();
        let ink = ink_for(self.appearance.borrow().clone(), manager.is_dark());
        if self.ink.replace(ink) != ink {
            self.provider.load_from_string(&stylesheet(palette(ink)));
        }
    }

    pub fn is_ink(&self) -> bool {
        self.ink.get()
    }
}

fn stylesheet(p: Palette) -> String {
    format!(
        r#"
window.sill-window {{
  background-color: {ground};
  color: {text};
  font-family: "IBM Plex Sans", "Adwaita Sans", system-ui, sans-serif;
  font-size: 14px;
}}
headerbar.sill-titlebar, .sill-titlebar {{
  background-color: {plate};
  background-image: none;
  border-bottom: 1px solid {line};
  min-height: 34px;
  padding: 0 8px;
  box-shadow: none;
}}
.sill-titlebar-title {{
  font-family: "IBM Plex Sans", "Adwaita Sans", sans-serif;
  font-size: 13px;
  font-weight: 600;
  color: {text_muted};
}}
.sill-titlebar windowcontrols button, headerbar.sill-titlebar windowcontrols button {{
  min-width: 24px;
  min-height: 24px;
  padding: 0;
  margin: 0 2px;
  border-radius: 8px;
  background: transparent;
  background-image: none;
  border: none;
  box-shadow: none;
  color: {text_muted};
}}
.sill-titlebar windowcontrols button:hover, headerbar.sill-titlebar windowcontrols button:hover {{
  background-color: {raised};
  color: {text};
}}
.sill-bar {{
  background-color: {plate};
  border-bottom: 1px solid {line};
  min-height: 46px;
  padding: 0 8px;
}}
.sill-bar-title {{
  font-family: "IBM Plex Sans", "Adwaita Sans", sans-serif;
  font-size: 13px;
  font-weight: 600;
  color: {text_muted};
}}
.sill-icon-btn {{
  min-width: 32px;
  min-height: 32px;
  padding: 0;
  border: none;
  border-radius: 8px;
  background: transparent;
  background-image: none;
  box-shadow: none;
  color: {text_muted};
}}
.sill-icon-btn:hover {{
  background-color: {raised};
  color: {text};
}}

/* :focus-visible: 2px ground gap, then 2px signal (tokens.css). */
button:focus-visible,
button.sill-tab:focus-visible,
button.sill-seg-btn:focus-visible,
button.sill-keep-btn:focus-visible,
button.sill-quiet-btn:focus-visible,
button.sill-link-btn:focus-visible,
entry:focus-visible,
spinbutton:focus-visible,
checkbutton:focus-visible,
switch:focus-visible {{
  outline: 2px solid transparent;
  outline-offset: 2px;
  box-shadow: 0 0 0 2px {ground}, 0 0 0 4px {signal};
  border-radius: 4px;
}}
switch:focus-visible {{
  border-radius: 12px;
}}

.sill-meta {{
  font-family: "IBM Plex Mono", "Adwaita Mono", monospace;
  font-size: 12px;
  line-height: 16px;
  font-weight: 400;
  letter-spacing: 0.01em;
  color: {text_muted};
}}
.sill-tag {{
  font-family: "IBM Plex Mono", "Adwaita Mono", monospace;
  font-size: 11px;
  line-height: 15px;
  font-weight: 400;
  color: {text};
  border: 1px solid {line_strong};
  border-radius: 4px;
  padding: 0 5px;
  margin-left: 6px;
}}
.sill-headline {{
  font-family: "IBM Plex Sans", "Adwaita Sans", sans-serif;
  font-size: 17px;
  line-height: 23px;
  font-weight: 600;
  color: {text};
  margin-top: 2px;
}}
.sill-snip {{
  font-family: "IBM Plex Sans", "Adwaita Sans", sans-serif;
  font-size: 14px;
  line-height: 21px;
  color: {text_muted};
  margin-top: 2px;
}}
.sill-snip.is-source {{
  font-family: "Newsreader", "Source Serif 4", Georgia, serif;
  font-size: 16px;
  line-height: 24px;
}}
.sill-quiet-btn {{
  min-height: 32px;
  padding: 0 12px;
  border: 1px solid {line_strong};
  border-radius: 8px;
  background: transparent;
  background-image: none;
  box-shadow: none;
  color: {text};
  font-family: "IBM Plex Sans", "Adwaita Sans", sans-serif;
  font-size: 14px;
  line-height: 20px;
  font-weight: 500;
}}
.sill-quiet-btn:hover {{
  background-color: {raised};
}}
.sill-quiet-btn:checked {{
  background-color: {text};
  color: {ground};
}}
.sill-quiet-btn:disabled {{
  opacity: 0.45;
  background: none;
}}
.sill-link-btn {{
  border: none;
  background: transparent;
  background-image: none;
  box-shadow: none;
  padding: 0 4px;
  min-height: 0;
  border-radius: 4px;
  color: {text};
  font-family: "IBM Plex Sans", "Adwaita Sans", sans-serif;
  font-size: 14px;
  line-height: 20px;
  text-decoration: underline;
}}
.sill-link-btn:hover {{
  color: {text_muted};
}}

/* Library */
.sill-lib-tools {{
  padding: 0 0 16px 0;
}}
.sill-search {{
  min-height: 36px;
  border-radius: 8px;
  border: 1px solid {line_strong};
  background-color: {sunken};
  color: {text};
  padding: 0 12px;
  font-family: "IBM Plex Sans", "Adwaita Sans", sans-serif;
  font-size: 15px;
}}
.sill-search placeholder {{
  color: {text_muted};
  opacity: 1;
}}
.sill-search image {{
  color: {text_muted};
}}
.sill-seg {{
  border: 1px solid {line_strong};
  border-radius: 8px;
  background: transparent;
}}
.sill-seg-btn {{
  min-height: 30px;
  padding: 0 12px;
  border: none;
  border-left: 1px solid {line_strong};
  border-radius: 0;
  background: transparent;
  background-image: none;
  box-shadow: none;
  color: {text_muted};
  font-family: "IBM Plex Sans", "Adwaita Sans", sans-serif;
  font-size: 13px;
  line-height: 20px;
  font-weight: 500;
}}
.sill-seg-btn:hover {{
  color: {text};
}}
.sill-seg-btn:first-child {{
  border-left: none;
  border-radius: 7px 0 0 7px;
}}
.sill-seg-btn:last-child {{
  border-radius: 0 7px 7px 0;
}}
.sill-seg-btn:checked {{
  background-color: {text};
  color: {ground};
}}
.sill-lib-count {{
  margin-bottom: 8px;
}}
.sill-lib-list {{
  border: none;
}}
.sill-lib-row {{
  border-top: 1px solid {line};
  padding: 0;
}}
.sill-gone {{
  padding: 12px;
}}
.sill-gone-text {{
  font-family: "IBM Plex Sans", "Adwaita Sans", sans-serif;
  font-size: 13px;
  line-height: 19px;
  color: {text_muted};
}}
.sill-gone .sill-link-btn {{
  font-size: 13px;
  line-height: 19px;
}}
.sill-lib-item {{
  border: none;
  border-radius: 8px;
  background: transparent;
  background-image: none;
  box-shadow: none;
  padding: 12px 8px;
  min-height: 0;
  color: {text};
}}
.sill-lib-item:hover {{
  background-color: {raised};
}}
.sill-keep-btn {{
  min-height: 32px;
  padding: 0 8px;
  margin-top: 12px;
  border: 1px solid transparent;
  border-radius: 8px;
  background: transparent;
  background-image: none;
  box-shadow: none;
  color: {text_muted};
  font-family: "IBM Plex Sans", "Adwaita Sans", sans-serif;
  font-size: 14px;
  line-height: 20px;
  font-weight: 500;
}}
.sill-keep-btn:hover {{
  background-color: {raised};
  color: {text};
}}
.sill-keep-btn:checked {{
  background: transparent;
  color: {text};
}}
.sill-lib-message {{
  font-family: "IBM Plex Sans", "Adwaita Sans", sans-serif;
  font-size: 15px;
  line-height: 23px;
  color: {text_muted};
  margin-top: 16px;
}}

/* Settings */
.sill-st-panel {{
 background-color: {ground};
 border-radius: 12px;
 box-shadow: {shadow_window};
}}
.sill-st-tabs {{
  background-color: {plate};
  border-bottom: 1px solid {line};
  border-radius: 12px 12px 0 0;
  padding: 8px;
}}
.sill-tab {{
  min-height: 32px;
  padding: 0 12px;
  border: none;
  border-radius: 8px;
  background: transparent;
  background-image: none;
  box-shadow: none;
  color: {text_muted};
  font-family: "IBM Plex Sans", "Adwaita Sans", sans-serif;
  font-size: 14px;
  line-height: 20px;
  font-weight: 500;
}}
.sill-tab:hover {{
  color: {text};
}}
.sill-tab:checked {{
  background-color: {raised};
  color: {text};
  box-shadow: inset 0 0 0 1px {line_strong};
}}
.sill-st-body {{
  padding: 12px 32px 24px 32px;
}}
.sill-st-row {{
  border-top: 1px solid {line};
  padding: 12px 0;
}}
.sill-st-row.sill-first {{
  border-top: none;
}}
.sill-st-label {{
  font-family: "IBM Plex Sans", "Adwaita Sans", sans-serif;
  font-size: 15px;
  line-height: 23px;
  font-weight: 500;
  color: {text};
}}
.sill-st-help {{
  font-family: "IBM Plex Sans", "Adwaita Sans", sans-serif;
  font-size: 13px;
  line-height: 19px;
  color: {text_muted};
  margin-top: 2px;
}}
.sill-st-num, .sill-st-txt {{
  min-height: 32px;
  padding: 0 8px;
  border-radius: 8px;
  border: 1px solid {line_strong};
  background-color: {sunken};
  color: {text};
  font-family: "IBM Plex Sans", "Adwaita Sans", sans-serif;
  font-size: 14px;
  line-height: 20px;
}}
.sill-st-num {{
  min-width: 72px;
}}
.sill-st-txt {{
  min-width: 160px;
}}
.sill-check {{
  color: {text};
  font-family: "IBM Plex Sans", "Adwaita Sans", sans-serif;
  font-size: 14px;
  line-height: 20px;
}}
switch {{
  min-width: 40px;
  min-height: 24px;
  border-radius: 12px;
  background-color: {sunken};
  border: 1px solid {line_strong};
  color: transparent;
}}
switch:checked {{
  background-color: {note};
  border-color: {note};
}}
switch slider {{
  background-color: {text_muted};
  min-width: 16px;
  min-height: 16px;
  border-radius: 999px;
}}
switch:checked slider {{
  background-color: {ground};
}}
progressbar.sill-meter trough {{
  background-color: {sunken};
  border: 1px solid {line_strong};
  border-radius: 4px;
  min-height: 8px;
}}
progressbar.sill-meter progress {{
  background-color: {text_muted};
  border-radius: 4px;
  min-height: 8px;
}}
.sill-st-status {{
  font-family: "IBM Plex Sans", "Adwaita Sans", sans-serif;
  font-size: 13px;
  line-height: 19px;
  color: {text_muted};
}}
.sill-st-notice {{
  font-family: "IBM Plex Sans", "Adwaita Sans", sans-serif;
  font-size: 13px;
  line-height: 19px;
  color: {signal};
}}
"#,
        ground = p.ground,
        plate = p.plate,
        raised = p.raised,
        sunken = p.sunken,
        line = p.line,
        line_strong = p.line_strong,
        text = p.text,
        text_muted = p.text_muted,
        note = p.note,
        signal = p.signal,
        shadow_window = p.shadow_window,
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ink_and_paper_palettes_match_the_design_tokens() {
        assert_eq!(INK.ground, "#121418");
        assert_eq!(INK.plate, "#1a1d23");
        assert_eq!(INK.text, "#ede8dd");
        assert_eq!(INK.signal, "#ff9466");
        assert_eq!(PAPER.ground, "#f4efe6");
        assert_eq!(PAPER.plate, "#fbf8f1");
        assert_eq!(PAPER.text, "#1d1b18");
        assert_eq!(PAPER.signal, "#b8431a");
        let css = stylesheet(INK);
        assert!(css.contains("0 0 0 2px #121418, 0 0 0 4px #ff9466"));
        assert!(css.contains("font-size: 11px"));
        assert!(css.contains("line-height: 19px"));
    }

    #[test]
    fn system_follows_the_desktop_colour_scheme() {
        assert!(ink_for(Appearance::Ink, false));
        assert!(!ink_for(Appearance::Paper, true));
        assert!(ink_for(Appearance::System, true));
        assert!(!ink_for(Appearance::System, false));
    }
}
