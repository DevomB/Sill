// Print a result file written by run.sh and exit non-zero if a check failed.
//   gjs -m report.js <result.json>
import GLib from 'gi://GLib';

const result = JSON.parse(new TextDecoder().decode(GLib.file_get_contents(ARGV[0])[1]));
let failed = 0;
for (const c of result.checks) {
    if (c.kind === 'observation') {
        const value = c.pass === null ? 'n/a'
            : typeof c.pass === 'boolean' ? (c.pass ? 'yes' : 'no') : JSON.stringify(c.pass);
        print(`  NOTE  ${c.name}: ${value}${c.detail ? `  (${c.detail})` : ''}`);
        continue;
    }
    if (!c.pass)
        failed++;
    print(`  ${c.pass ? 'PASS' : 'FAIL'}  ${c.name}${c.pass || c.detail === undefined ? '' : `\n        got: ${JSON.stringify(c.detail)}`}`);
}
const total = result.checks.filter(c => c.kind === 'check').length;
print(`${result.route}: ${total - failed} of ${total} checks passed`);
imports.system.exit(failed ? 1 : 0);
