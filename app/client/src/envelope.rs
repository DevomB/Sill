//! The contract's envelope: one request text out, one response text back.
use serde::Deserialize;
use serde::de::{DeserializeOwned, IgnoredAny};
use serde_json::{Value, json};

/// The contract version this client speaks.
pub const VERSION: u32 = 1;

/// A request is at most this many bytes.
pub const REQUEST_LIMIT: usize = 65_536;

/// The methods a shelf reads, whose response is at most `SMALL_LIMIT` bytes.
const SMALL: [&str; 4] = ["shelf.get", "shelf.commit", "shelf.different", "selection.get"];
const SMALL_LIMIT: usize = 131_072;
/// Any other response is at most this many bytes.
const RESPONSE_LIMIT: usize = 2_000_000;

/// The most bytes a response to `method` holds, counted over the whole envelope.
pub fn response_limit(method: &str) -> usize {
    if SMALL.contains(&method) { SMALL_LIMIT } else { RESPONSE_LIMIT }
}

/// Why a call gave no result. The contract's codes, then two of this client's own.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Code {
    UnsupportedVersion,
    UnknownMethod,
    InvalidParams,
    NotFound,
    Conflict,
    NotPending,
    LimitReached,
    Offline,
    Busy,
    TooLarge,
    /// The service's own failure, and every code this client does not know.
    Internal,
    /// No answer came: the service is not running, refused the caller or did not reply in time.
    Transport,
    /// An answer came that this client will not read: over the bound, not the
    /// envelope, from another profile, or a document it has to refuse.
    Unreadable,
}

impl Code {
    fn from_wire(code: &str) -> Code {
        match code {
            "unsupported_version" => Code::UnsupportedVersion,
            "unknown_method" => Code::UnknownMethod,
            "invalid_params" => Code::InvalidParams,
            "not_found" => Code::NotFound,
            "conflict" => Code::Conflict,
            "not_pending" => Code::NotPending,
            "limit_reached" => Code::LimitReached,
            "offline" => Code::Offline,
            "busy" => Code::Busy,
            "too_large" => Code::TooLarge,
            _ => Code::Internal,
        }
    }
}

/// A call that gave no result. The interface chooses its words by `code`;
/// `message` is for the log and is never shown.
#[derive(Debug, Clone, PartialEq)]
pub struct Failure {
    pub code: Code,
    pub message: String,
    pub detail: Option<Value>,
}

impl Failure {
    pub fn new(code: Code, message: impl Into<String>) -> Failure {
        Failure { code, message: message.into(), detail: None }
    }

    /// The settings a refused `settings.set` names, as paths such as `updates.articles`.
    pub fn invalid_paths(&self) -> Vec<&str> {
        self.detail
            .as_ref()
            .and_then(|detail| detail["invalid"].as_array())
            .map(|paths| paths.iter().filter_map(Value::as_str).collect())
            .unwrap_or_default()
    }
}

impl std::fmt::Display for Failure {
    fn fmt(&self, formatter: &mut std::fmt::Formatter) -> std::fmt::Result {
        write!(formatter, "{:?}: {}", self.code, self.message)
    }
}

/// A result, and the store's revision when it was read.
#[derive(Debug, Clone, PartialEq)]
pub struct Reply<T> {
    pub rev: u64,
    pub result: T,
}

/// A result object with nothing in it that this client reads.
#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Nothing {}

/// The text of one request, or `too_large` when it is over the contract's bound.
pub fn request(id: u64, method: &str, params: Value) -> Result<String, Failure> {
    let text = json!({"v": VERSION, "id": id, "method": method, "params": params}).to_string();
    if text.len() > REQUEST_LIMIT {
        return Err(Failure::new(Code::TooLarge, format!("a {method} request of {} bytes was not sent", text.len())));
    }
    Ok(text)
}

#[derive(Deserialize)]
struct Head {
    v: u64,
    id: Value,
    ok: bool,
    #[serde(default)]
    result: Option<IgnoredAny>,
    #[serde(default)]
    error: Option<WireError>,
}

