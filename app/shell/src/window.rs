//! The one application window. Reader, Library and Settings are pages of the
//! same window; Library and Settings return to the reader when closed.

use std::cell::{Cell, RefCell};
use std::rc::{Rc, Weak};

use adw::prelude::*;
use gtk::{Box as GtkBox, Orientation, Stack, StackTransitionType};
use sill_reader::motion;

use crate::library::LibraryView;
use crate::service::Service;
use crate::settings::{SettingsView, Tab};
use crate::theme::Theme;

/// What the shell needs from the reader page. The reader crate supplies this.
pub trait ReaderHost {
    /// The reader's root widget, added as the window's reader page.
    fn widget(&self) -> &gtk::Widget;
    /// Puts keyboard focus on the reader page.
    fn focus(&self);
    /// Shows an article. `selection` is the selection being stepped through,
    /// when the request named one; opening from Library passes the visible
    /// library rows as `nav` instead.
    fn open_article(&self, selection: Option<&str>, article: &str, nav: &[String]);
    /// Re-reads reader settings after the service reports a setting moved.
    fn reload_settings(&self);
}

pub struct Shell {
    pub window: adw::ApplicationWindow,
    stack: Stack,
    library: Rc<LibraryView>,
    settings: Rc<SettingsView>,
    reader: Option<Rc<dyn ReaderHost>>,
    closed: Rc<Cell<bool>>,
    current: RefCell<View>,
    settings_origin: Cell<View>,
    library_from_reader: Cell<bool>,
    reader_return_article: RefCell<Option<String>>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum View {
    Reader,
    Library,
    Settings,
}

impl Shell {
    pub fn new(
        app: &adw::Application,
        service: Rc<Service>,
        theme: Rc<Theme>,
        reader: Option<Rc<dyn ReaderHost>>,
    ) -> Rc<Shell> {
        let stack = Stack::new();
        // Pages replace each other without a transition in both motion modes.
        stack.set_transition_type(StackTransitionType::None);
        stack.set_hexpand(true);
        stack.set_vexpand(true);

        let reader_page = GtkBox::new(Orientation::Vertical, 0);
        reader_page.set_hexpand(true);
        reader_page.set_vexpand(true);
        if let Some(host) = &reader {
            let widget = host.widget();
            widget.set_hexpand(true);
            widget.set_vexpand(true);
            // The reader's BreakpointBin needs a minimum size of its own.
            widget.set_size_request(360, 400);
            reader_page.append(widget);
        }
        stack.add_named(&reader_page, Some("reader"));

        let current = RefCell::new(View::Reader);

        let window = adw::ApplicationWindow::builder()
            .application(app)
            .title("Sill")
            .default_width(1040)
            .default_height(760)
            .build();
        // One window chrome for every page. AdwApplicationWindow does not
        // allow gtk_window_set_titlebar(), so the toolbar view carries the
        // top bar. The pages keep their own content headers (Library title,
        // Settings tabs, Reader toolbar), while this bar owns the only close
        // control.
        let titlebar = adw::HeaderBar::new();
        titlebar.add_css_class("sill-titlebar");
        titlebar.set_show_start_title_buttons(false);
        titlebar.set_show_end_title_buttons(true);
        titlebar.set_decoration_layout(Some(":close"));
        let title = gtk::Label::new(Some("Sill"));
        title.add_css_class("sill-titlebar-title");
        titlebar.set_title_widget(Some(&title));
        let chrome = adw::ToolbarView::new();
        chrome.add_top_bar(&titlebar);
        chrome.set_content(Some(&stack));
        window.set_content(Some(&chrome));
        window.add_css_class("sill-window");
        let closed = Rc::new(Cell::new(false));
        {
            let closed = closed.clone();
            window.connect_close_request(move |_| {
                closed.set(true);
                gtk::glib::Propagation::Proceed
            });
        }

        let shell_slot: Rc<RefCell<Option<Weak<Shell>>>> = Rc::new(RefCell::new(None));
        let library = LibraryView::build(
            service.clone(),
            sill_client::doc::View::Kept,
            None,
            {
                let shell_slot = shell_slot.clone();
                move |article, nav| {
                    if let Some(shell) = shell_slot.borrow().as_ref().and_then(Weak::upgrade) {
                        shell.open_article_from_library(&article, &nav);
                    }
                }
            },
            {
                let shell_slot = shell_slot.clone();
                move || {
                    if let Some(shell) = shell_slot.borrow().as_ref().and_then(Weak::upgrade) {
                        shell.close_library();
                    }
                }
            },
        );
        stack.add_named(&library.root, Some("library"));

        let settings = SettingsView::build(
            service,
            Tab::Interests,
            {
                let shell_slot = shell_slot.clone();
                move || {
                    if let Some(shell) = shell_slot.borrow().as_ref().and_then(Weak::upgrade) {
                        shell.settings_closed();
                    }
                }
            },
            {
                let theme = theme.clone();
                let reader = reader.clone();
                move |appearance| {
                    theme.apply(appearance);
                    if let Some(reader) = &reader {
                        reader.reload_settings();
                    }
                }
            },
        );
        stack.add_named(&settings.root, Some("settings"));

        let shell = Rc::new(Shell {
            window,
            stack,
            library,
            settings,
            reader,
            closed,
            current,
            settings_origin: Cell::new(View::Reader),
            library_from_reader: Cell::new(false),
            reader_return_article: RefCell::new(None),
        });
        *shell_slot.borrow_mut() = Some(Rc::downgrade(&shell));
        {
            // Library rows use Pango markup for search hits; redraw them
            // with the new palette when the desktop colour scheme flips.
            let weak = Rc::downgrade(&shell);
            adw::StyleManager::default().connect_dark_notify(move |_| {
                if let Some(shell) = weak.upgrade() {
                    shell.library.restyle();
                }
            });
        }
        shell.apply_reduced_motion(motion::desktop_reduced_motion(motion::desktop_settings().as_ref()));
        shell.show_reader_or_library();
        shell
    }

