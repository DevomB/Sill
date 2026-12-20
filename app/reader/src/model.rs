//! What the reader shows, worked out from the contract's documents without
//! GTK: headlines, the meta line, access boundaries, deeper links, the
//! written-by line and the words the design owns. Wording that the design
//! does not define stays conservative and says only what is true.
use serde_json::Value;
use sill_client::doc::{
    Access, Ai, Alternative, Article, Block, DeeperLabel, Media, Notation, OmittedBlock, OmittedInline, SourceType, Time,
};
use sill_client::envelope::{Code, Failure};

/// The headline the top of the article shows: the AI rewrite when there is
/// one, otherwise the publisher's.
pub struct Headline {
    pub text: String,
    pub rewritten: bool,
}

pub fn headline(article: &Article) -> Headline {
    match article.ai.as_ref() {
        Some(ai) => Headline { text: ai.headline_rewritten.clone(), rewritten: true },
        None => Headline { text: article.headline_original.clone(), rewritten: false },
    }
}

/// The line under the headline naming the publisher's original headline.
pub fn original_line(original: &str) -> String {
    format!("Original headline: {original} · headline rewritten by AI")
}

/// Topic, publisher, date and estimated reading time, in the design's order.
pub fn meta_line(article: &Article) -> String {
    let date = match &article.published_at {
        Some(time) => date_label(time),
        None => "Evergreen".to_owned(),
    };
    format!(
        "{} · {} · {} · {} min read",
        article.topic.to_uppercase(),
        article.source.name,
        date,
        article.read_minutes
    )
}

/// The design's month abbreviations and pm/am clock, from the contract's
/// fixed `YYYY-MM-DDTHH:MM:SSZ` form. Anything else is shown as stored.
pub fn date_label(time: &Time) -> String {
    let text = time.as_str();
    let parts: Option<Vec<u32>> = (|| {
        let y = text.get(0..4)?.parse().ok()?;
        let m = text.get(5..7)?.parse().ok()?;
        let d = text.get(8..10)?.parse().ok()?;
        (1..=12).contains(&m).then_some(vec![y, m, d])
    })();
    match parts {
        Some(p) => {
            const MONTHS: [&str; 12] =
                ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
            format!("{} {} {}", p[2], MONTHS[p[1] as usize - 1], p[0])
        }
        None => text.to_owned(),
    }
}

/// A moment in the design's `13 Nov 2026, 2:09 pm` form for the written-by line.
pub fn datetime_label(time: &Time) -> String {
    let text = time.as_str();
    let clock: Option<String> = (|| {
        let h: u32 = text.get(11..13)?.parse().ok()?;
        let min: u32 = text.get(14..16)?.parse().ok()?;
        if h > 23 || min > 59 {
            return None;
        }
        let (hour, suffix) = match h {
            0 => (12, "am"),
            1..=11 => (h, "am"),
            12 => (12, "pm"),
            _ => (h - 12, "pm"),
        };
        Some(format!("{hour}:{min:02} {suffix}"))
    })();
    match clock {
        Some(clock) => format!("{}, {}", date_label(time), clock),
        None => text.to_owned(),
    }
}

/// A model identifier as the design words it. The contract sends the endpoint's
/// identifier; the reader shows a display name for the models it knows and
/// keeps an unknown identifier readable rather than inventing a name.
pub fn model_display(model: &str) -> String {
    match model {
        "beam-contributor" => "Beam Contributor".to_owned(),
        "glyph-cluster" => "Glyph Cluster".to_owned(),
        other => other.to_owned(),
    }
}

/// The design's line after the article naming who wrote the AI text and when.
pub fn written_line(ai: &Ai) -> String {
    format!(
        "Headline, summary and notes written by {} · {}",
        model_display(&ai.written_by.model),
        datetime_label(&ai.written_at)
    )
}

pub const CONTEXT_TAG: &str = "AI context · before you read";
pub const GO_DEEPER_TITLE: &str = "Go deeper";
pub const GO_DEEPER_NOTE: &str = "Optional. One primer and one step up.";
pub const EXCERPT_BREAK_TITLE: &str = "The retrieved text ends here";
pub const READABLE_COVERAGE_TITLE: &str = "Readable coverage of the same story";
pub const OPEN_ORIGINAL: &str = "Open the original in a browser";

pub fn note_tag(term: &str) -> String {
    format!("{term} · AI note")
}

