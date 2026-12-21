//! Settings: five tabs in the same application window. Every control writes
//! through `settings.set` immediately; the service's answer is the state drawn.
//! Only the controls the approved design names are built here.

use std::cell::{Cell, RefCell};
use std::rc::Rc;

use gtk::glib::Propagation;
use gtk::prelude::*;
use gtk::{
    Align, Box as GtkBox, Button, CheckButton, Entry, Label, Orientation, PolicyType, ProgressBar, ScrolledWindow,
    SpinButton, Switch, ToggleButton,
};
use serde::Deserialize;
use serde_json::json;
use sill_client::client::Event;
use sill_client::doc::{
    Appearance, Change, Edge, Familiarity, INTERVALS, MathSkill, ModelState, Neighbouring, Notes, Primers, Role,
    Settings, Summaries, Swap, Weight,
};
use sill_client::envelope::{Code, Failure};
use sill_reader::motion;

use crate::format;
use crate::service::{self, Service, Subscription};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Tab {
    Interests,
    ReadingLevel,
    Updates,
    General,
    Advanced,
}

impl Tab {
    pub fn from_name(name: &str) -> Option<Tab> {
        match name {
            "interests" => Some(Tab::Interests),
            "level" | "reading level" | "reading-level" => Some(Tab::ReadingLevel),
            "updates" => Some(Tab::Updates),
            "general" => Some(Tab::General),
            "advanced" => Some(Tab::Advanced),
            _ => None,
        }
    }

    pub fn label(self) -> &'static str {
        match self {
            Tab::Interests => "Interests",
            Tab::ReadingLevel => "Reading level",
            Tab::Updates => "Updates",
            Tab::General => "General",
            Tab::Advanced => "Advanced",
        }
    }
}

const TABS: [Tab; 5] = [Tab::Interests, Tab::ReadingLevel, Tab::Updates, Tab::General, Tab::Advanced];

/// The fields of `status` the Advanced tab shows, read from r13's
/// `shelf.get` even while the shared client's typed `Status` still carries the
/// old provider split.
#[derive(Clone, Default, Deserialize)]
struct StatusDoc {
    #[serde(default)]
    summaries: Option<Summaries>,
    #[serde(default)]
    calls: CallsDoc,
    #[serde(default)]
    models: Vec<ModelDoc>,
}

#[derive(Clone, Default, Deserialize)]
struct CallsDoc {
    #[serde(default)]
    used: u32,
    #[serde(default)]
    limit: u32,
    #[serde(default)]
    by_role: ByRoleDoc,
    #[serde(default)]
    recent_per_update: Option<u32>,
}

#[derive(Clone, Default, Deserialize)]
struct ByRoleDoc {
    #[serde(default)]
    primary: u32,
    #[serde(default)]
    fallback: u32,
}

/// The model identifier is not display wording (r13 contract), so it is not
/// read here; the Models row shows each role's state only.
#[derive(Clone, Deserialize)]
struct ModelDoc {
    #[serde(default)]
    role: Option<Role>,
    #[serde(default)]
    state: Option<ModelState>,
}

#[derive(Deserialize)]
struct ShelfDoc {
    status: StatusDoc,
}

#[derive(Deserialize)]
struct ModelsDoc {
    models: Vec<ModelDoc>,
}

struct State {
    tab: Tab,
    settings: Option<Settings>,
    status: Option<StatusDoc>,
    notice: Option<String>,
    status_error: Option<String>,
}

pub struct SettingsView {
    pub root: gtk::Widget,
    ui: Rc<Ui>,
}

struct Ui {
    service: Rc<Service>,
    state: RefCell<State>,
    generation: Cell<u64>,
    status_generation: Cell<u64>,
    scroller: ScrolledWindow,
    tabs: Vec<(Tab, ToggleButton)>,
    body: GtkBox,
    math_checks: RefCell<Vec<(MathSkill, CheckButton)>>,
    capturing: Cell<bool>,
    on_close: Rc<dyn Fn()>,
    on_appearance: Rc<dyn Fn(Appearance)>,
    subscription: RefCell<Option<Subscription>>,
}

impl SettingsView {
    /// Disables inertial scrolling when desktop motion is reduced.
    pub fn set_reduced_motion(&self, reduced_motion: bool) {
        motion::apply_scroller(&self.ui.scroller, reduced_motion);
    }

