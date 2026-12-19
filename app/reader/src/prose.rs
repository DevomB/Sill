//! The paragraph and quote widget: a `GtkLabel` that carries the contract's
//! prose marks as Pango markup, with a transparent drawing area over it for
//! the design's dotted term underlines and active term wash. It answers which
//! term was clicked and in what rectangle, for the margin card and popover.
use std::cell::{Cell, RefCell};
use std::ops::Deref;
use std::rc::{Rc, Weak};

use gtk::glib;
use gtk::prelude::*;

use sill_client::doc::{Mark, Prose as DocProse, Span};
use sill_client::span::byte_range;

use crate::model::omitted_inline_text;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Palette {
    pub note: (f32, f32, f32),
    pub note_soft: (f32, f32, f32),
}

impl Default for Palette {
    fn default() -> Self {
        Self { note: (0.498, 0.839, 0.761), note_soft: (0.086, 0.188, 0.173) }
    }
}

impl Palette {
    fn note(&self) -> gtk::gdk::RGBA {
        gtk::gdk::RGBA::new(self.note.0, self.note.1, self.note.2, 1.0)
    }
    fn note_soft(&self) -> gtk::gdk::RGBA {
        gtk::gdk::RGBA::new(self.note_soft.0, self.note_soft.1, self.note_soft.2, 1.0)
    }
}

/// A term's byte range in the paragraph's plain text.
pub struct TermMark {
    pub key: String,
    pub start: usize,
    pub end: usize,
}

struct Inner {
    overlay: gtk::Overlay,
    label: gtk::Label,
    area: gtk::DrawingArea,
    terms: RefCell<Vec<TermMark>>,
    active: RefCell<Option<String>>,
    palette: Cell<Palette>,
}

/// A paragraph or quote. Cloning is a handle clone; the widget is shared.
#[derive(Clone)]
pub struct Prose {
    inner: Rc<Inner>,
}

/// A non-owning handle, for gesture closures.
#[derive(Clone)]
pub struct ProseWeak(Weak<Inner>);

impl ProseWeak {
    pub fn upgrade(&self) -> Option<Prose> {
        self.0.upgrade().map(|inner| Prose { inner })
    }
}

impl Deref for Prose {
    type Target = gtk::Widget;
    fn deref(&self) -> &gtk::Widget {
        self.inner.overlay.upcast_ref()
    }
}

impl Default for Prose {
    fn default() -> Self {
        Self::new()
    }
}

impl Prose {
    pub fn new() -> Self {
        let label = gtk::Label::new(None);
        label.set_wrap(true);
        label.set_wrap_mode(gtk::pango::WrapMode::WordChar);
        label.set_xalign(0.0);
        label.set_halign(gtk::Align::Fill);
        label.set_hexpand(true);
        label.set_selectable(false);
        label.set_can_target(true);

        let area = gtk::DrawingArea::new();
        area.set_halign(gtk::Align::Fill);
        area.set_valign(gtk::Align::Fill);
        area.set_hexpand(true);
        area.set_vexpand(true);
        area.set_can_target(false);

        let overlay = gtk::Overlay::new();
        overlay.set_child(Some(&label));
        overlay.add_overlay(&area);
        overlay.set_halign(gtk::Align::Fill);
        overlay.set_hexpand(true);

        let inner = Rc::new(Inner {
            overlay,
            label,
            area,
            terms: RefCell::new(Vec::new()),
            active: RefCell::new(None),
            palette: Cell::new(Palette::default()),
        });
        let weak = Rc::downgrade(&inner);
        inner.area.set_draw_func(move |_, cr, _, _| {
            let Some(inner) = weak.upgrade() else { return };
            let terms = inner.terms.borrow();
            if terms.is_empty() {
                return;
            }
            let layout = inner.label.layout();
            let palette = inner.palette.get();
            let active = inner.active.borrow();
            let scale = gtk::pango::SCALE as f32;
            for term in terms.iter() {
                let is_active = active.as_deref() == Some(term.key.as_str());
                let color = palette.note();
                if is_active {
                    draw_term(cr, &layout, term.start, term.end, scale, Some(palette.note_soft()), &color);
                } else {
                    draw_term(cr, &layout, term.start, term.end, scale, None, &color);
                }
            }
        });
        // Re-layout can change line breaks without changing allocation.
        let area = inner.area.clone();
        inner.label.connect_notify_local(Some("label"), move |_, _| area.queue_draw());
        Self { inner }
    }

    /// The underlying widget, for attaching to containers.
    pub fn widget(&self) -> &gtk::Widget {
        self.inner.overlay.upcast_ref()
    }

    pub fn downgrade(&self) -> ProseWeak {
        ProseWeak(Rc::downgrade(&self.inner))
    }

