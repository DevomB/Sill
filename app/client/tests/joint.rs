//! The client against the service in `service/sill`, each test on a bus daemon
//! it starts itself. Nothing here reaches the user's session bus: connections
//! are opened by address, and the daemon and the service are given an
//! environment that holds little but that address.
//!
//! Needs `dbus-daemon` and `python3` with PyGObject, as the service does.
use std::cell::RefCell;
use std::fs;
use std::future::Future;
use std::io::{BufRead, BufReader};
use std::os::unix::fs::DirBuilderExt;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::rc::Rc;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::{Duration, Instant};

use gio::glib;
use gio::prelude::*;
use sill_client::Code;
use sill_client::bus::{self, Caller};
use sill_client::client::Event;
use sill_client::doc::*;

const PROFILE: &str = "dev-b";
// The contract's transport, written out so that the client is held to it.
const NAME: &str = "invalid.sill.Sill.Service.DevB";
const OBJECT: &str = "/invalid/sill/Sill/Service";
const INTERFACE: &str = "invalid.sill.Sill.Service1";
const DAEMON: &str = "org.freedesktop.DBus";
const DAEMON_OBJECT: &str = "/org/freedesktop/DBus";

fn repo() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../..").canonicalize().expect("the repository")
}

fn path() -> String {
    std::env::var("PATH").unwrap_or_else(|_| "/usr/bin".to_owned())
}

/// A directory of the test's own, removed when the test ends.
struct Scratch(PathBuf);

impl Scratch {
    fn new() -> Scratch {
        static NEXT: AtomicUsize = AtomicUsize::new(0);
        let name = format!("sill-joint-{}-{}", std::process::id(), NEXT.fetch_add(1, Ordering::Relaxed));
        let path = std::env::temp_dir().join(name);
        fs::DirBuilder::new().mode(0o700).create(&path).unwrap_or_else(|error| panic!("{}: {error}", path.display()));
        Scratch(path)
    }
}

impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

/// A bus daemon of the test's own. It can start the service by its name, the
/// way the session bus starts an installed one.
struct Bus {
    daemon: Child,
    address: String,
    scratch: Scratch,
}

impl Bus {
    fn start() -> Bus {
        let scratch = Scratch::new();
        let root = &scratch.0;
        let services = root.join("services");
        fs::create_dir(&services).expect("a directory for the service file");
        let service = format!(
            "[D-BUS Service]\nName={NAME}\nExec=/usr/bin/env PYTHONPATH={} PYTHONDONTWRITEBYTECODE=1 \
             SILL_PROFILE={PROFILE} SILL_DATA_DIR={} python3 -m sill --dev\n",
            repo().join("service").display(),
            root.join("data").display()
        );
        fs::write(services.join(format!("{NAME}.service")), service).expect("the service file");
        let config = format!(
            r#"<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <type>session</type>
  <listen>unix:path={}</listen>
  <servicedir>{}</servicedir>
  <auth>EXTERNAL</auth>
  <policy context="default">
    <allow send_destination="*" eavesdrop="true"/>
    <allow eavesdrop="true"/>
    <allow own="*"/>
  </policy>
</busconfig>
"#,
            root.join("bus").display(),
            services.display()
        );
        fs::write(root.join("bus.conf"), config).expect("the bus configuration");
        let mut daemon = Command::new("dbus-daemon")
            .arg("--config-file")
            .arg(root.join("bus.conf"))
            .args(["--nofork", "--print-address=1"])
            .env_clear()
            .env("PATH", path())
            .env("HOME", root)
            .env("LC_ALL", "C.UTF-8")
            .current_dir(root)
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .expect("dbus-daemon is needed for these tests");
        let mut address = String::new();
        BufReader::new(daemon.stdout.as_mut().expect("the daemon's output"))
            .read_line(&mut address)
            .expect("the daemon's address");
        let address = address.trim().to_owned();
        let bus = Bus { daemon, address, scratch };
        assert!(!bus.address.is_empty(), "the test's own bus daemon did not start");
        bus
    }

    fn data(&self) -> PathBuf {
        self.scratch.0.join("data")
    }

