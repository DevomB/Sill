//! The reader page: an embeddable GTK/libadwaita widget plus the state and
//! asynchronous I/O behind it. Every service call runs on the GLib main
//! context as a future; nothing blocks the UI thread.
use std::cell::{Cell, RefCell};
use std::collections::HashMap;
use std::rc::{Rc, Weak};

use adw::prelude::*;
use gtk::gdk;
use gtk::gio;
use gtk::glib;
use gtk::{Align, Orientation};

use sill_client::doc::{Alternative, Appearance, Article, Block, Change, Deeper, Id, Settings};
use sill_client::envelope::Code;
use sill_client::{Client, bus};

use crate::fonts;
use crate::motion;
use crate::model::{self, Headline};
use crate::prose::{self, Palette, Prose, TermEvent, TermMark};
use crate::tokens::{self, Colors};

/// What the host asks the reader to open. `nav` is the current selection (or
/// library list) the previous and next buttons walk; `index` is where
/// `article` sits in it. An empty or mismatched list falls back to the single
/// article.
#[derive(Clone, Debug)]
pub struct Open {
    pub article: Id,
    pub nav: Vec<Id>,
    pub index: usize,
    pub from_library: bool,
}

impl Open {
    pub fn single(article: Id, from_library: bool) -> Self {
        Self { nav: vec![article.clone()], article, index: 0, from_library }
    }
}

/// What the host wants done when the reader asks to leave. The defaults do
/// nothing, which suits an embedded view without a library or search.
#[derive(Clone)]
pub struct Callbacks {
    pub on_close: Rc<dyn Fn()>,
    pub on_library: Rc<dyn Fn()>,
    pub on_search: Rc<dyn Fn()>,
}

impl Default for Callbacks {
    fn default() -> Self {
        Self { on_close: Rc::new(|| {}), on_library: Rc::new(|| {}), on_search: Rc::new(|| {}) }
    }
}

#[derive(Clone)]
struct Nav {
    ids: Vec<Id>,
    index: usize,
}

#[derive(Clone, Copy)]
struct Prefs {
    appearance: Appearance,
    text_scale: f64,
    notes_shown: bool,
}

impl Default for Prefs {
    fn default() -> Self {
        Self { appearance: Appearance::System, text_scale: 1.0, notes_shown: true }
    }
}

#[derive(Clone, Copy, PartialEq)]
enum Theme {
    Ink,
    Paper,
}

impl Theme {
    fn class(self) -> &'static str {
        match self {
            Theme::Ink => "sill-ink",
            Theme::Paper => "sill-paper",
        }
    }
}

fn palette(theme: Theme) -> Palette {
    let c = match theme {
        Theme::Ink => tokens::ink(),
        Theme::Paper => tokens::paper(),
    };
    Palette { note: tokens::rgb(c.note), note_soft: tokens::rgb(c.note_soft) }
}

/// The public handle to the reader view.
#[derive(Clone)]
pub struct ReaderPage {
    inner: Rc<Inner>,
}

impl ReaderPage {
    pub fn new(client: Rc<Client<bus::Session>>, callbacks: Callbacks) -> Self {
        Self::new_with_mode(client, callbacks, true)
    }

    /// A page embedded in the shell window, whose titlebar owns the single
    /// window close control. The embedded header suppresses libadwaita's
    /// window buttons and draws no close button of its own.
    pub fn embedded(client: Rc<Client<bus::Session>>, callbacks: Callbacks) -> Self {
        Self::new_with_mode(client, callbacks, false)
    }

    fn new_with_mode(client: Rc<Client<bus::Session>>, callbacks: Callbacks, standalone: bool) -> Self {
        fonts::install();
        let root = adw::BreakpointBin::new();
        root.set_size_request(360, 400);
        root.set_hexpand(true);
        root.set_vexpand(true);
        root.set_focusable(true);
        root.add_css_class("rd-root");

        let header = adw::HeaderBar::new();
        header.add_css_class("rd-bar");
        if !standalone {
            header.set_show_start_title_buttons(false);
            header.set_show_end_title_buttons(false);
        } else {
            // The standalone window carries one OS close control; the
            // embedded window suppresses window buttons entirely.
            header.set_decoration_layout(Some(":close"));
        }

        let back_btn = gtk::Button::new();
        let back_box = gtk::Box::new(Orientation::Horizontal, 4);
        back_box.append(&gtk::Image::from_icon_name("go-previous-symbolic"));
        let back_label = gtk::Label::new(Some("Library"));
        back_box.append(&back_label);
        back_btn.set_child(Some(&back_box));
        back_btn.add_css_class("rd-ghost");
        back_btn.set_tooltip_text(Some("Back to the library"));
        back_btn.update_property(&[gtk::accessible::Property::Label("Back to the library")]);
        back_btn.set_visible(false);

        let prev_btn = icon_button("go-previous-symbolic", "Previous article (K)");
        let next_btn = icon_button("go-next-symbolic", "Next article (J)");
        let title = gtk::Label::new(None);
        title.add_css_class("rd-bar-title");
        title.set_ellipsize(gtk::pango::EllipsizeMode::End);
        title.set_max_width_chars(30);
        header.set_title_widget(Some(&title));

        let notes_btn = gtk::ToggleButton::new();
        notes_btn.add_css_class("rd-toggle");
        notes_btn.set_child(Some(&labeled_icon("view-list-symbolic", "Notes on")));
        notes_btn.set_tooltip_text(Some("Notes on or off (N)"));
        notes_btn.update_property(&[gtk::accessible::Property::Label("Notes on or off (N)")]);
        notes_btn.set_visible(false);

        let keep_btn = gtk::ToggleButton::new();
        keep_btn.add_css_class("rd-toggle");
        keep_btn.add_css_class("rd-keep");
        keep_btn.set_child(Some(&labeled_icon("non-starred-symbolic", "Keep")));
        keep_btn.set_tooltip_text(Some("Keep or remove from Kept (B)"));
        keep_btn.update_property(&[gtk::accessible::Property::Label("Keep or remove from Kept (B)")]);
        keep_btn.set_sensitive(false);

        // A plain Button plus a Popover keeps the palette menu working in
        // minimal GTK/Broadway displays where MenuButton can be fragile.
        let appearance_btn = gtk::Button::new();
        appearance_btn.set_child(Some(&appearance_child("Paper", false)));
        appearance_btn.add_css_class("rd-ghost");
        appearance_btn.add_css_class("rd-appearance");
        appearance_btn.set_tooltip_text(Some("Appearance"));
        appearance_btn.update_property(&[gtk::accessible::Property::Label("Appearance")]);
        let appearance_popover = gtk::Popover::new();
        appearance_popover.set_has_arrow(true);
        appearance_popover.set_autohide(true);
        appearance_popover.add_css_class("rd-root");
        appearance_popover.add_css_class("rd-popover");
        let appearance_list = gtk::Box::new(Orientation::Vertical, 4);
        appearance_list.set_hexpand(true);
        appearance_list.set_width_request(184);
        appearance_popover.set_child(Some(&appearance_list));
        appearance_popover.set_parent(&appearance_btn);
        appearance_popover.set_pointing_to(Some(&gdk::Rectangle::new(
            0,
            0,
            appearance_btn.width(),
            appearance_btn.height(),
        )));

        let original_btn = gtk::Button::new();
        original_btn.set_child(Some(&labeled_icon_with_trailing("document-open-symbolic", "Original", true)));
        original_btn.add_css_class("rd-ghost");
        original_btn.set_tooltip_text(Some("Open the original in a browser (O)"));
        original_btn.update_property(&[gtk::accessible::Property::Label("Open the original in a browser (O)")]);
        original_btn.set_sensitive(false);

        // In standalone dev mode the application window owns the single OS
        // close control; the embedded mode suppresses libadwaita's window
        // buttons as well. Esc remains the reader's close/dismiss shortcut.
        let close_btn = icon_button("window-close-symbolic", "Close reader (Esc)");
        close_btn.set_visible(false);

        header.pack_start(&back_btn);
        header.pack_start(&prev_btn);
        header.pack_start(&next_btn);
        header.pack_end(&original_btn);
        header.pack_end(&appearance_btn);
        header.pack_end(&keep_btn);
        header.pack_end(&notes_btn);

        let clamp = adw::Clamp::new();
        clamp.set_maximum_size(640);
        clamp.set_tightening_threshold(640);
        clamp.set_margin_top(48);
        clamp.set_margin_bottom(64);
        clamp.set_margin_start(32);
        clamp.set_margin_end(32);

        let scroller = gtk::ScrolledWindow::new();
        scroller.set_policy(gtk::PolicyType::Never, gtk::PolicyType::Automatic);
        scroller.set_child(Some(&clamp));
        scroller.set_hexpand(true);
        scroller.set_vexpand(true);
        scroller.add_css_class("rd-scroll");
        scroller.set_focusable(true);

        let toolbar = adw::ToolbarView::new();
        toolbar.add_top_bar(&header);
        toolbar.set_content(Some(&scroller));
        root.set_child(Some(&toolbar));

        let inner = Rc::new(Inner {
            me: RefCell::new(Weak::new()),
            client,
            callbacks,
            root: root.clone(),
            bar: header.clone(),
            clamp,
            scroller,
            back_btn,
            back_label,
            prev_btn,
            next_btn,
            title,
            notes_btn,
            keep_btn,
            appearance_btn,
            appearance_popover,
            appearance_list,
            appearance_buttons: RefCell::new(Vec::new()),
            original_btn,
            close_btn,
            article: RefCell::new(None),
            prefs: RefCell::new(Prefs::default()),
            theme: Cell::new(Theme::Ink),
            nav: RefCell::new(Nav { ids: Vec::new(), index: 0 }),
            generation: Cell::new(0),
            reached: Cell::new(false),
            narrow: Cell::new(false),
            compact: Cell::new(false),
            syncing: Cell::new(false),
            notes_on: Cell::new(true),
            active_term: RefCell::new(None),
            focused_prose: RefCell::new(None),
            focused_term: RefCell::new(None),
            proses: RefCell::new(Vec::new()),
            cards: RefCell::new(HashMap::new()),
            notes_cells: RefCell::new(Vec::new()),
            orig_label: RefCell::new(None),
            popover: RefCell::new(None),
            style: RefCell::new(None),
            closed: Cell::new(false),
            closing: Cell::new(false),
            keep_serial: Cell::new(0),
            dark_handler: RefCell::new(None),
            motion_watcher: RefCell::new(None),
            display: RefCell::new(None),
        });
        *inner.me.borrow_mut() = Rc::downgrade(&inner);

        inner.apply_theme();
        inner.apply_css();
        inner.wire();

        inner.show_status(None, "Choose an article from the library to start reading.");
        inner.start_settings();
        inner.apply_theme();

        let page = Self { inner };
        let breakpoint = adw::Breakpoint::new(adw::BreakpointCondition::new_length(
            adw::BreakpointConditionLengthType::MaxWidth,
            900.0,
            adw::LengthUnit::Px,
        ));
        let weak = Rc::downgrade(&page.inner);
        breakpoint.connect_apply(move |_| {
            if let Some(inner) = weak.upgrade() {
                sync_breakpoint(&inner);
            }
        });
        let weak = Rc::downgrade(&page.inner);
        breakpoint.connect_unapply(move |_| {
            if let Some(inner) = weak.upgrade() {
                sync_breakpoint(&inner);
            }
        });
        // AdwBreakpointBin keeps only one breakpoint active. Both callbacks
        // derive the view state from the current allocation, so the compact
        // header threshold works even when the narrow breakpoint is the one
        // that gets picked.
        let compact = adw::Breakpoint::new(adw::BreakpointCondition::new_length(
            adw::BreakpointConditionLengthType::MaxWidth,
            720.0,
            adw::LengthUnit::Px,
        ));
        let weak = Rc::downgrade(&page.inner);
        compact.connect_apply(move |_| {
            if let Some(inner) = weak.upgrade() {
                sync_breakpoint(&inner);
            }
        });
        let weak = Rc::downgrade(&page.inner);
        compact.connect_unapply(move |_| {
            if let Some(inner) = weak.upgrade() {
                sync_breakpoint(&inner);
            }
        });
        root.add_breakpoint(breakpoint);
        root.add_breakpoint(compact);
        page
    }

