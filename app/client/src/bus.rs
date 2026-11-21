//! The session bus as the contract's transport (`contract/README.md`, Transport).
use std::cell::{Cell, RefCell};
use std::collections::HashMap;
use std::rc::{Rc, Weak};
use std::sync::atomic::{AtomicU64, Ordering};

use gio::glib;
use gio::glib::prelude::*;
use gio::prelude::CancellableExt;

use crate::client::{Client, Heard, Transport};
use crate::envelope::{Code, Failure};

/// The application id. `invalid.` marks it as a placeholder until the project has a domain.
pub const APP_ID: &str = "invalid.sill.Sill";

/// How long a call waits for its answer.
const TIMEOUT_MS: i32 = 5000;
/// What GDBus takes for "as long as the answer takes".
const NO_TIMEOUT_MS: i32 = i32::MAX;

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
///
/// The connection is the one the whole process shares, and GLib ends a process
/// (it raises SIGTERM) when the bus closes that connection, unless the program
/// has called `set_exit_on_close(false)` on it. A program that is to outlive
/// its bus opens a connection of its own and uses [`on`].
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
        let watching = Rc::new(Watching {
            connection: self.connection.clone(),
            heard,
            owner: RefCell::new(Owner::Unknown),
            events: RefCell::new(None),
            ended: Cell::new(false),
        });

        // First the bus's word on each change of owner, then who owns the name
        // now. The answer is never older than a change heard before it.
        let told = Rc::downgrade(&watching);
        let names = self.connection.subscribe_to_signal(
            Some(BUS),
            Some(BUS),
            Some("NameOwnerChanged"),
            Some(BUS_PATH),
            Some(&self.name),
            gio::DBusSignalFlags::NONE,
            move |signal| {
                let Some(watching) = told.upgrade() else { return };
                if let Some((_name, _before, now)) = signal.parameters.get::<(String, String, String)>() {
                    watching.settle((!now.is_empty()).then_some(now));
                }
            },
        );
        // The bus itself answers this, so the question waits as long as the
        // answer takes. Given up after a while, it would leave a listener told
        // "no service" beside a service that stays, with nothing to correct it
        // and no event heard. It ends unanswered only when the connection
        // closes or the watch is dropped.
        let asking = gio::Cancellable::new();
        let asked = Rc::downgrade(&watching);
        self.connection.call(
            Some(BUS),
            BUS_PATH,
            BUS,
            "GetNameOwner",
            Some(&(self.name.as_str(),).to_variant()),
            Some(glib::VariantTy::new("(s)").expect("a valid type string")),
            gio::DBusCallFlags::NONE,
            NO_TIMEOUT_MS,
            Some(&asking),
            move |answer| {
                let Some(watching) = asked.upgrade() else { return };
                let owner = owner_in(answer, &watching.owner.borrow());
                if let Some(owner) = owner {
                    watching.settle(owner);
                }
            },
        );

        // A bus that goes away takes the service with it, and says nothing
        // about names on its way. The connection reports that on whichever
        // thread it was made on, so the report is carried to this thread's
        // main context and finds the watch by its number there.
        let id = NEXT_WATCH.fetch_add(1, Ordering::Relaxed);
        WATCHES.with(|watches| watches.borrow_mut().insert(id, Rc::downgrade(&watching)));
        let context = glib::MainContext::ref_thread_default();
        let closed = self.connection.connect_closed(move |_connection, _by_the_bus, _error| {
            context.invoke(move || {
                let watching = WATCHES.try_with(|watches| watches.borrow().get(&id).and_then(Weak::upgrade));
                if let Ok(Some(watching)) = watching {
                    watching.settle(None);
                }
            });
        });
        Watch { id, watching, names: Some(names), closed: Some(closed), asking }
    }
}

const BUS: &str = "org.freedesktop.DBus";
const BUS_PATH: &str = "/org/freedesktop/DBus";

static NEXT_WATCH: AtomicU64 = AtomicU64::new(0);

thread_local! {
    /// The watches made on this thread, by number.
    static WATCHES: RefCell<HashMap<u64, Weak<Watching>>> = RefCell::new(HashMap::new());
}

/// Who owns the service's name, as far as a watch has been told.
#[derive(Debug)]
enum Owner {
    /// The bus has not answered yet.
    Unknown,
    Nobody,
    Service(String),
}

/// What the bus's answer to "who owns the name" says: the owner to take in
/// (`None` for nobody), or nothing when what is known is to stand.
fn owner_in(answer: Result<glib::Variant, glib::Error>, known: &Owner) -> Option<Option<String>> {
    match answer {
        Ok(answer) => Some(answer.get::<(String,)>().map(|(owner,)| owner).filter(|owner| !owner.is_empty())),
        // The bus says so when nobody owns the name.
        Err(error) if error.matches(gio::DBusError::NameHasNoOwner) => Some(None),
        // Any other error is no answer (the connection closed, or the bus
        // would not take the question) and says nothing about the name. What
        // a change of owner has told since stands. A listener that has heard
        // nothing yet is told there is no service, so that it is told
        // something; the next change of owner corrects it.
        Err(_) => matches!(known, Owner::Unknown).then_some(None),
    }
}

