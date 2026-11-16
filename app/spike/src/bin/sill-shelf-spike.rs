//! The pinned-window route's shelf process in Rust, in place of the GJS
//! stand-in under shelf/route-window/client, so that the route's memory is
//! measured on the language the brief asks for. GTK only: no libadwaita.
//!
//! It draws the plate and the rows it reads from the service. The rules for
//! committing a selection are exercised by the GJS spikes and are not repeated here.
use gtk::prelude::*;
use gtk::{gdk, gio, glib};
use serde_json::json;
use sill_app_spike::doc::{Prepared, Shelf};
use sill_app_spike::{log_event, service};

const APP_ID: &str = "invalid.sill.Sill.Shelf.DevB";
const SHELF_WIDTH: i32 = 380; // shelf-width
const ROWS: usize = 5;

// Ink theme values from design/sill-design/tokens/tokens.json.
const CSS: &str = r#"
window.sill-shelf { background: transparent; }
.sill-plate { background: rgba(26, 29, 35, 0.96); border: 1px solid #2f343d; border-radius: 14px; padding: 8px; color: #ede8dd; }
.sill-header { padding: 12px; }
.sill-wordmark { font-weight: 600; font-size: 17px; }
.sill-meta { font-family: "IBM Plex Mono", monospace; font-size: 12px; color: #a8a498; }
/* The stock theme gives a button its own text colour, greyer while the window
   is not focused, which a shelf nearly always is. */
.sill-row { border-radius: 8px; padding: 12px; border-top: 1px solid #2f343d; background: none; box-shadow: none; color: inherit; }
.sill-row:hover { background: #23272f; }
.sill-headline { font-weight: 600; font-size: 17px; }
.sill-footer { padding: 12px; font-size: 13px; color: #a8a498; border-top: 1px solid #2f343d; }
"#;

fn main() -> glib::ExitCode {
    let app = gtk::Application::builder().application_id(APP_ID).flags(gio::ApplicationFlags::NON_UNIQUE).build();
    app.connect_activate(|app| {
        let provider = gtk::CssProvider::new();
        provider.load_from_string(CSS);
        gtk::style_context_add_provider_for_display(
            &gdk::Display::default().expect("a display"),
            &provider,
            gtk::STYLE_PROVIDER_PRIORITY_APPLICATION,
        );

        let plate = gtk::Box::builder().orientation(gtk::Orientation::Vertical).width_request(SHELF_WIDTH).css_classes(["sill-plate"]).build();
        let header = gtk::Box::builder().css_classes(["sill-header"]).build();
        header.append(&gtk::Label::builder().label("Sill").hexpand(true).xalign(0.0).css_classes(["sill-wordmark"]).build());
        header.append(&gtk::Label::builder().label("SPIKE · PINNED WINDOW · RUST").css_classes(["sill-meta"]).build());
        plate.append(&header);

        let mut rows = Vec::new();
        for n in 0..ROWS {
            let meta = gtk::Label::builder().label(format!("PLACEHOLDER · row {}", n + 1)).xalign(0.0).css_classes(["sill-meta"]).build();
            let headline = gtk::Label::builder().label(format!("Placeholder headline {}", n + 1)).xalign(0.0).wrap(true).css_classes(["sill-headline"]).build();
            let content = gtk::Box::new(gtk::Orientation::Vertical, 0);
            content.append(&meta);
            content.append(&headline);
            let row = gtk::Button::builder().child(&content).css_classes(["sill-row", "flat"]).build();
            row.connect_clicked(move |_| log_event("Shelf", json!({"ev": "row-clicked", "row": n})));
            plate.append(&row);
            rows.push((row, meta, headline));
        }
        let footer = gtk::Label::builder().label("Service not running. Placeholder rows.").xalign(0.0).css_classes(["sill-footer"]).build();
        plate.append(&footer);

        let window = gtk::ApplicationWindow::builder()
            .application(app)
            .title("Sill shelf")
            .decorated(false)
            .resizable(false)
            .default_width(SHELF_WIDTH)
            .css_classes(["sill-shelf"])
            .child(&plate)
            .build();
        window.connect_is_active_notify(|window| log_event("Shelf", json!({"ev": "active", "value": window.is_active()})));

        // Read on start and on every change. The shelf never starts the service.
        service::watch(move |available| {
            if !available {
                footer.set_label("Service not running. Last selection read.");
                return;
            }
            let (rows, footer) = (rows.clone(), footer.clone());
            glib::spawn_future_local(async move {
                let shelf = match service::call("shelf.get", json!({})).await.map(serde_json::from_value::<Shelf>) {
                    Ok(Ok(shelf)) => shelf,
                    other => return log_event("Shelf", json!({"ev": "shelf-load-failed", "detail": format!("{other:?}")})),
                };
                let data = shelf.selection.map(|selection| selection.rows).unwrap_or_default();
                for (n, (row, meta, headline)) in rows.iter().enumerate() {
                    row.set_visible(n < data.len());
                    let Some(item) = data.get(n) else { continue };
                    // AI text only when the service says it is ready; otherwise the source's headline.
                    let written = item.headline_rewritten.as_deref().filter(|_| item.prepared == Prepared::Ready);
                    headline.set_label(written.unwrap_or(&item.headline_original));
                    let kept = if item.state.kept { " · Kept" } else { "" };
                    meta.set_label(&format!("{} · {}{kept}", item.topic, item.source.name));
                }
                footer.set_label(&format!("status: {}", json!(shelf.status.state).as_str().unwrap_or_default()));
                log_event("Shelf", json!({"ev": "shelf-shown", "state": shelf.status.state, "rows": data.len()}));
            });
        });

        window.present();
        log_event("Shelf", json!({"ev": "presented"}));
    });
    app.run_with_args::<&str>(&[])
}