    pub fn build(
        service: Rc<Service>,
        initial_tab: Tab,
        on_close: impl Fn() + 'static,
        on_appearance: impl Fn(Appearance) + 'static,
    ) -> Rc<SettingsView> {
        let root_box = GtkBox::new(Orientation::Vertical, 0);

        let tab_bar = GtkBox::new(Orientation::Horizontal, 4);
        tab_bar.add_css_class("sill-st-tabs");
        tab_bar.set_accessible_role(gtk::AccessibleRole::TabList);
        tab_bar.update_property(&[gtk::accessible::Property::Label("Settings sections")]);
        let mut tabs = Vec::new();
        let mut first: Option<ToggleButton> = None;
        for tab in TABS {
            let button = ToggleButton::with_label(tab.label());
            button.add_css_class("sill-tab");
            button.set_accessible_role(gtk::AccessibleRole::Tab);
            if let Some(first) = &first {
                button.set_group(Some(first));
            } else {
                first = Some(button.clone());
            }
            if tab == initial_tab {
                button.set_active(true);
            }
            tab_bar.append(&button);
            tabs.push((tab, button));
        }
        let spacer = Label::new(None);
        spacer.set_hexpand(true);
        tab_bar.append(&spacer);

        let body = GtkBox::new(Orientation::Vertical, 0);
        body.add_css_class("sill-st-body");
        body.set_accessible_role(gtk::AccessibleRole::TabPanel);
        body.update_property(&[gtk::accessible::Property::Label("Sill settings")]);
        body.set_halign(Align::Fill);

        root_box.append(&tab_bar);
        root_box.append(&body);
        root_box.set_hexpand(true);
        root_box.add_css_class("sill-st-panel");
        let panel =
            adw::Clamp::builder().maximum_size(720).tightening_threshold(720).hexpand(true).child(&root_box).build();
        let frame = gtk::Box::new(Orientation::Vertical, 0);
        frame.set_margin_top(24);
        frame.set_margin_bottom(24);
        frame.set_margin_start(24);
        frame.set_margin_end(24);
        frame.set_hexpand(true);
        frame.set_valign(Align::Start);
        frame.append(&panel);
        // The design card is 720px wide and sizes to its tab. Scroll the
        // page only when a short window cannot show the whole card.
        let page = ScrolledWindow::builder()
            .hscrollbar_policy(PolicyType::Never)
            .vscrollbar_policy(PolicyType::Automatic)
            .hexpand(true)
            .vexpand(true)
            .child(&frame)
            .build();
        let scroller = page.clone();
        let root: gtk::Widget = page.upcast();

        let ui = Rc::new(Ui {
            service,
            state: RefCell::new(State {
                tab: initial_tab,
                settings: None,
                status: None,
                notice: None,
                status_error: None,
            }),
            generation: Cell::new(0),
            status_generation: Cell::new(0),
            scroller,
            tabs: tabs.clone(),
            body: body.clone(),
            math_checks: RefCell::new(Vec::new()),
            capturing: Cell::new(false),
            on_close: Rc::new(on_close),
            on_appearance: Rc::new(on_appearance),
            subscription: RefCell::new(None),
        });

        {
            // Esc closes Settings and returns focus to the page it came from.
            // This bubbles, so the shortcut capture button can cancel capture
            // with Escape in its capture handler first.
            let keys = gtk::EventControllerKey::new();
            keys.set_propagation_phase(gtk::PropagationPhase::Bubble);
            let weak = Rc::downgrade(&ui);
            keys.connect_key_pressed(move |_, key, _, modifiers| {
                let Some(name) = key.name() else {
                    return Propagation::Proceed;
                };
                if name.as_str() == "Escape"
                    && !modifiers.intersects(
                        gtk::gdk::ModifierType::CONTROL_MASK
                            | gtk::gdk::ModifierType::ALT_MASK
                            | gtk::gdk::ModifierType::SUPER_MASK,
                    )
                {
                    if let Some(ui) = weak.upgrade() {
                        (ui.on_close)();
                    }
                    return Propagation::Stop;
                }
                Propagation::Proceed
            });
            root_box.add_controller(keys);
        }
        {
            // Arrow keys move between the five tabs when a tab has focus.
            let keys = gtk::EventControllerKey::new();
            keys.set_propagation_phase(gtk::PropagationPhase::Bubble);
            let weak = Rc::downgrade(&ui);
            keys.connect_key_pressed(move |_, key, _, modifiers| {
                if modifiers.intersects(
                    gtk::gdk::ModifierType::CONTROL_MASK
                        | gtk::gdk::ModifierType::ALT_MASK
                        | gtk::gdk::ModifierType::SUPER_MASK,
                ) {
                    return Propagation::Proceed;
                }
                let Some(name) = key.name() else {
                    return Propagation::Proceed;
                };
                let Some(ui) = weak.upgrade() else { return Propagation::Proceed };
                let len = ui.tabs.len();
                let Some(index) = ui.tabs.iter().position(|(_, button)| button.has_focus()) else {
                    return Propagation::Proceed;
                };
                let next = match name.as_str() {
                    "Left" | "KP_Left" => (index + len - 1) % len,
                    "Right" | "KP_Right" => (index + 1) % len,
                    "Home" | "KP_Home" => 0,
                    "End" | "KP_End" => len - 1,
                    _ => return Propagation::Proceed,
                };
                if next != index {
                    let (tab, button) = &ui.tabs[next];
                    ui.select_tab(*tab);
                    button.grab_focus();
                }
                Propagation::Stop
            });
            tab_bar.add_controller(keys);
        }

        for (tab, button) in &tabs {
            let weak = Rc::downgrade(&ui);
            let tab = *tab;
            button.connect_toggled(move |button| {
                if !button.is_active() {
                    return;
                }
                if let Some(ui) = weak.upgrade() {
                    ui.select_tab(tab);
                }
            });
        }
        {
            let weak = Rc::downgrade(&ui);
            let subscription = ui.service.subscribe(move |event| {
                let Some(ui) = weak.upgrade() else { return };
                match event {
                    Event::Up => {
                        ui.reload();
                        ui.load_status();
                    }
                    Event::Down => {
                        ui.state.borrow_mut().notice =
                            Some("The service stopped. Changes will fail until it returns.".to_owned());
                        ui.render();
                    }
                    Event::Changed(changed) => {
                        if changed.settings {
                            ui.reload();
                        }
                        if changed.status {
                            ui.load_status();
                        }
                    }
                }
            });
            *ui.subscription.borrow_mut() = Some(subscription);
        }

        ui.reload();
        ui.load_status();
        Rc::new(SettingsView { root, ui })
    }

    pub fn select_tab(&self, tab: Tab) {
        self.ui.select_tab(tab);
    }

    pub fn refresh(&self) {
        self.ui.reload();
        self.ui.load_status();
    }

