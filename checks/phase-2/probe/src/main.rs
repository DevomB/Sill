//! Drives the shared Rust client against a running service, one typed call per line read.
//!
//! Usage: `sill-qa-probe <bus address> <profile> [app|shelf]`
//!
//! Reads one JSON command per line on standard input and writes one JSON line for each: what
//! the typed client read, said field by field under the contract's own key names, so that the
//! check in Python can hold it against the raw answer it reads itself. A key that starts with
//! `_` is the probe's own: `_usable` is what `span::usable` makes of a match's spans, in bytes,
//! with null for a span the client drops, `_marked` is the text each of them marks, and
//! `_marks_dropped` and `_terms_dropped` count the spans of an article the client would not draw.
//! `cuts` and `scan` ask nothing of the service: they say where the client's span rule lets a span end.
//!
//! The bus address comes from the command line. The session bus of the environment is never opened.

use std::cell::RefCell;
use std::io::{BufRead, Write};
use std::rc::Rc;
use std::time::Duration;

use gio::glib;
use serde::Serialize;
use serde::de::DeserializeOwned;
use serde_json::{Value, json};
use sill_client::bus::{self, Caller, Session};
use sill_client::client::Event;
use sill_client::doc::*;
use sill_client::envelope::Code;
use sill_client::{Client, Failure, Reply, span};

fn j(value: impl Serialize) -> Value {
    serde_json::to_value(value).expect("plain data")
}

fn read<T: DeserializeOwned>(value: &Value, what: &str) -> Result<T, String> {
    serde_json::from_value(value.clone()).map_err(|error| format!("{what}: {error}"))
}

fn code(code: Code) -> &'static str {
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
        Code::Transport => "transport",
        Code::Unreadable => "unreadable",
    }
}

fn failed(failure: &Failure) -> Value {
    json!({"ok": false, "error": {
        "code": code(failure.code), "message": failure.message, "detail": failure.detail,
        "_invalid": failure.invalid_paths(),
    }})
}

fn said<T>(reply: Result<Reply<T>, Failure>, say: impl Fn(&T) -> Value) -> Value {
    match reply {
        Ok(reply) => json!({"ok": true, "rev": reply.rev, "seen": say(&reply.result)}),
        Err(failure) => failed(&failure),
    }
}

fn state(state: &ArticleState) -> Value {
    json!({
        "new": state.new, "seen": state.seen, "read": state.read, "kept": state.kept,
        "kept_at": j(&state.kept_at), "hidden": state.hidden,
    })
}

fn source(source: &Source) -> Value {
    json!({"name": source.name, "type": j(source.kind)})
}

fn why(why: &Why) -> Value {
    json!({"code": j(why.code), "text": why.text})
}

fn row(row: &Row) -> Value {
    json!({
        "position": row.position, "article_id": j(&row.article_id), "kind": j(row.kind),
        "topic": row.topic, "subject": row.subject, "neighbour_of": row.neighbour_of,
        "source": source(&row.source), "published_at": j(&row.published_at),
        "read_minutes": row.read_minutes, "access": j(row.access), "prepared": j(row.prepared),
        "headline_original": row.headline_original, "headline_rewritten": row.headline_rewritten,
        "summary": row.summary, "opening_lines": row.opening_lines, "why": why(&row.why),
        "state": state(&row.state),
    })
}

fn selection(selection: &Selection) -> Value {
    json!({
        "id": j(&selection.id), "origin": j(selection.origin), "created_at": j(&selection.created_at),
        "committed_at": j(&selection.committed_at), "rows": selection.rows.iter().map(row).collect::<Vec<_>>(),
    })
}

fn status(status: &Status) -> Value {
    let models: Vec<Value> = status
        .models
        .iter()
        .map(|model| {
            json!({
                "provider": j(model.provider), "model": model.model, "role": j(model.role),
                "state": j(model.state), "checked_at": j(&model.checked_at),
            })
        })
        .collect();
    json!({
        "state": j(status.state), "updating": status.updating, "offline": status.offline,
        "paused": status.paused, "summaries": j(status.summaries), "updated_at": j(&status.updated_at),
        "checked_at": j(&status.checked_at), "next_update_at": j(&status.next_update_at),
        "failed_update_at": j(&status.failed_update_at),
        "preparing": status.preparing.as_ref().map(|p| json!({"ready": p.ready, "total": p.total})),
        "calls": {
            "day": j(&status.calls.day), "used": status.calls.used, "limit": status.calls.limit,
            "by_provider": {"claude": status.calls.by_provider.claude, "codex": status.calls.by_provider.codex},
            "recent_per_update": status.calls.recent_per_update,
        },
        "models": models,
    })
}

