//! The single-instance, D-Bus activatable application. Actions from the
//! shelf (`open-article`, `open-library`, `open-settings`) open or switch the
//! views of the one window; the service is reached asynchronously.

use std::cell::RefCell;
use std::rc::Rc;

use adw::prelude::*;
use gtk::glib;
use gtk::{gio, glib::VariantTy};
use sill_client::bus;
use sill_client::bus::Session;
use sill_client::client::Client;
use sill_client::doc::Id;
use sill_reader::{Callbacks, Open, ReaderPage, motion};

use crate::service::{self, Service};
use crate::settings::Tab;
use crate::theme::Theme;
use crate::window::{ReaderHost, Shell};

struct AppState {
    theme: Option<Rc<Theme>>,
    motion: Option<motion::Watcher>,
    service: Option<Rc<Service>>,
    shell: Option<Rc<Shell>>,
    pending: Vec<Intent>,
    register_wait: bool,
    held: Option<gio::ApplicationHoldGuard>,
    error: Option<String>,
    error_window: Option<adw::ApplicationWindow>,
}

enum Intent {
    Activate,
    OpenArticle(String, String),
    OpenLibrary(bool),
    OpenSettings(String),
    ReaderClosed,
    SettingsClosed,
}

/// The application id for a profile: the installed id, or the id with the
/// profile's parts appended (`dev-b` -> `invalid.sill.Sill.DevB`).
pub fn app_id(profile: &str) -> Option<String> {
    if !bus::is_profile(profile) {
        return None;
    }
    if profile.is_empty() {
        return Some(bus::APP_ID.to_owned());
    }
    let tail: String = profile.split('-').map(|part| part[..1].to_ascii_uppercase() + &part[1..]).collect();
    Some(format!("{}.{tail}", bus::APP_ID))
}

pub fn run() -> glib::ExitCode {
    let profile = std::env::var("SILL_PROFILE").unwrap_or_default();
    let Some(id) = app_id(&profile) else {
        eprintln!("refused: SILL_PROFILE is not a profile name.");
        return glib::ExitCode::FAILURE;
    };

    let app = adw::Application::builder().application_id(&id).build();
    let state = Rc::new(RefCell::new(AppState {
        theme: None,
        motion: None,
        service: None,
        shell: None,
        pending: Vec::new(),
        register_wait: false,
        held: None,
        error: None,
        error_window: None,
    }));

    {
        let state = state.clone();
        let profile = profile.clone();
        app.connect_startup(move |app| startup(app, &state, &profile));
    }
    {
        let state = state.clone();
        app.connect_activate(move |app| dispatch(app, &state, Intent::Activate));
    }
    app.run()
}

