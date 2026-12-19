//! The contract's documents, as `contract/schema` states them.
//!
//! What this client does with a value it does not know follows "Changing the
//! contract" in `contract/README.md`: a field it does not know is ignored, an
//! unknown block type decodes as [`Block::Unknown`] and an unknown mark type
//! as [`Mark::Unknown`], whatever else they carry. Any other unknown value of
//! a coded field fails the decode, so the whole document is refused.
//!
//! Beyond the coded fields, a document is refused when it breaks a bound the
//! interface is laid out by (eight rows, two context points, two Go deeper
//! links, three alternatives, two models), or carries an identifier, a time,
//! an address or a path that is not in the contract's form. A quantity that is only
//! shown, such as a count of minutes, is taken as the number it is.
use serde::de::{self, Deserializer, MapAccess, Visitor};
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

pub use crate::span::Span;

/// A coded field: every value is listed, and a document carrying any other is refused.
macro_rules! coded {
    ($(#[$meta:meta])* $name:ident { $($value:ident),+ $(,)? }) => {
        $(#[$meta])*
        #[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Deserialize, Serialize)]
        #[serde(rename_all = "snake_case")]
        pub enum $name { $($value),+ }
    };
}

/// A string the contract gives a form to. One that is not in the form is refused.
macro_rules! formed {
    ($(#[$meta:meta])* $name:ident, $check:expr, $what:literal) => {
        $(#[$meta])*
        #[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord, Hash, Deserialize, Serialize)]
        #[serde(try_from = "String", into = "String")]
        pub struct $name(String);

        impl $name {
            pub fn parse(text: &str) -> Option<Self> {
                $check(text).then(|| Self(text.to_owned()))
            }

            pub fn as_str(&self) -> &str {
                &self.0
            }
        }

        impl TryFrom<String> for $name {
            type Error = String;

            fn try_from(text: String) -> Result<Self, String> {
                if $check(&text) { Ok(Self(text)) } else { Err(format!(concat!("not ", $what, ": {:?}"), text)) }
            }
        }

        impl From<$name> for String {
            fn from(value: $name) -> String {
                value.0
            }
        }
    };
}

/// Whether `text` has the fixed shape of `form`, where `0` stands for any digit.
fn shaped(text: &str, form: &str) -> bool {
    text.len() == form.len()
        && text
            .bytes()
            .zip(form.bytes())
            .all(|(have, want)| if want == b'0' { have.is_ascii_digit() } else { have == want })
}

fn is_id(text: &str) -> bool {
    let plain = |part: &str| part.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit());
    text.split_once('_').is_some_and(|(prefix, tail)| {
        (1..=3).contains(&prefix.len())
            && prefix.bytes().all(|b| b.is_ascii_lowercase())
            && (6..=40).contains(&tail.len())
            && plain(tail)
    })
}

fn is_key(text: &str) -> bool {
    (1..=40).contains(&text.len()) && text.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-')
}

fn is_web_address(text: &str) -> bool {
    text.len() <= 2000 && (text.starts_with("https://") || text.starts_with("http://"))
}

/// A path from the root that holds no control character and neither of the
/// two separators (U+2028, U+2029) a window would break a line at.
fn is_file_path(text: &str) -> bool {
    text.starts_with('/') && !text.chars().any(|c| c.is_control() || matches!(c, '\u{2028}' | '\u{2029}'))
}

formed!(
    /// An opaque identifier: a short prefix (`a_` article, `s_` selection, `f_` feedback) and a tail.
    Id,
    is_id,
    "an identifier"
);
formed!(
    /// A moment in UTC, `YYYY-MM-DDTHH:MM:SSZ`. Two of them compare in time order.
    Time,
    |text| shaped(text, "0000-00-00T00:00:00Z"),
    "a time"
);
formed!(
    /// A calendar date, `YYYY-MM-DD`.
    Day,
    |text| shaped(text, "0000-00-00"),
    "a date"
);
formed!(
    /// The key that ties a margin note to the terms it explains.
    Key,
    is_key,
    "a note key"
);
formed!(
    /// An `http` or `https` address. Nothing else is ever handed to a browser.
    WebAddress,
    is_web_address,
    "a web address"
);
formed!(
    /// The whole path of a file the service wrote, from the root.
    FilePath,
    is_file_path,
    "a path from the root"
);

/// A list the interface has a fixed number of places for.
fn at_most<'de, D, T, const N: usize>(deserializer: D) -> Result<Vec<T>, D::Error>
where
    D: Deserializer<'de>,
    T: Deserialize<'de>,
{
    let items = Vec::<T>::deserialize(deserializer)?;
    if items.len() > N {
        return Err(de::Error::custom(format!("{} items where at most {N} are allowed", items.len())));
    }
    Ok(items)
}

/// A field the contract always writes, as `null` when there is nothing to say.
/// Left to itself serde reads a missing `Option` as none, and a document that
/// lost the key would pass for one that said null.
fn or_null<'de, D, T>(deserializer: D) -> Result<Option<T>, D::Error>
where
    D: Deserializer<'de>,
    T: Deserialize<'de>,
{
    Option::<T>::deserialize(deserializer)
}

// What several documents share.

coded!(
    /// How much of the publisher's text was retrieved.
    Access { Full, Partial, None }
);
coded!(
    /// Whether the AI text of an article is written, on its way, or not coming.
    Prepared { Ready, Waiting, None }
);
coded!(Kind { News, Primer });
coded!(SourceType { News, Primary, Research, Opinion });
coded!(
    /// Why an article was chosen. The line shown is [`Why::text`].
    WhyCode {
        FollowsTopic,
        AskedMoreTopic,
        AskedMoreSubject,
        AskedMoreSource,
        Primer,
        PrimerForSubject,
        Neighbour,
        Stretch,
        LongerRead,
        PrimarySource,
        AlsoCovered,
    }
);

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct ArticleState {
    pub new: bool,
    pub seen: bool,
    pub read: bool,
    pub kept: bool,
    #[serde(deserialize_with = "or_null")]
    pub kept_at: Option<Time>,
    pub hidden: bool,
}

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Why {
    pub code: WhyCode,
    pub text: String,
}

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Source {
    pub name: String,
    #[serde(rename = "type")]
    pub kind: SourceType,
}

// The shelf: `shelf.json`.

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Shelf {
    pub status: Status,
    #[serde(deserialize_with = "or_null")]
    pub selection: Option<Selection>,
    #[serde(deserialize_with = "or_null")]
    pub pending: Option<Pending>,
    #[serde(deserialize_with = "or_null")]
    pub first_launch: Option<FirstLaunch>,
    pub different: Different,
}

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Pending {
    pub selection_id: Id,
    pub ready_at: Time,
}

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct FirstLaunch {
    pub interests: Vec<String>,
    pub start_at_login: bool,
}

/// The Refresh button, which the design calls Different selection.
#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Different {
    pub shown: bool,
    pub enabled: bool,
    pub hint: Hint,
    pub saved_unread: u32,
}

coded!(Hint { SavedUnread, PreparesNew, Offline, LimitReached, WaitForPreparing, None });

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Status {
    /// The single state the design's order selects. The flags beside it let a client draw the header.
    pub state: State,
    pub updating: bool,
    pub offline: bool,
    pub paused: bool,
    pub summaries: Summaries,
    #[serde(deserialize_with = "or_null")]
    pub updated_at: Option<Time>,
    #[serde(deserialize_with = "or_null")]
    pub checked_at: Option<Time>,
    #[serde(deserialize_with = "or_null")]
    pub next_update_at: Option<Time>,
    #[serde(deserialize_with = "or_null")]
    pub failed_update_at: Option<Time>,
    #[serde(deserialize_with = "or_null")]
    pub preparing: Option<Preparing>,
    pub calls: Calls,
    /// The primary and the fallback.
    pub models: [Model; 2],
}

coded!(State {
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
});
coded!(Summaries { On, Off });

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Preparing {
    pub ready: u32,
    pub total: u32,
}

/// The day's model requests against the limit.
#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Calls {
    pub day: Day,
    pub used: u32,
    pub limit: u32,
    pub by_role: ByRole,
    #[serde(deserialize_with = "or_null")]
    pub recent_per_update: Option<u32>,
}

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct ByRole {
    pub primary: u32,
    pub fallback: u32,
}

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Model {
    /// The identifier the CLI reports, for display as it is.
    pub model: String,
    pub role: Role,
    pub state: ModelState,
    #[serde(deserialize_with = "or_null")]
    pub checked_at: Option<Time>,
}

/// The answer of `models.check`.
#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct ModelsCheck {
    pub models: [Model; 2],
}

