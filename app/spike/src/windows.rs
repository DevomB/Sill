//! Stand-ins for the library and settings windows. They exist to show that the
//! shelf's actions reach the right window and to measure what each costs in
//! memory with libadwaita's own widgets. Rows and controls are placeholders.
use adw::prelude::*;
use gtk::glib;
use serde_json::json;
use sill_app_spike::log_event;

const SAVED_ROWS: u32 = 400;

/// The library: Kept and All saved, with a search field. `search` opens it on
/// All saved with the search field focused.
pub fn open_library(app: &adw::Application, search: bool) {
    let stack = adw::ViewStack::new();
    let mut entry = None;
    for (name, title, rows) in [("kept", "Kept", 12), ("all", "All saved", SAVED_ROWS)] {
        let model = gtk::StringList::new(&[]);
        for n in 0..rows {
            model.append(&format!("Placeholder saved article {n}"));
        }
        // GtkListView builds widgets only for the rows on screen.
        let factory = gtk::SignalListItemFactory::new();
        factory.connect_setup(|_, item| {
            let item = item.downcast_ref::<gtk::ListItem>().unwrap();
            item.set_child(Some(&gtk::Label::builder().xalign(0.0).margin_top(10).margin_bottom(10).margin_start(12).build()));
        });
        factory.connect_bind(|_, item| {
            let item = item.downcast_ref::<gtk::ListItem>().unwrap();
            let text = item.item().and_downcast::<gtk::StringObject>().unwrap().string();
            item.child().and_downcast::<gtk::Label>().unwrap().set_label(&text);
        });
        let list = gtk::ListView::new(Some(gtk::NoSelection::new(Some(model))), Some(factory));
        let page = gtk::Box::new(gtk::Orientation::Vertical, 0);
        if name == "all" {
            let field = gtk::SearchEntry::builder().margin_top(12).margin_bottom(12).margin_start(12).margin_end(12).build();
            page.append(&field);
            entry = Some(field);
        }
        page.append(&gtk::ScrolledWindow::builder().vexpand(true).child(&list).build());
        stack.add_titled(&page, Some(name), title);
    }
    let header = adw::HeaderBar::builder()
        .title_widget(&adw::ViewSwitcher::builder().stack(&stack).policy(adw::ViewSwitcherPolicy::Wide).build())
        .build();
    let view = adw::ToolbarView::new();
    view.add_top_bar(&header);
    view.set_content(Some(&stack));
    let window = adw::ApplicationWindow::builder()
        .application(app)
        .title("Sill library")
        .default_width(900)
        .default_height(700)
        .content(&view)
        .build();
    if search {
        stack.set_visible_child_name("all");
        entry.map(|field| field.grab_focus());
    }
    window.present();
    log_event("Library", json!({"ev": "presented", "search": search}));
}

/// Settings, opened on the tab the shelf asked for. The five tabs are the design's.
pub fn open_settings(app: &adw::Application, tab: &str) {
    let stack = adw::ViewStack::new();
    for (name, title) in
        [("interests", "Interests"), ("level", "Level"), ("updates", "Updates"), ("general", "General"), ("advanced", "Advanced")]
    {
        let group = adw::PreferencesGroup::builder().title(format!("Placeholder {title} controls")).build();
        group.add(&adw::SwitchRow::builder().title("Placeholder switch").build());
        group.add(&adw::SpinRow::with_range(1.0, 64.0, 1.0));
        group.add(&adw::ComboRow::builder().title("Placeholder choice").model(&gtk::StringList::new(&["One", "Two", "Three"])).build());
        let page = adw::PreferencesPage::new();
        page.add(&group);
        stack.add_titled(&page, Some(name), title);
    }
    stack.set_visible_child_name(tab);
    let header = adw::HeaderBar::builder()
        .title_widget(&adw::ViewSwitcher::builder().stack(&stack).policy(adw::ViewSwitcherPolicy::Wide).build())
        .build();
    let view = adw::ToolbarView::new();
    view.add_top_bar(&header);
    view.set_content(Some(&stack));
    let window = adw::ApplicationWindow::builder()
        .application(app)
        .title("Sill settings")
        .default_width(760)
        .default_height(620)
        .content(&view)
        .build();
    window.present();
    log_event("Settings", json!({"ev": "presented", "tab": stack.visible_child_name().map(|name: glib::GString| name.to_string())}));
}
