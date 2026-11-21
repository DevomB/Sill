//! The calls a window makes to the service, typed by the contract's documents.
use std::cell::Cell;
use std::future::Future;
use std::path::Path;
use std::rc::Rc;

use serde::de::DeserializeOwned;
use serde_json::{Map, Value, json};

use crate::doc::{
    Article, Change, Chip, Cleared, Done, Exported, Feedback, Hello, Id, Library, Marked, Reset, Selection, Settings,
    Shelf, View,
};
use crate::envelope::{self, Changed, Code, Failure, Reply};

/// What a transport hears while it is watched.
#[derive(Debug, Clone, PartialEq)]
pub enum Heard {
    /// A service owns the name, now or newly.
    Up,
    /// No service owns the name.
    Down,
    /// The text of a `Changed` event.
    Changed(String),
}

/// How request texts reach the service and response texts come back.
/// [`crate::bus::Session`] is the session bus. Tests script one.
pub trait Transport {
    /// Keeps a watch alive. Dropping it ends the watch.
    type Watch;

    /// Sends one request text. The error is why no answer came, for the log.
    fn call(&self, request: String) -> impl Future<Output = Result<String, String>>;

    /// Reports the service coming, going and announcing changes, until the watch is dropped.
    fn watch(&self, heard: Box<dyn Fn(Heard)>) -> Self::Watch;
}

/// What a watched client hears. After `Up` and after `Changed`, a window
/// reads again what it shows. That is the whole of reconnecting.
#[derive(Debug, Clone, PartialEq)]
pub enum Event {
    Up,
    Down,
    Changed(Changed),
}

/// One window's or one process's way to the service.
///
/// Before its first call, and again whenever the service may have been
/// replaced, it asks the service which contract and profile it answers for,
/// and makes no other call to a service that answers for another.
pub struct Client<T: Transport> {
    transport: T,
    name: String,
    profile: String,
    next_id: Cell<u64>,
    /// Counts the times the service may have been replaced.
    epoch: Rc<Cell<u64>>,
    /// The epoch in which the service last answered the greeting.
    greeted: Cell<Option<u64>>,
}

impl<T: Transport> Client<T> {
    /// `name` tells the service's log who is calling. `profile` is the one the
    /// service has to answer for; the installed product's is the empty string.
    pub fn new(transport: T, name: &str, profile: &str) -> Client<T> {
        Client {
            transport,
            name: name.to_owned(),
            profile: profile.to_owned(),
            next_id: Cell::new(1),
            epoch: Rc::new(Cell::new(0)),
            greeted: Cell::new(None),
        }
    }

    /// What the shelf shows: status, the selection, a pending one, first launch and Refresh.
    pub async fn shelf(&self) -> Result<Reply<Shelf>, Failure> {
        self.call("shelf.get", json!({})).await
    }

    /// Shows the pending selection. `asked` says the user pressed Show it, and
    /// is true for nothing else.
    pub async fn commit(&self, selection: &Id, asked: bool) -> Result<Reply<Shelf>, Failure> {
        let mut params = Map::new();
        params.insert("selection_id".to_owned(), json!(selection.as_str()));
        if asked {
            params.insert("asked".to_owned(), json!(true));
        }
        self.call("shelf.commit", Value::Object(params)).await
    }

    /// The user looked at this selection: the pointer entered the shelf or the
    /// shelf took keyboard focus while it was shown.
    pub async fn mark_seen(&self, selection: &Id) -> Result<Reply<Done>, Failure> {
        self.call("shelf.mark_seen", json!({"selection_id": selection.as_str()})).await
    }

    /// The Refresh button.
    pub async fn different(&self) -> Result<Reply<Shelf>, Failure> {
        self.call("shelf.different", json!({})).await
    }

    pub async fn selection(&self, id: &Id) -> Result<Reply<Selection>, Failure> {
        self.call("selection.get", json!({"id": id.as_str()})).await
    }

    pub async fn article(&self, id: &Id) -> Result<Reply<Article>, Failure> {
        self.call("article.get", json!({"id": id.as_str()})).await
    }

    /// Keep, and with `false` its Undo.
    pub async fn keep(&self, id: &Id, kept: bool) -> Result<Reply<Marked>, Failure> {
        self.call("article.set", json!({"id": id.as_str(), "kept": kept})).await
    }

    /// Hide, and with `false` its Undo.
    pub async fn hide(&self, id: &Id, hidden: bool) -> Result<Reply<Marked>, Failure> {
        self.call("article.set", json!({"id": id.as_str(), "hidden": hidden})).await
    }

    /// The reader opened the article.
    pub async fn opened(&self, id: &Id) -> Result<Reply<Done>, Failure> {
        self.call("article.reading", json!({"id": id.as_str(), "opened": true})).await
    }

    /// The reader reached the article's end.
    pub async fn reached_end(&self, id: &Id) -> Result<Reply<Done>, Failure> {
        self.call("article.reading", json!({"id": id.as_str(), "reached_end": true})).await
    }

    /// More or Less of something about an article. The answer carries the id
    /// that [`Client::undo`] takes.
    pub async fn feedback(&self, article: &Id, chip: Chip) -> Result<Reply<Feedback>, Failure> {
        let (direction, scope, detail) = chip.coded();
        let mut params = Map::new();
        params.insert("article_id".to_owned(), json!(article.as_str()));
        params.insert("direction".to_owned(), json!(direction));
        params.insert("scope".to_owned(), json!(scope));
        if let Some(detail) = detail {
            params.insert("detail".to_owned(), json!(detail));
        }
        self.call("feedback.add", Value::Object(params)).await
    }