coded!(Role { Primary, Fallback });
coded!(ModelState { Ready, SignedOut, Missing, PlanLimit, Unknown });

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Selection {
    pub id: Id,
    pub origin: Origin,
    pub created_at: Time,
    #[serde(deserialize_with = "or_null")]
    pub committed_at: Option<Time>,
    /// One to eight rows in the order they are shown. An older selection can
    /// have lost rows, so positions may skip, and no two rows share one.
    #[serde(deserialize_with = "rows")]
    pub rows: Vec<Row>,
}

coded!(Origin { First, Scheduled, Different });

fn rows<'de, D: Deserializer<'de>>(deserializer: D) -> Result<Vec<Row>, D::Error> {
    let rows = at_most::<D, Row, 8>(deserializer)?;
    if rows.is_empty() {
        return Err(de::Error::custom("a selection with no rows"));
    }
    if let Some(row) = rows.iter().find(|row| row.position > 7) {
        return Err(de::Error::custom(format!("a row at position {}", row.position)));
    }
    if let Some(pair) = rows.windows(2).find(|pair| pair[0].position >= pair[1].position) {
        return Err(de::Error::custom(format!(
            "a row at position {} after the one at {}",
            pair[1].position, pair[0].position
        )));
    }
    Ok(rows)
}

/// One row of a selection. Everything but its place and its why-line is the article's as it is now.
#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Row {
    pub position: u8,
    pub article_id: Id,
    pub kind: Kind,
    pub topic: String,
    pub subject: String,
    #[serde(deserialize_with = "or_null")]
    pub neighbour_of: Option<String>,
    pub source: Source,
    #[serde(deserialize_with = "or_null")]
    pub published_at: Option<Time>,
    pub read_minutes: u32,
    pub access: Access,
    pub prepared: Prepared,
    pub headline_original: String,
    #[serde(deserialize_with = "or_null")]
    pub headline_rewritten: Option<String>,
    #[serde(deserialize_with = "or_null")]
    pub summary: Option<String>,
    #[serde(deserialize_with = "or_null")]
    pub opening_lines: Option<String>,
    pub why: Why,
    pub state: ArticleState,
}

