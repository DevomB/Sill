//! The session bus as the contract's transport (`contract/README.md`, Transport).
use std::cell::RefCell;
use std::rc::Rc;

use gio::glib;
use gio::glib::prelude::*;

use crate::client::{Client, Heard, Transport};
use crate::envelope::{Code, Failure};

/// The application id. `invalid.` marks it as a placeholder until the project has a domain.
pub const APP_ID: &str = "invalid.sill.Sill";

/// How long a call waits for its answer.
const TIMEOUT_MS: i32 = 5000;

/// Which program is calling. The contract lets only the application the user
/// launches start the service; the shelf watches for it instead.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Caller {
    Application,
    Shelf,
}

impl Caller {
    fn name(self) -> &'static str {
        match self {
            Caller::Application => "app",
            Caller::Shelf => "shelf",
        }
    }
}

/// Whether `profile` is a profile name: empty for the installed product, or
/// up to four parts of lower-case letters and digits joined by hyphens, the
/// first starting with a letter.
pub fn is_profile(profile: &str) -> bool {
    if profile.is_empty() {
        return true;
    }
    let plain = |part: &str| {
        (1..=15).contains(&part.len()) && part.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit())
    };
    let mut parts = profile.split('-');
    let first = parts.next().unwrap_or_default();
    (1..=16).contains(&first.len())
        && first.as_bytes()[0].is_ascii_lowercase()
        && first.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit())
        && parts.clone().count() <= 3
        && parts.all(plain)
}

/// The service's bus name for a profile: `<app id>.Service`, and for a
/// development profile such as `dev-b`, `<app id>.Service.DevB`. `None` when
/// `profile` is not a profile name.
pub fn bus_name(profile: &str) -> Option<String> {
    if !is_profile(profile) {
        return None;
    }
    if profile.is_empty() {
        return Some(format!("{APP_ID}.Service"));
    }
    let tail: String = profile.split('-').map(|part| part[..1].to_ascii_uppercase() + &part[1..]).collect();
    Some(format!("{APP_ID}.Service.{tail}"))
}

fn object_path() -> String {
    format!("/{}/Service", APP_ID.replace('.', "/"))
}

fn interface() -> String {
    format!("{APP_ID}.Service1")
}

/// Connects to the session bus and gives the client for the service of `profile`.
pub async fn connect(caller: Caller, profile: &str) -> Result<Client<Session>, Failure> {
    let connection = gio::bus_get_future(gio::BusType::Session)
        .await
        .map_err(|error| Failure::new(Code::Transport, format!("no session bus: {}", error.message())))?;
    on(connection, caller, profile)
}

/// The client for the service of `profile` on a bus connection that is already open.
pub fn on(connection: gio::DBusConnection, caller: Caller, profile: &str) -> Result<Client<Session>, Failure> {
    let name =
        bus_name(profile).ok_or_else(|| Failure::new(Code::Transport, format!("{profile:?} is not a profile name")))?;
    // Only the application may start the service (`contract/README.md`, Transport).
    let flags = match caller {
        Caller::Application => gio::DBusCallFlags::NONE,
        Caller::Shelf => gio::DBusCallFlags::NO_AUTO_START,
    };
    Ok(Client::new(Session { connection, name, flags }, caller.name(), profile))
}

/// The service's name on the session bus. Calls and watches run on the GLib
/// main context of the thread that makes them.
pub struct Session {
    connection: gio::DBusConnection,
    name: String,
    flags: gio::DBusCallFlags,
}

impl Transport for Session {
    type Watch = Watch;

    async fn call(&self, request: String) -> Result<String, String> {
        let reply = self
            .connection
            .call_future(
                Some(&self.name),
                &object_path(),
                &interface(),
                "Call",
                Some(&(request,).to_variant()),
                Some(glib::VariantTy::new("(s)").expect("a valid type string")),
                self.flags,
                TIMEOUT_MS,
            )
            .await
            .map_err(|error| error.message().to_owned())?;
        reply.get::<(String,)>().map(|(text,)| text).ok_or_else(|| "the answer is not one string".to_owned())
    }

    fn watch(&self, heard: Box<dyn Fn(Heard)>) -> Watch {
        let heard: Rc<dyn Fn(Heard)> = heard.into();
        let subscription = Rc::new(RefCell::new(None));
        let (appeared, started) = (heard.clone(), subscription.clone());
        let (vanished, ended) = (heard, subscription.clone());
        let watcher = gio::bus_watch_name_on_connection(
            &self.connection,
            &self.name,
            gio::BusNameWatcherFlags::NONE,
            move |connection, _name, owner| {
                let changed = appeared.clone();
                // By the owner's unique name, so that only the service that
                // owns the name now is heard.
                started.replace(Some(connection.subscribe_to_signal(
                    Some(owner),
                    Some(&interface()),
                    Some("Changed"),
                    Some(&object_path()),
                    None,
                    gio::DBusSignalFlags::NONE,
                    move |signal| {
                        // An event that is not `(t rev, s event)` is passed on as one that cannot be read.
                        let event = signal.parameters.get::<(u64, String)>().map(|(_rev, event)| event);
                        changed(Heard::Changed(event.unwrap_or_default()));
                    },
                )));
                appeared(Heard::Up);
            },
            move |_connection, _name| {
                ended.replace(None);
                vanished(Heard::Down);
            },
        );
        Watch { watcher: Some(watcher), subscription }
    }
}

/// A watch on the service. Dropping it ends the watch.
pub struct Watch {
    watcher: Option<gio::WatcherId>,
    subscription: Rc<RefCell<Option<gio::SignalSubscription>>>,
}

impl Drop for Watch {
    fn drop(&mut self) {
        if let Some(watcher) = self.watcher.take() {
            gio::bus_unwatch_name(watcher);
        }
        self.subscription.replace(None);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_bus_name_carries_the_profile_as_the_service_writes_it() {
        assert_eq!(bus_name("").as_deref(), Some("invalid.sill.Sill.Service"));
        assert_eq!(bus_name("dev-b").as_deref(), Some("invalid.sill.Sill.Service.DevB"));
        assert_eq!(bus_name("dev-a").as_deref(), Some("invalid.sill.Sill.Service.DevA"));
        assert_eq!(bus_name("t9-x-0-zz").as_deref(), Some("invalid.sill.Sill.Service.T9X0Zz"));
        assert_eq!(object_path(), "/invalid/sill/Sill/Service");
        assert_eq!(interface(), "invalid.sill.Sill.Service1");
    }

    #[test]
    fn a_name_that_is_not_a_profile_gives_no_bus_name() {
        for profile in
            ["Dev", "9a", "-a", "a-", "a--b", "a.b", "a b", "a-b-c-d-e", "abcdefghijklmnopq", "a-bcdefghijklmnopq", "é"]
        {
            assert_eq!(bus_name(profile), None, "{profile:?}");
        }
        for profile in ["a", "abcdefghijklmnop", "a-b-c-d", "dev-b", "a-1"] {
            assert!(bus_name(profile).is_some_and(|name| gio::dbus_is_name(&name)), "{profile:?}");
        }
    }
}