    /// The widget the host puts in its window.
    pub fn widget(&self) -> &adw::BreakpointBin {
        &self.inner.root
    }

    /// Show an article. `open.nav` bounds previous and next.
    pub fn open(&self, open: Open) {
        self.inner.open(open);
    }

    /// Ask the view to pick up the reader settings again (for example after
    /// the settings window closes).
    pub fn reload_settings(&self) {
        self.inner.start_settings();
    }

    /// Release display-level resources held by this page (stylesheet and
    /// theme subscriptions). Hosts may call this before dropping the widget;
    /// the widget's destroy handler also calls it, and repeated calls are safe.
    pub fn dispose(&self) {
        self.inner.shutdown();
    }

    /// Restore keyboard focus to the reader after the host has shown its
    /// page again (for example when closing Settings). Focuses the scroll
    /// container if the page is already mapped, otherwise the root; leaving
    /// focus on a hidden or closed overlay would make Esc and the reader
    /// shortcuts unreachable.
    pub fn focus(&self) {
        let inner = &self.inner;
        if inner.closed.get() {
            return;
        }
        inner.focus();
    }
}

struct Inner {
    me: RefCell<Weak<Inner>>,
    client: Rc<Client<bus::Session>>,
    callbacks: Callbacks,
    root: adw::BreakpointBin,
    bar: adw::HeaderBar,
    clamp: adw::Clamp,
    scroller: gtk::ScrolledWindow,
    back_btn: gtk::Button,
    back_label: gtk::Label,
    prev_btn: gtk::Button,
    next_btn: gtk::Button,
    title: gtk::Label,
    notes_btn: gtk::ToggleButton,
    keep_btn: gtk::ToggleButton,
    appearance_btn: gtk::Button,
    appearance_popover: gtk::Popover,
    appearance_list: gtk::Box,
    appearance_buttons: RefCell<Vec<(Appearance, gtk::Button)>>,
    original_btn: gtk::Button,
    close_btn: gtk::Button,
    article: RefCell<Option<Article>>,
    prefs: RefCell<Prefs>,
    theme: Cell<Theme>,
    nav: RefCell<Nav>,
    generation: Cell<u64>,
    reached: Cell<bool>,
    narrow: Cell<bool>,
    compact: Cell<bool>,
    syncing: Cell<bool>,
    notes_on: Cell<bool>,
    active_term: RefCell<Option<String>>,
    focused_prose: RefCell<Option<Prose>>,
    focused_term: RefCell<Option<String>>,
    proses: RefCell<Vec<Prose>>,
    cards: RefCell<HashMap<String, gtk::Box>>,
    notes_cells: RefCell<Vec<gtk::Box>>,
    orig_label: RefCell<Option<gtk::Label>>,
    popover: RefCell<Option<gtk::Popover>>,
    style: RefCell<Option<gtk::CssProvider>>,
    closed: Cell<bool>,
    closing: Cell<bool>,
    keep_serial: Cell<u64>,
    /// (inner, signal-handler id) for display-owned subscriptions. They are
    /// disconnected in `shutdown`, not leaked per reader open/close cycle.
    dark_handler: RefCell<Option<(Weak<Inner>, glib::SignalHandlerId)>>,
    motion_watcher: RefCell<Option<motion::Watcher>>,
    display: RefCell<Option<gdk::Display>>,
}

fn sync_breakpoint(inner: &Inner) {
    let width = inner.root.width();
    if width > 0 {
        inner.set_narrow(width <= 900);
        inner.set_compact(width <= 720);
    }
}

impl Inner {
    fn weak(&self) -> Weak<Inner> {
        self.me.borrow().clone()
    }

    fn wire(self: &Rc<Self>) {
        let w = self.weak();
        self.back_btn.connect_clicked(move |_| {
            if let Some(inner) = w.upgrade() {
                inner.leave_to_library();
            }
        });
        let w = self.weak();
        self.close_btn.connect_clicked(move |_| {
            if let Some(inner) = w.upgrade() {
                inner.close_now();
            }
        });
        let w = self.weak();
        self.prev_btn.connect_clicked(move |_| {
            if let Some(inner) = w.upgrade() {
                inner.step(-1);
            }
        });
        let w = self.weak();
        self.next_btn.connect_clicked(move |_| {
            if let Some(inner) = w.upgrade() {
                inner.step(1);
            }
        });
        let w = self.weak();
        self.notes_btn.connect_toggled(move |button| {
            if let Some(inner) = w.upgrade() {
                if inner.syncing.get() {
                    return;
                }
                inner.set_notes_shown(button.is_active(), true);
            }
        });
        let w = self.weak();
        self.keep_btn.connect_toggled(move |button| {
            if let Some(inner) = w.upgrade() {
                if inner.syncing.get() {
                    return;
                }
                inner.set_keep(button.is_active());
            }
        });
        let w = self.weak();
        self.original_btn.connect_clicked(move |_| {
            if let Some(inner) = w.upgrade() {
                inner.open_original();
            }
        });
        let w = self.weak();
        self.appearance_btn.connect_clicked(move |button| {
            if let Some(inner) = w.upgrade() {
                if inner.appearance_popover.is_visible() {
                    inner.appearance_popover.popdown();
                } else {
                    inner.appearance_popover.set_pointing_to(Some(&gdk::Rectangle::new(
                        0,
                        0,
                        button.width(),
                        button.height(),
                    )));
                    inner.appearance_popover.popup();
                }
            }
        });
        let w = self.weak();
        self.appearance_popover.connect_closed(move |_| {
            if let Some(inner) = w.upgrade() {
                if inner.appearance_list.has_focus() {
                    inner.root.grab_focus();
                }
            }
        });

        // Keyboard shortcuts on the page root so the host window's own keys stay its own.
        let w = self.weak();
        let keys = gtk::EventControllerKey::new();
        keys.connect_key_pressed(move |_, keyval, _, state| {
            let Some(inner) = w.upgrade() else { return glib::Propagation::Proceed };
            inner.on_key(keyval, state)
        });
        self.root.add_controller(keys);
        // A widget may be embedded, unrealized, or created for a closed shell;
        // release process-global subscriptions with the widget itself.
        let w = self.weak();
        self.root.connect_destroy(move |_| {
            if let Some(inner) = w.upgrade() {
                inner.shutdown();
            }
        });
        // Keep keyboard focus inside the page when it is shown/remapped;
        // this is a no-op if a child already owns focus or if the host has
        // not switched the page in yet.
        let w = self.weak();
        self.root.connect_map(move |_| {
            if let Some(inner) = w.upgrade() {
                if !inner.children_have_focus() {
                    inner.focus();
                }
            }
        });

        let w = self.weak();
        let vadj = self.scroller.vadjustment();
        vadj.connect_value_changed(move |adj| {
            if let Some(inner) = w.upgrade() {
                inner.check_end(adj.upper(), adj.value(), adj.page_size());
            }
        });

        // Follow the system theme when appearance is System.
        let w = self.weak();
        let handler = self.weak();
        let id = adw::StyleManager::default().connect_dark_notify(move |_| {
            if let Some(inner) = w.upgrade() {
                if matches!(inner.prefs.borrow().appearance, Appearance::System) {
                    inner.apply_theme();
                }
            }
        });
        *self.dark_handler.borrow_mut() = Some((handler, id));

        let weak = self.weak();
        let (watcher, reduced_motion) = motion::Watcher::watch(move |reduced| {
            if let Some(inner) = weak.upgrade() {
                inner.apply_motion(reduced);
            }
        });
        *self.motion_watcher.borrow_mut() = Some(watcher);
        self.apply_motion(reduced_motion);
    }

    /// Mirror the desktop's reduced-motion setting into the toolkit (so
    /// popover, switch and CSS animations stay instant) and into the reader's
    /// own inertial scrolling.
    fn apply_motion(&self, reduced_motion: bool) {
        motion::sync_toolkit(reduced_motion);
        motion::apply_scroller(&self.scroller, reduced_motion);
    }

    /// Release display- and process-level resources when the reader widget
    /// is unrealized or its host disposes it. Disconnects the theme and
    /// display subscriptions, removes the reader stylesheet and pops any
    /// transient note menu, so repeated open/close cycles leave no
    /// accumulating handlers, providers or referenced displays behind.
    /// Safe to call more than once.
    pub(crate) fn shutdown(&self) {
        if self.closed.replace(true) {
            return;
        }
        self.close_popover();
        self.appearance_popover.popdown();
        while let Some(child) = self.appearance_list.first_child() {
            self.appearance_list.remove(&child);
        }
        self.appearance_buttons.borrow_mut().clear();
        self.proses.borrow_mut().clear();
        self.cards.borrow_mut().clear();
        self.notes_cells.borrow_mut().clear();
        *self.focused_prose.borrow_mut() = None;
        *self.focused_term.borrow_mut() = None;
        *self.active_term.borrow_mut() = None;
        *self.orig_label.borrow_mut() = None;
        *self.article.borrow_mut() = None;
        if let Some((_, id)) = self.dark_handler.borrow_mut().take() {
            adw::StyleManager::default().disconnect(id);
        }
        if let Some(watcher) = self.motion_watcher.borrow_mut().take() {
            drop(watcher);
        }
        let display = self.display.borrow_mut().take().or_else(gdk::Display::default);
        if let (Some(display), Some(old)) = (display, self.style.borrow_mut().take()) {
            gtk::style_context_remove_provider_for_display(&display, &old);
        }
    }

