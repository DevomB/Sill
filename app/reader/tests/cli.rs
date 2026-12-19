//! The standalone binary's documented command line is parsed before GTK sees it.
use std::process::Command;

fn reader() -> Command {
    Command::new(env!("CARGO_BIN_EXE_sill-reader"))
}

#[test]
fn a_documented_launch_does_not_hand_positional_arguments_to_gio() {
    let output = reader()
        .args(["a_fixture0000", "dev-a"])
        .env("GDK_BACKEND", "headless")
        .output()
        .expect("the reader binary runs");
    let stderr = String::from_utf8_lossy(&output.stderr);
    assert!(!stderr.contains("can not open files"), "{stderr}");
}

#[test]
fn the_standalone_binary_reports_documented_usage() {
    let output = reader().output().expect("the reader binary runs");
    assert_eq!(output.status.code(), Some(2));
    assert_eq!(String::from_utf8_lossy(&output.stderr).trim(), "usage: sill-reader <article-id> [profile]");
}

#[test]
fn the_standalone_binary_rejects_a_malformed_article_id_before_starting_gtk() {
    let output = reader().args(["not-an-id"]).output().expect("the reader binary runs");
    assert_eq!(output.status.code(), Some(2));
    let stderr = String::from_utf8_lossy(&output.stderr);
    assert!(stderr.contains("not an article id: not-an-id"), "{stderr}");
    assert!(!stderr.contains("can not open files"), "{stderr}");
}

#[test]
fn the_standalone_binary_rejects_a_malformed_profile_before_starting_gtk() {
    let output = reader().args(["a_article1", "Bad Profile"]).output().expect("the reader binary runs");
    assert_eq!(output.status.code(), Some(2));
    let stderr = String::from_utf8_lossy(&output.stderr);
    assert!(stderr.contains("not a profile name: Bad Profile"), "{stderr}");
    assert!(!stderr.contains("can not open files"), "{stderr}");
}