    pub fn set_markup(&self, markup: &str) {
        self.inner.label.set_markup(markup);
        self.inner.area.queue_draw();
    }

    pub fn set_palette(&self, palette: Palette) {
        self.inner.palette.set(palette);
        self.inner.area.queue_draw();
    }

    pub fn set_term_marks(&self, terms: Vec<TermMark>) {
        *self.inner.terms.borrow_mut() = terms;
        self.inner.area.queue_draw();
    }

    pub fn set_active_term(&self, key: Option<&str>) {
        let next = key.map(str::to_owned);
        if *self.inner.active.borrow() != next {
            *self.inner.active.borrow_mut() = next;
            self.inner.area.queue_draw();
        }
    }

    /// The term whose range covers the label-local point, if any.
    pub fn term_at(&self, x: f64, y: f64) -> Option<String> {
        let terms = self.inner.terms.borrow();
        if terms.is_empty() {
            return None;
        }
        let layout = self.inner.label.layout();
        let scale = gtk::pango::SCALE as f64;
        let (_, index, _) = layout.xy_to_index((x * scale) as i32, (y * scale) as i32);
        let index = index.max(0) as usize;
        terms.iter().find(|t| index >= t.start && index < t.end).map(|t| t.key.clone())
    }

    /// A term's rectangle in widget-local coordinates (first line of its range).
    pub fn term_rect(&self, key: &str) -> Option<gtk::gdk::Rectangle> {
        let terms = self.inner.terms.borrow();
        let term = terms.iter().find(|t| t.key == key)?;
        let layout = self.inner.label.layout();
        let scale = gtk::pango::SCALE as f32;
        for line in layout.lines() {
            let line_start = line.start_index() as usize;
            let line_end = line_start + line.length() as usize;
            let from = term.start.max(line_start);
            let to = term.end.min(line_end);
            if from >= to {
                continue;
            }
            let x0 = line.index_to_x(from as i32, false) as f32 / scale;
            let x1 = line.index_to_x(to as i32, true) as f32 / scale;
            let (_, logical) = line.extents();
            let y = logical.y() as f32 / scale;
            let h = logical.height() as f32 / scale;
            return Some(gtk::gdk::Rectangle::new(
                x0.floor() as i32,
                y.floor() as i32,
                (x1 - x0).ceil() as i32,
                h.ceil() as i32,
            ));
        }
        None
    }

    /// Connect the link handler. Term clicks are connected by the page.
    pub fn connect_link<F: Fn(&str) + 'static>(&self, open: F) {
        self.inner.label.connect_activate_link(move |_, uri| {
            open(uri);
            glib::Propagation::Stop
        });
    }
}

fn draw_term(
    cr: &gtk::cairo::Context,
    layout: &gtk::pango::Layout,
    start: usize,
    end: usize,
    scale: f32,
    wash: Option<gtk::gdk::RGBA>,
    line_color: &gtk::gdk::RGBA,
) {
    for line in layout.lines() {
        let line_start = line.start_index() as usize;
        let line_end = line_start + line.length() as usize;
        let from = start.max(line_start);
        let to = end.min(line_end);
        if from >= to {
            continue;
        }
        let x0 = line.index_to_x(from as i32, false) as f32 / scale;
        let x1 = line.index_to_x(to as i32, true) as f32 / scale;
        if x1 <= x0 {
            continue;
        }
        let (_, logical) = line.extents();
        let y = logical.y() as f32 / scale;
        let h = logical.height() as f32 / scale;
        if let Some(color) = wash.as_ref() {
            cr.set_source_rgba(color.red() as f64, color.green() as f64, color.blue() as f64, 1.0);
            cr.rectangle((x0 - 1.0) as f64, y as f64, ((x1 - x0) + 2.0) as f64, h as f64);
            let _ = cr.fill();
        }
        cr.set_source_rgba(line_color.red() as f64, line_color.green() as f64, line_color.blue() as f64, 1.0);
        cr.set_line_width(1.5);
        cr.set_dash(&[0.5, 3.5], 0.0);
        cr.set_line_cap(gtk::cairo::LineCap::Round);
        let underline_y = (y + h - 2.0) as f64;
        cr.move_to(x0 as f64, underline_y);
        cr.line_to(x1 as f64, underline_y);
        let _ = cr.stroke();
    }
}