    fn start_settings(&self) {
        if self.closed.get() {
            return;
        }
        let weak = self.weak();
        let client = self.client.clone();
        glib::spawn_future_local(async move {
            match client.settings().await {
                Ok(reply) => {
                    if let Some(inner) = weak.upgrade() {
                        if !inner.closed.get() {
                            inner.apply_settings(reply.result);
                        }
                    }
                }
                Err(failure) => {
                    eprintln!("reader: settings.get failed: code={:?} message={}", failure.code, failure.message);
                }
            }
        });
    }

    fn apply_settings(&self, settings: Settings) {
        let prefs = Prefs {
            appearance: settings.reader.appearance,
            text_scale: settings.reader.text_scale.clamp(0.8, 1.6),
            notes_shown: settings.reader.notes_shown,
        };
        *self.prefs.borrow_mut() = prefs;
        self.notes_on.set(prefs.notes_shown);
        self.apply_theme();
        self.apply_css();
        self.sync_notes_button();
        if self.article.borrow().as_ref().is_some_and(|a| a.ai.is_some()) {
            self.render(true);
        }
    }

    fn persist(&self, change: Change) {
        let client = self.client.clone();
        glib::spawn_future_local(async move {
            if let Err(failure) = client.set(&[change]).await {
                eprintln!("reader: settings.set failed: code={:?} message={}", failure.code, failure.message);
            }
        });
    }

    fn open(&self, open: Open) {
        if self.closed.get() {
            return;
        }
        self.closing.set(false);
        let mut nav = Nav { ids: open.nav, index: open.index };
        if nav.ids.is_empty() || nav.index >= nav.ids.len() || nav.ids[nav.index] != open.article {
            match nav.ids.iter().position(|id| *id == open.article) {
                Some(found) => nav.index = found,
                None => {
                    nav.ids = vec![open.article.clone()];
                    nav.index = 0;
                }
            }
        }
        *self.nav.borrow_mut() = nav;
        self.back_btn.set_visible(open.from_library);
        self.close_popover();
        self.load(open.article);
        self.update_nav_buttons();
        self.focus();
    }

    fn step(&self, delta: i32) {
        let (ids, index) = {
            let nav = self.nav.borrow();
            (nav.ids.clone(), nav.index as i32 + delta)
        };
        if index < 0 || index as usize >= ids.len() {
            return;
        }
        self.nav.borrow_mut().index = index as usize;
        self.update_nav_buttons();
        self.load(ids[index as usize].clone());
    }

    fn open_in_place(&self, id: Id) {
        {
            let mut nav = self.nav.borrow_mut();
            let index = nav.index;
            if let Some(slot) = nav.ids.get_mut(index) {
                *slot = id.clone();
            }
        }
        self.close_popover();
        self.load(id);
    }

    fn update_nav_buttons(&self) {
        let nav = self.nav.borrow();
        self.prev_btn.set_sensitive(nav.index > 0);
        self.next_btn.set_sensitive(nav.index + 1 < nav.ids.len());
    }

    fn load(&self, id: Id) {
        if self.closed.get() {
            return;
        }
        let generation = self.generation.get() + 1;
        self.generation.set(generation);
        self.reached.set(false);
        self.close_popover();
        *self.active_term.borrow_mut() = None;
        *self.focused_prose.borrow_mut() = None;
        *self.focused_term.borrow_mut() = None;
        *self.article.borrow_mut() = None;
        self.proses.borrow_mut().clear();
        self.cards.borrow_mut().clear();
        self.notes_cells.borrow_mut().clear();
        *self.orig_label.borrow_mut() = None;
        self.notes_btn.set_visible(false);
        self.keep_btn.set_sensitive(false);
        self.original_btn.set_sensitive(false);
        self.title.set_text("");
        self.show_status(None, "Opening…");

        let weak = self.weak();
        let client = self.client.clone();
        let opened_client = self.client.clone();
        let wanted = id.clone();
        glib::spawn_future_local(async move {
            let result = match client
                .call::<serde_json::Value>("article.get", serde_json::json!({"id": wanted.as_str()}))
                .await
            {
                Ok(reply) => model::decode_article(reply.result),
                Err(failure) => Err(failure),
            };
            let Some(inner) = weak.upgrade() else { return };
            if inner.generation.get() != generation {
                return;
            }
            match result {
                Ok(article) => {
                    *inner.article.borrow_mut() = Some(article);
                    inner.render(false);
                    inner.after_loaded();
                    let opened_id = wanted.clone();
                    glib::spawn_future_local(async move {
                        if let Err(failure) = opened_client.opened(&opened_id).await {
                            eprintln!(
                                "reader: article.opened failed: code={:?} message={}",
                                failure.code, failure.message
                            );
                        }
                    });
                }
                Err(failure) => {
                    eprintln!("reader: article.get failed: code={:?} message={}", failure.code, failure.message);
                    inner.show_error(failure.code);
                    inner.update_nav_buttons();
                }
            }
        });
    }

    fn after_loaded(&self) {
        let Some(article) = self.article.borrow().clone() else { return };
        self.title.set_text(&article.source.name);
        let has_ai = article.ai.is_some();
        self.notes_btn.set_visible(has_ai);
        self.keep_btn.set_sensitive(true);
        self.original_btn.set_sensitive(true);
        self.sync_keep_button(article.state.kept);
        self.sync_notes_button();
        self.update_nav_buttons();
        self.focus();
        self.schedule_end_check();
    }

    fn show_error(&self, code: Code) {
        let (title, body) = match code {
            Code::NotFound => ("This article could not be opened", "It is no longer saved."),
            Code::Transport => ("This article could not be opened", "Sill's service is not running or did not answer."),
            Code::Offline => ("This article could not be opened", "Sill is offline and could not load it."),
            Code::Unreadable | Code::UnsupportedVersion => {
                ("This article could not be opened", "Sill could not read what the service sent.")
            }
            _ => ("This article could not be opened", "Something went wrong while reading it."),
        };
        self.show_status(Some(title), body);
    }

    fn show_status(&self, title: Option<&str>, body: &str) {
        let boxv = gtk::Box::new(Orientation::Vertical, 8);
        boxv.set_halign(Align::Center);
        boxv.set_valign(Align::Start);
        boxv.set_margin_top(48);
        if let Some(title) = title {
            let title_label = gtk::Label::new(Some(title));
            title_label.add_css_class("rd-error-title");
            title_label.set_wrap(true);
            title_label.set_justify(gtk::Justification::Center);
            boxv.append(&title_label);
        }
        let body_label = gtk::Label::new(Some(body));
        body_label.add_css_class("rd-status");
        body_label.set_wrap(true);
        body_label.set_justify(gtk::Justification::Center);
        body_label.set_max_width_chars(48);
        boxv.append(&body_label);
        self.clamp.set_child(Some(&boxv));
        self.clamp.set_maximum_size(640);
        self.clamp.set_tightening_threshold(640);
    }

    fn notes_active(&self) -> bool {
        self.notes_on.get() && self.article.borrow().as_ref().is_some_and(|a| a.ai.is_some())
    }

    fn sync_keep_button(&self, kept: bool) {
        let label = if kept { "Kept" } else { "Keep" };
        self.syncing.set(true);
        self.keep_btn.set_active(kept);
        let icon = if kept { "starred-symbolic" } else { "non-starred-symbolic" };
        self.keep_btn.set_child(Some(&self.toggle_child(icon, label)));
        self.keep_btn.set_tooltip_text(Some(if kept { "Remove from Kept (B)" } else { "Keep (B)" }));
        self.syncing.set(false);
    }

    fn sync_notes_button(&self) {
        let on = self.notes_on.get();
        let label = if on { "Notes on" } else { "Notes off" };
        self.syncing.set(true);
        self.notes_btn.set_active(on);
        self.notes_btn.set_child(Some(&self.toggle_child("view-list-symbolic", label)));
        self.syncing.set(false);
    }

    fn toggle_child(&self, icon: &str, label: &str) -> gtk::Widget {
        if self.compact.get() { compact_icon(icon).upcast() } else { labeled_icon(icon, label).upcast() }
    }

    fn set_compact(&self, compact: bool) {
        if self.compact.get() == compact {
            return;
        }
        self.compact.set(compact);
        self.bar.remove_css_class("rd-compact");
        if compact {
            self.bar.add_css_class("rd-compact");
        }
        self.back_label.set_visible(!compact);
        self.update_original_button();
        self.update_appearance_button();
        self.sync_notes_button();
        let kept = self.article.borrow().as_ref().is_some_and(|article| article.state.kept);
        self.sync_keep_button(kept);
    }

    fn update_original_button(&self) {
        let child: gtk::Widget = if self.compact.get() {
            compact_icon("document-open-symbolic").upcast()
        } else {
            labeled_icon_with_trailing("document-open-symbolic", "Original", true).upcast()
        };
        self.original_btn.set_child(Some(&child));
    }

    fn update_appearance_button(&self) {
        let label = appearance_label(self.prefs.borrow().appearance);
        self.appearance_btn.set_child(Some(&appearance_child(label, self.compact.get())));
        self.appearance_btn.set_tooltip_text(Some(&format!("Appearance: {label}")));
        self.appearance_btn.update_property(&[gtk::accessible::Property::Label(&format!("Appearance: {label}"))]);
    }

    fn set_notes_shown(&self, on: bool, persist: bool) {
        let Some(article) = self.article.borrow().clone() else { return };
        if article.ai.is_none() {
            self.sync_notes_button();
            return;
        }
        self.notes_on.set(on);
        self.prefs.borrow_mut().notes_shown = on;
        self.sync_notes_button();
        self.close_popover();
        *self.active_term.borrow_mut() = None;
        *self.focused_prose.borrow_mut() = None;
        *self.focused_term.borrow_mut() = None;
        self.render(true);
        if persist {
            self.persist(Change::NotesShown(on));
        }
    }

