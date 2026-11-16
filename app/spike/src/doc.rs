//! The contract documents the application reads (contract/schema), and the
//! contract's span rule. A field this client does not know is ignored. A block
//! type it does not know is kept as `Unknown` and a mark type it does not know
//! is dropped. Any other coded field is an enum with no catch-all, so a value
//! this client does not know refuses the document, as the contract requires.
use std::ops::Range;

use serde::{Deserialize, Serialize};
use unicode_segmentation::UnicodeSegmentation;

pub type Span = (usize, usize);

#[derive(Debug, Deserialize)]
pub struct Source {
    pub name: String,
}

#[derive(Debug, Deserialize)]
pub struct Mark {
    #[serde(rename = "type")]
    pub kind: String,
    pub span: Span,
    pub href: Option<String>,
}

#[derive(Debug, Deserialize, PartialEq, Clone, Copy)]
#[serde(rename_all = "snake_case")]
pub enum Access {
    Full,
    Partial,
    None,
}

#[derive(Debug, Deserialize, PartialEq, Clone, Copy)]
#[serde(rename_all = "snake_case")]
pub enum Prepared {
    Ready,
    Waiting,
    None,
}

#[derive(Debug, Deserialize, Serialize, PartialEq, Clone, Copy)]
#[serde(rename_all = "snake_case")]
pub enum State {
    FirstLaunch,
    FirstLaunchOffline,
    Offline,
    SummariesOff,
    ProcessingLimit,
    UpdateFailed,
    Preparing,
    NewSelectionReady,
    NoNewArticles,
    UpToDate,
}

#[derive(Debug, Deserialize, PartialEq, Clone, Copy)]
#[serde(rename_all = "snake_case")]
pub enum Notation {
    Tex,
    Mathml,
    Text,
}

#[derive(Debug, Deserialize, Serialize, PartialEq, Clone, Copy)]
#[serde(rename_all = "snake_case")]
pub enum Media {
    Image,
    Chart,
    Video,
    Audio,
    Embed,
}

#[derive(Debug, Deserialize)]
pub struct Item {
    pub text: String,
    #[serde(default)]
    pub marks: Vec<Mark>,
    pub level: u8,
}

#[derive(Debug, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum Block {
    Paragraph {
        text: String,
        #[serde(default)]
        marks: Vec<Mark>,
    },
    Quote {
        text: String,
        #[serde(default)]
        marks: Vec<Mark>,
    },
    Heading {
        level: u8,
        text: String,
    },
    List {
        ordered: bool,
        items: Vec<Item>,
    },
    Table {
        caption: Option<String>,
        header_rows: usize,
        truncated: bool,
        rows: Vec<Vec<String>>,
    },
    Code {
        lines: Vec<String>,
    },
    Math {
        notation: Notation,
        source: String,
    },
    Figure {
        media: Media,
        caption: Option<String>,
        alt: Option<String>,
    },
    Correction {
        text: String,
    },
    Omitted {
        what: String,
    },
    /// A block type this client does not know. It is drawn as omitted, so a
    /// later addition to the contract never hides the rest of an article.
    #[serde(other)]
    Unknown,
}

#[derive(Debug, Deserialize)]
pub struct Note {
    pub key: String,
    pub term: String,
    pub text: String,
}

#[derive(Debug, Deserialize)]
pub struct Term {
    pub key: String,
    pub block: usize,
    pub span: Span,
}

#[derive(Debug, Deserialize)]
pub struct WrittenBy {
    pub provider: String,
    pub model: String,
}

#[derive(Debug, Deserialize)]
pub struct Ai {
    pub written_by: WrittenBy,
    pub headline_rewritten: String,
    pub context: Vec<String>,
    pub notes: Vec<Note>,
    pub terms: Vec<Term>,
}

#[derive(Debug, Deserialize)]
pub struct Deeper {
    pub label: String,
    pub headline: String,
}

#[derive(Debug, Deserialize)]
pub struct Article {
    pub source: Source,
    pub headline_original: String,
    pub access: Access,
    pub body: Vec<Block>,
    pub deeper: Vec<Deeper>,
    pub ai: Option<Ai>,
}

#[derive(Debug, Deserialize)]
pub struct RowState {
    pub kept: bool,
}

#[derive(Debug, Deserialize)]
pub struct Row {
    pub topic: String,
    pub source: Source,
    pub prepared: Prepared,
    pub headline_original: String,
    pub headline_rewritten: Option<String>,
    pub state: RowState,
}

#[derive(Debug, Deserialize)]
pub struct Selection {
    pub rows: Vec<Row>,
}

#[derive(Debug, Deserialize)]
pub struct Status {
    pub state: State,
}

#[derive(Debug, Deserialize)]
pub struct Shelf {
    pub status: Status,
    pub selection: Option<Selection>,
}

/// The UTF-8 byte range of a span given in Unicode code points, or `None` when
/// the span is empty, out of range or cuts a grapheme cluster. Pango indexes
/// text in UTF-8 bytes, so this is the conversion every drawn span goes through.
pub fn byte_range(text: &str, span: Span) -> Option<Range<usize>> {
    let (start, end) = span;
    if start >= end {
        return None;
    }
    let mut offsets = text.char_indices().map(|(at, _)| at).chain(std::iter::once(text.len()));
    let from = offsets.nth(start)?;
    let to = offsets.nth(end - start - 1)?;
    let on_boundary = |at: usize| at == text.len() || text.grapheme_indices(true).any(|(i, _)| i == at);
    (on_boundary(from) && on_boundary(to)).then_some(from..to)
}

