//! Sill's pinned shelf window.
mod ipc;
mod log;
mod ui;

use std::cell::{Cell, RefCell};
use std::rc::Rc;

use gtk::gio;
use gtk::glib;
use gtk::prelude::*;
use serde_json::json;

struct Handshake {
    connection: gio::DBusConnection,
    registration: gio::RegistrationId,
    owner_id: gio::OwnerId,
}

fn main() -> glib::ExitCode {
    // GTK's default GL renderer fails in the nested headless shell's Xvfb.
    // Set this before GTK initialises; the process is still single-threaded.
    #[allow(unused_unsafe)]
    unsafe {
        std::env::set_var("GSK_RENDERER", "cairo");
    }

    let profile = ipc::profile();
    let bus_name = ipc::shelf_bus_name(&profile)
        .unwrap_or_else(|| ipc::SHELF_APP_ID.to_owned());
    let app = gtk::Application::builder()
        .application_id(&bus_name)
        .flags(gio::ApplicationFlags::NON_UNIQUE)
        .build();
    let state: Rc<RefCell<Option<Rc<RefCell<ui::Ui>>>>> = Rc::new(RefCell::new(None));
    let handshake: Rc<RefCell<Option<Handshake>>> = Rc::new(RefCell::new(None));
    let started = Rc::new(Cell::new(false));
    let shutting_down = Rc::new(Cell::new(false));

    let profile_for_activate = profile.clone();
    let bus_name_for_activate = bus_name.clone();
    let state_for_activate = Rc::clone(&state);
    let handshake_for_activate = Rc::clone(&handshake);
    let started_for_activate = Rc::clone(&started);
    let shutting_down_for_activate = Rc::clone(&shutting_down);
    app.connect_activate(move |app| {
        let built = {
            let mut slot = state_for_activate.borrow_mut();
            if let Some(built) = slot.as_ref() {
                Rc::clone(built)
            } else {
                let built = ui::build(app, profile_for_activate.clone());
                *slot = Some(Rc::clone(&built));
                built
            }
        };
        if started_for_activate.replace(true) {
            return;
        }
        let app = app.clone();
        let handshake = Rc::clone(&handshake_for_activate);
        let bus_name = bus_name_for_activate.clone();
        let shutting_down = Rc::clone(&shutting_down_for_activate);
        glib::spawn_future_local(async move {
            let connection = match gio::bus_get_future(gio::BusType::Session).await {
                Ok(connection) => connection,
                Err(error) => {
                    log::event("bus-failed", json!({"error": error.to_string()}));
                    app.quit();
                    return;
                }
            };
            let handler = {
                let ui = Rc::clone(&built);
                Rc::new(move |command| ui::handle_command(&ui, command))
            };
            let edge = {
                let ui = Rc::clone(&built);
                Rc::new(move || match ui::current_edge(&ui) {
                    sill_client::doc::Edge::Left => "left".to_owned(),
                    sill_client::doc::Edge::Right => "right".to_owned(),
                })
            };
            let registration = match ipc::register(&connection, handler, edge) {
                Ok(registration) => registration,
                Err(error) => {
                    log::event("register-failed", json!({"error": error.to_string()}));
                    app.quit();
                    return;
                }
            };
            // The service client and settings subscription are ready before
            // the extension is allowed to see the bus name owner.
            ui::attach_service(&built, &connection);

            let acquired_name = bus_name.clone();
            let lost_name = bus_name.clone();
            let app_lost = app.clone();
            let lost_guard = Rc::clone(&shutting_down);
            let owner_id = gio::bus_own_name_on_connection(
                &connection,
                &bus_name,
                gio::BusNameOwnerFlags::NONE,
                move |_connection, _name| {
                    log::event("name-acquired", json!({"bus": acquired_name}));
                },
                move |_connection, _name| {
                    if lost_guard.get() {
                        return;
                    }
                    log::event("name-lost", json!({"bus": lost_name}));
                    app_lost.quit();
                },
            );
            log::event("handshake-registered", json!({"bus": bus_name}));
            *handshake.borrow_mut() = Some(Handshake {
                connection,
                registration,
                owner_id,
            });
        });
    });

    let shutdown_id = Rc::clone(&handshake);
    let shutdown_flag = Rc::clone(&shutting_down);
    app.connect_shutdown(move |_| {
        shutdown_flag.set(true);
        if let Some(handshake) = shutdown_id.borrow_mut().take() {
            let _ = handshake.connection.unregister_object(handshake.registration);
            gio::bus_unown_name(handshake.owner_id);
        }
        log::event("shutdown", json!({}));
    });
    app.run()
}