    fn connect(&self) -> gio::DBusConnection {
        let flags = gio::DBusConnectionFlags::AUTHENTICATION_CLIENT | gio::DBusConnectionFlags::MESSAGE_BUS_CONNECTION;
        let connection = gio::DBusConnection::for_address_sync(&self.address, flags, None, gio::Cancellable::NONE)
            .expect("a connection to the test's own bus");
        connection.set_exit_on_close(false);
        connection
    }
}

impl Drop for Bus {
    fn drop(&mut self) {
        let _ = self.daemon.kill();
        let _ = self.daemon.wait();
    }
}

/// Asks the bus daemon a question about a name.
fn daemon<T: glib::variant::FromVariant>(connection: &gio::DBusConnection, method: &str, name: Option<&str>) -> T {
    let parameters = name.map(|name| (name,).to_variant());
    let reply = connection
        .call_sync(
            Some(DAEMON),
            DAEMON_OBJECT,
            DAEMON,
            method,
            parameters.as_ref(),
            None,
            gio::DBusCallFlags::NONE,
            5000,
            gio::Cancellable::NONE,
        )
        .unwrap_or_else(|error| panic!("{method}: {error}"));
    reply.get::<(T,)>().unwrap_or_else(|| panic!("{method} answered {reply}")).0
}

fn owned(connection: &gio::DBusConnection) -> bool {
    daemon(connection, "NameHasOwner", Some(NAME))
}

/// The service, started as a session would start it for development.
struct Service {
    child: Child,
    log: PathBuf,
}

impl Service {
    fn start(bus: &Bus) -> Service {
        static NEXT: AtomicUsize = AtomicUsize::new(0);
        let log = bus.scratch.0.join(format!("service-{}.log", NEXT.fetch_add(1, Ordering::Relaxed)));
        let child = Command::new("python3")
            .args(["-m", "sill", "--dev"])
            .env_clear()
            .env("PATH", path())
            .env("PYTHONPATH", repo().join("service"))
            .env("PYTHONDONTWRITEBYTECODE", "1")
            .env("HOME", &bus.scratch.0)
            .env("LC_ALL", "C.UTF-8")
            .env("DBUS_SESSION_BUS_ADDRESS", &bus.address)
            .env("SILL_PROFILE", PROFILE)
            .env("SILL_DATA_DIR", bus.data())
            .current_dir(&bus.scratch.0)
            .stdout(Stdio::null())
            .stderr(fs::File::create(&log).expect("a log file"))
            .spawn()
            .expect("python3 is needed for these tests");
        Service { child, log }
    }

    fn logged(&self) -> String {
        fs::read_to_string(&self.log).unwrap_or_default()
    }

    /// Waits until the service owns its name, which it takes once its store is open.
    async fn ready(&mut self, connection: &gio::DBusConnection) {
        until("the service to take its name", || {
            if let Some(status) = self.child.try_wait().expect("the service's state") {
                panic!("the service ended with {status}: {}", self.logged());
            }
            owned(connection)
        })
        .await;
    }

    /// Asks the service to stop, and gives its exit status.
    async fn stop(&mut self) -> Option<i32> {
        let asked = Command::new("kill").args(["-TERM", &self.child.id().to_string()]).status();
        assert!(asked.is_ok_and(|status| status.success()), "the service could not be signalled");
        let mut status = None;
        until("the service to end", || {
            status = self.child.try_wait().expect("the service's state");
            status.is_some()
        })
        .await;
        assert!(!self.logged().contains("Traceback"), "{}", self.logged());
        status.and_then(|status| status.code())
    }
}