#[derive(Deserialize)]
struct WireError {
    code: String,
    message: String,
    #[serde(default)]
    detail: Option<Value>,
}

#[derive(Deserialize)]
struct Body<T> {
    rev: u64,
    result: T,
}

/// Reads the response to the request that carried `id`.
pub fn response<T: DeserializeOwned>(method: &str, id: u64, text: &str) -> Result<Reply<T>, Failure> {
    let unreadable = |why: String| Failure::new(Code::Unreadable, format!("{method}: {why}"));
    let limit = response_limit(method);
    if text.len() > limit {
        return Err(unreadable(format!("a response of {} bytes, over the bound of {limit}", text.len())));
    }
    let head: Head = serde_json::from_str(text).map_err(|error| unreadable(format!("not a response: {error}")))?;
    if head.v != u64::from(VERSION) {
        return Err(unreadable(format!("a response in version {}", head.v)));
    }
    if head.id != json!(id) {
        return Err(unreadable(format!("a response to request {}, not to {id}", head.id)));
    }
    match (head.ok, head.result.is_some(), head.error) {
        (true, true, None) => {
            // The result is read on a second pass over the text, so that the
            // order of an object's keys survives: settings are drawn in it.
            let body: Body<T> = serde_json::from_str(text).map_err(|error| unreadable(format!("refused: {error}")))?;
            Ok(Reply { rev: body.rev, result: body.result })
        }
        (false, false, Some(error)) => {
            Err(Failure { code: Code::from_wire(&error.code), message: error.message, detail: error.detail })
        }
        _ => Err(unreadable("a response that is neither a result nor an error".to_owned())),
    }
}

/// The most topics one event holds (`contract/schema/envelope.json`). The
/// service leaves articles out of an event that would hold more.
pub const TOPICS_LIMIT: usize = 16;

/// What a `Changed` signal says moved. It carries no content: a client re-reads what it shows.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct Changed {
    /// The store's revision after the change, when the event could be read.
    pub rev: Option<u64>,
    pub shelf: bool,
    pub status: bool,
    pub settings: bool,
    pub library: bool,
    articles: Vec<String>,
    /// The event holds as many topics as one can, so it may have left articles out.
    full: bool,
    everything: bool,
}

impl Changed {
    /// Reads an event. One that is not the contract's event, or names a topic
    /// this client does not know, is read as "everything may have changed".
    /// One that is full is read as naming every article.
    pub fn read(text: &str) -> Changed {
        #[derive(Deserialize)]
        struct Event {
            v: u64,
            event: String,
            rev: u64,
            topics: Vec<String>,
        }

        let everything = |rev| Changed {
            rev,
            shelf: true,
            status: true,
            settings: true,
            library: true,
            articles: Vec::new(),
            full: false,
            everything: true,
        };
        let Ok(event) = serde_json::from_str::<Event>(text) else {
            return everything(None);
        };
        if event.v != u64::from(VERSION) || event.event != "changed" {
            return everything(None);
        }
        if event.topics.len() > TOPICS_LIMIT {
            // More than the contract lets an event hold: not an event this client can trust.
            return everything(Some(event.rev));
        }
        let full = event.topics.len() == TOPICS_LIMIT;
        let mut changed = Changed { rev: Some(event.rev), full, ..Changed::default() };
        for topic in event.topics {
            match topic.as_str() {
                "shelf" => changed.shelf = true,
                "status" => changed.status = true,
                "settings" => changed.settings = true,
                "library" => changed.library = true,
                other => match other.strip_prefix("article:") {
                    Some(id) => changed.articles.push(id.to_owned()),
                    None => return everything(Some(event.rev)),
                },
            }
        }
        changed
    }

    /// Whether the article with this id may have changed.
    pub fn article(&self, id: &crate::doc::Id) -> bool {
        self.everything || self.full || self.articles.iter().any(|changed| changed == id.as_str())
    }
}
