//! Conformance to the contract (`contract/README.md`): every response in the
//! vectors is read, nothing valid is refused, and the cases the contract says
//! each client tests itself, which no vector can carry.
use std::cell::RefCell;
use std::collections::BTreeSet;
use std::future::Future;
use std::os::unix::ffi::OsStrExt;
use std::path::Path;
use std::pin::pin;
use std::rc::Rc;
use std::task::{Context, Poll, Waker};

use serde::de::DeserializeOwned;
use serde_json::{Value, json};

use crate::client::{Client, Event, Heard, Transport};
use crate::doc::*;
use crate::envelope::{self, Changed, Code, Failure};
use crate::span;

// The contract's files.

fn contract(path: &str) -> Value {
    let path = format!("{}/../../contract/{path}", env!("CARGO_MANIFEST_DIR"));
    let text = std::fs::read_to_string(&path).unwrap_or_else(|error| panic!("{path}: {error}"));
    serde_json::from_str(&text).unwrap_or_else(|error| panic!("{path}: {error}"))
}

fn names(directory: &str) -> Vec<String> {
    let path = format!("{}/../../contract/{directory}", env!("CARGO_MANIFEST_DIR"));
    let mut names: Vec<String> = std::fs::read_dir(&path)
        .unwrap_or_else(|error| panic!("{path}: {error}"))
        .filter_map(|entry| {
            entry.expect("a directory entry").file_name().to_str()?.strip_suffix(".json").map(str::to_owned)
        })
        .collect();
    names.sort();
    names
}

struct Exchange {
    name: String,
    request: Value,
    response: Value,
}

/// Every exchange in the vectors, named `<file>: <name>`.
fn exchanges() -> Vec<Exchange> {
    let mut all = Vec::new();
    for file in names("vectors") {
        let vectors = contract(&format!("vectors/{file}.json"));
        for exchange in vectors["exchanges"].as_array().into_iter().flatten() {
            all.push(Exchange {
                name: format!("{file}: {}", exchange["name"].as_str().expect("a name")),
                request: exchange["request"].clone(),
                response: exchange["response"].clone(),
            });
        }
    }
    all
}

/// The result of the exchange with this name.
fn result(name: &str) -> Value {
    let found = exchanges().into_iter().find(|exchange| exchange.name == name);
    found.unwrap_or_else(|| panic!("no vector is named {name:?}")).response["result"].clone()
}

fn article() -> Value {
    result("article: prepared article with every block type, written by the fallback")
}

fn shelf() -> Value {
    result("shelf: up to date")
}

fn settings() -> Value {
    result("settings: defaults")
}

fn wire(code: Code) -> &'static str {
    match code {
        Code::UnsupportedVersion => "unsupported_version",
        Code::UnknownMethod => "unknown_method",
        Code::InvalidParams => "invalid_params",
        Code::NotFound => "not_found",
        Code::Conflict => "conflict",
        Code::NotPending => "not_pending",
        Code::LimitReached => "limit_reached",
        Code::Offline => "offline",
        Code::Busy => "busy",
        Code::TooLarge => "too_large",
        Code::Internal => "internal",
        Code::Transport => "no answer",
        Code::Unreadable => "an answer not read",
    }
}

/// Says whether a value is read.
type Known = fn(&Value) -> bool;

fn reads<T: DeserializeOwned>(value: &Value) -> bool {
    serde_json::from_value::<T>(value.clone()).is_ok()
}

fn read<T: DeserializeOwned>(value: Value) -> T {
    serde_json::from_value(value).unwrap_or_else(|error| panic!("refused: {error}"))
}

/// Reads a response as the document its method answers.
fn revision(method: &str, id: u64, text: &str) -> Result<u64, Failure> {
    fn of<T: DeserializeOwned>(method: &str, id: u64, text: &str) -> Result<u64, Failure> {
        envelope::response::<T>(method, id, text).map(|reply| reply.rev)
    }
    match method {
        "shelf.get" | "shelf.commit" | "shelf.different" => of::<Shelf>(method, id, text),
        "selection.get" => of::<Selection>(method, id, text),
        "article.get" => of::<Article>(method, id, text),
        "article.set" => of::<Marked>(method, id, text),
        "shelf.mark_seen" | "article.reading" | "feedback.undo" => of::<Done>(method, id, text),
        "feedback.add" => of::<Feedback>(method, id, text),
        "library.list" => of::<Library>(method, id, text),
        "settings.get" | "settings.set" => of::<Settings>(method, id, text),
        "models.check" => of::<ModelsCheck>(method, id, text),
        "service.hello" => of::<Hello>(method, id, text),
        "data.clear" => of::<Cleared>(method, id, text),
        "data.export" => of::<Exported>(method, id, text),
        "data.reset" => of::<Reset>(method, id, text),
        "update.request" => of::<Done>(method, id, text),
        // A method of a development profile has no typed call. Only its envelope is read.
        other if other.starts_with("dev.") => of::<Value>(method, id, text),
        other => panic!("this test knows no document for {other}"),
    }
}

// The vectors.

#[test]
fn every_response_in_the_vectors_is_read() {
    let all = exchanges();
    assert!(all.len() >= 59, "only {} exchanges were found", all.len());
    for Exchange { name, request, response } in all {
        let method = request["method"].as_str().expect("a method");
        let id = request["id"].as_u64().expect("an integer id");
        let text = response.to_string();
        if response["ok"] == json!(true) {
            assert_eq!(revision(method, id, &text), Ok(response["rev"].as_u64().expect("a rev")), "{name}");
        } else {
            let failure = envelope::response::<Value>(method, id, &text).expect_err(&name);
            assert_eq!(wire(failure.code), response["error"]["code"], "{name}");
            assert_eq!(failure.message, response["error"]["message"], "{name}");
            assert_eq!(failure.detail.as_ref(), response["error"].get("detail"), "{name}");
        }
    }
}

#[test]
fn the_r13_article_vector_names_only_the_model_that_wrote_it() {
    let document = article();
    assert!(document["ai"]["written_by"].get("provider").is_none());
    let article: Article = read(document);
    let ai = article.ai.expect("AI text");
    assert_eq!(ai.written_by, WrittenBy { model: "ci/gemini-3.8-flash".into() });
}

#[test]
fn the_r13_shelf_vector_counts_calls_by_role_and_names_models_without_a_provider() {
    let shelf: Shelf = read(shelf());
    assert_eq!(shelf.status.calls.by_role, ByRole { primary: 5, fallback: 0 });
    let models: Vec<(&str, Role)> = shelf.status.models.iter().map(|model| (model.model.as_str(), model.role)).collect();
    assert_eq!(models, [("ci/deepseek-v4.1-flash-1214", Role::Primary), ("ci/gemini-3.8-flash", Role::Fallback)]);
}

fn type_of(block: &Block) -> &'static str {
    match block {
        Block::Paragraph(_) => "paragraph",
        Block::Quote(_) => "quote",
        Block::Heading { .. } => "heading",
        Block::List { .. } => "list",
        Block::Table { .. } => "table",
        Block::Code { .. } => "code",
        Block::Math { .. } => "math",
        Block::Figure { .. } => "figure",
        Block::Correction { .. } => "correction",
        Block::Omitted { .. } => "omitted",
        Block::Unknown => "a type not known",
    }
}

#[test]
fn every_block_type_in_the_schema_is_read_as_itself() {
    let article: Article = read(article());
    let read: Vec<&str> = article.body.iter().map(type_of).collect();
    assert_eq!(
        read,
        [
            "heading",
            "paragraph",
            "paragraph",
            "paragraph",
            "quote",
            "list",
            "table",
            "math",
            "code",
            "figure",
            "omitted",
            "correction"
        ]
    );
    let mut listed = BTreeSet::new();
    for block in contract("schema/article.json")["$defs"]["block"]["oneOf"].as_array().expect("the block types") {
        let named = &block["properties"]["type"];
        let values =
            named.get("enum").and_then(Value::as_array).cloned().unwrap_or_else(|| vec![named["const"].clone()]);
        listed.extend(values.iter().map(|value| value.as_str().expect("a type name").to_owned()));
    }
    assert_eq!(listed, read.iter().map(|name| (*name).to_owned()).collect::<BTreeSet<_>>());
}

