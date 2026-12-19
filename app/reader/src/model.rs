//! What the reader shows, worked out from the contract's documents without
//! GTK: headlines, the meta line, access boundaries, deeper links, the
//! written-by line and the words the design owns. Wording that the design
//! does not define stays conservative and says only what is true.
use sill_client::doc::{
    Access, Ai, Alternative, Article, Block, DeeperLabel, Media, OmittedBlock, OmittedInline, SourceType, Time,
};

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
/// identifier; the reader shows a display name, never the identifier.
pub fn model_display(model: &str) -> String {
    match model {
        "ci/deepseek-v4.1-flash-1214" => "DeepSeek V4.1 Flash".to_owned(),
        "ci/gemini-3.8-flash" => "Gemini 3.8 Flash".to_owned(),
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
    use sill_client::doc::{ArticleState, Id, Key, Kind, Prepared, Provider, Source, Term, WebAddress, Why, WhyCode, WrittenBy};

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
            written_by: WrittenBy { provider: Provider::Claude, model: "ci/gemini-3.8-flash".into() },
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
        assert_eq!(written_line(prepared.ai.as_ref().unwrap()), "Headline, summary and notes written by Gemini 3.8 Flash · 13 Nov 2026, 2:09 pm");
        assert_eq!(model_display("ci/deepseek-v4.1-flash-1214"), "DeepSeek V4.1 Flash");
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
    fn block_stand_ins_do_not_invent_content() {
        assert_eq!(omitted_block_text(OmittedBlock::Math), "A formula is not shown.");
        assert_eq!(figure_text(Media::Image), "Image not shown.");
        assert_eq!(omitted_inline_text(Some(OmittedInline::Math)), "[formula not shown]");
        assert_eq!(omitted_inline_text(None), "[not shown]");
    }
}
