//! The service over the session bus: one method carrying the contract's JSON
//! envelope, one signal announcing changes. Everything is asynchronous on the
//! GLib main context, so no window ever waits on the service.
use std::cell::{Cell, RefCell};
use std::rc::Rc;

use gtk::prelude::*;
use gtk::{gio, glib};
use serde_json::{Value, json};

const OBJECT: &str = "/invalid/sill/Sill/Service";
const INTERFACE: &str = "invalid.sill.Sill.Service1";
const TIMEOUT_MS: i32 = 5000;
/// The contract's bounds on a response (contract/README.md, The envelope).
const SHELF_LIMIT: usize = 64 * 1024;
const OTHER_LIMIT: usize = 2 * 1024 * 1024;
const SHELF_METHODS: [&str; 4] = ["shelf.get", "shelf.commit", "shelf.different", "selection.get"];
/// The contract's error codes. A code this client does not know is treated as `internal`.
const CODES: [&str; 11] = [
    "unsupported_version", "unknown_method", "invalid_params", "not_found", "conflict", "not_pending",
    "limit_reached", "offline", "busy", "too_large", "internal",
];

thread_local! {
    /// Whether this process has checked the service it is talking to.
    static GREETED: Cell<bool> = const { Cell::new(false) };
}

fn profile() -> String {
    std::env::var("SILL_PROFILE").unwrap_or_else(|_| "dev-b".into())
}

/// `<app id>.Service`, with the development profile appended as the service does.
pub fn bus_name() -> String {
    let tail: String = profile()
        .split('-')
        .filter(|part| !part.is_empty())
        .map(|part| part[..1].to_uppercase() + &part[1..])
        .collect();
    if tail.is_empty() { "invalid.sill.Sill.Service".into() } else { format!("invalid.sill.Sill.Service.{tail}") }
}

/// A contract error code, or one of this client's own for a reply it will not
/// use: `transport`, `bad_response`, `too_large`, `wrong_profile`. The message
/// is for the log. It is never shown to the user.
#[derive(Debug)]
pub struct Failure {
    pub code: String,
    pub message: String,
}

fn failure(code: &str, message: impl ToString) -> Failure {
    Failure { code: code.into(), message: message.to_string() }
}

/// One call. Before the first, and again after the service has gone away, the
/// service is asked which contract and profile it speaks for.
pub async fn call(method: &str, params: Value) -> Result<Value, Failure> {
    if !GREETED.get() {
        let hello = exchange("service.hello", json!({"client": "sill-app-spike", "contract": 1})).await?;
        if hello["contract"] != 1 {
            return Err(failure("unsupported_version", "The service speaks another contract."));
        }
        if hello["profile"] != profile().as_str() {
            return Err(failure("wrong_profile", "The service belongs to another profile."));
        }
        GREETED.set(true);
    }
    let result = exchange(method, params).await;
    if result.as_ref().is_err_and(|failure| failure.code == "transport") {
        GREETED.set(false);
    }
    result
}

async fn exchange(method: &str, params: Value) -> Result<Value, Failure> {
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
    let limit = if SHELF_METHODS.contains(&method) { SHELF_LIMIT } else { OTHER_LIMIT };
    if text.len() > limit {
        return Err(failure("too_large", format!("{} bytes, over the contract's {limit}", text.len())));
    }
    let response: Value = serde_json::from_str(&text).map_err(|e| failure("bad_response", e))?;
    if response["v"] != 1 {
        return Err(failure("unsupported_version", "The service speaks another contract."));
    }
    if response["ok"] == true {
        return Ok(response["result"].clone());
    }
    let code = response["error"]["code"].as_str().filter(|code| CODES.contains(code)).unwrap_or("internal");
    Err(failure(code, response["error"]["message"].as_str().unwrap_or_default()))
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