impl Drop for Service {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

/// Runs a test on a main context of its own, so that tests can run side by side.
fn run(test: impl Future<Output = ()>) {
    glib::MainContext::new().block_on(test);
}

async fn until(what: &str, mut holds: impl FnMut() -> bool) {
    let deadline = Instant::now() + Duration::from_secs(15);
    while !holds() {
        assert!(Instant::now() < deadline, "waited 15 s for {what}");
        glib::timeout_future(Duration::from_millis(5)).await;
    }
}

type Told = Rc<RefCell<Vec<String>>>;

/// What a watch heard, in words a failed assertion can show.
fn told(event: &Event) -> String {
    match event {
        Event::Up => "up".to_owned(),
        Event::Down => "down".to_owned(),
        Event::Changed(changed) => {
            let mut told = match changed.rev {
                Some(rev) => format!("changed at {rev}:"),
                None => "changed, not readable:".to_owned(),
            };
            let topics = [
                ("shelf", changed.shelf),
                ("status", changed.status),
                ("settings", changed.settings),
                ("library", changed.library),
            ];
            for (topic, moved) in topics {
                if moved {
                    told.push(' ');
                    told.push_str(topic);
                }
            }
            told
        }
    }
}

fn listener(heard: &Told) -> impl Fn(Event) + 'static {
    let heard = heard.clone();
    move |event| heard.borrow_mut().push(told(&event))
}

fn names<T>(named: &Named<T>) -> Vec<&str> {
    named.0.iter().map(|(name, _)| name.as_str()).collect()
}

#[test]
fn settings_and_the_first_launch_shelf_hold_across_a_restart() {
    run(async {
        let bus = Bus::start();
        let connection = bus.connect();
        let mut service = Service::start(&bus);
        service.ready(&connection).await;

        let client = bus::on(connection.clone(), Caller::Shelf, PROFILE).expect("a client");
        let heard = Told::default();
        let _watch = client.watch(listener(&heard));
        until("the watch to hear the service", || heard.borrow().len() == 1).await;

        // A new store.
        let shelf = client.shelf().await.expect("shelf.get");
        assert_eq!(shelf.rev, 0);
        assert_eq!(shelf.result.status.state, State::FirstLaunch);
        assert!(shelf.result.selection.is_none() && shelf.result.pending.is_none());
        assert!(shelf.result.status.models.iter().all(|model| model.state == ModelState::Unknown));
        assert!(!shelf.result.status.paused && !shelf.result.different.shown);
        let first = shelf.result.first_launch.expect("the first-launch line");
        assert_eq!(first.interests.len(), 5);
        assert!(!first.start_at_login);

        let settings = client.settings().await.expect("settings.get");
        assert_eq!(settings.rev, 0);
        assert_eq!(
            names(&settings.result.interests.topics),
            ["Economics", "Finance and markets", "AI", "Technology", "Quantitative finance"]
        );
        assert_eq!(
            names(&settings.result.level.areas),
            ["Quantitative finance", "Economics and finance", "AI and technology"]
        );
        assert_eq!(settings.result.general.shelf_edge, Edge::Right);

        // Changes, each announced with the revision its reply already had.
        let moved = client.set(&[Change::ShelfEdge(Edge::Left)]).await.expect("settings.set");
        assert_eq!((moved.rev, moved.result.general.shelf_edge), (1, Edge::Left));
        let paused = client.set(&[Change::Paused(true)]).await.expect("settings.set");
        assert_eq!((paused.rev, paused.result.updates.paused), (2, true));
        let added = client.set(&[Change::Topic("Tide tables".to_owned(), Weight::More)]).await.expect("settings.set");
        assert_eq!(added.rev, 3);
        assert_eq!(added.result.interests.topics.0.last(), Some(&("Tide tables".to_owned(), Weight::More)));
        assert_eq!(added.result.interests.topics.0.len(), 6);

        // A change that changes nothing, and two that are refused, move nothing.
        let same = client.set(&[Change::ShelfEdge(Edge::Left)]).await.expect("settings.set");
        assert_eq!((same.rev, &same.result), (3, &added.result));
        let refused =
            client.set(&[Change::Articles(9), Change::ShelfEdge(Edge::Right)]).await.expect_err("nine articles");
        assert_eq!((refused.code, refused.invalid_paths()), (Code::InvalidParams, vec!["updates.articles"]));
        let refused =
            client.set(&[Change::Area("Law".to_owned(), Familiarity::New)]).await.expect_err("an area Sill has not");
        assert_eq!((refused.code, refused.invalid_paths()), (Code::InvalidParams, vec!["level.areas"]));
        let kept = client.settings().await.expect("settings.get");
        assert_eq!((kept.rev, &kept.result), (3, &added.result));
        assert!(client.shelf().await.expect("shelf.get").result.status.paused);

        until("the three changes to be announced", || heard.borrow().len() == 4).await;

        // The service goes. A shelf's call does not start it and is answered at once.
        assert_eq!(service.stop().await, Some(0));
        until("the watch to hear the service go", || heard.borrow().len() == 5).await;
        let asked = Instant::now();
        assert_eq!(client.shelf().await.expect_err("no service").code, Code::Transport);
        assert!(asked.elapsed() < Duration::from_secs(2), "the refusal took {:?}", asked.elapsed());

        // It comes back on the same store, and holds what was set.
        let mut service = Service::start(&bus);
        service.ready(&connection).await;
        until("the watch to hear the service again", || heard.borrow().len() == 6).await;
        let after = client.settings().await.expect("settings.get");
        assert_eq!((after.rev, &after.result), (3, &added.result));
        let shelf = client.shelf().await.expect("shelf.get");
        assert_eq!((shelf.rev, shelf.result.status.state, shelf.result.status.paused), (3, State::FirstLaunch, true));

        assert_eq!(
            *heard.borrow(),
            [
                "up",
                "changed at 1: settings",
                "changed at 2: status settings",
                "changed at 3: shelf settings",
                "down",
                "up",
            ]
        );
        assert_eq!(service.stop().await, Some(0));
    });
}

