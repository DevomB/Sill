//! Library: Kept and All saved, and local search as a view of the same
//! application window. Rows come from `library.list`; search runs there too,
//! so it works offline and never touches a model.

use std::cell::{Cell, RefCell};
use std::rc::Rc;

use gtk::glib;
use gtk::glib::Propagation;
use gtk::prelude::*;
use gtk::{Align, Box as GtkBox, Button, Label, Orientation, PolicyType, ScrolledWindow, SearchEntry, ToggleButton};
use sill_client::Client;
use sill_client::client::Event;
use sill_client::doc::{Id, LibraryRow, View};
use sill_client::envelope::Failure;
use sill_reader::motion;

use crate::format;
use crate::service::{self, Service, Subscription};
use crate::theme;

pub struct LibraryView {
    pub root: gtk::Widget,
    ui: Rc<Ui>,
}

struct State {
    view: View,
    query: String,
    active_query: Option<String>,
    rows: Vec<LibraryRow>,
    count: u32,
    loaded: bool,
    notice: Option<String>,
    removed: Option<Removed>,
}

#[derive(Clone)]
struct Removed {
    index: usize,
    row: LibraryRow,
}

struct RowControls {
    id: Id,
    item: Button,
    keep: ToggleButton,
}

struct Ui {
    service: Rc<Service>,
    state: RefCell<State>,
    generation: Cell<u64>,
    scroller: ScrolledWindow,
    search: SearchEntry,
    all: ToggleButton,
    count: Label,
    notice: Label,
    list: GtkBox,
    rows: RefCell<Vec<RowControls>>,
    undo_button: RefCell<Option<Button>>,
    on_open: Rc<dyn Fn(String, Vec<String>)>,
    on_close: Rc<dyn Fn()>,
    subscription: RefCell<Option<Subscription>>,
}

impl LibraryView {
    /// Disables inertial scrolling when desktop motion is reduced.
    pub fn set_reduced_motion(&self, reduced_motion: bool) {
        motion::apply_scroller(&self.ui.scroller, reduced_motion);
    }

