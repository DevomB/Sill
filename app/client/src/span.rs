//! The contract's span rule. A span is half-open and counts Unicode code
//! points. A span that is empty, out of range, cuts a grapheme cluster or
//! overlaps one already kept is dropped, and none is ever moved.
use std::ops::Range;

use unicode_segmentation::UnicodeSegmentation;

pub type Span = (usize, usize);

/// The UTF-8 byte range of a span, or `None` when the span is empty, out of
/// range or cuts a grapheme cluster. Pango indexes text in UTF-8 bytes, so
/// every drawn span goes through this.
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

/// The spans of one kind in one text, read in the order given: the byte range
/// of each span that may be drawn, and `None` for each that is dropped.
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

#[cfg(test)]
mod tests {
    use serde_json::Value;

    use super::*;

    fn cases(list: &str) -> Vec<Value> {
        let path = format!("{}/../../contract/vectors/offsets.json", env!("CARGO_MANIFEST_DIR"));
        let vectors: Value = serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap();
        vectors[list].as_array().unwrap().clone()
    }

    fn span(value: &Value) -> Span {
        (value[0].as_u64().unwrap() as usize, value[1].as_u64().unwrap() as usize)
    }

    #[test]
    fn every_offset_case_maps_to_the_expected_text() {
        let cases = cases("offsets");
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
        let cases = cases("bad_spans");
        assert!(cases.len() >= 9);
        for case in cases {
            let (name, text) = (case["name"].as_str().unwrap(), case["text"].as_str().unwrap());
            let spans: Vec<Span> = case["spans"].as_array().unwrap().iter().map(span).collect();
            let kept: Vec<Span> = spans
                .iter()
                .zip(usable(text, &spans))
                .filter(|(_, range)| range.is_some())
                .map(|(span, _)| *span)
                .collect();
            let expected: Vec<Span> = case["keep"].as_array().unwrap().iter().map(span).collect();
            assert_eq!(kept, expected, "{name}");
        }
    }
}