#[test]
fn the_prepared_article_keeps_its_marks_notes_and_terms() {
    let article: Article = read(article());
    let Block::Paragraph(prose) = &article.body[1] else { panic!("block 1 is not a paragraph") };
    assert!(prose.marks.contains(&Mark::Em { span: (66, 75) }));
    assert!(
        prose.marks.contains(&Mark::Link { span: (4, 13), href: WebAddress::parse("https://example.org/committee") })
    );
    let Block::Paragraph(prose) = &article.body[3] else { panic!("block 3 is not a paragraph") };
    assert_eq!(prose.marks, [Mark::Omitted { span: (13, 14), what: Some(OmittedInline::Math) }]);
    let Block::List { items, .. } = &article.body[5] else { panic!("block 5 is not a list") };
    assert_eq!(items.iter().map(|item| item.level).collect::<Vec<_>>(), [0, 1, 0]);

    let ai = article.ai.expect("the model's text");
    assert_eq!((ai.context.len(), ai.notes.len(), article.deeper.len()), (2, 2, 2));
    assert_eq!(ai.terms.len(), 3);
    for term in &ai.terms {
        assert!(ai.notes.iter().any(|note| note.key == term.key), "{:?} has no note", term.key);
        let Block::Paragraph(prose) = &article.body[term.block] else { panic!("a term outside a paragraph") };
        let range = span::byte_range(&prose.text, term.span).expect("a term's span is usable");
        assert!(!prose.text[range].trim().is_empty());
    }
}

#[test]
fn the_shelf_and_the_library_vectors_keep_what_they_carry() {
    let shelf: Shelf = read(shelf());
    let rows = shelf.selection.expect("a selection").rows;
    assert_eq!(rows.iter().map(|row| row.position).collect::<Vec<_>>(), [0, 1, 2, 3, 4]);
    assert_eq!(rows[0].article_id.as_str(), "a_fixture0000");
    assert_eq!(rows[0].headline_rewritten.as_deref(), Some("Fixture rewritten headline 0"));
    assert_eq!(shelf.status.calls.by_role, ByRole { primary: 5, fallback: 0 });

    let found: Library = read(result("library: search matching article text after non-BMP characters"));
    let matched = found.rows[0].found.as_ref().expect("a match");
    assert_eq!(matched.field, MatchField::Text);
    let range = span::byte_range(&matched.text, matched.spans[0]).expect("a match's span is usable");
    assert_eq!(&matched.text[range], "third quarter");
}

// The schemas' coded values.

fn mark_type(value: &Value) -> bool {
    matches!(serde_json::from_value::<Mark>(json!({"type": value, "span": [0, 1]})), Ok(mark) if mark != Mark::Unknown)
}

fn prose_type(value: &Value) -> bool {
    matches!(serde_json::from_value::<Block>(json!({"type": value, "text": "x"})), Ok(block) if block != Block::Unknown)
}

fn error_code(value: &Value) -> bool {
    let text = json!({"v": 1, "id": 1, "ok": false, "error": {"code": value, "message": "x"}}).to_string();
    envelope::response::<Value>("shelf.get", 1, &text).is_err_and(|failure| *value == wire(failure.code))
}

const CHIPS: [Chip; 9] = [
    Chip::MoreTopic,
    Chip::MoreSubject,
    Chip::MoreSource,
    Chip::MoreDifficulty,
    Chip::LessTopic,
    Chip::LessSubject,
    Chip::LessSource,
    Chip::TooBasic,
    Chip::TooAdvanced,
];

/// The scopes a Less chip names without saying which way: every one but difficulty.
fn less_with_no_detail(value: &Value) -> bool {
    CHIPS.iter().any(|chip| {
        let (direction, scope, detail) = chip.coded();
        direction == Direction::Less && detail.is_none() && json!(scope) == *value
    })
}

fn interval_hours(value: &Value) -> bool {
    reads::<Updates>(
        &json!({"interval_hours": value, "articles": 5, "catch_up": true, "swap": "away", "paused": false}),
    )
}

/// Every place a schema lists the values of a field, and what reads one here.
const CODED: &[(&str, Known)] = &[
    ("article.json#/properties/deeper/items/properties/label", reads::<DeeperLabel>),
    ("article.json#/$defs/marks/items/properties/type", mark_type),
    ("article.json#/$defs/marks/items/properties/what", reads::<OmittedInline>),
    ("article.json#/$defs/block/oneOf/0/properties/type", prose_type),
    ("article.json#/$defs/block/oneOf/5/properties/notation", reads::<Notation>),
    ("article.json#/$defs/block/oneOf/6/properties/media", reads::<Media>),
    ("article.json#/$defs/block/oneOf/8/properties/what", reads::<OmittedBlock>),
    ("article.json#/$defs/ai/properties/summary_basis", reads::<Basis>),
    ("common.json#/$defs/access", reads::<Access>),
    ("common.json#/$defs/prepared", reads::<Prepared>),
    ("common.json#/$defs/kind", reads::<Kind>),
    ("common.json#/$defs/why/properties/code", reads::<WhyCode>),
    ("common.json#/$defs/source_type", reads::<SourceType>),
    ("envelope.json#/$defs/error/properties/code", error_code),
    ("library.json#/properties/view", reads::<View>),
    ("methods.json#/$defs/detail", reads::<Difficulty>),
    ("methods.json#/$defs/scope", reads::<Scope>),
    ("methods.json#/$defs/weight_of_note", reads::<Direction>),
    ("methods.json#/params/feedback.add/oneOf/1/properties/scope", less_with_no_detail),
    ("methods.json#/params/library.list/properties/view", reads::<View>),
    ("library.json#/properties/rows/items/properties/headline_is", reads::<HeadlineIs>),
    ("library.json#/properties/rows/items/properties/match/anyOf/1/properties/field", reads::<MatchField>),
    ("settings.json#/properties/interests/properties/topics/additionalProperties", reads::<Weight>),
    ("settings.json#/properties/interests/properties/neighbouring", reads::<Neighbouring>),
    ("settings.json#/properties/interests/properties/primers", reads::<Primers>),
    ("settings.json#/properties/level/properties/areas/additionalProperties", reads::<Familiarity>),
    ("settings.json#/properties/level/properties/math/items", reads::<MathSkill>),
    ("settings.json#/properties/level/properties/notes", reads::<Notes>),
    ("settings.json#/properties/updates/properties/interval_hours", interval_hours),
    ("settings.json#/properties/updates/properties/swap", reads::<Swap>),
    ("settings.json#/properties/general/properties/shelf_edge", reads::<Edge>),
    ("settings.json#/properties/reader/properties/appearance", reads::<Appearance>),
    ("shelf.json#/properties/different/properties/hint", reads::<Hint>),
    ("shelf.json#/$defs/status/properties/state", reads::<State>),
    ("shelf.json#/$defs/status/properties/summaries", reads::<Summaries>),
    ("shelf.json#/$defs/model/properties/role", reads::<Role>),
    ("shelf.json#/$defs/model/properties/state", reads::<ModelState>),
    ("shelf.json#/$defs/selection/properties/origin", reads::<Origin>),
];

fn listed_values(node: &Value, place: String, found: &mut Vec<(String, Vec<Value>)>) {
    match node {
        Value::Object(members) => {
            if let Some(Value::Array(values)) = members.get("enum") {
                found.push((place.clone(), values.clone()));
            }
            for (key, member) in members {
                listed_values(member, format!("{place}/{key}"), found);
            }
        }
        Value::Array(items) => {
            for (index, item) in items.iter().enumerate() {
                listed_values(item, format!("{place}/{index}"), found);
            }
        }
        _ => {}
    }
}

#[test]
fn every_value_a_schema_lists_is_known_and_no_other_is() {
    let mut found = Vec::new();
    for file in names("schema") {
        listed_values(&contract(&format!("schema/{file}.json")), format!("{file}.json#"), &mut found);
    }
    let listed: BTreeSet<&str> = found.iter().map(|(place, _)| place.as_str()).collect();
    let tested: BTreeSet<&str> = CODED.iter().map(|(place, _)| *place).collect();
    assert_eq!(listed, tested, "the places the schemas list values, and the places this test knows");

    for (place, values) in &found {
        let known = CODED.iter().find(|(tested, _)| tested == place).expect("checked above").1;
        for value in values {
            assert!(known(value), "{place}: {value} is not known");
        }
        let others: Vec<Value> = match values[0].as_str() {
            Some(first) => {
                vec![json!("zz_unlisted"), json!(""), json!(first.to_uppercase()), json!(format!("{first} "))]
            }
            None => (0..=20).map(|number| json!(number)).filter(|number| !values.contains(number)).collect(),
        };
        for other in others {
            assert!(!known(&other), "{place}: {other} was taken for a listed value");
        }
    }
}

// What the vectors call invalid.

fn both_result_and_error(value: &Value) -> bool {
    envelope::response::<Value>("shelf.get", 1, &value.to_string()).is_ok()
}

fn event_naming_the_shelf(value: &Value) -> bool {
    let changed = Changed::read(&value.to_string());
    changed.shelf && !changed.status && !changed.settings && !changed.library
}

/// This client sends only whole numbers it counted itself, so an answer under
/// any other id is not the answer to a request of its own.
fn answered_under_that_id(value: &Value) -> bool {
    let text = json!({"v": 1, "id": value, "ok": true, "rev": 3, "result": {}}).to_string();
    (1..=3).any(|id| envelope::response::<Value>("shelf.get", id, &text).is_ok())
}

fn never(_: &Value) -> bool {
    unreachable!("a client reads no request")
}

