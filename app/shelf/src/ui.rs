//! The pinned shelf window. It shows the service's shelf document and the
//! contract's methods; all service, update and filesystem work sits behind
//! asynchronous client calls, never on the GTK main thread.
use std::cell::{Cell, RefCell};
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
struct Palette {
    ground: &'static str,
    plate: &'static str,
    raised: &'static str,
    line: &'static str,
    line_strong: &'static str,
    text: &'static str,
    muted: &'static str,
    note: &'static str,
    note_soft: &'static str,
    signal: &'static str,
    on_signal: &'static str,
}

const INK: Palette = Palette {
    ground: "#0d131d",
    plate: "#162230",
    raised: "#203143",
    line: "#2f4358",
    line_strong: "#829ab3",
    text: "#eef3f8",
    muted: "#adb8c6",
    note: "#86dfdb",
    note_soft: "#103a3a",
    signal: "#b9a8e6",
    on_signal: "#17122b",
};

const PAPER: Palette = Palette {
    ground: "#edf2ef",
    plate: "#f8fbf7",
    raised: "#ffffff",
    line: "#d3dcd6",
    line_strong: "#77847d",
    text: "#15211f",
    muted: "#4b5c57",
    note: "#075b56",
    note_soft: "#d2efee",
    signal: "#5a4aa0",
    on_signal: "#ffffff",
};

fn palette(ink: bool) -> Palette {
    if ink { INK } else { PAPER }
}