/// The spans of one kind in one block that may be drawn. A span that breaks
/// the rule (range, cluster boundary, order, overlap) is dropped. None is moved.
pub fn usable(text: &str, spans: &[Span]) -> Vec<Option<Range<usize>>> {
    let mut drawn_to = 0;
    spans
        .iter()
        .map(|&span| {
            let range = byte_range(text, span)?;
            if range.start < drawn_to {
                return None;
            }
            drawn_to = range.end;
            Some(range)
        })
        .collect()
}

/// The golden vectors the service and the shelf clients are also held to.
#[cfg(test)]
pub(crate) mod testing {
    use super::Span;
    use serde_json::Value;

    pub fn vectors(name: &str) -> Value {
        let path = format!("{}/../../contract/vectors/{name}.json", env!("CARGO_MANIFEST_DIR"));
        serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap()
    }

    pub fn span(value: &Value) -> Span {
        (value[0].as_u64().unwrap() as usize, value[1].as_u64().unwrap() as usize)
    }

    /// The first article the vectors hold, to change one thing in and decode again.
    pub fn an_article() -> Value {
        let exchanges = vectors("article");
        let exchange = exchanges["exchanges"]
            .as_array()
            .unwrap()
            .iter()
            .find(|e| e["request"]["method"] == "article.get" && e["response"]["ok"] == true)
            .unwrap();
        exchange["response"]["result"].clone()
    }
}

#[cfg(test)]
mod tests {
    use super::testing::{an_article, span, vectors};
    use super::*;

    #[test]
    fn every_offset_case_maps_to_the_expected_text() {
        let cases = vectors("offsets");
        let cases = cases["offsets"].as_array().unwrap();
        assert!(cases.len() >= 11);
        for case in cases {
            let (name, text) = (case["name"].as_str().unwrap(), case["text"].as_str().unwrap());
            let range = byte_range(text, span(&case["span"])).unwrap_or_else(|| panic!("{name}: span refused"));
            assert_eq!(&text[range.clone()], case["expect"].as_str().unwrap(), "{name}");
            assert_eq!((range.start, range.end), span(&case["utf8_span"]), "{name}");
        }
    }

    #[test]
    fn every_bad_span_case_keeps_exactly_the_spans_the_vector_names() {
        let cases = vectors("offsets");
        let cases = cases["bad_spans"].as_array().unwrap();
        assert!(cases.len() >= 9);
        for case in cases {
            let (name, text) = (case["name"].as_str().unwrap(), case["text"].as_str().unwrap());
            let spans: Vec<Span> = case["spans"].as_array().unwrap().iter().map(span).collect();
            let kept: Vec<Span> =
                spans.iter().zip(usable(text, &spans)).filter(|(_, range)| range.is_some()).map(|(span, _)| *span).collect();
            let expected: Vec<Span> = case["keep"].as_array().unwrap().iter().map(span).collect();
            assert_eq!(kept, expected, "{name}");
        }
    }

    #[test]
    fn a_block_type_this_client_does_not_know_decodes_as_unknown() {
        let block: Block = serde_json::from_str(r#"{"type": "hologram", "frames": [1, 2]}"#).unwrap();
        assert!(matches!(block, Block::Unknown));
    }

    // The schemas list every value and every field, so no vector can carry
    // these two cases. The contract has each client test them itself.
    #[test]
    fn a_field_this_client_does_not_know_is_ignored() {
        let mut article = an_article();
        article["added_later"] = serde_json::json!({"anything": [1, 2]});
        article["source"]["added_later"] = "x".into();
        assert!(serde_json::from_value::<Article>(article).is_ok());
    }

    #[test]
    fn a_coded_value_this_client_does_not_know_refuses_the_document() {
        let mut article = an_article();
        article["access"] = "members".into();
        assert!(serde_json::from_value::<Article>(article).is_err());
        let mut shelf = vectors("shelf")["exchanges"][0]["response"]["result"].clone();
        assert!(serde_json::from_value::<Shelf>(shelf.clone()).is_ok());
        shelf["status"]["state"] = "exploded".into();
        assert!(serde_json::from_value::<Shelf>(shelf).is_err());
    }

    #[test]
    fn every_article_and_shelf_vector_decodes() {
        let mut decoded = 0;
        for exchange in vectors("article")["exchanges"].as_array().unwrap() {
            if exchange["request"]["method"] == "article.get" && exchange["response"]["ok"] == true {
                let article: Article = serde_json::from_value(exchange["response"]["result"].clone())
                    .unwrap_or_else(|e| panic!("{}: {e}", exchange["name"]));
                assert!(!article.body.is_empty());
                decoded += 1;
            }
        }
        for exchange in vectors("shelf")["exchanges"].as_array().unwrap() {
            if exchange["response"]["ok"] == true {
                let _: Shelf = serde_json::from_value(exchange["response"]["result"].clone())
                    .unwrap_or_else(|e| panic!("{}: {e}", exchange["name"]));
                decoded += 1;
            }
        }
        assert!(decoded >= 8, "only {decoded} vectors decoded");
    }
}