    /// Builds the Library view. `on_open` receives an article id to show in
    /// the reader; `on_close` returns to what the window showed before.
    pub fn build(
        service: Rc<Service>,
        initial_view: View,
        initial_query: Option<String>,
        on_open: impl Fn(String, Vec<String>) + 'static,
        on_close: impl Fn() + 'static,
    ) -> Rc<LibraryView> {
        let bar = GtkBox::new(Orientation::Vertical, 0);
        bar.add_css_class("sill-bar-host");

        let top = gtk::CenterBox::new();
        top.add_css_class("sill-bar");
        let title = Label::new(Some("Library"));
        title.add_css_class("sill-bar-title");
        top.set_center_widget(Some(&title));

        let scroller =
            ScrolledWindow::builder().hscrollbar_policy(PolicyType::Never).vexpand(true).hexpand(true).build();
        let content = GtkBox::new(Orientation::Vertical, 0);
        content.set_hexpand(true);
        content.set_margin_top(24);
        content.set_margin_bottom(64);

        let tools = GtkBox::new(Orientation::Horizontal, 12);
        tools.add_css_class("sill-lib-tools");
        tools.set_halign(Align::Fill);
        let search = SearchEntry::new();
        search.add_css_class("sill-search");
        search.set_placeholder_text(Some("Search saved articles"));
        search.update_property(&[gtk::accessible::Property::Label("Search saved articles")]);
        search.set_hexpand(true);
        search.set_valign(Align::Center);

        let seg = GtkBox::new(Orientation::Horizontal, 0);
        seg.add_css_class("sill-seg");
        seg.set_halign(Align::End);
        seg.set_valign(Align::Center);
        seg.set_accessible_role(gtk::AccessibleRole::Group);
        seg.update_property(&[gtk::accessible::Property::Label("Show")]);
        let kept = ToggleButton::with_label("Kept");
        kept.add_css_class("sill-seg-btn");
        let all = ToggleButton::with_label("All saved");
        all.add_css_class("sill-seg-btn");
        all.set_group(Some(&kept));
        if initial_view == View::All {
            all.set_active(true);
        } else {
            kept.set_active(true);
        }
        seg.append(&kept);
        seg.append(&all);

        tools.append(&search);
        tools.append(&seg);

        let count = Label::new(None);
        count.add_css_class("sill-meta");
        count.add_css_class("sill-lib-count");
        count.set_xalign(0.0);

        let notice = Label::new(None);
        notice.add_css_class("sill-st-status");
        notice.set_xalign(0.0);
        notice.set_wrap(true);
        notice.set_visible(false);

        let list = GtkBox::new(Orientation::Vertical, 0);
        list.add_css_class("sill-lib-list");

        content.append(&tools);
        content.append(&count);
        content.append(&notice);
        content.append(&list);
        let clamp = adw::Clamp::builder()
            .maximum_size(760)
            .tightening_threshold(760)
            .margin_start(32)
            .margin_end(32)
            .hexpand(true)
            .child(&content)
            .build();
        scroller.set_child(Some(&clamp));

        let root_box = GtkBox::new(Orientation::Vertical, 0);
        root_box.append(&top);
        root_box.append(&scroller);
        let root: gtk::Widget = root_box.clone().upcast();

        let query = initial_query.unwrap_or_default();
        if !query.is_empty() {
            search.set_text(&query);
        }

        let ui = Rc::new(Ui {
            service,
            state: RefCell::new(State {
                view: initial_view,
                query: query.clone(),
                active_query: None,
                rows: Vec::new(),
                count: 0,
                loaded: false,
                notice: None,
                removed: None,
            }),
            generation: Cell::new(0),
            scroller: scroller.clone(),
            search: search.clone(),
            all: all.clone(),
            count: count.clone(),
            notice: notice.clone(),
            list: list.clone(),
            rows: RefCell::new(Vec::new()),
            undo_button: RefCell::new(None),
            on_open: Rc::new(on_open),
            on_close: Rc::new(on_close),
            subscription: RefCell::new(None),
        });

        {
            let weak = Rc::downgrade(&ui);
            search.connect_changed(move |entry| {
                if let Some(ui) = weak.upgrade() {
                    let text = entry.text().to_string();
                    ui.query_changed(text);
                }
            });
        }
        {
            let weak = Rc::downgrade(&ui);
            kept.connect_toggled(move |button| {
                if !button.is_active() {
                    return;
                }
                if let Some(ui) = weak.upgrade() {
                    ui.view_changed(View::Kept);
                }
            });
        }
        {
            let weak = Rc::downgrade(&ui);
            all.connect_toggled(move |button| {
                if !button.is_active() {
                    return;
                }
                if let Some(ui) = weak.upgrade() {
                    ui.view_changed(View::All);
                }
            });
        }

        ui.install_keys(&root_box);

        {
            let weak = Rc::downgrade(&ui);
            let subscription = ui.service.subscribe(move |event| {
                let Some(ui) = weak.upgrade() else { return };
                match event {
                    Event::Up => ui.reload(),
                    Event::Down => {
                        ui.state.borrow_mut().notice =
                            Some("The service stopped. The list shown is the last one it gave.".to_owned());
                        ui.render();
                    }
                    Event::Changed(changed) => {
                        let touched = {
                            let state = ui.state.borrow();
                            changed.library || state.rows.iter().any(|row| changed.article(&row.article_id))
                        };
                        if touched {
                            ui.reload();
                        }
                    }
                }
            });
            *ui.subscription.borrow_mut() = Some(subscription);
        }

        ui.reload();
        Rc::new(LibraryView { root, ui })
    }

    /// Re-reads the list, for a service event from outside the view.
    pub fn refresh(&self) {
        self.ui.reload();
    }

    /// Puts keyboard focus in the search field (the `open-library true` action)
    /// with All saved selected.
    pub fn focus_search(&self) {
        self.ui.all.set_active(true);
        self.ui.view_changed(View::All);
        self.ui.search.grab_focus();
    }

    /// Puts focus in the Library page: the search field when asked, otherwise
    /// the first row or the search field when there are no rows.
    pub fn focus_default(&self, search: bool) {
        if search {
            self.focus_search();
            return;
        }
        let first = self.ui.rows.borrow().first().map(|row| row.item.clone());
        match first {
            Some(item) => {
                item.grab_focus();
            }
            None => {
                self.ui.search.grab_focus();
            }
        }
    }

