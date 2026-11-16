//! One block of source text with the terms a margin note explains.
//!
//! The native pattern under test: a `GtkLabel` carries the text, so wrapping,
//! selection, links, keyboard focus on each link and the accessible text
//! interface all come from GTK. A term is a link inside that label. The one
//! thing Pango cannot draw is the design's dotted underline, so this widget
//! wraps the label and strokes the dots itself, from the label's own layout.
use std::cell::{OnceCell, RefCell};
use std::ops::Range;

use gtk::prelude::*;
use gtk::subclass::prelude::*;
use gtk::{gdk, glib, graphene, gsk, pango};

use crate::doc::{self, Mark, Span};

pub const TERM_SCHEME: &str = "sill-term:";
/// The design's `note` colour (Ink theme).
const NOTE: gdk::RGBA = gdk::RGBA::new(0.498, 0.839, 0.761, 1.0);
const NOTE_SOFT: gdk::RGBA = gdk::RGBA::new(0.086, 0.188, 0.173, 1.0);

/// Where a term sits in the label's displayed text, in UTF-8 bytes.
pub struct TermRange {
    pub key: String,
    pub bytes: Range<usize>,
}

/// A block's text as Pango markup, and where its terms ended up.
pub struct Built {
    pub markup: String,
    pub terms: Vec<TermRange>,
}

/// Builds markup from source text, the source's own marks and the term spans.
/// The text is cut at every span edge and each piece is escaped and wrapped on
/// its own, so no span can inject markup and a dropped span moves no other.
/// `terms` is `(key, span, note text)`; pass none when Notes is off.
pub fn build(text: &str, marks: &[Mark], terms: &[(&str, Span, &str)]) -> Built {
    // Marks of one type are held to the same rule as terms: read in order, and
    // one that is out of range, cuts a cluster or overlaps one already kept is dropped.
    let mut kinds: Vec<&str> = marks.iter().map(|mark| mark.kind.as_str()).collect();
    kinds.sort_unstable();
    kinds.dedup();
    let mut kept: Vec<(&Mark, Range<usize>)> = Vec::new();
    for kind in kinds {
        let of_kind: Vec<&Mark> = marks.iter().filter(|mark| mark.kind == kind).collect();
        let spans: Vec<Span> = of_kind.iter().map(|mark| mark.span).collect();
        for (mark, range) in of_kind.into_iter().zip(doc::usable(text, &spans)) {
            let Some(range) = range else { continue };
            // An omitted mark stands for one U+FFFC. Laid over anything else it would hide the source's words.
            if kind == "omitted" && &text[range.clone()] != "\u{FFFC}" {
                continue;
            }
            kept.push((mark, range));
        }
    }
    let marks = kept;
    let spans: Vec<Span> = terms.iter().map(|(_, span, _)| *span).collect();
    let terms: Vec<(&str, &str, Range<usize>)> = terms
        .iter()
        .zip(doc::usable(text, &spans))
        .filter_map(|((key, _, note), range)| Some((*key, *note, range?)))
        .collect();

    let mut cuts = vec![0, text.len()];
    cuts.extend(marks.iter().flat_map(|(_, r)| [r.start, r.end]));
    cuts.extend(terms.iter().flat_map(|(_, _, r)| [r.start, r.end]));
    cuts.sort_unstable();
    cuts.dedup();

    let mut built = Built { markup: String::new(), terms: Vec::new() };
    let mut shown = 0; // bytes of displayed text so far
    for piece in cuts.windows(2) {
        let (from, to) = (piece[0], piece[1]);
        let inside = |r: &Range<usize>| r.start <= from && to <= r.end;
        let has = |kind: &str| marks.iter().any(|(mark, r)| mark.kind == kind && inside(r));
        // Say what is missing instead of drawing the placeholder character.
        let content = if has("omitted") { "[not shown]" } else { &text[from..to] };
        let term = terms.iter().find(|(_, _, r)| inside(r));
        let link = marks.iter().find(|(mark, r)| mark.kind == "link" && inside(r)).and_then(|(mark, _)| mark.href.as_deref());

        let mut open = String::new();
        let mut close = String::new();
        if let Some((key, note, _)) = term {
            // The label underlines links itself; the dotted line is drawn by this widget instead.
            open += &format!(
                "<a href=\"{TERM_SCHEME}{}\" title=\"{}\"><span underline=\"none\">",
                glib::markup_escape_text(key),
                glib::markup_escape_text(note)
            );
            close.insert_str(0, "</span></a>");
            match built.terms.last_mut() {
                Some(last) if last.key == *key && last.bytes.end == shown => last.bytes.end += content.len(),
                _ => built.terms.push(TermRange { key: key.to_string(), bytes: shown..shown + content.len() }),
            }
        } else if let Some(href) = link {
            open += &format!("<a href=\"{}\">", glib::markup_escape_text(href));
            close.insert_str(0, "</a>");
        }
        for (kind, tag) in [("em", "i"), ("strong", "b"), ("code", "tt"), ("sup", "sup"), ("sub", "sub")] {
            if has(kind) {
                open += &format!("<{tag}>");
                close.insert_str(0, &format!("</{tag}>"));
            }
        }
        built.markup += &format!("{open}{}{close}", glib::markup_escape_text(content));
        shown += content.len();
    }
    built
}