#[derive(Debug, Clone, Copy, PartialEq)]
enum Does {
    /// The client will not read it.
    Refuses,
    /// The client reads it. The schema keeps the service from sending it;
    /// reading it here costs nothing the user would see.
    Reads,
    /// A document a client writes and never reads.
    NeverSees,
}

/// What this client does with each value the vectors call invalid. A case
/// that is not listed here fails the test, so a new one has to be decided.
const INVALID: &[(&str, Does, Known)] = &[
    ("request with another contract version", Does::NeverSees, never),
    ("response with both result and error", Does::Refuses, both_result_and_error),
    // A field this client does not know, which the contract has it ignore.
    ("model named inside a row", Does::Reads, reads::<Row>),
    ("display wording where a source type code belongs", Does::Refuses, reads::<Source>),
    // The identifier is shown as it came and decides nothing here.
    ("display wording where the reported model identifier belongs", Does::Reads, reads::<Ai>),
    ("three context points", Does::Refuses, reads::<Ai>),
    ("three go-deeper links", Does::Refuses, reads::<Article>),
    // The field it does not know is ignored, so the text never reaches a window.
    ("event carrying article text", Does::Reads, event_naming_the_shelf),
    ("hello answered for a version the client did not ask for", Does::Refuses, reads::<Hello>),
    ("hello without the profile", Does::Refuses, reads::<Hello>),
    ("primers value outside the design's three", Does::Refuses, reads::<Settings>),
    // A number the settings window bounds when it draws it.
    ("call limit above the designed range", Does::Reads, reads::<Settings>),
    ("an id that is a fraction", Does::Refuses, answered_under_that_id),
    ("an id that is true or false", Does::Refuses, answered_under_that_id),
    ("an id past what every client reads exactly", Does::Refuses, answered_under_that_id),
    ("an id of 65 characters", Does::Refuses, answered_under_that_id),
    ("an id that is an object", Does::Refuses, answered_under_that_id),
    ("a request with a key the contract does not name", Does::NeverSees, never),
    ("a parameter the method does not have", Does::NeverSees, never),
    ("a note that names no direction", Does::NeverSees, never),
    ("display wording where the detail's code belongs", Does::Refuses, reads::<Feedback>),
    // The name is null for a difficulty and is never left out.
    ("a note answered without the name it applies to", Does::Refuses, reads::<Feedback>),
    ("a Clear answer without both counts", Does::Refuses, reads::<Cleared>),
    ("a Clear answer with a count below zero", Does::Refuses, reads::<Cleared>),
    ("an export answer whose path is not absolute", Does::Refuses, reads::<Exported>),
    ("an export answer whose path holds a control character", Does::Refuses, reads::<Exported>),
    ("a reset answer that does not say whether an export was written", Does::Refuses, reads::<Reset>),
    ("a reset answer with an empty export", Does::Refuses, reads::<Reset>),
    // An extra field in an empty answer is ignored; its value reaches no window.
    ("a Try now answer with content", Does::Reads, reads::<Done>),
    ("a Check again answer without its list", Does::Refuses, reads::<ModelsCheck>),
    ("a Check again answer with one CLI", Does::Refuses, reads::<ModelsCheck>),
    ("a model with a state the contract does not name", Does::Refuses, reads::<Model>),
];

#[test]
fn every_invalid_case_in_the_vectors_is_decided() {
    let mut seen = BTreeSet::new();
    for file in names("vectors") {
        let vectors = contract(&format!("vectors/{file}.json"));
        for case in vectors["invalid"].as_array().into_iter().flatten() {
            let name = case["name"].as_str().expect("a name");
            let Some((_, does, reads)) = INVALID.iter().find(|(listed, _, _)| *listed == name) else {
                panic!("{file}: the invalid case {name:?} is not decided in this test");
            };
            match does {
                Does::Refuses => assert!(!reads(&case["value"]), "{name}: read"),
                Does::Reads => assert!(reads(&case["value"]), "{name}: refused"),
                Does::NeverSees => {
                    let schema = case["schema"].as_str().expect("a schema");
                    assert!(
                        schema == "envelope.json#/$defs/request" || schema.starts_with("methods.json#/params/"),
                        "{name}: {schema} is not a request or its params"
                    );
                }
            }
            seen.insert(name.to_owned());
        }
    }
    for (name, _, _) in INVALID {
        assert!(seen.contains(*name), "{name:?} is no longer in the vectors");
    }
}

// The cases the contract leaves to each client: `contract/README.md`, Changing the contract.

#[test]
fn a_field_this_client_does_not_know_is_ignored() {
    let plain = article();
    let mut more = plain.clone();
    more["zz_new"] = json!({"any": ["thing"]});
    more["source"]["zz_new"] = json!(1);
    more["state"]["zz_new"] = json!(0);
    more["why"]["zz_new"] = json!("x");
    more["ai"]["zz_new"] = json!(null);
    more["ai"]["notes"][0]["zz_new"] = json!("x");
    more["deeper"][0]["zz_new"] = json!("x");
    for block in more["body"].as_array_mut().expect("a body") {
        block["zz_new"] = json!("x");
    }
    more["body"][1]["marks"][0]["zz_new"] = json!(true);
    more["body"][5]["items"][0]["zz_new"] = json!(true);
    assert_eq!(read::<Article>(more), read::<Article>(plain));

    let plain = shelf();
    let mut more = plain.clone();
    more["zz_new"] = json!(1);
    more["status"]["zz_new"] = json!(1);
    more["status"]["calls"]["zz_new"] = json!(1);
    more["status"]["models"][0]["zz_new"] = json!(1);
    more["different"]["zz_new"] = json!(1);
    more["selection"]["zz_new"] = json!(1);
    more["selection"]["rows"][0]["zz_new"] = json!(1);
    assert_eq!(read::<Shelf>(more), read::<Shelf>(plain));

    let plain = settings();
    let mut more = plain.clone();
    more["zz_new"] = json!({"any": "thing"});
    for group in ["interests", "level", "updates", "general", "advanced", "reader"] {
        more[group]["zz_new"] = json!(1);
    }
    assert_eq!(read::<Settings>(more), read::<Settings>(plain));

    let plain = result("library: search matching article text after non-BMP characters");
    let mut more = plain.clone();
    more["zz_new"] = json!(1);
    more["rows"][0]["zz_new"] = json!(1);
    more["rows"][0]["match"]["zz_new"] = json!(1);
    assert_eq!(read::<Library>(more), read::<Library>(plain));
}

#[test]
fn a_block_of_a_type_this_client_does_not_know_is_kept_as_one_to_draw_as_omitted() {
    let mut value = article();
    value["body"][2] = json!({"type": "zz_new", "text": 7, "rows": "anything", "marks": {"not": "marks"}});
    let read: Article = read(value);
    assert_eq!(read.body.len(), 12);
    assert_eq!(read.body[2], Block::Unknown);
    assert_eq!(type_of(&read.body[1]), "paragraph");
    assert_eq!(type_of(&read.body[3]), "paragraph");

    let mut value = article();
    value["body"][2].as_object_mut().expect("a block").remove("type");
    assert!(!reads::<Article>(&value), "a block that names no type was read");
}

#[test]
fn a_mark_of_a_type_this_client_does_not_know_is_dropped_and_the_text_kept() {
    let mut value = article();
    let text = value["body"][1]["text"].clone();
    value["body"][1]["marks"][0] = json!({"type": "zz_new", "span": "not a span", "href": 5});
    let read: Article = read(value);
    let Block::Paragraph(prose) = &read.body[1] else { panic!("block 1 is not a paragraph") };
    assert_eq!(prose.text, text);
    assert_eq!(prose.marks[0], Mark::Unknown);
    assert_eq!(prose.marks[0].span(), None);
    assert_eq!(prose.marks[1].span(), Some((4, 13)));
}

/// Puts `wrong` at `pointer` in a document from the vectors, and expects the document to be refused.
fn refuses<T: DeserializeOwned>(document: &Value, pointer: &str, wrong: Value) {
    assert!(reads::<T>(document), "the vector itself was refused");
    let mut changed = document.clone();
    *changed.pointer_mut(pointer).unwrap_or_else(|| panic!("{pointer} is not in the vector")) = wrong.clone();
    assert!(!reads::<T>(&changed), "{pointer} = {wrong} was read");
}

