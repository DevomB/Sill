//! The phase-3 reader view. The application or the shelf window embeds
//! [`ReaderPage`]; tests exercise the pure view model and prose renderer
//! without a display.
pub mod cli;
pub mod fonts;
pub mod model;
pub mod motion;
pub mod prose;
pub mod tokens;
pub mod view;

pub use fonts::install as install_fonts;
pub use view::{Callbacks, Open, ReaderPage};
