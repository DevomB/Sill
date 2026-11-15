// Dev-only test hook. See metadata.json. Loaded only by shelf/dev/nested.sh.
import GLib from 'gi://GLib';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

export default class SillDevDriver extends Extension {
    enable() {
        if (GLib.getenv('SILL_NESTED') !== '1') {
            console.warn('sill-dev-b-driver: not a nested test shell, doing nothing');
            return;
        }
        this._previous = global.context.unsafe_mode;
        global.context.unsafe_mode = true;
    }

    disable() {
        if (this._previous === undefined)
            return;
        global.context.unsafe_mode = this._previous;
        this._previous = undefined;
    }
}
