//! Phase-1 feasibility spike for the Rust application. Throwaway code.
//!
//! It exists to answer four questions with running code: can a native GTK
//! reader draw margin notes beside the source's text, what does assistive
//! technology see, does a window stay responsive while the service is slow,
//! and what do the windows cost in memory. It is not the product's reader.
pub mod doc;
pub mod prose;
pub mod service;

use std::io::Write;

/// Appends one JSON line to SILL_TESTWIN_LOG, the log the shelf route tests read.
pub fn log_event(window: &str, mut event: serde_json::Value) {
    let Ok(path) = std::env::var("SILL_TESTWIN_LOG") else { return };
    event["win"] = window.into();
    if let Ok(mut file) = std::fs::OpenOptions::new().append(true).create(true).open(path) {
        let _ = writeln!(file, "{event}");
    }
}
