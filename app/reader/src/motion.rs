//! Desktop reduced-motion handling for the reader and shell views.
//!
//! The shelf treats `org.gnome.desktop.interface enable-animations` as the
//! source of truth and falls back to GTK's own animation switch when that
//! schema is unavailable. Reader, Library and Settings follow the same
//! precedence, mirror the resolved value into GTK's process-local switch so
//! stock widgets (popovers, switches and CSS transitions) animate only when
//! the desktop allows them, and disable inertial scrolling explicitly.

use std::rc::Rc;

use gtk::gio;
use gtk::glib;
use gtk::prelude::*;

/// Read the desktop interface settings, if the schema is installed.
pub fn desktop_settings() -> Option<gio::Settings> {
    gio::SettingsSchemaSource::default()
        .and_then(|source| source.lookup("org.gnome.desktop.interface", true))
        .map(|_| gio::Settings::new("org.gnome.desktop.interface"))
}

/// Resolve reduced motion: a present desktop setting wins; when it is
/// missing, GTK's own flag is the fallback; otherwise motion stays enabled.
pub fn resolve_reduced_motion(
    desktop_enable_animations: Option<bool>,
    gtk_enable_animations: Option<bool>,
) -> bool {
    match desktop_enable_animations {
        Some(enabled) => !enabled,
        None => gtk_enable_animations.map(|enabled| !enabled).unwrap_or(false),
    }
}

/// The reduced-motion preference for the current process, matching the shelf.
pub fn desktop_reduced_motion(desktop: Option<&gio::Settings>) -> bool {
    resolve_reduced_motion(
        desktop.map(|desktop| desktop.boolean("enable-animations")),
        gtk::Settings::default().map(|settings| settings.is_gtk_enable_animations()),
    )
}

/// GTK's animation switch for a reduced-motion state.
pub fn gtk_enable_animations(reduced_motion: bool) -> bool {
    !reduced_motion
}

/// Whether a scrolled window may use inertial scrolling.
pub fn kinetic_scrolling(reduced_motion: bool) -> bool {
    !reduced_motion
}

/// Keep GTK's process-local animation switch in step with the desktop
/// preference, so popovers, switches and theme CSS transitions are instant
/// under reduced motion and unchanged otherwise.
pub fn sync_toolkit(reduced_motion: bool) {
    let Some(settings) = gtk::Settings::default() else { return };
    let enabled = gtk_enable_animations(reduced_motion);
    if settings.is_gtk_enable_animations() != enabled {
        settings.set_gtk_enable_animations(enabled);
    }
}

/// Apply the reduced-motion state to a scrolled window's inertial scrolling.
pub fn apply_scroller(scroller: &gtk::ScrolledWindow, reduced_motion: bool) {
    scroller.set_kinetic_scrolling(kinetic_scrolling(reduced_motion));
}

/// Watches the desktop setting and GTK fallback and reports live changes.
pub struct Watcher {
    desktop: Option<(gio::Settings, glib::SignalHandlerId)>,
    gtk: Option<(gtk::Settings, glib::SignalHandlerId)>,
}

impl Watcher {
    /// Connect live handlers and return the watcher plus the initial value.
    pub fn watch<F>(on_change: F) -> (Self, bool)
    where
        F: Fn(bool) + 'static,
    {
        let desktop = desktop_settings();
        let initial = desktop_reduced_motion(desktop.as_ref());
        let on_change: Rc<dyn Fn(bool)> = Rc::new(on_change);

        let desktop_connection = desktop.as_ref().map(|desktop| {
            let on_change = Rc::clone(&on_change);
            let id = desktop.connect_changed(Some("enable-animations"), move |desktop, _| {
                on_change(!desktop.boolean("enable-animations"));
            });
            (desktop.clone(), id)
        });

        let gtk_connection = gtk::Settings::default().map(|settings| {
            let on_change = Rc::clone(&on_change);
            let desktop = desktop.clone();
            let id = settings.connect_gtk_enable_animations_notify(move |settings| {
                let desktop_enable_animations =
                    desktop.as_ref().map(|desktop| desktop.boolean("enable-animations"));
                let reduced_motion = resolve_reduced_motion(
                    desktop_enable_animations,
                    Some(settings.is_gtk_enable_animations()),
                );
                on_change(reduced_motion);
            });
            (settings, id)
        });

        (Self { desktop: desktop_connection, gtk: gtk_connection }, initial)
    }
}

impl Drop for Watcher {
    fn drop(&mut self) {
        if let Some((desktop, id)) = self.desktop.take() {
            desktop.disconnect(id);
        }
        if let Some((gtk, id)) = self.gtk.take() {
            gtk.disconnect(id);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn desktop_setting_takes_precedence_over_gtk_fallback() {
        assert!(resolve_reduced_motion(Some(false), Some(true)));
        assert!(!resolve_reduced_motion(Some(true), Some(false)));
    }

    #[test]
    fn gtk_fallback_applies_without_desktop_schema() {
        assert!(resolve_reduced_motion(None, Some(false)));
        assert!(!resolve_reduced_motion(None, Some(true)));
    }

    #[test]
    fn animations_stay_on_when_neither_source_is_available() {
        assert!(!resolve_reduced_motion(None, None));
    }

    #[test]
    fn gating_disables_motion_only_when_reduced() {
        assert!(gtk_enable_animations(false));
        assert!(!gtk_enable_animations(true));
        assert!(kinetic_scrolling(false));
        assert!(!kinetic_scrolling(true));
    }
}