/// Where the retrieved text stops, and why, in the reader's own words.
pub struct TextEnd {
    pub title: String,
    pub body: String,
}

pub fn text_end(access: Access, source: &str) -> Option<TextEnd> {
    match access {
        Access::Full => None,
        Access::Partial => Some(TextEnd {
            title: EXCERPT_BREAK_TITLE.to_owned(),
            body: format!(
                "Sill could load only part of this article from {source}. Nothing below this line is from {source}."
            ),
        }),
        Access::None => Some(TextEnd {
            title: EXCERPT_BREAK_TITLE.to_owned(),
            body: format!("Sill could not retrieve the text of this article from {source}."),
        }),
    }
}

/// A readable alternative's availability in the design's words.
pub fn access_label(access: Access) -> &'static str {
    match access {
        Access::Full => "full text",
        Access::Partial => "partial text",
        Access::None => "excerpt",
    }
}

pub fn alternative_meta(alternative: &Alternative) -> String {
    let where_it_opens = if alternative.article_id.is_some() { "in Sill" } else { "in the browser" };
    format!("{} · {} · opens {where_it_opens}", alternative.source, access_label(alternative.access))
}

pub fn deeper_label(label: DeeperLabel) -> &'static str {
    match label {
        DeeperLabel::Primer => "Primer",
        DeeperLabel::Harder => "One step harder",
    }
}

/// What the reader shows for a formula block. The contract treats `text`
/// as the source's displayable words; `tex` and `mathml` are representations
/// the reader does not draw and are treated as an omitted formula.
pub fn math_block_text(notation: Notation, source: &str) -> &str {
    match notation {
        Notation::Text => source,
        Notation::Tex | Notation::Mathml => omitted_block_text(OmittedBlock::Math),
    }
}

/// The wording for a block the extractor could not represent.
pub fn omitted_block_text(what: OmittedBlock) -> &'static str {
    match what {
        OmittedBlock::Interactive => "Interactive content is not shown.",
        OmittedBlock::Table => "A table is not shown.",
        OmittedBlock::Math => "A formula is not shown.",
        OmittedBlock::Media => "Media is not shown.",
        OmittedBlock::Other => "Content that could not be extracted is not shown.",
    }
}

/// The wording for a block type this version does not know.
pub const UNKNOWN_BLOCK_TEXT: &str = "Content this version cannot draw is not shown.";

/// The wording for a figure whose media is not shown.
pub fn figure_text(media: Media) -> &'static str {
    match media {
        Media::Image => "Image not shown.",
        Media::Chart => "Chart not shown.",
        Media::Video => "Video not shown.",
        Media::Audio => "Audio not shown.",
        Media::Embed => "Embedded content not shown.",
    }
}

/// The text that replaces one inline omission inside a paragraph.
pub fn omitted_inline_text(what: Option<OmittedInline>) -> &'static str {
    match what {
        Some(OmittedInline::Math) => "[formula not shown]",
        Some(OmittedInline::Image) => "[image not shown]",
        Some(OmittedInline::Other) | None => "[not shown]",
    }
}

/// Live services mark an inline SVG or canvas with `what: "media"`, although
/// the contract's inline omission only lists math, image and other. Read that
/// one legacy value as an unclassified omission; every other unknown value
/// still makes the client refuse the article.
fn normalize_inline_media(article: &mut Value) {
    let Some(blocks) = article.get_mut("body").and_then(Value::as_array_mut) else { return };
    for block in blocks {
        if let Some(marks) = block.get_mut("marks").and_then(Value::as_array_mut) {
            normalize_marks(marks);
        }
        if let Some(items) = block.get_mut("items").and_then(Value::as_array_mut) {
            for item in items {
                if let Some(marks) = item.get_mut("marks").and_then(Value::as_array_mut) {
                    normalize_marks(marks);
                }
            }
        }
    }
}

fn normalize_marks(marks: &mut [Value]) {
    for mark in marks {
        if mark.get("type").and_then(Value::as_str) == Some("omitted")
            && mark.get("what").and_then(Value::as_str) == Some("media")
        {
            mark["what"] = Value::String("other".to_owned());
        }
    }
}

