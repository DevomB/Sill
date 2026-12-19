//! A standalone reader window for checking the view against a running
//! service: `sill-reader a_xxxxxxxx` opens that article on the session bus.
//! The application and the shelf window embed `ReaderPage` directly.
use std::rc::Rc;

use adw::prelude::*;
use gtk::glib;
use sill_client::bus;
use sill_client::doc::Id;
use sill_reader::{Callbacks, Open, ReaderPage};

fn main() -> glib::ExitCode {
    let app = adw::Application::builder().application_id("org.sill.Reader.Dev").build();
    app.connect_activate(|app| {
        let mut args = std::env::args().skip(1);
        let Some(raw) = args.next() else {
            eprintln!("usage: sill-reader <article-id> [profile]");
            std::process::exit(2);
        };
        let Some(id) = Id::parse(&raw) else {
            eprintln!("not an article id: {raw}");
            std::process::exit(2);
        };
        let profile = args.next().unwrap_or_default();
        let app = app.clone();
        glib::spawn_future_local(async move {
            let client = match bus::connect(bus::Caller::Application, &profile).await {
                Ok(client) => Rc::new(client),
                Err(failure) => {
                    eprintln!("could not connect to the service: code={:?} message={}", failure.code, failure.message);
                    app.quit();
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
            let page = ReaderPage::new(client, callbacks);
            window.set_content(Some(page.widget()));
            window.present();
            page.open(Open::single(id, false));
        });
    });
    app.run()
}