    fn set_keep(&self, kept: bool) {
        let Some(article) = self.article.borrow().clone() else {
            self.keep_btn.set_sensitive(false);
            return;
        };
        let generation = self.generation.get();
        let serial = self.keep_serial.get().wrapping_add(1);
        self.keep_serial.set(serial);
        {
            let mut slot = self.article.borrow_mut();
            if let Some(current) = slot.as_mut() {
                current.state.kept = kept;
            }
        }
        self.sync_keep_button(kept);
        let weak = self.weak();
        let client = self.client.clone();
        let id = article.id.clone();
        glib::spawn_future_local(async move {
            match client.keep(&id, kept).await {
                Ok(reply) => {
                    if let Some(inner) = weak.upgrade() {
                        if inner.generation.get() == generation && inner.keep_serial.get() == serial {
                            let mut slot = inner.article.borrow_mut();
                            if let Some(current) = slot.as_mut() {
                                current.state = reply.result.state;
                                let actual = current.state.kept;
                                drop(slot);
                                inner.sync_keep_button(actual);
                            }
                        }
                    }
                }
                Err(failure) => {
                    eprintln!("reader: article.set failed: code={:?} message={}", failure.code, failure.message);
                    if let Some(inner) = weak.upgrade() {
                        if inner.generation.get() == generation && inner.keep_serial.get() == serial {
                            let mut slot = inner.article.borrow_mut();
                            if let Some(current) = slot.as_mut() {
                                current.state.kept = !kept;
                                let actual = current.state.kept;
                                drop(slot);
                                inner.sync_keep_button(actual);
                            }
                        }
                    }
                }
            }
        });
    }

    fn open_original(&self) {
        let Some(article) = self.article.borrow().clone() else { return };
        self.open_url(article.url.as_str());
    }

    fn open_url(&self, url: &str) {
        if !(url.starts_with("https://") || url.starts_with("http://")) {
            return;
        }
        let launcher = gtk::UriLauncher::new(url);
        let parent = self.root.root().and_downcast::<gtk::Window>();
        launcher.launch(parent.as_ref(), None::<&gio::Cancellable>, move |result| {
            if let Err(error) = result {
                eprintln!("reader: could not open link: {error}");
            }
        });
    }

    fn scale_by(&self, delta: f64) {
        let current = self.prefs.borrow().text_scale;
        let next = ((current * 10.0).round() / 10.0 + delta).clamp(0.8, 1.6);
        if (next - current).abs() < 0.001 {
            return;
        }
        self.prefs.borrow_mut().text_scale = next;
        self.apply_css();
        self.persist(Change::TextScale(next));
    }

    fn set_appearance(&self, appearance: Appearance) {
        let changed = self.prefs.borrow().appearance != appearance;
        self.prefs.borrow_mut().appearance = appearance;
        self.apply_theme();
        self.appearance_popover.popdown();
        if changed {
            self.persist(Change::Appearance(appearance));
        }
    }

    fn rebuild_appearance_menu(&self) {
        while let Some(child) = self.appearance_list.first_child() {
            self.appearance_list.remove(&child);
        }
        self.appearance_buttons.borrow_mut().clear();
        let current = self.prefs.borrow().appearance;
        let choices = [(Appearance::System, "Follow system"), (Appearance::Ink, "Ink"), (Appearance::Paper, "Paper")];
        for (value, label) in choices {
            let button = gtk::Button::new();
            button.add_css_class("rd-appearance-row");
            button.set_halign(Align::Fill);
            let selected = value == current;
            if selected {
                button.add_css_class("is-selected");
            }
            let row = gtk::Box::new(Orientation::Horizontal, 8);
            row.set_hexpand(true);
            if let Some(theme) = match value {
                Appearance::Ink => Some(Theme::Ink),
                Appearance::Paper => Some(Theme::Paper),
                Appearance::System => None,
            } {
                let swatch = gtk::Box::new(Orientation::Vertical, 0);
                swatch.set_size_request(16, 16);
                swatch.set_valign(Align::Center);
                swatch.add_css_class("rd-swatch");
                swatch.add_css_class(match theme {
                    Theme::Ink => "rd-swatch-ink",
                    Theme::Paper => "rd-swatch-paper",
                });
                row.append(&swatch);
            }
            let text = gtk::Label::new(Some(label));
            text.set_xalign(0.0);
            text.set_hexpand(true);
            row.append(&text);
            let mark = gtk::Label::new(Some(if selected { "●" } else { "" }));
            mark.set_width_chars(1);
            mark.set_xalign(1.0);
            mark.add_css_class("rd-appearance-mark");
            row.append(&mark);
            button.set_child(Some(&row));
            button.set_tooltip_text(Some(label));
            button.update_property(&[gtk::accessible::Property::Label(label)]);
            let weak = self.weak();
            button.connect_clicked(move |_| {
                if let Some(inner) = weak.upgrade() {
                    inner.set_appearance(value);
                }
            });
            self.appearance_list.append(&button);
            self.appearance_buttons.borrow_mut().push((value, button));
        }
    }

    fn apply_theme(&self) {
        let system_dark = adw::StyleManager::default().is_dark();
        let theme = match self.prefs.borrow().appearance {
            Appearance::Ink => Theme::Ink,
            Appearance::Paper => Theme::Paper,
            Appearance::System => {
                if system_dark {
                    Theme::Ink
                } else {
                    Theme::Paper
                }
            }
        };
        self.theme.set(theme);
        self.root.remove_css_class("sill-ink");
        self.root.remove_css_class("sill-paper");
        self.root.add_css_class(theme.class());
        self.appearance_popover.remove_css_class("sill-ink");
        self.appearance_popover.remove_css_class("sill-paper");
        self.appearance_popover.add_css_class(theme.class());
        for prose in self.proses.borrow().iter() {
            prose.set_palette(palette(theme));
        }
        self.update_orig_markup();
        self.update_appearance_button();
        self.rebuild_appearance_menu();
    }

    fn theme_colors(&self) -> Colors {
        match self.theme.get() {
            Theme::Ink => tokens::ink(),
            Theme::Paper => tokens::paper(),
        }
    }

    fn update_orig_markup(&self) {
        let Some(label) = self.orig_label.borrow().as_ref().cloned() else { return };
        let Some(article) = self.article.borrow().clone() else { return };
        let colors = self.theme_colors();
        let (text, muted) = (colors.text, colors.muted);
        let original = prose::escape(&article.headline_original);
        let markup = format!(
            "Original headline: <span foreground=\"{text}\"><i>{original}</i></span> <span foreground=\"{muted}\">· headline rewritten by AI</span>"
        );
        label.set_markup(&markup);
    }

    fn apply_css(&self) {
        if self.closed.get() {
            return;
        }
        let Some(display) = gdk::Display::default() else { return };
        let scale = self.prefs.borrow().text_scale;
        let provider = gtk::CssProvider::new();
        provider.load_from_string(&css(scale));
        gtk::style_context_add_provider_for_display(&display, &provider, gtk::STYLE_PROVIDER_PRIORITY_APPLICATION);
        if let Some(old) = self.style.borrow_mut().replace(provider) {
            gtk::style_context_remove_provider_for_display(&display, &old);
        }
        // Keep the display reference until shutdown so a closed page can
        // still remove its provider even if the default display changes.
        *self.display.borrow_mut() = Some(display);
    }

    fn set_narrow(&self, narrow: bool) {
        if self.narrow.get() == narrow {
            return;
        }
        self.narrow.set(narrow);
        for cell in self.notes_cells.borrow().iter() {
            cell.set_visible(!narrow);
        }
        self.size_column();
        if narrow {
            // A term that had keyboard focus keeps it while the margin folds;
            // show its note in the popover so the focused term stays legible.
            let key = self.active_term.borrow().clone();
            if let (Some(key), Some(widget)) =
                (key.filter(|_| self.focused_term.borrow().is_some()), self.focused_prose.borrow().clone())
            {
                if let Some(article) = self.article.borrow().clone() {
                    self.show_note_popover(&widget, &key, &article);
                }
            }
        } else {
            self.close_popover();
        }
    }

    fn size_column(&self) {
        let show_margin = self.notes_active() && !self.narrow.get() && !self.notes_cells.borrow().is_empty();
        let max = if show_margin { 928 } else { 640 };
        self.clamp.set_maximum_size(max);
        self.clamp.set_tightening_threshold(max);
    }