/// Decode an `article.get` result, tolerating the live service's legacy
/// inline `media` omission while keeping the client's stricter rules for
/// every other coded value.
pub fn decode_article(mut value: Value) -> Result<Article, Failure> {
    normalize_inline_media(&mut value);
    serde_json::from_value(value)
        .map_err(|error| Failure::new(Code::Unreadable, format!("article.get: refused: {error}")))
}

/// The title in the header and the standalone window: the publisher's name.
pub fn source_label(article: &Article) -> String {
    article.source.name.clone()
}

/// The source type code as a label, kept ready for the shelf and library;
/// the reader does not draw source-type labels in this phase (the design
/// leaves their wording undefined).
pub fn source_type_label(kind: SourceType) -> &'static str {
    match kind {
        SourceType::News => "News",
        SourceType::Primary => "Primary source",
        SourceType::Research => "Research",
        SourceType::Opinion => "Opinion",
    }
}

/// Whether a block can carry term spans in this version. Contract terms are
/// only in paragraphs and quotes.
pub fn carries_terms(block: &Block) -> bool {
    matches!(block, Block::Paragraph(_) | Block::Quote(_))
}

/// A reader key action, independent of widgets so host and standalone
/// keyboard wiring can be checked deterministically.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ReaderKeyAction {
    Previous,
    Next,
    ToggleNotes,
    ToggleKeep,
    OpenOriginal,
    CloseOrDismiss,
    OpenSearch,
    ScaleUp,
    ScaleDown,
    Ignore,
}

/// Map a key press to its reader action. Ctrl+/- changes text size; plain
/// keys are matched case-insensitively. Modifier combinations other than
/// control are left to the host.
pub fn key_action(key: &str, control: bool, alt: bool) -> ReaderKeyAction {
    if alt {
        return ReaderKeyAction::Ignore;
    }
    let key = key.to_ascii_lowercase();
    if control {
        return match key.as_str() {
            "plus" | "equal" | "kp_add" | "+" | "=" => ReaderKeyAction::ScaleUp,
            "minus" | "underscore" | "kp_subtract" | "-" | "_" => ReaderKeyAction::ScaleDown,
            _ => ReaderKeyAction::Ignore,
        };
    }
    match key.as_str() {
        "j" => ReaderKeyAction::Next,
        "k" => ReaderKeyAction::Previous,
        "n" => ReaderKeyAction::ToggleNotes,
        "b" => ReaderKeyAction::ToggleKeep,
        "o" => ReaderKeyAction::OpenOriginal,
        "escape" => ReaderKeyAction::CloseOrDismiss,
        "slash" | "kp_divide" | "/" => ReaderKeyAction::OpenSearch,
        _ => ReaderKeyAction::Ignore,
    }
}

/// Keep keyboard behavior independent of whether the current article has AI
/// text: N and B only act when the reader can honestly perform them.
pub fn key_action_for_article(
    key: &str,
    control: bool,
    alt: bool,
    has_ai: bool,
    has_article: bool,
) -> ReaderKeyAction {
    let action = key_action(key, control, alt);
    match action {
        ReaderKeyAction::ToggleNotes if !has_ai => ReaderKeyAction::Ignore,
        ReaderKeyAction::ToggleKeep | ReaderKeyAction::OpenOriginal if !has_article => {
            ReaderKeyAction::Ignore
        }
        _ => action,
    }
}

/// The keys of notes that should sit beside block `index`: each note once,
/// in the order its keys first occur anywhere in the article.
pub fn notes_beside(article: &Article, index: usize) -> Vec<String> {
    let Some(ai) = article.ai.as_ref() else { return Vec::new() };
    let first_block = |key: &str| ai.terms.iter().filter(|t| t.key.as_str() == key).map(|t| t.block).min();
    let mut keys: Vec<&str> = Vec::new();
    for term in &ai.terms {
        let key = term.key.as_str();
        if !keys.contains(&key) && first_block(key) == Some(index) && ai.notes.iter().any(|n| n.key.as_str() == key) {
            keys.push(key);
        }
    }
    // Preserve the notes' own order for stability.
    ai.notes
        .iter()
        .filter(|n| keys.contains(&n.key.as_str()))
        .map(|n| n.key.as_str().to_owned())
        .collect()
}


/// What the Keep control should show after a reply or a failure. The
/// optimistic toggle is only local; a failure restores the service-confirmed
/// state, while a late reply never overwrites a newer article generation.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct KeepOutcome {
    pub kept: bool,
    pub from_reply: bool,
}