    /// Puts focus back on a row by article id; false when the row is gone.
    pub fn focus_article(&self, article: &str) -> bool {
        let rows = self.ui.rows.borrow();
        if let Some(row) = rows.iter().find(|row| row.id.as_str() == article) {
            row.item.grab_focus();
            true
        } else {
            false
        }
    }

    /// Redraws rows with the active palette after a theme change.
    pub fn restyle(&self) {
        self.ui.render();
    }

    /// The view shown, for the window to keep its state when switching away.
    pub fn current_view(&self) -> View {
        self.ui.state.borrow().view
    }
}

impl Ui {
    fn content_query(&self) -> Option<String> {
        let query = self.state.borrow().query.trim().to_owned();
        (!query.is_empty()).then_some(query)
    }

    fn query_changed(self: &Rc<Self>, text: String) {
        let mut state = self.state.borrow_mut();
        if state.query == text {
            return;
        }
        state.query = text;
        state.removed = None;
        drop(state);
        self.reload();
    }

    fn view_changed(self: &Rc<Self>, view: View) {
        let mut state = self.state.borrow_mut();
        if state.view == view {
            return;
        }
        state.view = view;
        state.removed = None;
        drop(state);
        self.reload();
    }

    fn reload(self: &Rc<Self>) {
        let generation = self.generation.get().wrapping_add(1);
        self.generation.set(generation);
        let client = self.service.client();
        let (view, query) = {
            let state = self.state.borrow();
            (state.view, self.content_query())
        };
        let weak = Rc::downgrade(self);
        service::spawn(
            async move {
                let result = fetch_all(&client, view, query.as_deref()).await;
                (generation, result)
            },
            move |(generation, result)| {
                if let Some(ui) = weak.upgrade() {
                    ui.finish_reload(generation, result);
                }
            },
        );
    }

    fn finish_reload(
        self: &Rc<Self>,
        generation: u64,
        result: Result<(Option<String>, u32, Vec<LibraryRow>), Failure>,
    ) {
        if generation != self.generation.get() {
            return;
        }
        match result {
            Ok((active_query, count, rows)) => {
                let mut state = self.state.borrow_mut();
                // Keep a just-removed row's "Removed from Kept." line while the
                // only change in the list is that removal; drop it on any
                // other list change.
                if let Some(removed) = state.removed.clone() {
                    let old: Vec<&str> = state.rows.iter().map(|row| row.article_id.as_str()).collect();
                    let new: Vec<&str> = rows.iter().map(|row| row.article_id.as_str()).collect();
                    let mut expected: Vec<&str> =
                        old.iter().copied().filter(|id| *id != removed.row.article_id.as_str()).collect();
                    expected.sort_unstable();
                    let mut actual = new.clone();
                    actual.sort_unstable();
                    if expected != actual {
                        state.removed = None;
                    }
                }
                state.active_query = active_query;
                state.rows = rows;
                state.count = count;
                state.loaded = true;
                state.notice = None;
                drop(state);
                self.render();
            }
            Err(failure) => {
                let message = service::explain(&failure);
                self.state.borrow_mut().notice = Some(message);
                self.render();
            }
        }
    }

    fn request_keep(self: &Rc<Self>, id: Id, keep: bool) {
        let client = self.service.client();
        let weak = Rc::downgrade(self);
        let snapshot = {
            let state = self.state.borrow();
            if !keep && state.view == View::Kept {
                state.rows.iter().position(|row| row.article_id == id).map(|index| (index, state.rows[index].clone()))
            } else {
                None
            }
        };
        service::spawn(
            async move {
                let result = client.keep(&id, keep).await;
                (id, keep, snapshot, result)
            },
            move |(id, keep, snapshot, result)| {
                if let Some(ui) = weak.upgrade() {
                    ui.finish_keep(id, keep, snapshot, result);
                }
            },
        );
    }

