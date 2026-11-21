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
use std::os::unix::fs::{DirBuilderExt, PermissionsExt};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::rc::Rc;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::{Duration, Instant};

use gio::glib;
use gio::prelude::*;
use serde_json::{Value, json};
use sill_client::bus::{self, Caller};
use sill_client::client::Event;
use sill_client::doc::*;
use sill_client::{Client, Code, span};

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

    /// Holds the bus daemon still without ending it: connections stay open and nothing is answered.
    fn hold(&self) {
        self.signal("-STOP");
    }

    /// Lets a held bus daemon go on with what was sent to it meanwhile.
    fn release(&self) {
        self.signal("-CONT");
    }

    fn signal(&self, signal: &str) {
        let asked = Command::new("kill").args([signal, &self.daemon.id().to_string()]).status();
        assert!(asked.is_ok_and(|status| status.success()), "the bus daemon could not be signalled");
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

    /// Holds the service still without ending it: it keeps its name and answers nothing.
    fn freeze(&self) {
        let asked = Command::new("kill").args(["-STOP", &self.child.id().to_string()]).status();
        assert!(asked.is_ok_and(|status| status.success()), "the service could not be signalled");
    }

    /// Ends the service where it stands, as the kernel ends a program: nothing of its own runs.
    fn kill(&mut self) {
        self.child.kill().expect("the service could not be killed");
        self.child.wait().expect("the service's state");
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

/// As `listener`, and it names those of `articles` an event says changed.
fn watching(heard: &Told, articles: &[Id]) -> impl Fn(Event) + 'static {
    let (heard, articles) = (heard.clone(), articles.to_vec());
    move |event| {
        let mut told = told(&event);
        if let Event::Changed(changed) = &event {
            for article in articles.iter().filter(|article| changed.article(article)) {
                told.push_str(&format!(" article:{}", article.as_str()));
            }
        }
        heard.borrow_mut().push(told);
    }
}

/// Waits for the event at `rev` and gives everything heard since the last time, leaving none.
async fn heard_to(heard: &Told, rev: u64) -> Vec<String> {
    let last = format!("changed at {rev}:");
    until(&format!("the event at {rev}"), || heard.borrow().last().is_some_and(|told| told.starts_with(&last))).await;
    heard.take()
}

type Calls = Client<bus::Session>;

fn id(text: &str) -> Id {
    Id::parse(text).unwrap_or_else(|| panic!("{text:?} is not an id"))
}

/// A `dev.*` call, which is how these tests fill a store. Gives the `rev` it answered at.
async fn dev(client: &Calls, method: &str, params: Value) -> u64 {
    client.call::<Done>(method, params).await.unwrap_or_else(|refused| panic!("{method}: {refused}")).rev
}

async fn put(client: &Calls, documents: &[Value]) -> u64 {
    let mut rev = 0;
    for document in documents {
        rev = dev(client, "dev.put_article", json!({"document": document})).await;
    }
    rev
}

/// The contract's time, `hours` before `now`.
fn stamp(now: &glib::DateTime, hours: i32) -> String {
    let moment = now.add_hours(-hours).expect("a time");
    moment.format("%Y-%m-%dT%H:%M:%SZ").expect("a time").to_string()
}

/// The service's clock is fixed at the time the test began: what it stamps can then be compared, and
/// nothing a test stores is old enough for the service to expire it when it starts again.
async fn fix_clock(client: &Calls) -> (glib::DateTime, Time) {
    let now = glib::DateTime::now_utc().expect("the time");
    let text = stamp(&now, 0);
    dev(client, "dev.set_clock", json!({"now": text})).await;
    (now, Time::parse(&text).expect("a contract time"))
}

/// A small prepared article `a_test<n>`, published `n` hours before `now`: the one the service's own
/// tests build (`service/tests/support.py`).
fn article(n: u32, now: &glib::DateTime) -> Value {
    json!({
        "id": format!("a_test{n:04}"), "kind": "news", "topic": "Test topic", "subject": "Test subject",
        "neighbour_of": null, "source": {"name": "Test Source", "type": "news"},
        "url": format!("https://example.invalid/{n}"), "published_at": stamp(now, n as i32),
        "fetched_at": stamp(now, 0), "read_minutes": 3, "headline_original": format!("Original headline {n}"),
        "opening_lines": format!("Opening lines {n}."), "access": "full",
        "body": [{"type": "paragraph", "text": format!("Body text of article {n}.")}],
        "alternatives": [], "deeper": [], "prepared": "ready",
        "ai": {"written_by": {"provider": "claude", "model": "sonnet"}, "written_at": stamp(now, 0),
               "headline_rewritten": format!("Rewritten headline {n}"), "summary": format!("Summary of article {n}."),
               "summary_basis": "full", "context": [], "notes": [], "terms": []},
        "why": {"code": "follows_topic", "text": "You follow Test topic."},
        "state": {"new": false, "seen": false, "read": false, "kept": false, "kept_at": null, "hidden": false},
    })
}

/// `document` with the values at these pointers replaced.
fn with(mut document: Value, changes: &[(&str, Value)]) -> Value {
    for (pointer, value) in changes {
        *document.pointer_mut(pointer).unwrap_or_else(|| panic!("nothing at {pointer}")) = value.clone();
    }
    document
}

/// The selection that holds these article documents in this order, as `dev.put_selection` takes one.
fn selection_of(selection: &str, origin: &str, created_at: &Time, documents: &[Value], new: bool) -> Value {
    let rows: Vec<Value> = documents
        .iter()
        .enumerate()
        .map(|(position, document)| {
            let mut state = document["state"].clone();
            state["new"] = json!(new);
            json!({
                "position": position, "article_id": document["id"], "kind": document["kind"],
                "topic": document["topic"], "subject": document["subject"], "neighbour_of": document["neighbour_of"],
                "source": document["source"], "published_at": document["published_at"],
                "read_minutes": document["read_minutes"], "access": document["access"],
                "prepared": document["prepared"], "headline_original": document["headline_original"],
                "headline_rewritten": document["ai"]["headline_rewritten"], "summary": document["ai"]["summary"],
                "opening_lines": document["opening_lines"], "why": document["why"], "state": state,
            })
        })
        .collect();
    json!({"id": selection, "origin": origin, "created_at": created_at.as_str(), "committed_at": null, "rows": rows})
}

/// The result of the named exchange in one of the contract's vector files.
fn vector(file: &str, name: &str) -> Value {
    let text = fs::read_to_string(repo().join("contract/vectors").join(file)).expect("a vector file");
    let vectors: Value = serde_json::from_str(&text).expect("vectors are JSON");
    let exchanges = vectors["exchanges"].as_array().expect("exchanges");
    let found = exchanges.iter().find(|exchange| exchange["name"] == name);
    found.unwrap_or_else(|| panic!("{file} has no exchange named {name:?}"))["response"]["result"].clone()
}

/// One request text sent as it stands, and the answer: for what the client itself never sends.
fn raw(connection: &gio::DBusConnection, text: &str) -> Value {
    serde_json::from_str(&answered(connection, text)).expect("an answer in JSON")
}

/// The answer to `text` as the service wrote it.
fn answered(connection: &gio::DBusConnection, text: &str) -> String {
    let reply = connection
        .call_sync(
            Some(NAME),
            OBJECT,
            INTERFACE,
            "Call",
            Some(&(text,).to_variant()),
            None,
            gio::DBusCallFlags::NO_AUTO_START,
            5000,
            gio::Cancellable::NONE,
        )
        .expect("Call");
    reply.get::<(String,)>().expect("an answer of one string").0
}

fn ids(rows: &[Row]) -> Vec<&str> {
    rows.iter().map(|row| row.article_id.as_str()).collect()
}

fn listed(library: &Library) -> Vec<&str> {
    library.rows.iter().map(|row| row.article_id.as_str()).collect()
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

#[test]
fn a_filled_store_answers_selections_and_article_state_and_keeps_them_across_a_restart() {
    run(async {
        let bus = Bus::start();
        let connection = bus.connect();
        let mut service = Service::start(&bus);
        service.ready(&connection).await;
        let client = bus::on(connection.clone(), Caller::Application, PROFILE).expect("a client");
        let (now, at) = fix_clock(&client).await;

        // The store: the contract's own article with every block type, a selection of five on the
        // shelf, one of three waiting, and four saved articles no selection holds.
        let fixture = with(
            vector("article.json", "prepared article with every block type, written by the fallback"),
            &[("/fetched_at", json!(at.as_str()))],
        );
        let stored: Vec<Value> = (1..=12).map(|n| article(n, &now)).collect();
        put(&client, std::slice::from_ref(&fixture)).await;
        put(&client, &stored).await;
        let shown = selection_of("s_test000001", "scheduled", &at, &stored[0..5], true);
        let waiting = selection_of("s_test000002", "scheduled", &at, &stored[5..8], false);
        dev(&client, "dev.put_selection", json!({"document": shown, "as": "shown"})).await;
        let filled = dev(&client, "dev.put_selection", json!({"document": waiting, "as": "pending"})).await;
        let (first, second) = (id("s_test000001"), id("s_test000002"));
        let (one, two, three) = (id("a_test0001"), id("a_test0002"), id("a_test0003"));

        let heard = Told::default();
        let _watch = client.watch(watching(&heard, &[one.clone(), two.clone(), three.clone()]));
        until("the watch to hear the service", || heard.borrow().len() == 1).await;
        heard.take();

        // The service gives back the article it was given, block for block.
        let whole: Article = serde_json::from_value(fixture.clone()).expect("the vector is an article");
        let read = client.article(&whole.id).await.expect("article.get");
        assert_eq!((read.rev, &read.result), (filled, &whole));
        assert_eq!(whole.body.len(), fixture["body"].as_array().expect("a body").len());

        let shelf = client.shelf().await.expect("shelf.get");
        assert_eq!((shelf.rev, shelf.result.status.state), (filled, State::NewSelectionReady));
        let selection = shelf.result.selection.as_ref().expect("a selection");
        assert_eq!(
            (&selection.id, selection.origin, &selection.committed_at),
            (&first, Origin::Scheduled, &Some(at.clone()))
        );
        assert_eq!(ids(&selection.rows), ["a_test0001", "a_test0002", "a_test0003", "a_test0004", "a_test0005"]);
        assert!(selection.rows.iter().all(|row| row.state.new && !row.state.seen && !row.state.read));
        assert_eq!(selection.rows[0].headline_rewritten.as_deref(), Some("Rewritten headline 1"));
        assert_eq!(shelf.result.pending, Some(Pending { selection_id: second.clone(), ready_at: at.clone() }));
        assert_eq!(shelf.result.first_launch, None);
        let unread = Different { shown: true, enabled: true, hint: Hint::SavedUnread, saved_unread: 4 };
        assert_eq!(shelf.result.different, unread);

        // Opening makes an article seen; the end makes it read, and only then is the article named.
        assert_eq!(client.opened(&one).await.expect("article.reading").rev, filled + 1);
        assert_eq!(client.opened(&one).await.expect("article.reading").rev, filled + 1);
        assert_eq!(client.reached_end(&one).await.expect("article.reading").rev, filled + 2);
        assert_eq!(client.reached_end(&one).await.expect("article.reading").rev, filled + 2);
        // The end without the opening says both.
        assert_eq!(client.reached_end(&two).await.expect("article.reading").rev, filled + 3);
        let state = client.article(&one).await.expect("article.get").result.state;
        assert_eq!((state.new, state.seen, state.read), (true, true, true));
        assert_eq!(
            heard_to(&heard, filled + 3).await,
            [
                format!("changed at {}: shelf", filled + 1),
                format!("changed at {}: shelf article:a_test0001", filled + 2),
                format!("changed at {}: shelf article:a_test0002", filled + 3),
            ]
        );

        // Keep and Hide, and the same call with the value before as their Undo.
        let kept = client.keep(&two, true).await.expect("article.set");
        assert_eq!((kept.rev, &kept.result.id), (filled + 4, &two));
        assert_eq!((kept.result.state.kept, &kept.result.state.kept_at), (true, &Some(at.clone())));
        assert_eq!(client.keep(&two, true).await.expect("article.set"), kept);
        let hidden = client.hide(&three, true).await.expect("article.set");
        assert_eq!((hidden.rev, hidden.result.state.hidden, hidden.result.state.kept), (filled + 5, true, false));
        // A hidden article keeps its row, which is where its Undo is offered.
        let rows = client.shelf().await.expect("shelf.get").result.selection.expect("a selection").rows;
        assert_eq!(rows.iter().map(|row| row.state.hidden).collect::<Vec<_>>(), [false, false, true, false, false]);
        assert_eq!((rows[1].state.kept, &rows[1].state.kept_at), (true, &Some(at.clone())));
        let back = client.hide(&three, false).await.expect("article.set");
        assert_eq!((back.rev, back.result.state.hidden), (filled + 6, false));
        assert_eq!(
            heard_to(&heard, filled + 6).await,
            [
                format!("changed at {}: shelf library article:a_test0002", filled + 4),
                format!("changed at {}: shelf library article:a_test0003", filled + 5),
                format!("changed at {}: shelf library article:a_test0003", filled + 6),
            ]
        );

        // Looking at the shelf: every row is seen and none is new. A second look changes nothing,
        // and neither does a look at the selection that still waits.
        assert_eq!(client.mark_seen(&first).await.expect("shelf.mark_seen").rev, filled + 7);
        assert_eq!(client.mark_seen(&first).await.expect("shelf.mark_seen").rev, filled + 7);
        assert_eq!(client.mark_seen(&second).await.expect("shelf.mark_seen").rev, filled + 7);
        assert_eq!(client.mark_seen(&id("s_nosuchselection")).await.expect_err("no selection").code, Code::NotFound);
        let looked = client.shelf().await.expect("shelf.get").result;
        assert!(looked.selection.expect("a selection").rows.iter().all(|row| row.state.seen && !row.state.new));
        assert_eq!(looked.different, unread);

        // The shelf shows the waiting selection when the client says so, and only once.
        let committed = client.commit(&second, false).await.expect("shelf.commit");
        assert_eq!((committed.rev, committed.result.status.state), (filled + 8, State::UpToDate));
        let selection = committed.result.selection.as_ref().expect("a selection");
        assert_eq!((&selection.id, &selection.committed_at), (&second, &Some(at.clone())));
        assert_eq!(ids(&selection.rows), ["a_test0006", "a_test0007", "a_test0008"]);
        assert!(selection.rows.iter().all(|row| row.state.new && !row.state.seen));
        assert_eq!(committed.result.pending, None);
        assert_eq!(client.commit(&second, false).await.expect_err("nothing waits").code, Code::NotPending);
        assert_eq!(client.commit(&first, true).await.expect_err("nothing waits").code, Code::NotPending);
        assert_eq!(
            heard_to(&heard, filled + 8).await,
            [format!("changed at {}: shelf", filled + 7), format!("changed at {}: shelf status", filled + 8)]
        );

        // A reader opened from the first selection still finds it, with no row marked new.
        let past = client.selection(&first).await.expect("selection.get").result;
        assert_eq!((past.rows.len(), past.rows.iter().any(|row| row.state.new)), (5, false));
        assert_eq!((past.rows[0].state.read, past.rows[1].state.read, past.rows[2].state.read), (true, true, false));
        assert_eq!(client.selection(&id("s_nosuchselection")).await.expect_err("no selection").code, Code::NotFound);

        // Refresh brings saved articles nobody has seen, newest first, for as long as one is left.
        let different = client.different().await.expect("shelf.different");
        let selection = different.result.selection.as_ref().expect("a selection");
        assert_eq!((different.rev, selection.origin), (filled + 9, Origin::Different));
        assert_eq!(ids(&selection.rows), ["a_test0009", "a_test0010", "a_test0011"]);
        let left = Different { shown: true, enabled: true, hint: Hint::SavedUnread, saved_unread: 1 };
        assert_eq!(different.result.different, left);
        let last = client.different().await.expect("shelf.different");
        assert_eq!(ids(&last.result.selection.as_ref().expect("a selection").rows), ["a_test0012"]);
        let none = Different { shown: true, enabled: false, hint: Hint::None, saved_unread: 0 };
        assert_eq!((last.rev, &last.result.different), (filled + 10, &none));
        assert_eq!(client.different().await.expect_err("nothing unseen is saved").code, Code::Conflict);
        assert_eq!(
            heard_to(&heard, filled + 10).await,
            [format!("changed at {}: shelf status", filled + 9), format!("changed at {}: shelf status", filled + 10)]
        );

        // A restart with no network: the selection, its summaries, the articles and their state are there.
        let before = client.shelf().await.expect("shelf.get");
        assert_eq!(service.stop().await, Some(0));
        until("the watch to hear the service go", || heard.borrow().len() == 1).await;
        let mut service = Service::start(&bus);
        service.ready(&connection).await;
        until("the watch to hear the service again", || heard.borrow().len() == 2).await;
        assert_eq!(heard.take(), ["down", "up"]);
        assert_eq!(client.shelf().await.expect("shelf.get"), before);
        assert_eq!(client.article(&whole.id).await.expect("article.get"), read_at(&read, filled + 10));
        let state = client.article(&two).await.expect("article.get").result.state;
        assert_eq!((state.seen, state.read, state.kept, state.kept_at), (true, true, true, Some(at.clone())));
        assert_eq!(client.selection(&first).await.expect("selection.get").result, past);
        // Reading is only ever set, so a second end changes nothing after the restart either.
        assert_eq!(client.reached_end(&one).await.expect("article.reading").rev, filled + 10);

        assert_eq!(service.stop().await, Some(0));
    });
}

/// The same answer, as the service gives it once `rev` has moved on.
fn read_at<T: Clone>(reply: &sill_client::Reply<T>, rev: u64) -> sill_client::Reply<T> {
    sill_client::Reply { rev, result: reply.result.clone() }
}

#[test]
fn every_chip_is_noted_and_undone_and_a_neighbouring_topic_joins_interests() {
    run(async {
        let bus = Bus::start();
        let connection = bus.connect();
        let mut service = Service::start(&bus);
        service.ready(&connection).await;
        let client = bus::on(connection.clone(), Caller::Application, PROFILE).expect("a client");
        let (now, _) = fix_clock(&client).await;
        let near =
            with(article(2, &now), &[("/topic", json!("Energy markets")), ("/neighbour_of", json!("Economics"))]);
        let filled = put(&client, &[article(1, &now), near]).await;
        let (plain, near) = (id("a_test0001"), id("a_test0002"));

        let heard = Told::default();
        let _watch = client.watch(listener(&heard));
        until("the watch to hear the service", || heard.borrow().len() == 1).await;
        heard.take();

        // Each chip of the reader is one note. None of these changes what a window shows.
        let chips = [
            (Chip::MoreTopic, Some("Test topic")),
            (Chip::MoreSubject, Some("Test subject")),
            (Chip::MoreSource, Some("Test Source")),
            (Chip::MoreDifficulty, None),
            (Chip::LessTopic, Some("Test topic")),
            (Chip::LessSubject, Some("Test subject")),
            (Chip::LessSource, Some("Test Source")),
            (Chip::TooBasic, None),
            (Chip::TooAdvanced, None),
        ];
        let mut notes = Vec::new();
        for (chip, name) in chips {
            let noted = client.feedback(&plain, chip).await.unwrap_or_else(|refused| panic!("{chip:?}: {refused}"));
            let said = (noted.result.direction, noted.result.scope, noted.result.detail);
            assert_eq!((noted.rev, said, noted.result.name.as_deref()), (filled, chip.coded(), name), "{chip:?}");
            notes.push(noted.result.feedback_id);
        }
        let mut distinct = notes.clone();
        distinct.sort();
        distinct.dedup();
        assert_eq!(distinct.len(), 9);
        assert_eq!(
            client.feedback(&id("a_nosucharticle"), Chip::MoreTopic).await.expect_err("no article").code,
            Code::NotFound
        );

        // Undo takes a note back once.
        assert_eq!(client.undo(&notes[0]).await.expect("feedback.undo").rev, filled);
        assert_eq!(client.undo(&notes[0]).await.expect_err("already undone").code, Code::NotFound);
        assert_eq!(client.undo(&id("f_nosuchnote")).await.expect_err("no note").code, Code::NotFound);

        // More on the topic of a neighbouring article puts that topic in Interests, at Normal.
        let more = client.feedback(&near, Chip::MoreTopic).await.expect("feedback.add");
        assert_eq!((more.rev, more.result.name.as_deref()), (filled + 1, Some("Energy markets")));
        let settings = client.settings().await.expect("settings.get").result;
        let followed =
            ["Economics", "Finance and markets", "AI", "Technology", "Quantitative finance", "Energy markets"];
        assert_eq!(names(&settings.interests.topics), followed);
        assert_eq!(settings.interests.topics.0[5].1, Weight::Normal);
        // Once it is there, a second note adds nothing.
        let again = client.feedback(&near, Chip::MoreTopic).await.expect("feedback.add");
        assert_eq!(again.rev, filled + 1);
        assert_eq!(heard_to(&heard, filled + 1).await, [format!("changed at {}: shelf settings", filled + 1)]);

        // The notes outlive the service that took them: this Undo is of a note given before a restart.
        assert_eq!(service.stop().await, Some(0));
        let mut service = Service::start(&bus);
        service.ready(&connection).await;
        until("the watch to hear the service again", || heard.borrow().len() == 2).await;
        heard.take();
        assert_eq!(client.undo(&again.result.feedback_id).await.expect("feedback.undo").rev, filled + 1);
        assert_eq!(client.undo(&more.result.feedback_id).await.expect("feedback.undo").rev, filled + 2);
        assert_eq!(names(&client.settings().await.expect("settings.get").result.interests.topics), followed[..5]);
        assert_eq!(heard_to(&heard, filled + 2).await, [format!("changed at {}: shelf settings", filled + 2)]);

        // A topic the user has since weighted is theirs, and Undo of the note leaves it.
        let third = client.feedback(&near, Chip::MoreTopic).await.expect("feedback.add");
        let weighted =
            client.set(&[Change::Topic("Energy markets".to_owned(), Weight::More)]).await.expect("settings.set");
        assert_eq!((third.rev, weighted.rev), (filled + 3, filled + 4));
        assert_eq!(client.undo(&third.result.feedback_id).await.expect("feedback.undo").rev, filled + 4);
        let settings = client.settings().await.expect("settings.get").result;
        assert_eq!(settings.interests.topics.0[5], ("Energy markets".to_owned(), Weight::More));

        assert_eq!(service.stop().await, Some(0));
    });
}

#[test]
fn the_library_lists_pages_and_finds_words_where_the_contract_says() {
    run(async {
        let bus = Bus::start();
        let connection = bus.connect();
        let mut service = Service::start(&bus);
        service.ready(&connection).await;
        let client = bus::on(connection.clone(), Caller::Application, PROFILE).expect("a client");
        let (now, at) = fix_clock(&client).await;

        // One article for each place a search looks, in the order the contract names the places.
        // The text is composed, as the contract's texts are. `g\u{303}` has no composed form.
        let text = "\u{1d49c}\u{1d4c1}\u{1d4c5}\u{1d4bd}\u{1d4b6} \u{1f1e6}\u{1f1fa} caf\u{e9} g\u{303}uide: the Bandicoot burrows, \
                    and a second bandicoot follows.";
        let documents = [
            with(article(1, &now), &[("/ai/headline_rewritten", json!("Quokka census finishes early"))]),
            with(article(2, &now), &[("/topic", json!("Wombat policy"))]),
            with(article(3, &now), &[("/subject", json!("Numbat habitat"))]),
            with(article(4, &now), &[("/source/name", json!("Bilby Gazette"))]),
            with(article(5, &now), &[("/headline_original", json!("Dugong count revised"))]),
            with(article(6, &now), &[("/ai/summary", json!("The potoroo returned."))]),
            with(article(7, &now), &[("/body/0/text", json!(text))]),
            // A primer, which the list puts after the news.
            with(article(8, &now), &[("/kind", json!("primer"))]),
            // Kept and hidden: in Kept, and in no other list.
            with(article(9, &now), &[("/state/kept", json!(true)), ("/state/hidden", json!(true))]),
            // Hidden: in no list.
            with(article(10, &now), &[("/state/hidden", json!(true))]),
            // Stored with no AI text and only an excerpt: listed under its own headline.
            with(
                article(11, &now),
                &[("/access", json!("partial")), ("/prepared", json!("none")), ("/ai", Value::Null)],
            ),
        ];
        put(&client, &documents).await;

        let everything = [
            "a_test0001",
            "a_test0002",
            "a_test0003",
            "a_test0004",
            "a_test0005",
            "a_test0006",
            "a_test0007",
            "a_test0011",
            "a_test0008",
        ];
        let all = client.library(View::All, None, 100, None).await.expect("library.list").result;
        assert_eq!((all.view, all.query.as_deref(), all.count, &all.next_cursor), (View::All, None, 9, &None));
        assert_eq!(listed(&all), everything);
        assert!(all.rows.iter().all(|row| row.found.is_none() && !row.kept));
        let (first, bare) = (&all.rows[0], &all.rows[7]);
        assert_eq!(
            (first.headline.as_str(), first.headline_is),
            ("Quokka census finishes early", HeadlineIs::Rewritten)
        );
        assert_eq!((bare.headline.as_str(), bare.headline_is), ("Original headline 11", HeadlineIs::Original));
        assert_eq!((bare.access, bare.prepared, all.rows[8].kind), (Access::Partial, Prepared::None, Kind::Primer));
        let kept = client.library(View::Kept, None, 100, None).await.expect("library.list").result;
        assert_eq!((listed(&kept), kept.count, kept.rows[0].kept), (vec!["a_test0009"], 1, true));
        assert_eq!(client.article(&id("a_test0009")).await.expect("article.get").result.state.kept_at, Some(at));

        // Pages: each says how many rows there are in all, and the last gives no cursor.
        let mut paged = Vec::new();
        let mut cursor: Option<String> = None;
        for size in [4, 4, 1] {
            let page = client.library(View::All, None, 4, cursor.as_deref()).await.expect("library.list").result;
            assert_eq!((page.rows.len(), page.count), (size, 9));
            paged.extend(page.rows);
            cursor = page.next_cursor;
        }
        assert_eq!((paged, cursor), (all.rows.clone(), None));
        for (limit, cursor) in [(0, None), (101, None), (4, Some("0|-|a_test0001 ")), (4, Some("never given"))] {
            let refused = client.library(View::All, None, limit, cursor).await.expect_err("out of the contract");
            assert_eq!(refused.code, Code::InvalidParams, "limit {limit}, cursor {cursor:?}");
        }

        // A search says where it found its words, and its spans mark them in the text it gives.
        let found = async |query: &str| {
            let page = client
                .library(View::All, Some(query), 100, None)
                .await
                .unwrap_or_else(|refused| panic!("{query:?}: {refused}"));
            let rows = page.result.rows.into_iter().map(|row| {
                let found = row.found.unwrap_or_else(|| panic!("{query:?} found {} nowhere", row.article_id.as_str()));
                let marked: Vec<String> = span::usable(&found.text, &found.spans)
                    .into_iter()
                    .map(|range| {
                        found.text[range.unwrap_or_else(|| panic!("{query:?}: a span the client drops in {found:?}"))]
                            .to_owned()
                    })
                    .collect();
                (row.article_id.as_str().to_owned(), found.field, found.text, marked)
            });
            (page.result.query, page.result.count, rows.collect::<Vec<_>>())
        };
        let one = |article: &str, field: MatchField, text: &str, marked: &[&str]| {
            (
                article.to_owned(),
                field,
                text.to_owned(),
                marked.iter().map(|part| (*part).to_owned()).collect::<Vec<_>>(),
            )
        };
        let places = [
            ("quokka", one("a_test0001", MatchField::Headline, "Quokka census finishes early", &["Quokka"])),
            ("WOMBAT pol", one("a_test0002", MatchField::Topic, "Wombat policy", &["Wombat pol"])),
            ("numbat", one("a_test0003", MatchField::Subject, "Numbat habitat", &["Numbat"])),
            ("bilby gazette", one("a_test0004", MatchField::Source, "Bilby Gazette", &["Bilby Gazette"])),
            ("dugong", one("a_test0005", MatchField::HeadlineOriginal, "Dugong count revised", &["Dugong"])),
            ("potoroo", one("a_test0006", MatchField::Summary, "The potoroo returned.", &["potoroo"])),
            // After characters outside the basic plane, a flag and two accents, twice.
            ("bandicoot", one("a_test0007", MatchField::Text, text, &["Bandicoot", "bandicoot"])),
            ("caf\u{e9} g\u{303}", one("a_test0007", MatchField::Text, text, &["caf\u{e9} g\u{303}"])),
            ("the bandi", one("a_test0007", MatchField::Text, text, &["the Bandi"])),
        ];
        for (query, row) in places {
            assert_eq!(found(query).await, (Some(query.to_owned()), 1, vec![row]), "{query:?}");
        }
        // The accent is found however the query writes it, and the query comes back composed.
        let composed = found("cafe\u{301}").await;
        assert_eq!(
            (composed.0.as_deref(), composed.2[0].3.as_slice()),
            (Some("caf\u{e9}"), ["caf\u{e9}".to_owned()].as_slice())
        );
        // A match that ends inside a word ends where a character does: `g` takes the mark that sits on it.
        let inside = [
            one("a_test0004", MatchField::Source, "Bilby Gazette", &["G"]),
            one("a_test0007", MatchField::Text, text, &["g\u{303}"]),
        ];
        assert_eq!(found("g").await, (Some("g".to_owned()), 2, inside.to_vec()));
        // A match starts where a word starts, and only the last word may end inside one.
        for nowhere in ["andicoot", "bandi burrows", "bandicoot the", "zebra"] {
            assert_eq!(found(nowhere).await, (Some(nowhere.to_owned()), 0, vec![]), "{nowhere:?}");
        }
        // Every listed article holds this word in a headline. The shown headline is looked at first, and
        // the original one answers for the row whose rewritten headline does not hold the word.
        let (_, count, rows) = found("headline").await;
        let fields: Vec<(&str, MatchField)> =
            rows.iter().map(|(article, field, _, _)| (article.as_str(), *field)).collect();
        let shown = |article| {
            (article, if article == "a_test0001" { MatchField::HeadlineOriginal } else { MatchField::Headline })
        };
        assert_eq!((count, fields), (9, everything.map(shown).to_vec()));
        assert_eq!(rows[0].2, "Original headline 1");
        let kept = client.library(View::Kept, Some("headline"), 100, None).await.expect("library.list").result;
        assert_eq!(listed(&kept), ["a_test0009"]);

        // A query with no letter or digit is no query.
        let none = client.library(View::All, Some(" \u{2014} !? "), 100, None).await.expect("library.list").result;
        assert_eq!(none, all);
        let long = "a".repeat(201);
        assert_eq!(
            client.library(View::All, Some(&long), 100, None).await.expect_err("too long").code,
            Code::InvalidParams
        );
        assert_eq!(
            client.library(View::All, Some(&long[..200]), 100, None).await.expect("library.list").result.count,
            0
        );

        // The same answers after a restart, with nothing but the store to answer from.
        let before = found("bandicoot").await;
        assert_eq!(service.stop().await, Some(0));
        let mut service = Service::start(&bus);
        service.ready(&connection).await;
        assert_eq!(found("bandicoot").await, before);
        assert_eq!(client.library(View::All, None, 100, None).await.expect("library.list").result, all);
        assert_eq!(service.stop().await, Some(0));
    });
}

#[test]
fn the_service_refuses_what_the_contract_refuses_and_the_client_reads_each_refusal() {
    run(async {
        let bus = Bus::start();
        let connection = bus.connect();
        let mut service = Service::start(&bus);
        service.ready(&connection).await;
        let client = bus::on(connection.clone(), Caller::Application, PROFILE).expect("a client");
        let (now, _) = fix_clock(&client).await;
        let filled = put(&client, &[article(1, &now)]).await;
        let (held, absent) = (id("a_test0001"), id("a_nosucharticle"));

        // What a typed call can be refused for.
        assert_eq!(client.article(&absent).await.expect_err("no article").code, Code::NotFound);
        assert_eq!(client.keep(&absent, true).await.expect_err("no article").code, Code::NotFound);
        assert_eq!(client.hide(&absent, true).await.expect_err("no article").code, Code::NotFound);
        assert_eq!(client.opened(&absent).await.expect_err("no article").code, Code::NotFound);
        assert_eq!(client.reached_end(&absent).await.expect_err("no article").code, Code::NotFound);
        assert_eq!(client.different().await.expect_err("no selection is shown").code, Code::Conflict);
        assert_eq!(
            client.commit(&id("s_nosuchselection"), false).await.expect_err("nothing waits").code,
            Code::NotPending
        );

        // What only a client with a defect would send, each answered under the id it was sent with.
        let refusals = [
            ("no.such_method", json!({}), Code::UnknownMethod),
            // A name no method could have is refused as a request, before it is looked up.
            ("Shelf.Get", json!({}), Code::InvalidParams),
            ("shelf.get", json!({"also": 1}), Code::InvalidParams),
            ("shelf.get", json!([]), Code::InvalidParams),
            ("article.set", json!({"id": held.as_str()}), Code::InvalidParams),
            ("article.set", json!({"id": held.as_str(), "kept": 1}), Code::InvalidParams),
            ("article.reading", json!({"id": held.as_str(), "opened": false}), Code::InvalidParams),
            ("article.reading", json!({"id": held.as_str()}), Code::InvalidParams),
            ("article.get", json!({"id": "A_TEST0001"}), Code::InvalidParams),
            (
                "feedback.add",
                json!({"article_id": held.as_str(), "direction": "less", "scope": "difficulty"}),
                Code::InvalidParams,
            ),
            (
                "feedback.add",
                json!({"article_id": held.as_str(), "direction": "more", "scope": "topic", "detail": "too_basic"}),
                Code::InvalidParams,
            ),
            ("library.list", json!({"view": "bookmarks", "limit": 10}), Code::InvalidParams),
            ("library.list", json!({"view": "all"}), Code::InvalidParams),
            ("settings.set", json!({}), Code::InvalidParams),
            ("dev.put_article", json!({"document": {"id": "a_test0002"}}), Code::InvalidParams),
        ];
        for (method, params, code) in refusals {
            let refused = client.call::<Value>(method, params.clone()).await.expect_err("a refusal");
            assert_eq!(refused.code, code, "{method} {params}: {refused}");
        }
        // A request over the bound is not sent at all.
        let large = client.call::<Value>("dev.put_article", json!({"document": "x".repeat(70_000)})).await;
        assert_eq!(large.expect_err("over 64 kB").code, Code::TooLarge);

        // What is not a request at all, sent as text: the answer names no id, or the one that could be read.
        let refused = |text: &str| {
            let answer = raw(&connection, text);
            assert_eq!((&answer["v"], &answer["ok"]), (&json!(1), &json!(false)), "{answer}");
            assert!(answer.get("rev").is_none() && answer.get("result").is_none(), "{answer}");
            (answer["id"].clone(), answer["error"]["code"].as_str().expect("a code").to_owned())
        };
        let invalid = |id: Value| (id, "invalid_params".to_owned());
        assert_eq!(refused("not JSON"), invalid(Value::Null));
        assert_eq!(refused("[1, 2]"), invalid(Value::Null));
        assert_eq!(refused(r#"{"v":1,"id":7,"method":"shelf.get","params":{},"more":true}"#), invalid(json!(7)));
        assert_eq!(refused(r#"{"v":1,"id":7,"method":"shelf.get","params":"none"}"#), invalid(json!(7)));
        assert_eq!(refused(r#"{"v":1,"id":7,"method":7,"params":{}}"#), invalid(json!(7)));
        assert_eq!(refused(r#"{"v":1,"id":1.5,"method":"shelf.get","params":{}}"#), invalid(Value::Null));
        assert_eq!(refused(r#"{"v":1,"id":9007199254740993,"method":"shelf.get","params":{}}"#), invalid(Value::Null));
        assert_eq!(refused(r#"{"v":1,"id":[7],"method":"shelf.get","params":{}}"#), invalid(Value::Null));
        assert_eq!(
            refused(&format!(r#"{{"v":1,"id":"{}","method":"shelf.get","params":{{}}}}"#, "i".repeat(65))),
            invalid(Value::Null)
        );
        assert_eq!(
            refused(r#"{"v":2,"id":7,"method":"shelf.get","params":{}}"#),
            (json!(7), "unsupported_version".to_owned())
        );
        let padded = format!(r#"{{"v":1,"id":7,"method":"shelf.get","params":{{}}}}{}"#, " ".repeat(64 * 1024));
        assert_eq!(refused(&padded), (Value::Null, "too_large".to_owned()));
        // The greeting says which contract the service speaks when it is asked for another.
        let other =
            raw(&connection, r#"{"v":1,"id":"h","method":"service.hello","params":{"client":"joint","contract":2}}"#);
        assert_eq!((&other["id"], &other["error"]["code"]), (&json!("h"), &json!("unsupported_version")));
        assert_eq!(other["error"]["detail"]["speaks"], json!([1]));
        // An id the contract allows comes back as it was sent: a string, the largest integer, null.
        for sent in [json!("a string of an id"), json!(9007199254740992u64), json!(-9007199254740992i64), Value::Null] {
            let answer =
                raw(&connection, &json!({"v": 1, "id": sent, "method": "shelf.get", "params": {}}).to_string());
            assert_eq!((&answer["id"], &answer["ok"]), (&sent, &json!(true)), "{answer}");
        }

        // None of it changed anything, and the service is still the one that was asked.
        let article = client.article(&held).await.expect("article.get");
        assert_eq!((article.rev, article.result.state.seen), (filled, false));
        assert_eq!(service.stop().await, Some(0));
    });
}

/// Every event as the service sent it, for what the client's reading of one does not keep.
fn sent(connection: &gio::DBusConnection) -> (gio::SignalSubscription, Rc<RefCell<Vec<Value>>>) {
    let events = Rc::new(RefCell::new(Vec::new()));
    let heard = events.clone();
    let subscription = connection.subscribe_to_signal(
        Some(NAME),
        Some(INTERFACE),
        Some("Changed"),
        Some(OBJECT),
        None,
        gio::DBusSignalFlags::NONE,
        move |signal| {
            let (_, event) = signal.parameters.get::<(u64, String)>().expect("an event of a number and a text");
            heard.borrow_mut().push(serde_json::from_str(&event).expect("an event in JSON"));
        },
    );
    (subscription, events)
}

#[test]
fn saved_articles_expire_after_fourteen_days_and_clear_removes_what_nothing_holds() {
    run(async {
        let bus = Bus::start();
        let connection = bus.connect();
        let mut service = Service::start(&bus);
        service.ready(&connection).await;
        let client = bus::on(connection.clone(), Caller::Application, PROFILE).expect("a client");
        let (now, at) = fix_clock(&client).await;

        // Fourteen days are 336 hours. All of these were fetched long before that, but for 9, just
        // past it, and 10, just short of it. 1 to 3 are on the shelf and 4 and 5 wait to be; 6 is
        // kept and links to the explainer 8; nothing links to the explainer 7; 11 is hidden and 12 read.
        let aged = |n: u32, hours: i32| with(article(n, &now), &[("/fetched_at", json!(stamp(&now, hours)))]);
        let explainer = |n: u32| with(aged(n, 400), &[("/kind", json!("primer"))]);
        let held: Vec<Value> = (1..=5).map(|n| aged(n, 400)).collect();
        let link = json!([{"label": "primer", "article_id": "a_test0008", "headline": "Original headline 8"}]);
        let kept = with(
            aged(6, 400),
            &[("/state/kept", json!(true)), ("/state/kept_at", json!(at.as_str())), ("/deeper", link)],
        );
        let hidden = with(aged(11, 400), &[("/state/hidden", json!(true))]);
        let read = with(aged(12, 400), &[("/state/seen", json!(true)), ("/state/read", json!(true))]);
        put(&client, &held).await;
        put(&client, &[explainer(7), explainer(8), kept, aged(9, 337), aged(10, 335), hidden, read]).await;
        let shown = selection_of("s_test000001", "scheduled", &at, &held[0..3], false);
        let waiting = selection_of("s_test000002", "scheduled", &at, &held[3..5], false);
        dev(&client, "dev.put_selection", json!({"document": shown, "as": "shown"})).await;
        let filled = dev(&client, "dev.put_selection", json!({"document": waiting, "as": "pending"})).await;

        let watched: Vec<Id> = [1, 7, 9, 10, 11, 12].iter().map(|n| id(&format!("a_test{n:04}"))).collect();
        let heard = Told::default();
        let _watch = client.watch(watching(&heard, &watched));
        until("the watch to hear the service", || heard.borrow().len() == 1).await;
        heard.take();
        let (_subscription, events) = sent(&connection);
        assert_eq!(client.shelf().await.expect("shelf.get").result.different.saved_unread, 5);

        // What is past its fourteen days goes, unless a selection, Keep or being an explainer holds
        // it. A hidden article and a read one go like any other.
        let swept = client.call::<Value>("dev.sweep", json!({})).await.expect("dev.sweep");
        assert_eq!((swept.rev, &swept.result), (filled + 1, &json!({"expired": 3})));
        let again = client.call::<Value>("dev.sweep", json!({})).await.expect("dev.sweep");
        assert_eq!((again.rev, &again.result), (filled + 1, &json!({"expired": 0})));
        let gone = "article:a_test0009 article:a_test0011 article:a_test0012";
        assert_eq!(heard_to(&heard, filled + 1).await, [format!("changed at {}: shelf library {gone}", filled + 1)]);
        for gone in ["a_test0009", "a_test0011", "a_test0012"] {
            assert_eq!(client.article(&id(gone)).await.expect_err(gone).code, Code::NotFound, "{gone}");
        }
        let all = client.library(View::All, None, 100, None).await.expect("library.list").result;
        assert_eq!(
            listed(&all),
            [
                "a_test0001",
                "a_test0002",
                "a_test0003",
                "a_test0004",
                "a_test0005",
                "a_test0006",
                "a_test0010",
                "a_test0007",
                "a_test0008"
            ]
        );
        assert_eq!(client.shelf().await.expect("shelf.get").result.different.saved_unread, 4);

        // What the user said of an article outlives it: fetched again, the one is hidden still and
        // the other read.
        for n in [11, 12] {
            dev(&client, "dev.put_article", json!({"document": article(n, &now), "as": "fetched"})).await;
        }
        let state = client.article(&id("a_test0011")).await.expect("article.get").result.state;
        assert_eq!((state.hidden, state.seen, state.read), (true, false, false));
        let state = client.article(&id("a_test0012")).await.expect("article.get").result.state;
        assert_eq!((state.hidden, state.seen, state.read), (false, true, true));
        heard_to(&heard, filled + 3).await;

        // Clear removes every saved article that nothing holds, however new, and an explainer too
        // unless an article that stays links to it.
        let cleared = client.clear().await.expect("data.clear");
        assert_eq!((cleared.rev, &cleared.result), (filled + 4, &Cleared { removed: 4, remaining: 7 }));
        let again = client.clear().await.expect("data.clear");
        assert_eq!((again.rev, &again.result), (filled + 4, &Cleared { removed: 0, remaining: 7 }));
        let gone = "article:a_test0007 article:a_test0010 article:a_test0011 article:a_test0012";
        assert_eq!(heard_to(&heard, filled + 4).await, [format!("changed at {}: shelf library {gone}", filled + 4)]);
        let held = ["a_test0001", "a_test0002", "a_test0003", "a_test0004", "a_test0005", "a_test0006", "a_test0008"];
        let all = client.library(View::All, None, 100, None).await.expect("library.list").result;
        assert_eq!(listed(&all), held);
        let shelf = client.shelf().await.expect("shelf.get").result;
        assert_eq!(ids(&shelf.selection.as_ref().expect("a selection").rows), held[..3]);
        assert_eq!(shelf.pending.as_ref().map(|pending| pending.selection_id.as_str()), Some("s_test000002"));
        assert_eq!(shelf.different.saved_unread, 2);

        // Fifteen go at once. An event holds sixteen topics, so this one leaves an article out, and
        // the client reads an event that full as naming every article: one that did not change is
        // read again, and none that changed is missed.
        let loose: Vec<Value> = (13..=27).map(|n| article(n, &now)).collect();
        let more = put(&client, &loose).await;
        heard_to(&heard, more).await;
        events.take();
        let cleared = client.clear().await.expect("data.clear");
        assert_eq!((cleared.rev, &cleared.result), (more + 1, &Cleared { removed: 15, remaining: 7 }));
        let every: String = watched.iter().map(|article| format!(" article:{}", article.as_str())).collect();
        assert_eq!(heard_to(&heard, more + 1).await, [format!("changed at {}: shelf library{every}", more + 1)]);
        until("the event as it was sent", || !events.borrow().is_empty()).await;
        let events = events.take();
        let topics: Vec<&str> =
            events[0]["topics"].as_array().expect("topics").iter().filter_map(Value::as_str).collect();
        assert_eq!((events.len(), topics.len()), (1, 16));
        assert!(topics.contains(&"shelf") && topics.contains(&"library"));
        assert_eq!(topics.iter().filter(|topic| topic.starts_with("article:a_test00")).count(), 14);

        // The service looks for what has expired when it starts, before a client can hear of it: the
        // client hears the service come back, and reads everything again as it does at any start.
        let stale = put(&client, &[aged(30, 400)]).await;
        heard_to(&heard, stale).await;
        assert_eq!(service.stop().await, Some(0));
        let mut service = Service::start(&bus);
        service.ready(&connection).await;
        until("the watch to hear the service again", || heard.borrow().len() == 2).await;
        assert_eq!(client.article(&id("a_test0030")).await.expect_err("expired").code, Code::NotFound);
        let shelf = client.shelf().await.expect("shelf.get");
        assert_eq!(shelf.rev, stale + 1);
        assert_eq!(ids(&shelf.result.selection.as_ref().expect("a selection").rows), held[..3]);
        assert_eq!(shelf.result.pending.as_ref().map(|pending| pending.selection_id.as_str()), Some("s_test000002"));
        let all = client.library(View::All, None, 100, None).await.expect("library.list").result;
        assert_eq!(listed(&all), held);
        assert_eq!(heard.take(), ["down", "up"]);
        assert_eq!(service.stop().await, Some(0));
    });
}

/// The names in a directory, in order.
fn entries(directory: &Path) -> Vec<String> {
    let mut names: Vec<String> = fs::read_dir(directory)
        .unwrap_or_else(|error| panic!("{}: {error}", directory.display()))
        .map(|entry| entry.expect("an entry").file_name().into_string().expect("a name in Unicode"))
        .collect();
    names.sort();
    names
}

/// The parts of an export, unpacked into a directory of their own under `into`.
fn unpacked(export: &str, into: &Path) -> PathBuf {
    let parts = into.join(Path::new(export).file_stem().expect("a file name"));
    let done = Command::new("python3").args(["-m", "zipfile", "-e", export]).arg(&parts).status().expect("python3");
    assert!(done.success(), "{export} is not a zip file");
    parts
}

fn part(parts: &Path, name: &str) -> Value {
    let text = fs::read_to_string(parts.join(name)).unwrap_or_else(|error| panic!("{name}: {error}"));
    serde_json::from_str(&text).unwrap_or_else(|error| panic!("{name}: {error}"))
}

/// A part read as the document the client knows. Not by way of `Value`, which sorts the keys of an
/// object and so loses the order the service wrote them in.
fn document<T: serde::de::DeserializeOwned>(parts: &Path, name: &str) -> T {
    let text = fs::read_to_string(parts.join(name)).unwrap_or_else(|error| panic!("{name}: {error}"));
    serde_json::from_str(&text).unwrap_or_else(|error| panic!("{name}: {error}"))
}

/// A part that holds one JSON object on each line.
fn lines(parts: &Path, name: &str) -> Vec<Value> {
    let text = fs::read_to_string(parts.join(name)).unwrap_or_else(|error| panic!("{name}: {error}"));
    text.lines().map(|line| serde_json::from_str(line).unwrap_or_else(|error| panic!("{name}: {error}"))).collect()
}

/// The local calendar date at this moment, which is the day the service counts model calls by.
fn local_day(moment: &glib::DateTime) -> Day {
    let date = moment.to_local().expect("the local time").format("%Y-%m-%d").expect("a date").to_string();
    Day::parse(&date).expect("a contract day")
}

#[test]
fn an_export_is_one_new_file_and_each_reset_removes_what_it_names() {
    run(async {
        let bus = Bus::start();
        let connection = bus.connect();
        let mut service = Service::start(&bus);
        service.ready(&connection).await;
        let client = bus::on(connection.clone(), Caller::Application, PROFILE).expect("a client");
        let fresh = client.settings().await.expect("settings.get").result;
        let (now, at) = fix_clock(&client).await;

        // A store with something of each kind an export holds: 1 to 3 on the shelf, 4 kept, 5
        // hidden, 6 read to the end, a note, changed settings and one counted model call.
        let kept = with(article(4, &now), &[("/state/kept", json!(true)), ("/state/kept_at", json!(at.as_str()))]);
        let hidden = with(article(5, &now), &[("/state/hidden", json!(true))]);
        let stored = [article(1, &now), article(2, &now), article(3, &now), kept, hidden, article(6, &now)];
        put(&client, &stored).await;
        let shown = selection_of("s_test000001", "scheduled", &at, &stored[0..3], false);
        dev(&client, "dev.put_selection", json!({"document": shown, "as": "shown"})).await;
        let (one, four, five, six) = (id("a_test0001"), id("a_test0004"), id("a_test0005"), id("a_test0006"));
        let note = client.feedback(&one, Chip::MoreTopic).await.expect("feedback.add").result.feedback_id;
        client.opened(&one).await.expect("article.reading");
        client.reached_end(&six).await.expect("article.reading");
        let changes = [
            Change::Topic("Tide tables".to_owned(), Weight::More),
            Change::Stretch(!fresh.level.stretch),
            Change::ShelfEdge(Edge::Left),
        ];
        let changed = client.set(&changes).await.expect("settings.set").result;
        let counted = json!({"provider": "claude", "input_bytes": 120});
        let filled = client.call::<Value>("dev.count_call", counted).await.expect("dev.count_call").rev;

        let heard = Told::default();
        let _watch = client.watch(watching(&heard, &[one.clone(), four.clone(), six.clone()]));
        until("the watch to hear the service", || heard.borrow().len() == 1).await;
        heard.take();

        // An export is one new private file, named for the moment, in the directory asked for. It
        // changes nothing, and a second one leaves the first as it was.
        let exports = bus.scratch.0.join("exports");
        let parts = bus.scratch.0.join("parts");
        fs::create_dir(&exports).expect("a directory for exports");
        fs::create_dir(&parts).expect("a directory for their parts");
        let place = fs::canonicalize(&exports).expect("the directory");
        let name = format!("sill-export-{}", at.as_str().replace(['-', ':'], ""));
        let named =
            |tail: &str| place.join(format!("{name}{tail}.zip")).to_str().expect("a path in Unicode").to_owned();
        let first = client.export(&exports).await.expect("data.export");
        assert_eq!((first.rev, first.result.path.as_str()), (filled, named("").as_str()));
        let wrote = fs::read(first.result.path.as_str()).expect("the export");
        let mode = fs::metadata(first.result.path.as_str()).expect("the export").permissions().mode();
        assert_eq!(mode & 0o7777, 0o600);
        let second = client.export(&exports).await.expect("data.export");
        assert_eq!((second.rev, second.result.path.as_str()), (filled, named("-2").as_str()));
        assert_eq!(fs::read(first.result.path.as_str()).expect("the first export"), wrote);
        assert_eq!(entries(&exports), [format!("{name}-2.zip"), format!("{name}.zip")]);

        // What it holds, read back through the types the client reads the service's answers with.
        let held = unpacked(first.result.path.as_str(), &parts);
        assert_eq!(
            entries(&held),
            [
                "calls.jsonl",
                "feedback.jsonl",
                "hidden.jsonl",
                "kept",
                "manifest.json",
                "reading.jsonl",
                "settings.json"
            ]
        );
        assert_eq!(entries(&held.join("kept")), ["a_test0004.json"]);
        let manifest = part(&held, "manifest.json");
        assert_eq!((&manifest["contract"], &manifest["exported_at"]), (&json!(1), &json!(at.as_str())));
        let records = json!({"feedback": 1, "hidden": 1, "reading": 2, "call_days": 1, "kept": 1});
        assert_eq!(manifest["records"], records);
        assert_eq!(manifest["kept"], json!([{"article_id": "a_test0004", "kept_at": at.as_str()}]));
        let settings: Settings = document(&held, "settings.json");
        assert_eq!(settings, changed);
        let article: Article = document(&held, "kept/a_test0004.json");
        assert_eq!(article, client.article(&four).await.expect("article.get").result);
        assert_eq!(article.ai.as_ref().map(|ai| ai.written_by.model.as_str()), Some("sonnet"));
        let feedback = lines(&held, "feedback.jsonl");
        assert_eq!((feedback.len(), &feedback[0]["id"]), (1, &json!(note.as_str())));
        let hidden = lines(&held, "hidden.jsonl");
        assert_eq!((hidden.len(), &hidden[0]["article_id"]), (1, &json!("a_test0005")));
        let seen = json!({"article_id": "a_test0001", "topic": "Test topic", "subject": "Test subject",
                          "seen_at": at.as_str(), "read_at": null});
        let read = json!({"article_id": "a_test0006", "topic": "Test topic", "subject": "Test subject",
                          "seen_at": at.as_str(), "read_at": at.as_str()});
        assert_eq!(lines(&held, "reading.jsonl"), [seen.clone(), read]);
        let today = local_day(&now);
        let calls =
            json!({"day": today.as_str(), "calls": 1, "by_provider": {"claude": 1, "codex": 0}, "input_bytes": 120});
        assert_eq!(lines(&held, "calls.jsonl"), std::slice::from_ref(&calls));

        // A directory that cannot take an export is refused, for an export and for a reset alike,
        // and a reset that is not confirmed as the contract says is refused. None changes anything.
        let file = exports.join("a-file");
        fs::write(&file, "not a directory").expect("a file");
        let inside = bus.data().join("inside");
        fs::create_dir(&inside).expect("a directory inside the service's data");
        let refused =
            [PathBuf::from("exports"), exports.join("none"), file, bus.data(), inside, PathBuf::from("/proc/1/fd")];
        for directory in &refused {
            let what = directory.display().to_string();
            assert_eq!(client.export(directory).await.expect_err(&what).code, Code::InvalidParams, "{what}");
            assert_eq!(client.reset_everything(directory).await.expect_err(&what).code, Code::InvalidParams, "{what}");
        }
        let there = place.to_str().expect("a path in Unicode");
        for params in [
            json!({"scope": "learning", "confirm": "everything"}),
            json!({"scope": "everything", "confirm": "learning", "directory": there}),
            json!({"scope": "learning", "confirm": "learning", "directory": there}),
            json!({"scope": "everything", "confirm": "everything"}),
            json!({"scope": "all", "confirm": "all", "directory": there}),
            json!({"scope": "learning"}),
            json!({"confirm": "learning"}),
        ] {
            let refused = client.call::<Value>("data.reset", params.clone()).await.expect_err("not a reset");
            assert_eq!(refused.code, Code::InvalidParams, "{params}");
        }
        assert_eq!(entries(&exports), ["a-file".to_owned(), format!("{name}-2.zip"), format!("{name}.zip")]);
        assert_eq!(client.shelf().await.expect("shelf.get").rev, filled);
        assert_eq!(client.settings().await.expect("settings.get").result, changed);

        // Reset learning: the notes and the read-to-the-end records go, and interests and levels
        // are the first ones again. What was seen, kept or hidden stays, and so does every other
        // setting and the day's count of calls.
        let learned = client.reset_learning().await.expect("data.reset");
        assert_eq!(learned.rev, filled + 1);
        assert_eq!(client.reset_learning().await.expect("data.reset").rev, filled + 1);
        assert_eq!(
            heard_to(&heard, filled + 1).await,
            [format!("changed at {}: shelf settings library article:a_test0006", filled + 1)]
        );
        assert_eq!(client.undo(&note).await.expect_err("the note went").code, Code::NotFound);
        let state = client.article(&six).await.expect("article.get").result.state;
        assert_eq!((state.seen, state.read), (true, false));
        assert!(client.article(&one).await.expect("article.get").result.state.seen);
        assert!(client.article(&four).await.expect("article.get").result.state.kept);
        assert!(client.article(&five).await.expect("article.get").result.state.hidden);
        let settings = client.settings().await.expect("settings.get").result;
        assert_eq!((&settings.interests, &settings.level), (&fresh.interests, &fresh.level));
        assert_eq!((settings.general.shelf_edge, &settings.updates), (Edge::Left, &fresh.updates));
        assert_eq!(client.shelf().await.expect("shelf.get").result.status.calls.used, 1);

        // Reset everything: the export first, of what there was, and then nothing is left but the
        // revision, which goes on from where it was.
        let emptied = client.reset_everything(&exports).await.expect("data.reset");
        assert_eq!((emptied.rev, emptied.result.path.as_str()), (filled + 2, named("-3").as_str()));
        assert_eq!(
            heard_to(&heard, filled + 2).await,
            [format!(
                "changed at {}: shelf status settings library article:a_test0001 article:a_test0004 article:a_test0006",
                filled + 2
            )]
        );
        let last = unpacked(emptied.result.path.as_str(), &parts);
        let records = json!({"feedback": 0, "hidden": 1, "reading": 2, "call_days": 1, "kept": 1});
        assert_eq!(part(&last, "manifest.json")["records"], records);
        let settings: Settings = document(&last, "settings.json");
        assert_eq!(settings.general.shelf_edge, Edge::Left);
        assert_eq!(lines(&last, "reading.jsonl")[0], seen);
        assert_eq!(lines(&last, "calls.jsonl"), [calls]);
        assert_eq!(entries(&last.join("kept")), ["a_test0004.json"]);
        let mode = fs::metadata(emptied.result.path.as_str()).expect("the export").permissions().mode();
        assert_eq!(mode & 0o7777, 0o600);

        for restarted in [false, true] {
            if restarted {
                assert_eq!(service.stop().await, Some(0));
                service = Service::start(&bus);
                service.ready(&connection).await;
            }
            let shelf = client.shelf().await.expect("shelf.get");
            assert_eq!((shelf.rev, shelf.result.status.state), (filled + 2, State::FirstLaunch), "{restarted}");
            assert!(shelf.result.selection.is_none() && shelf.result.pending.is_none());
            assert_eq!(shelf.result.first_launch.as_ref().map(|first| first.interests.len()), Some(5));
            assert_eq!(shelf.result.status.calls.used, 0);
            assert_eq!(client.settings().await.expect("settings.get").result, fresh);
            for view in [View::All, View::Kept] {
                let library = client.library(view, None, 100, None).await.expect("library.list").result;
                assert_eq!((library.count, library.rows.len()), (0, 0));
            }
            assert_eq!(client.article(&four).await.expect_err("removed").code, Code::NotFound);
            assert_eq!(client.undo(&note).await.expect_err("removed").code, Code::NotFound);
        }
        let exported = ["a-file".to_owned(), format!("{name}-2.zip"), format!("{name}-3.zip"), format!("{name}.zip")];
        assert_eq!(entries(&exports), exported);
        assert_eq!(fs::read(first.result.path.as_str()).expect("the first export"), wrote);
        assert_eq!(service.stop().await, Some(0));
    });
}

#[test]
fn model_calls_are_counted_for_the_local_day_and_refused_at_the_limit() {
    run(async {
        let bus = Bus::start();
        let connection = bus.connect();
        let mut service = Service::start(&bus);
        service.ready(&connection).await;
        let client = bus::on(connection.clone(), Caller::Application, PROFILE).expect("a client");
        let (now, at) = fix_clock(&client).await;
        let stored: Vec<Value> = (1..=3).map(|n| article(n, &now)).collect();
        put(&client, &stored).await;
        let shown = selection_of("s_test000001", "scheduled", &at, &stored, false);
        dev(&client, "dev.put_selection", json!({"document": shown, "as": "shown"})).await;
        let limited = client.set(&[Change::CallLimit(2)]).await.expect("settings.set").rev;
        let count = |params: Value| client.call::<Value>("dev.count_call", params);
        let today = local_day(&now);

        let heard = Told::default();
        let _watch = client.watch(listener(&heard));
        until("the watch to hear the service", || heard.borrow().len() == 1).await;
        heard.take();
        let status = client.shelf().await.expect("shelf.get").result.status;
        assert_eq!((status.state, &status.calls.day), (State::UpToDate, &today));
        assert_eq!((status.calls.used, status.calls.limit), (0, 2));

        // Each attempt is counted before it is made, and at the limit none is.
        let first = count(json!({"provider": "claude", "input_bytes": 2048})).await.expect("dev.count_call");
        let second = count(json!({"provider": "codex"})).await.expect("dev.count_call");
        assert_eq!((first.rev, &first.result), (limited + 1, &json!({"used": 1})));
        assert_eq!((second.rev, &second.result), (limited + 2, &json!({"used": 2})));
        assert_eq!(count(json!({"provider": "claude"})).await.expect_err("the limit").code, Code::LimitReached);
        for params in [json!({}), json!({"provider": "gemini"}), json!({"provider": "claude", "input_bytes": -1})] {
            assert_eq!(count(params.clone()).await.expect_err("not a call").code, Code::InvalidParams, "{params}");
        }
        let shelf = client.shelf().await.expect("shelf.get");
        let calls = &shelf.result.status.calls;
        assert_eq!((shelf.rev, shelf.result.status.state), (limited + 2, State::ProcessingLimit));
        assert_eq!((calls.used, calls.limit, &calls.by_provider), (2, 2, &ByProvider { claude: 1, codex: 1 }));
        assert_eq!(
            heard_to(&heard, limited + 2).await,
            [format!("changed at {}: status", limited + 1), format!("changed at {}: status", limited + 2)]
        );

        // A higher limit holds from the next attempt on.
        assert_eq!(client.set(&[Change::CallLimit(3)]).await.expect("settings.set").rev, limited + 3);
        assert_eq!(client.shelf().await.expect("shelf.get").result.status.state, State::UpToDate);
        let third = count(json!({"provider": "claude"})).await.expect("dev.count_call");
        assert_eq!((third.rev, &third.result), (limited + 4, &json!({"used": 3})));
        assert_eq!(
            heard_to(&heard, limited + 4).await,
            [format!("changed at {}: status settings", limited + 3), format!("changed at {}: status", limited + 4)]
        );

        // The count is stored: a service started again knows it. Its clock is the real one again,
        // so it is set back to the moment the test began.
        assert_eq!(service.stop().await, Some(0));
        let mut service = Service::start(&bus);
        service.ready(&connection).await;
        dev(&client, "dev.set_clock", json!({"now": at.as_str()})).await;
        let shelf = client.shelf().await.expect("shelf.get");
        let calls = &shelf.result.status.calls;
        assert_eq!((shelf.rev, shelf.result.status.state), (limited + 4, State::ProcessingLimit));
        assert_eq!((calls.used, calls.limit, &calls.by_provider), (3, 3, &ByProvider { claude: 2, codex: 1 }));
        assert_eq!(calls.day, today);

        // The count is of a local day. Two days on it starts at nothing, and the day that was
        // counted keeps its count.
        let later = now.add_hours(48).expect("a time");
        dev(&client, "dev.set_clock", json!({"now": stamp(&now, -48)})).await;
        let status = client.shelf().await.expect("shelf.get").result.status;
        assert_eq!((status.state, &status.calls.day), (State::UpToDate, &local_day(&later)));
        assert_eq!((status.calls.used, &status.calls.by_provider), (0, &ByProvider { claude: 0, codex: 0 }));
        let next = count(json!({"provider": "codex"})).await.expect("dev.count_call");
        assert_eq!((next.rev, &next.result), (limited + 5, &json!({"used": 1})));
        dev(&client, "dev.set_clock", json!({"now": at.as_str()})).await;
        let status = client.shelf().await.expect("shelf.get").result.status;
        assert_eq!((status.state, status.calls.used, &status.calls.day), (State::ProcessingLimit, 3, &today));
        assert_eq!(service.stop().await, Some(0));
    });
}

#[test]
fn a_killed_service_loses_nothing_it_answered_and_the_application_starts_the_next_one() {
    run(async {
        let bus = Bus::start();
        let connection = bus.connect();
        let mut service = Service::start(&bus);
        service.ready(&connection).await;

        let application = bus::on(connection.clone(), Caller::Application, PROFILE).expect("a client");
        let shelf = bus::on(connection.clone(), Caller::Shelf, PROFILE).expect("a client");
        let (now, _) = fix_clock(&application).await;
        let one = id("a_test0001");
        put(&application, &[article(1, &now)]).await;
        let kept = application.keep(&one, true).await.expect("article.set");
        let moved = application.set(&[Change::ShelfEdge(Edge::Left)]).await.expect("settings.set");
        assert_eq!(moved.rev, kept.rev + 1);
        let heard = Told::default();
        let _watch = shelf.watch(listener(&heard));
        until("the watch to hear the service", || heard.borrow().len() == 1).await;

        // The service stops answering and is killed with a call waiting on it. The caller is told the
        // call was lost, which is no answer of the service's.
        let waiting = bus::on(connection.clone(), Caller::Shelf, PROFILE).expect("a client");
        waiting.shelf().await.expect("shelf.get");
        service.freeze();
        let lost = glib::MainContext::ref_thread_default()
            .spawn_local(async move { waiting.shelf().await.map(|shelf| shelf.rev) });
        glib::timeout_future(Duration::from_millis(200)).await;
        assert!(owned(&connection), "a service that is held still keeps its name");
        service.kill();
        assert_eq!(lost.await.expect("the call").expect_err("no answer").code, Code::Transport);
        until("the watch to hear the service go", || heard.borrow().len() == 2).await;
        assert!(!owned(&connection));

        // A shelf does not start the next one.
        assert_eq!(shelf.shelf().await.expect_err("no service").code, Code::Transport);
        assert!(!owned(&connection), "a shelf's call started the service");

        // The application's next call does, and nothing the first one answered is lost.
        let article = application.article(&one).await.expect("the service, started again by the bus");
        assert_eq!((article.rev, article.result.state.kept), (moved.rev, true));
        let settings = application.settings().await.expect("settings.get");
        assert_eq!((settings.rev, settings.result.general.shelf_edge), (moved.rev, Edge::Left));
        until("the watch to hear the next service", || heard.borrow().len() == 3).await;
        assert_eq!(*heard.borrow(), ["up", "down", "up"]);
        assert_eq!(shelf.shelf().await.expect("shelf.get").rev, moved.rev);
        // It goes on from the revision the first one reached.
        assert_eq!(application.keep(&one, false).await.expect("article.set").rev, moved.rev + 1);

        // The bus started it, so it ends when the bus does. A bus that goes
        // says nothing about names on its way: the watch still hears the
        // service go, and a call finds no one.
        let process: u32 = daemon(&connection, "GetConnectionUnixProcessID", Some(NAME));
        drop(bus);
        until("the service to end with its bus", || !Path::new(&format!("/proc/{process}")).exists()).await;
        until("the watch to hear the bus go", || heard.borrow().last().is_some_and(|last| last == "down")).await;
        assert_eq!(heard.borrow().iter().filter(|told| *told == "down").count(), 2, "{:?}", heard.borrow());
        assert_eq!(shelf.shelf().await.expect_err("no bus").code, Code::Transport);
        assert_eq!(application.shelf().await.expect_err("no bus").code, Code::Transport);
        // A watch begun on a bus that is gone hears that there is no service, once.
        let late: Told = Rc::default();
        let _late = shelf.watch(listener(&late));
        until("the late watch to hear there is no service", || !late.borrow().is_empty()).await;
        glib::timeout_future(Duration::from_millis(50)).await;
        assert_eq!(*late.borrow(), ["down"]);
    });
}

#[test]
fn the_fullest_shelf_the_contract_allows_is_answered_and_read() {
    run(async {
        let bus = Bus::start();
        let connection = bus.connect();
        let mut service = Service::start(&bus);
        service.ready(&connection).await;
        let client = bus::on(connection.clone(), Caller::Application, PROFILE).expect("a client");
        let (now, at) = fix_clock(&client).await;

        // Eight articles with every string a row carries at the length its schema allows, in a
        // script of four bytes a character.
        let lengths = [
            ("/topic", 40),
            ("/subject", 60),
            ("/neighbour_of", 40),
            ("/source/name", 80),
            ("/headline_original", 300),
            ("/opening_lines", 600),
            ("/ai/headline_rewritten", 200),
            ("/ai/summary", 1200),
            ("/why/text", 160),
        ];
        let long = |places: usize| json!("\u{20000}".repeat(places));
        let full: Vec<(&str, Value)> = lengths.iter().map(|(pointer, places)| (*pointer, long(*places))).collect();
        let stored: Vec<Value> = (1..=8).map(|n| with(article(n, &now), &full)).collect();
        put(&client, &stored).await;
        // The request that names the selection is bounded too, so its rows are short ones: a
        // row takes everything but its why-line from the stored article.
        let brief: Vec<Value> = (1..=8).map(|n| with(article(n, &now), &[("/why/text", long(160))])).collect();
        let waiting = selection_of("s_test000001", "scheduled", &at, &brief, true);
        assert!(
            waiting.to_string().len() < 65_536
                && selection_of("s", "scheduled", &at, &stored, true).to_string().len() > 65_536
        );
        dev(&client, "dev.put_selection", json!({"document": waiting, "as": "pending"})).await;
        let selection = id("s_test000001");

        // Each of the three answers that carry it is over the bound a shelf had before and inside the one it has.
        let inside = |text: &str| text.len() > 65_536 && text.len() <= 131_072;
        let committed = client.commit(&selection, false).await.expect("shelf.commit, over 64 kB");
        let shelf = client.shelf().await.expect("shelf.get, over 64 kB");
        assert_eq!((shelf.rev, &shelf.result), (committed.rev, &committed.result));
        let got = answered(&connection, r#"{"v":1,"id":1,"method":"shelf.get","params":{}}"#);
        assert!(inside(&got), "shelf.get answered {} bytes", got.len());
        let shown = shelf.result.selection.expect("a selection");
        let one = client.selection(&selection).await.expect("selection.get, over 64 kB");
        assert_eq!(one.result, shown);
        let got = answered(&connection, r#"{"v":1,"id":1,"method":"selection.get","params":{"id":"s_test000001"}}"#);
        assert!(inside(&got), "selection.get answered {} bytes", got.len());

        // Nothing was cut on the way.
        assert_eq!(shown.rows.len(), 8);
        for (row, document) in shown.rows.iter().zip(&stored) {
            let places = |text: &str| text.chars().count();
            assert_eq!(row.article_id.as_str(), document["id"]);
            assert_eq!(
                [
                    places(&row.topic),
                    places(&row.subject),
                    places(row.neighbour_of.as_deref().unwrap_or_default()),
                    places(&row.source.name),
                    places(&row.headline_original),
                    places(row.opening_lines.as_deref().unwrap_or_default()),
                    places(row.headline_rewritten.as_deref().unwrap_or_default()),
                    places(row.summary.as_deref().unwrap_or_default()),
                    places(&row.why.text),
                ],
                lengths.map(|(_, places)| places),
                "{}",
                row.article_id.as_str()
            );
        }
        assert_eq!(service.stop().await, Some(0));
    });
}

#[test]
fn a_watch_begun_while_the_bus_is_slow_to_answer_hears_the_service_once_it_does() {
    run(async {
        let bus = Bus::start();
        let connection = bus.connect();
        let mut service = Service::start(&bus);
        service.ready(&connection).await;
        let application = bus::on(connection.clone(), Caller::Application, PROFILE).expect("a client");
        let shelf = bus::on(connection.clone(), Caller::Shelf, PROFILE).expect("a client");

        // The bus is held still for longer than a call waits for its answer. A call is given up in
        // its own time. The watch has asked who owns the name and says nothing meanwhile: "no
        // service" would be wrong, and nothing would correct it while the owner stays.
        bus.hold();
        let heard = Told::default();
        let _watch = shelf.watch(listener(&heard));
        let dropped = Told::default();
        drop(shelf.watch(listener(&dropped)));
        let waiting = bus::on(connection.clone(), Caller::Shelf, PROFILE).expect("a client");
        let began = Instant::now();
        let lost = glib::MainContext::ref_thread_default()
            .spawn_local(async move { waiting.shelf().await.map(|shelf| shelf.rev) });
        assert_eq!(lost.await.expect("the call").expect_err("no answer in time").code, Code::Transport);
        assert!(began.elapsed() >= Duration::from_secs(5), "the call was given up after {:?}", began.elapsed());
        glib::timeout_future(Duration::from_millis(500)).await;
        assert!(heard.borrow().is_empty(), "{:?}", heard.borrow());

        // The bus goes on, and the watch hears the service and then what it announces.
        bus.release();
        until("the watch to hear the service", || !heard.borrow().is_empty()).await;
        let moved = application.set(&[Change::ShelfEdge(Edge::Left)]).await.expect("settings.set");
        until("the change to be announced", || heard.borrow().len() >= 2).await;
        assert_eq!(*heard.borrow(), ["up".to_owned(), format!("changed at {}: settings", moved.rev)]);
        assert_eq!(shelf.shelf().await.expect("shelf.get").rev, moved.rev);
        // A watch that was dropped before the bus answered it hears nothing.
        assert!(dropped.borrow().is_empty(), "{:?}", dropped.borrow());
        assert_eq!(service.stop().await, Some(0));
    });
}