fn shelf(shelf: &Shelf) -> Value {
    json!({
        "status": status(&shelf.status),
        "selection": shelf.selection.as_ref().map(selection),
        "pending": shelf.pending.as_ref().map(|p| json!({"selection_id": j(&p.selection_id), "ready_at": j(&p.ready_at)})),
        "first_launch": shelf.first_launch.as_ref().map(|f| json!({"interests": f.interests, "start_at_login": f.start_at_login})),
        "different": {
            "shown": shelf.different.shown, "enabled": shelf.different.enabled,
            "hint": j(shelf.different.hint), "saved_unread": shelf.different.saved_unread,
        },
    })
}

fn ranges(text: &str, spans: &[Span]) -> Vec<Value> {
    span::usable(text, spans).into_iter().map(|range| j(range.map(|range| [range.start, range.end]))).collect()
}

/// The text each span marks as the client would draw it, or null for a span the client drops.
fn marked(text: &str, spans: &[Span]) -> Vec<Value> {
    span::usable(text, spans).into_iter().map(|range| j(range.map(|range| &text[range]))).collect()
}

fn library(library: &Library) -> Value {
    let rows: Vec<Value> = library
        .rows
        .iter()
        .map(|row| {
            json!({
                "article_id": j(&row.article_id), "kind": j(row.kind), "topic": row.topic, "subject": row.subject,
                "source": source(&row.source), "published_at": j(&row.published_at), "access": j(row.access),
                "prepared": j(row.prepared), "headline": row.headline, "headline_is": j(row.headline_is),
                "kept": row.kept,
                "match": row.found.as_ref().map(|found| json!({
                    "field": j(found.field), "text": found.text, "spans": j(&found.spans),
                    "_usable": ranges(&found.text, &found.spans),
                    "_marked": marked(&found.text, &found.spans),
                })),
            })
        })
        .collect();
    json!({
        "view": j(library.view), "query": library.query, "count": library.count, "rows": rows,
        "next_cursor": library.next_cursor,
    })
}

fn pairs<T: Serialize>(named: &Named<T>) -> Vec<Value> {
    named.0.iter().map(|(name, value)| json!([name, j(value)])).collect()
}

fn settings(settings: &Settings) -> Value {
    json!({
        "interests": {
            "_topics_in_order": pairs(&settings.interests.topics),
            "neighbouring": j(settings.interests.neighbouring), "primers": j(settings.interests.primers),
            "show_why": settings.interests.show_why,
        },
        "level": {
            "_areas_in_order": pairs(&settings.level.areas), "math": j(&settings.level.math),
            "stretch": settings.level.stretch, "notes": j(settings.level.notes),
        },
        "updates": {
            "interval_hours": settings.updates.interval_hours, "articles": settings.updates.articles,
            "catch_up": settings.updates.catch_up, "swap": j(settings.updates.swap),
            "paused": settings.updates.paused,
        },
        "general": {
            "shelf_edge": j(settings.general.shelf_edge), "start_at_login": settings.general.start_at_login,
            "shortcut": settings.general.shortcut,
        },
        "advanced": {
            "call_limit": settings.advanced.call_limit,
            "full_text_retrieval": settings.advanced.full_text_retrieval,
            "prefer_free": settings.advanced.prefer_free,
        },
        "reader": {
            "appearance": j(settings.reader.appearance), "text_scale": settings.reader.text_scale,
            "notes_shown": settings.reader.notes_shown,
        },
    })
}

/// The text a block's spans count in, and its marks, for the blocks that carry one text.
fn prose(block: &Block) -> Option<(&str, &[Mark])> {
    match block {
        Block::Paragraph(prose) | Block::Quote(prose) => Some((prose.text.as_str(), prose.marks.as_slice())),
        Block::Heading { text, .. } | Block::Correction { text, .. } => Some((text.as_str(), &[])),
        _ => None,
    }
}

