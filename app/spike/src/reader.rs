//! The reader window: the source's text in one column, margin notes beside the
//! block they explain, a popover in place of the margin below 900 px, Notes off.
//! Layout numbers are the design's tokens. Wording that the design owns is
//! stood in for and marked as such.
use std::cell::{Cell, RefCell};
use std::collections::HashMap;
use std::rc::Rc;

use adw::prelude::*;
use gtk::{gio, glib};
use serde_json::json;
use sill_app_spike::doc::{Access, Ai, Article, Block, Item, Mark, Notation, Note, Span};
use sill_app_spike::prose::{self, Prose};
use sill_app_spike::{log_event, service};

const MEASURE: i32 = 640; // reader-measure
const NOTES_WIDTH: i32 = 240; // notes-width
const GUTTER: i32 = 48; // space-7
const NARROW_BELOW: f64 = 900.0;

pub struct Reader {
    window: adw::ApplicationWindow,
    title: adw::WindowTitle,
    scroller: gtk::ScrolledWindow,
    notes_button: gtk::ToggleButton,
    article: RefCell<Option<Article>>,
    notes_on: Cell<bool>,
    narrow: Cell<bool>,
    // What the current rendering consists of.
    clamp: RefCell<Option<adw::Clamp>>,
    columns: RefCell<Vec<gtk::Box>>,
    cards: RefCell<HashMap<String, gtk::Box>>,
    proses: RefCell<Vec<Prose>>,
    active: RefCell<Option<String>>,
}

thread_local! {
    static READER: RefCell<Option<Rc<Reader>>> = const { RefCell::new(None) };
}

/// Opens the article in the one reader window and presents it. The window is
/// presented before anything is read, so it never waits on the service.
pub fn open(app: &adw::Application, selection: &str, article: &str) {
    let reader = READER.with_borrow(|open| open.clone()).unwrap_or_else(|| {
        let reader = Reader::new(app);
        READER.set(Some(reader.clone()));
        reader
    });
    reader.window.present();
    log_event("Reader", json!({"ev": "presented", "selection": selection, "article": article}));
    reader.load(article.to_string());
}

fn text(label: &str, css_class: &str) -> gtk::Label {
    gtk::Label::builder().label(label).wrap(true).xalign(0.0).selectable(true).css_classes([css_class]).build()
}

fn heading(label: &str, level: i32, css_class: &str) -> gtk::Label {
    let heading = gtk::Label::builder()
        .label(label)
        .wrap(true)
        .xalign(0.0)
        .accessible_role(gtk::AccessibleRole::Heading)
        .css_classes([css_class])
        .build();
    heading.update_property(&[gtk::accessible::Property::Level(level)]);
    heading
}

/// Stands in for wording the design owns: what replaces content that is not shown.
fn stand_in(label: &str) -> gtk::Label {
    text(label, "rd-stand-in")
}

fn note_card(note: &Note) -> gtk::Box {
    let card = gtk::Box::builder()
        .orientation(gtk::Orientation::Vertical)
        .accessible_role(gtk::AccessibleRole::Note)
        .css_classes(["rd-note"])
        .build();
    card.append(&gtk::Label::builder().label(&note.term).xalign(0.0).css_classes(["rd-note-term"]).build());
    card.append(&gtk::Label::builder().label(&note.text).wrap(true).xalign(0.0).build());
    // Spike wording. It tells a screen reader the note is AI text about this term.
    card.update_property(&[gtk::accessible::Property::Label(&format!("AI note: {}", note.term))]);
    card
}

