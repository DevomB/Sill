//! Sill's pinned shelf window.
mod ipc;
mod log;
mod ui;

use std::cell::RefCell;
use std::rc::Rc;

use gtk::gio;
use gtk::glib;
use gtk::prelude::*;

fn main() -> glib::ExitCode {
    // GTK's default GL renderer fails in the nested headless shell's Xvfb.
    // Set this before GTK initialises; the process is still single-threaded.
    #[allow(unused_unsafe)]
    unsafe {
        std::env::set_var("GSK_RENDERER", "cairo");
    }

    let profile = ipc::profile();
    let app = gtk::Application::builder()
        .application_id("invalid.sill.Sill.Shelf")
        .flags(gio::ApplicationFlags::NON_UNIQUE)
        .build();
    let state: Rc<RefCell<Option<Rc<RefCell<ui::Ui>>>>> = Rc::new(RefCell::new(None));
    app.connect_activate(move |app| {
        if state.borrow().is_some() {
            return;
        }
        let built = ui::build(app, profile.clone());
        *state.borrow_mut() = Some(Rc::clone(&built));
        ui::connect_service(&built);
    });
    app.run()
}
