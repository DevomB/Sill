//! Small deterministic formatters for the Library and settings windows.
//! No service data is invented here; these only format strings the service sent.

use sill_client::doc::{Kind, LibraryRow, MatchField, Prepared, SourceType, View};
use sill_client::span::{self, Span};

const MONTHS: [&str; 12] = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/// `2026-11-13T19:10:00Z` becomes `13 Nov 2026`.
pub fn date(time: &str) -> String {
    let year = &time.get(0..4).unwrap_or("");
    let month: usize = time.get(5..7).and_then(|text| text.parse().ok()).unwrap_or(0);
    let day: u32 = time.get(8..10).and_then(|text| text.parse().ok()).unwrap_or(0);
    let name = MONTHS.get(month.wrapping_sub(1)).copied().unwrap_or("");
    format!("{day} {name} {year}")
}

/// The date part of a library row's meta line, or `None` when there is none.
pub fn row_date(row: &LibraryRow) -> Option<String> {
    match &row.published_at {
        Some(time) => Some(date(time.as_str())),
        None if row.kind == Kind::Primer => Some("Evergreen".to_owned()),
        None => None,
    }
}

/// The count line above the library list.
pub fn count_line(view: View, count: u32, active_query: Option<&str>) -> String {
    let base = match view {
        View::Kept => format!("{count} kept"),
        View::All => format!("{count} saved on this computer"),
    };
    match active_query {
        Some(query) if !query.trim().is_empty() => format!("{base} · matching “{}”", query.trim()),
        _ => base,
    }
}

/// Tags in the designed order: Preparing, Primer, Excerpt only, Kept.
/// `include_kept` is false in the Kept view.
pub fn tags(row: &LibraryRow, include_kept: bool) -> Vec<&'static str> {
    let mut out = Vec::new();
    if row.prepared == Prepared::Waiting {
        out.push("Preparing");
    }
    if row.kind == Kind::Primer {
        out.push("Primer");
    }
    if row.access == sill_client::doc::Access::Partial {
        out.push("Excerpt only");
    }
    if include_kept && row.kept {
        out.push("Kept");
    }
    out
}

/// What a row's meta line contains, with the hit spans in the fields the meta
/// line shows. Spans index the text of the field they came from.
pub struct MetaParts {
    pub text: String,
    pub spans: Vec<Span>,
}

/// Builds the row meta line. A match in topic or source is marked where shown;
/// a match in subject is not shown in the meta line (DESIGN_REQUESTS #37).
pub fn meta_line(row: &LibraryRow) -> MetaParts {
    let topic = row.topic.to_uppercase();
    let source = row.source.name.clone();
    let date = row_date(row).unwrap_or_default();

    let mut text = String::new();
    let mut spans = Vec::new();
    let mut push = |part: &str, field: Option<MatchField>, add_sep: bool| {
        if add_sep && !text.is_empty() {
            text.push_str(" · ");
        }
        let base = text.chars().count();
        text.push_str(part);
        if let (Some(found), Some(field)) = (&row.found, field) {
            if found.field == field {
                for &(start, end) in &found.spans {
                    spans.push((base + start, base + end));
                }
            }
        }
    };
    push(&topic, Some(MatchField::Topic), false);
    push(&source, Some(MatchField::Source), true);
    if !date.is_empty() {
        push(&date, None, true);
    }
    MetaParts { text, spans }
}

/// The Pango markup for `text` with `spans` (code point indices) highlighted.
pub fn marked_markup(text: &str, spans: &[Span], hit_background: &str) -> String {
    if spans.is_empty() {
        return gtk::glib::markup_escape_text(text).to_string();
    }
    let byte_spans = span::usable(text, spans);
    let mut markup = String::new();
    let mut cursor = 0usize;
    for range in byte_spans.into_iter().flatten() {
        if range.start > cursor {
            markup.push_str(&gtk::glib::markup_escape_text(&text[cursor..range.start]));
        }
        markup.push_str(&format!(
            "<span weight=\"600\" background=\"{hit_background}\">{}</span>",
            gtk::glib::markup_escape_text(&text[range.clone()])
        ));
        cursor = range.end;
    }
    if cursor < text.len() {
        markup.push_str(&gtk::glib::markup_escape_text(&text[cursor..]));
    }
    markup
}

/// The headline and optional snippet line for a library row, as plain text
/// plus the spans of `match.text` that index each string.
pub struct RowText {
    pub headline: String,
    pub headline_spans: Vec<Span>,
    /// `(text, spans, is_source)`: source text is serif, an AI summary sans.
    pub snippet: Option<(String, Vec<Span>, bool)>,
}