#[test]
fn any_other_value_this_client_does_not_know_refuses_the_whole_document() {
    let new = || json!("zz_new");
    let document = article();
    for pointer in [
        "/kind",
        "/access",
        "/prepared",
        "/why/code",
        "/source/type",
        "/ai/summary_basis",
        "/deeper/0/label",
        "/body/7/notation",
        "/body/9/media",
        "/body/10/what",
        "/body/3/marks/0/what",
    ] {
        refuses::<Article>(&document, pointer, new());
    }
    let document = shelf();
    for pointer in [
        "/status/state",
        "/status/summaries",
        "/status/models/0/role",
        "/status/models/0/state",
        "/different/hint",
        "/selection/origin",
        "/selection/rows/0/kind",
        "/selection/rows/4/access",
        "/selection/rows/0/prepared",
        "/selection/rows/0/why/code",
        "/selection/rows/0/source/type",
    ] {
        refuses::<Shelf>(&document, pointer, new());
    }
    let document = settings();
    for pointer in [
        "/interests/topics/Finance and markets",
        "/interests/neighbouring",
        "/interests/primers",
        "/level/areas/Economics and finance",
        "/level/math/0",
        "/level/notes",
        "/updates/swap",
        "/general/shelf_edge",
        "/reader/appearance",
    ] {
        refuses::<Settings>(&document, pointer, new());
    }
    refuses::<Settings>(&document, "/updates/interval_hours", json!(5));
    let document = result("library: search matching article text after non-BMP characters");
    for pointer in
        ["/view", "/rows/0/kind", "/rows/0/access", "/rows/0/prepared", "/rows/0/headline_is", "/rows/0/match/field"]
    {
        refuses::<Library>(&document, pointer, new());
    }

    // Through the envelope, the refusal is an answer this client will not read.
    let mut changed = shelf();
    changed["status"]["state"] = new();
    let text = json!({"v": 1, "id": 4, "ok": true, "rev": 1, "result": changed}).to_string();
    let failure = envelope::response::<Shelf>("shelf.get", 4, &text).expect_err("a state this client does not know");
    assert_eq!(failure.code, Code::Unreadable);
}

#[test]
fn a_document_with_more_than_the_design_has_room_for_is_refused() {
    let document = shelf();
    let row = document["selection"]["rows"][0].clone();
    let rows = |count: usize| {
        let mut rows = Vec::new();
        for position in 0..count {
            let mut row = row.clone();
            row["position"] = json!(position);
            rows.push(row);
        }
        Value::Array(rows)
    };
    assert_eq!(
        read::<Shelf>({
            let mut eight = document.clone();
            eight["selection"]["rows"] = rows(8);
            eight
        })
        .selection
        .expect("a selection")
        .rows
        .len(),
        8
    );
    refuses::<Shelf>(&document, "/selection/rows", rows(9));
    refuses::<Shelf>(&document, "/selection/rows", rows(0));
    refuses::<Shelf>(&document, "/selection/rows/0/position", json!(8));
    // Two rows in one place, and rows out of the order they are shown in.
    refuses::<Shelf>(&document, "/selection/rows/1/position", json!(0));
    refuses::<Shelf>(&document, "/selection/rows/1/position", json!(3));
    let mut skipped = document.clone();
    skipped["selection"]["rows"][4]["position"] = json!(7);
    assert_eq!(read::<Shelf>(skipped).selection.expect("a selection").rows[4].position, 7);
    let model = document["status"]["models"][0].clone();
    refuses::<Shelf>(&document, "/status/models", json!([model]));
    refuses::<Shelf>(&document, "/status/models", json!([model, model, model]));

    let document = article();
    let other = json!({"source": "Other Source", "headline": "h", "url": "https://example.org/other", "access": "full", "article_id": null});
    let mut three = document.clone();
    three["alternatives"] = json!([other, other, other]);
    assert_eq!(read::<Article>(three).alternatives.len(), 3);
    refuses::<Article>(&document, "/alternatives", json!([other, other, other, other]));
    let deeper = document["deeper"][0].clone();
    refuses::<Article>(&document, "/deeper", json!([deeper, deeper, deeper]));
    refuses::<Article>(&document, "/ai/context", json!(["a", "b", "c"]));

    let document = result("library: kept list");
    let row = document["rows"][0].clone();
    let mut page = document.clone();
    page["rows"] = Value::Array(vec![row.clone(); 100]);
    assert_eq!(read::<Library>(page).rows.len(), 100);
    refuses::<Library>(&document, "/rows", Value::Array(vec![row; 101]));
}

/// Takes the key at `pointer` out of a document from the vectors, and expects the document to be refused.
fn refuses_without<T: DeserializeOwned>(document: &Value, pointer: &str) {
    assert!(reads::<T>(document), "the vector itself was refused");
    let (parent, key) = pointer.rsplit_once('/').expect("a pointer");
    let mut changed = document.clone();
    let holder = changed.pointer_mut(parent).unwrap_or_else(|| panic!("{parent} is not in the vector"));
    let taken = holder.as_object_mut().expect("an object").remove(key);
    assert!(taken.is_some(), "{pointer} is not in the vector");
    assert!(!reads::<T>(&changed), "the document was read without {pointer}");
}

#[test]
fn a_key_the_contract_always_writes_is_not_read_as_null_when_it_is_missing() {
    let document = shelf();
    for pointer in [
        "/selection",
        "/pending",
        "/first_launch",
        "/status/updated_at",
        "/status/checked_at",
        "/status/next_update_at",
        "/status/failed_update_at",
        "/status/preparing",
        "/status/calls/recent_per_update",
        "/status/models/0/checked_at",
        "/selection/committed_at",
        "/selection/rows/0/neighbour_of",
        "/selection/rows/0/published_at",
        "/selection/rows/0/headline_rewritten",
        "/selection/rows/0/summary",
        "/selection/rows/0/opening_lines",
        "/selection/rows/0/state/kept_at",
        // And one that is never null, which serde refuses by itself.
        "/selection/rows/0/state/seen",
    ] {
        refuses_without::<Shelf>(&document, pointer);
    }
    let document = article();
    for pointer in
        ["/neighbour_of", "/published_at", "/opening_lines", "/ai", "/state/kept_at", "/body/9/caption", "/body/9/alt"]
    {
        refuses_without::<Article>(&document, pointer);
    }
    let mut other = document.clone();
    other["alternatives"] = json!([{"source": "Other Source", "headline": "h", "url": "https://example.org/other", "access": "full", "article_id": null}]);
    refuses_without::<Article>(&other, "/alternatives/0/article_id");
    let document = result("library: search matching article text after non-BMP characters");
    for pointer in ["/query", "/next_cursor", "/rows/0/published_at", "/rows/0/match"] {
        refuses_without::<Library>(&document, pointer);
    }
    let document = result("feedback: More on the topic");
    for pointer in ["/detail", "/name"] {
        refuses_without::<Feedback>(&document, pointer);
    }

    // What the contract lets a document leave out is read without it.
    let mut document = article();
    for pointer in ["/body/1/marks", "/body/6/caption", "/body/8/dated"] {
        let (parent, key) = pointer.rsplit_once('/').expect("a pointer");
        document.pointer_mut(parent).and_then(Value::as_object_mut).expect("a block").remove(key);
    }
    assert!(reads::<Article>(&document));
}

#[test]
fn an_id_a_time_a_key_or_an_address_that_is_not_one_is_refused() {
    let document = article();
    for (pointer, wrong) in [
        ("/id", json!("A_fixture0000")),
        ("/id", json!("a_fix")),
        ("/id", json!("../a_fixture0000")),
        ("/deeper/0/article_id", json!("a fixture0001")),
        ("/fetched_at", json!("2026-11-15 14:10:00Z")),
        ("/fetched_at", json!("2026-11-15T14:10:00+00:00")),
        ("/published_at", json!("yesterday")),
        ("/state/kept_at", json!("2026-11-15")),
        ("/ai/notes/0/key", json!("Basis Point")),
        ("/ai/terms/0/key", json!("")),
        ("/url", json!("ftp://example.org/fixture-0")),
        ("/url", json!("javascript:alert(1)")),
        ("/url", json!("/fixture-0")),
    ] {
        refuses::<Article>(&document, pointer, wrong);
    }
    refuses::<Shelf>(&shelf(), "/status/calls/day", json!("15 November"));
    refuses::<Shelf>(&shelf(), "/selection/id", json!("selection-1"));
}

#[test]
fn a_link_with_no_web_address_is_read_as_one_with_none() {
    for href in [
        json!("javascript:alert(1)"),
        json!("file:///etc/passwd"),
        json!("mailto:a@example.org"),
        json!("//example.org"),
        Value::Null,
    ] {
        let mut value = article();
        value["body"][1]["marks"][1]["href"] = href.clone();
        let read: Article = read(value);
        let Block::Paragraph(prose) = &read.body[1] else { panic!("block 1 is not a paragraph") };
        assert_eq!(prose.marks[1], Mark::Link { span: (4, 13), href: None }, "{href}");
    }
    let mut value = article();
    value["body"][1]["marks"][1].as_object_mut().expect("a mark").remove("href");
    let read: Article = read(value);
    let Block::Paragraph(prose) = &read.body[1] else { panic!("block 1 is not a paragraph") };
    assert_eq!(prose.marks[1], Mark::Link { span: (4, 13), href: None });
}

// Settings.