fn stylesheet(ink: bool) -> String {
    let p = palette(ink);
    let plate_alpha = format!("{}f5", p.plate);
    format!(
        r#"
.sill-shelf {{ background-color: #00000000; color: {text}; font-family: "IBM Plex Sans", "Adwaita Sans", sans-serif; }}
.sill-shelf scrollbar {{ opacity: 0; min-width: 0; min-height: 0; }}
.sill-plate {{ background-color: {plate_alpha}; border: 1px solid {line}; border-radius: 14px; padding: 8px; color: {text}; }}
.sill-header {{ margin-bottom: 8px; }}
.sill-wordmark {{ font-weight: 600; font-size: 15px; color: {text}; }}
.sill-meta {{ font-family: "IBM Plex Mono", "Adwaita Mono", monospace; font-size: 12px; color: {muted}; }}
.sill-shelf:backdrop .sill-plate {{ background-color: {plate_alpha}; border-color: {line}; color: {text}; }}
.sill-shelf:backdrop .sill-wordmark, .sill-shelf:backdrop .sill-headline, .sill-shelf:backdrop .sill-source-headline,
.sill-shelf:backdrop .sill-row-head, .sill-shelf:backdrop .sill-button, .sill-shelf:backdrop .sill-link,
.sill-shelf:backdrop .sill-first-lead, .sill-shelf:backdrop .sill-source-excerpt, .sill-shelf:backdrop .sill-tag,
.sill-shelf:backdrop .sill-original-headline {{ color: {text}; }}
.sill-shelf:backdrop .sill-meta, .sill-shelf:backdrop .sill-why, .sill-shelf:backdrop .sill-status,
.sill-shelf:backdrop .sill-hint, .sill-shelf:backdrop .sill-original, .sill-shelf:backdrop .sill-hidden-line {{
    color: {muted};
}}
.sill-shelf:backdrop .sill-button {{ background-color: transparent; border-color: {line_strong}; }}
.sill-shelf:backdrop .sill-button:hover {{ background-color: {raised}; }}
.sill-shelf:backdrop .sill-button:disabled {{ color: {muted}; border-color: {line}; }}
.sill-shelf:backdrop .sill-button.sill-primary {{ background-color: {signal}; border-color: {signal}; color: {on_signal}; }}
.sill-shelf:backdrop .sill-button.sill-primary:hover {{ background-color: {signal}; }}
.sill-shelf:backdrop .sill-button.sill-keep-on {{ background-color: transparent; border-color: {line_strong}; color: {text}; }}
.sill-shelf:backdrop .sill-button.sill-keep-on:hover {{ background-color: {raised}; }}
.sill-shelf:backdrop .sill-button.sill-keep-on .sill-keep-image {{ color: {signal}; }}
.sill-shelf:backdrop .sill-chip {{ color: {text}; border-color: {line_strong}; }}
.sill-shelf:backdrop .sill-chip:hover {{ background-color: {raised}; }}
.sill-shelf:backdrop .sill-ai {{ color: {note}; }}
.sill-shelf:backdrop .sill-summary-text {{ color: {text}; }}
.sill-pulse {{ min-width: 6px; min-height: 6px; border-radius: 3px; background-color: {note}; }}
.sill-button {{
    background-image: none; background-color: transparent; color: {text};
    border: 1px solid {line_strong}; border-radius: 8px; padding: 4px 10px;
    font-size: 13px; font-weight: 500; min-height: 24px; box-shadow: none;
}}
.sill-button:hover {{ background-color: {raised}; }}
.sill-button:disabled {{ color: {muted}; background-color: transparent; border-color: {line}; opacity: 0.45; }}
.sill-button.sill-primary {{ background-color: {signal}; border-color: {signal}; color: {on_signal}; }}
.sill-button.sill-primary:hover {{ background-color: {signal}; }}
.sill-button.sill-keep-on {{ background-color: transparent; border-color: {line_strong}; color: {text}; }}
.sill-button.sill-keep-on:hover {{ background-color: {raised}; }}
.sill-button .sill-keep-image {{ color: {text}; -gtk-icon-style: symbolic; }}
.sill-button.sill-keep-on .sill-keep-image {{ color: {signal}; }}
.sill-header-button {{ font-size: 11px; padding: 3px 7px; min-height: 20px; }}
.sill-link {{
    background: none; background-image: none; border: none; box-shadow: none; padding: 2px 0;
    color: {text}; font-size: 13px; text-decoration-line: underline;
}}
.sill-link:hover {{ background-color: {raised}; }}
.sill-chip {{
    background-image: none; background-color: transparent; box-shadow: none; color: {text};
    border: 1px solid {line_strong}; border-radius: 14px; padding: 3px 10px; font-size: 13px; min-height: 22px;
}}
.sill-chip:hover {{ background-color: {raised}; }}
.sill-row {{ margin-bottom: 0; border-radius: 0; background-color: transparent; border-top: 1px solid {line}; }}
.sill-row-head {{ background: none; background-image: none; border: none; box-shadow: none; padding: 10px 8px; color: {text}; border-radius: 8px; }}
.sill-row-head:hover {{ background-color: {raised}; }}
.sill-dot {{ min-width: 6px; min-height: 6px; border-radius: 3px; background-color: {signal}; }}
.sill-headline {{ font-size: 17px; font-weight: 600; color: {text}; }}
.sill-source-headline {{ font-family: Newsreader, "Source Serif 4", Georgia, serif; font-size: 18px; font-weight: 500; color: {text}; }}
.sill-why {{ font-size: 13px; color: {muted}; }}
.sill-tag {{ font-family: "IBM Plex Mono", "Adwaita Mono", monospace; font-size: 11px; color: {text}; background-color: transparent; border: 1px solid {line_strong}; border-radius: 4px; padding: 1px 5px; }}
.sill-disc {{ font-size: 11px; padding: 4px 7px; min-height: 20px; }}
.sill-summary {{ padding: 0 10px 12px 10px; background-color: transparent; }}
.sill-summary-well {{ background-color: {note_soft}; border-radius: 8px; padding: 10px 12px; color: {text}; }}
.sill-ai {{ font-family: "IBM Plex Mono", "Adwaita Mono", monospace; font-size: 12px; color: {note}; font-weight: 600; }}
.sill-summary-text {{ font-size: 15px; color: {text}; }}
.sill-original {{ font-size: 13px; color: {muted}; }}
.sill-original-headline {{ font-family: Newsreader, "Source Serif 4", Georgia, serif; font-size: 15px; font-style: italic; color: {text}; }}
.sill-source-excerpt {{ font-family: Newsreader, "Source Serif 4", Georgia, serif; font-size: 16px; color: {text}; }}
.sill-hidden-line {{ font-size: 13px; color: {muted}; padding: 10px 8px; }}
.sill-footer {{ margin-top: 8px; padding-top: 12px; border-top: 1px solid {line}; font-size: 13px; color: {muted}; }}
.sill-status {{ font-size: 13px; color: {muted}; }}
.sill-hint {{ font-size: 13px; color: {muted}; }}
.sill-first-lead {{ font-size: 17px; font-weight: 600; color: {text}; }}
.sill-shelf button:focus-visible {{
    box-shadow: 0 0 0 2px {ground}, 0 0 0 4px {signal};
    outline: none;
}}
.sill-shelf:backdrop button:focus-visible {{ box-shadow: 0 0 0 2px {ground}, 0 0 0 4px {signal}; }}
"#,
        text = p.text,
        muted = p.muted,
        line = p.line,
        line_strong = p.line_strong,
        raised = p.raised,
        note = p.note,
        note_soft = p.note_soft,
        signal = p.signal,
        on_signal = p.on_signal,
        ground = p.ground,
        plate_alpha = plate_alpha,
    )
}

pub type ShelfClient = Rc<Client<Session>>;
type Watch = <Session as Transport>::Watch;

#[derive(Clone)]
struct RowWidgets {
    root: gtk::Box,
    top: gtk::Box,
    gone: gtk::Box,
    undo_hide: gtk::Button,
    head: gtk::Button,
    dot: gtk::Box,
    meta_label: gtk::Label,
    tags_box: gtk::Box,
    headline_stack: gtk::Stack,
    headline_a: gtk::Label,
    headline_b: gtk::Label,
    headline_text: Rc<RefCell<String>>,
    headline_ai: Rc<Cell<bool>>,
    headline_a_active: Rc<Cell<bool>>,
    disc: gtk::Button,
    summary: gtk::Box,
}

#[derive(Clone)]
struct RowView {
    article_id: doc::Id,
    headline: String,
    ai: bool,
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
            .spacing(2)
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
        let headline_a = gtk::Label::builder()
            .xalign(0.0)
            .wrap(true)
            .wrap_mode(gtk::pango::WrapMode::WordChar)
            .css_classes(["sill-headline"])
            .build();
        let headline_b = gtk::Label::builder()
            .xalign(0.0)
            .wrap(true)
            .wrap_mode(gtk::pango::WrapMode::WordChar)
            .css_classes(["sill-headline"])
            .build();
        let headline_stack = gtk::Stack::builder()
            .transition_type(gtk::StackTransitionType::None)
            .transition_duration(200)
            .hhomogeneous(false)
            .vhomogeneous(false)
            .build();
        headline_stack.add_child(&headline_a);
        headline_stack.add_child(&headline_b);
        headline_stack.set_visible_child(&headline_a);
        content.append(&meta_line);
        content.append(&headline_stack);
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
        let gone = gtk::Box::builder()
            .orientation(gtk::Orientation::Horizontal)
            .spacing(8)
            .visible(false)
            .build();
        let gone_label = gtk::Label::builder()
            .label("Hidden. It will not come back in later selections.")
            .xalign(0.0)
            .hexpand(true)
            .wrap(true)
            .wrap_mode(gtk::pango::WrapMode::WordChar)
            .css_classes(["sill-hidden-line"])
            .build();
        let undo_hide = gtk::Button::builder()
            .label("Undo")
            .css_classes(["sill-link"])
            .valign(gtk::Align::Center)
            .build();
        gone.append(&gone_label);
        gone.append(&undo_hide);
        let summary = gtk::Box::builder()
            .orientation(gtk::Orientation::Vertical)
            .spacing(8)
            .css_classes(["sill-summary"])
            .visible(false)
            .build();
        root.append(&top);
        root.append(&gone);
        root.append(&summary);
        RowWidgets {
            root,
            top,
            gone,
            undo_hide,
            head,
            dot,
            meta_label,
            tags_box,
            headline_stack,
            headline_a,
            headline_b,
            headline_text: Rc::new(RefCell::new(String::new())),
            headline_ai: Rc::new(Cell::new(false)),
            headline_a_active: Rc::new(Cell::new(true)),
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
    provider: gtk::CssProvider,
    plate: gtk::Box,
    header_library: gtk::Button,
    header_settings: gtk::Button,
    header_meta: gtk::Label,
    header_dot: gtk::Box,
    rows_box: gtk::Box,
    first_box: gtk::Box,
    first_lead: gtk::Label,
    first_interests: gtk::Label,
    first_change: gtk::Button,
    first_login: gtk::Switch,
    scroller: gtk::ScrolledWindow,
    footer_status: gtk::Label,
    state_action_button: gtk::Button,
    different_button: gtk::Button,
    show_it_button: gtk::Button,
    footer_hint: gtk::Label,
    rows: Vec<RowWidgets>,
    profile: String,
    app: gtk::Application,
    client: Option<ShelfClient>,
    watch: Option<Watch>,
    connection: Option<gio::DBusConnection>,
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
    desktop_settings: Option<gio::Settings>,
    settings: Option<doc::Settings>,
    appearance: doc::Appearance,
    is_ink: bool,
    system_dark: bool,
    edge: doc::Edge,
    reduced_motion: bool,
    presented: Vec<Option<RowView>>,
    pending_rows: Vec<Option<RowView>>,
    initial_focus_done: bool,
    shortcut_focus_pending: bool,
}

impl Ui {
    fn in_use(&self) -> bool {
        self.pointer_inside || self.open.is_some() || self.extension_focused
    }
}

fn desktop_settings() -> Option<gio::Settings> {
    gio::SettingsSchemaSource::default()
        .and_then(|source| source.lookup("org.gnome.desktop.interface", true))
        .map(|_| gio::Settings::new("org.gnome.desktop.interface"))
}

fn system_is_dark(desktop: Option<&gio::Settings>) -> bool {
    if let Some(desktop) = desktop {
        match desktop.string("color-scheme").as_str() {
            "prefer-dark" => return true,
            "prefer-light" => return false,
            "default" => {
                return gtk::Settings::default()
                    .and_then(|settings| settings.gtk_theme_name())
                    .map(|name| name.to_string().to_ascii_lowercase().contains("dark"))
                    .unwrap_or(false);
            }
            _ => {}
        }
    }
    gtk::Settings::default()
        .and_then(|settings| settings.gtk_theme_name())
        .map(|name| name.to_string().to_ascii_lowercase().contains("dark"))
        .unwrap_or(false)
}

fn desktop_reduced_motion(desktop: Option<&gio::Settings>) -> bool {
    if let Some(desktop) = desktop {
        return !desktop.boolean("enable-animations");
    }
    gtk::Settings::default()
        .map(|settings| !settings.is_gtk_enable_animations())
        .unwrap_or(false)
}

fn ink_for(appearance: &doc::Appearance, system_dark: bool) -> bool {
    match appearance {
        doc::Appearance::Ink => true,
        doc::Appearance::Paper => false,
        doc::Appearance::System => system_dark,
    }
}

pub fn build(app: &gtk::Application, profile: String) -> Rc<RefCell<Ui>> {
    let desktop_settings = desktop_settings();
    let system_dark = system_is_dark(desktop_settings.as_ref());
    let is_ink = system_dark;
    let provider = gtk::CssProvider::new();
    provider.load_from_string(&stylesheet(is_ink));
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
        // Keep the pinned shelf tall enough to cover its lower rows even before
        // a selection is drawn; a short empty plate cannot be used as the
        // layered surface the route tests place windows over.
        .height_request(420)
        .css_classes(["sill-plate"])
        .build();
    let root = gtk::Box::builder()
        .orientation(gtk::Orientation::Vertical)
        .margin_top(0)
        .margin_bottom(0)
        .margin_start(0)
 .margin_end(0)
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
    let header_library = gtk::Button::builder()
        .label("Library")
        .tooltip_text("Library (L)")
        .css_classes(["sill-button", "sill-header-button"])
        .valign(gtk::Align::Center)
        .build();
    let header_settings = gtk::Button::builder()
        .label("Settings")
        .tooltip_text("Settings")
        .css_classes(["sill-button", "sill-header-button"])
        .valign(gtk::Align::Center)
        .build();
    header.append(&wordmark);
    header.append(&header_dot);
    header.append(&header_meta);
    header.append(&header_library);
    header.append(&header_settings);
    plate.append(&header);

    let rows_box = gtk::Box::builder()
        .orientation(gtk::Orientation::Vertical)
        .build();
    let scroller = gtk::ScrolledWindow::builder()
        .hscrollbar_policy(gtk::PolicyType::Never)
        // Keep automatic vertical scrolling for long selections and hide the
        // scrollbar track and thumb in CSS.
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
    let first_change = gtk::Button::builder()
        .label("Change interests")
        .css_classes(["sill-link"])
        .valign(gtk::Align::Center)
        .build();
    let interests_row = gtk::Box::builder()
        .orientation(gtk::Orientation::Horizontal)
        .spacing(8)
        .build();
    first_interests.set_hexpand(true);
    interests_row.append(&first_interests);
    interests_row.append(&first_change);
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
        .label("Refresh")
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
        provider: provider.clone(),
        plate,
        header_library: header_library.clone(),
        header_settings: header_settings.clone(),
        header_meta,
        header_dot,
        rows_box,
        first_box,
        first_lead,
        first_interests,
        first_change: first_change.clone(),
        first_login: first_login.clone(),
        scroller,
        footer_status,
        state_action_button: state_action_button.clone(),
        different_button: different_button.clone(),
        show_it_button: show_it_button.clone(),
        footer_hint,
        rows: rows.clone(),
        profile,
        app: app.clone(),
        client: None,
        watch: None,
        connection: None,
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
        desktop_settings: desktop_settings.clone(),
        settings: None,
        appearance: doc::Appearance::System,
        is_ink,
        system_dark,
        edge: doc::Edge::Right,
        reduced_motion: desktop_reduced_motion(desktop_settings.as_ref()),
        presented: (0..MAX_ROWS).map(|_| None).collect(),
        pending_rows: (0..MAX_ROWS).map(|_| None).collect(),
        initial_focus_done: false,
        shortcut_focus_pending: false,
    }));

    wire_header(&ui);
    wire_footer(&ui);
    wire_rows(&ui);
    wire_window(&ui);
    wire_first_launch(&ui);
    if let Some(desktop) = desktop_settings {
        let weak = Rc::downgrade(&ui);
        desktop.connect_changed(Some("color-scheme"), move |_, _| {
            if let Some(ui) = weak.upgrade() {
                refresh_appearance(&ui);
            }
        });
        let weak = Rc::downgrade(&ui);
        desktop.connect_changed(Some("enable-animations"), move |_, _| {
            if let Some(ui) = weak.upgrade() {
                refresh_appearance(&ui);
            }
        });
    }
    if let Some(settings) = gtk::Settings::default() {
        let weak = Rc::downgrade(&ui);
        settings.connect_gtk_enable_animations_notify(move |_| {
            if let Some(ui) = weak.upgrade() {
                refresh_appearance(&ui);
            }
        });
    }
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

fn wire_header(ui: &Rc<RefCell<Ui>>) {
    let rc = Rc::clone(ui);
    ui.borrow().header_library.connect_clicked(move |_| open_library(&rc, false, true));
    let rc = Rc::clone(ui);
    ui.borrow().header_settings.connect_clicked(move |_| open_settings(&rc, "", true));
    let rc = Rc::clone(ui);
    ui.borrow().first_change.connect_clicked(move |_| open_settings(&rc, "interests", true));
}

fn wire_footer(ui: &Rc<RefCell<Ui>>) {
    let rc = Rc::clone(ui);
    ui.borrow().state_action_button.connect_clicked(move |_| {
        let action = rc.borrow().state_action;
        match action {
            StateAction::TryNow => try_now(&rc),
            StateAction::SignInHelp => open_settings(&rc, "advanced", true),
            StateAction::ChangeLimit => open_settings(&rc, "advanced", true),
            StateAction::None => {}
        }
    });
    let rc = Rc::clone(ui);
    ui.borrow().different_button.connect_clicked(move |_| refresh(&rc));
    let rc = Rc::clone(ui);
    ui.borrow().show_it_button.connect_clicked(move |_| show_pending(&rc));
}

fn wire_first_launch(ui: &Rc<RefCell<Ui>>) {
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
        let undo_hide = {
            let borrowed = ui.borrow();
            borrowed.rows[index].undo_hide.clone()
        };
        let rc = Rc::clone(ui);
        undo_hide.connect_clicked(move |_| undo_hide_row(&rc, index));
    }
}

