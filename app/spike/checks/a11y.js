// What assistive technology is told about a running application, read over
// AT-SPI the way a screen reader reads it.
//   gjs -m a11y.js <application name>            JSON tree on stdout
//   gjs -m a11y.js <application name> focused    the address of the link that has keyboard focus, if one has
// Run inside the nested test environment (shelf/dev/nested.sh env), with the
// accessibility bus started there (SILL_NESTED_A11Y=1).
import Atspi from 'gi://Atspi?version=2.0';

const [appName, command] = ARGV;
Atspi.init();
// An accessible implements several interfaces whose method names collide
// (Accessible.get_text and Text.get_text), so each is called by interface.
const as = (iface, node, method, ...args) => Atspi[iface].prototype[method].call(node, ...args);

function findApplication(name) {
    const desktop = Atspi.get_desktop(0);
    for (let i = 0; i < desktop.get_child_count(); i++) {
        const app = desktop.get_child_at_index(i);
        if (app?.get_name() === name)
            return app;
    }
    return null;
}

function describe(node) {
    const out = {role: node.get_role_name()};
    const name = node.get_name();
    if (name)
        out.name = name;
    const description = node.get_description();
    if (description)
        out.description = description;
    const attributes = node.get_attributes() ?? {};
    for (const key of ['level', 'tag', 'xml-roles']) {
        if (attributes[key] !== undefined)
            out[key] = attributes[key];
    }
    const states = node.get_state_set();
    const flags = ['FOCUSABLE', 'FOCUSED', 'SELECTABLE_TEXT', 'VISITED'].filter(s => states.contains(Atspi.StateType[s]));
    if (flags.length)
        out.states = flags;
    let content = '';
    if (node.get_text_iface()) {
        const length = as('Text', node, 'get_character_count');
        content = as('Text', node, 'get_text', 0, length);
        out.text = content.length > 90 ? `${content.slice(0, 90)}…` : content;
        out.characters = length;
    }
    if (node.get_hypertext_iface() && as('Hypertext', node, 'get_n_links') > 0) {
        // Offsets are in characters. GTK exposes each link as a child accessible
        // with no name of its own; its Hyperlink interface holds the range.
        const characters = Array.from(content);
        out.links = [];
        for (let i = 0; i < as('Hypertext', node, 'get_n_links'); i++) {
            const child = as('Hypertext', node, 'get_link', i);
            const link = child instanceof Atspi.Hyperlink ? child : child.get_hyperlink();
            const [start, end] = [link.get_start_index(), link.get_end_index()];
            out.links.push({text: characters.slice(start, end).join(''), start, end, uri: link.get_uri(0)});
        }
    }
    if (node.get_action_iface() && as('Action', node, 'get_n_actions') > 0) {
        out.actions = Array.from({length: as('Action', node, 'get_n_actions')},
            (_, i) => as('Action', node, 'get_action_name', i));
    }
    const relations = node.get_relation_set() ?? [];
    if (relations.length) {
        out.relations = relations.map(r => ({
            type: Atspi.RelationType[r.get_relation_type()] ?? r.get_relation_type(),
            targets: Array.from({length: r.get_n_targets()}, (_, i) => {
                const t = r.get_target(i);
                return `${t.get_role_name()}${t.get_name() ? `: ${t.get_name()}` : ''}`;
            }),
        }));
    }
    const children = [];
    for (let i = 0; i < node.get_child_count(); i++) {
        const child = node.get_child_at_index(i);
        if (child)
            children.push(describe(child));
    }
    if (children.length)
        out.children = children;
    return out;
}

const app = findApplication(appName);
if (!app) {
    const desktop = Atspi.get_desktop(0);
    const names = Array.from({length: desktop.get_child_count()}, (_, i) => desktop.get_child_at_index(i)?.get_name());
    printerr(`no application named ${appName} on the accessibility bus; found: ${JSON.stringify(names)}`);
    imports.system.exit(1);
}
// A link keeps its focused state after its text block loses focus, so the block is asked too.
function focusedLink(node) {
    const focused = n => n.get_state_set().contains(Atspi.StateType.FOCUSED);
    if (node.get_role_name() === 'link' && focused(node) && focused(node.get_parent()))
        return node.get_hyperlink()?.get_uri(0) ?? '';
    for (let i = 0; i < node.get_child_count(); i++) {
        const child = node.get_child_at_index(i);
        const uri = child && focusedLink(child);
        if (uri)
            return uri;
    }
    return '';
}

print(command === 'focused' ? focusedLink(app) : JSON.stringify(describe(app), null, 1));
