//! The shelf's private D-Bus name and the small handshake with the extension.
//!
//! The extension starts the shelf, waits until the shelf owns this name and
//! its window's process id matches the name's owner, then pins the window and
//! calls `Show`. The shelf never maps its window before that call. The
//! extension calls `Looked` when it accepts a click or shortcut as a user
//! look, and `FocusLost` when that confirmed focus leaves the shelf.
use std::rc::Rc;

use gtk::gio;
use gtk::gio::glib;

pub const SHELF_APP_ID: &str = "invalid.sill.Sill.Shelf";
pub const SHELF_PATH: &str = "/invalid/sill/Sill/Shelf";

pub const SHELF_XML: &str = r#"
<node>
  <interface name="invalid.sill.Sill.Shelf1">
    <method name="Show"/>
    <method name="Looked"/>
    <method name="FocusLost"/>
    <method name="Quit"/>
    <method name="Edge">
      <arg name="edge" type="s" direction="out"/>
    </method>
    <signal name="EdgeChanged">
      <arg name="edge" type="s"/>
    </signal>
  </interface>
</node>
"#;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Command {
    Show,
    Looked,
    FocusLost,
    Quit,
}

/// The shelf's application id and bus name for a profile:
/// `invalid.sill.Sill.Shelf` or `invalid.sill.Sill.Shelf.DevB`.
pub fn shelf_bus_name(profile: &str) -> Option<String> {
    if !sill_client::bus::is_profile(profile) {
        return None;
    }
    if profile.is_empty() {
        return Some(SHELF_APP_ID.to_owned());
    }
    let tail: String = profile.split('-').map(|part| part[..1].to_ascii_uppercase() + &part[1..]).collect();
    Some(format!("{SHELF_APP_ID}.{tail}"))
}

pub fn profile() -> String {
    std::env::var("SILL_PROFILE").unwrap_or_default()
}

/// Exports the shelf handshake object on `connection`.
pub fn register(
    connection: &gio::DBusConnection,
    handler: Rc<dyn Fn(Command)>,
    edge: Rc<dyn Fn() -> String>,
) -> Result<gio::RegistrationId, glib::Error> {
    let node = gio::DBusNodeInfo::for_xml(SHELF_XML)?;
    let interface = node.interfaces().into_iter().next().ok_or_else(|| {
        glib::Error::new(gio::DBusError::Failed, "the shelf interface XML described no interface")
    })?;
    connection
        .register_object(SHELF_PATH, &interface)
        .method_call(move |_connection, _sender, _path, _iface, method, _params, invocation| {
            match method {
                "Show" => {
                    handler(Command::Show);
                    invocation.return_value(None);
                }
                "Looked" => {
                    handler(Command::Looked);
                    invocation.return_value(None);
                }
                "FocusLost" => {
                    handler(Command::FocusLost);
                    invocation.return_value(None);
                }
                "Quit" => {
                    handler(Command::Quit);
                    invocation.return_value(None);
                }
                "Edge" => {
                    let value = edge();
                    if value != "left" && value != "right" {
                        invocation.return_error(
                            gio::DBusError::Failed,
                            "the shelf edge must be left or right",
                        );
                        return;
                    }
                    invocation.return_value(Some(&glib::Variant::from(value.as_str())));
                }
                _ => invocation.return_error(
                    gio::DBusError::UnknownMethod,
                    "unknown shelf handshake method",
                ),
            }
        })
        .build()
}