fn wire_window(ui: &Rc<RefCell<Ui>>) {
    let rc = Rc::clone(ui);
    let motion = gtk::EventControllerMotion::new();
    motion.connect_enter(move |_, _, _| {
        let Ok(mut ui) = rc.try_borrow_mut() else { return };
        ui.pointer_inside = true;
        let shown = ui.shown;
        drop(ui);
        if shown {
            mark_seen(&rc, "pointer");
        }
    });
    let rc_leave = Rc::clone(ui);
    motion.connect_leave(move |_| {
        let Ok(mut ui) = rc_leave.try_borrow_mut() else { return };
        ui.pointer_inside = false;
        drop(ui);
        sync_row_changes(&rc_leave);
        check_pending(&rc_leave);
    });
    ui.borrow().window.add_controller(motion);

    let rc = Rc::clone(ui);
    let click = gtk::GestureClick::new();
    click.set_propagation_phase(gtk::PropagationPhase::Capture);
    click.connect_pressed(move |_, _, _, _| mark_seen(&rc, "click"));
    ui.borrow().window.add_controller(click);

    let rc = Rc::clone(ui);
    let keys = gtk::EventControllerKey::new();
    keys.set_propagation_phase(gtk::PropagationPhase::Capture);
    keys.connect_key_pressed(move |_, key, _code, mods| {
        let unicode = key.to_unicode();
        let name = key.name().map(|n| n.to_string()).unwrap_or_default();
        log::event("key", json!({"key": name}));
        let lower = unicode.map(|c| c.to_ascii_lowercase());
        if name == "Tab" || name == "ISO_Left_Tab" {
            let backwards = mods.contains(gtk::gdk::ModifierType::SHIFT_MASK)
                || name == "ISO_Left_Tab";
            move_focus_tab(&rc, backwards);
            return glib::Propagation::Stop;
        }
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
                if let Some(index) = focused_visible_row(&rc) {
                    if let Ok(mut ui) = rc.try_borrow_mut() {
                        if ui.open != Some(index) {
                            ui.open = Some(index);
                            ui.feedback_menu = None;
                        }
                    }
                    render(&rc);
                }
                glib::Propagation::Stop
            }
            "Left" | "Escape" => {
                close_open_row(&rc);
                glib::Propagation::Stop
            }
            "Return" | "KP_Enter" => {
                let on_row_head = rc
                    .try_borrow()
                    .ok()
                    .and_then(|ui| {
                        let index = focused_row(&ui)?;
                        ui.rows
                            .get(index)
                            .filter(|row| row.top.is_visible())
                            .map(|row| row.head.has_focus())
                    })
                    .unwrap_or(false);
                if on_row_head {
                    if let Some(index) = focused_visible_row(&rc) {
                        on_read(&rc, index);
                    }
                    glib::Propagation::Stop
                } else {
                    glib::Propagation::Proceed
                }
            }
            _ => {
                let command = mods.contains(gtk::gdk::ModifierType::CONTROL_MASK)
                    || mods.contains(gtk::gdk::ModifierType::ALT_MASK)
                    || mods.contains(gtk::gdk::ModifierType::SUPER_MASK);
                if command {
                    return glib::Propagation::Proceed;
                }
                match lower {
                    Some('j') => {
                        move_row_focus(&rc, 1);
                        glib::Propagation::Stop
                    }
                    Some('k') => {
                        move_row_focus(&rc, -1);
                        glib::Propagation::Stop
                    }
                    Some('b') => {
                        if let Some(index) = focused_visible_row(&rc) {
                            keep_row(&rc, index);
                        }
                        glib::Propagation::Stop
                    }
                    Some('x') => {
                        if let Some(index) = focused_visible_row(&rc) {
                            hide_row(&rc, index);
                        }
                        glib::Propagation::Stop
                    }
                    Some('r') => {
                        refresh(&rc);
                        glib::Propagation::Stop
                    }
                    Some('l') => {
                        open_library(&rc, false, true);
                        glib::Propagation::Stop
                    }
                    Some('/') => {
                        open_library(&rc, true, true);
                        glib::Propagation::Stop
                    }
                    Some('+') | Some('=') => {
                        if let Some(index) = focused_visible_row(&rc) {
                            if let Ok(mut ui) = rc.try_borrow_mut() {
                                ui.open = Some(index);
                                ui.feedback_menu = Some((index, true));
                            }
                            render(&rc);
                        }
                        glib::Propagation::Stop
                    }
                    Some('-') | Some('_') => {
                        if let Some(index) = focused_visible_row(&rc) {
                            if let Ok(mut ui) = rc.try_borrow_mut() {
                                ui.open = Some(index);
                                ui.feedback_menu = Some((index, false));
                            }
                            render(&rc);
                        }
                        glib::Propagation::Stop
                    }
                    _ => glib::Propagation::Proceed,
                }
            }
        }
    });
    ui.borrow().window.add_controller(keys);
}

fn app_id_for(profile: &str) -> String {
    if profile.is_empty() {
        return "invalid.sill.Sill".to_owned();
    }
    let tail: String = profile
        .split('-')
        .filter(|part| !part.is_empty())
        .map(|part| {
            let mut chars = part.chars();
            match chars.next() {
                Some(first) => first.to_ascii_uppercase().to_string() + chars.as_str(),
                None => String::new(),
            }
        })
        .collect();
    format!("invalid.sill.Sill.{tail}")
}

fn activation_token(ui: &Ui, with_token: bool) -> Option<String> {
    if !with_token {
        return None;
    }
    let display = gtk::prelude::WidgetExt::display(&ui.window);
    let context = display.app_launch_context();
    context
        .startup_notify_id(None::<&gio::AppInfo>, &[])
        .map(|token| token.to_string())
}

fn focused_widget(ui: &Ui) -> Option<gtk::Widget> {
    gtk::prelude::RootExt::focus(&ui.window)
}

fn focused_row(ui: &Ui) -> Option<usize> {
    let widget = focused_widget(ui)?;
    let count = visible_row_count(ui);
    (0..count).find(|&index| widget.is_ancestor(&ui.rows[index].root))
}

fn focused_visible_row(ui: &Rc<RefCell<Ui>>) -> Option<usize> {
    let ui = ui.try_borrow().ok()?;
    let index = focused_row(&ui)?;
    ui.rows
        .get(index)
        .filter(|row| row.top.is_visible())
        .map(|_| index)
}

fn first_visible_row(ui: &Ui) -> Option<usize> {
    let count = visible_row_count(ui);
    (0..count).find(|&index| ui.rows[index].top.is_visible())
}

fn visible_row_count(ui: &Ui) -> usize {
    ui.shelf
        .as_ref()
        .and_then(|shelf| shelf.selection.as_ref())
        .map(|selection| selection.rows.len().min(MAX_ROWS))
        .unwrap_or(0)
}

fn move_row_focus(ui: &Rc<RefCell<Ui>>, step: i32) {
    let (rows, current) = {
        let Ok(ui) = ui.try_borrow() else { return };
        let current = focused_row(&ui);
        let mut rows = Vec::new();
        for index in 0..visible_row_count(&ui) {
            if ui.rows[index].top.is_visible() {
                rows.push(index);
            }
        }
        (rows, current)
    };
    if rows.is_empty() {
        return;
    }
    let current = current
        .and_then(|row| rows.iter().position(|candidate| *candidate == row))
        .unwrap_or(0);
    let next = ((current as i32 + step).rem_euclid(rows.len() as i32)) as usize;
    let head = {
        let Ok(ui) = ui.try_borrow() else { return };
        ui.rows[rows[next]].head.clone()
    };
    head.grab_focus();
}

fn collect_focusable(widget: &gtk::Widget, out: &mut Vec<gtk::Widget>) {
    if widget.is_visible() && widget.is_sensitive() && widget.is_focusable() {
        out.push(widget.clone());
    }
    let mut child = widget.first_child();
    while let Some(next) = child {
        collect_focusable(&next, out);
        child = next.next_sibling();
    }
}

fn focus_list(ui: &Ui) -> Vec<gtk::Widget> {
    let mut list = vec![
        ui.header_library.clone().upcast(),
        ui.header_settings.clone().upcast(),
    ];
    if ui.first_box.is_visible() {
        list.push(ui.first_change.clone().upcast());
        list.push(ui.first_login.clone().upcast());
    }
    let count = visible_row_count(ui);
    for index in 0..count {
        let row = &ui.rows[index];
        if !row.root.is_visible() {
            continue;
        }
        if row.top.is_visible() {
            list.push(row.head.clone().upcast());
            list.push(row.disc.clone().upcast());
            if ui.open == Some(index) && row.summary.is_visible() {
                collect_focusable(row.summary.upcast_ref(), &mut list);
            }
        } else if row.gone.is_visible() {
            collect_focusable(row.gone.upcast_ref(), &mut list);
        }
    }
    for button in [&ui.state_action_button, &ui.different_button, &ui.show_it_button] {
        if button.is_visible() && button.is_sensitive() {
            list.push(button.clone().upcast());
        }
    }
    list
}

fn move_focus_tab(ui: &Rc<RefCell<Ui>>, backwards: bool) {
    let (list, current) = {
        let Ok(ui) = ui.try_borrow() else { return };
        (focus_list(&ui), focused_widget(&ui))
    };
    if list.is_empty() {
        return;
    }
    let position = current.and_then(|current| list.iter().position(|widget| widget == &current));
    let next = match (position, backwards) {
        (Some(position), false) => (position + 1) % list.len(),
        (Some(position), true) => (position + list.len() - 1) % list.len(),
        (None, false) => 0,
        (None, true) => list.len() - 1,
    };
    list[next].grab_focus();
}

fn close_open_row(ui: &Rc<RefCell<Ui>>) {
    let previous = {
        let Ok(mut ui) = ui.try_borrow_mut() else { return };
        let previous = ui.open.take();
        ui.feedback_menu = None;
        previous
    };
    if previous.is_none() {
        return;
    }
    render(ui);
    if let Some(index) = previous {
        if let Ok(ui) = ui.try_borrow() {
            if ui.rows.get(index).is_some_and(|row| row.top.is_visible()) {
                ui.rows[index].head.grab_focus();
            }
        }
    }
    check_pending(ui);
}

fn open_library(ui: &Rc<RefCell<Ui>>, focus_search: bool, with_token: bool) {
    let token = {
        let Ok(ui) = ui.try_borrow() else { return };
        activation_token(&ui, with_token)
    };
    log::event(
        "library-asked",
        json!({"focusSearch": focus_search, "withToken": token.is_some()}),
    );
    activate_library(ui, focus_search, token);
}

