"""Idle memory of a Python process after importing each candidate dependency."""
import subprocess
import sys

CASES = {
    "bare interpreter": "pass",
    "sqlite3 + json": "import sqlite3, json; c=sqlite3.connect(':memory:'); c.execute('select 1')",
    "asyncio loop": "import asyncio, sqlite3, json; asyncio.new_event_loop()",
    "urllib + ssl ctx": "import urllib.request, ssl; ssl.create_default_context()",
    "xml + html parsers": "import xml.etree.ElementTree, html.parser, email.utils",
    "stdlib service set": "import asyncio, sqlite3, json, urllib.request, ssl, xml.etree.ElementTree, html.parser, hashlib, hmac, secrets, logging, subprocess; ssl.create_default_context(); asyncio.new_event_loop()",
    "gi Gio+GLib": "import gi; gi.require_version('Gio','2.0'); from gi.repository import Gio, GLib",
    "gi Gio + session bus": "import gi; gi.require_version('Gio','2.0'); from gi.repository import Gio, GLib; Gio.bus_get_sync(Gio.BusType.SESSION, None)",
    "gi Gio + Soup3": "import gi; gi.require_version('Gio','2.0'); gi.require_version('Soup','3.0'); from gi.repository import Gio, GLib, Soup; Soup.Session()",
    "dbus-python + gi loop": "import dbus, dbus.service, dbus.mainloop.glib; dbus.mainloop.glib.DBusGMainLoop(set_as_default=True); dbus.SessionBus()",
    "httpx client": "import httpx; httpx.Client()",
    "requests session": "import requests; requests.Session()",
}
TAIL = "\nimport sys; sys.path.insert(0, %r); import mem; print(mem.fmt(mem.rollup()))" % sys.path[0]

for name, code in CASES.items():
    vals = []
    for _ in range(3):
        r = subprocess.run([sys.executable, "-c", code + TAIL], capture_output=True, text=True)
        vals.append(r.stdout.strip() or ("ERR " + r.stderr.strip().splitlines()[-1]))
    print(f"{name:26s} {vals[1]}")