    /// Moves focus to the selected tab in the visible Settings page.
    pub fn focus_tab(&self) {
        let tab = self.ui.state.borrow().tab;
        for (which, button) in &self.ui.tabs {
            if *which == tab {
                button.grab_focus();
            }
        }
    }
}

impl Ui {
    fn select_tab(self: &Rc<Self>, tab: Tab) {
        if self.state.borrow().tab == tab {
            return;
        }
        self.state.borrow_mut().tab = tab;
        for (which, button) in &self.tabs {
            if *which == tab && !button.is_active() {
                button.set_active(true);
            }
        }
        self.render();
        if tab == Tab::Advanced {
            self.load_status();
        }
    }

    fn reload(self: &Rc<Self>) {
        let generation = self.generation.get().wrapping_add(1);
        self.generation.set(generation);
        let client = self.service.client();
        let weak = Rc::downgrade(self);
        service::spawn(async move { (generation, client.settings().await) }, move |(generation, result)| {
            if let Some(ui) = weak.upgrade() {
                ui.finish_reload(generation, result);
            }
        });
    }

    fn finish_reload(self: &Rc<Self>, generation: u64, result: Result<sill_client::Reply<Settings>, Failure>) {
        if generation != self.generation.get() {
            return;
        }
        match result {
            Ok(reply) => {
                let appearance = reply.result.reader.appearance.clone();
                let mut state = self.state.borrow_mut();
                state.settings = Some(reply.result);
                state.notice = None;
                drop(state);
                (self.on_appearance)(appearance);
                self.render();
            }
            Err(failure) => {
                let message = service::explain(&failure);
                self.state.borrow_mut().notice = Some(message);
                self.render();
            }
        }
    }

    fn apply(self: &Rc<Self>, change: Change) {
        let client = self.service.client();
        let weak = Rc::downgrade(self);
        service::spawn(async move { client.set(&[change]).await }, move |result| {
            if let Some(ui) = weak.upgrade() {
                ui.finish_set(result);
            }
        });
    }

    fn finish_set(self: &Rc<Self>, result: Result<sill_client::Reply<Settings>, Failure>) {
        self.generation.set(self.generation.get().wrapping_add(1));
        match result {
            Ok(reply) => {
                let appearance = reply.result.reader.appearance.clone();
                let mut state = self.state.borrow_mut();
                state.settings = Some(reply.result);
                state.notice = None;
                drop(state);
                (self.on_appearance)(appearance);
                self.render();
            }
            Err(failure) => {
                let paths = failure.invalid_paths();
                let message = if failure.code == Code::InvalidParams && !paths.is_empty() {
                    eprintln!("sill-shell: {}: {}", failure.message, paths.join(", "));
                    format!("The service refused this setting ({}).", paths.join(", "))
                } else {
                    service::explain(&failure)
                };
                let mut state = self.state.borrow_mut();
                state.notice = Some(message);
                drop(state);
                self.render();
            }
        }
    }

    fn load_status(self: &Rc<Self>) {
        let generation = self.status_generation.get().wrapping_add(1);
        self.status_generation.set(generation);
        let client = self.service.client();
        let weak = Rc::downgrade(self);
        service::spawn(
            async move { (generation, client.call::<ShelfDoc>("shelf.get", json!({})).await) },
            move |(generation, result)| {
                if let Some(ui) = weak.upgrade() {
                    ui.finish_status(generation, result);
                }
            },
        );
    }

    fn finish_status(self: &Rc<Self>, generation: u64, result: Result<sill_client::Reply<ShelfDoc>, Failure>) {
        if generation != self.status_generation.get() {
            return;
        }
        match result {
            Ok(reply) => {
                let mut state = self.state.borrow_mut();
                state.status = Some(reply.result.status);
                state.status_error = None;
                drop(state);
                if self.state.borrow().tab == Tab::Advanced {
                    self.render();
                }
            }
            Err(failure) => {
                let message = service::explain(&failure);
                let mut state = self.state.borrow_mut();
                state.status_error = Some(message);
                drop(state);
                if self.state.borrow().tab == Tab::Advanced {
                    self.render();
                }
            }
        }
    }

    fn check_models(self: &Rc<Self>) {
        let client = self.service.client();
        let weak = Rc::downgrade(self);
        service::spawn(async move { client.call::<ModelsDoc>("models.check", json!({})).await }, move |result| {
            if let Some(ui) = weak.upgrade() {
                ui.finish_check_models(result);
            }
        });
    }

    fn finish_check_models(self: &Rc<Self>, result: Result<sill_client::Reply<ModelsDoc>, Failure>) {
        match result {
            Ok(reply) => {
                let mut state = self.state.borrow_mut();
                let status = state.status.get_or_insert_with(StatusDoc::default);
                status.models = reply.result.models;
                state.status_error = None;
                drop(state);
                self.render();
            }
            Err(failure) => {
                let message = service::explain(&failure);
                let mut state = self.state.borrow_mut();
                state.status_error = Some(message);
                drop(state);
                self.render();
            }
        }
    }

    fn clear_articles(self: &Rc<Self>) {
        let client = self.service.client();
        let weak = Rc::downgrade(self);
        service::spawn(async move { client.clear().await }, move |result| {
            if let Some(ui) = weak.upgrade() {
                match result {
                    Ok(_) => {
                        ui.state.borrow_mut().notice = Some("Saved articles cleared. Kept articles stay.".to_owned());
                    }
                    Err(failure) => {
                        ui.state.borrow_mut().notice = Some(service::explain(&failure));
                    }
                }
                ui.render();
            }
        });
    }

