//! Sill's application shell: one single-instance window holding the reader,
//! the Library and search, and the five settings tabs.
//!
//! I/O and model work stay in the service; this crate only calls the service
//! client asynchronously and draws what it answers.

pub mod app;
pub mod format;
pub mod library;
pub mod service;
pub mod settings;
pub mod theme;
pub mod window;