/// Decides which string each row shows and where the contract's match spans apply.
pub fn row_text(row: &LibraryRow) -> RowText {
    let headline = row.headline.clone();
    let mut headline_spans = Vec::new();
    let mut snippet = None;
    if let Some(found) = &row.found {
        match found.field {
            MatchField::Headline => {
                headline_spans = found.spans.clone();
            }
            MatchField::HeadlineOriginal => {
                snippet = Some((found.text.clone(), found.spans.clone(), true));
            }
            MatchField::Summary => {
                snippet = Some((found.text.clone(), found.spans.clone(), false));
            }
            MatchField::Text => {
                snippet = Some((found.text.clone(), found.spans.clone(), true));
            }
            MatchField::Topic | MatchField::Subject | MatchField::Source => {}
        }
    }
    RowText { headline, headline_spans, snippet }
}

/// A source-type label for accessible wording; the design has no visible tag
/// for source types yet (DESIGN_REQUESTS #12), so this is only for alt text.
pub fn source_type_name(kind: &SourceType) -> &'static str {
    match kind {
        SourceType::News => "news",
        SourceType::Primary => "primary source",
        SourceType::Research => "research",
        SourceType::Opinion => "opinion",
    }
}

/// The label for a match field, used for the snippet's accessible description.
pub fn match_field_name(field: &MatchField) -> &'static str {
    match field {
        MatchField::Headline => "headline",
        MatchField::Topic => "topic",
        MatchField::Subject => "subject",
        MatchField::Source => "source",
        MatchField::HeadlineOriginal => "original headline",
        MatchField::Summary => "AI summary",
        MatchField::Text => "article text",
    }
}

/// Formats a GTK accelerator such as `<Super><Shift>r` as `Super + Shift + R`.
pub fn shortcut_label(accelerator: &str) -> String {
    let mut parts = Vec::new();
    let mut rest = accelerator;
    while let Some(tail) = rest.strip_prefix('<') {
        let Some((modifier, after)) = tail.split_once('>') else { break };
        let lower = modifier.to_ascii_lowercase();
        let name = match lower.as_str() {
            "super" | "mod4" => "Super",
            "shift" => "Shift",
            "ctrl" | "control" => "Ctrl",
            "alt" | "mod1" => "Alt",
            other => other,
        };
        parts.push(name.to_owned());
        rest = after;
    }
    if !rest.is_empty() {
        let mut chars = rest.chars();
        let first = chars.next().unwrap().to_uppercase().to_string();
        parts.push(format!("{first}{}", chars.as_str()));
    }
    parts.join(" + ")
}

/// Parses a GDK key name and modifiers into the contract's GTK accelerator
/// syntax. Returns `None` when no non-modifier key was pressed.
pub fn parse_accelerator(key: gtk::gdk::Key, modifiers: gtk::gdk::ModifierType) -> Option<String> {
    let name = key.name()?;
    let name = name.as_str();
    let base = name.to_ascii_lowercase();
    // Ignore pure modifier presses.
    if matches!(
        base.as_str(),
        "control_l"
            | "control_r"
            | "shift_l"
            | "shift_r"
            | "alt_l"
            | "alt_r"
            | "super_l"
            | "super_r"
            | "meta_l"
            | "meta_r"
            | "iso_level3_shift"
            | "iso_level5_shift"
    ) {
        return None;
    }
    let mut out = String::new();
    let mods = modifiers & gtk::gdk::ModifierType::all();
    if mods.contains(gtk::gdk::ModifierType::CONTROL_MASK) {
        out.push_str("<Control>");
    }
    if mods.contains(gtk::gdk::ModifierType::ALT_MASK) {
        out.push_str("<Alt>");
    }
    if mods.contains(gtk::gdk::ModifierType::SHIFT_MASK) {
        out.push_str("<Shift>");
    }
    if mods.contains(gtk::gdk::ModifierType::SUPER_MASK) {
        out.push_str("<Super>");
    }
    let key = if base == "space" { "space".to_owned() } else { name.to_owned() };
    out.push_str(&key);
    if out.len() > 60 {
        return None;
    }
    Some(out)
}

#[cfg(test)]
mod tests {
    use sill_client::doc::{Access, HeadlineIs, Id, Match, Source, Time};

    use super::*;

    fn row() -> LibraryRow {
        LibraryRow {
            article_id: Id::parse("a_abcdef").expect("id"),
            kind: Kind::News,
            topic: "Bonds".to_owned(),
            subject: "Markets".to_owned(),
            source: Source { name: "FT".to_owned(), kind: SourceType::News },
            published_at: Some(Time::parse("2026-11-13T19:10:00Z").expect("time")),
            access: Access::Full,
            prepared: Prepared::Ready,
            headline: "Bond yields rise".to_owned(),
            headline_is: HeadlineIs::Original,
            kept: false,
            found: None,
        }
    }