    fn render(self: &Rc<Self>) {
        self.capturing.set(false);
        while let Some(child) = self.body.first_child() {
            self.body.remove(&child);
        }
        self.math_checks.borrow_mut().clear();

        let (tab, settings, status, notice, status_error) = {
            let state = self.state.borrow();
            (state.tab, state.settings.clone(), state.status.clone(), state.notice.clone(), state.status_error.clone())
        };
        for (which, button) in &self.tabs {
            let active = *which == tab;
            if button.is_active() != active {
                button.set_active(active);
            }
        }

        if let Some(notice) = &notice {
            let label = Label::new(Some(notice));
            label.add_css_class("sill-st-notice");
            label.set_xalign(0.0);
            label.set_wrap(true);
            label.set_margin_bottom(8);
            self.body.append(&label);
        }
        let Some(settings) = settings else {
            let label =
                Label::new(Some(if notice.is_some() { "Settings could not be read." } else { "Loading settings…" }));
            label.add_css_class("sill-st-status");
            label.set_xalign(0.0);
            self.body.append(&label);
            return;
        };

        match tab {
            Tab::Interests => self.build_interests(&settings),
            Tab::ReadingLevel => self.build_level(&settings),
            Tab::Updates => self.build_updates(&settings),
            Tab::General => self.build_general(&settings),
            Tab::Advanced => self.build_advanced(&settings, status.as_ref(), status_error.as_deref()),
        }
    }

    fn build_interests(self: &Rc<Self>, settings: &Settings) {
        let mut first = true;
        for (name, weight) in &settings.interests.topics.0 {
            let weak = Rc::downgrade(self);
            let topic = name.clone();
            let control = segmented(
                vec![(Weight::Less, "Less"), (Weight::Normal, "Normal"), (Weight::More, "More")],
                *weight,
                name,
                move |picked| {
                    if let Some(ui) = weak.upgrade() {
                        ui.apply(Change::Topic(topic.clone(), picked));
                    }
                },
            );
            push_row(&self.body, &mut first, name, None, &control);
        }

        let add_box = GtkBox::new(Orientation::Horizontal, 8);
        let entry = Entry::builder().placeholder_text("Topic").build();
        entry.add_css_class("sill-st-txt");
        entry.set_width_chars(18);
        entry.update_property(&[gtk::accessible::Property::Label("New topic")]);
        let add = Button::with_label("Add");
        add.add_css_class("sill-quiet-btn");
        add.update_property(&[gtk::accessible::Property::Label("Add topic")]);
        {
            let weak = Rc::downgrade(self);
            let entry_for_submit = entry.clone();
            let submit: Rc<dyn Fn()> = Rc::new(move || {
                let topic = entry_for_submit.text().trim().to_owned();
                if topic.is_empty() {
                    return;
                }
                if let Some(ui) = weak.upgrade() {
                    ui.apply(Change::Topic(topic, Weight::Normal));
                }
            });
            let clicked = submit.clone();
            add.connect_clicked(move |_| clicked());
            entry.connect_activate(move |_| submit());
        }
        add_box.append(&entry);
        add_box.append(&add);
        push_row(
            &self.body,
            &mut first,
            "Add a topic",
            Some("Plain words work: semiconductors, game theory, energy markets."),
            &add_box,
        );

        {
            let weak = Rc::downgrade(self);
            let control = segmented(
                vec![(Neighbouring::Off, "Off"), (Neighbouring::Some, "Some"), (Neighbouring::More, "More")],
                settings.interests.neighbouring,
                "Neighbouring subjects",
                move |picked| {
                    if let Some(ui) = weak.upgrade() {
                        ui.apply(Change::Neighbouring(picked));
                    }
                },
            );
            push_row(
                &self.body,
                &mut first,
                "Neighbouring subjects",
                Some(
                    "Some: about one article per selection from a subject next to yours. The why-line names the neighbour.",
                ),
                &control,
            );
        }
        {
            let weak = Rc::downgrade(self);
            let control = segmented(
                vec![(Primers::Off, "Off"), (Primers::Sometimes, "Sometimes"), (Primers::Often, "Often")],
                settings.interests.primers,
                "Evergreen primers",
                move |picked| {
                    if let Some(ui) = weak.upgrade() {
                        ui.apply(Change::Primers(picked));
                    }
                },
            );
            push_row(
                &self.body,
                &mut first,
                "Evergreen primers",
                Some("At most one per selection, tied to a current story when possible."),
                &control,
            );
        }
        {
            let control = Switch::new();
            control.set_active(settings.interests.show_why);
            control.set_valign(Align::Center);
            let weak = Rc::downgrade(self);
            control.connect_active_notify(move |widget| {
                if let Some(ui) = weak.upgrade() {
                    ui.apply(Change::ShowWhy(widget.is_active()));
                }
            });
            push_row(
                &self.body,
                &mut first,
                "Show why an article was picked",
                Some("One line under each quick summary."),
                &control,
            );
        }
    }