impl Reader {
    fn new(app: &adw::Application) -> Rc<Self> {
        let title = adw::WindowTitle::new("", "");
        let notes_button = gtk::ToggleButton::builder().label("Notes").action_name("win.notes").build();
        let header = adw::HeaderBar::builder().title_widget(&title).build();
        header.pack_end(&notes_button);
        let scroller =
            gtk::ScrolledWindow::builder().hscrollbar_policy(gtk::PolicyType::Never).vexpand(true).build();
        let view = adw::ToolbarView::new();
        view.add_top_bar(&header);
        view.set_content(Some(&scroller));
        let window = adw::ApplicationWindow::builder()
            .application(app)
            .title("Sill reader")
            .default_width(1100)
            .default_height(800)
            .width_request(360)
            .height_request(300)
            .content(&view)
            .build();

        let reader = Rc::new(Reader {
            window,
            title,
            scroller,
            notes_button,
            article: RefCell::new(None),
            notes_on: Cell::new(true),
            narrow: Cell::new(false),
            clamp: RefCell::new(None),
            columns: RefCell::new(Vec::new()),
            cards: RefCell::new(HashMap::new()),
            proses: RefCell::new(Vec::new()),
            active: RefCell::new(None),
        });

        // N turns Notes off and on (the design's key). A stateful action keeps
        // the header button and the key in step.
        let notes = gio::SimpleAction::new_stateful("notes", None, &true.to_variant());
        let weak = Rc::downgrade(&reader);
        notes.connect_activate(move |action, _| {
            let Some(reader) = weak.upgrade() else { return };
            let on = !reader.notes_on.get();
            reader.notes_on.set(on);
            action.set_state(&on.to_variant());
            reader.render();
        });
        reader.window.add_action(&notes);

        // Below 900 px the margin folds away and a term opens its note as a popover.
        let breakpoint = adw::Breakpoint::new(adw::BreakpointCondition::new_length(
            adw::BreakpointConditionLengthType::MaxWidth,
            NARROW_BELOW,
            adw::LengthUnit::Px,
        ));
        let weak = Rc::downgrade(&reader);
        breakpoint.connect_apply(move |_| weak.upgrade().map(|reader| reader.set_narrow(true)).unwrap_or(()));
        let weak = Rc::downgrade(&reader);
        breakpoint.connect_unapply(move |_| weak.upgrade().map(|reader| reader.set_narrow(false)).unwrap_or(()));
        reader.window.add_breakpoint(breakpoint);

        reader.window.connect_is_active_notify(|window| {
            log_event("Reader", json!({"ev": "active", "value": window.is_active()}));
        });
        reader.window.connect_close_request(|_| {
            READER.set(None);
            glib::Propagation::Proceed
        });
        reader
    }

    fn load(self: &Rc<Self>, id: String) {
        self.show_status("Opening", "");
        let weak = Rc::downgrade(self);
        glib::spawn_future_local(async move {
            let started = std::time::Instant::now();
            let result = service::call("article.get", json!({"id": id})).await.and_then(|document| {
                serde_json::from_value::<Article>(document)
                    .map_err(|e| service::Failure { code: "bad_document".into(), message: e.to_string() })
            });
            let Some(reader) = weak.upgrade() else { return };
            let ms = started.elapsed().as_millis() as u64;
            match result {
                Ok(article) => {
                    log_event("Reader", json!({"ev": "loaded", "article": id, "blocks": article.body.len(), "ms": ms}));
                    reader.article.replace(Some(article));
                    reader.active.replace(None);
                    reader.render();
                }
                Err(failure) => {
                    // The service's message is for the log. The window says what happened in its own words.
                    log_event("Reader", json!({"ev": "load-failed", "article": id, "code": failure.code, "message": failure.message, "ms": ms}));
                    reader.article.replace(None);
                    // Stand-in wording. The design has the states for an expired article and a stopped service.
                    let said = match failure.code.as_str() {
                        "not_found" => "It is no longer saved.",
                        "transport" => "Sill's service is not running or did not answer.",
                        _ => "Something went wrong while reading it.",
                    };
                    reader.show_status("This article could not be opened", said);
                }
            }
        });
    }

    fn show_status(&self, title: &str, description: &str) {
        self.notes_button.set_visible(false);
        self.scroller.set_child(Some(&adw::StatusPage::builder().title(title).description(description).build()));
    }

    fn set_narrow(&self, narrow: bool) {
        self.narrow.set(narrow);
        for column in self.columns.borrow().iter() {
            column.set_visible(!narrow);
        }
        self.size_column();
        log_event("Reader", json!({"ev": "layout", "narrow": narrow}));
    }

    /// The text column never exceeds the reading measure, with or without the margin beside it.
    fn size_column(&self) {
        let margin = !self.narrow.get() && !self.columns.borrow().is_empty();
        let width = if margin { MEASURE + GUTTER + NOTES_WIDTH } else { MEASURE };
        if let Some(clamp) = self.clamp.borrow().as_ref() {
            clamp.set_maximum_size(width);
            clamp.set_tightening_threshold(width);
        }
    }

    fn prose(self: &Rc<Self>, role: gtk::AccessibleRole, css_class: &str, text: &str, marks: &[Mark], terms: &[(&str, Span, &str)]) -> Prose {
        let prose = Prose::new(role, css_class);
        prose.set_hexpand(true);
        prose.show(prose::build(text, marks, terms));
        let weak = Rc::downgrade(self);
        prose.on_link(move |prose, uri| {
            let Some(reader) = weak.upgrade() else { return };
            match uri.strip_prefix(prose::TERM_SCHEME) {
                Some(key) => reader.term_activated(prose, key),
                // A source link. The product asks before leaving for the browser; the spike only records it.
                None => log_event("Reader", json!({"ev": "source-link", "uri": uri})),
            }
        });
        self.proses.borrow_mut().push(prose.clone());
        prose
    }