    fn finish_keep(
        self: &Rc<Self>,
        id: Id,
        keep: bool,
        snapshot: Option<(usize, LibraryRow)>,
        result: Result<sill_client::Reply<sill_client::doc::Marked>, Failure>,
    ) {
        match result {
            Ok(_) => {
                let mut state = self.state.borrow_mut();
                state.notice = None;
                state.loaded = true;
                if let Some(row) = state.rows.iter_mut().find(|row| row.article_id == id) {
                    row.kept = keep;
                }
                if keep {
                    if state.removed.as_ref().is_some_and(|removed| removed.row.article_id == id) {
                        state.removed = None;
                    }
                    drop(state);
                    self.reload();
                } else if state.view == View::Kept {
                    if let Some(index) = state.rows.iter().position(|row| row.article_id == id) {
                        let row = state.rows.remove(index);
                        state.removed = Some(Removed { index, row });
                        state.count = state.count.saturating_sub(1);
                    } else if let Some((index, row)) = snapshot {
                        // A library event reloaded the list before this reply.
                        let at = index.min(state.rows.len());
                        state.removed = Some(Removed { index: at, row });
                    }
                    drop(state);
                    self.render();
                } else {
                    drop(state);
                    self.render();
                    self.reload();
                }
            }
            Err(failure) => {
                let message = service::explain(&failure);
                self.state.borrow_mut().notice = Some(message);
                self.render();
            }
        }
    }

    fn undo_removed(self: &Rc<Self>) {
        let Some(id) = self.state.borrow().removed.as_ref().map(|removed| removed.row.article_id.clone()) else {
            return;
        };
        self.request_keep(id, true);
    }

    fn render(self: &Rc<Self>) {
        let focused = self.rows.borrow().iter().enumerate().find_map(|(index, controls)| {
            if controls.item.has_focus() {
                Some((controls.id.clone(), false, index))
            } else if controls.keep.has_focus() {
                Some((controls.id.clone(), true, index))
            } else {
                None
            }
        });

        while let Some(child) = self.list.first_child() {
            self.list.remove(&child);
        }
        self.rows.borrow_mut().clear();
        *self.undo_button.borrow_mut() = None;

        let (view, active_query, count, loaded, notice, rows, removed) = {
            let state = self.state.borrow();
            (
                state.view,
                state.active_query.clone(),
                state.count,
                state.loaded,
                state.notice.clone(),
                state.rows.clone(),
                state.removed.clone(),
            )
        };

        let query = active_query.as_deref().map(str::trim).filter(|query| !query.is_empty());
        if loaded {
            self.count.set_text(&format::count_line(view, count, query));
        } else if notice.is_some() {
            self.count.set_text("");
        } else {
            self.count.set_text("Loading…");
        }
        let has_notice = notice.is_some();
        match notice {
            Some(message) => {
                self.notice.set_text(&message);
                self.notice.set_visible(true);
            }
            None => {
                self.notice.set_text("");
                self.notice.set_visible(false);
            }
        }

        if rows.is_empty() && removed.is_none() {
            if has_notice || !loaded {
                self.list.set_visible(false);
                return;
            }
            self.list.set_visible(true);
            let text_color = theme::palette(adw::StyleManager::default().is_dark()).text;
            let lead = |text: &str| {
                format!(
                    "<span weight=\"500\" foreground=\"{text_color}\">{}</span>",
                    gtk::glib::markup_escape_text(text)
                )
            };
            let message = match (query, view) {
                (Some(query), View::Kept) => format!(
                    "{} Search covers articles on this computer, not the web.",
                    lead(&format!("No kept articles match “{query}”."))
                ),
                (Some(query), View::All) => format!(
                    "{} Search covers articles on this computer, not the web.",
                    lead(&format!("No saved articles match “{query}”."))
                ),
                (None, View::Kept) => format!(
                    "{} Press B on an article, or use Keep, and it stays here until you remove it.",
                    lead("Nothing kept yet.")
                ),
                (None, View::All) => {
                    format!("{} They appear here after the first update.", lead("No saved articles yet."))
                }
            };
            let empty = GtkBox::new(Orientation::Vertical, 10);
            let label = Label::new(None);
            label.set_markup(&message);
            label.add_css_class("sill-lib-message");
            label.set_wrap(true);
            label.set_xalign(0.0);
            empty.append(&label);
            if query.is_some() {
                let action = Button::with_label(match view {
                    View::Kept => "Search all saved",
                    View::All => "Clear search",
                });
                action.add_css_class("sill-quiet-btn");
                action.set_halign(Align::Start);
                let weak = Rc::downgrade(self);
                action.connect_clicked(move |_| {
                    if let Some(ui) = weak.upgrade() {
                        let view = ui.state.borrow().view;
                        match view {
                            View::Kept => {
                                ui.all.set_active(true);
                                ui.view_changed(View::All);
                            }
                            View::All => {
                                ui.search.set_text("");
                            }
                        }
                    }
                });
                empty.append(&action);
            }
            self.list.append(&empty);
            if focused.is_some() {
                self.search.grab_focus();
            }
            return;
        }

        self.list.set_visible(true);
        let nav: Vec<String> = rows.iter().map(|row| row.article_id.as_str().to_owned()).collect();
        let removed_at = removed.as_ref().map(|removed| removed.index);
        let mut inserted_removed = false;
        for (index, row) in rows.iter().enumerate() {
            if removed_at == Some(index) && !inserted_removed {
                self.append_removed_line(&rows);
                inserted_removed = true;
            }
            self.append_row(row, view, &nav);
        }
        if removed_at.is_some_and(|at| !inserted_removed && at >= rows.len()) {
            self.append_removed_line(&rows);
        }
        if let Some((id, on_keep, index)) = focused {
            let mut restored = false;
            {
                let controls = self.rows.borrow();
                if let Some(controls) = controls.iter().find(|controls| controls.id == id) {
                    if on_keep {
                        controls.keep.grab_focus();
                    } else {
                        controls.item.grab_focus();
                    }
                    restored = true;
                }
            }
            if !restored {
                if removed.is_some() {
                    if let Some(undo) = self.undo_button.borrow().as_ref() {
                        undo.grab_focus();
                    }
                } else {
                    let controls = self.rows.borrow();
                    if let Some(controls) = controls.get(index).or_else(|| controls.last()) {
                        controls.item.grab_focus();
                    } else {
                        self.search.grab_focus();
                    }
                }
            }
        }
    }