    /// Undo on the "Noted" line. `not_found` says it was undone already.
    pub async fn undo(&self, feedback: &Id) -> Result<Reply<Done>, Failure> {
        self.call("feedback.undo", json!({"feedback_id": feedback.as_str()})).await
    }

    /// One page of a library view, or of a search in it when `query` is given.
    /// `cursor` is the `next_cursor` of the page before.
    pub async fn library(
        &self,
        view: View,
        query: Option<&str>,
        limit: u32,
        cursor: Option<&str>,
    ) -> Result<Reply<Library>, Failure> {
        let mut params = Map::new();
        params.insert("view".to_owned(), json!(view));
        if let Some(query) = query {
            params.insert("query".to_owned(), json!(query));
        }
        params.insert("limit".to_owned(), json!(limit));
        if let Some(cursor) = cursor {
            params.insert("cursor".to_owned(), json!(cursor));
        }
        self.call("library.list", Value::Object(params)).await
    }

    pub async fn settings(&self) -> Result<Reply<Settings>, Failure> {
        self.call("settings.get", json!({})).await
    }

    /// Stores every change or none. A refusal names the settings at fault:
    /// see [`Failure::invalid_paths`].
    pub async fn set(&self, changes: &[Change]) -> Result<Reply<Settings>, Failure> {
        self.call("settings.set", json!({"changes": Change::document(changes)})).await
    }

    /// Clear: removes the saved articles that nothing holds on to. Kept
    /// articles stay, and so do the ones the shelf shows or waits to show.
    pub async fn clear(&self) -> Result<Reply<Cleared>, Failure> {
        self.call("data.clear", json!({})).await
    }

    /// Writes an export as a new file in `directory`, which is there already
    /// and is named from the root. No file is ever overwritten.
    pub async fn export(&self, directory: &Path) -> Result<Reply<Exported>, Failure> {
        self.call("data.export", json!({"directory": named(directory)?})).await
    }

    /// Reset learning: removes the feedback and the read-to-the-end records,
    /// and returns interests and levels to their defaults.
    pub async fn reset_learning(&self) -> Result<Reply<Done>, Failure> {
        let reply: Reply<Reset> = self.call("data.reset", json!({"scope": "learning", "confirm": "learning"})).await?;
        match reply.result.export {
            None => Ok(Reply { rev: reply.rev, result: Done {} }),
            Some(_) => Err(Failure::new(Code::Unreadable, "data.reset: a reset of learning answered with an export")),
        }
    }

    /// Reset everything: writes an export into `directory` as
    /// [`Client::export`] does, then removes all that the service stores.
    /// When the export cannot be written, nothing is removed.
    pub async fn reset_everything(&self, directory: &Path) -> Result<Reply<Exported>, Failure> {
        let params = json!({"scope": "everything", "confirm": "everything", "directory": named(directory)?});
        let reply: Reply<Reset> = self.call("data.reset", params).await?;
        match reply.result.export {
            Some(path) => Ok(Reply { rev: reply.rev, result: Exported { path } }),
            None => Err(Failure::new(Code::Unreadable, "data.reset: a reset of everything answered with no export")),
        }
    }

    /// Any method of the contract, for the ones above and for a method this
    /// client has no typed call for yet.
    pub async fn call<R: DeserializeOwned>(&self, method: &str, params: Value) -> Result<Reply<R>, Failure> {
        self.greet().await?;
        self.exchange(method, params).await
    }

    /// Watches the service. Hearing it come or go forgets the greeting, so the
    /// next call asks a new service what it answers for.
    pub fn watch(&self, heard: impl Fn(Event) + 'static) -> T::Watch {
        let epoch = self.epoch.clone();
        self.transport.watch(Box::new(move |what| {
            heard(match what {
                Heard::Up => {
                    epoch.set(epoch.get() + 1);
                    Event::Up
                }
                Heard::Down => {
                    epoch.set(epoch.get() + 1);
                    Event::Down
                }
                Heard::Changed(text) => Event::Changed(Changed::read(&text)),
            });
        }))
    }

    async fn greet(&self) -> Result<(), Failure> {
        // Again when the service came or went while it was being greeted.
        while self.greeted.get() != Some(self.epoch.get()) {
            let epoch = self.epoch.get();
            let hello: Reply<Hello> =
                self.exchange("service.hello", json!({"client": self.name, "contract": envelope::VERSION})).await?;
            let profile = hello.result.profile;
            if profile != self.profile {
                return Err(Failure::new(
                    Code::Unreadable,
                    format!("the service answers for profile {profile:?}, not {:?}", self.profile),
                ));
            }
            self.greeted.set(Some(epoch));
        }
        Ok(())
    }

    async fn exchange<R: DeserializeOwned>(&self, method: &str, params: Value) -> Result<Reply<R>, Failure> {
        let id = self.next_id.get();
        self.next_id.set(id + 1);
        let request = envelope::request(id, method, params)?;
        match self.transport.call(request).await {
            Ok(text) => envelope::response(method, id, &text),
            Err(why) => {
                self.epoch.set(self.epoch.get() + 1);
                Err(Failure::new(Code::Transport, format!("{method}: {why}")))
            }
        }
    }
}

/// The directory as the contract can carry it. A request is JSON text, so a
/// directory whose name is not Unicode cannot be named and is not sent.
fn named(directory: &Path) -> Result<&str, Failure> {
    directory.to_str().ok_or_else(|| {
        Failure::new(Code::InvalidParams, format!("{} has a name that is not Unicode text", directory.display()))
    })
}