// An article: `article.json`.

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Article {
    pub id: Id,
    pub kind: Kind,
    pub topic: String,
    pub subject: String,
    #[serde(deserialize_with = "or_null")]
    pub neighbour_of: Option<String>,
    pub source: Source,
    pub url: WebAddress,
    #[serde(deserialize_with = "or_null")]
    pub published_at: Option<Time>,
    pub fetched_at: Time,
    pub read_minutes: u32,
    pub headline_original: String,
    #[serde(deserialize_with = "or_null")]
    pub opening_lines: Option<String>,
    pub access: Access,
    pub body: Vec<Block>,
    #[serde(deserialize_with = "at_most::<_, _, 3>")]
    pub alternatives: Vec<Alternative>,
    #[serde(deserialize_with = "at_most::<_, _, 2>")]
    pub deeper: Vec<Deeper>,
    pub prepared: Prepared,
    #[serde(deserialize_with = "or_null")]
    pub ai: Option<Ai>,
    pub why: Why,
    pub state: ArticleState,
}

/// Another publisher's account of the same story.
#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Alternative {
    pub source: String,
    pub headline: String,
    pub url: WebAddress,
    pub access: Access,
    #[serde(deserialize_with = "or_null")]
    /// Set when Sill holds that account too, so it opens in the reader.
    pub article_id: Option<Id>,
}

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Deeper {
    pub label: DeeperLabel,
    pub article_id: Id,
    pub headline: String,
}