    fn append_removed_line(self: &Rc<Self>, _rows: &[LibraryRow]) {
        let line = GtkBox::new(Orientation::Horizontal, 8);
        line.add_css_class("sill-lib-row");
        line.add_css_class("sill-gone");
        let label = Label::new(Some("Removed from Kept."));
        label.add_css_class("sill-gone-text");
        label.set_xalign(0.0);
        let undo = Button::with_label("Undo");
        undo.add_css_class("sill-link-btn");
        undo.update_property(&[gtk::accessible::Property::Label("Undo removing from Kept")]);
        self.undo_button.borrow_mut().replace(undo.clone());
        let weak = Rc::downgrade(self);
        undo.connect_clicked(move |_| {
            if let Some(ui) = weak.upgrade() {
                ui.undo_removed();
            }
        });
        line.append(&label);
        line.append(&undo);
        self.list.append(&line);
    }

    fn append_row(self: &Rc<Self>, row: &LibraryRow, view: View, nav: &[String]) {
        let palette = theme::palette(adw::StyleManager::default().is_dark());
        let row_box = GtkBox::new(Orientation::Horizontal, 8);
        row_box.add_css_class("sill-lib-row");

        let item = Button::new();
        item.add_css_class("sill-lib-item");
        item.set_hexpand(true);
        item.set_halign(Align::Fill);

        let content = GtkBox::new(Orientation::Vertical, 0);
        content.set_halign(Align::Fill);
        let meta_box = GtkBox::new(Orientation::Horizontal, 0);
        let parts = format::meta_line(row);
        let meta = Label::new(None);
        meta.add_css_class("sill-meta");
        meta.set_xalign(0.0);
        meta.set_hexpand(true);
        meta.set_ellipsize(gtk::pango::EllipsizeMode::End);
        meta.set_markup(&format::marked_markup(&parts.text, &parts.spans, palette.sunken));
        meta_box.append(&meta);
        for tag in format::tags(row, view != View::Kept) {
            let label = Label::new(Some(tag));
            label.add_css_class("sill-tag");
            label.set_valign(Align::Center);
            meta_box.append(&label);
        }
        content.append(&meta_box);

        let text = format::row_text(row);
        let headline = Label::new(None);
        headline.add_css_class("sill-headline");
        headline.set_xalign(0.0);
        headline.set_wrap(true);
        headline.set_markup(&format::marked_markup(&text.headline, &text.headline_spans, palette.sunken));
        content.append(&headline);

        if let Some((snippet, spans, is_source)) = &text.snippet {
            let label = Label::new(None);
            label.add_css_class("sill-snip");
            if *is_source {
                label.add_css_class("is-source");
            }
            label.set_xalign(0.0);
            label.set_wrap(true);
            label.set_markup(&format::marked_markup(snippet, spans, palette.sunken));
            content.append(&label);
        }
        item.set_child(Some(&content));

        let mut accessible = format!("{}. {}", parts.text, text.headline);
        if let Some((snippet, _, _)) = &text.snippet {
            accessible.push_str(&format!(" — {snippet}"));
        }
        let tags = format::tags(row, view != View::Kept);
        if !tags.is_empty() {
            accessible.push_str(&format!(". Tags: {}", tags.join(", ")));
        }
        item.update_property(&[gtk::accessible::Property::Label(&accessible)]);
        item.set_tooltip_text(Some(&accessible));

        let keep = ToggleButton::new();
        keep.add_css_class("sill-keep-btn");
        keep.set_valign(Align::Start);
        let keep_child = GtkBox::new(Orientation::Horizontal, 6);
        keep_child.set_halign(Align::Center);
        let keep_icon = gtk::Image::from_icon_name(if row.kept {
            "starred-symbolic"
        } else {
            "non-starred-symbolic"
        });
        let keep_text = Label::new(Some(if row.kept { "Kept" } else { "Keep" }));
        keep_child.append(&keep_icon);
        keep_child.append(&keep_text);
        keep.set_child(Some(&keep_child));
        keep.set_active(row.kept);
        keep.set_tooltip_text(Some(if row.kept { "Remove from Kept" } else { "Keep this article" }));
        let keep_label = row.headline.clone();
        let keep_accessible = |keep: bool| {
            if keep { format!("Remove “{keep_label}” from Kept") } else { format!("Keep “{keep_label}”") }
        };
        keep.update_property(&[gtk::accessible::Property::Label(&keep_accessible(row.kept))]);

        let id_text = row.article_id.as_str().to_owned();
        {
            let on_open = self.on_open.clone();
            let nav = nav.to_vec();
            item.connect_clicked(move |_| on_open(id_text.clone(), nav.clone()));
        }
        {
            let weak = Rc::downgrade(self);
            let id = row.article_id.clone();
            let keep_label = row.headline.clone();
            keep.connect_toggled(move |button| {
                let keep = button.is_active();
                keep_text.set_label(if keep { "Kept" } else { "Keep" });
                keep_icon.set_icon_name(Some(if keep {
                    "starred-symbolic"
                } else {
                    "non-starred-symbolic"
                }));
                button.set_tooltip_text(Some(if keep { "Remove from Kept" } else { "Keep this article" }));
                let label = if keep {
                    format!("Remove “{keep_label}” from Kept")
                } else {
                    format!("Keep “{keep_label}”")
                };
                button.update_property(&[gtk::accessible::Property::Label(&label)]);
                if let Some(ui) = weak.upgrade() {
                    ui.request_keep(id.clone(), keep);
                }
            });
        }

        row_box.append(&item);
        row_box.append(&keep);
        self.list.append(&row_box);
        self.rows.borrow_mut().push(RowControls { id: row.article_id.clone(), item, keep });
    }