/// How many marks the client would not draw. The contract sorts the spans of one kind within
/// one block and lets marks of different types nest, so each type is read on its own.
fn dropped(text: &str, marks: &[Mark]) -> usize {
    let mut kinds: Vec<(std::mem::Discriminant<Mark>, Vec<Span>)> = Vec::new();
    for mark in marks {
        let Some(span) = mark.span() else { continue };
        let kind = std::mem::discriminant(mark);
        match kinds.iter_mut().find(|(known, _)| *known == kind) {
            Some((_, spans)) => spans.push(span),
            None => kinds.push((kind, vec![span])),
        }
    }
    kinds.iter().map(|(_, spans)| span::usable(text, spans).iter().filter(|range| range.is_none()).count()).sum()
}

fn article(article: &Article) -> Value {
    let mut marks_dropped = 0;
    for block in &article.body {
        match block {
            Block::List { items, .. } => {
                marks_dropped += items.iter().map(|item| dropped(&item.text, &item.marks)).sum::<usize>()
            }
            other => marks_dropped += prose(other).map_or(0, |(text, marks)| dropped(text, marks)),
        }
    }
    let terms_dropped = article.ai.as_ref().map_or(0, |ai| {
        ai.terms
            .iter()
            .filter(|term| {
                let text = article.body.get(term.block).and_then(prose).map(|(text, _)| text);
                text.is_none_or(|text| span::byte_range(text, term.span).is_none())
            })
            .count()
    });
    let ai = article.ai.as_ref().map(|ai| {
        json!({
            "written_by": {"provider": j(ai.written_by.provider), "model": ai.written_by.model},
            "written_at": j(&ai.written_at), "headline_rewritten": ai.headline_rewritten,
            "summary": ai.summary, "summary_basis": j(ai.summary_basis), "context": ai.context,
            "notes": ai.notes.iter().map(|note| json!({"key": j(&note.key), "term": note.term, "text": note.text})).collect::<Vec<_>>(),
            "terms": ai.terms.iter().map(|term| json!({"key": j(&term.key), "block": term.block, "span": j(term.span)})).collect::<Vec<_>>(),
        })
    });
    json!({
        "id": j(&article.id), "kind": j(article.kind), "topic": article.topic, "subject": article.subject,
        "neighbour_of": article.neighbour_of, "source": source(&article.source), "url": j(&article.url),
        "published_at": j(&article.published_at), "fetched_at": j(&article.fetched_at),
        "read_minutes": article.read_minutes, "headline_original": article.headline_original,
        "opening_lines": article.opening_lines, "access": j(article.access), "prepared": j(article.prepared),
        "ai": ai, "why": why(&article.why), "state": state(&article.state),
        "_blocks": article.body.len(),
        "_unknown_blocks": article.body.iter().filter(|block| matches!(block, Block::Unknown)).count(),
        "_alternatives": article.alternatives.len(), "_deeper": article.deeper.len(),
        "_marks_dropped": marks_dropped, "_terms_dropped": terms_dropped,
    })
}

fn chip(name: &str) -> Option<Chip> {
    Some(match name {
        "more_topic" => Chip::MoreTopic,
        "more_subject" => Chip::MoreSubject,
        "more_source" => Chip::MoreSource,
        "more_difficulty" => Chip::MoreDifficulty,
        "less_topic" => Chip::LessTopic,
        "less_subject" => Chip::LessSubject,
        "less_source" => Chip::LessSource,
        "too_basic" => Chip::TooBasic,
        "too_advanced" => Chip::TooAdvanced,
        _ => return None,
    })
}

/// A change to settings, written `[name, value]` or `[name, key, value]`.
fn change(written: &Value) -> Result<Change, String> {
    let parts = written.as_array().ok_or("a change is a list")?;
    let name = parts.first().and_then(Value::as_str).ok_or("a change starts with its name")?;
    let last = parts.last().expect("not empty");
    let key = || parts.get(1).and_then(Value::as_str).map(str::to_owned).ok_or("a key is missing".to_owned());
    Ok(match name {
        "topic" => Change::Topic(key()?, read(last, name)?),
        "neighbouring" => Change::Neighbouring(read(last, name)?),
        "primers" => Change::Primers(read(last, name)?),
        "show_why" => Change::ShowWhy(read(last, name)?),
        "area" => Change::Area(key()?, read(last, name)?),
        "math" => Change::Math(read(last, name)?),
        "stretch" => Change::Stretch(read(last, name)?),
        "notes" => Change::Notes(read(last, name)?),
        "interval_hours" => Change::IntervalHours(read(last, name)?),
        "articles" => Change::Articles(read(last, name)?),
        "catch_up" => Change::CatchUp(read(last, name)?),
        "swap" => Change::Swap(read(last, name)?),
        "paused" => Change::Paused(read(last, name)?),
        "shelf_edge" => Change::ShelfEdge(read(last, name)?),
        "start_at_login" => Change::StartAtLogin(read(last, name)?),
        "shortcut" => Change::Shortcut(read(last, name)?),
        "call_limit" => Change::CallLimit(read(last, name)?),
        "full_text_retrieval" => Change::FullTextRetrieval(read(last, name)?),
        "prefer_free" => Change::PreferFree(read(last, name)?),
        "appearance" => Change::Appearance(read(last, name)?),
        "text_scale" => Change::TextScale(read(last, name)?),
        "notes_shown" => Change::NotesShown(read(last, name)?),
        other => return Err(format!("no change is called {other}")),
    })
}