#[test]
fn topics_and_areas_keep_the_order_they_are_written_in() {
    let rest = settings();
    let text = format!(
        r#"{{"v": 1, "id": 7, "ok": true, "rev": 3, "result": {{
            "interests": {{"topics": {{"Zoology": "more", "Economics": "normal", "AI": "less"}},
                           "neighbouring": "some", "primers": "often", "show_why": true}},
            "level": {{"areas": {{"Zoology": "new", "AI": "confident", "Economics": "comfortable"}},
                       "math": ["algebra", "linear_algebra"], "stretch": true, "notes": "key_terms"}},
            "updates": {}, "general": {}, "advanced": {}, "reader": {}}}}}"#,
        rest["updates"], rest["general"], rest["advanced"], rest["reader"]
    );
    let read = envelope::response::<Settings>("settings.get", 7, &text).expect("settings").result;
    let name = |name: &str| name.to_owned();
    assert_eq!(
        read.interests.topics.0,
        [(name("Zoology"), Weight::More), (name("Economics"), Weight::Normal), (name("AI"), Weight::Less)]
    );
    assert_eq!(
        read.level.areas.0,
        [
            (name("Zoology"), Familiarity::New),
            (name("AI"), Familiarity::Confident),
            (name("Economics"), Familiarity::Comfortable)
        ]
    );
    assert_eq!(read.level.math, [MathSkill::Algebra, MathSkill::LinearAlgebra]);
}

#[test]
fn changes_are_written_as_the_partial_document_the_vectors_send() {
    let sent = |name: &str| {
        let found = exchanges().into_iter().find(|exchange| exchange.name == name);
        found.unwrap_or_else(|| panic!("no vector is named {name:?}")).request["params"]["changes"].clone()
    };
    assert_eq!(Change::document(&[Change::ShelfEdge(Edge::Left)]), sent("settings: one valid change"));
    assert_eq!(
        Change::document(&[Change::Articles(9), Change::ShelfEdge(Edge::Right)]),
        sent("settings: an invalid change applies nothing")
    );
    assert_eq!(Change::document(&[]), json!({}));
    assert_eq!(Change::document(&[Change::Paused(true), Change::Paused(false)]), json!({"updates": {"paused": false}}));

    let every = [
        Change::Topic("Economics".to_owned(), Weight::More),
        Change::Topic("Tide tables".to_owned(), Weight::Normal),
        Change::Neighbouring(Neighbouring::Off),
        Change::Primers(Primers::Sometimes),
        Change::ShowWhy(false),
        Change::Area("AI and technology".to_owned(), Familiarity::Confident),
        Change::Math(vec![MathSkill::Calculus, MathSkill::LinearAlgebra]),
        Change::Stretch(false),
        Change::Notes(Notes::Detailed),
        Change::IntervalHours(6),
        Change::Articles(3),
        Change::CatchUp(false),
        Change::Swap(Swap::Ask),
        Change::Paused(true),
        Change::ShelfEdge(Edge::Left),
        Change::StartAtLogin(true),
        Change::Shortcut("<Super><Shift>s".to_owned()),
        Change::CallLimit(12),
        Change::FullTextRetrieval(false),
        Change::PreferFree(false),
        Change::Appearance(Appearance::Paper),
        Change::TextScale(1.25),
        Change::NotesShown(false),
    ];
    let document = Change::document(&every);
    assert_eq!(
        document,
        json!({
            "interests": {"topics": {"Economics": "more", "Tide tables": "normal"}, "neighbouring": "off",
                          "primers": "sometimes", "show_why": false},
            "level": {"areas": {"AI and technology": "confident"}, "math": ["calculus", "linear_algebra"],
                      "stretch": false, "notes": "detailed"},
            "updates": {"interval_hours": 6, "articles": 3, "catch_up": false, "swap": "ask", "paused": true},
            "general": {"shelf_edge": "left", "start_at_login": true, "shortcut": "<Super><Shift>s"},
            "advanced": {"call_limit": 12, "full_text_retrieval": false, "prefer_free": false},
            "reader": {"appearance": "paper", "text_scale": 1.25, "notes_shown": false},
        })
    );

    // Every setting the schema has can be changed, and nothing else is written.
    let schema = contract("schema/settings.json");
    for (group, members) in schema["properties"].as_object().expect("the groups") {
        for name in members["properties"].as_object().expect("the settings").keys() {
            assert!(document[group].get(name).is_some(), "no change writes {group}.{name}");
        }
        assert_eq!(
            document[group].as_object().expect("a group").len(),
            members["properties"].as_object().expect("the settings").len(),
            "{group}"
        );
    }
    assert_eq!(
        document.as_object().expect("a document").len(),
        schema["properties"].as_object().expect("the groups").len()
    );
}

// The envelope.

#[test]
fn a_request_is_the_contracts_envelope_and_is_not_sent_over_its_bound() {
    let text = envelope::request(7, "article.get", json!({"id": "a_fixture0000"})).expect("a small request");
    assert_eq!(
        serde_json::from_str::<Value>(&text).expect("JSON"),
        json!({"v": 1, "id": 7, "method": "article.get", "params": {"id": "a_fixture0000"}})
    );
    assert!(!text.contains('\n'));

    let most = "x".repeat(
        envelope::REQUEST_LIMIT - envelope::request(1, "library.list", json!({"query": ""})).expect("a request").len(),
    );
    assert_eq!(
        envelope::request(1, "library.list", json!({"query": most})).map(|text| text.len()),
        Ok(envelope::REQUEST_LIMIT)
    );
    let failure =
        envelope::request(1, "library.list", json!({"query": format!("{most}x")})).expect_err("one byte over");
    assert_eq!(failure.code, Code::TooLarge);
}

#[test]
fn a_response_over_the_bound_of_its_method_is_refused_before_it_is_parsed() {
    // The contract's numbers, written out: a bound that drifts from them is a defect on one side.
    assert_eq!(envelope::REQUEST_LIMIT, 65_536);
    let padded = |bytes: usize| {
        let empty = json!({"v": 1, "id": 1, "ok": true, "rev": 1, "result": {"pad": ""}}).to_string();
        let text = json!({"v": 1, "id": 1, "ok": true, "rev": 1, "result": {"pad": "x".repeat(bytes - empty.len())}})
            .to_string();
        assert_eq!(text.len(), bytes);
        text
    };
    let small = ["shelf.get", "shelf.commit", "shelf.different", "selection.get"];
    let other = [
        "article.get",
        "article.set",
        "article.reading",
        "shelf.mark_seen",
        "feedback.add",
        "feedback.undo",
        "library.list",
        "settings.get",
        "settings.set",
        "service.hello",
        "data.clear",
        "data.export",
        "data.reset",
        "dev.sweep",
    ];
    for (methods, limit) in [(&small[..], 131_072), (&other[..], 2_000_000)] {
        for method in methods {
            assert_eq!(envelope::response_limit(method), limit, "{method}");
            // An answer of exactly the bound is read.
            assert!(envelope::response::<Value>(method, 1, &padded(limit)).is_ok(), "{method}");
            let failure = envelope::response::<Value>(method, 1, &padded(limit + 1)).expect_err("one byte over");
            assert_eq!(failure.code, Code::Unreadable, "{method}");
            assert!(failure.message.contains(&format!("over the bound of {limit}")), "{method}: {}", failure.message);
            // It is refused by its size alone, before anything in it is read.
            let failure = envelope::response::<Value>(method, 1, &"x".repeat(limit + 1)).expect_err("one byte over");
            assert!(failure.message.contains(&format!("over the bound of {limit}")), "{method}: {}", failure.message);
            let failure = envelope::response::<Value>(method, 1, &"x".repeat(limit)).expect_err("not JSON");
            assert!(failure.message.contains("not a response"), "{method}: {}", failure.message);
        }
    }
    // The bound counts bytes, not characters: 43,691 three-byte characters are 131,073 bytes.
    let wide = "\u{4e00}".repeat(43_691);
    assert_eq!((wide.chars().count(), wide.len()), (43_691, 131_073));
    let failure = envelope::response::<Value>("shelf.get", 1, &wide).expect_err("over in bytes");
    assert!(failure.message.contains("a response of 131073 bytes"), "{}", failure.message);
}

