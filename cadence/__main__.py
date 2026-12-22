import argparse
import os
import signal
import sys
import time

from . import APP_NAME, DESKTOP_ID, BUS_NAME, BUS_PATH, __version__

CTL_COMMANDS = (
    "play pause toggle stop next prev like dislike shuffle repeat mute volume seek show hide window mini maximize "
    "lyrics settings reload search sleep open quit status"
).split()


def _call(method, args=None):
    from . import gdbus
    return gdbus.call_sync(BUS_NAME, BUS_PATH, "org.cadence.Cadence", method, args)


HANDOVER_SECONDS = 15


def _tell(message):
    """Startup problems must reach people who launched from a menu and have no terminal."""
    print(message, file=sys.stderr)
    try:
        from . import gdbus
        gdbus.call_sync(
            "org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications",
            "Notify", gdbus.Variant("(susssasa{sv}i)", (APP_NAME, 0, DESKTOP_ID, APP_NAME, message, [], {}, 8000)))
    except Exception:  # noqa: BLE001
        pass


def _wake(url, token):
    """Show the running instance. Falls back to Activate for one that predates Present."""
    from . import gdbus
    if url:
        _call("Open", gdbus.Variant("(s)", (url,)))
    try:
        _call("Present", gdbus.Variant("(s)", (token,)))
    except gdbus.Error as e:
        if not gdbus.remote_error(e).endswith("UnknownMethod"):
            raise
        _call("Activate")


def _become_primary(url, hidden) -> bool:
    """True if this process should start the app, False once a running instance has taken over.

    The name is claimed before the slow part of startup, so two quick launches can't both open the
    same browser profile. The owner may still be starting or closing, so keep trying for a while.
    """
    try:
        from . import gdbus
        gdbus.session_bus()
    except Exception:  # noqa: BLE001
        return True
    token = os.environ.get("XDG_ACTIVATION_TOKEN", "")
    deadline = time.monotonic() + HANDOVER_SECONDS
    while True:
        try:
            if gdbus.request_name(BUS_NAME):
                return True
            if hidden and not url:
                return False
            _wake(url, token)
            return False
        except gdbus.Error:
            if time.monotonic() > deadline:
                _tell("Cadence is already running but isn't responding. Close it from the system monitor and try again.")
                sys.exit(1)
            time.sleep(0.25)


def _ctl(argv) -> int:
    from .gdbus import Variant

    ap = argparse.ArgumentParser(prog="cadence ctl", description="Control a running Cadence.")
    ap.add_argument("command", choices=CTL_COMMANDS)
    ap.add_argument("arg", nargs="?", default="")
    ap.add_argument("--json", action="store_true", help="status as JSON")
    ap.add_argument("--format", help="status format, e.g. '{artist} - {title}'")
    ns = ap.parse_args(argv)
    try:
        if ns.command == "status":
            raw = _call("Status").unpack()[0]
            import json
            d = json.loads(raw)
            if ns.format:
                try:
                    print(ns.format.format_map({k: ("" if v is None else v) for k, v in d.items()}))
                except (KeyError, ValueError, IndexError, AttributeError) as e:
                    print("bad --format (%s). Fields: %s" % (e, ", ".join(sorted(d))), file=sys.stderr)
                    return 2
            elif ns.json:
                print(raw)
            else:
                print("%s: %s — %s" % (d["status"], d["title"], d["artist"]) if d["video_id"] else d["status"])
            return 0
        out = _call("Command", Variant("(ss)", (ns.command, ns.arg))).unpack()[0]
    except Exception as e:  # noqa: BLE001
        from . import gdbus
        if gdbus.remote_error(e).endswith(("ServiceUnknown", "NameHasNoOwner")):
            print("Cadence isn't running", file=sys.stderr)
        else:
            print("Cadence didn't answer (%s)" % str(e).split(":")[-1].strip(), file=sys.stderr)
        return 1
    if out != "ok":
        print(out)
    return 0 if not out.startswith("error") else 2


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "ctl":
        sys.exit(_ctl(argv[1:]))

    ap = argparse.ArgumentParser(prog="cadence", description="YouTube Music for Linux.")
    ap.add_argument("url", nargs="?", help="a music.youtube.com / youtube.com / youtu.be link to open")
    ap.add_argument("--hidden", action="store_true", help="start in the tray")
    ap.add_argument("--debug", action="store_true", help="verbose log, enables the Eval/Screenshot D-Bus calls")
    ap.add_argument("--version", action="version", version="%s %s" % (APP_NAME, __version__))
    ns, qt_args = ap.parse_known_args(argv)

    if not os.environ.get("CADENCE_ALLOW_MULTI") and not _become_primary(ns.url, ns.hidden):
        sys.exit(0)

    try:
        from PyQt6 import QtWebEngineWidgets  # noqa: F401  (must load before QApplication)
        from PyQt6.QtWidgets import QApplication, QMessageBox
        import gi  # noqa: F401
    except ImportError as e:
        _tell("Cadence can't start, a required package is missing: %s" % e)
        sys.exit(1)

    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "")
    app = QApplication([sys.argv[0]] + qt_args)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(DESKTOP_ID)
    app.setQuitOnLastWindowClosed(False)

    try:
        from .app import CadenceApp
        ctrl = CadenceApp(app, debug=ns.debug, hidden=ns.hidden, open_url=ns.url)
    except Exception as e:  # noqa: BLE001
        import logging
        logging.getLogger("cadence").critical("startup failed", exc_info=True)
        QMessageBox.critical(None, APP_NAME, "Cadence couldn't start.\n\n%s: %s" % (type(e).__name__, e))
        sys.exit(1)
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, lambda *_: ctrl.quit())
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