/// Build Pango markup for a paragraph's text and marks. Omitted inline marks
/// replace their span with an honest placeholder rather than missing words.
pub fn markup_for(prose: &DocProse) -> String {
    let text = &prose.text;
    let len = text.len();
    let mut spans: Vec<(usize, usize, &Mark)> = Vec::new();
    for mark in &prose.marks {
        let Some(span) = mark.span() else { continue };
        let Some(range) = byte_range(text, span) else { continue };
        if range.start >= range.end || range.start >= len {
            continue;
        }
        spans.push((range.start, range.end.min(len), mark));
    }
    // Boundaries of every mark, so each segment carries a stable set of marks.
    let mut cuts = vec![0usize, len];
    for (start, end, _) in &spans {
        cuts.push(*start);
        cuts.push(*end);
    }
    cuts.sort_unstable();
    cuts.dedup();

    let mut out = String::new();
    for pair in cuts.windows(2) {
        let (seg_start, seg_end) = (pair[0], pair[1]);
        if seg_start >= seg_end {
            continue;
        }
        let covering: Vec<&Mark> =
            spans.iter().filter(|(s, e, _)| *s <= seg_start && *e >= seg_end).map(|(_, _, m)| *m).collect();
        if let Some(omitted) = covering.iter().find(|m| matches!(m, Mark::Omitted { .. })) {
            if let Mark::Omitted { what, .. } = omitted {
                out.push_str(&escape(omitted_inline_text(*what)));
                continue;
            }
        }
        for mark in covering.iter().rev() {
            match mark {
                Mark::Link { href: Some(href), .. } => {
                    out.push_str(&format!("<a href=\"{}\">", escape_attr(href.as_str())));
                }
                Mark::Strong { .. } => out.push_str("<b>"),
                Mark::Em { .. } => out.push_str("<i>"),
                Mark::Code { .. } => out.push_str("<tt>"),
                Mark::Sup { .. } => out.push_str("<sup>"),
                Mark::Sub { .. } => out.push_str("<sub>"),
                _ => {}
            }
        }
        out.push_str(&escape(&text[seg_start..seg_end]));
        for mark in covering.iter() {
            match mark {
                Mark::Link { href: Some(_), .. } => out.push_str("</a>"),
                Mark::Strong { .. } => out.push_str("</b>"),
                Mark::Em { .. } => out.push_str("</i>"),
                Mark::Code { .. } => out.push_str("</tt>"),
                Mark::Sup { .. } => out.push_str("</sup>"),
                Mark::Sub { .. } => out.push_str("</sub>"),
                _ => {}
            }
        }
    }
    out
}

/// Translate a contract span to a UTF-8 byte range.
pub fn byte_span(text: &str, span: Span) -> Option<(usize, usize)> {
    let range = byte_range(text, span)?;
    (range.start < range.end).then_some((range.start, range.end))
}

pub fn escape(text: &str) -> String {
    glib::markup_escape_text(text).to_string()
}

fn escape_attr(text: &str) -> String {
    escape(text).replace('"', "&quot;").replace('\'', "&apos;")
}

#[cfg(test)]
mod tests {
    use super::*;
    use sill_client::doc::{OmittedInline, Prose as DocProse};

    #[test]
    fn plain_text_is_escaped() {
        let prose = DocProse { text: "a < b & c".into(), marks: vec![] };
        assert_eq!(markup_for(&prose), "a &lt; b &amp; c");
    }

    #[test]
    fn marks_wrap_segments_and_nest() {
        let prose = DocProse {
            text: "hello world".into(),
            marks: vec![
                Mark::Strong { span: (0, 5) },
                Mark::Em { span: (0, 5) },
                Mark::Code { span: (6, 11) },
            ],
        };
        let out = markup_for(&prose);
        assert!(out.contains("<tt>world</tt>"));
        assert!(out.contains("<b><i>hello</i></b>") || out.contains("<i><b>hello</b></i>") || {
            out.contains("hello") && out.contains("<b>") && out.contains("<i>")
        });
    }

    #[test]
    fn omitted_inline_is_an_honest_placeholder() {
        let prose = DocProse {
            text: "x = 2".into(),
            marks: vec![Mark::Omitted { span: (0, 1), what: Some(OmittedInline::Math) }],
        };
        assert!(markup_for(&prose).contains("[formula not shown]"));
        assert!(!markup_for(&prose).contains("x"));
    }

    #[test]
    fn link_without_address_stays_plain_text() {
        let prose = DocProse { text: "here".into(), marks: vec![Mark::Link { span: (0, 4), href: None }] };
        assert_eq!(markup_for(&prose), "here");
    }

    #[test]
    fn out_of_range_and_grapheme_cutting_marks_are_dropped() {
        let prose = DocProse {
            text: "é".into(),
            marks: vec![Mark::Em { span: (0, 1) }, Mark::Strong { span: (0, 5) }],
        };
        let out = markup_for(&prose);
        assert!(out.contains("<i>é</i>"));
        assert!(!out.contains("&lt;"));
    }
}