    fn install_keys(self: &Rc<Self>, host: &GtkBox) {
        let controller = gtk::EventControllerKey::new();
        controller.set_propagation_phase(gtk::PropagationPhase::Capture);
        let weak = Rc::downgrade(self);
        controller.connect_key_pressed(move |_, key, _keycode, modifiers| {
            let Some(ui) = weak.upgrade() else { return Propagation::Proceed };
            if modifiers.intersects(
                gtk::gdk::ModifierType::CONTROL_MASK
                    | gtk::gdk::ModifierType::ALT_MASK
                    | gtk::gdk::ModifierType::SUPER_MASK,
            ) {
                return Propagation::Proceed;
            }
            let Some(name) = key.name() else { return Propagation::Proceed };
            let name = name.to_string();
            let in_search = focus_within(ui.search.upcast_ref::<gtk::Widget>());
            if in_search {
                match name.as_str() {
                    "Escape" => {
                        if ui.search.text().is_empty() {
                            (ui.on_close)();
                        } else {
                            ui.search.set_text("");
                        }
                        return Propagation::Stop;
                    }
                    "Down" | "KP_Down" | "Return" | "KP_Enter" => {
                        if let Some(first) = ui.rows.borrow().first() {
                            first.item.grab_focus();
                        }
                        return Propagation::Stop;
                    }
                    _ => return Propagation::Proceed,
                }
            }
            match name.as_str() {
                "Escape" => {
                    (ui.on_close)();
                    Propagation::Stop
                }
                "slash" | "KP_Divide" => {
                    ui.search.grab_focus();
                    Propagation::Stop
                }
                "Up" | "KP_Up" => {
                    if let Some(index) = ui.focused_row() {
                        if index == 0 {
                            ui.search.grab_focus();
                        } else {
                            ui.rows.borrow()[index - 1].item.grab_focus();
                        }
                    }
                    Propagation::Stop
                }
                "Down" | "KP_Down" => {
                    if let Some(index) = ui.focused_row() {
                        let rows = ui.rows.borrow();
                        if let Some(next) = rows.get(index + 1) {
                            next.item.grab_focus();
                        }
                    }
                    Propagation::Stop
                }
                "k" => {
                    if let Some(index) = ui.focused_row() {
                        if index == 0 {
                            ui.search.grab_focus();
                        } else {
                            ui.rows.borrow()[index - 1].item.grab_focus();
                        }
                        Propagation::Stop
                    } else {
                        Propagation::Proceed
                    }
                }
                "j" => {
                    if let Some(index) = ui.focused_row() {
                        let rows = ui.rows.borrow();
                        if let Some(next) = rows.get(index + 1) {
                            next.item.grab_focus();
                        }
                        Propagation::Stop
                    } else {
                        Propagation::Proceed
                    }
                }
                "Return" | "KP_Enter" => {
                    let rows = ui.rows.borrow();
                    if let Some(index) = ui.focused_row() {
                        if rows[index].item.has_focus() {
                            rows[index].item.emit_clicked();
                            return Propagation::Stop;
                        }
                    }
                    // On the Keep toggle, Enter/Space stays with the toggle.
                    Propagation::Proceed
                }
                "b" => {
                    if let Some(index) = ui.focused_row() {
                        let rows = ui.rows.borrow();
                        let button = &rows[index].keep;
                        button.set_active(!button.is_active());
                        Propagation::Stop
                    } else {
                        Propagation::Proceed
                    }
                }
                _ => Propagation::Proceed,
            }
        });
        host.add_controller(controller);
    }