fn activate_library(ui: &Rc<RefCell<Ui>>, focus_search: bool, token: Option<String>) {
    // The asked event is logged by open_library so the token decision is
    // visible even when the application is not running.
    let target = glib::Variant::from(focus_search);
    let rc = Rc::clone(ui);
    activate_app_action_without_asked(
        &rc,
        "open-library",
        target,
        token,
        "library-opened",
        "library-ask-failed",
        json!({"focusSearch": focus_search}),
    );
}

fn activate_app_action_without_asked(
    ui: &Rc<RefCell<Ui>>,
    action: &'static str,
    target: glib::Variant,
    token: Option<String>,
    ok_event: &'static str,
    failed_event: &'static str,
    detail: serde_json::Value,
) {
    // Same call as activate_app_action, for callers that already logged the
    // asked event with their own fields.
    let app_id = {
        let Ok(ui) = ui.try_borrow() else { return };
        app_id_for(&ui.profile)
    };
    glib::spawn_future_local(async move {
        let object_path = format!("/{}", app_id.replace('.', "/"));
        let platform_dict = glib::VariantDict::new(None);
        if let Some(token) = token.as_deref() {
            platform_dict.insert("activation-token", token);
        }
    let platform_data: glib::Variant = platform_dict.end();
    let target = glib::Variant::from_variant(&target);
    let args = glib::Variant::array_from_iter::<glib::Variant>(std::iter::once(target));
    let params = glib::Variant::tuple_from_iter([
            glib::Variant::from(action),
            args,
            platform_data,
        ]);
        let connection = gio::bus_get_future(gio::BusType::Session).await;
        let result = match connection {
            Ok(connection) => connection
                .call_future(
                    Some(app_id.as_str()),
                    object_path.as_str(),
                    "org.freedesktop.Application",
                    "ActivateAction",
                    Some(&params),
                    None,
                    gio::DBusCallFlags::NONE,
                    -1,
                )
                .await
                .map(|_| ()),
            Err(error) => Err(error),
        };
        match result {
            Ok(()) => log::event(ok_event, detail),
            Err(error) => {
                let mut failed = detail;
                if let Some(object) = failed.as_object_mut() {
                    object.insert("error".to_owned(), json!(error.to_string()));
                }
                log::event(failed_event, failed);
            }
        }
    });
}

fn open_settings(ui: &Rc<RefCell<Ui>>, screen: &'static str, with_token: bool) {
    let token = {
        let Ok(ui) = ui.try_borrow() else { return };
        activation_token(&ui, with_token)
    };
    log::event(
        "settings-asked",
        json!({"screen": screen, "withToken": token.is_some()}),
    );
    let target = glib::Variant::from(screen);
    let rc = Rc::clone(ui);
    activate_app_action_without_asked(
        &rc,
        "open-settings",
        target,
        token,
        "settings-opened",
        "settings-ask-failed",
        json!({"screen": screen}),
    );
}

fn on_read(ui: &Rc<RefCell<Ui>>, index: usize) {
    on_read_with_token(ui, index, true);
}

fn on_read_with_token(ui: &Rc<RefCell<Ui>>, index: usize, with_token: bool) {
    let (selection, article, token) = {
        let Ok(ui) = ui.try_borrow() else { return };
        let Some(selection) = ui
            .shelf
            .as_ref()
            .and_then(|shelf| shelf.selection.as_ref())
            .and_then(|selection| selection.rows.get(index).map(|row| (selection, row)))
        else {
            return;
        };
        if selection.1.state.hidden {
            return;
        }
        let token = activation_token(&ui, with_token);
        (
            selection.0.id.clone(),
            selection.1.article_id.clone(),
            token,
        )
    };
    log::event(
        "row-clicked",
        json!({"row": index, "article": article.as_str(), "withToken": token.is_some()}),
    );
    log::event(
        "reader-asked",
        json!({"selection": selection.as_str(), "article": article.as_str(), "withToken": token.is_some()}),
    );
    let target = glib::Variant::from((selection.as_str(), article.as_str()));
    let detail = json!({"selection": selection.as_str(), "article": article.as_str()});
    let rc = Rc::clone(ui);
    activate_app_action_without_asked(
        &rc,
        "open-article",
        target,
        token,
        "reader-opened",
        "reader-ask-failed",
        detail,
    );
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

fn row_is_ai(row: &doc::Row) -> bool {
    row.prepared == doc::Prepared::Ready
        && row.headline_rewritten.is_some()
        && row.summary.is_some()
}

fn set_row_headline(row: &RowWidgets, text: &str, ai: bool, animate: bool, reduced_motion: bool) {
    if row.headline_text.borrow().as_str() == text && row.headline_ai.get() == ai {
        return;
    }
    let had_text = !row.headline_text.borrow().is_empty();
    let show_a = if had_text {
        !row.headline_a_active.get()
    } else {
        row.headline_a_active.get()
    };
    let target = if show_a { &row.headline_a } else { &row.headline_b };
    target.set_text(text);
    target.remove_css_class("sill-headline");
    target.remove_css_class("sill-source-headline");
    target.add_css_class(if ai { "sill-headline" } else { "sill-source-headline" });
    row.headline_stack.set_transition_type(if animate && had_text && !reduced_motion {
        gtk::StackTransitionType::Crossfade
    } else {
        gtk::StackTransitionType::None
    });
    row.headline_stack.set_visible_child(target);
    row.headline_a_active.set(show_a);
    row.headline_text.replace(text.to_owned());
    row.headline_ai.set(ai);
}

fn sync_row(state: &mut Ui, index: usize, row: &doc::Row, open: Option<usize>) {
    if row.state.hidden {
        state.presented[index] = None;
        state.pending_rows[index] = None;
        return;
    }
    let desired = RowView {
        article_id: row.article_id.clone(),
        headline: displayed_headline(row),
        ai: row_is_ai(row),
    };
    let previous = state.presented[index].clone();
    match previous {
        Some(prev) if prev.article_id == desired.article_id => {
            if prev.headline == desired.headline && prev.ai == desired.ai {
                state.pending_rows[index] = None;
            } else {
                let can_apply = !state.pointer_inside && !state.extension_focused && open != Some(index);
                if can_apply {
                    state.pending_rows[index] = None;
                    let row_widgets = state.rows[index].clone();
                    set_row_headline(
                        &row_widgets,
                        &desired.headline,
                        desired.ai,
                        true,
                        state.reduced_motion,
                    );
                    log::event(
                        "row-text-changed",
                        json!({
                            "row": index,
                            "article": desired.article_id.as_str(),
                            "ai": desired.ai,
                            "animated": !state.reduced_motion,
                        }),
                    );
                    state.presented[index] = Some(desired);
                } else {
                    state.pending_rows[index] = Some(desired);
                }
            }
        }
 _ => {
 let had_text = state.presented[index]
 .as_ref()
 .is_some_and(|prev| !prev.headline.is_empty());
 let can_apply = !state.pointer_inside && !state.extension_focused && open != Some(index);
 let animate = can_apply && had_text;
 state.pending_rows[index] = None;
 let row_widgets = state.rows[index].clone();
 set_row_headline(
 &row_widgets,
 &desired.headline,
 desired.ai,
 animate,
 state.reduced_motion,
 );
 if animate {
 log::event(
 "row-text-changed",
 json!({
 "row": index,
 "article": desired.article_id.as_str(),
 "ai": desired.ai,
 "animated": !state.reduced_motion,
 }),
 );
 }
 state.presented[index] = Some(desired);
 }
    }
}

fn sync_row_changes(ui: &Rc<RefCell<Ui>>) {
    let Ok(mut state) = ui.try_borrow_mut() else { return };
    let Some(shelf) = state.shelf.clone() else { return };
    let open = state.open;
    if let Some(selection) = shelf.selection.as_ref() {
        for index in 0..selection.rows.len().min(MAX_ROWS) {
            let row = selection.rows[index].clone();
            sync_row(&mut state, index, &row, open);
        }
    }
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
        if row.state.hidden {
            return;
        }
        (client, row.article_id.clone())
    };
    log::event("hide-asked", json!({"article": article.as_str(), "hidden": true}));
    let rc = Rc::clone(ui);
    glib::spawn_future_local(async move {
        match client.hide(&article, true).await {
            Ok(reply) => {
                log::event(
                    "hide-result",
                    json!({"article": article.as_str(), "hidden": true, "rev": reply.rev}),
                );
                load(&rc);
            }
            Err(failure) => log_failure("hide-result", &failure),
        }
    });
}

fn undo_hide_row(ui: &Rc<RefCell<Ui>>, index: usize) {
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
    log::event("hide-undo-asked", json!({"article": article.as_str(), "hidden": false}));
    let rc = Rc::clone(ui);
    glib::spawn_future_local(async move {
        match client.hide(&article, false).await {
            Ok(reply) => {
                log::event(
                    "hide-undo-result",
                    json!({"article": article.as_str(), "hidden": false, "rev": reply.rev}),
                );
                load(&rc);
            }
            Err(failure) => log_failure("hide-undo-result", &failure),
        }
    });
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

fn set_shelf_state(state: &mut Ui, shelf: Shelf) {
    let old_selection = state
        .shelf
        .as_ref()
        .and_then(|shelf| shelf.selection.as_ref())
        .map(|selection| selection.id.clone());
    let new_selection = shelf
        .selection
        .as_ref()
        .map(|selection| selection.id.clone());
 if old_selection != new_selection {
 state.open = None;
 state.feedback_menu = None;
 state.feedback_done = None;
 for slot in &mut state.pending_rows {
 *slot = None;
 }
 }
    state.shelf = Some(shelf);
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
                let (held, commits) = {
                    let mut ui = rc.borrow_mut();
                    ui.refresh_inflight = false;
                    set_shelf_state(&mut ui, reply.result.clone());
                    pending_plan(&ui, &reply.result)
                };
                log::event(
                    "shelf-shown",
                    shown_event(
                        "shelf.different",
                        reply.rev,
                        &reply.result,
                        held,
                        commits,
                        0,
                    ),
                );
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
        if ui.held.is_some() {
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
 if state.pending_inflight {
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
                    set_shelf_state(&mut state, reply.result.clone());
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
                let (held, commits) = {
                    let state = rc.borrow();
                    pending_plan(&state, &reply.result)
                };
                log::event(
                    "shelf-shown",
                    shown_event(
                        "shelf.commit",
                        reply.rev,
                        &reply.result,
                        held,
                        commits,
                        0,
                    ),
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
                log_failure("shelf-commit-failed", &failure);
                render(&rc);
            }
        }
    });
}