    fn render(&self, keep_scroll: bool) {
        let Some(article) = self.article.borrow().clone() else {
            self.show_status(None, "No article open.");
            return;
        };
        let scroll = self.scroller.vadjustment().value();
        self.close_popover();
        self.proses.borrow_mut().clear();
        self.cards.borrow_mut().clear();
        self.notes_cells.borrow_mut().clear();
        *self.focused_prose.borrow_mut() = None;
        *self.focused_term.borrow_mut() = None;
        *self.orig_label.borrow_mut() = None;

        let has_ai = article.ai.is_some();
        let notes_active = has_ai && self.notes_on.get();
        let wide_notes = notes_active;

        let grid = margin_notes::container();

        // Meta line.
        let meta = gtk::Label::new(Some(&model::meta_line(&article)));
        meta.add_css_class("rd-meta");
        meta.set_xalign(0.0);
        meta.set_wrap(true);
        meta.set_wrap_mode(gtk::pango::WrapMode::WordChar);
        attach_row(&grid, &meta, None);

        // Headline and original-headline line.
        // With notes off (or no AI text) the reader shows only the source:
        // the publisher's headline, no rewritten title, context, notes or
        // written-by line.
        let Headline { text, rewritten } = if notes_active {
            model::headline(&article)
        } else {
            Headline { text: article.headline_original.clone(), rewritten: false }
        };
        let title = gtk::Label::new(Some(&text));
        title.set_wrap(true);
        title.set_wrap_mode(gtk::pango::WrapMode::WordChar);
        title.set_xalign(0.0);
        title.set_selectable(false);
        if rewritten {
            title.add_css_class("rd-title");
        } else {
            title.add_css_class("rd-source-title");
        }
        let title_box = gtk::Box::new(Orientation::Vertical, 4);
        title_box.set_margin_top(8);
        title_box.set_margin_bottom(8);
        title_box.append(&title);
        if rewritten {
            let orig = gtk::Label::new(None);
            orig.set_use_markup(true);
            orig.set_wrap(true);
            orig.set_wrap_mode(gtk::pango::WrapMode::WordChar);
            orig.set_xalign(0.0);
            orig.add_css_class("rd-orig");
            let colors = self.theme_colors();
            let (text_color, muted) = (colors.text, colors.muted);
            let escaped = prose::escape(&article.headline_original);
            orig.set_markup(&format!(
                "Original headline: <span foreground=\"{text_color}\"><i>{escaped}</i></span> <span foreground=\"{muted}\">· headline rewritten by AI</span>"
            ));
            *self.orig_label.borrow_mut() = Some(orig.clone());
            title_box.append(&orig);
        }
        attach_row(&grid, &title_box, None);

        // AI context well: visible only while notes are shown.
        if notes_active {
            if let Some(ai) = article.ai.as_ref() {
                if !ai.context.is_empty() {
                    let well = gtk::Box::new(Orientation::Vertical, 4);
                    well.add_css_class("rd-ai");
                    well.set_margin_top(16);
                    well.set_margin_bottom(24);
                    let tag = gtk::Label::new(Some(model::CONTEXT_TAG));
                    tag.add_css_class("rd-ai-tag");
                    tag.set_xalign(0.0);
                    well.append(&tag);
                    for point in &ai.context {
                        let item = gtk::Label::new(Some(&format!("• {point}")));
                        item.add_css_class("rd-ai-item");
                        item.set_xalign(0.0);
                        item.set_wrap(true);
                        item.set_wrap_mode(gtk::pango::WrapMode::WordChar);
                        well.append(&item);
                    }
                    attach_row(&grid, &well, None);
                }
            }
        }

        // Body blocks, in order, with notes beside the block they belong to.
        for (index, block) in article.body.iter().enumerate() {
            let side = if wide_notes {
                let side = gtk::Box::new(Orientation::Vertical, 0);
                side.set_orientation(Orientation::Vertical);
                side.set_size_request(240, -1);
                side.set_valign(Align::Start);
                side.set_visible(!self.narrow.get());
                self.notes_cells.borrow_mut().push(side.clone());
                Some(side)
            } else {
                None
            };

            let main: gtk::Widget = match block {
                Block::Paragraph(p) => {
                    let widget = self.make_prose(&article, index, p, "rd-text", notes_active);
                    widget.set_margin_bottom(24);
                    widget.widget().clone().upcast()
                }
                Block::Quote(p) => {
                    let widget = self.make_prose(&article, index, p, "rd-quote", notes_active);
                    widget.set_margin_bottom(24);
                    widget.widget().clone().upcast()
                }
                Block::Heading { level, text } => {
                    let label = gtk::Label::new(Some(text));
                    label.set_xalign(0.0);
                    label.set_wrap(true);
                    label.set_wrap_mode(gtk::pango::WrapMode::WordChar);
                    label.add_css_class(if *level <= 2 { "rd-h2" } else { "rd-h3" });
                    label.set_margin_top(12);
                    label.set_margin_bottom(8);
                    label.upcast()
                }
                Block::List { ordered, items } => {
                    let list = gtk::Box::new(Orientation::Vertical, 4);
                    list.set_margin_bottom(24);
                    for (n, item) in items.iter().enumerate() {
                        let prose = sill_client::doc::Prose { text: item.text.clone(), marks: item.marks.clone() };
                        let prefix = if *ordered { format!("{}. ", n + 1) } else { "• ".to_owned() };
                        let markup = format!("{}{}", prose::escape(&prefix), prose::markup_for(&prose));
                        let label = gtk::Label::new(None);
                        label.set_use_markup(true);
                        label.set_markup(&markup);
                        label.add_css_class("rd-text");
                        label.set_xalign(0.0);
                        label.set_wrap(true);
                        label.set_wrap_mode(gtk::pango::WrapMode::WordChar);
                        label.set_margin_start(16 * i32::from(item.level));
                        list.append(&label);
                    }
                    list.upcast()
                }
                Block::Table { caption, header_rows, truncated, rows } => {
                    let boxv = gtk::Box::new(Orientation::Vertical, 6);
                    boxv.set_margin_bottom(24);
                    if let Some(caption) = caption {
                        let label = gtk::Label::new(Some(caption));
                        label.add_css_class("rd-caption");
                        label.set_xalign(0.0);
                        label.set_wrap(true);
                        boxv.append(&label);
                    }
                    let table = gtk::Grid::new();
                    table.set_column_spacing(12);
                    table.set_row_spacing(6);
                    for (r, cells) in rows.iter().enumerate() {
                        for (c, text) in cells.iter().enumerate() {
                            let cell = gtk::Label::new(Some(text));
                            cell.add_css_class("rd-cell");
                            if (r as u8) < *header_rows {
                                cell.add_css_class("rd-head");
                            }
                            cell.set_xalign(0.0);
                            cell.set_yalign(0.0);
                            cell.set_wrap(true);
                            cell.set_wrap_mode(gtk::pango::WrapMode::WordChar);
                            cell.set_max_width_chars(32);
                            table.attach(&cell, c as i32, r as i32, 1, 1);
                        }
                    }
                    // Keep the table in the normal height-for-width flow. A
                    // horizontal ScrolledWindow breaks height-for-width and
                    // measures the grid at its minimum width, turning a
                    // wrapped table into thousands of pixels of blank space.
                    boxv.append(&table);
                    if *truncated {
                        let note = gtk::Label::new(Some("The table is cut to the contract's bounds."));
                        note.add_css_class("rd-section-note");
                        note.set_xalign(0.0);
                        note.set_wrap(true);
                        boxv.append(&note);
                    }
                    boxv.upcast()
                }
                Block::Code { language: _, lines } => {
                    let label = gtk::Label::new(Some(&lines.join("\n")));
                    label.add_css_class("rd-code");
                    label.set_xalign(0.0);
                    label.set_wrap(true);
                    label.set_wrap_mode(gtk::pango::WrapMode::WordChar);
                    label.set_selectable(true);
                    label.set_margin_bottom(24);
                    label.upcast()
                }
                Block::Math { notation, source, display: _ } => {
                    let label = gtk::Label::new(Some(model::math_block_text(*notation, source)));
                    label.add_css_class("rd-code");
                    label.set_xalign(0.0);
                    label.set_wrap(true);
                    label.set_wrap_mode(gtk::pango::WrapMode::WordChar);
                    label.set_selectable(true);
                    label.set_margin_bottom(24);
                    label.upcast()
                }
                Block::Figure { media, caption, alt } => {
                    let boxv = gtk::Box::new(Orientation::Vertical, 4);
                    boxv.set_margin_bottom(24);
                    let placeholder = gtk::Label::new(Some(model::figure_text(*media)));
                    placeholder.add_css_class("rd-section-note");
                    placeholder.set_xalign(0.0);
                    boxv.append(&placeholder);
                    if let Some(caption) = caption {
                        let label = gtk::Label::new(Some(caption));
                        label.add_css_class("rd-caption");
                        label.set_xalign(0.0);
                        label.set_wrap(true);
                        boxv.append(&label);
                    }
                    if let Some(alt) = alt {
                        let label = gtk::Label::new(Some(alt));
                        label.add_css_class("rd-section-note");
                        label.set_xalign(0.0);
                        label.set_wrap(true);
                        boxv.append(&label);
                    }
                    boxv.upcast()
                }
                Block::Correction { text, dated } => {
                    let boxv = gtk::Box::new(Orientation::Vertical, 4);
                    boxv.add_css_class("rd-correction");
                    boxv.set_margin_bottom(24);
                    let tag_text = match dated {
                        Some(time) => format!("Correction · {}", model::date_label(time)),
                        None => "Correction".to_owned(),
                    };
                    let tag = gtk::Label::new(Some(&tag_text));
                    tag.add_css_class("rd-meta");
                    tag.set_xalign(0.0);
                    boxv.append(&tag);
                    let body = gtk::Label::new(Some(text));
                    body.add_css_class("rd-text");
                    body.set_xalign(0.0);
                    body.set_wrap(true);
                    body.set_wrap_mode(gtk::pango::WrapMode::WordChar);
                    boxv.append(&body);
                    boxv.upcast()
                }
                Block::Omitted { what } => {
                    let label = gtk::Label::new(Some(model::omitted_block_text(*what)));
                    label.add_css_class("rd-section-note");
                    label.set_xalign(0.0);
                    label.set_margin_bottom(24);
                    label.upcast()
                }
                Block::Unknown => {
                    let label = gtk::Label::new(Some(model::UNKNOWN_BLOCK_TEXT));
                    label.add_css_class("rd-section-note");
                    label.set_xalign(0.0);
                    label.set_margin_bottom(24);
                    label.upcast()
                }
            };

            attach_row(&grid, &main, side.as_ref());
            if let Some(side) = side {
                if notes_active {
                    for (key, term, text) in model::note_cards_beside(&article, index) {
                        let active = self.active_term.borrow().as_deref() == Some(key);
                        let card = self.make_note_card(term, text, active);
                        self.cards.borrow_mut().insert(key.to_owned(), card.clone());
                        side.append(&card);
                    }
                }
            }
        }

        // The access boundary and alternatives.
        if let Some(end) = model::text_end(article.access, &article.source.name) {
            let boxv = gtk::Box::new(Orientation::Vertical, 8);
            boxv.add_css_class("rd-break");
            boxv.set_margin_top(24);
            boxv.set_margin_bottom(24);
            let title = gtk::Label::new(Some(&end.title));
            title.add_css_class("rd-section-title");
            title.set_xalign(0.0);
            title.set_wrap(true);
            boxv.append(&title);
            let body = gtk::Label::new(Some(&end.body));
            body.add_css_class("rd-section-note");
            body.set_xalign(0.0);
            body.set_wrap(true);
            body.set_wrap_mode(gtk::pango::WrapMode::WordChar);
            boxv.append(&body);

            let open = gtk::Button::with_label(model::OPEN_ORIGINAL);
            open.add_css_class("rd-btn");
            open.set_halign(Align::Start);
            open.set_margin_top(8);
            let url = article.url.as_str().to_owned();
            let weak = self.weak();
            open.connect_clicked(move |_| {
                if let Some(inner) = weak.upgrade() {
                    inner.open_url(&url);
                }
            });
            boxv.append(&open);

            if !article.alternatives.is_empty() {
                let heading = gtk::Label::new(Some(model::READABLE_COVERAGE_TITLE));
                heading.add_css_class("rd-section-title");
                heading.set_xalign(0.0);
                heading.set_margin_top(16);
                boxv.append(&heading);
                for alt in &article.alternatives {
                    let button = self.make_alternative_button(alt);
                    boxv.append(&button);
                }
            }
            attach_row(&grid, &boxv, None);
        }

        // Go deeper: shown with or without AI text.
        if !article.deeper.is_empty() {
            let boxv = gtk::Box::new(Orientation::Vertical, 8);
            boxv.add_css_class("rd-deeper");
            boxv.set_margin_top(32);
            boxv.set_margin_bottom(24);
            let title = gtk::Label::new(Some(model::GO_DEEPER_TITLE));
            title.add_css_class("rd-section-title");
            title.set_xalign(0.0);
            boxv.append(&title);
            let note = gtk::Label::new(Some(model::GO_DEEPER_NOTE));
            note.add_css_class("rd-section-note");
            note.set_xalign(0.0);
            note.set_wrap(true);
            boxv.append(&note);
            for deeper in &article.deeper {
                let button = self.make_deeper_button(deeper);
                boxv.append(&button);
            }
            attach_row(&grid, &boxv, None);
        }

        // Written-by line: only when AI text is being shown.
        if notes_active {
            if let Some(ai) = article.ai.as_ref() {
                let label = gtk::Label::new(Some(&model::written_line(ai)));
                label.add_css_class("rd-meta");
                label.add_css_class("rd-written");
                label.set_xalign(0.0);
                label.set_wrap(true);
                label.set_wrap_mode(gtk::pango::WrapMode::WordChar);
                label.set_margin_top(24);
                attach_row(&grid, &label, None);
            }
        }

        self.clamp.set_child(Some(&grid));
        self.size_column();
        self.update_orig_markup();

        let target = if keep_scroll { scroll } else { 0.0 };
        self.scroller.vadjustment().set_value(target);
        let scroller = self.scroller.clone();
        glib::timeout_add_local_once(std::time::Duration::from_millis(0), move || {
            scroller.vadjustment().set_value(target);
        });
        self.schedule_end_check();
    }