/// The positions, in code points, at which the client keeps a span that starts at the start of `text`.
fn cuts(text: &str) -> Vec<usize> {
    (1..text.chars().count()).filter(|&end| span::usable(text, &[(0, end)])[0].is_some()).collect()
}

fn unusable(message: impl Into<String>) -> Value {
    json!({"ok": false, "error": {"code": "probe", "message": message.into()}})
}

async fn step(client: &Client<Session>, command: &Value) -> Result<Value, String> {
    let id = |key: &str| -> Result<Id, String> {
        command[key].as_str().and_then(Id::parse).ok_or(format!("{key} is not an identifier"))
    };
    let flag = |key: &str| command[key].as_bool().ok_or(format!("{key} is not true or false"));
    Ok(match command["do"].as_str().ok_or("do is missing")? {
        "hello" => said(
            client.call::<Hello>("service.hello", json!({"client": "probe", "contract": 1})).await,
            |hello| json!({"contract": hello.contract, "service": hello.service, "profile": hello.profile}),
        ),
        "shelf" => said(client.shelf().await, shelf),
        "commit" => said(client.commit(&id("id")?, flag("asked")?).await, shelf),
        "mark_seen" => said(client.mark_seen(&id("id")?).await, |_| json!({})),
        "different" => said(client.different().await, shelf),
        "selection" => said(client.selection(&id("id")?).await, selection),
        "article" => said(client.article(&id("id")?).await, article),
        "keep" => said(
            client.keep(&id("id")?, flag("to")?).await,
            |marked| json!({"id": j(&marked.id), "state": state(&marked.state)}),
        ),
        "hide" => said(
            client.hide(&id("id")?, flag("to")?).await,
            |marked| json!({"id": j(&marked.id), "state": state(&marked.state)}),
        ),
        "opened" => said(client.opened(&id("id")?).await, |_| json!({})),
        "reached_end" => said(client.reached_end(&id("id")?).await, |_| json!({})),
        "feedback" => {
            let chip = command["chip"].as_str().and_then(chip).ok_or("chip is not one of the nine")?;
            said(client.feedback(&id("id")?, chip).await, |noted| {
                json!({
                    "feedback_id": j(&noted.feedback_id), "direction": j(noted.direction), "scope": j(noted.scope),
                    "detail": j(noted.detail), "name": noted.name,
                })
            })
        }
        "undo" => said(client.undo(&id("id")?).await, |_| json!({})),
        "library" => {
            let view: View = read(&command["view"], "view")?;
            let limit = command["limit"].as_u64().ok_or("limit is missing")? as u32;
            said(client.library(view, command["query"].as_str(), limit, command["cursor"].as_str()).await, library)
        }
        "settings" => said(client.settings().await, settings),
        "set" => {
            let changes = command["changes"].as_array().ok_or("changes is a list")?;
            let changes = changes.iter().map(change).collect::<Result<Vec<_>, _>>()?;
            said(client.set(&changes).await, settings)
        }
        // Where the client's span rule lets a span end. For each text: the positions, in code
        // points, at which `span::usable` keeps a span that starts at the start of the text.
        "cuts" => {
            let texts: Vec<String> = read(&command["texts"], "texts")?;
            json!({"ok": true, "seen": texts.iter().map(|text| cuts(text)).collect::<Vec<_>>()})
        }
        // The same for every scalar value there is. `around` lists pairs of a text before and a
        // text after; the answer is runs `[first, last, cuts]` of scalar values that follow one
        // another and have the same cuts in before + value + after, one list of cuts for each pair.
        "scan" => {
            let around: Vec<(String, String)> = read(&command["around"], "around")?;
            let mut runs: Vec<(u32, u32, Vec<Vec<usize>>)> = Vec::new();
            for value in (0..=u32::from(char::MAX)).filter_map(char::from_u32) {
                let seen: Vec<Vec<usize>> =
                    around.iter().map(|(before, after)| cuts(&format!("{before}{value}{after}"))).collect();
                let value = u32::from(value);
                match runs.last_mut() {
                    Some((_, last, same)) if *last + 1 == value && *same == seen => *last = value,
                    _ => runs.push((value, value, seen)),
                }
            }
            json!({"ok": true, "seen": runs})
        }
        // A method the typed client has no call for yet: the result comes back as it was read.
        "call" => {
            let method = command["method"].as_str().ok_or("method is missing")?;
            said(client.call::<Value>(method, command["params"].clone()).await, Value::clone)
        }
        other => return Err(format!("no command is called {other}")),
    })
}