fn startup(app: &adw::Application, state: &Rc<RefCell<AppState>>, profile: &str) {
    // Keep the application alive while the service connection and the
    // window-creation step complete; the window takes over once it exists.
    state.borrow_mut().held = Some(app.hold());
    if let Some(settings) = gtk::Settings::default() {
        settings.set_gtk_label_select_on_focus(false);
    }
    let theme = Theme::install();
    state.borrow_mut().theme = Some(theme.clone());

    let weak_state = Rc::downgrade(state);
    let (watcher, reduced_motion) = motion::Watcher::watch(move |reduced| {
        let shell = weak_state.upgrade().and_then(|state| state.borrow().shell.clone());
        match shell {
            Some(shell) => shell.apply_reduced_motion(reduced),
            None => motion::sync_toolkit(reduced),
        }
    });
    motion::sync_toolkit(reduced_motion);
    state.borrow_mut().motion = Some(watcher);

    let article = gio::SimpleAction::new("open-article", Some(VariantTy::new("(ss)").unwrap()));
    {
        let weak = app.downgrade();
        let state = state.clone();
        article.connect_activate(move |_, target| {
            if let Some(app) = weak.upgrade()
                && let Some((selection, article)) = target.and_then(|target| target.get::<(String, String)>())
            {
                dispatch(&app, &state, Intent::OpenArticle(selection, article));
            }
        });
    }
    app.add_action(&article);

    let library = gio::SimpleAction::new("open-library", Some(VariantTy::BOOLEAN));
    {
        let weak = app.downgrade();
        let state = state.clone();
        library.connect_activate(move |_, target| {
            if let Some(app) = weak.upgrade() {
                dispatch(
                    &app,
                    &state,
                    Intent::OpenLibrary(target.and_then(|target| target.get::<bool>()).unwrap_or(false)),
                );
            }
        });
    }
    app.add_action(&library);

    let settings = gio::SimpleAction::new("open-settings", Some(VariantTy::STRING));
    {
        let weak = app.downgrade();
        let state = state.clone();
        settings.connect_activate(move |_, target| {
            if let Some(app) = weak.upgrade() {
                dispatch(
                    &app,
                    &state,
                    Intent::OpenSettings(target.and_then(|target| target.get::<String>()).unwrap_or_default()),
                );
            }
        });
    }
    app.add_action(&settings);

    let reader_closed = gio::SimpleAction::new("reader-closed", None);
    {
        let weak = app.downgrade();
        let state = state.clone();
        reader_closed.connect_activate(move |_, _| {
            if let Some(app) = weak.upgrade() {
                dispatch(&app, &state, Intent::ReaderClosed);
            }
        });
    }
    app.add_action(&reader_closed);

    let settings_closed = gio::SimpleAction::new("settings-closed", None);
    {
        let weak = app.downgrade();
        let state = state.clone();
        settings_closed.connect_activate(move |_, _| {
            if let Some(app) = weak.upgrade() {
                dispatch(&app, &state, Intent::SettingsClosed);
            }
        });
    }
    app.add_action(&settings_closed);

    let app_for_connect = app.clone();
    let state_for_connect = state.clone();
    let profile = profile.to_owned();
    glib::spawn_future_local(async move {
        let result = Service::connect(&profile).await;
        match result {
            Ok(service) => {
                let pending = {
                    let mut state = state_for_connect.borrow_mut();
                    state.service = Some(service);
                    state.error = None;
                    std::mem::take(&mut state.pending)
                };
                for intent in pending {
                    dispatch(&app_for_connect, &state_for_connect, intent);
                }
            }
            Err(failure) => {
                let message = service::explain(&failure);
                {
                    let mut guard = state_for_connect.borrow_mut();
                    guard.error = Some(message.clone());
                    guard.pending.clear();
                    guard.held.take();
                }
                show_error(&app_for_connect, &state_for_connect, &message);
            }
        }
    });
}

fn build_shell(app: &adw::Application, service: Rc<Service>, theme: Rc<Theme>) -> Rc<Shell> {
    let reader = make_reader(app, service.clone());
    Shell::new(app, service, theme, Some(reader))
}

fn dispatch(app: &adw::Application, original_state: &Rc<RefCell<AppState>>, intent: Intent) {
    if !app.is_registered() {
        original_state.borrow_mut().pending.push(intent);
        wait_until_registered(app, original_state);
        return;
    }
    let mut shell = {
        let mut state = original_state.borrow_mut();
        if state.shell.as_ref().is_some_and(|shell| shell.is_closed()) {
            state.shell = None;
        }
        if let Some(shell) = state.shell.clone() {
            Some(shell)
        } else if let Some(message) = state.error.clone() {
            drop(state);
            show_error(app, original_state, &message);
            return;
        } else {
            None
        }
    };
    if shell.is_none() {
        let (service, theme) = {
            let state = original_state.borrow();
            (state.service.clone(), state.theme.clone())
        };
        match (service, theme) {
            (Some(service), Some(theme)) => {
                // Created here, never inside `startup`: a window joins the
                // application only after the startup signal has finished.
                let built = build_shell(app, service, theme);
                {
                    let mut state = original_state.borrow_mut();
                    state.shell = Some(built.clone());
                    state.held.take();
                }
                shell = Some(built);
            }
            _ => {
                original_state.borrow_mut().pending.push(intent);
                return;
            }
        }
    }
    let Some(shell) = shell else { return };
    match intent {
        Intent::Activate => shell.activate(),
        Intent::OpenArticle(selection, article) => shell.open_article(&selection, &article),
        Intent::OpenLibrary(focus_search) => shell.show_library(focus_search),
        Intent::OpenSettings(name) => shell.show_settings(Tab::from_name(&name).unwrap_or(Tab::Interests)),
        Intent::ReaderClosed => shell.reader_closed(),
        Intent::SettingsClosed => shell.settings_closed(),
    }
}

/// GApplication's D-Bus registration can finish after `activate`; a window
/// may only join once the application is registered.
fn wait_until_registered(app: &adw::Application, state: &Rc<RefCell<AppState>>) {
    if state.borrow().register_wait {
        return;
    }
    state.borrow_mut().register_wait = true;
    let app = app.clone();
    let state = state.clone();
    glib::timeout_add_local(std::time::Duration::from_millis(10), move || {
        if !app.is_registered() {
            return glib::ControlFlow::Continue;
        }
        let pending = {
            let mut state = state.borrow_mut();
            state.register_wait = false;
            std::mem::take(&mut state.pending)
        };
        for intent in pending {
            dispatch(&app, &state, intent);
        }
        glib::ControlFlow::Break
    });
}