pub fn keep_from_reply(state: &sill_client::doc::ArticleState) -> KeepOutcome {
    KeepOutcome { kept: state.kept, from_reply: true }
}

pub fn keep_after_failure(confirmed: bool) -> KeepOutcome {
    KeepOutcome { kept: confirmed, from_reply: false }
}

/// The note cards drawn beside block `index`: one card per key, at the first
/// block where that key occurs, in contract note order. Keys without a note
/// never produce a card, and AI-less articles never produce notes.
pub fn note_cards_beside<'a>(article: &'a Article, index: usize) -> Vec<(&'a str, &'a str, &'a str)> {
    let Some(ai) = article.ai.as_ref() else { return Vec::new() };
    notes_beside(article, index)
        .into_iter()
        .filter_map(|key| {
            let note = ai.notes.iter().find(|n| n.key.as_str() == key)?;
            Some((note.key.as_str(), note.term.as_str(), note.text.as_str()))
        })
        .collect()
}

/// The term spans to draw in block `index`, paired with their note text.
pub fn terms_for_block<'a>(article: &'a Article, index: usize) -> Vec<(&'a str, (usize, usize), &'a str)> {
    let Some(ai) = article.ai.as_ref() else { return Vec::new() };
    ai.terms
        .iter()
        .filter(|t| t.block == index)
        .filter_map(|t| {
            let note = ai.notes.iter().find(|n| n.key == t.key)?;
            Some((t.key.as_str(), t.span, note.text.as_str()))
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use sill_client::doc::{
    Access, Alternative, ArticleState, DeeperLabel, Id, Key, Kind, Prepared, Source, Term, WebAddress, Why, WhyCode, WrittenBy,
};

    fn time(text: &str) -> Time {
        Time::parse(text).unwrap()
    }

    fn article(ai: Option<Ai>) -> Article {
        Article {
            id: Id::parse("a_abc123").unwrap(),
            kind: Kind::News,
            topic: "Markets".into(),
            subject: "Rates".into(),
            neighbour_of: None,
            source: Source { name: "Daily".into(), kind: SourceType::News },
            url: WebAddress::parse("https://example.com/a").unwrap(),
            published_at: Some(time("2026-11-13T14:09:00Z")),
            fetched_at: time("2026-11-13T14:10:00Z"),
            read_minutes: 4,
            headline_original: "Rates hold <steady>".into(),
            opening_lines: None,
            access: Access::Full,
            body: vec![Block::Paragraph(sill_client::doc::Prose { text: "Body.".into(), marks: vec![] })],
            alternatives: vec![],
            deeper: vec![],
            prepared: Prepared::Ready,
            ai,
            why: Why { code: WhyCode::FollowsTopic, text: "Because.".into() },
            state: ArticleState { new: true, seen: false, read: false, kept: false, kept_at: None, hidden: false },
        }
    }

    fn ai() -> Ai {
        Ai {
            written_by: WrittenBy { model: "glyph-cluster".into() },
            written_at: time("2026-11-13T14:09:00Z"),
            headline_rewritten: "Rates stay put".into(),
            summary: "Summary.".into(),
            summary_basis: sill_client::doc::Basis::Full,
            context: vec!["Why.".into()],
            notes: vec![sill_client::doc::Note {
                key: Key::parse("policy-rate").unwrap(),
                term: "policy rate".into(),
                text: "The rate a central bank pays.".into(),
            }],
            terms: vec![Term {
                key: Key::parse("policy-rate").unwrap(),
                block: 0,
                span: (0, 6),
            }],
        }
    }

    #[test]
    fn without_ai_text_the_publisher_headline_is_the_title() {
        let plain = article(None);
        let h = headline(&plain);
        assert_eq!(h.text, "Rates hold <steady>");
        assert!(!h.rewritten);
        assert_eq!(plain.ai, None);
    }

    #[test]
    fn with_ai_text_the_rewritten_headline_and_written_by_line_are_used() {
        let prepared = article(Some(ai()));
        let h = headline(&prepared);
        assert_eq!(h.text, "Rates stay put");
        assert!(h.rewritten);
        assert_eq!(original_line("Rates hold <steady>"), "Original headline: Rates hold <steady> · headline rewritten by AI");
        assert_eq!(written_line(prepared.ai.as_ref().unwrap()), "Headline, summary and notes written by Glyph Cluster · 13 Nov 2026, 2:09 pm");
        assert_eq!(model_display("beam-contributor"), "Beam Contributor");
        assert_eq!(model_display("other/model"), "other/model");
    }

    #[test]
    fn meta_line_and_dates_follow_the_design() {
        let a = article(None);
        assert_eq!(meta_line(&a), "MARKETS · Daily · 13 Nov 2026 · 4 min read");
        assert_eq!(date_label(&time("2026-11-13T00:00:00Z")), "13 Nov 2026");
        assert_eq!(datetime_label(&time("2026-11-13T00:09:00Z")), "13 Nov 2026, 12:09 am");
        assert_eq!(datetime_label(&time("2026-11-13T12:00:00Z")), "13 Nov 2026, 12:00 pm");
        assert_eq!(datetime_label(&time("2026-11-13T23:59:00Z")), "13 Nov 2026, 11:59 pm");
        assert_eq!(datetime_label(&time("2026-11-13T00:00:00Z")), "13 Nov 2026, 12:00 am");
    }

    #[test]
    fn a_primer_without_a_publication_date_is_evergreen() {
        let mut a = article(None);
        a.published_at = None;
        assert_eq!(meta_line(&a), "MARKETS · Daily · Evergreen · 4 min read");
    }

    #[test]
    fn access_states_name_the_boundary_honestly() {
        assert!(text_end(Access::Full, "Daily").is_none());
        let partial = text_end(Access::Partial, "Daily").unwrap();
        assert_eq!(partial.title, "The retrieved text ends here");
        assert!(partial.body.contains("only part") && partial.body.contains("Daily"));
        let none = text_end(Access::None, "Daily").unwrap();
        assert_eq!(none.title, "The retrieved text ends here");
        assert!(none.body.contains("could not retrieve") && none.body.contains("Daily"));
    }

    #[test]
    fn notes_are_placed_beside_the_first_block_with_their_term() {
        let mut prepared = article(Some(ai()));
        // Two occurrences of the same key: it belongs beside the first block only.
        if let Some(ai) = prepared.ai.as_mut() {
            ai.terms.push(Term { key: Key::parse("policy-rate").unwrap(), block: 1, span: (0, 6) });
        }
        assert_eq!(notes_beside(&prepared, 0), vec!["policy-rate".to_owned()]);
        assert!(notes_beside(&prepared, 1).is_empty());
        let terms = terms_for_block(&prepared, 0);
        assert_eq!(terms.len(), 1);
        assert_eq!(terms[0].0, "policy-rate");
        assert_eq!(terms[0].2, "The rate a central bank pays.");
        assert!(terms_for_block(&article(None), 0).is_empty());
    }

    #[test]
    fn provenance_line_names_the_model_and_never_provider() {
        let prepared = article(Some(ai()));
        let ai = prepared.ai.as_ref().unwrap();
        assert_eq!(written_line(ai), "Headline, summary and notes written by Glyph Cluster · 13 Nov 2026, 2:09 pm");
        assert!(!written_line(ai).contains("Claude"));
        assert!(!written_line(ai).contains("Codex"));
        assert_eq!(model_display("beam-contributor"), "Beam Contributor");
        assert_eq!(model_display("glyph-cluster"), "Glyph Cluster");
    }

    #[test]
    fn keep_failure_and_reply_preserve_truthful_state() {
        let plain = article(None);
        let previous = plain.state.kept;
        assert_eq!(keep_after_failure(previous), KeepOutcome { kept: previous, from_reply: false });
        let mut state = plain.state.clone();
        state.kept = true;
        assert_eq!(keep_from_reply(&state), KeepOutcome { kept: true, from_reply: true });
        state.kept = false;
        assert_eq!(keep_from_reply(&state), KeepOutcome { kept: false, from_reply: true });
    }

    #[test]
    fn r13_note_cards_have_term_text_once_at_first_block_only() {
        let mut prepared = article(Some(ai()));
        if let Some(ai) = prepared.ai.as_mut() {
            ai.notes.push(sill_client::doc::Note {
                key: Key::parse("growth").unwrap(),
                term: "growth".into(),
                text: "The change in output.".into(),
            });
            ai.terms.push(Term { key: Key::parse("growth").unwrap(), block: 1, span: (0, 6) });
            // A term without a note must not produce a card.
            ai.terms.push(Term { key: Key::parse("unknown-term").unwrap(), block: 0, span: (1, 2) });
        }
        assert_eq!(note_cards_beside(&prepared, 0), vec![("policy-rate", "policy rate", "The rate a central bank pays.")]);
        assert_eq!(note_cards_beside(&prepared, 1), vec![("growth", "growth", "The change in output.")]);
        assert_eq!(note_cards_beside(&article(Some(ai())), 1), vec![]);
        assert_eq!(note_cards_beside(&article(None), 0), vec![]);
    }

    #[test]
    fn r13_partial_boundary_is_explicit_and_full_has_none() {
        let mut partial = article(Some(ai()));
        partial.access = Access::Partial;
        let end = text_end(partial.access, &partial.source.name).unwrap();
        assert_eq!(end.title, "The retrieved text ends here");
        assert!(end.body.contains(&format!("part of this article from {}", partial.source.name)));
        assert!(text_end(Access::Full, &partial.source.name).is_none());
        let mut none = partial.clone();
        none.access = Access::None;
        let end = text_end(none.access, &none.source.name).unwrap();
        assert!(end.body.contains("could not retrieve") && end.body.contains(&none.source.name));
    }

    #[test]
    fn r13_alternative_and_deeper_labels_follow_contract() {
        let alt = Alternative {
            source: "Other Daily".into(),
            headline: "Other headline".into(),
            url: WebAddress::parse("https://example.org/other").unwrap(),
            access: Access::Partial,
            article_id: Some(Id::parse("a_other123").unwrap()),
        };
        assert_eq!(alternative_meta(&alt), "Other Daily · partial text · opens in Sill");
        let mut web = alt.clone();
        web.article_id = None;
        assert_eq!(alternative_meta(&web), "Other Daily · partial text · opens in the browser");
        assert_eq!(deeper_label(DeeperLabel::Primer), "Primer");
        assert_eq!(deeper_label(DeeperLabel::Harder), "One step harder");
    }

    #[test]
    fn math_text_is_verbatim_and_other_notations_are_omitted() {
        assert_eq!(math_block_text(Notation::Text, "1 + 1 = 2"), "1 + 1 = 2");
        assert_eq!(math_block_text(Notation::Tex, r"\frac{1}{2}"), omitted_block_text(OmittedBlock::Math));
        assert_eq!(math_block_text(Notation::Mathml, "<math><mn>1</mn></math>"), omitted_block_text(OmittedBlock::Math));
    }

    #[test]
    fn r13_note_rendering_keeps_ai_separate_and_never_leaks_empty_notes() {
        let mut with_ai = article(Some(ai()));
        if let Some(ai) = with_ai.ai.as_mut() {
            ai.context = vec!["Why it matters.".into(), "What to watch.".into()];
        }
        assert_eq!(note_tag("policy rate"), "policy rate · AI note");
        let cards = note_cards_beside(&with_ai, 0);
        assert_eq!(cards.len(), 1);
        assert!(!cards[0].2.contains("Why it matters."));
        let plain = article(None);
        assert!(note_cards_beside(&plain, 0).is_empty());
        assert!(terms_for_block(&plain, 0).is_empty());
        assert!(notes_beside(&plain, 0).is_empty());
    }

    #[test]
    fn r13_provenance_tracks_the_model_identifier_not_the_provider() {
        let mut with_ai = article(Some(ai()));
        if let Some(ai) = with_ai.ai.as_mut() {
            ai.written_by.model = "beam-contributor".into();
        }
        let line = written_line(with_ai.ai.as_ref().unwrap());
        assert_eq!(line, "Headline, summary and notes written by Beam Contributor · 13 Nov 2026, 2:09 pm");
        assert!(!line.contains("beam-contributor"));
        assert!(!line.contains("Claude") && !line.contains("Codex"));
    }

    #[test]
    fn r13_keep_helpers_cover_reply_and_failure_edges() {
        assert_eq!(keep_after_failure(false), KeepOutcome { kept: false, from_reply: false });
        assert_eq!(keep_after_failure(true), KeepOutcome { kept: true, from_reply: false });
        let state = sill_client::doc::ArticleState { new: false, seen: true, read: true, kept: true, kept_at: None, hidden: false };
        assert_eq!(keep_from_reply(&state), KeepOutcome { kept: true, from_reply: true });
        let state = sill_client::doc::ArticleState { kept: false, ..state };
        assert_eq!(keep_from_reply(&state), KeepOutcome { kept: false, from_reply: true });
    }

    #[test]
    fn r13_partial_boundaries_keep_source_text_separate_from_ai() {
        let mut partial = article(Some(ai()));
        partial.access = Access::Partial;
        partial.body.push(Block::Omitted { what: OmittedBlock::Table });
        let end = text_end(partial.access, &partial.source.name).unwrap();
        assert_eq!(end.title, "The retrieved text ends here");
        assert!(end.body.contains("Nothing below this line is from Daily."));
        assert_eq!(omitted_block_text(OmittedBlock::Table), "A table is not shown.");
        assert!(!end.body.contains("Summary."));
        let mut none = article(None);
        none.access = Access::None;
        let end = text_end(none.access, &none.source.name).unwrap();
        assert!(end.body.contains("could not retrieve") && end.body.contains("Daily"));
    }

    #[test]
    fn block_stand_ins_do_not_invent_content() {
        assert_eq!(omitted_block_text(OmittedBlock::Math), "A formula is not shown.");
        assert_eq!(figure_text(Media::Image), "Image not shown.");
        assert_eq!(omitted_inline_text(Some(OmittedInline::Math)), "[formula not shown]");
        assert_eq!(omitted_inline_text(None), "[not shown]");
    }

    #[test]
    fn live_inline_media_placeholder_is_read_as_other_but_other_unknowns_still_refuse() {
        let vectors: Value = serde_json::from_str(
            &std::fs::read_to_string(concat!(
                env!("CARGO_MANIFEST_DIR"),
                "/../../contract/vectors/article.json"
            ))
            .unwrap(),
        )
        .unwrap();
        let mut value = vectors["exchanges"][0]["response"]["result"].clone();
        let blocks = value["body"].as_array_mut().unwrap();
        blocks.push(serde_json::json!({
            "type": "paragraph",
            "text": "\u{FFFC}",
            "marks": [{"type": "omitted", "what": "media", "span": [0, 1]}]
        }));
        blocks.push(serde_json::json!({
            "type": "list",
            "ordered": false,
            "items": [{
                "text": "\u{FFFC}",
                "level": 0,
                "marks": [{"type": "omitted", "what": "media", "span": [0, 1]}]
            }]
        }));
        let article = decode_article(value.clone()).expect("live inline media placeholder decodes");
        assert!(matches!(
            article.body.last(),
            Some(Block::List { items, .. })
                if matches!(items[0].marks.as_slice(), [sill_client::doc::Mark::Omitted {
                    what: Some(OmittedInline::Other), ..
                }])
        ));

        let mut bad = value;
        bad["body"].as_array_mut().unwrap().push(serde_json::json!({
            "type": "paragraph",
            "text": "\u{FFFC}",
            "marks": [{"type": "omitted", "what": "video", "span": [0, 1]}]
        }));
        let failure = decode_article(bad).expect_err("an unlisted inline omission is still refused");
        assert_eq!(failure.code, Code::Unreadable);
    }

    #[test]
    fn r13_keyboard_actions_follow_the_design_and_ai_boundaries() {
        use ReaderKeyAction::*;
        assert_eq!(key_action("j", false, false), Next);
        assert_eq!(key_action("K", false, false), Previous);
        assert_eq!(key_action("n", false, false), ToggleNotes);
        assert_eq!(key_action("b", false, false), ToggleKeep);
        assert_eq!(key_action("O", false, false), OpenOriginal);
        assert_eq!(key_action("slash", false, false), OpenSearch);
        assert_eq!(key_action("Escape", false, false), CloseOrDismiss);
        assert_eq!(key_action("equal", true, false), ScaleUp);
        assert_eq!(key_action("plus", true, false), ScaleUp);
        assert_eq!(key_action("minus", true, false), ScaleDown);
        assert_eq!(key_action("j", true, false), Ignore);
        assert_eq!(key_action("j", false, true), Ignore);
        assert_eq!(key_action_for_article("n", false, false, false, true), Ignore);
        assert_eq!(key_action_for_article("n", false, false, true, true), ToggleNotes);
        assert_eq!(key_action_for_article("b", false, false, true, false), Ignore);
        assert_eq!(key_action_for_article("o", false, false, true, false), Ignore);
    }
}
