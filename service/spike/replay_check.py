"""Drive the replay service over the session bus and validate every answer against the contract.

Usage: python3 -W ignore replay_check.py <path to service/spike> <path to contract>
"""
import json, os, subprocess, sys, time
sys.path.insert(0, sys.argv[1]); sys.path.insert(0, sys.argv[2])
import gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib
import core, serve_dbus, check

proc = subprocess.Popen([sys.executable, "-W", "ignore", os.path.join(sys.argv[1], "serve_dbus.py"), "--replay"],
                        stdout=subprocess.PIPE, text=True, env=dict(os.environ, SILL_PROFILE="dev-a"))
assert proc.stdout.readline().startswith("ready")
conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
events = []
conn.signal_subscribe(core.bus_name(), serve_dbus.IFACE, "Changed", serve_dbus.PATH, None, 0,
                      lambda *a: events.append(json.loads(a[5].unpack()[1])))
def call(method, **params):
    req = {"v": 1, "id": 1, "method": method, "params": params}
    out = conn.call_sync(core.bus_name(), serve_dbus.PATH, serve_dbus.IFACE, "Call", GLib.Variant("(s)", (json.dumps(req),)),
                         GLib.VariantType("(s)"), Gio.DBusCallFlags.NO_AUTO_START, 3000, None).unpack()[0]
    resp = json.loads(out)
    problems = check.check_exchange({"request": req, "response": resp}) if method != "spike.state" else []
    return resp, problems
failures = 0
resp, problems = call("service.hello", client="replay-check", contract=1)
failures += bool(problems) or not resp["ok"] or resp["result"]["profile"] != "dev-a"
later, problems2 = call("service.hello", client="replay-check", contract=2); failures += bool(problems2) or later["ok"]
unnamed, _ = call("service.hello", contract=1); failures += unnamed["ok"]
print("hello:", resp.get("result"), "| contract 2:", later["error"]["code"], later["error"].get("detail"),
      "| no client:", unnamed["error"]["code"], "| problems", problems + problems2)
names = json.load(open(os.path.join(sys.argv[2], "vectors", "shelf.json")))["exchanges"]
for ex in names:
    if ex["request"]["method"] != "shelf.get": continue
    call("spike.state", name=ex["name"])
    resp, problems = call("shelf.get")
    same = resp["result"] == ex["response"]["result"]
    failures += bool(problems) or not same
    print(f"{'ok  ' if same and not problems else 'FAIL'} shelf state: {ex['name']} -> {resp['result']['status']['state']}")
call("spike.state", name="a written selection is waiting to be committed")
resp, problems = call("shelf.commit", selection_id="s_fixture0002"); failures += bool(problems) or not resp["ok"]
print("commit:", resp["ok"], "| again:", call("shelf.commit", selection_id="s_fixture0002")[0]["error"]["code"])
resp, problems = call("article.get", id="a_fixture0000"); failures += bool(problems)
print("article:", resp["ok"], "blocks", len(resp["result"]["body"]), "| problems", problems)
call("spike.state", name="up to date")
resp, _ = call("article.set", id="a_fixture0000", kept=True)
shelf, problems = call("shelf.get"); failures += bool(problems)
print("keep reaches the shelf row:", shelf["result"]["selection"]["rows"][0]["state"]["kept"])
ctx = GLib.MainContext.default(); end = time.time() + 1
while time.time() < end: ctx.iteration(False)
bad_events = [e for e in events if check.errors(e, {"$ref": "envelope.json#/$defs/event"})]
print(f"change events received: {len(events)}, invalid: {len(bad_events)}"); failures += bool(bad_events) or not events
proc.terminate(); print("service exit code:", proc.wait(timeout=5)); proc.stdout.close()
sys.exit(1 if failures else 0)