mod imp {
    use super::*;

    #[derive(Default)]
    pub struct Prose {
        pub label: OnceCell<gtk::Label>,
        pub terms: RefCell<Vec<TermRange>>,
        pub active: RefCell<Option<String>>,
        pub on_link: RefCell<Option<Box<dyn Fn(&super::Prose, &str)>>>,
    }

    #[glib::object_subclass]
    impl ObjectSubclass for Prose {
        const NAME: &'static str = "SillSpikeProse";
        type Type = super::Prose;
        type ParentType = gtk::Widget;

        fn class_init(klass: &mut Self::Class) {
            klass.set_layout_manager_type::<gtk::BinLayout>();
            klass.set_css_name("prose");
        }
    }

    impl ObjectImpl for Prose {
        fn dispose(&self) {
            if let Some(label) = self.label.get() {
                label.unparent();
            }
        }
    }

    impl WidgetImpl for Prose {
        // A plain widget does not pass keyboard focus to its child. Without
        // these two, Tab skips every block and no term can be reached by keyboard.
        fn focus(&self, direction: gtk::DirectionType) -> bool {
            self.label.get().is_some_and(|label| label.child_focus(direction))
        }

        fn grab_focus(&self) -> bool {
            self.label.get().is_some_and(|label| label.grab_focus())
        }

        fn snapshot(&self, snapshot: &gtk::Snapshot) {
            let Some(label) = self.label.get() else { return };
            // The label's own layout says where each term's glyphs are, line by line.
            let terms = self.terms.borrow();
            let active = self.active.borrow();
            let mut drawn = Vec::new(); // (is active, left, right, line top, line height, baseline)
            if !terms.is_empty() {
                let layout = label.layout();
                let (left, top) = label.layout_offsets();
                let (left, top, unit) = (left as f32, top as f32, pango::SCALE as f32);
                let mut lines = layout.iter();
                loop {
                    if let Some(line) = lines.line_readonly() {
                        let (from, to) = (line.start_index(), line.start_index() + line.length());
                        let (_, extents) = lines.line_extents();
                        let baseline = top + lines.baseline() as f32 / unit;
                        for term in terms.iter() {
                            let (start, end) = ((term.bytes.start as i32).max(from), (term.bytes.end as i32).min(to));
                            if start >= end {
                                continue;
                            }
                            for edges in line.x_ranges(start, end).chunks_exact(2) {
                                drawn.push((
                                    active.as_deref() == Some(term.key.as_str()),
                                    left + edges[0] as f32 / unit,
                                    left + edges[1] as f32 / unit,
                                    top + extents.y() as f32 / unit,
                                    extents.height() as f32 / unit,
                                    baseline,
                                ));
                            }
                        }
                    }
                    if !lines.next_line() {
                        break;
                    }
                }
            }
            // The term whose note is highlighted gets the note's background, under the text.
            for &(is_active, x0, x1, y, height, _) in &drawn {
                if is_active {
                    snapshot.append_color(&NOTE_SOFT, &graphene::Rect::new(x0, y, x1 - x0, height));
                }
            }
            self.obj().snapshot_child(label, snapshot);
            // The design's dotted underline, which Pango has no attribute for.
            let stroke = gsk::Stroke::new(2.0);
            stroke.set_line_cap(gsk::LineCap::Round);
            stroke.set_dash(&[0.0, 4.0]);
            for &(_, x0, x1, _, _, baseline) in &drawn {
                let path = gsk::PathBuilder::new();
                path.move_to(x0 + 1.0, baseline + 4.0);
                path.line_to(x1 - 1.0, baseline + 4.0);
                snapshot.append_stroke(&path.to_path(), &stroke, &NOTE);
            }
        }
    }
}

glib::wrapper! {
    pub struct Prose(ObjectSubclass<imp::Prose>)
        @extends gtk::Widget,
        @implements gtk::Accessible, gtk::Buildable, gtk::ConstraintTarget;
}

impl Prose {
    /// `role` is what assistive technology is told this block is.
    pub fn new(role: gtk::AccessibleRole, css_class: &str) -> Self {
        let prose: Self = glib::Object::new();
        let label = gtk::Label::builder()
            .wrap(true)
            .wrap_mode(pango::WrapMode::WordChar)
            .xalign(0.0)
            .selectable(true)
            .use_markup(true)
            .accessible_role(role)
            .css_classes([css_class])
            .build();
        label.set_parent(&prose);
        // Every link is handled here. Nothing in an article opens a browser by itself.
        let weak = prose.downgrade();
        label.connect_activate_link(move |_, uri| {
            if let Some(prose) = weak.upgrade() {
                if let Some(on_link) = prose.imp().on_link.borrow().as_ref() {
                    on_link(&prose, uri);
                }
            }
            glib::Propagation::Stop
        });
        prose.imp().label.set(label).unwrap();
        prose
    }