    fn build_level(self: &Rc<Self>, settings: &Settings) {
        let mut first = true;
        for (area, familiarity) in &settings.level.areas.0 {
            let weak = Rc::downgrade(self);
            let area_for_change = area.clone();
            let control = segmented(
                vec![
                    (Familiarity::New, "New to this"),
                    (Familiarity::Comfortable, "Comfortable"),
                    (Familiarity::Confident, "Confident"),
                ],
                *familiarity,
                area,
                move |picked| {
                    if let Some(ui) = weak.upgrade() {
                        ui.apply(Change::Area(area_for_change.clone(), picked));
                    }
                },
            );
            push_row(&self.body, &mut first, area.as_str(), None, &control);
        }

        let math_box = GtkBox::new(Orientation::Horizontal, 6);
        math_box.set_halign(Align::End);
        for (skill, label) in [
            (MathSkill::Algebra, "Algebra"),
            (MathSkill::Statistics, "Statistics"),
            (MathSkill::Calculus, "Calculus"),
            (MathSkill::LinearAlgebra, "Linear algebra"),
        ] {
            let check = CheckButton::with_label(label);
            check.add_css_class("sill-check");
            check.set_active(settings.level.math.contains(&skill));
            self.math_checks.borrow_mut().push((skill, check.clone()));
            let weak = Rc::downgrade(self);
            check.connect_toggled(move |_| {
                if let Some(ui) = weak.upgrade() {
                    let picked: Vec<MathSkill> = ui
                        .math_checks
                        .borrow()
                        .iter()
                        .filter(|(_, check)| check.is_active())
                        .map(|(skill, _)| *skill)
                        .collect();
                    let current = ui.state.borrow().settings.as_ref().map(|settings| settings.level.math.clone());
                    if current.as_deref() != Some(picked.as_slice()) {
                        ui.apply(Change::Math(picked));
                    }
                }
            });
            math_box.append(&check);
        }
        push_row(
            &self.body,
            &mut first,
            "Math I can follow",
            Some("Notes and primers stay inside what is ticked."),
            &math_box,
        );

        {
            let control = Switch::new();
            control.set_active(settings.level.stretch);
            control.set_valign(Align::Center);
            let weak = Rc::downgrade(self);
            control.connect_active_notify(move |widget| {
                if let Some(ui) = weak.upgrade() {
                    ui.apply(Change::Stretch(widget.is_active()));
                }
            });
            push_row(
                &self.body,
                &mut first,
                "Stretch reading",
                Some("Include one article a step above my level, with extra notes."),
                &control,
            );
        }
        {
            let weak = Rc::downgrade(self);
            let control = segmented(
                vec![(Notes::Off, "Off"), (Notes::KeyTerms, "Key terms"), (Notes::Detailed, "Detailed")],
                settings.level.notes,
                "Notes in the reader",
                move |picked| {
                    if let Some(ui) = weak.upgrade() {
                        ui.apply(Change::Notes(picked));
                    }
                },
            );
            push_row(
                &self.body,
                &mut first,
                "Notes in the reader",
                Some("Notes can also be switched off per article with N."),
                &control,
            );
        }
    }