    /// A click, or Enter on a focused term.
    fn term_activated(&self, prose: &Prose, key: &str) {
        log_event("Reader", json!({"ev": "term", "key": key, "narrow": self.narrow.get()}));
        if self.narrow.get() {
            let article = self.article.borrow();
            let Some(note) = article.as_ref().and_then(|a| a.ai.as_ref()).and_then(|ai| ai.notes.iter().find(|n| n.key == key))
            else {
                return;
            };
            let popover = gtk::Popover::builder().child(&note_card(note)).build();
            popover.set_parent(prose);
            popover.set_pointing_to(prose.term_rectangle(key).as_ref());
            popover.connect_closed(|popover| {
                let popover = popover.clone();
                glib::idle_add_local_once(move || popover.unparent());
            });
            popover.popup();
            return;
        }
        // Wide: highlight the note in the margin, and the term with it. Again turns it off.
        let now = if self.active.borrow().as_deref() == Some(key) { None } else { Some(key.to_string()) };
        for (card_key, card) in self.cards.borrow().iter() {
            if now.as_deref() == Some(card_key.as_str()) { card.add_css_class("is-on") } else { card.remove_css_class("is-on") }
        }
        for prose in self.proses.borrow().iter() {
            prose.set_active(now.as_deref());
        }
        self.active.replace(now);
    }

    fn list(self: &Rc<Self>, ordered: bool, items: &[Item]) -> gtk::Box {
        let list = gtk::Box::builder()
            .orientation(gtk::Orientation::Vertical)
            .accessible_role(gtk::AccessibleRole::List)
            .css_classes(["rd-list"])
            .build();
        let mut counters = [0u32; 4];
        for item in items {
            // A nested list keeps its depth; flattening it would change its meaning.
            let level = item.level.min(3) as usize;
            counters[level] += 1;
            counters[level + 1..].fill(0);
            let marker = if ordered { format!("{}.", counters[level]) } else { "•".into() };
            let line = gtk::Box::builder()
                .spacing(8)
                .margin_start(24 * level as i32)
                .accessible_role(gtk::AccessibleRole::ListItem)
                .build();
            line.append(&gtk::Label::builder().label(marker).valign(gtk::Align::Start).css_classes(["rd-item"]).build());
            line.append(&self.prose(gtk::AccessibleRole::Paragraph, "rd-item", &item.text, &item.marks, &[]));
            list.append(&line);
        }
        list
    }

    fn table(caption: Option<&str>, header_rows: usize, truncated: bool, rows: &[Vec<String>]) -> gtk::Box {
        let outer = gtk::Box::builder().orientation(gtk::Orientation::Vertical).css_classes(["rd-block"]).build();
        if let Some(caption) = caption {
            outer.append(&text(caption, "rd-caption"));
        }
        let grid = gtk::Grid::builder()
            .column_spacing(24)
            .row_spacing(6)
            .accessible_role(gtk::AccessibleRole::Table)
            .build();
        for (r, cells) in rows.iter().enumerate() {
            for (c, cell) in cells.iter().enumerate() {
                let header = r < header_rows;
                let role = if header { gtk::AccessibleRole::ColumnHeader } else { gtk::AccessibleRole::Cell };
                let label = gtk::Label::builder().label(cell).xalign(0.0).selectable(true).accessible_role(role).build();
                if header {
                    label.add_css_class("heading");
                }
                label.update_relation(&[
                    gtk::accessible::Relation::RowIndex(r as i32 + 1),
                    gtk::accessible::Relation::ColIndex(c as i32 + 1),
                ]);
                grid.attach(&label, c as i32, r as i32, 1, 1);
            }
        }
        grid.update_relation(&[
            gtk::accessible::Relation::RowCount(rows.len() as i32),
            gtk::accessible::Relation::ColCount(rows.first().map_or(0, Vec::len) as i32),
        ]);
        // A wide table scrolls sideways inside the column instead of widening it.
        outer.append(
            &gtk::ScrolledWindow::builder().vscrollbar_policy(gtk::PolicyType::Never).child(&grid).build(),
        );
        if truncated {
            outer.append(&stand_in("The table continues at the source."));
        }
        outer
    }