    fn make_prose(
        &self,
        article: &Article,
        index: usize,
        prose_doc: &sill_client::doc::Prose,
        class: &str,
        notes_active: bool,
    ) -> Prose {
        let widget = Prose::new();
        widget.add_css_class(class);
        widget.set_palette(palette(self.theme.get()));
        let markup = prose::markup_for(prose_doc);
        widget.set_markup(&markup);

        if notes_active && model::carries_terms(&article.body[index]) {
            let mut marks = Vec::new();
            for (key, span, text) in model::terms_for_block(article, index) {
                if let Some((start, end)) = prose::byte_span(&prose_doc.text, span) {
                    marks.push(TermMark { key: key.to_owned(), label: text.to_owned(), start, end });
                }
            }
            if !marks.is_empty() {
                widget.set_term_marks(marks);
                let key = self.active_term.borrow().clone();
                widget.set_active_term(key.as_deref());
                self.connect_prose(&widget);
            }
        }

        let weak = self.weak();
        widget.connect_link(move |uri| {
            if let Some(inner) = weak.upgrade() {
                inner.open_url(uri);
            }
        });
        self.proses.borrow_mut().push(widget.clone());
        widget
    }

    fn connect_prose(&self, widget: &Prose) {
        let weak = self.weak();
        let target = widget.downgrade();
        widget.connect_term(move |event, key| {
            if let (Some(inner), Some(prose)) = (weak.upgrade(), target.upgrade()) {
                match event {
                    TermEvent::Click => inner.click_term(&prose, key),
                    TermEvent::Focus => inner.focus_term(&prose, key),
                    TermEvent::Leave => inner.leave_term(key),
                }
            }
        });
    }

    fn click_term(&self, widget: &Prose, key: &str) {
        if !self.notes_active() {
            return;
        }
        let Some(article) = self.article.borrow().clone() else { return };
        if article.ai.is_none() {
            return;
        }
        let next = {
            let current = self.active_term.borrow();
            if current.as_deref() == Some(key) { None } else { Some(key.to_owned()) }
        };
        self.show_term(widget, next);
    }

    fn focus_term(&self, widget: &Prose, key: &str) {
        if !self.notes_active() {
            return;
        }
        let Some(article) = self.article.borrow().clone() else { return };
        if article.ai.is_none() {
            return;
        }
        *self.focused_prose.borrow_mut() = Some(widget.clone());
        *self.focused_term.borrow_mut() = Some(key.to_owned());
        if self.active_term.borrow().as_deref() == Some(key) {
            return;
        }
        self.show_term(widget, Some(key.to_owned()));
    }

    fn leave_term(&self, key: &str) {
        if self.focused_term.borrow().as_deref() == Some(key) {
            *self.focused_term.borrow_mut() = None;
            *self.focused_prose.borrow_mut() = None;
        }
        if self.narrow.get() && self.active_term.borrow().as_deref() == Some(key) {
            self.close_popover();
        }
    }

    fn show_term(&self, widget: &Prose, next: Option<String>) {
        *self.active_term.borrow_mut() = next.clone();
        for prose in self.proses.borrow().iter() {
            prose.set_active_term(next.as_deref());
        }
        for (card_key, card) in self.cards.borrow().iter() {
            if next.as_deref() == Some(card_key.as_str()) {
                card.add_css_class("is-on");
            } else {
                card.remove_css_class("is-on");
            }
        }
        self.close_popover();
        if self.narrow.get() {
            if let (Some(key), Some(article)) = (next, self.article.borrow().clone()) {
                self.show_note_popover(widget, &key, &article);
            }
        }
    }

    fn show_note_popover(&self, widget: &Prose, key: &str, article: &Article) {
        let Some(ai) = article.ai.as_ref() else { return };
        let Some(note) = ai.notes.iter().find(|n| n.key.as_str() == key) else { return };
        let card = self.make_note_card(note.term.as_str(), note.text.as_str(), true);
        let popover = gtk::Popover::new();
        popover.add_css_class("rd-root");
        popover.add_css_class("rd-popover");
        popover.add_css_class(self.theme.get().class());
        popover.set_has_arrow(true);
        // The note is read-only: keep keyboard focus on the term target so
        // Tab and activation behavior stay predictable while the note shows.
        popover.set_focusable(false);
        if let Some(rect) = widget.term_rect(key) {
            popover.set_pointing_to(Some(&rect));
        }
        let holder = gtk::Box::new(Orientation::Vertical, 0);
        holder.append(&card);
        popover.set_child(Some(&holder));
        popover.set_parent(widget.widget());
        *self.popover.borrow_mut() = Some(popover.clone());
        let weak = self.weak();
        popover.connect_closed(move |popover| {
            if let Some(inner) = weak.upgrade() {
                inner.clear_popover(popover);
            }
        });
        popover.popup();
    }

    fn clear_popover(&self, popover: &gtk::Popover) {
        let mut slot = self.popover.borrow_mut();
        if slot.as_ref().is_some_and(|current| current == popover) {
            *slot = None;
            drop(slot);
            popover.unparent();
        }
    }

    fn close_popover(&self) {
        if let Some(popover) = self.popover.borrow_mut().take() {
            popover.popdown();
            popover.unparent();
        }
    }

    fn make_note_card(&self, term: &str, text: &str, active: bool) -> gtk::Box {
        let card = gtk::Box::new(Orientation::Vertical, 2);
        card.add_css_class("rd-note");
        if active {
            card.add_css_class("is-on");
        }
        let tag = gtk::Label::new(Some(&model::note_tag(term)));
        tag.add_css_class("rd-note-tag");
        tag.set_xalign(0.0);
        tag.set_wrap(true);
        tag.set_wrap_mode(gtk::pango::WrapMode::WordChar);
        card.append(&tag);
        let body = gtk::Label::new(Some(text));
        body.add_css_class("rd-note-text");
        body.set_xalign(0.0);
        body.set_wrap(true);
        body.set_wrap_mode(gtk::pango::WrapMode::WordChar);
        card.append(&body);
        card.set_margin_top(6);
        card.set_margin_bottom(12);
        card
    }

    fn make_alternative_button(&self, alt: &Alternative) -> gtk::Button {
        let button = gtk::Button::new();
        button.add_css_class("rd-alt");
        button.set_halign(Align::Fill);
        button.set_hexpand(true);
        let content = gtk::Box::new(Orientation::Vertical, 2);
        content.set_margin_top(2);
        content.set_margin_bottom(2);
        let meta = gtk::Label::new(Some(&model::alternative_meta(alt)));
        meta.add_css_class("rd-meta");
        meta.set_xalign(0.0);
        meta.set_wrap(true);
        meta.set_wrap_mode(gtk::pango::WrapMode::WordChar);
        content.append(&meta);
        let title = gtk::Label::new(Some(&alt.headline));
        title.add_css_class("rd-alt-title");
        title.set_xalign(0.0);
        title.set_wrap(true);
        title.set_wrap_mode(gtk::pango::WrapMode::WordChar);
        content.append(&title);
        button.set_child(Some(&content));
        let weak = self.weak();
        let article_id = alt.article_id.clone();
        let url = alt.url.as_str().to_owned();
        button.connect_clicked(move |_| {
            if let Some(inner) = weak.upgrade() {
                if let Some(id) = article_id.as_ref() {
                    inner.open_in_place(id.clone());
                } else {
                    inner.open_url(&url);
                }
            }
        });
        button
    }

    fn make_deeper_button(&self, deeper: &Deeper) -> gtk::Button {
        let button = gtk::Button::new();
        button.add_css_class("rd-alt");
        button.set_halign(Align::Fill);
        button.set_hexpand(true);
        let content = gtk::Box::new(Orientation::Vertical, 2);
        let meta = gtk::Label::new(Some(&format!("{} · opens in Sill", model::deeper_label(deeper.label))));
        meta.add_css_class("rd-meta");
        meta.set_xalign(0.0);
        meta.set_wrap(true);
        meta.set_wrap_mode(gtk::pango::WrapMode::WordChar);
        content.append(&meta);
        let title = gtk::Label::new(Some(&deeper.headline));
        title.add_css_class("rd-alt-title");
        title.set_xalign(0.0);
        title.set_wrap(true);
        title.set_wrap_mode(gtk::pango::WrapMode::WordChar);
        content.append(&title);
        button.set_child(Some(&content));
        let weak = self.weak();
        let id = deeper.article_id.clone();
        button.connect_clicked(move |_| {
            if let Some(inner) = weak.upgrade() {
                inner.open_in_place(id.clone());
            }
        });
        button
    }

    fn focus(&self) {
        if self.scroller.is_mapped() {
            self.scroller.grab_focus();
        } else {
            self.root.grab_focus();
        }
    }

    fn leave_to_library(&self) {
        if self.closed.get() {
            return;
        }
        self.closing.set(false);
        self.close_popover();
        self.appearance_popover.popdown();
        self.generation.set(self.generation.get() + 1);
        (self.callbacks.on_library)();
    }

    fn close_now(&self) {
        if self.closed.get() || self.closing.replace(true) {
            return;
        }
        self.close_popover();
        self.appearance_popover.popdown();
        self.generation.set(self.generation.get() + 1);
        (self.callbacks.on_close)();
    }

