//! The service over the session bus: one method carrying the contract's JSON
//! envelope, one signal announcing changes. Everything is asynchronous on the
//! GLib main context, so no window ever waits on the service.
use std::cell::RefCell;
use std::rc::Rc;

use gtk::prelude::*;
use gtk::{gio, glib};
use serde_json::{Value, json};

const OBJECT: &str = "/invalid/sill/Sill/Service";
const INTERFACE: &str = "invalid.sill.Sill.Service1";
const TIMEOUT_MS: i32 = 5000;

/// `<app id>.Service`, with the development profile appended as the service does.
pub fn bus_name() -> String {
    let profile = std::env::var("SILL_PROFILE").unwrap_or_else(|_| "dev-b".into());
    let tail: String = profile
        .split('-')
        .filter(|part| !part.is_empty())
        .map(|part| part[..1].to_uppercase() + &part[1..])
        .collect();
    if tail.is_empty() { "invalid.sill.Sill.Service".into() } else { format!("invalid.sill.Sill.Service.{tail}") }
}

/// A contract error code, or `transport` for anything below the contract.
#[derive(Debug)]
pub struct Failure {
    pub code: String,
    pub message: String,
}

fn failure(code: &str, message: impl ToString) -> Failure {
    Failure { code: code.into(), message: message.to_string() }
}

pub async fn call(method: &str, params: Value) -> Result<Value, Failure> {
    let bus = gio::bus_get_future(gio::BusType::Session).await.map_err(|e| failure("transport", e.message()))?;
    let request = json!({"v": 1, "id": 0, "method": method, "params": params}).to_string();
    let reply = bus
        .call_future(
            Some(&bus_name()),
            OBJECT,
            INTERFACE,
            "Call",
            Some(&(request,).to_variant()),
            Some(glib::VariantTy::new("(s)").unwrap()),
            // The spike starts nothing. The installed application may start the service.
            gio::DBusCallFlags::NO_AUTO_START,
            TIMEOUT_MS,
        )
        .await
        .map_err(|e| failure("transport", e.message()))?;
    let (text,) = reply.get::<(String,)>().ok_or_else(|| failure("bad_response", "not a string"))?;
    let response: Value = serde_json::from_str(&text).map_err(|e| failure("bad_response", e))?;
    if response["v"] != 1 {
        return Err(failure("unsupported_version", "The service speaks another contract."));
    }
    if response["ok"] == true {
        return Ok(response["result"].clone());
    }
    Err(failure(response["error"]["code"].as_str().unwrap_or("bad_response"), &response["error"]["message"]))
}

/// Calls `changed(true)` when the service appears and on every change it
/// announces, and `changed(false)` when it goes. Never starts the service.
pub fn watch(changed: impl Fn(bool) + 'static) {
    let changed = Rc::new(changed);
    let appeared = changed.clone();
    let subscription = Rc::new(RefCell::new(None));
    let ended = subscription.clone();
    gio::bus_watch_name(
        gio::BusType::Session,
        &bus_name(),
        gio::BusNameWatcherFlags::NONE,
        move |bus, _name, owner| {
            let announce = appeared.clone();
            // By unique name, so a later owner is never mistaken for this one.
            subscription.replace(Some(bus.subscribe_to_signal(
                Some(owner),
                Some(INTERFACE),
                Some("Changed"),
                Some(OBJECT),
                None,
                gio::DBusSignalFlags::NONE,
                move |_signal| announce(true),
            )));
            appeared(true);
        },
        move |_bus, _name| {
            ended.replace(None);
            changed(false);
        },
    );
}