    fn block(self: &Rc<Self>, block: &Block, terms: &[(&str, Span, &str)]) -> gtk::Widget {
        match block {
            Block::Paragraph { text, marks } => {
                self.prose(gtk::AccessibleRole::Paragraph, "rd-text", text, marks, terms).upcast()
            }
            Block::Quote { text, marks } => {
                self.prose(gtk::AccessibleRole::BlockQuote, "rd-quote", text, marks, terms).upcast()
            }
            Block::Heading { level, text } => heading(text, *level as i32 + 1, "rd-h").upcast(),
            Block::List { ordered, items } => self.list(*ordered, items).upcast(),
            Block::Table { caption, header_rows, truncated, rows } => {
                Self::table(caption.as_deref(), *header_rows, *truncated, rows).upcast()
            }
            Block::Code { lines } => gtk::ScrolledWindow::builder()
                .vscrollbar_policy(gtk::PolicyType::Never)
                .css_classes(["rd-block"])
                .child(&gtk::Label::builder().label(lines.join("\n")).xalign(0.0).selectable(true).css_classes(["rd-code"]).build())
                .build()
                .upcast(),
            // Plain-text notation is shown as it is. TeX and MathML are kept by the service and not drawn yet.
            Block::Math { notation: Notation::Text, source } => text(source, "rd-text").upcast(),
            Block::Math { .. } => stand_in("A formula is not shown.").upcast(),
            Block::Figure { media, caption, alt } => {
                let figure = gtk::Box::builder().orientation(gtk::Orientation::Vertical).css_classes(["rd-block"]).build();
                let media = serde_json::json!(media);
                figure.append(&stand_in(&format!("Not shown: {}.", media.as_str().unwrap_or("media"))));
                for line in [caption, alt].into_iter().flatten() {
                    figure.append(&text(line, "rd-caption"));
                }
                figure.upcast()
            }
            Block::Correction { text: correction } => text(correction, "rd-correction").upcast(),
            Block::Omitted { what } => stand_in(&format!("Not shown: {what}.")).upcast(),
            Block::Unknown => stand_in("Not shown: content this version cannot draw.").upcast(),
        }
    }