fn show_error(app: &adw::Application, state: &Rc<RefCell<AppState>>, message: &str) {
    {
        let state = state.borrow();
        if let Some(window) = &state.error_window {
            window.present();
            return;
        }
    }
    let label =
        gtk::Label::new(Some(&format!("{message}\n\nSill needs its background service to read saved articles.")));
    label.set_wrap(true);
    label.set_margin_top(24);
    label.set_margin_bottom(24);
    label.set_margin_start(24);
    label.set_margin_end(24);
    let window =
        adw::ApplicationWindow::builder().application(app).title("Sill").default_width(460).default_height(200).build();
    window.set_content(Some(&label));
    window.present();
    state.borrow_mut().error_window = Some(window);
}

struct ReaderHostImpl {
    page: ReaderPage,
    client: Rc<Client<Session>>,
}

impl ReaderHost for ReaderHostImpl {
    fn widget(&self) -> &gtk::Widget {
        self.page.widget().upcast_ref()
    }

    fn focus(&self) {
        self.page.focus();
    }

    fn reload_settings(&self) {
        self.page.reload_settings();
    }

    fn open_article(&self, selection: Option<&str>, article: &str, nav: &[String]) {
        let Some(article_id) = Id::parse(article) else {
            eprintln!("sill-shell: not an article id: {article}");
            return;
        };
        let Some(selection) = selection else {
            let ids: Vec<Id> = nav.iter().filter_map(|id| Id::parse(id)).collect();
            if let Some(index) = ids.iter().position(|id| id == &article_id) {
                self.page.open(Open { article: article_id, nav: ids, index, from_library: true });
            } else {
                self.page.open(Open::single(article_id, true));
            }
            return;
        };
        let Some(selection_id) = Id::parse(selection) else {
            eprintln!("sill-shell: not a selection id: {selection}");
            self.page.open(Open::single(article_id, false));
            return;
        };
        let client = self.client.clone();
        let page = self.page.clone();
        glib::spawn_future_local(async move {
            match client.selection(&selection_id).await {
                Ok(reply) => {
                    let ids: Vec<Id> = reply.result.rows.iter().map(|row| row.article_id.clone()).collect();
                    if let Some(index) = ids.iter().position(|id| id == &article_id) {
                        page.open(Open { article: article_id, nav: ids, index, from_library: false });
                    } else {
                        page.open(Open::single(article_id, false));
                    }
                }
                Err(failure) => {
                    eprintln!("sill-shell: selection {}: {}", failure.code_debug(), failure.message);
                    page.open(Open::single(article_id, false));
                }
            }
        });
    }
}

fn make_reader(app: &adw::Application, service: Rc<Service>) -> Rc<dyn ReaderHost> {
    let weak = app.downgrade();
    let callbacks = Callbacks {
        on_close: {
            let weak = weak.clone();
            Rc::new(move || {
                if let Some(app) = weak.upgrade() {
                    app.activate_action("reader-closed", None);
                }
            })
        },
        on_library: {
            let weak = weak.clone();
            Rc::new(move || {
                if let Some(app) = weak.upgrade() {
                    app.activate_action("open-library", Some(&glib::Variant::from(false)));
                }
            })
        },
        on_search: {
            let weak = weak.clone();
            Rc::new(move || {
                if let Some(app) = weak.upgrade() {
                    app.activate_action("open-library", Some(&glib::Variant::from(true)));
                }
            })
        },
    };
    let client = service.client();
    let page = ReaderPage::embedded(client.clone(), callbacks);
    Rc::new(ReaderHostImpl { page, client })
}

trait FailureLog {
    fn code_debug(&self) -> String;
}

impl FailureLog for sill_client::envelope::Failure {
    fn code_debug(&self) -> String {
        format!("{:?}", self.code)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_app_id_carries_a_development_profile() {
        assert_eq!(app_id("").as_deref(), Some("invalid.sill.Sill"));
        assert_eq!(app_id("dev-b").as_deref(), Some("invalid.sill.Sill.DevB"));
        assert_eq!(app_id("t9-x-0-zz").as_deref(), Some("invalid.sill.Sill.T9X0Zz"));
        assert_eq!(app_id("not_a_profile"), None);
    }
}