/// What a watch holds while it runs.
///
/// `gio::bus_watch_name_on_connection` is not used: when the connection
/// closes, GLib calls its handler with no connection, and gio 0.22 panics on
/// that inside the C callback, which ends the process.
struct Watching {
    connection: gio::DBusConnection,
    heard: Box<dyn Fn(Heard)>,
    owner: RefCell<Owner>,
    /// The subscription to the `Changed` signal of the service that owns the name.
    events: RefCell<Option<gio::SignalSubscription>>,
    ended: Cell<bool>,
}

impl Watching {
    /// Takes in who owns the name now and tells the listener what that
    /// changed: `Up` or `Down` the first time, and after it only a change.
    fn settle(self: &Rc<Self>, now: Option<String>) {
        if self.ended.get() {
            return;
        }
        // Nothing owns a name on a bus that is gone, whatever answer was still on its way.
        let now = now.filter(|_| !self.connection.is_closed());
        let next = now.clone().map_or(Owner::Nobody, Owner::Service);
        let before = self.owner.replace(next);
        match (&before, &now) {
            (Owner::Nobody, None) => return,
            (Owner::Service(before), Some(now)) if before == now => return,
            _ => {}
        }
        self.events.replace(None);
        if matches!(before, Owner::Service(_)) || now.is_none() {
            (self.heard)(Heard::Down);
        }
        let Some(owner) = now else { return };
        // The listener may have ended the watch when it heard the service go.
        if self.ended.get() {
            return;
        }
        let watching = Rc::downgrade(self);
        // By the owner's unique name, so that only the service that owns the name now is heard.
        self.events.replace(Some(self.connection.subscribe_to_signal(
            Some(&owner),
            Some(&interface()),
            Some("Changed"),
            Some(&object_path()),
            None,
            gio::DBusSignalFlags::NONE,
            move |signal| {
                let Some(watching) = watching.upgrade() else { return };
                // An event that is not `(t rev, s event)` is passed on as one that cannot be read.
                let event = signal.parameters.get::<(u64, String)>().map(|(_rev, event)| event);
                (watching.heard)(Heard::Changed(event.unwrap_or_default()));
            },
        )));
        (self.heard)(Heard::Up);
    }
}

/// A watch on the service. Dropping it ends the watch.
pub struct Watch {
    id: u64,
    watching: Rc<Watching>,
    names: Option<gio::SignalSubscription>,
    closed: Option<glib::SignalHandlerId>,
    /// Ends the question of who owns the name, if the bus has not answered it.
    asking: gio::Cancellable,
}

impl Drop for Watch {
    fn drop(&mut self) {
        self.watching.ended.set(true);
        self.asking.cancel();
        self.watching.events.replace(None);
        self.names.take();
        if let Some(closed) = self.closed.take() {
            self.watching.connection.disconnect(closed);
        }
        let _ = WATCHES.try_with(|watches| watches.borrow_mut().remove(&self.id));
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

    #[test]
    fn only_an_answer_about_the_name_changes_what_a_watch_knows() {
        let known = || [Owner::Unknown, Owner::Nobody, Owner::Service(":1.7".to_owned())];
        // An owner, and the bus's own word that there is none, are taken in whatever was known.
        for known in known() {
            let owner = owner_in(Ok((":1.9",).to_variant()), &known);
            assert_eq!(owner, Some(Some(":1.9".to_owned())), "{known:?}");
            let nobody = glib::Error::new(gio::DBusError::NameHasNoOwner, "no owner");
            assert_eq!(owner_in(Err(nobody), &known), Some(None), "{known:?}");
            // An answer that names nobody, or is not a name at all, is no owner.
            assert_eq!(owner_in(Ok(("",).to_variant()), &known), Some(None), "{known:?}");
            assert_eq!(owner_in(Ok((7u32,).to_variant()), &known), Some(None), "{known:?}");
        }
        // No answer says nothing about the name: a watch that was told who owns it, or that
        // nobody does, keeps that, and one that has heard nothing is told there is no service.
        let unanswered = || {
            [
                glib::Error::new(gio::IOErrorEnum::TimedOut, "no answer in time"),
                glib::Error::new(gio::IOErrorEnum::Closed, "the connection is closed"),
                glib::Error::new(gio::DBusError::NoReply, "no reply"),
                glib::Error::new(gio::DBusError::ServiceUnknown, "another name"),
            ]
        };
        for error in unanswered() {
            assert_eq!(owner_in(Err(error), &Owner::Unknown), Some(None));
        }
        for known in [Owner::Nobody, Owner::Service(":1.7".to_owned())] {
            for error in unanswered() {
                assert_eq!(owner_in(Err(error), &known), None, "{known:?}");
            }
        }
    }
}