    fn render(self: &Rc<Self>) {
        let article = self.article.borrow();
        let Some(article) = article.as_ref() else { return };
        // Without AI text the reader shows only the source's words and has no Notes control.
        let ai: Option<&Ai> = article.ai.as_ref();
        let notes: Option<&Ai> = ai.filter(|_| self.notes_on.get());
        self.title.set_title(&article.source.name);
        self.notes_button.set_visible(ai.is_some());
        self.proses.borrow_mut().clear();
        let mut cards = HashMap::new();
        let mut columns = Vec::new();

        let grid = gtk::Grid::builder()
            .column_spacing(GUTTER)
            .accessible_role(gtk::AccessibleRole::Article)
            .build();
        let mut row = 0;
        match ai {
            Some(ai) => {
                grid.attach(&heading(&ai.headline_rewritten, 1, "rd-title"), 0, row, 1, 1);
                grid.attach(&text(&article.headline_original, "rd-original"), 0, row + 1, 1, 1);
                row += 2;
            }
            None => {
                grid.attach(&heading(&article.headline_original, 1, "rd-title-source"), 0, row, 1, 1);
                row += 1;
            }
        }
        if let Some(ai) = notes.filter(|ai| !ai.context.is_empty()) {
            let well = gtk::Box::builder().orientation(gtk::Orientation::Vertical).css_classes(["rd-well"]).build();
            well.append(&gtk::Label::builder().label("AI").xalign(0.0).css_classes(["rd-note-term"]).build());
            for point in &ai.context {
                well.append(&text(point, "rd-context"));
            }
            grid.attach(&well, 0, row, 1, 1);
            row += 1;
        }

        for (index, block) in article.body.iter().enumerate() {
            let note_text = |key: &str| notes.and_then(|ai| ai.notes.iter().find(|n| n.key == key)).map(|n| n.text.as_str());
            let terms: Vec<(&str, Span, &str)> = notes
                .map(|ai| ai.terms.iter().filter(|t| t.block == index).collect::<Vec<_>>())
                .unwrap_or_default()
                .into_iter()
                .filter_map(|t| Some((t.key.as_str(), t.span, note_text(&t.key)?)))
                .collect();
            let widget = self.block(block, &terms);
            grid.attach(&widget, 0, row, 1, 1);

            // A note sits beside the first block its term occurs in.
            let Some(ai) = notes else {
                row += 1;
                continue;
            };
            let first_here = |key: &str| ai.terms.iter().find(|t| t.key == key).is_some_and(|t| t.block == index);
            let mut beside: Vec<&Note> = Vec::new();
            for (key, _, _) in &terms {
                if first_here(key) && !beside.iter().any(|n| n.key == *key) {
                    beside.extend(ai.notes.iter().find(|n| n.key == *key));
                }
            }
            if !beside.is_empty() {
                let column = gtk::Box::builder()
                    .orientation(gtk::Orientation::Vertical)
                    .width_request(NOTES_WIDTH)
                    .valign(gtk::Align::Start)
                    .visible(!self.narrow.get())
                    .build();
                let mut related: Vec<gtk::Accessible> = Vec::new();
                for note in beside {
                    let card = note_card(note);
                    column.append(&card);
                    related.push(card.clone().upcast());
                    cards.insert(note.key.clone(), card);
                }
                // Tells assistive technology which notes explain this paragraph.
                if let Some(prose) = widget.downcast_ref::<Prose>() {
                    prose.label().update_relation(&[gtk::accessible::Relation::Details(&related.iter().collect::<Vec<_>>())]);
                }
                grid.attach(&column, 1, row, 1, 1);
                columns.push(column);
            }
            row += 1;
        }

        // Stand-in wording for an article Sill holds only part of.
        let ends = match article.access {
            Access::Full => None,
            Access::Partial => Some("The retrieved text ends here."),
            Access::None => Some("Only the publisher's excerpt is shown."),
        };
        if let Some(ends) = ends {
            grid.attach(&stand_in(ends), 0, row, 1, 1);
            row += 1;
        }
        if !article.deeper.is_empty() {
            grid.attach(&heading("Go deeper", 2, "rd-h"), 0, row, 1, 1);
            row += 1;
            for deeper in &article.deeper {
                let button = gtk::Button::builder().label(format!("{}: {}", deeper.label, deeper.headline)).halign(gtk::Align::Start).build();
                grid.attach(&button, 0, row, 1, 1);
                row += 1;
            }
        }
        if let Some(ai) = ai {
            // The identifier as the CLI reported it. The display name is the design's.
            let written = format!("Written by {} ({})", ai.written_by.provider, ai.written_by.model);
            grid.attach(&text(&written, "rd-caption"), 0, row, 1, 1);
        }

        // The page margins sit outside the clamp, so the text column is the full measure.
        let clamp = adw::Clamp::builder().child(&grid).margin_top(48).margin_bottom(64).margin_start(32).margin_end(32).build();
        self.scroller.set_child(Some(&clamp));
        self.clamp.replace(Some(clamp));
        self.columns.replace(columns);
        self.cards.replace(cards);
        self.size_column();
        log_event("Reader", json!({"ev": "rendered", "notes": notes.is_some(), "margin_notes": self.cards.borrow().len(), "narrow": self.narrow.get()}));
    }
}

pub const CSS: &str = r#"
.rd-title { font-size: 28px; font-weight: 600; margin-bottom: 8px; }
.rd-title-source { font-family: Newsreader, serif; font-size: 30px; font-weight: 500; margin-bottom: 24px; }
.rd-original, .rd-caption { font-size: 14px; opacity: 0.7; margin-bottom: 24px; }
.rd-text, .rd-quote, .rd-item, .rd-correction { font-family: Newsreader, serif; font-size: 19px; line-height: 31px; }
.rd-text, .rd-quote, .rd-correction, .rd-list, .rd-block { margin-bottom: 24px; }
.rd-quote { margin-left: 24px; font-style: italic; }
.rd-text link, .rd-quote link, .rd-item link { color: inherit; }
.rd-h { font-size: 22px; font-weight: 600; margin: 8px 0 12px; }
.rd-code { font-family: monospace; font-size: 14px; }
.rd-well { background: #16302c; border-radius: 8px; padding: 12px; margin-bottom: 24px; }
.rd-context { font-size: 15px; }
.rd-note { border-top: 2px solid #7fd6c2; padding-top: 8px; margin: 6px 0 12px; font-size: 14px; }
.rd-note.is-on { background: #16302c; box-shadow: 0 0 0 6px #16302c; }
.rd-note-term { font-family: "IBM Plex Mono", monospace; font-size: 12px; color: #7fd6c2; }
.rd-stand-in { font-size: 14px; opacity: 0.7; border: 1px dashed alpha(currentColor, 0.4); border-radius: 8px; padding: 8px 12px; margin-bottom: 24px; }
"#;
