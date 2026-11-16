"""Sill's background service.

Everything outside `dbus_transport` is standard-library Python and does not know which desktop it
runs on. `dbus_transport` is the one module that imports GLib.
"""

VERSION = "0.2.0"
CONTRACT = 1