    #[test]
    fn meta_line_marks_shown_fields_and_omits_subject_hits() {
        let mut hit = row();
        hit.found = Some(Match { field: MatchField::Topic, text: "Bonds".to_owned(), spans: vec![(0, 4)] });
        let parts = meta_line(&hit);
        assert_eq!(parts.text, "BONDS · FT · 13 Nov 2026");
        assert_eq!(parts.spans, vec![(0, 4)]);

        let mut subject = row();
        subject.found = Some(Match { field: MatchField::Subject, text: "Markets".to_owned(), spans: vec![(0, 7)] });
        let parts = meta_line(&subject);
        assert_eq!(parts.text, "BONDS · FT · 13 Nov 2026");
        assert!(parts.spans.is_empty());
    }

    #[test]
    fn row_text_chooses_snippet_and_source_type_by_match_field() {
        let mut headline = row();
        headline.found =
            Some(Match { field: MatchField::Headline, text: "Bond yields rise".to_owned(), spans: vec![(0, 4)] });
        let text = row_text(&headline);
        assert_eq!(text.headline, "Bond yields rise");
        assert_eq!(text.headline_spans, vec![(0, 4)]);
        assert!(text.snippet.is_none());

        let cases = [(MatchField::HeadlineOriginal, true), (MatchField::Summary, false), (MatchField::Text, true)];
        for (field, is_source) in cases {
            let mut hit = row();
            hit.found = Some(Match { field, text: "found text".to_owned(), spans: vec![(0, 5)] });
            let text = row_text(&hit);
            assert_eq!(text.snippet, Some(("found text".to_owned(), vec![(0, 5)], is_source)));
        }

        let mut subject = row();
        subject.found = Some(Match { field: MatchField::Subject, text: "Markets".to_owned(), spans: vec![(0, 7)] });
        assert!(row_text(&subject).snippet.is_none());
    }

    #[test]
    fn tags_follow_design_order_and_kept_only_in_all_saved() {
        let mut row = row();
        row.prepared = Prepared::Waiting;
        row.kind = Kind::Primer;
        row.access = Access::Partial;
        row.kept = true;
        assert_eq!(tags(&row, true), vec!["Preparing", "Primer", "Excerpt only", "Kept"]);
        assert_eq!(tags(&row, false), vec!["Preparing", "Primer", "Excerpt only"]);
    }

    #[test]
    fn match_field_and_source_names_are_honest_wording() {
        assert_eq!(match_field_name(&MatchField::Headline), "headline");
        assert_eq!(match_field_name(&MatchField::HeadlineOriginal), "original headline");
        assert_eq!(match_field_name(&MatchField::Summary), "AI summary");
        assert_eq!(match_field_name(&MatchField::Text), "article text");
        assert_eq!(source_type_name(&SourceType::News), "news");
        assert_eq!(source_type_name(&SourceType::Primary), "primary source");
        assert_eq!(source_type_name(&SourceType::Research), "research");
        assert_eq!(source_type_name(&SourceType::Opinion), "opinion");
    }

    #[test]
    fn dates_and_counts_match_the_design() {
        assert_eq!(date("2026-11-13T19:10:00Z"), "13 Nov 2026");
        assert_eq!(count_line(View::Kept, 3, None), "3 kept");
        assert_eq!(count_line(View::All, 14, None), "14 saved on this computer");
        assert_eq!(count_line(View::All, 4, Some("bond")), "4 saved on this computer · matching “bond”");
    }

    #[test]
    fn marks_escape_markup_and_keep_code_point_spans() {
        let text = "Bond & <yield> in Zürich";
        let markup = marked_markup(text, &[(0, 4)], "#0e1013");
        assert!(markup.contains("Bond"));
        assert!(markup.contains("&amp;"));
        assert!(markup.contains("&lt;yield&gt;"));
        let emoji = "😀 bond";
        let markup = marked_markup(emoji, &[(2, 6)], "#0e1013");
        assert!(markup.contains("<span"));
        assert!(markup.contains(">bond</span>"));
        let umlaut = "Zürich bond";
        let markup = marked_markup(umlaut, &[(0, 6)], "#0e1013");
        assert!(markup.contains(">Zürich</span>"));
        assert!(markup.ends_with(" bond"));
    }

    #[test]
    fn shortcut_labels_are_human_readable() {
        assert_eq!(shortcut_label("<Super><Shift>r"), "Super + Shift + R");
        assert_eq!(shortcut_label("<Control><Alt>space"), "Ctrl + Alt + Space");
    }
}
