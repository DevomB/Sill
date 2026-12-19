//! The pinned shelf window. It shows the service's shelf document and the
//! contract's methods; all service, update and filesystem work sits behind
//! asynchronous client calls, never on the GTK main thread.
use std::cell::RefCell;
use std::rc::Rc;

use gtk::gio;
use gtk::glib;
use gtk::prelude::*;
use serde_json::json;
use sill_client::bus::{self, Caller, Session};
use sill_client::client::{Client, Event, Transport};
use sill_client::doc::{self, Shelf, State};
use sill_client::{Code, Failure};

use crate::{ipc, log};

const MAX_ROWS: usize = 8;
const CSS: &str = r#"
.sill-shelf { background-color: #00000000; color: #ede8dd; }
.sill-plate { background-color: #1a1d23f5; border: 1px solid #2f343d; border-radius: 14px; padding: 12px; color: #ede8dd; }
.sill-header { margin-bottom: 10px; }
.sill-wordmark { font-weight: 700; font-size: 15px; color: #ede8dd; }
.sill-meta { font-size: 12px; color: #a7a9ae; }
.sill-pulse { min-width: 6px; min-height: 6px; border-radius: 3px; background-color: #c99a4a; }
.sill-button { background-image: none; background-color: #252a33; color: #ede8dd; border: 1px solid #3a414d; border-radius: 7px; padding: 5px 9px; font-size: 12px; box-shadow: none; }
.sill-button:hover { background-color: #2f3641; }
.sill-button:disabled { color: #777b84; background-color: #20242b; border-color: #2f343d; }
.sill-link { background: none; background-image: none; border: none; box-shadow: none; padding: 0; color: #a7c7ff; font-size: 12px; }
.sill-row { margin-bottom: 6px; border-radius: 9px; background-color: #20242b; border: 1px solid #2b3039; }
.sill-row-head { background: none; background-image: none; border: none; box-shadow: none; padding: 8px; color: #ede8dd; }
.sill-row-head:hover { background-color: #272c35; }
.sill-dot { min-width: 6px; min-height: 6px; border-radius: 3px; background-color: #b18cff; }
.sill-headline { font-size: 14px; color: #ede8dd; }
.sill-headline-bare { font-family: serif; }
.sill-source-headline { font-family: serif; font-size: 14px; color: #ede8dd; }
.sill-why { font-size: 12px; color: #a7a9ae; }
.sill-tag { font-size: 10px; color: #b8bcc4; background-color: #2c323c; border-radius: 4px; padding: 1px 5px; }
.sill-disc { font-size: 11px; padding: 4px 7px; }
.sill-summary { background-color: #181b21; border-radius: 8px; padding: 9px; margin: 0 4px 6px 4px; }
.sill-ai { font-size: 11px; color: #c99a4a; font-weight: 600; }
.sill-original { font-family: serif; font-size: 13px; color: #bfc3ca; }
.sill-footer { margin-top: 8px; padding-top: 8px; border-top: 1px solid #2f343d; font-size: 12px; color: #c0c3c9; }
.sill-status { font-size: 12px; color: #c0c3c9; }
.sill-hint { font-size: 11px; color: #8d929c; }
.sill-first-lead { font-size: 14px; color: #ede8dd; }
"#;

pub type ShelfClient = Rc<Client<Session>>;
type Watch = <Session as Transport>::Watch;

#[derive(Clone)]
struct RowWidgets {
    root: gtk::Box,
    head: gtk::Button,
    dot: gtk::Box,
    meta_line: gtk::Box,
    meta_label: gtk::Label,
    tags_box: gtk::Box,
    headline: gtk::Label,
    disc: gtk::Button,
    summary: gtk::Box,
}

impl RowWidgets {
    fn new() -> Self {
        let root = gtk::Box::builder()
            .orientation(gtk::Orientation::Vertical)
            .css_classes(["sill-row"])
            .build();
        let top = gtk::Box::builder()
            .orientation(gtk::Orientation::Horizontal)
            .spacing(4)
            .build();
        let content = gtk::Box::builder()
            .orientation(gtk::Orientation::Vertical)
            .spacing(4)
            .build();
        let meta_line = gtk::Box::builder()
            .orientation(gtk::Orientation::Horizontal)
            .spacing(6)
            .build();
        let dot = gtk::Box::builder()
            .css_classes(["sill-dot"])
            .valign(gtk::Align::Center)
            .visible(false)
            .build();
        dot.set_size_request(6, 6);
        let meta_label = gtk::Label::builder()
            .xalign(0.0)
            .hexpand(true)
            .ellipsize(gtk::pango::EllipsizeMode::End)
            .css_classes(["sill-meta"])
            .build();
        let tags_box = gtk::Box::builder()
            .orientation(gtk::Orientation::Horizontal)
            .spacing(4)
            .build();
        meta_line.append(&dot);
        meta_line.append(&meta_label);
        meta_line.append(&tags_box);
        let headline = gtk::Label::builder()
            .xalign(0.0)
            .wrap(true)
            .wrap_mode(gtk::pango::WrapMode::WordChar)
            .css_classes(["sill-headline"])
            .build();
        content.append(&meta_line);
        content.append(&headline);
        let head = gtk::Button::builder()
            .css_classes(["sill-row-head"])
            .hexpand(true)
            .child(&content)
            .build();
        let disc = gtk::Button::builder()
            .label("▸")
            .css_classes(["sill-button", "sill-disc"])
            .valign(gtk::Align::Start)
            .tooltip_text("Quick summary")
            .build();
        top.append(&head);
        top.append(&disc);
        let summary = gtk::Box::builder()
            .orientation(gtk::Orientation::Vertical)
            .spacing(8)
            .css_classes(["sill-summary"])
            .visible(false)
            .build();
        root.append(&top);
        root.append(&summary);
        RowWidgets {
            root,
            head,
            dot,
            meta_line,
            meta_label,
            tags_box,
            headline,
            disc,
            summary,
        }
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum StateAction {
    None,
    TryNow,
    SignInHelp,
    ChangeLimit,
}

pub struct Ui {
    window: gtk::ApplicationWindow,
    plate: gtk::Box,
    header_meta: gtk::Label,
    header_dot: gtk::Box,
    rows_box: gtk::Box,
    summary_box: gtk::Box,
    first_box: gtk::Box,
    first_lead: gtk::Label,
    first_interests: gtk::Label,
    first_login: gtk::Switch,
    scroller: gtk::ScrolledWindow,
    footer_status: gtk::Label,
    footer_actions: gtk::Box,
    state_action_button: gtk::Button,
    different_button: gtk::Button,
    show_it_button: gtk::Button,
    footer_hint: gtk::Label,
    rows: Vec<RowWidgets>,
    profile: String,
    app: gtk::Application,
    client: Option<ShelfClient>,
    watch: Option<Watch>,
    shelf: Option<Shelf>,
    connected: bool,
    shown: bool,
    load_epoch: u64,
    open: Option<usize>,
    feedback_menu: Option<(usize, bool)>,
    feedback_done: Option<(usize, doc::Id, String)>,
    pointer_inside: bool,
    extension_focused: bool,
    seen_marked: Option<String>,
    held: Option<doc::Id>,
    pending_inflight: bool,
    attempted_pending: Option<String>,
    refresh_inflight: bool,
    first_login_state: bool,
    state_action: StateAction,
}

impl Ui {
    fn in_use(&self) -> bool {
        self.pointer_inside || self.open.is_some() || self.extension_focused
    }
}

pub fn build(app: &gtk::Application, profile: String) -> Rc<RefCell<Ui>> {
    let provider = gtk::CssProvider::new();
    provider.load_from_string(CSS);
    if let Some(display) = gtk::gdk::Display::default() {
        gtk::style_context_add_provider_for_display(
            &display,
            &provider,
            gtk::STYLE_PROVIDER_PRIORITY_APPLICATION,
        );
    }

    let window = gtk::ApplicationWindow::builder()
        .application(app)
        .title("Sill shelf")
        .decorated(false)
        .resizable(false)
        .default_width(1)
        .default_height(1)
        .css_classes(["sill-shelf"])
        .build();

    let plate = gtk::Box::builder()
        .orientation(gtk::Orientation::Vertical)
        .width_request(380)
        .css_classes(["sill-plate"])
        .build();
    let root = gtk::Box::builder()
        .orientation(gtk::Orientation::Vertical)
        .margin_top(0)
        .margin_bottom(0)
        .margin_start(0)
        .margin_end(0)
        .css_classes(["sill-plate"])
        .build();
    // Plate owns the padding; keep the outer window clear for the shadowless
    // border and let the plate itself be the visual surface.
    root.append(&plate);
    window.set_child(Some(&root));
    // The plate sits inside a transparent margin box supplied by the shell's
    // 24px placement, not by GTK window shadows.
    plate.set_margin_top(0);
    // The window is mapped empty and transparent so the extension can find
    // it and pin it to the desktop layer. Its content is shown only on the
    // extension's Show call, after the extension has verified the bus-name
    // owner's PID and answered.
    plate.set_visible(false);
    window.set_opacity(0.0);

    let header = gtk::Box::builder()
        .orientation(gtk::Orientation::Horizontal)
        .spacing(6)
        .css_classes(["sill-header"])
        .build();
    let wordmark = gtk::Label::builder()
        .label("Sill")
        .css_classes(["sill-wordmark"])
        .valign(gtk::Align::Center)
        .build();
    let header_dot = gtk::Box::builder()
        .css_classes(["sill-pulse"])
        .valign(gtk::Align::Center)
        .visible(false)
        .build();
    header_dot.set_size_request(6, 6);
    let header_meta = gtk::Label::builder()
        .label("")
        .hexpand(true)
        .xalign(0.0)
        .ellipsize(gtk::pango::EllipsizeMode::End)
        .css_classes(["sill-meta"])
        .valign(gtk::Align::Center)
        .build();
    let library_button = gtk::Button::builder()
        .label("Library")
        .css_classes(["sill-link"])
        .valign(gtk::Align::Center)
        .build();
    let settings_button = gtk::Button::builder()
        .label("⚙")
        .css_classes(["sill-link"])
        .valign(gtk::Align::Center)
        .tooltip_text("Settings")
        .build();
    header.append(&wordmark);
    header.append(&header_dot);
    header.append(&header_meta);
    header.append(&library_button);
    header.append(&settings_button);
    plate.append(&header);

    let rows_box = gtk::Box::builder()
        .orientation(gtk::Orientation::Vertical)
        .build();
    let scroller = gtk::ScrolledWindow::builder()
        .hscrollbar_policy(gtk::PolicyType::Never)
        .vscrollbar_policy(gtk::PolicyType::Automatic)
        .propagate_natural_height(true)
        .max_content_height(720)
        .child(&rows_box)
        .build();
    plate.append(&scroller);

    let first_box = gtk::Box::builder()
        .orientation(gtk::Orientation::Vertical)
        .spacing(10)
        .visible(false)
        .build();
    let first_lead = gtk::Label::builder()
        .xalign(0.0)
        .wrap(true)
        .wrap_mode(gtk::pango::WrapMode::WordChar)
        .label("Sill keeps a few articles here, behind your windows.")
        .css_classes(["sill-first-lead"])
        .build();
    let first_interests = gtk::Label::builder()
        .xalign(0.0)
        .wrap(true)
        .wrap_mode(gtk::pango::WrapMode::WordChar)
        .css_classes(["sill-why"])
        .build();
    let change_interests = gtk::Button::builder()
        .label("Change interests")
        .css_classes(["sill-link"])
        .halign(gtk::Align::Start)
        .build();
    let interests_row = gtk::Box::builder()
        .orientation(gtk::Orientation::Horizontal)
        .spacing(8)
        .build();
    interests_row.append(&first_interests);
    interests_row.append(&change_interests);
    let login_row = gtk::Box::builder()
        .orientation(gtk::Orientation::Horizontal)
        .spacing(8)
        .build();
    let login_label = gtk::Label::builder()
        .label("Start Sill when I log in")
        .hexpand(true)
        .xalign(0.0)
        .css_classes(["sill-meta"])
        .build();
    let first_login = gtk::Switch::builder().valign(gtk::Align::Center).build();
    login_row.append(&login_label);
    login_row.append(&first_login);
    first_box.append(&first_lead);
    first_box.append(&interests_row);
    first_box.append(&login_row);
    plate.append(&first_box);

    let summary_box = gtk::Box::builder()
        .orientation(gtk::Orientation::Vertical)
        .build();
    plate.append(&summary_box);

    let footer_status = gtk::Label::builder()
        .xalign(0.0)
        .wrap(true)
        .wrap_mode(gtk::pango::WrapMode::WordChar)
        .css_classes(["sill-status"])
        .build();
    let footer_actions = gtk::Box::builder()
        .orientation(gtk::Orientation::Horizontal)
        .spacing(6)
        .margin_top(6)
        .build();
    let state_action_button = gtk::Button::builder()
        .label("Try now")
        .css_classes(["sill-button"])
        .visible(false)
        .build();
    let different_button = gtk::Button::builder()
        .label("Different selection")
        .css_classes(["sill-button"])
        .build();
    let show_it_button = gtk::Button::builder()
        .label("Show it")
        .css_classes(["sill-button"])
        .visible(false)
        .build();
    let footer_hint = gtk::Label::builder()
        .xalign(0.0)
        .hexpand(true)
        .wrap(true)
        .wrap_mode(gtk::pango::WrapMode::WordChar)
        .css_classes(["sill-hint"])
        .build();
    footer_actions.append(&state_action_button);
    footer_actions.append(&different_button);
    footer_actions.append(&show_it_button);
    footer_actions.append(&footer_hint);
    let footer_box = gtk::Box::builder()
        .orientation(gtk::Orientation::Vertical)
        .css_classes(["sill-footer"])
        .build();
    footer_box.append(&footer_status);
    footer_box.append(&footer_actions);
    plate.append(&footer_box);

    let rows = (0..MAX_ROWS).map(|_| RowWidgets::new()).collect::<Vec<_>>();
    for row in &rows {
        row.root.set_visible(false);
        rows_box.append(&row.root);
    }

    let ui = Rc::new(RefCell::new(Ui {
        window: window.clone(),
        plate,
        header_meta,
        header_dot,
        rows_box,
        summary_box,
        first_box,
        first_lead,
        first_interests,
        first_login: first_login.clone(),
        scroller,
        footer_status,
        footer_actions,
        state_action_button: state_action_button.clone(),
        different_button: different_button.clone(),
        show_it_button: show_it_button.clone(),
        footer_hint,
        rows: rows.clone(),
        profile,
        app: app.clone(),
        client: None,
        watch: None,
        shelf: None,
        connected: false,
        shown: false,
        load_epoch: 0,
        open: None,
        feedback_menu: None,
        feedback_done: None,
        pointer_inside: false,
        extension_focused: false,
        seen_marked: None,
        held: None,
        pending_inflight: false,
        attempted_pending: None,
        refresh_inflight: false,
        first_login_state: false,
        state_action: StateAction::None,
    }));

    wire_header(&ui, &library_button, &settings_button);
    wire_footer(&ui);
    wire_rows(&ui);
    wire_window(&ui);
    wire_first_launch(&ui, &change_interests);
    window.present();
    let app_quit = app.clone();
    let weak = Rc::downgrade(&ui);
    glib::timeout_add_local_once(std::time::Duration::from_secs(5), move || {
        let shown = weak
            .upgrade()
            .and_then(|state| state.try_borrow().ok().map(|state| state.shown))
            .unwrap_or(true);
        if !shown {
            log::event("no-extension", json!({}));
            app_quit.quit();
        }
    });
    ui
}

fn wire_header(ui: &Rc<RefCell<Ui>>, library: &gtk::Button, settings: &gtk::Button) {
    let library_clone = Rc::clone(ui);
    library.connect_clicked(move |_| {
        log::event("library-asked", json!({}));
        let _ = library_clone; // The full Library window is a later slice.
    });
    let settings_clone = Rc::clone(ui);
    settings.connect_clicked(move |_| {
        log::event("settings-asked", json!({"screen": "advanced"}));
        let _ = settings_clone;
    });
}

fn wire_footer(ui: &Rc<RefCell<Ui>>) {
    let rc = Rc::clone(ui);
    ui.borrow().state_action_button.connect_clicked(move |_| {
        let action = rc.borrow().state_action;
        match action {
            StateAction::TryNow => try_now(&rc),
            StateAction::SignInHelp => log::event("settings-asked", json!({"screen": "advanced"})),
            StateAction::ChangeLimit => log::event("settings-asked", json!({"screen": "advanced"})),
            StateAction::None => {}
        }
    });
    let rc = Rc::clone(ui);
    ui.borrow().different_button.connect_clicked(move |_| refresh(&rc));
    let rc = Rc::clone(ui);
    ui.borrow().show_it_button.connect_clicked(move |_| show_pending(&rc));
}

fn wire_first_launch(ui: &Rc<RefCell<Ui>>, change: &gtk::Button) {
    let rc = Rc::clone(ui);
    change.connect_clicked(move |_| {
        log::event("settings-asked", json!({"screen": "interests"}));
        let _ = &rc;
    });
    let rc = Rc::clone(ui);
    ui.borrow().first_login.connect_active_notify(move |switch| {
        let Ok(ui) = rc.try_borrow() else { return };
        let active = switch.is_active();
        if active == ui.first_login_state {
            return;
        }
        drop(ui);
        // Update the remembered value only after reading it; this handler also
        // runs during rendering, where the borrow above is refused.
        if let Ok(mut ui) = rc.try_borrow_mut() {
            ui.first_login_state = active;
        }
        let client = rc.borrow().client.clone();
        if let Some(client) = client {
            glib::spawn_future_local(async move {
                match client.set(&[doc::Change::StartAtLogin(active)]).await {
                    Ok(_) => log::event("first-launch-start-at-login", json!({"on": active})),
                    Err(failure) => log_failure("first-launch-start-at-login", &failure),
                }
            });
        }
    });
}

fn wire_rows(ui: &Rc<RefCell<Ui>>) {
    for index in 0..MAX_ROWS {
        let head = {
            let borrowed = ui.borrow();
            borrowed.rows[index].head.clone()
        };
        let rc = Rc::clone(ui);
        head.connect_clicked(move |_| on_read(&rc, index));
        let disc = {
            let borrowed = ui.borrow();
            borrowed.rows[index].disc.clone()
        };
        let rc = Rc::clone(ui);
        disc.connect_clicked(move |_| on_toggle(&rc, index));
    }
}

fn wire_window(ui: &Rc<RefCell<Ui>>) {
    let rc = Rc::clone(ui);
    let motion = gtk::EventControllerMotion::new();
    motion.connect_enter(move |_, _, _| {
        let Ok(mut ui) = rc.try_borrow_mut() else { return };
        ui.pointer_inside = true;
        drop(ui);
        mark_seen(&rc, "pointer");
    });
    let rc_leave = Rc::clone(ui);
    motion.connect_leave(move |_| {
        let Ok(mut ui) = rc_leave.try_borrow_mut() else { return };
        ui.pointer_inside = false;
        drop(ui);
        check_pending(&rc_leave);
    });
    ui.borrow().window.add_controller(motion);

    let rc = Rc::clone(ui);
    let keys = gtk::EventControllerKey::new();
    keys.set_propagation_phase(gtk::PropagationPhase::Capture);
    keys.connect_key_pressed(move |_, key, _code, _mods| {
        let unicode = key.to_unicode();
        let name = key.name().map(|n| n.to_string()).unwrap_or_default();
        log::event("key", json!({"key": name}));
        let lower = unicode.map(|c| c.to_ascii_lowercase());
        match name.as_str() {
            "Up" => {
                move_row_focus(&rc, -1);
                glib::Propagation::Stop
            }
            "Down" => {
                move_row_focus(&rc, 1);
                glib::Propagation::Stop
            }
            "Right" => {
                with_focused_row(&rc, |ui, index| {
                    ui.open = Some(index);
                    ui.feedback_menu = None;
                });
                render(&rc);
                glib::Propagation::Stop
            }
            "Left" => {
                with_focused_row(&rc, |ui, _| {
                    ui.open = None;
                    ui.feedback_menu = None;
                });
                render(&rc);
                check_pending(&rc);
                glib::Propagation::Stop
            }
            "Return" | "KP_Enter" => {
                let mut index = None;
                with_focused_row(&rc, |_, focused| index = Some(focused));
                if let Some(index) = index {
                    on_read(&rc, index);
                    glib::Propagation::Stop
                } else {
                    glib::Propagation::Proceed
                }
            }
            "Escape" => {
                with_focused_row(&rc, |ui, _| {
                    ui.open = None;
                    ui.feedback_menu = None;
                });
                render(&rc);
                check_pending(&rc);
                glib::Propagation::Stop
            }
            _ => match lower {
                Some('j') => {
                    move_row_focus(&rc, 1);
                    glib::Propagation::Stop
                }
                Some('k') => {
                    move_row_focus(&rc, -1);
                    glib::Propagation::Stop
                }
                Some('b') => {
                    with_focused_row(&rc, |_, index| keep_row(&rc, index));
                    glib::Propagation::Stop
                }
                Some('x') => {
                    with_focused_row(&rc, |_, index| hide_row(&rc, index));
                    glib::Propagation::Stop
                }
                Some('r') => {
                    refresh(&rc);
                    glib::Propagation::Stop
                }
                Some('l') => {
                    log::event("library-asked", json!({}));
                    glib::Propagation::Stop
                }
                Some('/') => {
                    log::event("search-asked", json!({}));
                    glib::Propagation::Stop
                }
                Some('+') | Some('=') => {
                    open_feedback(&rc, true);
                    glib::Propagation::Stop
                }
                Some('-') | Some('_') => {
                    open_feedback(&rc, false);
                    glib::Propagation::Stop
                }
                _ => glib::Propagation::Proceed,
            },
        }
    });
    ui.borrow().window.add_controller(keys);
}

fn with_focused_row(ui: &Rc<RefCell<Ui>>, action: impl FnOnce(&mut Ui, usize)) {
    let index = {
        let Ok(ui) = ui.try_borrow() else { return };
        let visible_count = visible_row_count(&ui);
        let mut found = None;
        for i in 0..visible_count {
            let row = &ui.rows[i];
            if row.head.has_focus() || row.disc.has_focus() || row.summary.has_focus() {
                found = Some(i);
                break;
            }
        }
        found.unwrap_or(0)
    };
    let Ok(mut ui) = ui.try_borrow_mut() else { return };
    action(&mut ui, index);
}

fn visible_row_count(ui: &Ui) -> usize {
    ui.shelf
        .as_ref()
        .and_then(|shelf| shelf.selection.as_ref())
        .map(|selection| selection.rows.len().min(MAX_ROWS))
        .unwrap_or(0)
}

fn move_row_focus(ui: &Rc<RefCell<Ui>>, step: i32) {
    let (count, current) = {
        let Ok(ui) = ui.try_borrow() else { return };
        let count = visible_row_count(&ui);
        if count == 0 {
            return;
        }
        let mut current = 0usize;
        for i in 0..count {
            if ui.rows[i].head.has_focus()
                || ui.rows[i].disc.has_focus()
                || ui.rows[i].summary.has_focus()
            {
                current = i;
                break;
            }
        }
        (count, current)
    };
    let next = ((current as i32 + step).rem_euclid(count as i32)) as usize;
    let head = {
        let Ok(ui) = ui.try_borrow() else { return };
        ui.rows[next].head.clone()
    };
    head.grab_focus();
}

fn on_read(ui: &Rc<RefCell<Ui>>, index: usize) {
    let article = {
        let Ok(ui) = ui.try_borrow() else { return };
        let Some(row) = ui
            .shelf
            .as_ref()
            .and_then(|shelf| shelf.selection.as_ref())
            .and_then(|selection| selection.rows.get(index))
        else {
            return;
        };
        row.article_id.clone()
    };
    log::event(
        "row-clicked",
        json!({"row": index, "article": article.as_str()}),
    );
    // The reader window is a later slice; this records the shelf handoff.
    log::event("reader-asked", json!({"article": article.as_str()}));
}

fn on_toggle(ui: &Rc<RefCell<Ui>>, index: usize) {
    {
        let Ok(mut ui) = ui.try_borrow_mut() else { return };
        if ui.open == Some(index) {
            ui.open = None;
            ui.feedback_menu = None;
        } else {
            ui.open = Some(index);
            ui.feedback_menu = None;
        }
    }
    render(ui);
    check_pending(ui);
}

fn open_feedback(ui: &Rc<RefCell<Ui>>, more: bool) {
    with_focused_row(ui, |state, index| {
        state.open = Some(index);
        state.feedback_menu = Some((index, more));
    });
    render(ui);
}

fn keep_row(ui: &Rc<RefCell<Ui>>, index: usize) {
    let (client, article, kept) = {
        let Ok(ui) = ui.try_borrow() else { return };
        let Some(client) = ui.client.clone() else { return };
        let Some(row) = ui
            .shelf
            .as_ref()
            .and_then(|shelf| shelf.selection.as_ref())
            .and_then(|selection| selection.rows.get(index))
        else {
            return;
        };
        (client, row.article_id.clone(), row.state.kept)
    };
    log::event("keep-asked", json!({"article": article.as_str(), "kept": !kept}));
    let rc = Rc::clone(ui);
    glib::spawn_future_local(async move {
        match client.keep(&article, !kept).await {
            Ok(reply) => {
                log::event(
                    "keep-result",
                    json!({"article": article.as_str(), "kept": !kept, "rev": reply.rev}),
                );
                load(&rc);
            }
            Err(failure) => log_failure("keep-result", &failure),
        }
    });
}

fn hide_row(ui: &Rc<RefCell<Ui>>, index: usize) {
    let (client, article) = {
        let Ok(ui) = ui.try_borrow() else { return };
        let Some(client) = ui.client.clone() else { return };
        let Some(row) = ui
            .shelf
            .as_ref()
            .and_then(|shelf| shelf.selection.as_ref())
            .and_then(|selection| selection.rows.get(index))
        else {
            return;
        };
        (client, row.article_id.clone())
    };
    log::event("hide-asked", json!({"article": article.as_str()}));
    let rc = Rc::clone(ui);
    glib::spawn_future_local(async move {
        match client.hide(&article, true).await {
            Ok(reply) => {
                log::event(
                    "hide-result",
                    json!({"article": article.as_str(), "rev": reply.rev}),
                );
                load(&rc);
            }
            Err(failure) => log_failure("hide-result", &failure),
        }
    });
}

fn refresh(ui: &Rc<RefCell<Ui>>) {
    let client = {
        let Ok(mut ui) = ui.try_borrow_mut() else { return };
        if ui.refresh_inflight {
            return;
        }
        let Some(client) = ui.client.clone() else { return };
        if let Some(shelf) = ui.shelf.as_ref() {
            if shelf.first_launch.is_some() || !shelf.different.enabled {
                log::event("different-disabled", json!({"hint": format!("{:?}", shelf.different.hint)}));
                return;
            }
        }
        ui.refresh_inflight = true;
        client
    };
    log::event("different-asked", json!({}));
    let rc = Rc::clone(ui);
    glib::spawn_future_local(async move {
        match client.different().await {
            Ok(reply) => {
                log::event("different-result", json!({"rev": reply.rev}));
                {
                    let mut ui = rc.borrow_mut();
                    ui.refresh_inflight = false;
                    ui.shelf = Some(reply.result);
                }
                render(&rc);
                after_load(&rc);
            }
            Err(failure) => {
                {
                    let mut ui = rc.borrow_mut();
                    ui.refresh_inflight = false;
                    if failure.code == Code::Transport {
                        ui.connected = false;
                    }
                }
                log_failure("different-result", &failure);
                render(&rc);
            }
        }
    });
}

fn show_pending(ui: &Rc<RefCell<Ui>>) {
    let (client, pending) = {
        let Ok(ui) = ui.try_borrow() else { return };
        let Some(client) = ui.client.clone() else { return };
        let Some(pending) = ui.shelf.as_ref().and_then(|shelf| shelf.pending.as_ref()) else {
            return;
        };
        (client, pending.selection_id.clone())
    };
    log::event("show-it-asked", json!({"selection": pending.as_str()}));
    commit_pending(ui, client, pending, true);
}

fn check_pending(ui: &Rc<RefCell<Ui>>) {
    let (client, pending) = {
        let Ok(ui) = ui.try_borrow() else { return };
        if ui.in_use() || ui.pending_inflight {
            return;
        }
        let Some(client) = ui.client.clone() else { return };
        let Some(pending) = ui.shelf.as_ref().and_then(|shelf| shelf.pending.as_ref()) else {
            return;
        };
        let id = pending.selection_id.as_str().to_owned();
        if ui.attempted_pending.as_deref() == Some(id.as_str()) {
            return;
        }
        (client, pending.selection_id.clone())
    };
    commit_pending(ui, client, pending, false);
}

fn commit_pending(ui: &Rc<RefCell<Ui>>, client: ShelfClient, selection: doc::Id, asked: bool) {
    let started = {
        let Ok(mut state) = ui.try_borrow_mut() else { return };
        if state.pending_inflight && !asked {
            return;
        }
        state.pending_inflight = true;
        state.attempted_pending = Some(selection.as_str().to_owned());
        state.held = Some(selection.clone());
        true
    };
    if !started {
        return;
    }
    log::event(
        "pending-commit-asked",
        json!({"selection": selection.as_str(), "asked": asked}),
    );
    let rc = Rc::clone(ui);
    glib::spawn_future_local(async move {
        let result = client.commit(&selection, asked).await;
        {
            let mut state = rc.borrow_mut();
            state.pending_inflight = false;
            match result {
                Ok(ref reply) => {
                    state.shelf = Some(reply.result.clone());
                    if reply.result.pending.is_none() {
                        state.held = None;
                        state.attempted_pending = None;
                    }
                }
                Err(ref failure) if failure.code == Code::NotPending => {
                    state.held = None;
                    state.attempted_pending = None;
                }
                Err(_) => {
                    state.held = Some(selection.clone());
                }
            }
        }
        match result {
            Ok(reply) => {
                log::event(
                    "pending-commit-result",
                    json!({
                        "selection": selection.as_str(),
                        "asked": asked,
                        "rev": reply.rev,
                        "pending": reply.result.pending.as_ref().map(|p| p.selection_id.as_str().to_owned()),
                    }),
                );
                render(&rc);
                after_load(&rc);
            }
            Err(failure) if failure.code == Code::NotPending => {
                log_failure("pending-commit-not-pending", &failure);
                load(&rc);
            }
            Err(failure) => {
                log_failure("pending-commit-result", &failure);
                render(&rc);
            }
        }
    });
}

fn after_load(ui: &Rc<RefCell<Ui>>) {
    let (client, pending) = {
        let Ok(mut state) = ui.try_borrow_mut() else { return };
        let Some(pending) = state
            .shelf
            .as_ref()
            .and_then(|shelf| shelf.pending.as_ref())
            .map(|pending| pending.selection_id.clone())
        else {
            state.held = None;
            state.attempted_pending = None;
            return;
        };
        let id = pending.as_str().to_owned();
        let Some(client) = state.client.clone() else { return };
        if state.in_use() || state.pending_inflight {
            state.held = Some(pending);
            return;
        }
        if state.attempted_pending.as_deref() == Some(id.as_str()) {
            state.held = Some(pending);
            return;
        }
        state.held = Some(pending.clone());
        state.attempted_pending = Some(id);
        (client, pending)
    };
    commit_pending(ui, client, pending, false);
}

fn try_now(ui: &Rc<RefCell<Ui>>) {
    let client = {
        let Ok(ui) = ui.try_borrow() else { return };
        let Some(client) = ui.client.clone() else { return };
        client
    };
    log::event("try-now-asked", json!({}));
    glib::spawn_future_local(async move {
        match client
            .call::<doc::Done>("update.request", json!({}))
            .await
        {
            Ok(reply) => log::event("try-now-result", json!({"rev": reply.rev})),
            Err(failure) => log_failure("try-now-result", &failure),
        }
    });
}

fn load(ui: &Rc<RefCell<Ui>>) {
    let (client, epoch) = {
        let Ok(mut state) = ui.try_borrow_mut() else { return };
        let Some(client) = state.client.clone() else { return };
        state.load_epoch += 1;
        (client, state.load_epoch)
    };
    let rc = Rc::clone(ui);
    glib::spawn_future_local(async move {
        let result = client.shelf().await;
        {
            let Ok(state) = rc.try_borrow() else { return };
            if state.load_epoch != epoch {
                return;
            }
        }
        match result {
            Ok(reply) => {
                log::event(
                    "shelf-loaded",
                    json!({
                        "rev": reply.rev,
                        "state": format!("{:?}", reply.result.status.state),
                        "selection": reply.result.selection.as_ref().map(|s| s.id.as_str().to_owned()),
                        "pending": reply.result.pending.as_ref().map(|p| p.selection_id.as_str().to_owned()),
                    }),
                );
                {
                    let mut state = rc.borrow_mut();
                    state.connected = true;
                    state.shelf = Some(reply.result);
                }
                render(&rc);
                after_load(&rc);
                mark_seen(&rc, "selection");
            }
            Err(failure) => {
                log_failure("shelf-load-failed", &failure);
                {
                    let mut state = rc.borrow_mut();
                    state.connected = false;
                }
                render(&rc);
            }
        }
    });
}

fn mark_seen(ui: &Rc<RefCell<Ui>>, source: &'static str) {
    let (client, selection) = {
        let Ok(mut state) = ui.try_borrow_mut() else { return };
        let Some(client) = state.client.clone() else { return };
        let Some(selection) = state
            .shelf
            .as_ref()
            .and_then(|shelf| shelf.selection.as_ref())
            .map(|selection| selection.id.clone())
        else {
            return;
        };
        let id = selection.as_str().to_owned();
        if state.seen_marked.as_deref() == Some(id.as_str()) {
            return;
        }
        state.seen_marked = Some(id);
        (client, selection)
    };
    log::event(
        "mark-seen-asked",
        json!({"selection": selection.as_str(), "source": source}),
    );
    let rc = Rc::clone(ui);
    glib::spawn_future_local(async move {
        match client.mark_seen(&selection).await {
            Ok(reply) => log::event(
                "mark-seen-result",
                json!({"selection": selection.as_str(), "rev": reply.rev}),
            ),
            Err(failure) => {
                let mut state = rc.borrow_mut();
                if state.seen_marked.as_deref() == Some(selection.as_str()) {
                    state.seen_marked = None;
                }
                drop(state);
                log_failure("mark-seen-result", &failure);
            }
        }
    });
}

fn feedback_pick(
    ui: &Rc<RefCell<Ui>>,
    index: usize,
    chip: doc::Chip,
    text: String,
) {
    let (client, article) = {
        let Ok(ui) = ui.try_borrow() else { return };
        let Some(client) = ui.client.clone() else { return };
        let Some(row) = ui
            .shelf
            .as_ref()
            .and_then(|shelf| shelf.selection.as_ref())
            .and_then(|selection| selection.rows.get(index))
        else {
            return;
        };
        (client, row.article_id.clone())
    };
    log::event("feedback-asked", json!({"article": article.as_str(), "chip": text}));
    let rc = Rc::clone(ui);
    glib::spawn_future_local(async move {
        match client.feedback(&article, chip).await {
            Ok(reply) => {
                log::event(
                    "feedback-result",
                    json!({"article": article.as_str(), "feedback": reply.result.feedback_id.as_str()}),
                );
                {
                    let mut state = rc.borrow_mut();
                    state.feedback_done = Some((index, reply.result.feedback_id, text));
                    state.feedback_menu = None;
                    state.open = Some(index);
                }
                render(&rc);
            }
            Err(failure) => log_failure("feedback-result", &failure),
        }
    });
}

fn feedback_undo(ui: &Rc<RefCell<Ui>>, feedback: doc::Id) {
    let client = {
        let Ok(ui) = ui.try_borrow() else { return };
        let Some(client) = ui.client.clone() else { return };
        client
    };
    let rc = Rc::clone(ui);
    glib::spawn_future_local(async move {
        match client.undo(&feedback).await {
            Ok(reply) => {
                log::event("feedback-undo-result", json!({"rev": reply.rev}));
                {
                    let mut state = rc.borrow_mut();
                    state.feedback_done = None;
                }
                render(&rc);
            }
            Err(failure) => log_failure("feedback-undo-result", &failure),
        }
    });
}

pub fn connect_service(ui: &Rc<RefCell<Ui>>) {
    let rc = Rc::clone(ui);
    glib::spawn_future_local(async move {
        let connection = match gio::bus_get_future(gio::BusType::Session).await {
            Ok(connection) => connection,
            Err(error) => {
                log::event("bus-failed", json!({"error": error.to_string()}));
                return;
            }
        };
        let profile = {
            let Ok(state) = rc.try_borrow() else { return };
            state.profile.clone()
        };
        let client = match bus::on(connection.clone(), Caller::Shelf, &profile) {
            Ok(client) => Rc::new(client),
            Err(failure) => {
                log_failure("client-failed", &failure);
                return;
            }
        };
        let watch = {
            let rc_watch = Rc::clone(&rc);
            client.watch(move |event| on_service_event(&rc_watch, event))
        };
        let app = {
            let Ok(state) = rc.try_borrow() else { return };
            state.app.clone()
        };
        let rc_command = Rc::clone(&rc);
        let command_handler: Rc<dyn Fn(ipc::Command)> = Rc::new(move |command| match command {
            ipc::Command::Show => {
                let Ok(mut state) = rc_command.try_borrow_mut() else { return };
                if !state.shown {
                    state.shown = true;
                    state.plate.set_visible(true);
                    state.window.set_default_size(380, -1);
                    state.window.set_opacity(1.0);
                    state.window.queue_resize();
                    log::event("presented", json!({}));
                }
            }
            ipc::Command::Looked => {
                if let Ok(mut state) = rc_command.try_borrow_mut() {
                    state.extension_focused = true;
                }
                log::event("looked", json!({"source": "extension"}));
                mark_seen(&rc_command, "extension");
            }
            ipc::Command::FocusLost => {
                if let Ok(mut state) = rc_command.try_borrow_mut() {
                    state.extension_focused = false;
                }
                log::event("focus-lost", json!({}));
                check_pending(&rc_command);
            }
            ipc::Command::Quit => {
                log::event("quit-asked", json!({}));
                app.quit();
            }
        });
        let registration = match ipc::register(&connection, command_handler) {
            Ok(registration) => registration,
            Err(error) => {
                log::event("interface-failed", json!({"error": error.to_string()}));
                return;
            }
        };
        let Some(bus_name) = ipc::shelf_bus_name(&profile) else {
            log::event("bad-profile", json!({"profile": profile}));
            return;
        };
        let _ = registration;
        let _owner = gio::bus_own_name_on_connection(
            &connection,
            &bus_name,
            gio::BusNameOwnerFlags::NONE,
            move |_connection, name| {
                log::event("name-acquired", json!({"name": name}));
                // Keep the owner id alive for the process lifetime by leaking
                // it into a thread-local guard; the app owns the name until exit.
            },
            move |_connection, name| {
                log::event("name-lost", json!({"name": name}));
            },
        );
        // Pin the owner id on the main context via a static-free Box leaked:
        // GTK's application process exits with the bus name; no explicit
        // unown is needed on shutdown.
        std::mem::forget(_owner);
        {
            let Ok(mut state) = rc.try_borrow_mut() else { return };
            state.client = Some(Rc::clone(&client));
            state.watch = Some(watch);
        }
        load(&rc);
    });
}

fn on_service_event(ui: &Rc<RefCell<Ui>>, event: Event) {
    match event {
        Event::Up => {
            log::event("service-up", json!({}));
            load(ui);
        }
        Event::Down => {
            log::event("service-down", json!({}));
            if let Ok(mut state) = ui.try_borrow_mut() {
                state.connected = false;
            }
            render(ui);
        }
        Event::Changed(change) => {
            log::event("service-changed", json!({"changed": format!("{change:?}")}));
            load(ui);
        }
    }
}

fn header_line(status: &doc::Status) -> (String, bool) {
    let hhmm = |time: Option<&doc::Time>| {
        time.and_then(|t| t.as_str().get(11..16))
            .map(|v| v.to_owned())
    };
    match status.state {
        State::FirstLaunch | State::FirstLaunchOffline => {
            ("First update".to_owned(), false)
        }
        State::UpToDate => (
            hhmm(status.updated_at.as_ref())
                .map(|t| format!("Updated {t}"))
                .unwrap_or_else(|| "Updated".to_owned()),
            false,
        ),
        State::Preparing | State::NewSelectionReady => {
            if status.updating {
                ("Updating".to_owned(), true)
            } else {
                ("Updated".to_owned(), false)
            }
        }
        State::NoNewArticles => ("Checked".to_owned(), false),
        State::Offline => ("Offline".to_owned(), false),
        State::ProcessingLimit => ("Updated".to_owned(), false),
        State::UpdateFailed => (
            hhmm(status.updated_at.as_ref())
                .map(|t| format!("Updated {t}"))
                .unwrap_or_else(|| "Updated".to_owned()),
            false,
        ),
        State::SummariesOff => (
            hhmm(status.updated_at.as_ref())
                .map(|t| format!("Updated {t}"))
                .unwrap_or_else(|| "Updated".to_owned()),
            false,
        ),
    }
}

fn footer_line(state: &State, shelf: &Shelf) -> (String, StateAction) {
    let status = &shelf.status;
    match state {
        State::FirstLaunch => (
            "Preparing your first selection. Nothing else is needed from you.".to_owned(),
            StateAction::None,
        ),
        State::FirstLaunchOffline => (
            "No connection yet. Sill needs one for its first selection and will start when you connect.".to_owned(),
            StateAction::TryNow,
        ),
        State::UpToDate => (
            status
                .next_update_at
                .as_ref()
                .and_then(|t| t.as_str().get(11..16))
                .map(|t| format!("Next update around {t}."))
                .unwrap_or_else(|| "Next update soon.".to_owned()),
            StateAction::None,
        ),
        State::NewSelectionReady => ("A new selection is ready.".to_owned(), StateAction::None),
        State::NoNewArticles => (
            status
                .checked_at
                .as_ref()
                .and_then(|t| t.as_str().get(11..16))
                .map(|t| format!("Nothing new since {t}. Still showing the earlier selection."))
                .unwrap_or_else(|| "Nothing new since the last check. Still showing the earlier selection.".to_owned()),
            StateAction::None,
        ),
        State::Offline => (
            "Offline. Saved articles still open. Updates resume when you reconnect.".to_owned(),
            StateAction::None,
        ),
        State::ProcessingLimit => (
            format!(
                "Today's update limit is reached ({} of {}). Saved articles still open. Updates resume tomorrow.",
                status.calls.used, status.calls.limit
            ),
            StateAction::ChangeLimit,
        ),
        State::UpdateFailed => (
            status
                .next_update_at
                .as_ref()
                .and_then(|t| t.as_str().get(11..16))
                .map(|t| format!("The update did not finish. Sill will try again around {t}."))
                .unwrap_or_else(|| "The update did not finish. Sill will try again soon.".to_owned()),
            StateAction::TryNow,
        ),
        State::Preparing => (
            "All articles open now."
                .to_owned(),
            StateAction::None,
        ),
        State::SummariesOff => {
            let model_problem = status
                .models
                .iter()
                .any(|model| model.state != doc::ModelState::Ready);
            let text = if model_problem {
                "Summaries are off. Original articles still open.".to_owned()
            } else {
                "Summaries are off. Original articles still open.".to_owned()
            };
            (text, StateAction::SignInHelp)
        }
    }
}

fn different_hint(shelf: &Shelf) -> String {
    if !shelf.different.enabled {
        return match shelf.different.hint {
            doc::Hint::WaitForPreparing => "Available once these are prepared.".to_owned(),
            doc::Hint::Offline | doc::Hint::LimitReached => {
                "No saved unread articles left.".to_owned()
            }
            _ => "Available once these are prepared.".to_owned(),
        };
    }
    match shelf.different.hint {
        doc::Hint::SavedUnread => format!(
            "{}, saved, unread.",
            shelf.different.saved_unread
        ),
        doc::Hint::PreparesNew => "Prepares new articles.".to_owned(),
        doc::Hint::Offline | doc::Hint::LimitReached => {
            "No saved unread articles left.".to_owned()
        }
        doc::Hint::WaitForPreparing => "Available once these are prepared.".to_owned(),
        doc::Hint::None => String::new(),
    }
}

fn clear_box(container: &gtk::Box) {
    while let Some(child) = container.first_child() {
        container.remove(&child);
    }
}

fn render(ui: &Rc<RefCell<Ui>>) {
    let Ok(mut state) = ui.try_borrow_mut() else { return };
    let (first, shelf) = match state.shelf.clone() {
        Some(shelf) => {
            let first = shelf.selection.is_none() && shelf.first_launch.is_some();
            (first, shelf)
        }
        None => {
            state.header_meta.set_text("Offline");
            state.header_dot.set_visible(false);
            state.scroller.set_visible(false);
            state.first_box.set_visible(false);
            state.rows_box.set_visible(false);
            state.footer_status.set_text(if state.client.is_some() {
                "No connection to Sill yet."
            } else {
                "Starting Sill."
            });
            state.state_action_button.set_visible(false);
            state.different_button.set_visible(false);
            state.show_it_button.set_visible(false);
            state.footer_hint.set_text("");
            return;
        }
    };

    let (header_text, pulse) = header_line(&shelf.status);
    state.header_meta.set_text(&header_text);
    state.header_dot.set_visible(pulse);

    let first_launch = first;
    state.first_box.set_visible(first_launch);
    state.scroller.set_visible(!first_launch);
    state.rows_box.set_visible(!first_launch);
    if let Some(launch) = shelf.first_launch.as_ref() {
        state.first_interests.set_text(&format!(
            "Interests: {}",
            launch.interests.join(", ")
        ));
        state.first_login.set_active(launch.start_at_login);
        state.first_login_state = launch.start_at_login;
        state.first_lead.set_text(
            "Sill keeps a few articles here, behind your windows.",
        );
    }

    let rows = shelf
        .selection
        .as_ref()
        .map(|selection| selection.rows.clone())
        .unwrap_or_default();
    let open = state.open;
    let feedback_menu = state.feedback_menu;
    let feedback_done = state.feedback_done.clone();
    let visible_count = if first_launch { 0 } else { rows.len().min(MAX_ROWS) };
    for index in 0..MAX_ROWS {
        let row_widgets = RowWidgetsHandles::from(&state.rows[index]);
        if index >= visible_count {
            row_widgets.root.set_visible(false);
            continue;
        }
        let row = &rows[index];
        row_widgets.root.set_visible(true);
        row_widgets.dot.set_visible(row.state.new);
        row_widgets.meta_label.set_text(&meta_text(row));
        clear_box(&row_widgets.tags_box);
        for tag in tags_for(row) {
            let label = gtk::Label::builder()
                .label(tag)
                .css_classes(["sill-tag"])
                .build();
            row_widgets.tags_box.append(&label);
        }
        let ai = row.prepared == doc::Prepared::Ready
            && row.headline_rewritten.is_some()
            && shelf.status.summaries == doc::Summaries::On;
        if let Some(headline) = ai
            .then(|| row.headline_rewritten.as_deref())
            .flatten()
        {
            row_widgets.headline.set_text(headline);
            row_widgets.headline.remove_css_class("sill-headline-bare");
        } else {
            row_widgets.headline.set_text(&row.headline_original);
            row_widgets.headline.add_css_class("sill-headline-bare");
        }
        let disclosure = if ai {
            "Quick summary"
        } else {
            "Opening lines"
        };
        row_widgets.disc.set_tooltip_text(Some(disclosure));
        row_widgets.disc.set_label(if open == Some(index) { "▾" } else { "▸" });
        let is_open = open == Some(index);
        row_widgets.summary.set_visible(is_open);
        if is_open {
            clear_box(&row_widgets.summary);
            build_summary(
                ui,
                &row_widgets.summary,
                index,
                row,
                &shelf,
                feedback_menu.filter(|(i, _)| *i == index).map(|(_, more)| more),
                feedback_done
                    .as_ref()
                    .filter(|(i, _, _)| *i == index)
                    .map(|(_, id, text)| (id.clone(), text.clone())),
            );
        } else {
            clear_box(&row_widgets.summary);
        }
    }

    let (status_text, action) = footer_line(&shelf.status.state, &shelf);
    let status_text = if shelf.status.state == State::Preparing {
        if let Some(preparing) = shelf.status.preparing.as_ref() {
            format!(
                "Preparing {} of {}.\n{} summaries are still being prepared. All {} articles open now.",
                preparing.ready,
                preparing.total,
                preparing.total.saturating_sub(preparing.ready),
                preparing.total
            )
        } else {
            "Preparing a new selection. This one stays until it is ready.".to_owned()
        }
    } else {
        status_text
    };
    state.footer_status.set_text(&status_text);
    state.state_action = action;
    let action_label = match action {
        StateAction::TryNow => Some("Try now"),
        StateAction::SignInHelp => Some("Sign-in help"),
        StateAction::ChangeLimit => Some("Change limit"),
        StateAction::None => None,
    };
    match action_label {
        Some(label) => {
            state.state_action_button.set_label(label);
            state.state_action_button.set_visible(true);
        }
        None => state.state_action_button.set_visible(false),
    }
    let pending_present = shelf.pending.is_some();
    state
        .show_it_button
        .set_visible(shelf.status.state == State::NewSelectionReady && pending_present);
    if shelf.status.state == State::Preparing || shelf.status.updating {
        state.different_button.set_label("Different selection");
    } else {
        state.different_button.set_label("Different selection");
    }
    state.different_button.set_visible(!first_launch);
    state
        .different_button
        .set_sensitive(shelf.different.enabled);
    state
        .different_button
        .set_tooltip_text(Some(&different_hint(&shelf)));
    let hint = if shelf.different.enabled {
        different_hint(&shelf)
    } else {
        format!("{} {}", different_hint(&shelf), if shelf.different.enabled { "" } else { "" })
            .trim()
            .to_owned()
    };
    // Show the why-hint only when enabled; a disabled button carries its
    // blocked hint in its accessible tooltip, not as a second footer line.
    state.footer_hint.set_text(if shelf.different.enabled {
        &hint
    } else {
        ""
    });
    // Keep the disabled button's label readable and the footer uncluttered.
    if !shelf.different.enabled && !first_launch {
        state.footer_hint.set_text("");
        state.different_button.set_tooltip_text(Some(&hint));
    }
}

fn meta_text(row: &doc::Row) -> String {
    let topic = row.topic.to_uppercase();
    let source = &row.source.name;
    if row.kind == doc::Kind::Primer {
        format!("{topic} · {source}")
    } else {
        let age = row
            .published_at
            .as_ref()
            .and_then(|t| t.as_str().get(5..10))
            .unwrap_or("");
        if age.is_empty() {
            format!("{topic} · {source}")
        } else {
            format!("{topic} · {source} · {age}")
        }
    }
}

fn tags_for(row: &doc::Row) -> Vec<&'static str> {
    let mut tags = Vec::new();
    if row.prepared == doc::Prepared::Waiting {
        tags.push("Preparing");
    }
    if row.kind == doc::Kind::Primer {
        tags.push("Primer");
    }
    if row.access == doc::Access::Partial && row.headline_rewritten.is_none() {
        tags.push("Excerpt only");
    }
    if row.state.kept {
        tags.push("Kept");
    }
    tags
}

struct RowWidgetsHandles {
    root: gtk::Box,
    dot: gtk::Box,
    meta_label: gtk::Label,
    tags_box: gtk::Box,
    headline: gtk::Label,
    disc: gtk::Button,
    summary: gtk::Box,
}

impl From<&RowWidgets> for RowWidgetsHandles {
    fn from(row: &RowWidgets) -> Self {
        RowWidgetsHandles {
            root: row.root.clone(),
            dot: row.dot.clone(),
            meta_label: row.meta_label.clone(),
            tags_box: row.tags_box.clone(),
            headline: row.headline.clone(),
            disc: row.disc.clone(),
            summary: row.summary.clone(),
        }
    }
}

fn build_summary(
    ui: &Rc<RefCell<Ui>>,
    container: &gtk::Box,
    index: usize,
    row: &doc::Row,
    shelf: &Shelf,
    feedback_menu: Option<bool>,
    feedback_done: Option<(doc::Id, String)>,
) {
    let summaries_on = shelf.status.summaries == doc::Summaries::On;
    let ready = row.prepared == doc::Prepared::Ready;
    let ai = summaries_on && ready && row.summary.is_some();

    if ai {
        if let Some(summary) = row.summary.as_deref() {
            let well = gtk::Box::builder()
                .orientation(gtk::Orientation::Vertical)
                .spacing(4)
                .css_classes(["sill-summary-well"])
                .build();
            let tag = gtk::Label::builder()
                .label("AI summary")
                .xalign(0.0)
                .css_classes(["sill-ai"])
                .build();
            let text = gtk::Label::builder()
                .label(summary)
                .xalign(0.0)
                .wrap(true)
                .wrap_mode(gtk::pango::WrapMode::WordChar)
                .build();
            well.append(&tag);
            well.append(&text);
            container.append(&well);
        }
    } else if row.opening_lines.is_some() {
        let label = gtk::Label::builder()
            .label("Opening lines")
            .xalign(0.0)
            .css_classes(["sill-meta"])
            .build();
        container.append(&label);
        let text = gtk::Label::builder()
            .label(row.opening_lines.as_deref().unwrap_or(""))
            .xalign(0.0)
            .wrap(true)
            .wrap_mode(gtk::pango::WrapMode::WordChar)
            .build();
        container.append(&text);
    } else {
        let label = gtk::Label::builder()
            .label("No text could be retrieved for this article.")
            .xalign(0.0)
            .wrap(true)
            .css_classes(["sill-meta"])
            .build();
        container.append(&label);
    }
    if summaries_on && row.prepared == doc::Prepared::Waiting {
        let waiting = gtk::Label::builder()
            .label("The summary is still being prepared.")
            .xalign(0.0)
            .css_classes(["sill-meta"])
            .build();
        container.append(&waiting);
    }

    let why = gtk::Label::builder()
        .label(format!("Why this: {}", row.why.text))
        .xalign(0.0)
        .wrap(true)
        .wrap_mode(gtk::pango::WrapMode::WordChar)
        .css_classes(["sill-why"])
        .build();
    container.append(&why);

    if ai {
        if row.headline_original != row.headline_rewritten.as_deref().unwrap_or("") {
            let original = gtk::Label::builder()
                .label(format!("Original headline: {}", row.headline_original))
                .xalign(0.0)
                .wrap(true)
                .wrap_mode(gtk::pango::WrapMode::WordChar)
                .css_classes(["sill-original"])
                .build();
            container.append(&original);
        }
    }

    let actions = gtk::Box::builder()
        .orientation(gtk::Orientation::Horizontal)
        .spacing(4)
        .build();
    let read = gtk::Button::builder()
        .label("Read")
        .css_classes(["sill-button"])
        .build();
    let rc = Rc::clone(ui);
    read.connect_clicked(move |_| on_read(&rc, index));
    actions.append(&read);
    let more = gtk::Button::builder()
        .label("More")
        .css_classes(["sill-button"])
        .build();
    let rc = Rc::clone(ui);
    more.connect_clicked(move |_| {
        if let Ok(mut state) = rc.try_borrow_mut() {
            state.open = Some(index);
            state.feedback_menu = Some((index, true));
        }
        render(&rc);
    });
    actions.append(&more);
    let less = gtk::Button::builder()
        .label("Less")
        .css_classes(["sill-button"])
        .build();
    let rc = Rc::clone(ui);
    less.connect_clicked(move |_| {
        if let Ok(mut state) = rc.try_borrow_mut() {
            state.open = Some(index);
            state.feedback_menu = Some((index, false));
        }
        render(&rc);
    });
    actions.append(&less);
    let keep = gtk::Button::builder()
        .label(if row.state.kept { "Kept" } else { "Keep" })
        .css_classes(["sill-button"])
        .build();
    let rc = Rc::clone(ui);
    keep.connect_clicked(move |_| keep_row(&rc, index));
    actions.append(&keep);
    let hide = gtk::Button::builder()
        .label("Hide")
        .css_classes(["sill-button"])
        .build();
    let rc = Rc::clone(ui);
    hide.connect_clicked(move |_| hide_row(&rc, index));
    actions.append(&hide);
    container.append(&actions);

    if let Some(more) = feedback_menu {
        let picker = gtk::Box::builder()
            .orientation(gtk::Orientation::Vertical)
            .spacing(4)
            .css_classes(["sill-chooser"])
            .build();
        let choices: Vec<(doc::Chip, String)> = if more {
            vec![
                (doc::Chip::MoreTopic, format!("More about {}", row.topic)),
                (doc::Chip::MoreSubject, format!("More about {}", row.subject)),
                (doc::Chip::MoreSource, format!("More from {}", row.source.name)),
                (doc::Chip::MoreDifficulty, "More like this difficulty".to_owned()),
            ]
        } else {
            vec![
                (doc::Chip::LessTopic, format!("Less about {}", row.topic)),
                (doc::Chip::LessSubject, format!("Less about {}", row.subject)),
                (doc::Chip::LessSource, format!("Less from {}", row.source.name)),
                (doc::Chip::TooBasic, "Too basic".to_owned()),
                (doc::Chip::TooAdvanced, "Too advanced".to_owned()),
            ]
        };
        for (chip, label) in choices {
            let button = gtk::Button::builder()
                .label(&label)
                .css_classes(["sill-link"])
                .halign(gtk::Align::Start)
                .build();
            let rc = Rc::clone(ui);
            let text = label.clone();
            button.connect_clicked(move |_| feedback_pick(&rc, index, chip.clone(), text.clone()));
            picker.append(&button);
        }
        container.append(&picker);
    }

    if let Some((feedback_id, label)) = feedback_done {
        let row_box = gtk::Box::builder()
            .orientation(gtk::Orientation::Horizontal)
            .spacing(6)
            .build();
        let noted = gtk::Label::builder()
            .label(format!("Noted: {label}. Applies from the next update."))
            .xalign(0.0)
            .hexpand(true)
            .wrap(true)
            .wrap_mode(gtk::pango::WrapMode::WordChar)
            .css_classes(["sill-meta"])
            .build();
        let undo = gtk::Button::builder()
            .label("Undo")
            .css_classes(["sill-link"])
            .build();
        let rc = Rc::clone(ui);
        undo.connect_clicked(move |_| feedback_undo(&rc, feedback_id.clone()));
        row_box.append(&noted);
        row_box.append(&undo);
        container.append(&row_box);
    }

    let _ = ai;
}

fn log_failure(event: &str, failure: &Failure) {
    log::event(
        event,
        json!({
            "code": format!("{:?}", failure.code),
            "message": failure.message,
        }),
    );
}