coded!(DeeperLabel { Primer, Harder });

/// What a model wrote about an article, and which model.
#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Ai {
    pub written_by: WrittenBy,
    pub written_at: Time,
    pub headline_rewritten: String,
    pub summary: String,
    pub summary_basis: Basis,
    #[serde(deserialize_with = "at_most::<_, _, 2>")]
    pub context: Vec<String>,
    pub notes: Vec<Note>,
    pub terms: Vec<Term>,
}

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct WrittenBy {
    pub model: String,
}


coded!(
    /// Whether the summary was written from the full text or from an excerpt.
    Basis { Full, Excerpt }
);

/// A margin note. It sits beside the first block its key occurs in.
#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Note {
    pub key: Key,
    pub term: String,
    pub text: String,
}

/// One place a noted term occurs: a span in a paragraph or quote block of the body.
#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Term {
    pub key: Key,
    pub block: usize,
    pub span: Span,
}

/// One block of an article's body.
#[derive(Debug, Clone, PartialEq, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum Block {
    Paragraph(Prose),
    Quote(Prose),
    Heading {
        level: u8,
        text: String,
    },
    List {
        ordered: bool,
        items: Vec<Item>,
    },
    Table {
        #[serde(default)]
        caption: Option<String>,
        header_rows: u8,
        /// The table was cut to the contract's bounds.
        truncated: bool,
        rows: Vec<Vec<String>>,
    },
    Code {
        #[serde(default)]
        language: Option<String>,
        lines: Vec<String>,
    },
    Math {
        notation: Notation,
        source: String,
        display: bool,
    },
    Figure {
        media: Media,
        #[serde(deserialize_with = "or_null")]
        caption: Option<String>,
        #[serde(deserialize_with = "or_null")]
        alt: Option<String>,
    },
    Correction {
        text: String,
        #[serde(default)]
        dated: Option<Time>,
    },
    Omitted {
        what: OmittedBlock,
    },
    /// A block type this client does not know. It is drawn as an omitted block.
    #[serde(other)]
    Unknown,
}

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Prose {
    pub text: String,
    #[serde(default)]
    pub marks: Vec<Mark>,
}

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Item {
    pub text: String,
    #[serde(default)]
    pub marks: Vec<Mark>,
    pub level: u8,
}

coded!(Notation { Tex, Mathml, Text });
coded!(Media { Image, Chart, Video, Audio, Embed });
coded!(OmittedBlock { Interactive, Table, Math, Media, Other });

/// A stretch of a text with a meaning: emphasis, a link, or something left out of the line.
#[derive(Debug, Clone, PartialEq, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum Mark {
    Em {
        span: Span,
    },
    Strong {
        span: Span,
    },
    Code {
        span: Span,
    },
    Sup {
        span: Span,
    },
    Sub {
        span: Span,
    },
    Link {
        span: Span,
        /// A link with no address is drawn as plain text. An address that is
        /// not `http` or `https` is read as none, so the article can still be read.
        #[serde(default, deserialize_with = "address_or_none")]
        href: Option<WebAddress>,
    },
    Omitted {
        span: Span,
        #[serde(default)]
        what: Option<OmittedInline>,
    },
    /// A mark type this client does not know. It is dropped and the text is kept.
    #[serde(other)]
    Unknown,
}

coded!(OmittedInline { Math, Image, Other });