    /// The row whose item or Keep toggle currently holds focus.
    fn focused_row(&self) -> Option<usize> {
        let rows = self.rows.borrow();
        rows.iter().position(|row| row.item.has_focus() || row.keep.has_focus())
    }
}

fn focus_within(widget: &gtk::Widget) -> bool {
    let Some(root) = widget.root() else { return false };
    let Some(window) = root.downcast_ref::<gtk::Window>() else { return false };
    let Some(focus) = gtk::prelude::GtkWindowExt::focus(window) else { return false };
    let target: gtk::Widget = widget.clone();
    let mut current = Some(focus);
    while let Some(node) = current {
        if node == target {
            return true;
        }
        current = node.parent();
    }
    false
}

async fn fetch_all(
    client: &Client<sill_client::bus::Session>,
    view: View,
    query: Option<&str>,
) -> Result<(Option<String>, u32, Vec<LibraryRow>), Failure> {
    let mut rows = Vec::new();
    let mut cursor: Option<String> = None;
    let mut count;
    let mut active_query;
    loop {
        let reply = client.library(view, query, 100, cursor.as_deref()).await?;
        count = reply.result.count;
        active_query = reply.result.query.clone();
        rows.extend(reply.result.rows);
        match reply.result.next_cursor {
            Some(next) => cursor = Some(next),
            None => break,
        }
    }
    Ok((active_query, count, rows))
}

#[allow(dead_code)]
fn _glib_kept_alive() -> glib::ExitCode {
    glib::ExitCode::SUCCESS
}
