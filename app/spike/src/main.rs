//! The application spike: one single-instance, D-Bus activatable GApplication
//! holding the reader, the library and settings, opened by the three actions in
//! contract/README.md under "Opening application windows". See lib.rs.
mod reader;
mod windows;

use adw::prelude::*;
use gtk::{gdk, gio, glib};

/// The placeholder application id with the development profile appended.
const APP_ID: &str = "invalid.sill.Sill.DevB";

fn main() -> glib::ExitCode {
    let app = adw::Application::builder().application_id(APP_ID).build();
    app.connect_startup(|app| {
        // The spike's colours are the design's Ink values, so it is always dark.
        // The product follows the system and the reader's own override.
        adw::StyleManager::default().set_color_scheme(adw::ColorScheme::ForceDark);
        // By default a selectable label selects all its text when Tab reaches it,
        // and Tab then skips the links inside it. With this off, Tab stops on the
        // block and then on each link and term in it, and Enter activates one.
        if let Some(settings) = gtk::Settings::default() {
            settings.set_gtk_label_select_on_focus(false);
        }
        let provider = gtk::CssProvider::new();
        provider.load_from_string(reader::CSS);
        gtk::style_context_add_provider_for_display(
            &gdk::Display::default().expect("a display"),
            &provider,
            gtk::STYLE_PROVIDER_PRIORITY_APPLICATION,
        );

        // GTK takes the activation token from the platform data of the D-Bus
        // call that activates an action, so present() below raises and focuses.
        let article = gio::SimpleAction::new("open-article", Some(glib::VariantTy::new("(ss)").unwrap()));
        let weak = app.downgrade();
        article.connect_activate(move |_, target| {
            if let (Some(app), Some((selection, id))) = (weak.upgrade(), target.and_then(|t| t.get::<(String, String)>())) {
                reader::open(&app, &selection, &id);
            }
        });
        app.add_action(&article);

        let library = gio::SimpleAction::new("open-library", Some(glib::VariantTy::BOOLEAN));
        let weak = app.downgrade();
        library.connect_activate(move |_, target| {
            if let Some(app) = weak.upgrade() {
                windows::open_library(&app, target.and_then(|t| t.get::<bool>()).unwrap_or(false));
            }
        });
        app.add_action(&library);

        let settings = gio::SimpleAction::new("open-settings", Some(glib::VariantTy::STRING));
        let weak = app.downgrade();
        settings.connect_activate(move |_, target| {
            if let Some(app) = weak.upgrade() {
                windows::open_settings(&app, &target.and_then(|t| t.get::<String>()).unwrap_or_default());
            }
        });
        app.add_action(&settings);

        // The design's keys: N for Notes, Esc closes the window.
        app.set_accels_for_action("win.notes", &["n"]);
        app.set_accels_for_action("window.close", &["Escape"]);
    });
    // Launched with no action, the application opens the library.
    app.connect_activate(|app| windows::open_library(app, false));
    app.run()
}