    fn children_have_focus(&self) -> bool {
        let Some(window) = self.root.root().and_then(|root| root.downcast::<gtk::Window>().ok()) else {
            return false;
        };
        let mut focus = gtk::prelude::GtkWindowExt::focus(&window);
        while let Some(widget) = focus {
            if widget == self.root.clone().upcast::<gtk::Widget>() {
                return true;
            }
            focus = widget.parent();
        }
        false
    }

    fn on_key(&self, keyval: gdk::Key, state: gdk::ModifierType) -> glib::Propagation {
        let alt = state.contains(gdk::ModifierType::ALT_MASK);
        let control = state.contains(gdk::ModifierType::CONTROL_MASK);
        let has_article = self.article.borrow().is_some();
        let has_ai = self.article.borrow().as_ref().is_some_and(|a| a.ai.is_some());
        let key_name = keyval.name().map(|name| name.to_ascii_lowercase()).unwrap_or_default();
        let key_name = match key_name.as_str() {
            "plus" | "equal" | "kp_add" => "plus",
            "minus" | "underscore" | "kp_subtract" => "minus",
            "escape" => "escape",
            "slash" | "kp_divide" => "slash",
            other => other,
        };
        let action = model::key_action_for_article(key_name, control, alt, has_ai, has_article);
        match action {
            model::ReaderKeyAction::ScaleUp => {
                self.scale_by(0.1);
                glib::Propagation::Stop
            }
            model::ReaderKeyAction::ScaleDown => {
                self.scale_by(-0.1);
                glib::Propagation::Stop
            }
            model::ReaderKeyAction::Next => {
                self.step(1);
                glib::Propagation::Stop
            }
            model::ReaderKeyAction::Previous => {
                self.step(-1);
                glib::Propagation::Stop
            }
            model::ReaderKeyAction::ToggleNotes => {
                self.set_notes_shown(!self.notes_on.get(), true);
                glib::Propagation::Stop
            }
            model::ReaderKeyAction::ToggleKeep => {
                let kept = self.article.borrow().as_ref().is_some_and(|a| a.state.kept);
                self.sync_keep_button(!kept);
                self.set_keep(!kept);
                glib::Propagation::Stop
            }
            model::ReaderKeyAction::OpenOriginal => {
                self.open_original();
                glib::Propagation::Stop
            }
            model::ReaderKeyAction::CloseOrDismiss => {
                if self.popover.borrow().is_some() {
                    self.close_popover();
                } else if self.appearance_popover.is_visible() {
                    self.appearance_popover.popdown();
                } else {
                    self.close_now();
                }
                glib::Propagation::Stop
            }
            model::ReaderKeyAction::OpenSearch => {
                (self.callbacks.on_search)();
                glib::Propagation::Stop
            }
            model::ReaderKeyAction::Ignore => glib::Propagation::Proceed,
        }
    }

    fn schedule_end_check(&self) {
        let weak = self.weak();
        glib::timeout_add_local_once(std::time::Duration::from_millis(0), move || {
            if let Some(inner) = weak.upgrade() {
                let adj = inner.scroller.vadjustment();
                inner.check_end(adj.upper(), adj.value(), adj.page_size());
            }
        });
    }

    fn check_end(&self, upper: f64, value: f64, page: f64) {
        if self.reached.get() || self.article.borrow().is_none() {
            return;
        }
        if upper > 0.0 && value + page >= upper - 2.0 {
            self.reached.set(true);
            let Some(article) = self.article.borrow().clone() else { return };
            let client = self.client.clone();
            let id = article.id.clone();
            glib::spawn_future_local(async move {
                if let Err(failure) = client.reached_end(&id).await {
                    eprintln!(
                        "reader: article.reaching_end failed: code={:?} message={}",
                        failure.code, failure.message
                    );
                }
            });
        }
    }
}

/// Reader rows flow independently in two columns: main text stays compact
/// when a margin note is taller than the paragraph beside it, and notes stack
/// without overlapping each other. A row without a note still carries a hidden
/// side child so children always form main/side pairs.
fn attach_row<W: IsA<gtk::Widget>>(rows: &gtk::Box, main: &W, side: Option<&gtk::Box>) {
    let placeholder = gtk::Box::new(Orientation::Vertical, 0);
    placeholder.set_visible(false);
    let side = side.map_or(&placeholder, |side| side);
    margin_notes::append(rows, main, side);
}

mod margin_notes {
    use gtk::glib;
    use gtk::prelude::*;
    use gtk::subclass::prelude::*;
    use gtk::{Orientation, SizeRequestMode};

    const MAIN_MAX: i32 = 640;
    const SIDE_WIDTH: i32 = 240;
    const GUTTER: i32 = 48;
    const SIDE_COLUMN: i32 = GUTTER + SIDE_WIDTH;

    pub fn container() -> gtk::Box {
        let rows = gtk::Box::new(Orientation::Vertical, 0);
        rows.set_halign(gtk::Align::Center);
        rows.set_layout_manager(Some(NoteColumns::new()));
        rows
    }

    pub fn append<M: IsA<gtk::Widget>, S: IsA<gtk::Widget>>(rows: &gtk::Box, main: &M, side: &S) {
        rows.append(main);
        rows.append(side);
    }

    fn children(rows: &gtk::Widget) -> Vec<gtk::Widget> {
        let mut list = Vec::new();
        let mut child = rows.first_child();
        while let Some(widget) = child {
            child = widget.next_sibling();
            list.push(widget);
        }
        list
    }

    /// Column geometry for a container width. Notes get a fixed 240px column
    /// with a 48px gutter; the main column takes the rest up to 640px.
    fn columns(width: i32, with_side: bool) -> (i32, i32) {
        if !with_side {
            let main = if width < 0 { MAIN_MAX } else { width.clamp(1, MAIN_MAX) };
            return (main, 0);
        }
        let main = if width < 0 { MAIN_MAX } else { (width - SIDE_COLUMN).clamp(1, MAIN_MAX) };
        let x = if width > main + SIDE_COLUMN { (width - (main + SIDE_COLUMN)) / 2 } else { 0 };
        (main, x)
    }

    mod imp {
        use super::*;

        #[derive(Default)]
        pub struct NoteColumns;

        #[glib::object_subclass]
        impl ObjectSubclass for NoteColumns {
            const NAME: &'static str = "SillReaderNoteColumns";
            type Type = super::NoteColumns;
            type ParentType = gtk::LayoutManager;
        }

        impl ObjectImpl for NoteColumns {}

        impl LayoutManagerImpl for NoteColumns {
            fn request_mode(&self, _widget: &gtk::Widget) -> SizeRequestMode {
                SizeRequestMode::WidthForHeight
            }

            fn measure(&self, widget: &gtk::Widget, orientation: Orientation, for_size: i32) -> (i32, i32, i32, i32) {
                let list = children(widget);
                let pairs: Vec<&[gtk::Widget]> = list.chunks(2).collect();
                let with_side = pairs.iter().any(|pair| pair.get(1).is_some_and(|side| side.is_visible()));
                if orientation == Orientation::Horizontal {
                    let mut min = 0;
                    for pair in &pairs {
                        if pair[0].is_visible() {
                            let (child_min, _, _, _) = pair[0].measure(Orientation::Horizontal, -1);
                            min = min.max(child_min);
                        }
                    }
                    let extra = if with_side { SIDE_COLUMN } else { 0 };
                    let natural = if with_side { MAIN_MAX + SIDE_COLUMN } else { MAIN_MAX };
                    let min = min + extra;
                    return (min, natural.max(min), -1, -1);
                }

                let (main_width, _) = columns(for_size, with_side);
                let mut flow_y = 0;
                let mut notes_bottom = 0;
                for pair in &pairs {
                    let main = &pair[0];
                    let mut main_height = 0;
                    if main.is_visible() {
                        let (_, height, _, _) = main.measure(Orientation::Vertical, main_width);
                        main_height = height;
                    }
                    if let Some(side) = pair.get(1).filter(|side| side.is_visible()) {
                        let (_, height, _, _) = side.measure(Orientation::Vertical, SIDE_WIDTH);
                        let note_y = flow_y.max(notes_bottom);
                        notes_bottom = note_y + height;
                    }
                    flow_y += main_height;
                }
                let height = flow_y.max(notes_bottom).max(0);
                (height, height, -1, -1)
            }

            fn allocate(&self, widget: &gtk::Widget, width: i32, _height: i32, _baseline: i32) {
                let list = children(widget);
                let pairs: Vec<&[gtk::Widget]> = list.chunks(2).collect();
                let with_side = pairs.iter().any(|pair| pair.get(1).is_some_and(|side| side.is_visible()));
                let (main_width, x0) = columns(width, with_side);
                let mut flow_y = 0;
                let mut notes_bottom = 0;
                for pair in &pairs {
                    let main = &pair[0];
                    let mut main_height = 0;
                    if main.is_visible() {
                        let (_, height, _, _) = main.measure(Orientation::Vertical, main_width);
                        main_height = height;
                    }
                    if let Some(side) = pair.get(1).filter(|side| side.is_visible()) {
                        let (_, height, _, _) = side.measure(Orientation::Vertical, SIDE_WIDTH);
                        let note_y = flow_y.max(notes_bottom);
                        let transform = gtk::gsk::Transform::new().translate(&gtk::graphene::Point::new(
                            (x0 + main_width + GUTTER) as f32,
                            note_y as f32,
                        ));
                        side.allocate(SIDE_WIDTH, height, -1, Some(transform));
                        notes_bottom = note_y + height;
                    }
                    if main.is_visible() {
                        let transform = gtk::gsk::Transform::new()
                            .translate(&gtk::graphene::Point::new(x0 as f32, flow_y as f32));
                        main.allocate(main_width, main_height, -1, Some(transform));
                        flow_y += main_height;
                    }
                }
            }
        }
    }

    glib::wrapper! {
        pub struct NoteColumns(ObjectSubclass<imp::NoteColumns>) @extends gtk::LayoutManager;
    }

    impl NoteColumns {
        fn new() -> Self {
            glib::Object::new()
        }
    }

}

fn icon_button(icon: &str, label: &'static str) -> gtk::Button {
    let button = gtk::Button::new();
    button.set_icon_name(icon);
    button.add_css_class("rd-icon");
    button.set_tooltip_text(Some(label));
    button.update_property(&[gtk::accessible::Property::Label(label)]);
    button
}

fn labeled_icon(icon: &str, label: &str) -> gtk::Box {
    labeled_icon_with_trailing(icon, label, false)
}

fn compact_icon(icon: &str) -> gtk::Image {
    let image = gtk::Image::from_icon_name(icon);
    image.set_pixel_size(14);
    image
}