fn address_or_none<'de, D: Deserializer<'de>>(deserializer: D) -> Result<Option<WebAddress>, D::Error> {
    Ok(Option::<String>::deserialize(deserializer)?.and_then(|text| WebAddress::parse(&text)))
}

impl Mark {
    pub fn span(&self) -> Option<Span> {
        match self {
            Mark::Em { span }
            | Mark::Strong { span }
            | Mark::Code { span }
            | Mark::Sup { span }
            | Mark::Sub { span }
            | Mark::Link { span, .. }
            | Mark::Omitted { span, .. } => Some(*span),
            Mark::Unknown => None,
        }
    }
}

// The library: `library.json`.

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Library {
    pub view: View,
    #[serde(deserialize_with = "or_null")]
    pub query: Option<String>,
    /// How many articles the view or the search holds, of which `rows` is one page.
    pub count: u32,
    /// At most the hundred rows a page may ask for.
    #[serde(deserialize_with = "at_most::<_, _, 100>")]
    pub rows: Vec<LibraryRow>,
    #[serde(deserialize_with = "or_null")]
    pub next_cursor: Option<String>,
}

coded!(View { Kept, All });

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct LibraryRow {
    pub article_id: Id,
    pub kind: Kind,
    pub topic: String,
    pub subject: String,
    pub source: Source,
    #[serde(deserialize_with = "or_null")]
    pub published_at: Option<Time>,
    pub access: Access,
    pub prepared: Prepared,
    pub headline: String,
    pub headline_is: HeadlineIs,
    pub kept: bool,
    /// Where a search found its words. Absent when the list is not a search.
    #[serde(rename = "match", deserialize_with = "or_null")]
    pub found: Option<Match>,
}

coded!(HeadlineIs { Rewritten, Original });

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Match {
    pub field: MatchField,
    pub text: String,
    pub spans: Vec<Span>,
}

coded!(
    /// Where the words were found, which decides where the row marks them.
    MatchField { Headline, Topic, Subject, Source, HeadlineOriginal, Summary, Text }
);

// Settings: `settings.json`.

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Settings {
    pub interests: Interests,
    pub level: Level,
    pub updates: Updates,
    pub general: General,
    pub advanced: Advanced,
    pub reader: Reader,
}

/// The entries of a JSON object, in the order the service wrote them, which is the order drawn.
#[derive(Debug, Clone, PartialEq)]
pub struct Named<T>(pub Vec<(String, T)>);

impl<'de, T: Deserialize<'de>> Deserialize<'de> for Named<T> {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        struct InOrder<T>(std::marker::PhantomData<T>);

        impl<'de, T: Deserialize<'de>> Visitor<'de> for InOrder<T> {
            type Value = Named<T>;

            fn expecting(&self, formatter: &mut std::fmt::Formatter) -> std::fmt::Result {
                formatter.write_str("an object")
            }

            fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> Result<Named<T>, A::Error> {
                let mut entries = Vec::new();
                while let Some(entry) = map.next_entry()? {
                    entries.push(entry);
                }
                Ok(Named(entries))
            }
        }

        deserializer.deserialize_map(InOrder(std::marker::PhantomData))
    }
}

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Interests {
    pub topics: Named<Weight>,
    pub neighbouring: Neighbouring,
    pub primers: Primers,
    pub show_why: bool,
}

coded!(Weight { Less, Normal, More });
coded!(Neighbouring { Off, Some, More });
coded!(Primers { Off, Sometimes, Often });

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Level {
    pub areas: Named<Familiarity>,
    pub math: Vec<MathSkill>,
    pub stretch: bool,
    pub notes: Notes,
}

coded!(Familiarity { New, Comfortable, Confident });
coded!(MathSkill { Algebra, Statistics, Calculus, LinearAlgebra });
coded!(Notes { Off, KeyTerms, Detailed });

/// The hours between updates that the settings window offers.
pub const INTERVALS: [u8; 4] = [2, 4, 6, 8];