    /// Applies desktop reduced motion to GTK's toolkit switch and to the
    /// shell pages that own scrolled windows.
    pub fn apply_reduced_motion(&self, reduced_motion: bool) {
        motion::sync_toolkit(reduced_motion);
        self.library.set_reduced_motion(reduced_motion);
        self.settings.set_reduced_motion(reduced_motion);
    }

    pub fn is_closed(&self) -> bool {
        self.closed.get()
    }

    fn show_reader_or_library(&self) {
        // A plain launch has no article intent. The design's suggested
        // behavior for that undefined case is the Library on Kept, not an
        // empty reader page.
        self.library_from_reader.set(false);
        self.stack.set_visible_child_name("library");
        *self.current.borrow_mut() = View::Library;
        self.library.focus_default(false);
    }

    pub fn activate(&self) {
        self.window.present();
    }

    /// Shows the reader page; false when no reader is attached.
    pub fn show_reader(&self) -> bool {
        if let Some(reader) = &self.reader {
            let changed = *self.current.borrow() != View::Reader;
            self.stack.set_visible_child_name("reader");
            *self.current.borrow_mut() = View::Reader;
            if changed {
                reader.focus();
            }
            true
        } else {
            false
        }
    }

    /// Closes the Library back to the reader when it was opened from it;
    /// otherwise closes the window so focus returns to the shelf.
    fn close_library(&self) {
        if self.library_from_reader.get() && self.show_reader() {
            self.window.present();
        } else {
            self.window.close();
        }
    }

    /// Routes the reader's close: back to Library with focus on the row it
    /// came from, or closing the window so focus returns to the shelf.
    pub fn reader_closed(&self) {
        if let Some(article) = self.reader_return_article.borrow_mut().take() {
            self.library_from_reader.set(false);
            self.stack.set_visible_child_name("library");
            *self.current.borrow_mut() = View::Library;
            if !self.library.focus_article(&article) {
                self.library.focus_default(false);
            }
            self.window.present();
        } else {
            self.window.close();
        }
    }

    pub fn show_library(&self, focus_search: bool) {
        let from = *self.current.borrow();
        if from != View::Settings {
            self.library_from_reader.set(from == View::Reader);
        }
        self.stack.set_visible_child_name("library");
        *self.current.borrow_mut() = View::Library;
        if focus_search {
            self.library.focus_default(true);
        } else if from == View::Reader {
            let article = self.reader_return_article.borrow().clone();
            if !article.as_deref().is_some_and(|article| self.library.focus_article(article)) {
                self.library.focus_default(false);
            }
        } else {
            self.library.focus_default(false);
        }
        self.window.present();
    }

    pub fn show_settings(&self, tab: Tab) {
        let origin = *self.current.borrow();
        if origin != View::Settings {
            self.settings_origin.set(origin);
        }
        self.stack.set_visible_child_name("settings");
        *self.current.borrow_mut() = View::Settings;
        self.settings.select_tab(tab);
        self.settings.focus_tab();
        self.window.present();
    }

    /// Closes Settings back to the page it was opened from, closing the
    /// window when there is no page beneath it so focus returns to the shelf.
    pub fn settings_closed(&self) {
        match self.settings_origin.get() {
            View::Library => self.show_library(false),
            View::Reader if self.show_reader() => self.window.present(),
            _ => self.window.close(),
        }
    }

    pub fn open_article(&self, selection: &str, article: &str) {
        if let Some(reader) = &self.reader {
            self.reader_return_article.borrow_mut().take();
            reader.open_article(Some(selection), article, &[]);
            self.show_reader();
            self.window.present();
        } else {
            // Until the reader page is attached, open the Library so the
            // requested article is still reachable from real data.
            self.show_library(false);
        }
    }

    fn open_article_from_library(&self, article: &str, nav: &[String]) {
        if let Some(reader) = &self.reader {
            *self.reader_return_article.borrow_mut() = Some(article.to_owned());
            reader.open_article(None, article, nav);
            self.show_reader();
            self.window.present();
        } else {
            self.show_library(false);
        }
    }

    pub fn refresh_views(&self) {
        self.library.refresh();
        self.settings.refresh();
    }
}