fn told(event: &Event, watched: &[Id]) -> Value {
    match event {
        Event::Up => json!("up"),
        Event::Down => json!("down"),
        Event::Changed(changed) => json!({
            "rev": changed.rev, "shelf": changed.shelf, "status": changed.status,
            "settings": changed.settings, "library": changed.library,
            "articles": watched.iter().filter(|id| changed.article(id)).map(Id::as_str).collect::<Vec<_>>(),
        }),
    }
}

async fn run(address: String, profile: String, caller: Caller) -> Result<(), String> {
    let flags = gio::DBusConnectionFlags::AUTHENTICATION_CLIENT | gio::DBusConnectionFlags::MESSAGE_BUS_CONNECTION;
    let connection = gio::DBusConnection::for_address_sync(&address, flags, None, gio::Cancellable::NONE)
        .map_err(|error| format!("no connection to {address}: {}", error.message()))?;
    connection.set_exit_on_close(false);
    let client = bus::on(connection, caller, &profile).map_err(|failure| failure.message)?;
    let heard: Rc<RefCell<Vec<Value>>> = Rc::default();
    let mut watch = None;
    let mut out = std::io::stdout();
    for line in std::io::stdin().lock().lines() {
        let line = line.map_err(|error| error.to_string())?;
        if line.trim().is_empty() {
            continue;
        }
        let mut answer = match serde_json::from_str::<Value>(&line) {
            Err(error) => unusable(format!("not a command: {error}")),
            Ok(command) => match command["do"].as_str() {
                // Hears the service from here on. `articles` lists the ids each event is asked about.
                Some("watch") => {
                    let watched: Vec<Id> = command["articles"]
                        .as_array()
                        .into_iter()
                        .flatten()
                        .filter_map(|id| id.as_str().and_then(Id::parse))
                        .collect();
                    let heard = heard.clone();
                    watch = Some(client.watch(move |event| heard.borrow_mut().push(told(&event, &watched))));
                    json!({"ok": true})
                }
                Some("unwatch") => {
                    watch = None;
                    json!({"ok": true})
                }
                // Lets the main context run, so that events on their way are heard.
                Some("wait") => {
                    glib::timeout_future(Duration::from_millis(command["ms"].as_u64().unwrap_or(150))).await;
                    json!({"ok": true})
                }
                _ => step(&client, &command).await.unwrap_or_else(unusable),
            },
        };
        answer["heard"] = Value::Array(heard.borrow_mut().drain(..).collect());
        writeln!(out, "{answer}").and_then(|()| out.flush()).map_err(|error| error.to_string())?;
    }
    drop(watch);
    Ok(())
}

fn main() {
    let mut arguments = std::env::args().skip(1);
    let (Some(address), Some(profile)) = (arguments.next(), arguments.next()) else {
        eprintln!("usage: sill-qa-probe <bus address> <profile> [app|shelf]");
        std::process::exit(2);
    };
    let caller = match arguments.next().as_deref() {
        Some("shelf") => Caller::Shelf,
        _ => Caller::Application,
    };
    let context = glib::MainContext::new();
    let ended = context.with_thread_default(|| context.block_on(run(address, profile, caller)));
    match ended {
        Ok(Ok(())) => {}
        Ok(Err(message)) => {
            eprintln!("sill-qa-probe: {message}");
            std::process::exit(1);
        }
        Err(error) => {
            eprintln!("sill-qa-probe: {error}");
            std::process::exit(1);
        }
    }
}