    fn build_updates(self: &Rc<Self>, settings: &Settings) {
        let mut first = true;
        {
            let weak = Rc::downgrade(self);
            let options: Vec<(u8, &'static str)> = INTERVALS.into_iter().zip(["2 h", "4 h", "6 h", "8 h"]).collect();
            let control = segmented(options, settings.updates.interval_hours, "Update every", move |picked| {
                if let Some(ui) = weak.upgrade() {
                    ui.apply(Change::IntervalHours(picked));
                }
            });
            push_row(&self.body, &mut first, "Update every", Some("While the computer is awake."), &control);
        }
        {
            let spin = SpinButton::with_range(3.0, 8.0, 1.0);
            spin.set_digits(0);
            spin.set_numeric(true);
            spin.set_value(f64::from(settings.updates.articles));
            spin.add_css_class("sill-st-num");
            let weak = Rc::downgrade(self);
            spin.connect_value_changed(move |spin| {
                let value = spin.value_as_int();
                if !(3..=8).contains(&value) {
                    return;
                }
                let value = value as u32;
                if let Some(ui) = weak.upgrade() {
                    let same =
                        ui.state.borrow().settings.as_ref().is_some_and(|settings| settings.updates.articles == value);
                    if !same {
                        ui.apply(Change::Articles(value));
                    }
                }
            });
            push_row(
                &self.body,
                &mut first,
                "Most articles per update",
                Some("A selection may hold fewer than the maximum when fewer good articles are ready."),
                &spin,
            );
        }
        {
            let control = Switch::new();
            control.set_active(settings.updates.catch_up);
            control.set_valign(Align::Center);
            let weak = Rc::downgrade(self);
            control.connect_active_notify(move |widget| {
                if let Some(ui) = weak.upgrade() {
                    ui.apply(Change::CatchUp(widget.is_active()));
                }
            });
            push_row(
                &self.body,
                &mut first,
                "Catch up after sleep",
                Some("If an update was missed while asleep, run one after waking."),
                &control,
            );
        }
        {
            let weak = Rc::downgrade(self);
            let control = segmented(
                vec![(Swap::Away, "When I am away"), (Swap::Ask, "Only when I ask")],
                settings.updates.swap,
                "Refresh selection",
                move |picked| {
                    if let Some(ui) = weak.upgrade() {
                        ui.apply(Change::Swap(picked));
                    }
                },
            );
            push_row(
                &self.body,
                &mut first,
                "Refresh selection",
                Some("Sill never replaces articles while the pointer or keyboard focus is on it."),
                &control,
            );
        }
        {
            let control = Switch::new();
            control.set_active(settings.updates.paused);
            control.set_valign(Align::Center);
            let weak = Rc::downgrade(self);
            control.connect_active_notify(move |widget| {
                if let Some(ui) = weak.upgrade() {
                    ui.apply(Change::Paused(widget.is_active()));
                }
            });
            push_row(&self.body, &mut first, "Pause updates", Some("Saved articles stay readable."), &control);
        }
    }

    fn build_general(self: &Rc<Self>, settings: &Settings) {
        let mut first = true;
        {
            let weak = Rc::downgrade(self);
            let control = segmented(
                vec![(Edge::Left, "Left"), (Edge::Right, "Right")],
                settings.general.shelf_edge,
                "Shelf edge",
                move |picked| {
                    if let Some(ui) = weak.upgrade() {
                        ui.apply(Change::ShelfEdge(picked));
                    }
                },
            );
            push_row(
                &self.body,
                &mut first,
                "Shelf edge",
                Some("Which side of the primary monitor the shelf sits on."),
                &control,
            );
        }
        {
            let control = Switch::new();
            control.set_active(settings.general.start_at_login);
            control.set_valign(Align::Center);
            let weak = Rc::downgrade(self);
            control.connect_active_notify(move |widget| {
                if let Some(ui) = weak.upgrade() {
                    ui.apply(Change::StartAtLogin(widget.is_active()));
                }
            });
            push_row(
                &self.body,
                &mut first,
                "Start Sill when I log in",
                Some("Off until you turn it on. Sill then starts with the desktop and shows nothing but the shelf."),
                &control,
            );
        }
        {
            let control = GtkBox::new(Orientation::Horizontal, 8);
            control.set_halign(Align::End);
            let shortcut = Label::new(Some(&format::shortcut_label(&settings.general.shortcut)));
            shortcut.add_css_class("sill-meta");
            let change = Button::with_label(if self.capturing.get() { "Press keys…" } else { "Change" });
            change.add_css_class("sill-quiet-btn");
            change.update_property(&[gtk::accessible::Property::Label("Change shortcut")]);
            let controller = gtk::EventControllerKey::new();
            controller.set_propagation_phase(gtk::PropagationPhase::Capture);
            {
                let weak = Rc::downgrade(self);
                controller.connect_key_pressed(move |_, key, _, modifiers| {
                    let Some(ui) = weak.upgrade() else { return Propagation::Proceed };
                    if !ui.capturing.get() {
                        return Propagation::Proceed;
                    }
                    if key.name().is_some_and(|name| name == "Escape") {
                        ui.capturing.set(false);
                        ui.render();
                        return Propagation::Stop;
                    }
                    if let Some(accelerator) = format::parse_accelerator(key, modifiers) {
                        ui.capturing.set(false);
                        ui.apply(Change::Shortcut(accelerator));
                    }
                    Propagation::Stop
                });
            }
            change.add_controller(controller);
            {
                let weak = Rc::downgrade(self);
                change.connect_clicked(move |button| {
                    if let Some(ui) = weak.upgrade() {
                        ui.capturing.set(true);
                        button.set_label("Press keys…");
                        button.grab_focus();
                    }
                });
            }
            control.append(&shortcut);
            control.append(&change);
            push_row(
                &self.body,
                &mut first,
                "Shortcut to focus Sill",
                Some("Shows the desktop and moves keyboard focus to the shelf."),
                &control,
            );
        }
    }

    fn build_advanced(self: &Rc<Self>, settings: &Settings, status: Option<&StatusDoc>, status_error: Option<&str>) {
        let mut first = true;
        {
            let spin = SpinButton::with_range(2.0, 64.0, 1.0);
            spin.set_digits(0);
            spin.set_numeric(true);
            spin.set_value(f64::from(settings.advanced.call_limit));
            spin.add_css_class("sill-st-num");
            let weak = Rc::downgrade(self);
            spin.connect_value_changed(move |spin| {
                let value = spin.value_as_int();
                if !(2..=64).contains(&value) {
                    return;
                }
                let value = value as u32;
                if let Some(ui) = weak.upgrade() {
                    let same = ui
                        .state
                        .borrow()
                        .settings
                        .as_ref()
                        .is_some_and(|settings| settings.advanced.call_limit == value);
                    if !same {
                        ui.apply(Change::CallLimit(value));
                    }
                }
            });
            let help = match status.and_then(|status| status.calls.recent_per_update) {
                Some(recent) => format!(
                    "Model calls Sill may make per day. Recent updates used about {recent} each. Refresh uses saved articles first."
                ),
                None => "Model calls Sill may make per day. Refresh uses saved articles first.".to_owned(),
            };
            push_row(&self.body, &mut first, "Daily processing ceiling", Some(&help), &spin);
        }
        {
            let control = GtkBox::new(Orientation::Vertical, 6);
            control.set_halign(Align::End);
            let used = status.map(|status| status.calls.used);
            let limit = status
                .map(|status| status.calls.limit)
                .filter(|limit| *limit > 0)
                .unwrap_or(settings.advanced.call_limit);
            let row = GtkBox::new(Orientation::Horizontal, 8);
            let meter = ProgressBar::new();
            meter.add_css_class("sill-meter");
            meter.set_show_text(false);
            meter.set_size_request(160, 8);
            meter.set_valign(Align::Center);
            let fraction = if limit > 0 { f64::from(used.unwrap_or(0)) / f64::from(limit) } else { 0.0 };
            meter.set_fraction(fraction.clamp(0.0, 1.0));
            let text = match used {
                Some(used) => format!("{used} / {limit}"),
                None => format!("— / {limit}"),
            };
            let meter_text = match used {
                Some(used) => format!("{used} of {limit} model calls used today"),
                None => format!("Model calls used today unknown, limit {limit}"),
            };
            meter.update_property(&[
                gtk::accessible::Property::Label("Used today"),
                gtk::accessible::Property::ValueText(&meter_text),
            ]);
            let value = Label::new(Some(&text));
            value.add_css_class("sill-meta");
            row.append(&meter);
            row.append(&value);
            control.append(&row);
            if let Some(status) = status {
                let split = Label::new(Some(&format!(
                    "Primary {} · Fallback {}",
                    status.calls.by_role.primary, status.calls.by_role.fallback
                )));
                split.add_css_class("sill-meta");
                split.set_xalign(1.0);
                control.append(&split);
            }
            push_row(
                &self.body,
                &mut first,
                "Used today",
                Some(
                    "Sill's own count, with the split between the primary and fallback models. It cannot see the overall usage of your provider.",
                ),
                &control,
            );
        }
        {
            let control = GtkBox::new(Orientation::Vertical, 6);
            control.set_halign(Align::End);
            let summaries_off = matches!(status.and_then(|status| status.summaries), Some(Summaries::Off));
            let help = if summaries_off {
                "Summaries are off until a model is ready. Check again after the key is set up.".to_owned()
            } else {
                "Sill writes with the primary model first and uses the fallback when the primary is unavailable. Each article records which one wrote its summary.".to_owned()
            };
            let model_list = GtkBox::new(Orientation::Vertical, 2);
            model_list.set_halign(Align::End);
            match status {
                Some(status) if !status.models.is_empty() => {
                    for model in &status.models {
                        let role = match model.role {
                            Some(Role::Primary) => "Primary model",
                            Some(Role::Fallback) => "Fallback model",
                            None => "Model",
                        };
                        let state = match model.state {
                            Some(ModelState::Ready) => "Ready",
                            Some(ModelState::SignedOut) => "Key refused",
                            Some(ModelState::Missing) => "Key not set up",
                            Some(ModelState::PlanLimit) => "Plan limit reached",
                            Some(ModelState::Unknown) | None => "Not checked",
                        };
                        let line = Label::new(Some(&format!("{role} · {state}")));
                        line.add_css_class("sill-meta");
                        line.set_xalign(1.0);
                        line.set_selectable(false);
                        model_list.append(&line);
                    }
                }
                Some(_) => {
                    let line = Label::new(Some("No model states were read."));
                    line.add_css_class("sill-st-status");
                    model_list.append(&line);
                }
                None => {
                    let text = status_error.unwrap_or("Reading model status…");
                    let line = Label::new(Some(text));
                    line.add_css_class("sill-st-status");
                    model_list.append(&line);
                }
            }
            if summaries_off {
                let again = Button::with_label("Check again");
                again.add_css_class("sill-quiet-btn");
                again.update_property(&[gtk::accessible::Property::Label("Check models again")]);
                let weak = Rc::downgrade(self);
                again.connect_clicked(move |_| {
                    if let Some(ui) = weak.upgrade() {
                        ui.check_models();
                    }
                });
                model_list.append(&again);
            }
            control.append(&model_list);
            push_row(&self.body, &mut first, "Models", Some(&help), &control);
        }
        {
            let control = Switch::new();
            control.set_active(settings.advanced.full_text_retrieval);
            control.set_valign(Align::Center);
            let weak = Rc::downgrade(self);
            control.connect_active_notify(move |widget| {
                if let Some(ui) = weak.upgrade() {
                    ui.apply(Change::FullTextRetrieval(widget.is_active()));
                }
            });
            push_row(
                &self.body,
                &mut first,
                "Full-text retrieval",
                Some(
                    "Sends the article's address to Wallhop to fetch the full text. Not every article can be retrieved. When it fails, Sill shows the excerpt and looks for readable coverage of the same story.",
                ),
                &control,
            );
        }
        {
            let control = Switch::new();
            control.set_active(settings.advanced.prefer_free);
            control.set_valign(Align::Center);
            let weak = Rc::downgrade(self);
            control.connect_active_notify(move |widget| {
                if let Some(ui) = weak.upgrade() {
                    ui.apply(Change::PreferFree(widget.is_active()));
                }
            });
            push_row(
                &self.body,
                &mut first,
                "Prefer freely readable sources",
                Some(
                    "When Sill can choose between similar coverage, it picks an article you can open without a subscription.",
                ),
                &control,
            );
        }
        {
            let clear = Button::with_label("Clear");
            clear.add_css_class("sill-quiet-btn");
            clear.update_property(&[gtk::accessible::Property::Label("Clear saved articles, keeping kept articles")]);
            let weak = Rc::downgrade(self);
            clear.connect_clicked(move |_| {
                if let Some(ui) = weak.upgrade() {
                    ui.clear_articles();
                }
            });
            push_row(
                &self.body,
                &mut first,
                "Saved articles",
                Some("Clear removes saved articles. Kept ones stay."),
                &clear,
            );
        }
    }
}

fn push_row(
    body: &GtkBox,
    first: &mut bool,
    label: &str,
    help: Option<&str>,
    control: &(impl IsA<gtk::Widget> + Clone),
) {
    let row = GtkBox::new(Orientation::Horizontal, 24);
    row.add_css_class("sill-st-row");
    if *first {
        row.add_css_class("sill-first");
        *first = false;
    }
    let left = GtkBox::new(Orientation::Vertical, 2);
    left.set_hexpand(true);
    left.set_valign(Align::Center);
    let title = Label::new(Some(label));
    title.add_css_class("sill-st-label");
    title.set_xalign(0.0);
    title.set_wrap(true);
    left.append(&title);
    if let Some(help) = help {
        let text = Label::new(Some(help));
        text.add_css_class("sill-st-help");
        text.set_xalign(0.0);
        text.set_wrap(true);
        text.set_max_width_chars(44);
        left.append(&text);
    }
    row.append(&left);
    let widget: gtk::Widget = control.clone().upcast();
    widget.set_valign(Align::Center);
    if let Some(switch) = widget.downcast_ref::<Switch>() {
        switch.update_property(&[gtk::accessible::Property::Label(label)]);
    } else if let Some(spin) = widget.downcast_ref::<SpinButton>() {
        spin.update_property(&[gtk::accessible::Property::Label(label)]);
    }
    if let Some(help) = help {
        widget.update_property(&[gtk::accessible::Property::Description(help)]);
    }
    row.append(&widget);
    body.append(&row);
}

fn segmented<T: Clone + PartialEq + 'static>(
    options: Vec<(T, &'static str)>,
    selected: T,
    context: &str,
    on_pick: impl Fn(T) + 'static,
) -> GtkBox {
    let boxed = GtkBox::new(Orientation::Horizontal, 0);
    boxed.add_css_class("sill-seg");
    boxed.set_halign(Align::End);
    boxed.set_accessible_role(gtk::AccessibleRole::Group);
    boxed.update_property(&[gtk::accessible::Property::Label(context)]);
    let on_pick = Rc::new(on_pick);
    let mut first: Option<ToggleButton> = None;
    let mut buttons: Vec<ToggleButton> = Vec::new();
    for (value, label) in options {
        let button = ToggleButton::with_label(label);
        button.add_css_class("sill-seg-btn");
        button.update_property(&[gtk::accessible::Property::Label(&format!("{context}: {label}"))]);
        if let Some(first) = &first {
            button.set_group(Some(first));
        } else {
            first = Some(button.clone());
        }
        if value == selected {
            button.set_active(true);
        }
        let pick = on_pick.clone();
        let picked = value.clone();
        button.connect_toggled(move |button| {
            if button.is_active() {
                pick(picked.clone());
            }
        });
        boxed.append(&button);
        buttons.push(button);
    }
    if buttons.len() > 1 {
        // Radio-group behaviour: Left/Right/Home/End move focus and select.
        let buttons = Rc::new(buttons);
        let keys = gtk::EventControllerKey::new();
        keys.set_propagation_phase(gtk::PropagationPhase::Bubble);
        keys.connect_key_pressed(move |_, key, _, modifiers| {
            if modifiers.intersects(
                gtk::gdk::ModifierType::CONTROL_MASK
                    | gtk::gdk::ModifierType::ALT_MASK
                    | gtk::gdk::ModifierType::SUPER_MASK,
            ) {
                return Propagation::Proceed;
            }
            let Some(name) = key.name() else {
                return Propagation::Proceed;
            };
            let Some(index) = buttons.iter().position(|button| button.has_focus()) else {
                return Propagation::Proceed;
            };
            let len = buttons.len();
            let next = match name.as_str() {
                "Left" | "KP_Left" => (index + len - 1) % len,
                "Right" | "KP_Right" => (index + 1) % len,
                "Home" | "KP_Home" => 0,
                "End" | "KP_End" => len - 1,
                _ => return Propagation::Proceed,
            };
            if next != index {
                buttons[next].set_active(true);
                buttons[next].grab_focus();
            }
            Propagation::Stop
        });
        boxed.add_controller(keys);
    }
    boxed
}
#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn settings_tab_names_round_trip_and_unknown_names_do_not_open_a_tab() {
        for tab in TABS {
            assert_eq!(Tab::from_name(&tab.label().to_ascii_lowercase()), Some(tab));
        }
        assert_eq!(Tab::from_name("interests"), Some(Tab::Interests));
        assert_eq!(Tab::from_name("level"), Some(Tab::ReadingLevel));
        assert_eq!(Tab::from_name("updates"), Some(Tab::Updates));
        assert_eq!(Tab::from_name("general"), Some(Tab::General));
        assert_eq!(Tab::from_name("advanced"), Some(Tab::Advanced));
        assert_eq!(Tab::from_name("missing"), None);
    }

    #[test]
    fn advanced_status_reads_r13_calls_and_models() {
        let shelf: ShelfDoc = serde_json::from_value(json!({
            "status": {
                "state": "up_to_date",
                "updating": false,
                "offline": false,
                "paused": false,
                "summaries": "off",
                "updated_at": null,
                "checked_at": null,
                "next_update_at": null,
                "failed_update_at": null,
                "preparing": null,
                "calls": {
                    "day": "2026-12-19",
                    "used": 6,
                    "limit": 40,
                    "by_role": {"primary": 5, "fallback": 1},
                    "recent_per_update": 3
                },
                "models": [
                    {"model": "claude-sonnet", "role": "primary", "state": "signed_out", "checked_at": null},
                    {"model": "gpt-6.1-terra", "role": "fallback", "state": "missing", "checked_at": null}
                ]
            }
        }))
        .expect("r13 shelf status parses");
        assert_eq!(shelf.status.summaries, Some(Summaries::Off));
        assert_eq!(shelf.status.calls.used, 6);
        assert_eq!(shelf.status.calls.limit, 40);
        assert_eq!(shelf.status.calls.by_role.primary, 5);
        assert_eq!(shelf.status.calls.by_role.fallback, 1);
        assert_eq!(shelf.status.calls.recent_per_update, Some(3));
        assert_eq!(shelf.status.models.len(), 2);
        assert_eq!(shelf.status.models[0].role, Some(Role::Primary));
        assert_eq!(shelf.status.models[0].state, Some(ModelState::SignedOut));
        assert_eq!(shelf.status.models[1].role, Some(Role::Fallback));
        assert_eq!(shelf.status.models[1].state, Some(ModelState::Missing));
    }
}