fn pending_plan(state: &Ui, shelf: &Shelf) -> (bool, bool) {
    let Some(pending) = shelf.pending.as_ref() else {
        return (false, false);
    };
    let id = pending.selection_id.as_str();
    let in_use = state.pointer_inside || state.open.is_some() || state.extension_focused;
    let held_already = state.attempted_pending.as_deref() == Some(id);
    let commits = !in_use && !held_already && !state.pending_inflight;
    // A pending selection is held while the shelf is in use, or once the
    // shelf has already held it; it is never committed merely because the
    // pointer leaves. "Show it" is the explicit commit.
    (shelf.pending.is_some() && !commits, commits)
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
        if state.pending_inflight {
            state.held = Some(pending);
            return;
        }
        if state.in_use() {
            state.held = Some(pending);
            state.attempted_pending = Some(id);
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

fn too_long(text: &str, max: usize) -> bool {
    text.chars().count() > max
}

/// The shelf's own checks on what it is about to draw: schema bounds and the
/// rule that rewritten headlines and summaries come together or not at all.
fn validate_shelf(shelf: &Shelf) -> Result<(), String> {
    if let Some(launch) = &shelf.first_launch {
        if launch.interests.len() > 12 {
            return Err("first-launch block of the wrong type".to_owned());
        }
        if launch.interests.iter().any(|interest| too_long(interest, 40)) {
            return Err("first-launch block of the wrong type".to_owned());
        }
    }
    if let Some(selection) = &shelf.selection {
        if selection.rows.is_empty() || selection.rows.len() > MAX_ROWS {
            return Err("selection has no rows or too many".to_owned());
        }
        for (index, row) in selection.rows.iter().enumerate() {
            if too_long(&row.topic, 40)
                || too_long(&row.subject, 60)
                || row.neighbour_of.as_deref().is_some_and(|text| too_long(text, 40))
                || too_long(&row.source.name, 80)
            {
                return Err(format!("row {index} has text longer than the schema allows"));
            }
            if too_long(&row.headline_original, 300) {
                return Err(format!("row {index} has a headline longer than the schema allows"));
            }
            if row.headline_rewritten.as_deref().is_some_and(|text| too_long(text, 200))
                || row.summary.as_deref().is_some_and(|text| too_long(text, 1200))
                || row.opening_lines.as_deref().is_some_and(|text| too_long(text, 600))
                || too_long(&row.why.text, 160)
            {
                return Err(format!("row {index} has text longer than the schema allows"));
            }
            if row.headline_rewritten.is_some() != row.summary.is_some() {
                return Err(format!("row {index} has half of its AI text"));
            }
        }
    }
    Ok(())
}

fn load(ui: &Rc<RefCell<Ui>>) {
    let (client, epoch) = {
        let Ok(mut state) = ui.try_borrow_mut() else { return };
        let Some(client) = state.client.clone() else { return };
        state.load_epoch += 1;
        (client, state.load_epoch)
    };
    let started = std::time::Instant::now();
    let rc = Rc::clone(ui);
    glib::spawn_future_local(async move {
        let result = match client.shelf().await {
            Ok(reply) => match validate_shelf(&reply.result) {
                Ok(()) => Ok(reply),
                Err(why) => Err(Failure::new(Code::Unreadable, format!("shelf.get: refused: {why}"))),
            },
            Err(failure) => Err(failure),
        };
        let elapsed_ms = started.elapsed().as_millis().min(u128::from(u64::MAX)) as u64;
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
                        "state": state_code(&reply.result.status.state),
                        "selection": reply.result.selection.as_ref().map(|s| s.id.as_str().to_owned()),
                        "pending": reply.result.pending.as_ref().map(|p| p.selection_id.as_str().to_owned()),
                    }),
                );
                let (held, commits) = {
                    let mut state = rc.borrow_mut();
                    state.connected = true;
                    set_shelf_state(&mut state, reply.result.clone());
                    pending_plan(&state, &reply.result)
                };
                log::event(
                    "shelf-shown",
                    shown_event(
                        "shelf.get",
                        reply.rev,
                        &reply.result,
                        held,
                        commits,
                        elapsed_ms,
                    ),
                );
                render(&rc);
                after_load(&rc);
            }
            Err(failure) => {
                log_failure("shelf-load-failed", &failure);
                if failure.code == Code::Transport {
                    if let Ok(mut state) = rc.try_borrow_mut() {
                        state.connected = false;
                    }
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

/// Stored topic codes that read differently in plain text.
fn topic_label(topic: &str) -> String {
    if topic.eq_ignore_ascii_case("ai") {
        "AI".to_owned()
    } else {
        topic.to_owned()
    }
}

fn feedback_confirmation(result: &doc::Feedback) -> String {
    match result.scope {
        doc::Scope::Difficulty => match result.detail.as_ref() {
            Some(doc::Difficulty::TooBasic) => "too basic for me".to_owned(),
            Some(doc::Difficulty::TooAdvanced) => "too advanced for me".to_owned(),
            None if result.direction == doc::Direction::More => "at this difficulty".to_owned(),
            None => "less at this difficulty".to_owned(),
        },
        scope => {
            let direction = if result.direction == doc::Direction::More {
                "more"
            } else {
                "less"
            };
            let raw = result.name.as_deref().unwrap_or("");
            let name = if scope == doc::Scope::Topic {
                topic_label(raw)
            } else {
                raw.to_owned()
            };
            format!("{direction} {name}")
        }
    }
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
                let confirmation = feedback_confirmation(&reply.result);
                log::event(
                    "feedback-result",
                    json!({
                        "article": article.as_str(),
                        "feedback": reply.result.feedback_id.as_str(),
                        "confirmation": confirmation,
                    }),
                );
                {
                    let mut state = rc.borrow_mut();
                    state.feedback_done = Some((index, reply.result.feedback_id, confirmation));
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
            Err(failure) => {
                log_failure("feedback-undo-result", &failure);
                if failure.code == Code::NotFound {
                    if let Ok(mut state) = rc.try_borrow_mut() {
                        state.feedback_done = None;
                    }
                    render(&rc);
                }
            }
        }
    });
}

fn edge_name(edge: &doc::Edge) -> &'static str {
    match edge {
        doc::Edge::Left => "left",
        doc::Edge::Right => "right",
    }
}

pub fn current_edge(ui: &Rc<RefCell<Ui>>) -> doc::Edge {
    ui.try_borrow()
        .map(|state| state.edge.clone())
        .unwrap_or(doc::Edge::Right)
}

fn update_theme_state(state: &mut Ui) -> bool {
    let ink = ink_for(&state.appearance, state.system_dark);
    let reduced = desktop_reduced_motion(state.desktop_settings.as_ref());
    let mut changed = false;
    if state.is_ink != ink {
        state.is_ink = ink;
        state.provider.load_from_string(&stylesheet(ink));
        changed = true;
    }
    if state.reduced_motion != reduced {
        state.reduced_motion = reduced;
        changed = true;
    }
    changed
}

fn refresh_appearance(ui: &Rc<RefCell<Ui>>) {
    let (changed, theme, edge, reduced) = {
        let Ok(mut state) = ui.try_borrow_mut() else { return };
        state.system_dark = system_is_dark(state.desktop_settings.as_ref());
        let changed = update_theme_state(&mut state);
        (
            changed,
            if state.is_ink { "ink" } else { "paper" },
            edge_name(&state.edge),
            state.reduced_motion,
        )
    };
    if changed {
        log::event(
            "appearance-changed",
            json!({"theme": theme, "edge": edge, "reducedMotion": reduced}),
        );
        render(ui);
    }
}

fn load_settings(ui: &Rc<RefCell<Ui>>) {
    let client = {
        let Ok(state) = ui.try_borrow() else { return };
        let Some(client) = state.client.clone() else { return };
        client
    };
    let rc = Rc::clone(ui);
    glib::spawn_future_local(async move {
        match client.settings().await {
            Ok(reply) => {
                let (edge_changed, edge, theme, reduced, connection) = {
                    let Ok(mut state) = rc.try_borrow_mut() else { return };
                    let old_edge = state.edge.clone();
                    state.appearance = reply.result.reader.appearance.clone();
                    state.edge = reply.result.general.shelf_edge.clone();
                    state.settings = Some(reply.result);
                    state.system_dark = system_is_dark(state.desktop_settings.as_ref());
                    update_theme_state(&mut state);
                    (
                        old_edge != state.edge,
                        edge_name(&state.edge),
                        if state.is_ink { "ink" } else { "paper" },
                        state.reduced_motion,
                        state.connection.clone(),
                    )
                };
                log::event(
                    "settings-loaded",
                    json!({"theme": theme, "edge": edge, "reducedMotion": reduced}),
                );
                if edge_changed {
                    if let Some(connection) = connection {
                        let _ = connection.emit_signal(
                            None,
                            ipc::SHELF_PATH,
                            "invalid.sill.Sill.Shelf1",
                            "EdgeChanged",
                            Some(&glib::Variant::from(edge)),
                        );
                    }
                }
                render(&rc);
            }
            Err(failure) => log_failure("settings-load-failed", &failure),
        }
    });
}

fn focus_initial_row(ui: &Rc<RefCell<Ui>>) {
    let head = {
        let Ok(mut state) = ui.try_borrow_mut() else { return };
        if state.initial_focus_done {
            return;
        }
        if focused_widget(&state).is_some() {
            state.initial_focus_done = true;
            return;
        }
        let Some(index) = first_visible_row(&state) else { return };
        state.initial_focus_done = true;
        Some(state.rows[index].head.clone())
    };
    if let Some(head) = head {
        head.grab_focus();
    }
}

fn focus_shortcut_row(ui: &Rc<RefCell<Ui>>) {
    let head = {
        let Ok(mut state) = ui.try_borrow_mut() else { return };
        if state.pointer_inside || focused_row(&state).is_some() {
            state.shortcut_focus_pending = false;
            return;
        }
        let Some(index) = first_visible_row(&state) else {
            state.shortcut_focus_pending = true;
            return;
        };
        state.shortcut_focus_pending = false;
        state.rows[index].head.clone()
    };
    head.grab_focus();
}