#[test]
fn a_response_that_is_not_the_answer_to_the_request_is_refused() {
    let ok = json!({"v": 1, "id": 5, "ok": true, "rev": 12, "result": {"a": 1}});
    let reply = envelope::response::<Value>("article.get", 5, &ok.to_string()).expect("the answer");
    assert_eq!((reply.rev, reply.result), (12, json!({"a": 1})));

    let wrong = |change: fn(&mut Value)| {
        let mut response = ok.clone();
        change(&mut response);
        envelope::response::<Value>("article.get", 5, &response.to_string()).expect_err("not the answer").code
    };
    assert_eq!(wrong(|response| response["id"] = json!(4)), Code::Unreadable);
    assert_eq!(wrong(|response| response["id"] = json!("5")), Code::Unreadable);
    assert_eq!(wrong(|response| response["id"] = json!(null)), Code::Unreadable);
    assert_eq!(wrong(|response| response["v"] = json!(2)), Code::Unreadable);
    assert_eq!(wrong(|response| response["v"] = json!("1")), Code::Unreadable);
    assert_eq!(wrong(|response| response["ok"] = json!(false)), Code::Unreadable);
    assert_eq!(wrong(|response| response["ok"] = json!("true")), Code::Unreadable);
    assert_eq!(wrong(|response| response["result"] = json!(null)), Code::Unreadable);
    assert_eq!(wrong(|response| response["rev"] = json!(-1)), Code::Unreadable);
    assert_eq!(wrong(|response| response["rev"] = json!(null)), Code::Unreadable);
    assert_eq!(wrong(|response| response["error"] = json!({"code": "internal", "message": "x"})), Code::Unreadable);
    assert_eq!(wrong(|response| *response = json!([1, 2])), Code::Unreadable);
    assert_eq!(wrong(|response| *response = json!({"v": 1, "id": 5, "ok": false})), Code::Unreadable);
    assert_eq!(
        wrong(|response| *response = json!({"v": 1, "id": 5, "ok": false, "error": {"code": 7, "message": "x"}})),
        Code::Unreadable
    );
    for text in ["", "not JSON", "{\"v\": 1, \"id\": 5, \"ok\": true, \"rev\": 12, \"result\": {}"] {
        assert_eq!(
            envelope::response::<Value>("article.get", 5, text).expect_err("not a response").code,
            Code::Unreadable
        );
    }
}

#[test]
fn an_error_keeps_its_code_and_detail_and_a_code_this_client_does_not_know_is_internal() {
    let error = |code: &str| {
        let text = json!({"v": 1, "id": 2, "ok": false,
            "error": {"code": code, "message": "For the log.", "detail": {"invalid": ["updates.articles", "general.shortcut"]}}});
        envelope::response::<Settings>("settings.set", 2, &text.to_string()).expect_err("an error")
    };
    let failure = error("invalid_params");
    assert_eq!(failure.code, Code::InvalidParams);
    assert_eq!(failure.message, "For the log.");
    assert_eq!(failure.invalid_paths(), ["updates.articles", "general.shortcut"]);
    assert_eq!(error("zz_new_code").code, Code::Internal);
    assert_eq!(error("Not_Found").code, Code::Internal);
    assert_eq!(error("transport").code, Code::Internal);
    assert_eq!(error("unreadable").code, Code::Internal);
    assert!(Failure::new(Code::Busy, "x").invalid_paths().is_empty());
}

#[test]
fn an_event_says_what_moved_and_one_that_cannot_be_read_says_everything_did() {
    let events = contract("vectors/events.json");
    let read: Vec<Changed> =
        events["events"].as_array().expect("events").iter().map(|event| Changed::read(&event.to_string())).collect();
    assert!(read.len() >= 4, "only {} events were found", read.len());
    let id = |id: &str| Id::parse(id).expect("an id");
    // An event with every place taken may have left articles out, so it names one it does not list.
    for (event, read) in events["events"].as_array().expect("events").iter().zip(&read) {
        let topics = event["topics"].as_array().expect("topics");
        assert!(read.rev.is_some(), "{event}");
        assert_eq!(read.article(&id("a_unlisted")), topics.len() == envelope::TOPICS_LIMIT, "{event}");
    }
    assert_eq!(
        (read[0].rev, read[0].shelf, read[0].status, read[0].settings, read[0].library),
        (Some(58), true, true, false, false)
    );
    assert!(!read[0].article(&id("a_fixture0003")));
    assert_eq!(
        (read[1].rev, read[1].shelf, read[1].status, read[1].settings, read[1].library),
        (Some(59), true, false, false, true)
    );
    assert!(read[1].article(&id("a_fixture0003")) && !read[1].article(&id("a_fixture0000")));
    assert_eq!(
        (read[2].rev, read[2].shelf, read[2].status, read[2].settings, read[2].library),
        (Some(60), false, false, true, false)
    );
    assert_eq!(
        (read[3].rev, read[3].shelf, read[3].status, read[3].settings, read[3].library),
        (Some(61), true, false, true, false)
    );

    for text in [
        String::new(),
        "not JSON".to_owned(),
        json!([1]).to_string(),
        json!({"v": 2, "event": "changed", "rev": 61, "topics": ["settings"]}).to_string(),
        json!({"v": 1, "event": "renamed", "rev": 61, "topics": ["settings"]}).to_string(),
        json!({"v": 1, "event": "changed", "rev": 61, "topics": ["settings", "zz_new"]}).to_string(),
        json!({"v": 1, "event": "changed", "rev": 61, "topics": "settings"}).to_string(),
        json!({"v": 1, "event": "changed", "topics": ["settings"]}).to_string(),
    ] {
        let changed = Changed::read(&text);
        assert!(changed.shelf && changed.status && changed.settings && changed.library, "{text}");
        assert!(changed.article(&id("a_fixture0000")), "{text}");
    }
}

// The client, with a transport that answers from the vectors.

enum Answer {
    Result(Value),
    Error(String),
    Lost,
}

type Answers = dyn Fn(&str, &Value) -> Answer;
type Sent = Rc<RefCell<Vec<Value>>>;
type Ear = Rc<RefCell<Option<Box<dyn Fn(Heard)>>>>;

struct Script {
    sent: Sent,
    ear: Ear,
    answer: Box<Answers>,
}

impl Transport for Script {
    type Watch = ();

    async fn call(&self, request: String) -> Result<String, String> {
        let request: Value = serde_json::from_str(&request).expect("a request is JSON");
        self.sent.borrow_mut().push(request.clone());
        match (self.answer)(request["method"].as_str().expect("a method"), &request["params"]) {
            Answer::Result(result) => {
                Ok(json!({"v": 1, "id": request["id"], "ok": true, "rev": 9, "result": result}).to_string())
            }
            Answer::Error(code) => {
                Ok(json!({"v": 1, "id": request["id"], "ok": false, "error": {"code": code, "message": "Scripted."}})
                    .to_string())
            }
            Answer::Lost => Err("the script has no answer".to_owned()),
        }
    }

    fn watch(&self, heard: Box<dyn Fn(Heard)>) {
        self.ear.replace(Some(heard));
    }
}

fn scripted(profile: &str, answer: impl Fn(&str, &Value) -> Answer + 'static) -> (Client<Script>, Sent, Ear) {
    let (sent, ear) = (Sent::default(), Ear::default());
    (
        Client::new(Script { sent: sent.clone(), ear: ear.clone(), answer: Box::new(answer) }, "shelf", profile),
        sent,
        ear,
    )
}

/// Answers a request only when a vector has that very method and those very params.
fn from_vectors() -> impl Fn(&str, &Value) -> Answer {
    let all = exchanges();
    move |method, params| {
        let same = |exchange: &&Exchange| exchange.request["method"] == method && exchange.request["params"] == *params;
        match all.iter().find(same) {
            Some(exchange) if exchange.response["ok"] == json!(true) => {
                Answer::Result(exchange.response["result"].clone())
            }
            Some(exchange) => Answer::Error(exchange.response["error"]["code"].as_str().expect("a code").to_owned()),
            None => Answer::Lost,
        }
    }
}

fn hello(profile: &'static str) -> Answer {
    Answer::Result(json!({"contract": 1, "service": "0.0.0-test", "profile": profile}))
}

/// Runs a call whose transport answers at once.
fn now<F: Future>(call: F) -> F::Output {
    let mut call = pin!(call);
    match call.as_mut().poll(&mut Context::from_waker(Waker::noop())) {
        Poll::Ready(output) => output,
        Poll::Pending => panic!("a scripted call did not answer at once"),
    }
}

fn methods(sent: &Sent) -> Vec<String> {
    sent.borrow().iter().map(|request| request["method"].as_str().expect("a method").to_owned()).collect()
}

fn id(text: &str) -> Id {
    Id::parse(text).expect("an id")
}

