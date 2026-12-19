//! Parsing the standalone reader's command line.
//!
//! GTK applications consume positional arguments as file operands by default.
//! The reader's documented arguments are `<article-id> [profile]`, so parse
//! them before constructing `adw::Application` and run the application as
//! non-unique with no open/file handling.

use sill_client::bus;
use sill_client::doc::Id;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Cli {
    pub article: Id,
    pub profile: String,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum CliError {
    Usage,
    NotArticleId(String),
    NotProfile(String),
}

impl CliError {
    pub fn message(&self) -> String {
        match self {
            CliError::Usage => "usage: sill-reader <article-id> [profile]".to_owned(),
            CliError::NotArticleId(raw) => format!("not an article id: {raw}"),
            CliError::NotProfile(raw) => format!("not a profile name: {raw}"),
        }
    }
}

/// Parse arguments after argv[0]. Exactly one article id and an optional
/// profile are accepted; extra positional arguments and GTK-style options
/// are refused rather than handed to `adw::Application` as files.
pub fn parse<I, S>(args: I) -> Result<Cli, CliError>
where
    I: IntoIterator<Item = S>,
    S: AsRef<str>,
{
    let mut args = args.into_iter().map(|arg| arg.as_ref().to_owned());
    let Some(raw_article) = args.next() else {
        return Err(CliError::Usage);
    };
    let article = Id::parse(&raw_article).ok_or(CliError::NotArticleId(raw_article))?;
    let profile = match args.next() {
        Some(profile) => profile,
        None => String::new(),
    };
    if !bus::is_profile(&profile) {
        return Err(CliError::NotProfile(profile));
    }
    if args.next().is_some() {
        return Err(CliError::Usage);
    }
    Ok(Cli { article, profile })
}

/// GIO flags for a reader process that has already parsed its positional
/// arguments. Each launch is its own authoring/reader window; there are no
/// file operands left for GIO to open.
pub fn application_flags() -> gtk::gio::ApplicationFlags {
    gtk::gio::ApplicationFlags::NON_UNIQUE
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn documented_article_and_optional_profile_parse() {
        let parsed = parse(["a_article1"]).expect("article id");
        assert_eq!(parsed.article.as_str(), "a_article1");
        assert_eq!(parsed.profile, "");

        let parsed = parse(["a_article1", "dev-b"]).expect("article and profile");
        assert_eq!(parsed.article.as_str(), "a_article1");
        assert_eq!(parsed.profile, "dev-b");
    }

    #[test]
    fn malformed_or_extra_arguments_are_rejected_before_gtk() {
        assert_eq!(parse(Vec::<&str>::new()), Err(CliError::Usage));
        assert_eq!(parse(["not-an-id"]), Err(CliError::NotArticleId("not-an-id".to_owned())));
        assert_eq!(
            parse(["a_article1", "bad profile"]),
            Err(CliError::NotProfile("bad profile".to_owned()))
        );
        assert_eq!(parse(["a_article1", "dev-b", "extra"]), Err(CliError::Usage));
    }
}
