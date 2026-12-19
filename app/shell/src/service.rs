//! One async client to the service, shared by every view in the application
//! window, plus the listener fan-out for service events.

use std::cell::RefCell;
use std::future::Future;
use std::rc::{Rc, Weak};

use gtk::glib;
use sill_client::bus::{self, Session, Watch};
use sill_client::client::Event;
use sill_client::envelope::{Code, Failure};
use sill_client::Client;

type Listener = Rc<dyn Fn(Event)>;

#[derive(Default)]
struct Hub {
    listeners: RefCell<Vec<Weak<RefCell<Option<Listener>>>>>,
}

impl Hub {
    fn emit(&self, event: Event) {
        let alive = {
            let mut listeners = self.listeners.borrow_mut();
            listeners.retain(|slot| slot.upgrade().is_some());
            listeners.iter().filter_map(Weak::upgrade).collect::<Vec<_>>()
        };
        for slot in alive {
            let listener = slot.borrow().clone();
            if let Some(listener) = listener {
                listener(event.clone());
            }
        }
    }
}

/// Keeps a view's listener registered until dropped.
pub struct Subscription {
    slot: Rc<RefCell<Option<Listener>>>,
    hub: Weak<Hub>,
}

impl Drop for Subscription {
    fn drop(&mut self) {
        *self.slot.borrow_mut() = None;
        if let Some(hub) = self.hub.upgrade() {
            let mut listeners = hub.listeners.borrow_mut();
            listeners.retain(|slot| slot.upgrade().is_some());
        }
    }
}

pub struct Service {
    client: Rc<Client<Session>>,
    hub: Rc<Hub>,
    _watch: RefCell<Option<Watch>>,
}

impl Service {
    /// Connects to the session bus for `profile`. The application caller may
    /// start the service; only the application shell runs this.
    pub async fn connect(profile: &str) -> Result<Rc<Service>, Failure> {
        let client = bus::connect(bus::Caller::Application, profile).await?;
        let hub = Rc::new(Hub::default());
        let watch = {
            let hub = Rc::downgrade(&hub);
            client.watch(move |event| {
                if let Some(hub) = hub.upgrade() {
                    hub.emit(event);
                }
            })
        };
        Ok(Rc::new(Service {
            client: Rc::new(client),
            hub,
            _watch: RefCell::new(Some(watch)),
        }))
    }

    pub fn client(&self) -> Rc<Client<Session>> {
        self.client.clone()
    }

    /// Registers `listener` for service events. Drop the subscription to end it.
    pub fn subscribe(&self, listener: impl Fn(Event) + 'static) -> Subscription {
        let slot = Rc::new(RefCell::new(Some(Rc::new(listener) as Listener)));
        self.hub.listeners.borrow_mut().push(Rc::downgrade(&slot));
        Subscription { slot, hub: Rc::downgrade(&self.hub) }
    }
}

/// Words for a failed call. The contract's `Failure::message` is for the log
/// and is never shown in the window.
pub fn explain(failure: &Failure) -> String {
    let words = match failure.code {
        Code::Transport => "The service is not running.".to_owned(),
        Code::Offline => "No connection.".to_owned(),
        Code::Busy => "An update is already running.".to_owned(),
        Code::LimitReached => "Today's call limit has been reached.".to_owned(),
        Code::NotFound => "That article is no longer saved.".to_owned(),
        Code::Conflict => "The service changed while this was open. Try again.".to_owned(),
        Code::InvalidParams => "The service refused the change.".to_owned(),
        Code::UnsupportedVersion => "The service speaks a different contract.".to_owned(),
        Code::UnknownMethod => "The service does not know that request.".to_owned(),
        Code::NotPending => "That selection is not waiting.".to_owned(),
        Code::TooLarge => "That request was too large.".to_owned(),
        Code::Internal | Code::Unreadable => "The service could not do that.".to_owned(),
    };
    eprintln!("sill-shell: {}: {}", failure.code_debug(), failure.message);
    words
}

trait FailureLog {
    fn code_debug(&self) -> String;
}

impl FailureLog for Failure {
    fn code_debug(&self) -> String {
        format!("{:?}", self.code)
    }
}

/// Runs an async service call off the UI blocking path, delivering its result
/// on the GLib main context. Every call is a D-Bus round trip; no blocking I/O
/// or JSON work beyond the reply's decode happens on the main thread.
pub fn spawn<F, T>(future: F, done: impl FnOnce(T) + 'static)
where
    F: Future<Output = T> + 'static,
    T: 'static,
{
    glib::spawn_future_local(async move {
        let result = future.await;
        done(result);
    });
}
