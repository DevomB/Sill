//! A standalone reader window for checking the view against a running
//! service: `sill-reader a_xxxxxxxx` opens that article on the session bus.
//! The application and the shelf window embed `ReaderPage` directly.
use std::rc::Rc;

use adw::prelude::*;
use gtk::glib;
use sill_client::bus;
use sill_reader::cli;
use sill_reader::{Callbacks, Open, ReaderPage};

fn main() -> glib::ExitCode {
    let parsed = match cli::parse(std::env::args().skip(1)) {
        Ok(parsed) => parsed,
        Err(error) => {
            eprintln!("{}", error.message());
            return glib::ExitCode::from(2);
        }
    };
    let app = adw::Application::builder()
        .application_id("org.sill.Reader.Dev")
        .flags(cli::application_flags())
        .build();
    app.connect_activate(move |app| {
        let id = parsed.article.clone();
        let profile = parsed.profile.clone();
        let app = app.clone();
        let hold = app.hold();
        glib::spawn_future_local(async move {
            let client = match bus::connect(bus::Caller::Application, &profile).await {
                Ok(client) => Rc::new(client),
                Err(failure) => {
                    eprintln!("could not connect to the service: code={:?} message={}", failure.code, failure.message);
                    app.quit();
                    drop(hold);
                    return;
                }
            };
            let window = adw::ApplicationWindow::builder()
                .application(&app)
                .title("Sill")
                .default_width(1200)
                .default_height(860)
                .build();
            let weak = glib::clone::Downgrade::downgrade(&window);
            let callbacks = Callbacks {
                on_close: Rc::new(move || {
                    if let Some(window) = weak.upgrade() {
                        window.close();
                    }
                }),
                on_library: Rc::new(|| {}),
                on_search: Rc::new(|| {}),
            };
            let page = Rc::new(ReaderPage::new(client, callbacks));
            window.set_content(Some(page.widget()));
            // The window owns the widget tree, not the Rust page around it.
            // Keep the page alive until the window closes.
            let kept = page.clone();
            window.connect_close_request(move |_| {
                let _keep = &kept;
                glib::Propagation::Proceed
            });
            window.present();
            drop(hold);
            page.open(Open::single(id, false));
        });
    });
    app.run_with_args(&["sill-reader"])
}