fn interval<'de, D: Deserializer<'de>>(deserializer: D) -> Result<u8, D::Error> {
    let hours = u8::deserialize(deserializer)?;
    if !INTERVALS.contains(&hours) {
        return Err(de::Error::custom(format!("an update interval of {hours} hours")));
    }
    Ok(hours)
}

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Updates {
    #[serde(deserialize_with = "interval")]
    pub interval_hours: u8,
    pub articles: u32,
    pub catch_up: bool,
    pub swap: Swap,
    pub paused: bool,
}

coded!(
    /// When a new selection replaces the one shown: while the user is away, or only when asked.
    Swap { Away, Ask }
);

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct General {
    pub shelf_edge: Edge,
    pub start_at_login: bool,
    pub shortcut: String,
}

coded!(Edge { Left, Right });

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Advanced {
    pub call_limit: u32,
    pub full_text_retrieval: bool,
    pub prefer_free: bool,
}

#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Reader {
    pub appearance: Appearance,
    pub text_scale: f64,
    pub notes_shown: bool,
}

coded!(Appearance { System, Ink, Paper });

/// One control of the settings window, moved. `settings.set` takes any number of them.
#[derive(Debug, Clone, PartialEq)]
pub enum Change {
    Topic(String, Weight),
    Neighbouring(Neighbouring),
    Primers(Primers),
    ShowWhy(bool),
    Area(String, Familiarity),
    Math(Vec<MathSkill>),
    Stretch(bool),
    Notes(Notes),
    IntervalHours(u8),
    Articles(u32),
    CatchUp(bool),
    Swap(Swap),
    Paused(bool),
    ShelfEdge(Edge),
    StartAtLogin(bool),
    Shortcut(String),
    CallLimit(u32),
    FullTextRetrieval(bool),
    PreferFree(bool),
    Appearance(Appearance),
    TextScale(f64),
    NotesShown(bool),
}

impl Change {
    /// The partial settings document that carries these changes.
    pub fn document(changes: &[Change]) -> Value {
        fn value(of: impl Serialize) -> Value {
            serde_json::to_value(of).expect("a settings value is plain data")
        }

        let mut document = Map::new();
        for change in changes {
            let (path, new): (Vec<&str>, Value) = match change {
                Change::Topic(name, weight) => (vec!["interests", "topics", name.as_str()], value(weight)),
                Change::Neighbouring(to) => (vec!["interests", "neighbouring"], value(to)),
                Change::Primers(to) => (vec!["interests", "primers"], value(to)),
                Change::ShowWhy(to) => (vec!["interests", "show_why"], value(to)),
                Change::Area(name, familiarity) => (vec!["level", "areas", name.as_str()], value(familiarity)),
                Change::Math(skills) => (vec!["level", "math"], value(skills)),
                Change::Stretch(to) => (vec!["level", "stretch"], value(to)),
                Change::Notes(to) => (vec!["level", "notes"], value(to)),
                Change::IntervalHours(to) => (vec!["updates", "interval_hours"], value(to)),
                Change::Articles(to) => (vec!["updates", "articles"], value(to)),
                Change::CatchUp(to) => (vec!["updates", "catch_up"], value(to)),
                Change::Swap(to) => (vec!["updates", "swap"], value(to)),
                Change::Paused(to) => (vec!["updates", "paused"], value(to)),
                Change::ShelfEdge(to) => (vec!["general", "shelf_edge"], value(to)),
                Change::StartAtLogin(to) => (vec!["general", "start_at_login"], value(to)),
                Change::Shortcut(to) => (vec!["general", "shortcut"], value(to)),
                Change::CallLimit(to) => (vec!["advanced", "call_limit"], value(to)),
                Change::FullTextRetrieval(to) => (vec!["advanced", "full_text_retrieval"], value(to)),
                Change::PreferFree(to) => (vec!["advanced", "prefer_free"], value(to)),
                Change::Appearance(to) => (vec!["reader", "appearance"], value(to)),
                Change::TextScale(to) => (vec!["reader", "text_scale"], value(to)),
                Change::NotesShown(to) => (vec!["reader", "notes_shown"], value(to)),
            };
            let (last, groups) = path.split_last().expect("every path names a setting");
            let mut group = &mut document;
            for name in groups {
                group = group
                    .entry(*name)
                    .or_insert_with(|| Value::Object(Map::new()))
                    .as_object_mut()
                    .expect("a group is an object");
            }
            group.insert((*last).to_owned(), new);
        }
        Value::Object(document)
    }
}