    pub fn on_link(&self, handler: impl Fn(&Prose, &str) + 'static) {
        self.imp().on_link.replace(Some(Box::new(handler)));
    }

    /// The term whose note is highlighted, if any.
    pub fn set_active(&self, key: Option<&str>) {
        self.imp().active.replace(key.map(str::to_string));
        self.queue_draw();
    }

    pub fn label(&self) -> &gtk::Label {
        self.imp().label.get().unwrap()
    }

    pub fn show(&self, built: Built) {
        self.label().set_markup(&built.markup);
        self.imp().terms.replace(built.terms);
        self.queue_draw();
    }

    /// Where a term's first occurrence is drawn, for a popover to point at.
    pub fn term_rectangle(&self, key: &str) -> Option<gdk::Rectangle> {
        let terms = self.imp().terms.borrow();
        let term = terms.iter().find(|term| term.key == key)?;
        let at = self.label().layout().index_to_pos(term.bytes.start as i32);
        let (left, top) = self.label().layout_offsets();
        Some(gdk::Rectangle::new(
            left + at.x() / pango::SCALE,
            top + at.y() / pango::SCALE,
            (at.width() / pango::SCALE).max(1),
            at.height() / pango::SCALE,
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    use crate::doc::testing::{span, vectors};

    fn mark(kind: &str, span: Span) -> Mark {
        Mark { kind: kind.into(), span, href: None }
    }

    #[test]
    fn marks_and_terms_keep_exactly_the_spans_the_vectors_name() {
        let cases = vectors("offsets");
        for case in cases["bad_spans"].as_array().unwrap() {
            let (name, text) = (case["name"].as_str().unwrap(), case["text"].as_str().unwrap());
            let spans: Vec<Span> = case["spans"].as_array().unwrap().iter().map(span).collect();
            let keep: Vec<Range<usize>> =
                case["keep"].as_array().unwrap().iter().map(|s| doc::byte_range(text, span(s)).unwrap()).collect();

            let keys: Vec<String> = (0..spans.len()).map(|n| format!("k{n}")).collect();
            let terms: Vec<(&str, Span, &str)> = keys.iter().zip(&spans).map(|(key, span)| (key.as_str(), *span, "note")).collect();
            let as_terms: Vec<Range<usize>> = build(text, &[], &terms).terms.into_iter().map(|term| term.bytes).collect();
            assert_eq!(as_terms, keep, "{name}, as terms");

            let marks: Vec<Mark> = spans.iter().map(|span| mark("em", *span)).collect();
            let markup = build(text, &marks, &[]).markup;
            let expected: String = {
                let mut out = String::new();
                let mut at = 0;
                for range in &keep {
                    out += &glib::markup_escape_text(&text[at..range.start]);
                    out += &format!("<i>{}</i>", glib::markup_escape_text(&text[range.clone()]));
                    at = range.end;
                }
                out + &glib::markup_escape_text(&text[at..])
            };
            assert_eq!(markup, expected, "{name}, as marks");
        }
    }

    #[test]
    fn an_omitted_mark_over_ordinary_text_is_dropped() {
        let text = "seen \u{FFFC} and kept";
        let built = build(text, &[mark("omitted", (5, 6)), mark("omitted", (11, 15))], &[]);
        assert_eq!(built.markup, "seen [not shown] and kept");
    }

    #[test]
    fn of_two_overlapping_links_only_the_first_is_drawn() {
        let link = |span, href: &str| Mark { kind: "link".into(), span, href: Some(href.into()) };
        let built = build("one two three", &[link((0, 7), "https://a.example/"), link((4, 13), "https://b.example/")], &[]);
        assert_eq!(built.markup, "<a href=\"https://a.example/\">one two</a> three");
    }

    #[test]
    fn a_mark_type_this_client_does_not_know_is_dropped_and_the_text_kept() {
        let built = build("one two", &[mark("sparkle", (0, 3)), mark("em", (4, 7))], &[]);
        assert_eq!(built.markup, "one <i>two</i>");
    }

    #[test]
    fn source_text_a_key_and_a_note_cannot_inject_markup() {
        let text = "a <b>x</b> & y";
        let built = build(text, &[], &[("k\"><b>", (2, 10), "note \"<i>\" & more")]);
        let open = "<a href=\"sill-term:k&quot;&gt;&lt;b&gt;\" title=\"note &quot;&lt;i&gt;&quot; &amp; more\">";
        assert_eq!(
            built.markup,
            format!("a {open}<span underline=\"none\">&lt;b&gt;x&lt;/b&gt;</span></a> &amp; y")
        );
        // The label takes the link tags out itself. Pango then reads the rest back as the same characters.
        let inner = built.markup.replace(open, "").replace("</a>", "");
        let (_, shown, _) = pango::parse_markup(&inner, '\0').expect("valid markup");
        assert_eq!(shown, text);
        assert_eq!(built.terms.len(), 1);
        assert_eq!(&text[built.terms[0].bytes.clone()], "<b>x</b>");
    }
}