pub fn handle_command(ui: &Rc<RefCell<Ui>>, command: ipc::Command) {
    match command {
        ipc::Command::Show => {
            let mut presented = false;
            {
                let Ok(mut state) = ui.try_borrow_mut() else { return };
                if !state.shown {
                    state.shown = true;
                    state.plate.set_visible(true);
                    state.window.set_default_size(380, -1);
                    state.window.set_opacity(1.0);
                    state.window.queue_resize();
                    presented = true;
                }
            }
            if presented {
                log::event("presented", json!({}));
            }
            focus_initial_row(ui);
            if ui
                .try_borrow()
                .map(|state| state.pointer_inside)
                .unwrap_or(false)
            {
                mark_seen(ui, "pointer");
            }
            schedule_layout(ui);
        }
        ipc::Command::Looked => {
            if let Ok(mut state) = ui.try_borrow_mut() {
                state.extension_focused = true;
            }
            log::event("looked", json!({"source": "extension"}));
            focus_initial_row(ui);
            focus_shortcut_row(ui);
            mark_seen(ui, "extension");
        }
        ipc::Command::FocusLost => {
            if let Ok(mut state) = ui.try_borrow_mut() {
                state.extension_focused = false;
            }
            log::event("focus-lost", json!({}));
            sync_row_changes(ui);
            check_pending(ui);
        }
        ipc::Command::Quit => {
            log::event("quit-asked", json!({}));
            if let Ok(state) = ui.try_borrow() {
                state.app.quit();
            }
        }
    }
}

pub fn attach_service(ui: &Rc<RefCell<Ui>>, connection: &gio::DBusConnection) {
    let rc = Rc::clone(ui);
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
    {
        let Ok(mut state) = rc.try_borrow_mut() else { return };
        state.client = Some(Rc::clone(&client));
        state.watch = Some(watch);
        state.connection = Some(connection.clone());
    }
    load_settings(&rc);
    load(&rc);
}

fn on_service_event(ui: &Rc<RefCell<Ui>>, event: Event) {
    match event {
        Event::Up => {
            log::event("service-available", json!({}));
            if let Ok(mut state) = ui.try_borrow_mut() {
                state.connected = true;
            }
            load_settings(ui);
            load(ui);
        }
        Event::Down => {
            log::event("service-unavailable", json!({}));
            if let Ok(mut state) = ui.try_borrow_mut() {
                state.connected = false;
            }
            render(ui);
        }
        Event::Changed(change) => {
            log::event("service-changed", json!({"changed": format!("{change:?}")}));
            if change.settings {
                load_settings(ui);
            }
            load(ui);
        }
    }
}

fn hhmm_time(time: Option<&doc::Time>) -> Option<String> {
    let parsed = glib::DateTime::from_iso8601(time?.as_str(), None).ok()?;
    let local = parsed.to_local().ok()?;
    let hour = local.hour();
    let minute = local.minute();
    let (hour, suffix) = if hour == 0 {
        (12, "am")
    } else if hour < 12 {
        (hour, "am")
    } else if hour == 12 {
        (12, "pm")
    } else {
        (hour - 12, "pm")
    };
    Some(format!("{hour}:{minute:02} {suffix}"))
}

fn updated_header(status: &doc::Status) -> String {
    hhmm_time(status.updated_at.as_ref())
        .map(|time| format!("Updated {time}"))
        .unwrap_or_else(|| "Updated".to_owned())
}

fn model_display(id: &str) -> &str {
    match id {
        "beam-contributor" => "Beam Contributor",
        "glyph-cluster" => "Glyph Cluster",
        other => other,
    }
}

fn summaries_off_cause(status: &doc::Status) -> Option<String> {
    let primary = model_display(&status.models[0].model);
    let fallback = model_display(&status.models[1].model);
    match (&status.models[0].state, &status.models[1].state) {
        (doc::ModelState::SignedOut, doc::ModelState::SignedOut) => {
            Some(format!("{primary} and {fallback} are signed out."))
        }
        (doc::ModelState::Missing, doc::ModelState::Missing) => {
            Some(format!("{primary} and {fallback} were not found."))
        }
        (doc::ModelState::SignedOut, doc::ModelState::Missing) => {
            Some(format!("{primary} is signed out and {fallback} was not found."))
        }
        (doc::ModelState::Missing, doc::ModelState::SignedOut) => {
            Some(format!("{primary} was not found and {fallback} is signed out."))
        }
        _ => None,
    }
}

fn summaries_off_line(status: &doc::Status) -> String {
    match summaries_off_cause(status) {
        Some(cause) => format!("{cause} Summaries are off. Original articles still open."),
        None => "Summaries are off. Original articles still open.".to_owned(),
    }
}

fn word_number(value: u32) -> String {
    match value {
        0 => "zero".to_owned(),
        1 => "one".to_owned(),
        2 => "two".to_owned(),
        3 => "three".to_owned(),
        4 => "four".to_owned(),
        5 => "five".to_owned(),
        6 => "six".to_owned(),
        7 => "seven".to_owned(),
        8 => "eight".to_owned(),
        other => other.to_string(),
    }
}

fn capitalize_first(text: &str) -> String {
    let mut chars = text.chars();
    match chars.next() {
        Some(first) => first.to_ascii_uppercase().to_string() + chars.as_str(),
        None => String::new(),
    }
}

fn preparing_line(status: &doc::Status) -> String {
    let Some(preparing) = status.preparing.as_ref() else {
        return "Preparing a new selection. This one stays until it is ready.".to_owned();
    };
    let waiting = preparing.total.saturating_sub(preparing.ready);
    if waiting == 0 {
        return format!("All {} articles open now.", word_number(preparing.total));
    }
    let summary = if waiting == 1 { "summary is" } else { "summaries are" };
    let articles = if preparing.total == 1 { "article opens" } else { "articles open" };
    format!(
        "{} {summary} still being prepared. All {} {articles} now.",
        capitalize_first(&word_number(waiting)),
        word_number(preparing.total)
    )
}

