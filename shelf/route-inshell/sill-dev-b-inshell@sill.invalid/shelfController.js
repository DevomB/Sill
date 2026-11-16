// The shelf's behaviour towards the service, with no toolkit code: read on
// start and on every change, decode, decide whether a waiting selection is
// shown now or held, and commit. The in-shell extension and the GTK stand-in
// both run this; a Rust shelf would implement the same few rules.
//
// host: {
//   inUse(): boolean    the pointer or keyboard focus is on the shelf, or a summary is open
//   draw(view, note)    view is null until the first document; note is {connected, held}
//   record(kind, detail)
// }
import GLib from 'gi://GLib';

import {ServiceClient} from './serviceClient.js';
import {decodeShelf} from './shelfModel.js';

export class ShelfController {
    constructor(profile, clientName, host) {
        this._profile = profile;
        this._host = host;
        this._clientName = clientName;
        this._view = null;
        this._heldId = null;     // a waiting selection the user has to ask for
        this._generation = 0;    // only the newest read may draw
        this._greeted = false;
        this._service = new ServiceClient(profile, {
            onAvailable: () => {
                host.record('service-available');
                this._greeted = false;
                this.load();
            },
            onUnavailable: () => {
                host.record('service-unavailable');
                this._generation++;
                // Keep what was read. The shelf does not blank a selection
                // because the service stopped, and it never starts the service.
                host.draw(this._view, {connected: false, held: false});
            },
            onChanged: event => {
                host.record('service-changed', {rev: event?.rev ?? null, topics: event?.topics ?? null});
                this.load();
            },
        });
    }

    start() {
        this._service.start();
    }

    stop() {
        this._generation++;
        this._service.stop();
    }

    get view() {
        return this._view;
    }

    // Startup, reconnect and every change event are this one path.
    async load() {
        const generation = ++this._generation;
        const started = GLib.get_monotonic_time();
        try {
            if (!this._greeted) {
                const {result} = await this._service.call('service.hello', {client: this._clientName, contract: 1});
                if (result.contract !== 1)
                    throw Object.assign(new Error('The service speaks another contract.'), {code: 'unsupported_version'});
                // The answer names the service's profile, so a development
                // shelf can tell it reached its own service and not another's.
                if (result.profile !== this._profile)
                    throw Object.assign(new Error('The service belongs to another profile.'), {code: 'wrong_profile'});
                this._greeted = true;
            }
            this._accept(generation, await this._service.call('shelf.get'), started, 'shelf.get');
        } catch (e) {
            if (generation === this._generation)
                this._host.record('shelf-load-failed', {code: e.code ?? 'client', message: e.message});
        }
    }

    // The user asked for the waiting selection.
    showPending() {
        if (this._view?.pendingId)
            this._commit(this._view.pendingId);
    }

    async _commit(selectionId) {
        const generation = ++this._generation;
        const started = GLib.get_monotonic_time();
        try {
            this._accept(generation, await this._service.call('shelf.commit', {selection_id: selectionId}),
                started, 'shelf.commit');
        } catch (e) {
            this._host.record('shelf-commit-failed', {code: e.code ?? 'client', message: e.message});
            if (e.code === 'not_pending') {
                this.load();   // it was committed elsewhere; read again
            } else if (this._view?.pendingId === selectionId) {
                // The selection is still waiting. Hold it and offer it, so a
                // failed commit never leaves it neither shown nor asked for.
                this._heldId = selectionId;
                this._host.draw(this._view, {connected: this._service.available, held: true});
            }
        }
    }

    _accept(generation, {rev, result, bytes}, started, method) {
        if (generation !== this._generation)
            return;   // a newer read is on its way
        const view = decodeShelf(result);
        this._view = view;
        if (view.pendingId === null)
            this._heldId = null;
        // A written selection is shown at once only when the shelf is not in
        // use. Otherwise it is held until the user asks, and it stays held
        // after the pointer leaves.
        const commitNow = view.pendingId !== null && view.pendingId !== this._heldId && !this._host.inUse();
        if (view.pendingId !== null && !commitNow)
            this._heldId = view.pendingId;
        this._host.draw(view, {connected: true, held: this._heldId !== null});
        this._host.record('shelf-shown', {
            method, rev, bytes, ms: Math.round((GLib.get_monotonic_time() - started) / 100) / 10,
            state: view.state, selection: view.selectionId, pending: view.pendingId,
            rows: view.rows.length, first: view.rows[0]?.headline ?? null,
            written: view.rows.filter(row => row.written).length,
            kept: view.rows.filter(row => row.kept).length,
            held: this._heldId !== null, commits: commitNow,
        });
        if (commitNow)
            this._commit(view.pendingId);
    }
}