#[test]
fn each_typed_call_sends_a_vectors_request_and_reads_its_response() {
    let (client, sent, _) = scripted("dev-a", from_vectors());

    assert_eq!(now(client.shelf()).expect("shelf.get").result, read::<Shelf>(shelf()));
    let committed = now(client.commit(&id("s_fixture0002"), false)).expect("shelf.commit").result;
    assert_eq!(committed, read::<Shelf>(result("shelf: the client commits it")));
    assert_eq!(now(client.different()).expect_err("shelf.different at the limit").code, Code::LimitReached);
    let selection = now(client.selection(&id("s_fixture0001"))).expect("selection.get").result;
    assert_eq!(selection.id, id("s_fixture0001"));
    assert_eq!(now(client.article(&id("a_fixture0000"))).expect("article.get").result, read::<Article>(article()));
    assert_eq!(
        now(client.article(&id("a_nosucharticle"))).expect_err("an article that is not there").code,
        Code::NotFound
    );
    assert!(now(client.hide(&id("a_fixture0000"), true)).expect("article.set").result.state.hidden);
    assert!(!now(client.hide(&id("a_fixture0000"), false)).expect("article.set").result.state.hidden);
    let kept = now(client.keep(&id("a_fixture0000"), true)).expect("article.set").result.state;
    assert_eq!((kept.kept, kept.kept_at.as_ref().map(Time::as_str)), (true, Some("2026-11-15T18:10:00Z")));
    assert_eq!(now(client.opened(&id("a_fixture0000"))).expect("article.reading").result, Done {});
    assert_eq!(now(client.reached_end(&id("a_fixture0000"))).expect("article.reading").result, Done {});
    assert_eq!(now(client.mark_seen(&id("s_fixture0001"))).expect("shelf.mark_seen").result, Done {});
    assert_eq!(
        now(client.mark_seen(&id("s_nosuchselection"))).expect_err("a selection that is not there").code,
        Code::NotFound
    );
    let shown = now(client.commit(&id("s_fixture0003"), true)).expect("shelf.commit, asked").result;
    assert_eq!(shown.selection.expect("a selection").id, id("s_fixture0003"));
    let noted = now(client.feedback(&id("a_fixture0000"), Chip::LessSource)).expect("feedback.add").result;
    assert_eq!((noted.feedback_id.as_str(), noted.name.as_deref()), ("f_fixture0003", Some("Fixture Source")));
    let noted = now(client.feedback(&id("a_fixture0000"), Chip::TooAdvanced)).expect("feedback.add").result;
    assert_eq!((noted.detail, noted.name), (Some(Difficulty::TooAdvanced), None));
    assert_eq!(
        now(client.feedback(&id("a_nosucharticle"), Chip::MoreTopic)).expect_err("an article that is not there").code,
        Code::NotFound
    );
    assert_eq!(now(client.undo(&id("f_fixture0001"))).expect("feedback.undo").result, Done {});
    let kept = now(client.library(View::Kept, None, 50, None)).expect("library.list").result;
    assert_eq!((kept.view, kept.rows.len()), (View::Kept, 1));
    let found = now(client.library(View::All, Some("third quarter"), 50, None)).expect("library.list").result;
    assert_eq!(found.query.as_deref(), Some("third quarter"));
    let first = now(client.library(View::All, None, 2, None)).expect("library.list, a page").result;
    assert_eq!((first.count, first.rows.len()), (5, 2));
    let after = now(client.library(View::All, None, 3, first.next_cursor.as_deref())).expect("the next page").result;
    assert_eq!((after.count, after.rows.len(), after.next_cursor), (5, 3, None));
    assert_eq!(
        now(client.library(View::All, None, 2, Some("page 2"))).expect_err("a cursor never given").code,
        Code::InvalidParams
    );
    assert_eq!(now(client.settings()).expect("settings.get").result, read::<Settings>(settings()));
    let moved = now(client.set(&[Change::ShelfEdge(Edge::Left)])).expect("settings.set").result;
    assert_eq!(moved.general.shelf_edge, Edge::Left);
    let refused = now(client.set(&[Change::Articles(9), Change::ShelfEdge(Edge::Right)])).expect_err("nine articles");
    assert_eq!(refused.code, Code::InvalidParams);
    assert_eq!(
        now(client.call::<Value>("shelf.explode", json!({}))).expect_err("no such method").code,
        Code::UnknownMethod
    );

    // Every request was one a vector has, in the contract's envelope, each under its own id.
    let sent = sent.borrow();
    assert_eq!(sent.len(), 28);
    assert_eq!(
        sent[0],
        json!({"v": 1, "id": 1, "method": "service.hello", "params": {"client": "shelf", "contract": 1}})
    );
    for (index, request) in sent.iter().enumerate() {
        assert_eq!((&request["v"], &request["id"]), (&json!(1), &json!(index + 1)));
        assert_eq!(request.as_object().expect("a request").len(), 4);
    }
}

#[test]
fn the_calls_no_vector_has_send_what_the_contract_names() {
    let (client, sent, _) = scripted("dev-a", |method, _| match method {
        "service.hello" => hello("dev-a"),
        _ => Answer::Error("not_found".to_owned()),
    });
    let _ = now(client.commit(&id("s_fixture0002"), true));
    let _ = now(client.keep(&id("a_fixture0003"), true));
    let _ = now(client.keep(&id("a_fixture0003"), false));
    let _ = now(client.library(View::All, None, 20, Some("c_next")));
    let sent = sent.borrow();
    assert_eq!(
        (&sent[1]["method"], &sent[1]["params"]),
        (&json!("shelf.commit"), &json!({"selection_id": "s_fixture0002", "asked": true}))
    );
    assert_eq!(
        (&sent[2]["method"], &sent[2]["params"]),
        (&json!("article.set"), &json!({"id": "a_fixture0003", "kept": true}))
    );
    assert_eq!(sent[3]["params"], json!({"id": "a_fixture0003", "kept": false}));
    assert_eq!(
        (&sent[4]["method"], &sent[4]["params"]),
        (&json!("library.list"), &json!({"view": "all", "limit": 20, "cursor": "c_next"}))
    );
}

#[test]
fn each_chip_sends_the_one_feedback_the_contract_allows_for_it() {
    let (client, sent, _) = scripted("dev-a", |method, params| match method {
        "service.hello" => hello("dev-a"),
        // The service answers with what it recorded and the name it is about.
        _ => Answer::Result(json!({
            "feedback_id": "f_fixture0001",
            "direction": params["direction"],
            "scope": params["scope"],
            "detail": params.get("detail").cloned().unwrap_or(Value::Null),
            "name": if params["scope"] == "difficulty" { Value::Null } else { json!("Gradient Notes") },
        })),
    });
    // `detail` goes with Less of a difficulty and with nothing else.
    let chips = [
        (Chip::MoreTopic, json!({"direction": "more", "scope": "topic"})),
        (Chip::MoreSubject, json!({"direction": "more", "scope": "subject"})),
        (Chip::MoreSource, json!({"direction": "more", "scope": "source"})),
        (Chip::MoreDifficulty, json!({"direction": "more", "scope": "difficulty"})),
        (Chip::LessTopic, json!({"direction": "less", "scope": "topic"})),
        (Chip::LessSubject, json!({"direction": "less", "scope": "subject"})),
        (Chip::LessSource, json!({"direction": "less", "scope": "source"})),
        (Chip::TooBasic, json!({"direction": "less", "scope": "difficulty", "detail": "too_basic"})),
        (Chip::TooAdvanced, json!({"direction": "less", "scope": "difficulty", "detail": "too_advanced"})),
    ];
    for (index, (chip, coded)) in chips.into_iter().enumerate() {
        let noted = now(client.feedback(&id("a_fixture0000"), chip)).expect("feedback.add").result;
        let mut params = coded;
        params["article_id"] = json!("a_fixture0000");
        let request = &sent.borrow()[index + 1];
        assert_eq!((&request["method"], &request["params"]), (&json!("feedback.add"), &params), "{chip:?}");
        // What comes back is the chip that was picked.
        assert_eq!((noted.direction, noted.scope, noted.detail), chip.coded(), "{chip:?}");
        assert_eq!(noted.name.is_none(), noted.scope == Scope::Difficulty, "{chip:?}");
        assert_eq!(noted.feedback_id, id("f_fixture0001"));
    }
}

#[test]
fn the_service_is_greeted_once_before_the_first_call() {
    let (client, sent, _) = scripted("dev-a", from_vectors());
    now(client.shelf()).expect("shelf.get");
    now(client.settings()).expect("settings.get");
    now(client.shelf()).expect("shelf.get");
    assert_eq!(methods(&sent), ["service.hello", "shelf.get", "settings.get", "shelf.get"]);
}

#[test]
fn nothing_is_asked_of_a_service_that_answers_for_another_profile_or_contract() {
    let (client, sent, _) = scripted("dev-b", from_vectors());
    let failure = now(client.shelf()).expect_err("the vectors answer for dev-a");
    assert_eq!(failure.code, Code::Unreadable);
    assert!(failure.message.contains("dev-a") && failure.message.contains("dev-b"), "{}", failure.message);
    assert_eq!(now(client.settings()).expect_err("still another profile").code, Code::Unreadable);
    assert_eq!(methods(&sent), ["service.hello", "service.hello"]);

    let (client, sent, _) = scripted("", |_, _| hello("dev-a"));
    assert_eq!(
        now(client.shelf()).expect_err("the installed product's client, a development service").code,
        Code::Unreadable
    );
    assert_eq!(methods(&sent), ["service.hello"]);

    let (client, sent, _) =
        scripted("dev-a", |_, _| Answer::Result(json!({"contract": 2, "service": "9.0.0", "profile": "dev-a"})));
    assert_eq!(now(client.shelf()).expect_err("a service on contract 2").code, Code::Unreadable);
    assert_eq!(methods(&sent), ["service.hello"]);

    let (client, sent, _) = scripted("dev-a", |_, _| Answer::Error("unsupported_version".to_owned()));
    assert_eq!(
        now(client.shelf()).expect_err("a service that does not speak version 1").code,
        Code::UnsupportedVersion
    );
    assert_eq!(methods(&sent), ["service.hello"]);
}