fn header_line(status: &doc::Status) -> (String, bool) {
    match status.state {
        State::FirstLaunch => ("First update".to_owned(), true),
        State::FirstLaunchOffline => ("Not updated yet".to_owned(), false),
        State::Preparing => {
            if let Some(preparing) = status.preparing.as_ref() {
                let waiting = preparing.total.saturating_sub(preparing.ready);
                (format!("Preparing {waiting} of {}", preparing.total), true)
            } else if status.updating {
                ("Updating".to_owned(), true)
            } else {
                ("Preparing".to_owned(), true)
            }
        }
        State::UpToDate => {
            if status.updating {
                ("Updating".to_owned(), true)
            } else {
                (updated_header(status), false)
            }
        }
        State::NewSelectionReady => {
            if status.updating {
                ("Updating".to_owned(), true)
            } else {
                (updated_header(status), false)
            }
        }
 State::NoNewArticles => {
 if status.updating {
 ("Updating".to_owned(), true)
 } else {
 (
 hhmm_time(status.checked_at.as_ref())
 .map(|time| format!("Checked {time}"))
 .unwrap_or_else(|| "Checked".to_owned()),
 false,
 )
 }
 }
        State::Offline => ("Offline".to_owned(), false),
        State::ProcessingLimit => (updated_header(status), false),
        State::UpdateFailed => (updated_header(status), false),
        State::SummariesOff => (updated_header(status), false),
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
        State::UpToDate => {
            if status.updating {
                (preparing_line(status), StateAction::None)
            } else {
                (
                    hhmm_time(status.next_update_at.as_ref())
                        .map(|time| format!("Next update around {time}."))
                        .unwrap_or_else(|| "Next update soon.".to_owned()),
                    StateAction::None,
                )
            }
        }
        State::NewSelectionReady => ("A new selection is ready.".to_owned(), StateAction::None),
        State::NoNewArticles => {
            if status.updating {
                (preparing_line(status), StateAction::None)
            } else {
                (
                    hhmm_time(status.updated_at.as_ref())
                        .map(|time| format!("Nothing new since {time}. Still showing the earlier selection."))
                        .unwrap_or_else(|| "Nothing new since the last selection. Still showing the earlier selection.".to_owned()),
                    StateAction::None,
                )
            }
        }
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
        State::UpdateFailed => {
            let text = match (
                hhmm_time(status.failed_update_at.as_ref()),
                hhmm_time(status.next_update_at.as_ref()),
            ) {
                (Some(failed), Some(next)) => format!(
                    "The {failed} update did not finish. Sill will try again around {next}."
                ),
                (None, Some(next)) => format!(
                    "The update did not finish. Sill will try again around {next}."
                ),
                _ => "The update did not finish. Sill will try again soon.".to_owned(),
            };
            (text, StateAction::TryNow)
        }
        State::Preparing => (preparing_line(status), StateAction::None),
        State::SummariesOff => (summaries_off_line(status), StateAction::SignInHelp),
    }
}

 fn different_hint(shelf: &Shelf) -> String {
 if !shelf.different.enabled {
 return match shelf.different.hint {
 doc::Hint::WaitForPreparing => "Available once these are prepared.".to_owned(),
 doc::Hint::Offline => "Offline. Saved articles still open.".to_owned(),
 doc::Hint::LimitReached => "Today's update limit is reached.".to_owned(),
 doc::Hint::SavedUnread | doc::Hint::PreparesNew | doc::Hint::None => {
 "Available once these are prepared.".to_owned()
 }
 };
    }
    match shelf.different.hint {
        doc::Hint::SavedUnread => format!(
            "{} saved, unread.",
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
            log::event(
                "drawn",
                json!({
                    "connected": state.connected,
                    "state": null,
                    "selection": null,
                    "pending": null,
                    "rows": 0,
                    "rowsVisible": 0,
                    "first": null,
                    "written": 0,
                    "kept": 0,
                    "newMarkers": 0,
                    "aiSummaries": 0,
                    "open": null,
                    "firstLaunch": false,
                    "showIt": false,
                    "differentEnabled": false,
                    "footer": state.footer_status.text().to_string(),
                    "header": state.header_meta.text().to_string(),
                    "action": null,
                    "theme": if state.is_ink { "ink" } else { "paper" },
                    "edge": edge_name(&state.edge),
                    "reducedMotion": state.reduced_motion,
                    "heldRows": 0,
                }),
            );
            schedule_layout(ui);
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
        state.first_interests.set_text(&interests_sentence(&launch.interests));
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
    let mut open = state.open;
    if let Some(index) = open {
        if rows.get(index).is_none_or(|row| row.state.hidden) {
            open = None;
            state.open = None;
            state.feedback_menu = None;
        }
    }
    let feedback_menu = state.feedback_menu;
    let feedback_done = state.feedback_done.clone();
    let summaries_on = shelf.status.summaries == doc::Summaries::On;
    let show_why = state
        .settings
        .as_ref()
        .map(|settings| settings.interests.show_why)
        .unwrap_or(true);
    let visible_count = if first_launch { 0 } else { rows.len().min(MAX_ROWS) };
    for index in 0..MAX_ROWS {
        let row_widgets = state.rows[index].clone();
        if index >= visible_count {
            row_widgets.root.set_visible(false);
            row_widgets.top.set_visible(false);
            row_widgets.gone.set_visible(false);
            row_widgets.summary.set_visible(false);
            clear_box(&row_widgets.summary);
            state.presented[index] = None;
            state.pending_rows[index] = None;
            continue;
        }
        let row = &rows[index];
        row_widgets.root.set_visible(true);
        if row.state.hidden {
            row_widgets.top.set_visible(false);
            row_widgets.gone.set_visible(true);
            row_widgets.summary.set_visible(false);
            clear_box(&row_widgets.summary);
            state.presented[index] = None;
            state.pending_rows[index] = None;
            continue;
        }
        row_widgets.top.set_visible(true);
        row_widgets.gone.set_visible(false);
        row_widgets.dot.set_visible(row.state.new);
        row_widgets.meta_label.set_text(&meta_text(row));
        clear_box(&row_widgets.tags_box);
        for tag in tags_for(row, summaries_on) {
            let label = gtk::Label::builder()
                .label(tag)
                .wrap(false)
                .css_classes(["sill-tag"])
                .build();
            row_widgets.tags_box.append(&label);
        }
        sync_row(&mut state, index, row, open);
        let ai = row_is_ai(row);
        let disclosure = if ai { "Quick summary" } else { "Opening lines" };
        row_widgets.disc.set_tooltip_text(Some(disclosure));
        row_widgets.disc.update_property(&[gtk::accessible::Property::Label(disclosure)]);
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
                show_why,
                summaries_on,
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

    let why_line = shelf
        .selection
        .as_ref()
        .and_then(|selection| selection.rows.first())
        .map(|row| row.why.text.clone())
        .filter(|text| !text.is_empty());
    let (status_text, action) = footer_line(&shelf.status.state, &shelf);
    let status_text = if !state.connected {
        "Sill is not running. The last selection is still shown.".to_owned()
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
    state.different_button.set_label("Refresh");
    state.different_button.set_visible(!first_launch);
    let different_sensitive = shelf.different.enabled && !first_launch && !state.refresh_inflight;
    state.different_button.set_sensitive(different_sensitive);
    let hint = different_hint(&shelf);
    if hint.is_empty() {
        state.different_button.set_tooltip_text(None);
    } else {
        state.different_button.set_tooltip_text(Some(&hint));
    }
    state.footer_hint.set_text(if first_launch { "" } else { &hint });
    let new_markers = if first_launch {
        0
    } else {
        rows.iter()
            .take(visible_count)
            .filter(|row| !row.state.hidden && row.state.new)
            .count()
    };
    let ai_summaries = if first_launch {
        0
    } else {
        rows.iter()
            .take(visible_count)
            .filter(|row| !row.state.hidden && row_is_ai(row))
            .count()
    };
    let held_rows = state
        .pending_rows
        .iter()
        .filter(|pending| pending.is_some())
        .count();
    let hidden_rows = rows
        .iter()
        .take(visible_count)
        .filter(|row| row.state.hidden)
        .count();
    let theme = if state.is_ink { "ink" } else { "paper" };
    let edge = edge_name(&state.edge);
    let reduced_motion = state.reduced_motion;
    let initial_head = if state.shown && !first_launch
        && (state.shortcut_focus_pending
            || (!state.initial_focus_done && focused_widget(&state).is_none()))
    {
        first_visible_row(&state).map(|index| {
            state.initial_focus_done = true;
            state.shortcut_focus_pending = false;
            state.rows[index].head.clone()
        })
    } else {
        None
    };
    log::event(
        "drawn",
        json!({
            "connected": state.connected,
            "state": state_code(&shelf.status.state),
            "selection": shelf.selection.as_ref().map(|s| s.id.as_str().to_owned()),
            "pending": shelf.pending.as_ref().map(|p| p.selection_id.as_str().to_owned()),
            "rows": rows.len(),
            "rowsVisible": visible_count,
            "hidden": hidden_rows,
            "first": first_row_text(&shelf),
            "written": written_count(&shelf),
            "kept": kept_count(&shelf),
            "newMarkers": new_markers,
            "aiSummaries": ai_summaries,
            "open": open,
            "openKind": open.and_then(|index| rows.get(index)).map(|row| {
                if row_is_ai(row) {
                    "quick_summary"
                } else if row.opening_lines.is_some() {
                    "opening_lines"
                } else {
                    "no_text"
                }
            }),
            "rowTags": rows
                .iter()
                .take(visible_count)
                .map(|row| tags_for(row, summaries_on))
                .collect::<Vec<_>>(),
            "firstLaunch": first_launch,
            "showIt": state.show_it_button.is_visible(),
            "differentEnabled": shelf.different.enabled,
            "differentSensitive": different_sensitive,
            "differentHint": hint,
            "footer": status_text,
            "header": header_text,
            "action": action_label,
            "read": first_row_text(&shelf).map(|_| "row".to_owned()),
            "why": why_line,
            "theme": theme,
            "edge": edge,
            "reducedMotion": reduced_motion,
            "heldRows": held_rows,
        }),
    );
    drop(state);
    if let Some(head) = initial_head {
        head.grab_focus();
    }
    schedule_layout(ui);
}

fn widget_center(
    widget: &gtk::Widget,
    window: &gtk::ApplicationWindow,
) -> Option<[f64; 2]> {
    if !widget.is_mapped() {
        return None;
    }
    let bounds = widget.compute_bounds(window)?;
    Some([
        bounds.x() as f64 + bounds.width() as f64 / 2.0,
        bounds.y() as f64 + bounds.height() as f64 / 2.0,
    ])
}

fn button_label_text(widget: &gtk::Widget) -> Option<String> {
    if let Some(label) = widget.downcast_ref::<gtk::Label>() {
        let text = label.text();
        if !text.is_empty() {
            return Some(text.to_string());
        }
    }
    let mut child = widget.first_child();
    while let Some(next) = child {
        if let Some(text) = button_label_text(&next) {
            return Some(text);
        }
        child = next.next_sibling();
    }
    None
}

fn collect_buttons(
    widget: &gtk::Widget,
    window: &gtk::ApplicationWindow,
    buttons: &mut serde_json::Map<String, serde_json::Value>,
) {
    if let Some(button) = widget.downcast_ref::<gtk::Button>() {
        let label = button
            .label()
            .map(|text| text.to_string())
            .or_else(|| button_label_text(button.upcast_ref()));
        if let Some(label) = label {
            if let Some(center) = widget_center(widget, window) {
                buttons.insert(label, json!(center));
            }
        }
    }
    let mut child = widget.first_child();
    while let Some(next) = child {
        collect_buttons(&next, window, buttons);
        child = next.next_sibling();
    }
}

fn report_layout(ui: &Rc<RefCell<Ui>>) {
    let Ok(state) = ui.try_borrow() else { return };
    if !state.shown || !state.plate.is_mapped() {
        return;
    }
    let mut buttons = serde_json::Map::new();
    collect_buttons(state.plate.upcast_ref(), &state.window, &mut buttons);
    let visible_count = if state.first_box.is_visible() {
        0
    } else {
        visible_row_count(&state)
    };
    let mut rows = Vec::new();
    for row in state.rows.iter().take(visible_count) {
        rows.push(json!({
            "head": widget_center(row.head.upcast_ref(), &state.window),
            "disc": widget_center(row.disc.upcast_ref(), &state.window),
            "undo": widget_center(row.undo_hide.upcast_ref(), &state.window),
            "hidden": row.gone.is_visible(),
        }));
    }
    let read = rows
        .iter()
        .find(|row| row.get("head").is_some_and(|head| !head.is_null()))
        .and_then(|row| row.get("head"))
        .cloned();
    let read_no_token = read.clone();
    let show_it = widget_center(state.show_it_button.upcast_ref(), &state.window);
    let mut layout = json!({
        "buttons": buttons,
        "rows": rows,
        "open": state.open,
        "keep": buttons.get("Keep").or_else(|| buttons.get("Kept")).cloned(),
        "refresh": buttons.get("Refresh").cloned(),
        "different": buttons.get("Refresh").cloned(),
        "library": buttons.get("Library").cloned(),
        "settings": buttons.get("Settings").cloned(),
        "hide": buttons.get("Hide").cloned(),
        "more": buttons.get("More").cloned(),
        "less": buttons.get("Less").cloned(),
        "undo": buttons.get("Undo").cloned(),
    });
    if let Some(read) = read {
        layout["read"] = read;
    }
    if let Some(read_no_token) = read_no_token {
        layout["readNoToken"] = read_no_token;
    }
    if let Some(why) = state
        .shelf
        .as_ref()
        .and_then(|shelf| shelf.selection.as_ref())
        .and_then(|selection| selection.rows.first())
        .map(|row| row.why.text.clone())
    {
        layout["why"] = json!(why);
    }
    if let Some(show_it) = show_it {
        layout["showIt"] = json!(show_it);
    }
    log::event("layout", layout);
}

fn schedule_layout(ui: &Rc<RefCell<Ui>>) {
    let weak = Rc::downgrade(ui);
    glib::timeout_add_local_once(std::time::Duration::from_millis(80), move || {
        if let Some(ui) = weak.upgrade() {
            report_layout(&ui);
        }
    });
}

fn relative_age(time: Option<&doc::Time>) -> Option<String> {
    let published = glib::DateTime::from_iso8601(time?.as_str(), None).ok()?;
    let now = glib::DateTime::now_local().ok()?;
    let seconds = now.to_unix().saturating_sub(published.to_unix()).max(0);
    let hours = ((seconds + 3_599) / 3_600).max(1);
    if hours < 24 {
        Some(format!("{hours}h"))
    } else {
        Some(format!("{}d", hours / 24))
    }
}

fn meta_text(row: &doc::Row) -> String {
    let topic = row.topic.to_uppercase();
    let source = &row.source.name;
    if row.kind == doc::Kind::Primer {
        format!("{topic} · {source}")
    } else if let Some(age) = relative_age(row.published_at.as_ref()) {
        format!("{topic} · {source} · {age}")
    } else {
        format!("{topic} · {source}")
    }
}

fn interests_sentence(interests: &[String]) -> String {
    let list = match interests {
        [] => "your interests".to_owned(),
        [one] => one.clone(),
        [one, two] => format!("{one} and {two}"),
        many => {
            let (last, rest) = many.split_last().expect("at least three interests");
            format!("{} and {last}", rest.join(", "))
        }
    };
    format!("The first selection draws on {list}.")
}

fn tags_for(row: &doc::Row, summaries_on: bool) -> Vec<&'static str> {
    let mut tags = Vec::new();
    if row.prepared == doc::Prepared::Waiting && summaries_on {
        tags.push("Preparing");
    }
    if row.kind == doc::Kind::Primer {
        tags.push("Primer");
    }
    if row.access == doc::Access::Partial {
        tags.push("Excerpt only");
    }
    if row.state.kept {
        tags.push("Kept");
    }
    tags
}

fn build_summary(
    ui: &Rc<RefCell<Ui>>,
    container: &gtk::Box,
    index: usize,
    row: &doc::Row,
    show_why: bool,
    summaries_on: bool,
    feedback_menu: Option<bool>,
    feedback_done: Option<(doc::Id, String)>,
) {
    let ai = row_is_ai(row);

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
                .css_classes(["sill-summary-text"])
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
            .css_classes(["sill-source-excerpt"])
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
    if row.prepared == doc::Prepared::Waiting && summaries_on {
        let waiting = gtk::Label::builder()
            .label("The summary is still being prepared.")
            .xalign(0.0)
            .css_classes(["sill-why"])
            .build();
        container.append(&waiting);
    }

    if show_why {
        let why = gtk::Label::builder()
            .label(format!("Why this: {}", row.why.text))
            .xalign(0.0)
            .wrap(true)
            .wrap_mode(gtk::pango::WrapMode::WordChar)
            .css_classes(["sill-why"])
            .build();
        container.append(&why);
    }

    if ai && row.headline_original != row.headline_rewritten.as_deref().unwrap_or("") {
        let original_box = gtk::Box::builder()
            .orientation(gtk::Orientation::Vertical)
            .spacing(2)
            .build();
        let caption = gtk::Label::builder()
            .label("Original headline:")
            .xalign(0.0)
            .css_classes(["sill-original"])
            .build();
        let original = gtk::Label::builder()
            .label(&row.headline_original)
            .xalign(0.0)
            .wrap(true)
            .wrap_mode(gtk::pango::WrapMode::WordChar)
            .css_classes(["sill-original-headline"])
            .build();
        original_box.append(&caption);
        original_box.append(&original);
        container.append(&original_box);
    }

    let actions = gtk::Box::builder()
        .orientation(gtk::Orientation::Horizontal)
        .spacing(4)
        .build();
    let read = gtk::Button::builder()
        .label("Read")
        .tooltip_text("Read (Enter)")
        .css_classes(["sill-button", "sill-primary"])
        .build();
    let rc = Rc::clone(ui);
    read.connect_clicked(move |_| on_read(&rc, index));
    actions.append(&read);
    let more = gtk::Button::builder()
        .label("More")
        .tooltip_text("More (+)")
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
        .tooltip_text("Less (-)")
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
        .tooltip_text("Keep (B)")
        .css_classes(if row.state.kept {
            vec!["sill-button", "sill-keep-on"]
        } else {
            vec!["sill-button"]
        })
        .build();
    let keep_child = gtk::Box::builder()
        .orientation(gtk::Orientation::Horizontal)
        .spacing(6)
        .build();
    let keep_icon = gtk::Image::from_icon_name(if row.state.kept {
        "starred-symbolic"
    } else {
        "non-starred-symbolic"
    });
    keep_icon.add_css_class("sill-keep-image");
    let keep_label = gtk::Label::new(Some(if row.state.kept { "Kept" } else { "Keep" }));
    keep_child.append(&keep_icon);
    keep_child.append(&keep_label);
    keep.set_child(Some(&keep_child));
    keep.update_property(&[gtk::accessible::Property::Label(if row.state.kept {
        "Kept"
    } else {
        "Keep"
    })]);
    let rc = Rc::clone(ui);
    keep.connect_clicked(move |_| keep_row(&rc, index));
    actions.append(&keep);
    let hide = gtk::Button::builder()
        .label("Hide")
        .tooltip_text("Hide (X)")
        .css_classes(["sill-button"])
        .build();
    let rc = Rc::clone(ui);
    hide.connect_clicked(move |_| hide_row(&rc, index));
    actions.append(&hide);
    container.append(&actions);

    if let Some(more) = feedback_menu {
        let picker = gtk::FlowBox::builder()
            .selection_mode(gtk::SelectionMode::None)
            .max_children_per_line(2)
            .column_spacing(6)
            .row_spacing(4)
            .css_classes(["sill-chooser"])
            .build();
        let heading = gtk::Label::builder()
            .label(if more { "More of what?" } else { "Less of what?" })
            .xalign(0.0)
            .css_classes(["sill-meta"])
            .build();
        container.append(&heading);
        let choices: Vec<(doc::Chip, String)> = if more {
            vec![
                (doc::Chip::MoreTopic, topic_label(&row.topic)),
                (doc::Chip::MoreSubject, row.subject.clone()),
                (doc::Chip::MoreSource, row.source.name.clone()),
                (doc::Chip::MoreDifficulty, "This difficulty".to_owned()),
            ]
        } else {
            vec![
                (doc::Chip::LessTopic, topic_label(&row.topic)),
                (doc::Chip::LessSubject, row.subject.clone()),
                (doc::Chip::LessSource, row.source.name.clone()),
                (doc::Chip::TooBasic, "Too basic".to_owned()),
                (doc::Chip::TooAdvanced, "Too advanced".to_owned()),
            ]
        };
        for (chip, label) in choices {
            let button = gtk::Button::builder()
                .label(&label)
                .css_classes(["sill-chip"])
                .build();
            let rc = Rc::clone(ui);
            let text = label.clone();
            button.connect_clicked(move |_| feedback_pick(&rc, index, chip, text.clone()));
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

fn state_code(state: &State) -> String {
    serde_json::to_value(state)
        .ok()
        .and_then(|value| value.as_str().map(str::to_owned))
        .unwrap_or_else(|| format!("{state:?}"))
}

fn failure_code(failure: &Failure) -> &'static str {
    match failure.code {
        Code::UnsupportedVersion => "unsupported_version",
        Code::UnknownMethod => "unknown_method",
        Code::InvalidParams => "invalid_params",
        Code::NotFound => "not_found",
        Code::Conflict => "conflict",
        Code::NotPending => "not_pending",
        Code::LimitReached => "limit_reached",
        Code::Offline => "offline",
        Code::Busy => "busy",
        Code::TooLarge => "too_large",
        Code::Internal => "internal",
        Code::Transport => "transport",
        Code::Unreadable => {
            let message = &failure.message;
            if message.contains("answers for profile") {
                "wrong_profile"
            } else if message.contains("over the bound") {
                "too_large"
            } else if message.contains("a response in version") {
                "unsupported_version"
            } else if message.contains("refused:") {
                "bad_document"
            } else {
                "bad_response"
            }
        }
    }
}

fn result_bytes(shelf: &Shelf) -> u64 {
    let rows = shelf
        .selection
        .as_ref()
        .map(|selection| {
            selection
                .rows
                .iter()
                .map(|row| {
                    row.headline_original.len()
                        + row.headline_rewritten.as_deref().map(str::len).unwrap_or(0)
                        + row.summary.as_deref().map(str::len).unwrap_or(0)
                        + row.why.text.len()
                        + row.source.name.len()
                        + row.topic.len()
                })
                .sum::<usize>()
        })
        .unwrap_or(0);
    rows as u64 + 1
}

fn displayed_headline(row: &doc::Row) -> String {
    if row_is_ai(row) {
        row.headline_rewritten
            .clone()
            .unwrap_or_else(|| row.headline_original.clone())
    } else {
        row.headline_original.clone()
    }
}

fn first_row_text(shelf: &Shelf) -> Option<String> {
    shelf
        .selection
        .as_ref()
        .and_then(|selection| {
            selection
                .rows
                .iter()
                .find(|row| !row.state.hidden)
                .or_else(|| selection.rows.first())
        })
        .map(displayed_headline)
}

fn written_count(shelf: &Shelf) -> usize {
    shelf
        .selection
        .as_ref()
        .map(|selection| {
            selection
                .rows
                .iter()
                .filter(|row| row_is_ai(row))
                .count()
        })
        .unwrap_or(0)
}

fn kept_count(shelf: &Shelf) -> usize {
    shelf
        .selection
        .as_ref()
        .map(|selection| selection.rows.iter().filter(|row| row.state.kept).count())
        .unwrap_or(0)
}

fn shown_event(
    method: &str,
    rev: u64,
    shelf: &Shelf,
    held: bool,
    commits: bool,
    ms: u64,
) -> serde_json::Value {
    let bytes = result_bytes(shelf);
    json!({
        "method": method,
        "rev": rev,
        "bytes": bytes,
        "ms": ms,
        "state": state_code(&shelf.status.state),
        "selection": shelf.selection.as_ref().map(|s| s.id.as_str().to_owned()),
        "pending": shelf.pending.as_ref().map(|p| p.selection_id.as_str().to_owned()),
        "rows": shelf.selection.as_ref().map(|s| s.rows.len()).unwrap_or(0),
        "first": first_row_text(shelf),
        "rowTags": shelf
            .selection
            .as_ref()
            .map(|selection| {
                selection
                    .rows
                    .iter()
                    .map(|row| tags_for(row, shelf.status.summaries == doc::Summaries::On))
                    .collect::<Vec<_>>()
            })
            .unwrap_or_default(),
        "written": written_count(shelf),
        "kept": kept_count(shelf),
        "held": held,
        "commits": commits,
    })
}

fn log_failure(event: &str, failure: &Failure) {
    log::event(
        event,
        json!({
            "code": failure_code(failure),
            "message": failure.message,
        }),
    );
}
