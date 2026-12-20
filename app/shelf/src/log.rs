//! Append-only test event log. File I/O runs on a small worker thread so the
//! GTK main thread never touches the filesystem for a test event.
use std::fs::OpenOptions;
use std::io::Write;
use std::path::PathBuf;
use std::sync::LazyLock;
use std::sync::mpsc::{Sender, channel};

use serde_json::Value;

static SENDER: LazyLock<Option<Sender<Value>>> = LazyLock::new(|| {
    let path = std::env::var_os("SILL_TESTWIN_LOG")?;
    let path = PathBuf::from(path);
    let (sender, receiver) = channel::<Value>();
    std::thread::Builder::new()
        .name("shelf-test-log".to_owned())
        .spawn(move || {
            let mut file = OpenOptions::new().create(true).append(true).open(path).ok();
            for mut event in receiver {
                if let Some(object) = event.as_object_mut() {
                    object.insert("win".to_owned(), Value::String("Shelf".to_owned()));
                }
                if let Some(file) = file.as_mut()
                    && let Ok(mut line) = serde_json::to_vec(&event)
                {
                    // One write keeps concurrent readers from seeing half a line.
                    line.push(b'\n');
                    let _ = file.write_all(&line);
                    let _ = file.flush();
                }
            }
        })
        .ok()?;
    Some(sender)
});

fn sender() -> Option<&'static Sender<Value>> {
    SENDER.as_ref()
}

/// Records one event. The detail object's fields are merged into the line.
pub fn event(name: &str, detail: Value) {
    let Some(sender) = sender() else { return };
    let mut line = serde_json::json!({"ev": name});
    if let (Some(target), Value::Object(detail)) = (line.as_object_mut(), detail) {
        for (key, value) in detail {
            target.insert(key, value);
        }
    }
    let _ = sender.send(line);
}