fn appearance_child(label: &str, compact: bool) -> gtk::Widget {
    if compact {
        compact_icon("applications-graphics-symbolic").upcast()
    } else {
        gtk::Label::new(Some(label)).upcast()
    }
}

fn labeled_icon_with_trailing(icon: &str, label: &str, trailing: bool) -> gtk::Box {
    let row = gtk::Box::new(Orientation::Horizontal, 5);
    row.set_valign(Align::Center);
    let image = gtk::Image::from_icon_name(icon);
    image.set_pixel_size(14);
    let text = gtk::Label::new(Some(label));
    text.set_use_markup(false);
    text.set_ellipsize(gtk::pango::EllipsizeMode::End);
    if trailing {
        row.append(&text);
        row.append(&image);
    } else {
        row.append(&image);
        row.append(&text);
    }
    row
}

fn appearance_label(appearance: Appearance) -> &'static str {
    match appearance {
        Appearance::System => "System",
        Appearance::Ink => "Ink",
        Appearance::Paper => "Paper",
    }
}

fn theme_css(theme: &str, c: &Colors, scale: f64, swatch_ink: &str, swatch_paper: &str) -> String {
    let px = |n: f64| format!("{}px", (n * scale).round().max(1.0) as i32);
    let (title, source_title, reading, meta, note_text, ui, small) =
        (px(28.0), px(30.0), px(19.0), px(12.0), px(14.0), px(14.0), px(13.0));
    let (h2, h3, alt_title, section, ai_item) = (px(22.0), px(19.0), px(15.0), px(15.0), px(15.0));
    let (code, caption) = (px(13.0), px(13.0));
    let mut s = String::new();
    s.push_str(&format!(
        r#"
.rd-root.{theme} {{ background-color: {ground}; color: {text}; font-family: "IBM Plex Sans", "Adwaita Sans", sans-serif; }}
.rd-root.{theme} .rd-bar {{ background-color: {plate}; border-bottom: 1px solid {line}; min-height: 46px; }}
.rd-root.{theme} .rd-bar-title {{ color: {muted}; font-size: {meta}; font-weight: 600; }}
.rd-root.{theme} .rd-bar {{ min-height: 46px; padding: 0 10px; }}
.rd-root.{theme} .rd-meta {{ font-family: "IBM Plex Mono", "Adwaita Mono", monospace; font-size: {meta}; color: {muted}; }}
.rd-root.{theme} .rd-orig {{ font-size: {small}; color: {muted}; }}
.rd-root.{theme} .rd-title {{ font-size: {title}; font-weight: 600; color: {text}; }}
.rd-root.{theme} .rd-source-title {{ font-family: "Newsreader", "Source Serif 4", Georgia, serif; font-size: {source_title}; font-weight: 500; color: {text}; }}
.rd-root.{theme} .rd-text {{ font-family: "Newsreader", "Source Serif 4", Georgia, serif; font-size: {reading}; color: {text}; }}
.rd-root.{theme} .rd-quote {{ font-family: "Newsreader", "Source Serif 4", Georgia, serif; font-size: {reading}; color: {text}; font-style: italic; border-left: 3px solid {line}; padding-left: 16px; }}
.rd-root.{theme} .rd-h2 {{ font-size: {h2}; font-weight: 600; color: {text}; }}
.rd-root.{theme} .rd-h3 {{ font-size: {h3}; font-weight: 600; color: {text}; }}
.rd-root.{theme} .rd-ai {{ background-color: {note_soft}; border-radius: 8px; padding: 12px 16px; }}
.rd-root.{theme} .rd-ai-tag {{ font-family: "IBM Plex Mono", "Adwaita Mono", monospace; font-size: {meta}; color: {note}; }}
.rd-root.{theme} .rd-ai-item {{ font-size: {ai_item}; color: {text}; }}
.rd-root.{theme} .rd-note {{ border-top: 2px solid {note}; padding-top: 6px; }}
.rd-root.{theme} .rd-note.is-on {{ background-color: {note_soft}; border-radius: 4px; padding: 8px; }}
.rd-root.{theme} .rd-note-tag {{ font-family: "IBM Plex Mono", "Adwaita Mono", monospace; font-size: {meta}; color: {note}; }}
.rd-root.{theme} .rd-note-text {{ font-size: {note_text}; color: {text}; }}
.rd-root.{theme} .rd-break {{ border-top: 2px dashed {line_strong}; padding-top: 16px; }}
.rd-root.{theme} .rd-deeper {{ border-top: 1px solid {line}; padding-top: 24px; }}
.rd-root.{theme} .rd-section-title {{ font-size: {section}; font-weight: 600; color: {text}; }}
.rd-root.{theme} .rd-section-note {{ font-size: {note_text}; color: {muted}; }}
.rd-root.{theme} .rd-caption {{ font-size: {caption}; color: {muted}; font-style: italic; }}
.rd-root.{theme} .rd-alt-title {{ font-size: {alt_title}; font-weight: 600; color: {text}; }}
.rd-root.{theme} .rd-cell {{ font-size: {note_text}; color: {text}; }}
.rd-root.{theme} .rd-head {{ font-weight: 600; }}
.rd-root.{theme} .rd-code {{ font-family: "IBM Plex Mono", "Adwaita Mono", monospace; font-size: {code}; background-color: {sunken}; border-radius: 8px; padding: 12px; color: {text}; }}
.rd-root.{theme} .rd-correction {{ background-color: {raised}; border-radius: 8px; padding: 12px; }}
.rd-root.{theme} .rd-written {{ margin-top: 8px; }}
.rd-root.{theme} .rd-error-title {{ font-size: {h3}; font-weight: 600; color: {text}; }}
.rd-root.{theme} .rd-status {{ font-size: {note_text}; color: {muted}; }}
.rd-root.{theme} .rd-icon {{ min-width: 32px; min-height: 32px; padding: 0; background: transparent; border: none; border-radius: 8px; color: {muted}; }}
.rd-root.{theme} .rd-icon:hover {{ background-color: {raised}; color: {text}; }}
.rd-root.{theme} .rd-ghost {{ background: transparent; border: none; border-radius: 8px; padding: 6px 8px; min-height: 20px; min-width: 20px; color: {muted}; font-size: {ui}; }}
.rd-root.{theme} .rd-ghost:hover {{ background-color: {raised}; color: {text}; }}
.rd-root.{theme} .rd-toggle {{ background: transparent; border: none; border-radius: 8px; padding: 6px 8px; min-height: 20px; min-width: 20px; color: {muted}; font-size: {ui}; }}
.rd-root.{theme} .rd-toggle:hover {{ background-color: {raised}; color: {text}; }}
.rd-root.{theme} .rd-toggle:checked {{ background-color: {note_soft}; color: {note}; }}
.rd-root.{theme} .rd-toggle image {{ opacity: 0.85; }}
.rd-root.{theme} .rd-appearance {{ border-radius: 8px; padding: 6px 8px; min-height: 20px; min-width: 20px; font-size: {ui}; color: {muted}; }}
.rd-root.{theme} .rd-bar button {{ min-height: 20px; }}
.rd-root.{theme} .rd-term-target {{ background: transparent; background-image: none; border: none; box-shadow: none; outline: none; padding: 0; margin: 0; min-width: 0; min-height: 0; border-radius: 4px; color: transparent; }}
.rd-root.{theme} .rd-term-target:hover,
.rd-root.{theme} .rd-term-target:active {{ background: transparent; }}
.rd-root.{theme} button:focus-visible,
.rd-root.{theme} .rd-term-target:focus-visible {{
    outline: 2px solid transparent;
    outline-offset: 2px;
    box-shadow: 0 0 0 2px {ground}, 0 0 0 4px {signal};
}}
.rd-root.{theme} .rd-bar.rd-compact {{ padding: 0 4px; }}
.rd-root.{theme} .rd-bar.rd-compact .rd-ghost,
.rd-root.{theme} .rd-bar.rd-compact .rd-toggle,
.rd-root.{theme} .rd-bar.rd-compact .rd-appearance {{ padding-left: 6px; padding-right: 6px; min-width: 20px; }}
.rd-root.{theme} .rd-appearance-row {{ background: transparent; border: none; border-radius: 6px; padding: 7px 8px; min-height: 0; color: {text}; }}
.rd-root.{theme} .rd-appearance-row:hover {{ background-color: {raised}; }}
.rd-root.{theme} .rd-appearance-row.is-selected {{ background-color: {note_soft}; color: {text}; }}
.rd-root.{theme} .rd-appearance-mark {{ color: {note}; }}
.rd-root.{theme} .rd-swatch {{ border-radius: 4px; border: 1px solid {line_strong}; }}
.rd-root.{theme} .rd-swatch-ink {{ background-color: {swatch_ink}; }}
.rd-root.{theme} .rd-swatch-paper {{ background-color: {swatch_paper}; }}
.rd-root.{theme} .rd-btn {{ background: transparent; border: 1px solid {line_strong}; border-radius: 8px; padding: 8px 12px; min-height: 0; color: {text}; font-size: {ui}; }}
.rd-root.{theme} .rd-btn:hover {{ background-color: {raised}; }}
.rd-root.{theme} .rd-alt {{ background: transparent; border: 1px solid {line_strong}; border-radius: 8px; padding: 12px; min-height: 0; }}
.rd-root.{theme} .rd-alt:hover {{ background-color: {raised}; }}
.rd-root.{theme}.rd-popover {{ background-color: transparent; border: none; border-radius: 0; box-shadow: none; padding: 0; }}
.rd-root.{theme}.rd-popover > contents {{ background-color: {ground}; color: {text}; border: 1px solid {line}; border-radius: 8px; padding: 12px; box-shadow: none; }}
.rd-root.{theme}.rd-popover > arrow {{ background-color: {ground}; border-color: {line}; }}
.rd-root.{theme} .rd-scroll, .rd-root.{theme} scrolledwindow, .rd-root.{theme} viewport {{ background: transparent; }}
"#,
        ground = c.ground,
        plate = c.plate,
        raised = c.raised,
        sunken = c.sunken,
        line = c.line,
        line_strong = c.line_strong,
        text = c.text,
        muted = c.muted,
        note = c.note,
        note_soft = c.note_soft,
        signal = c.signal,
        swatch_ink = swatch_ink,
        swatch_paper = swatch_paper,
    ));
    s
}

fn css(scale: f64) -> String {
    let ink = tokens::ink();
    let paper = tokens::paper();
    let mut all = String::new();
    all.push_str(&theme_css("sill-ink", &ink, scale, ink.ground, paper.ground));
    all.push_str(&theme_css("sill-paper", &paper, scale, ink.ground, paper.ground));
    all
}