#[test]
fn the_service_is_greeted_again_after_it_did_not_answer() {
    let lost = Rc::new(RefCell::new(false));
    let answers = from_vectors();
    let (client, sent, _) = scripted("dev-a", {
        let lost = lost.clone();
        move |method, params| if *lost.borrow() { Answer::Lost } else { answers(method, params) }
    });
    now(client.shelf()).expect("shelf.get");
    lost.replace(true);
    assert_eq!(now(client.shelf()).expect_err("no answer").code, Code::Transport);
    assert_eq!(now(client.shelf()).expect_err("no answer to the greeting").code, Code::Transport);
    lost.replace(false);
    now(client.shelf()).expect("shelf.get");
    assert_eq!(
        methods(&sent),
        ["service.hello", "shelf.get", "shelf.get", "service.hello", "service.hello", "shelf.get"]
    );
}

#[test]
fn the_service_is_greeted_again_after_it_came_or_went() {
    let (client, sent, ear) = scripted("dev-a", from_vectors());
    let events = Rc::new(RefCell::new(Vec::new()));
    client.watch({
        let events = events.clone();
        move |event| events.borrow_mut().push(event)
    });
    let hear = |what: Heard| (ear.borrow().as_ref().expect("a watch"))(what);

    hear(Heard::Up);
    now(client.shelf()).expect("shelf.get");
    hear(Heard::Changed(json!({"v": 1, "event": "changed", "rev": 60, "topics": ["settings"]}).to_string()));
    now(client.settings()).expect("settings.get");
    hear(Heard::Down);
    hear(Heard::Up);
    now(client.shelf()).expect("shelf.get");
    assert_eq!(methods(&sent), ["service.hello", "shelf.get", "settings.get", "service.hello", "shelf.get"]);

    let events = events.borrow();
    assert_eq!(events.len(), 4);
    assert_eq!((&events[0], &events[2], &events[3]), (&Event::Up, &Event::Down, &Event::Up));
    let Event::Changed(changed) = &events[1] else { panic!("the second event is not a change") };
    assert!(changed.settings && !changed.shelf);
    assert_eq!(changed.rev, Some(60));
}

#[test]
fn a_service_replaced_while_it_was_being_greeted_is_greeted_again() {
    let ear = Ear::default();
    let replaced = Rc::new(RefCell::new(false));
    let answers = from_vectors();
    let (client, sent, script_ear) = scripted("dev-a", {
        let (ear, replaced) = (ear.clone(), replaced.clone());
        move |method, params| {
            if method == "service.hello" && !replaced.replace(true) {
                (ear.borrow().as_ref().expect("a watch"))(Heard::Up);
            }
            answers(method, params)
        }
    });
    client.watch(|_| {});
    ear.replace(script_ear.take());
    now(client.shelf()).expect("shelf.get");
    assert_eq!(methods(&sent), ["service.hello", "service.hello", "shelf.get"]);
}

#[test]
fn an_event_with_every_place_taken_is_read_as_naming_every_article() {
    // Two topics that are not articles, then as many articles as asked for.
    let event = |articles: usize| {
        let mut topics = vec!["library".to_owned(), "shelf".to_owned()];
        topics.extend((0..articles).map(|n| format!("article:a_listed{n:04}")));
        Changed::read(&json!({"v": 1, "event": "changed", "rev": 70, "topics": topics}).to_string())
    };
    let (listed, left_out) = (id("a_listed0000"), id("a_leftout0000"));
    let named = |changed: &Changed| (changed.rev, changed.shelf, changed.status, changed.settings, changed.library);

    // One place free: the event named every article it had to.
    let short = event(envelope::TOPICS_LIMIT - 3);
    assert_eq!(named(&short), (Some(70), true, false, false, true));
    assert!(short.article(&listed) && !short.article(&left_out));

    // Every place taken: the service may have cut articles off, so each one may have changed.
    // The other topics are never cut, and are read as they stand.
    let full = event(envelope::TOPICS_LIMIT - 2);
    assert_eq!(named(&full), (Some(70), true, false, false, true));
    assert!(full.article(&listed) && full.article(&left_out));

    // More than an event may hold is not the contract's event.
    let over = event(envelope::TOPICS_LIMIT - 1);
    assert_eq!(named(&over), (Some(70), true, true, true, true));
    assert!(over.article(&left_out));
}

#[test]
fn the_data_calls_send_what_the_contract_names_and_read_only_the_answer_that_fits() {
    const FILE: &str = "/home/reader/Documents/sill-export-20261115T181000Z.zip";
    let directory = Path::new("/home/reader/Documents");
    let answers = |learning: Value, everything: Value| {
        scripted("dev-a", move |method, params| match (method, params["scope"].as_str()) {
            ("service.hello", _) => hello("dev-a"),
            ("data.clear", _) => Answer::Result(json!({"removed": 3, "remaining": 2})),
            ("data.export", _) => Answer::Result(json!({"path": FILE})),
            ("data.reset", Some("learning")) => Answer::Result(learning.clone()),
            ("data.reset", Some("everything")) => Answer::Result(everything.clone()),
            _ => Answer::Lost,
        })
    };

    let (client, sent, _) = answers(json!({"export": null}), json!({"export": FILE}));
    let cleared = now(client.clear()).expect("data.clear");
    assert_eq!((cleared.rev, cleared.result), (9, Cleared { removed: 3, remaining: 2 }));
    assert_eq!(now(client.export(directory)).expect("data.export").result.path.as_str(), FILE);
    assert_eq!(now(client.reset_learning()).expect("data.reset").result, Done {});
    assert_eq!(now(client.reset_everything(directory)).expect("data.reset").result.path.as_str(), FILE);
    let requests: Vec<(Value, Value)> =
        sent.borrow()[1..].iter().map(|request| (request["method"].clone(), request["params"].clone())).collect();
    assert_eq!(
        requests,
        [
            (json!("data.clear"), json!({})),
            (json!("data.export"), json!({"directory": "/home/reader/Documents"})),
            (json!("data.reset"), json!({"scope": "learning", "confirm": "learning"})),
            (
                json!("data.reset"),
                json!({"scope": "everything", "confirm": "everything", "directory": "/home/reader/Documents"})
            ),
        ]
    );

    // A directory whose name is not Unicode cannot be written in a request, and no request is sent.
    let unnamed = Path::new(std::ffi::OsStr::from_bytes(b"/home/reader/\xff"));
    let before = sent.borrow().len();
    assert_eq!(now(client.export(unnamed)).expect_err("no such request").code, Code::InvalidParams);
    assert_eq!(now(client.reset_everything(unnamed)).expect_err("no such request").code, Code::InvalidParams);
    assert_eq!(sent.borrow().len(), before);

    // An answer of the other reset, or one that lacks `export`, is not read as a reset that was done.
    for (learning, everything) in [
        (json!({"export": FILE}), json!({"export": null})),
        (json!({}), json!({})),
        (json!({"export": ""}), json!({"export": "sill-export-20261115T181000Z.zip"})),
        (json!({"export": 0}), json!({"export": "/home/reader/a\u{7}.zip"})),
    ] {
        let (client, _, _) = answers(learning.clone(), everything.clone());
        assert_eq!(now(client.reset_learning()).expect_err("not that reset").code, Code::Unreadable, "{learning}");
        let refused = now(client.reset_everything(directory)).expect_err("not that reset");
        assert_eq!(refused.code, Code::Unreadable, "{everything}");
    }

    // The result documents themselves.
    assert!(reads::<Cleared>(&json!({"removed": 0, "remaining": 0, "later": true})));
    for bad in [json!({"removed": 3}), json!({"removed": -1, "remaining": 2}), json!({"removed": 1.5, "remaining": 2})]
    {
        assert!(!reads::<Cleared>(&bad), "{bad}");
    }
    for bad in [json!({}), json!({"path": null}), json!({"path": "Documents/export.zip"}), json!({"path": ""})] {
        assert!(!reads::<Exported>(&bad), "{bad}");
    }
    // A path holds no control character and neither of the two separators, in an export's answer or a reset's.
    for mark in ['\n', '\u{0}', '\u{1f}', '\u{7f}', '\u{85}', '\u{9f}', '\u{2028}', '\u{2029}'] {
        let path = format!("/home/reader/a{mark}b.zip");
        assert!(!reads::<Exported>(&json!({"path": path})), "{mark:?}");
        assert!(!reads::<Reset>(&json!({"export": path})), "{mark:?}");
    }
    for path in
        ["/", "/home/reader/Dokumente \u{e4}\u{4e00}\u{1f600}/sill-export-20261115T181000Z.zip", "/a\u{a0}b\u{200b}c"]
    {
        assert!(reads::<Exported>(&json!({"path": path})), "{path:?}");
        assert!(reads::<Reset>(&json!({"export": path})), "{path:?}");
    }
    assert!(reads::<Reset>(&json!({"export": null})) && !reads::<Reset>(&json!({})));
}