#[test]
fn only_the_service_that_owns_the_name_is_heard() {
    run(async {
        let bus = Bus::start();
        let connection = bus.connect();
        let mut service = Service::start(&bus);
        service.ready(&connection).await;

        let client = bus::on(connection.clone(), Caller::Application, PROFILE).expect("a client");
        let heard = Told::default();
        let _watch = client.watch(listener(&heard));
        until("the watch to hear the service", || heard.borrow().len() == 1).await;

        // Another program on the bus sends the service's signal, from the service's object.
        let other = bus.connect();
        let forged =
            serde_json::json!({"v": 1, "event": "changed", "rev": 99, "topics": ["shelf", "status"]}).to_string();
        other.emit_signal(None, OBJECT, INTERFACE, "Changed", Some(&(99u64, forged).to_variant())).expect("a signal");
        other.flush_sync(gio::Cancellable::NONE).expect("the signal sent");

        let moved = client.set(&[Change::ShelfEdge(Edge::Left)]).await.expect("settings.set");
        until("the change to be announced", || heard.borrow().len() >= 2).await;
        client.settings().await.expect("settings.get");
        assert_eq!(moved.rev, 1);
        assert_eq!(*heard.borrow(), ["up", "changed at 1: settings"]);
        assert_eq!(service.stop().await, Some(0));
    });
}

#[test]
fn the_shelf_does_not_start_the_service_and_the_application_does() {
    run(async {
        let bus = Bus::start();
        let connection = bus.connect();
        let startable: Vec<String> = daemon(&connection, "ListActivatableNames", None);
        assert!(startable.iter().any(|name| name == NAME), "the bus cannot start {NAME}: {startable:?}");

        let shelf = bus::on(connection.clone(), Caller::Shelf, PROFILE).expect("a client");
        assert_eq!(shelf.shelf().await.expect_err("no service").code, Code::Transport);
        glib::timeout_future(Duration::from_millis(300)).await;
        assert!(!owned(&connection), "a shelf's call started the service");
        assert!(!bus.data().exists(), "a shelf's call made a store");

        let application = bus::on(connection.clone(), Caller::Application, PROFILE).expect("a client");
        let answered = application.shelf().await.expect("the service, started by the bus");
        assert_eq!((answered.rev, answered.result.status.state), (0, State::FirstLaunch));
        assert!(owned(&connection));
        // The shelf is answered now that the service runs.
        assert_eq!(shelf.shelf().await.expect("shelf.get").result, answered.result);

        // The bus started it, so it ends when the bus does.
        let process: u32 = daemon(&connection, "GetConnectionUnixProcessID", Some(NAME));
        drop(bus);
        until("the service to end with its bus", || !Path::new(&format!("/proc/{process}")).exists()).await;
    });
}
