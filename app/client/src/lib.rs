//! What the application and the shelf window share: the contract's documents
//! (`contract/schema`), its span rule, its envelope and the calls to the
//! service over the session bus. Nothing here draws.
pub mod bus;
pub mod client;
pub mod doc;
pub mod envelope;
pub mod span;
#[cfg(test)]
mod tests;

pub use client::{Client, Transport};
pub use envelope::{Code, Failure, Reply};
