// Minimal client for the service spike's D-Bus transport. Plain Gio, so the
// same file runs inside GNOME Shell and inside a GTK process.
//
// Rules a shelf client keeps:
//  - It never starts the service: calls carry NO_AUTO_START and it only talks
//    while the bus name has an owner.
//  - Every call is asynchronous, has a timeout and can be cancelled. Nothing
//    here blocks, which matters most inside the compositor.
//  - A response larger than the shelf's bound is refused before it is parsed.
//  - A change event carries no content. The client re-reads.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

const APP_ID = 'invalid.sill.Sill';
const OBJECT_PATH = `/${APP_ID.replaceAll('.', '/')}/Service`;
const INTERFACE = `${APP_ID}.Service1`;
const TIMEOUT_MS = 2000;
const MAX_RESPONSE_BYTES = 64 * 1024;   // the contract's bound on everything a shelf reads
const REREAD_DELAY_MS = 100;

export function busName(profile) {
    const tail = profile.split('-').map(part => part[0].toUpperCase() + part.slice(1)).join('');
    return `${APP_ID}.Service${tail ? `.${tail}` : ''}`;
}

export class ServiceClient {
    // callbacks: onAvailable(), onUnavailable(), onChanged(event)
    constructor(profile, callbacks) {
        this._name = busName(profile);
        this._callbacks = callbacks;
        this._connection = null;
        this._cancellable = null;
        this._nextId = 1;
        this._watchId = 0;
        this._signalId = 0;
        this._rereadId = 0;
    }

    start() {
        this._watchId = Gio.bus_watch_name(Gio.BusType.SESSION, this._name,
            Gio.BusNameWatcherFlags.NONE,
            (connection, _name, owner) => {
                this._connection = connection;
                this._cancellable = new Gio.Cancellable();
                // Subscribe by unique name so a later owner cannot be confused with this one.
                this._signalId = connection.signal_subscribe(owner, INTERFACE, 'Changed', OBJECT_PATH,
                    null, Gio.DBusSignalFlags.NONE, (_c, _s, _p, _i, _sig, parameters) => {
                        const [, eventJson] = parameters.deepUnpack();
                        this._queueChanged(eventJson);
                    });
                this._callbacks.onAvailable?.();
            },
            () => {
                this._drop();
                this._callbacks.onUnavailable?.();
            });
    }

    stop() {
        if (this._watchId)
            Gio.bus_unwatch_name(this._watchId);
        this._watchId = 0;
        this._drop();
    }

    get available() {
        return this._connection !== null;
    }

    // Resolves with the result object, rejects with an Error whose .code is
    // the contract's error code, or 'transport' for anything below it.
    call(method, params = {}) {
        return new Promise((resolve, reject) => {
            if (!this._connection) {
                reject(Object.assign(new Error('The service is not running.'), {code: 'transport'}));
                return;
            }
            const request = JSON.stringify({v: 1, id: this._nextId++, method, params});
            this._connection.call(this._name, OBJECT_PATH, INTERFACE, 'Call',
                new GLib.Variant('(s)', [request]), new GLib.VariantType('(s)'),
                Gio.DBusCallFlags.NO_AUTO_START, TIMEOUT_MS, this._cancellable,
                (connection, result) => {
                    try {
                        // Size is checked on the wire value, before a JavaScript string exists.
                        const wire = connection.call_finish(result).get_child_value(0);
                        const bytes = wire.get_size() - 1;
                        if (bytes > MAX_RESPONSE_BYTES)
                            throw Object.assign(new Error('Response over the shelf bound.'), {code: 'too_large'});
                        let response = null;
                        try {
                            response = JSON.parse(wire.get_string()[0]);
                        } catch (e) {
                            // Falls through to the check below.
                        }
                        if (response === null || typeof response !== 'object')
                            throw Object.assign(new Error('Response is not a JSON object.'), {code: 'bad_response'});
                        if (response.v !== 1)
                            throw Object.assign(new Error('Unknown contract version.'), {code: 'unsupported_version'});
                        if (response.ok !== true) {
                            throw Object.assign(new Error(String(response.error?.message ?? 'No error given.')),
                                {code: String(response.error?.code ?? 'bad_response')});
                        }
                        if (response.result === null || typeof response.result !== 'object')
                            throw Object.assign(new Error('Response has no result.'), {code: 'bad_response'});
                        resolve({rev: response.rev, result: response.result, bytes});
                    } catch (e) {
                        // Anything GLib raised (no owner, timeout, cancelled) is the transport's.
                        reject(e instanceof GLib.Error
                            ? Object.assign(new Error(e.message), {code: 'transport'}) : e);
                    }
                });
        });
    }

    // Several changes in a burst become one re-read.
    _queueChanged(eventJson) {
        if (this._rereadId)
            return;
        this._rereadId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, REREAD_DELAY_MS, () => {
            this._rereadId = 0;
            let event = null;
            try {
                event = JSON.parse(eventJson);
            } catch (e) {
                // An unreadable event still means "something changed".
            }
            this._callbacks.onChanged?.(event);
            return GLib.SOURCE_REMOVE;
        });
    }

    _drop() {
        if (this._rereadId)
            GLib.source_remove(this._rereadId);
        this._rereadId = 0;
        this._cancellable?.cancel();
        this._cancellable = null;
        if (this._connection && this._signalId)
            this._connection.signal_unsubscribe(this._signalId);
        this._signalId = 0;
        this._connection = null;
    }
}
