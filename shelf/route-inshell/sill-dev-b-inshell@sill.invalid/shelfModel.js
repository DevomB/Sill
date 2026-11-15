// What a shelf draws from one shelf document (contract/schema/shelf.json).
// Plain JavaScript with no imports, so the in-shell extension, the GTK
// stand-in and the vector test all run the same code.
//
// decodeShelf() reads only the fields a shelf uses and throws a 'bad_document'
// error on anything it could not draw, so a client never half-draws a document.

function fail(what) {
    throw Object.assign(new Error(`Shelf document: ${what}.`), {code: 'bad_document'});
}
function need(condition, what) {
    if (!condition)
        fail(what);
}
const isString = v => typeof v === 'string';
const isStringOrNull = v => v === null || isString(v);
const isObject = v => v !== null && typeof v === 'object' && !Array.isArray(v);

const STATES = ['first_launch', 'first_launch_offline', 'offline', 'summaries_off', 'processing_limit',
    'update_failed', 'preparing', 'new_selection_ready', 'no_new_articles', 'up_to_date'];
const MAX_ROWS = 8;

function decodeRow(row, index) {
    need(isObject(row), `row ${index} is not an object`);
    need(isString(row.article_id), `row ${index} has no article id`);
    need(isString(row.topic) && isObject(row.source) && isString(row.source.name),
        `row ${index} has no topic or source`);
    need(isString(row.headline_original), `row ${index} has no source headline`);
    need(isStringOrNull(row.headline_rewritten) && isStringOrNull(row.summary) &&
        isStringOrNull(row.opening_lines), `row ${index} has text of the wrong type`);
    need(['ready', 'waiting', 'none'].includes(row.prepared), `row ${index} has an unknown prepared value`);
    need(isObject(row.state) && typeof row.state.kept === 'boolean' && typeof row.state.new === 'boolean',
        `row ${index} has no state`);
    // AI text is drawn only when the service says it is ready. Otherwise the
    // row shows the source's own words and nothing is labelled AI.
    const written = row.prepared === 'ready' && row.headline_rewritten !== null;
    return {
        articleId: row.article_id,
        topic: row.topic,
        sourceName: row.source.name,
        headline: written ? row.headline_rewritten : row.headline_original,
        written,
        waiting: row.prepared === 'waiting',
        detail: written ? row.summary : row.opening_lines,
        kept: row.state.kept,
        isNew: row.state.new,
    };
}

export function decodeShelf(doc) {
    need(isObject(doc), 'not an object');
    need(isObject(doc.status) && STATES.includes(doc.status.state), 'unknown status');
    need(doc.selection === null || isObject(doc.selection), 'selection of the wrong type');
    need(doc.pending === null || (isObject(doc.pending) && isString(doc.pending.selection_id)),
        'pending of the wrong type');
    need(doc.first_launch === null || isObject(doc.first_launch), 'first-launch block of the wrong type');
    let rows = [];
    if (doc.selection) {
        need(isString(doc.selection.id), 'selection has no id');
        need(Array.isArray(doc.selection.rows) && doc.selection.rows.length >= 1 &&
            doc.selection.rows.length <= MAX_ROWS, 'selection has no rows or too many');
        rows = doc.selection.rows.map(decodeRow);
    }
    return {
        state: doc.status.state,
        selectionId: doc.selection?.id ?? null,
        pendingId: doc.pending?.selection_id ?? null,
        firstLaunch: doc.first_launch !== null,
        rows,
    };
}