/// What `article.set` answers: the article's state after Keep, Hide or their Undo.
#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Marked {
    pub id: Id,
    pub state: ArticleState,
}

/// What the user picked after More or Less: one of the chips the reader and
/// the shelf offer, and nothing else the contract's three fields could spell.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Chip {
    MoreTopic,
    MoreSubject,
    MoreSource,
    /// "This difficulty".
    MoreDifficulty,
    LessTopic,
    LessSubject,
    LessSource,
    TooBasic,
    TooAdvanced,
}

impl Chip {
    /// The `direction`, `scope` and `detail` of `feedback.add`.
    pub fn coded(self) -> (Direction, Scope, Option<Difficulty>) {
        match self {
            Chip::MoreTopic => (Direction::More, Scope::Topic, None),
            Chip::MoreSubject => (Direction::More, Scope::Subject, None),
            Chip::MoreSource => (Direction::More, Scope::Source, None),
            Chip::MoreDifficulty => (Direction::More, Scope::Difficulty, None),
            Chip::LessTopic => (Direction::Less, Scope::Topic, None),
            Chip::LessSubject => (Direction::Less, Scope::Subject, None),
            Chip::LessSource => (Direction::Less, Scope::Source, None),
            Chip::TooBasic => (Direction::Less, Scope::Difficulty, Some(Difficulty::TooBasic)),
            Chip::TooAdvanced => (Direction::Less, Scope::Difficulty, Some(Difficulty::TooAdvanced)),
        }
    }
}

coded!(Direction { More, Less });
coded!(Scope { Topic, Subject, Source, Difficulty });
coded!(Difficulty { TooBasic, TooAdvanced });

/// What `feedback.add` answers: the feedback as the service recorded it, for
/// the "Noted" line. The id is given here and nowhere else, so the line's Undo
/// lasts as long as the window that holds this.
#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Feedback {
    pub feedback_id: Id,
    pub direction: Direction,
    pub scope: Scope,
    #[serde(deserialize_with = "or_null")]
    pub detail: Option<Difficulty>,
    #[serde(deserialize_with = "or_null")]
    /// The topic, subject or source it is about. None for difficulty.
    pub name: Option<String>,
}

/// What a call answers that changes something and has nothing to show for it.
#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Done {}

/// What `data.clear` answers: the saved articles it removed and the ones still held.
#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Cleared {
    pub removed: u64,
    pub remaining: u64,
}

/// What `data.export` answers: the new file that holds the export.
#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Exported {
    pub path: FilePath,
}

/// What `data.reset` answers: the export a reset of everything wrote before
/// it removed anything. None for a reset of learning, which writes none.
#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Reset {
    #[serde(deserialize_with = "or_null")]
    pub export: Option<FilePath>,
}

/// What `service.hello` answers. An answer for another contract version than
/// this client's is refused like any other document it cannot read.
#[derive(Debug, Clone, PartialEq, Deserialize)]
pub struct Hello {
    #[serde(deserialize_with = "spoken")]
    pub contract: u32,
    /// The service's own version, for logs.
    pub service: String,
    pub profile: String,
}

fn spoken<'de, D: Deserializer<'de>>(deserializer: D) -> Result<u32, D::Error> {
    let contract = u32::deserialize(deserializer)?;
    if contract != crate::envelope::VERSION {
        return Err(de::Error::custom(format!("the service answered for contract {contract}")));
    }
    Ok(contract)
}
