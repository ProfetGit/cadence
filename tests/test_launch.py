"""Starting, waking, closing and hanging, with real processes on a private bus.
Run: dbus-run-session -- python3 tests/test_launch.py"""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOME = tempfile.mkdtemp(prefix="cadence-launch-")
os.makedirs(HOME + "/config")
with open(HOME + "/config/settings.json", "w") as f:
    json.dump({"start_hidden": True, "restore_last": False}, f)
ENV = dict(os.environ, CADENCE_HOME=HOME, QT_QPA_PLATFORM="offscreen", PYTHONPATH=ROOT, XDG_CONFIG_HOME=HOME + "/xdg",
           QTWEBENGINE_CHROMIUM_FLAGS="--mute-audio --proxy-server=127.0.0.1:9")
ENV.pop("CADENCE_ALLOW_MULTI", None)
failures = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (" %s" % (extra,) if (extra and not cond) else ""), flush=True)
    if not cond:
        failures.append(name)


def launch(*args, wait=None):
    code = "import cadence.__main__ as m\n" + ("m.HANDOVER_SECONDS = %r\n" % wait if wait else "") + "m.main()"
    return subprocess.Popen([sys.executable, "-c", code, *args], env=ENV, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)


def ctl(*args):
    r = subprocess.run([sys.executable, "-m", "cadence", "ctl", *args], env=ENV, capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


def until(fn, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if fn():
            return True
        time.sleep(0.1)
    return False


check("ctl says when Cadence isn't running", ctl("status") == (1, "Cadence isn't running"), ctl("status"))

pair = [launch(), launch()]
check("two quick launches leave exactly one running",
      until(lambda: sum(p.poll() is None for p in pair) == 1) and sorted(p.returncode or 0 for p in pair) == [0, 0],
      [p.poll() for p in pair])
main = next(p for p in pair if p.poll() is None)
check("the survivor answers", until(lambda: ctl("status")[0] == 0))

code, out = ctl("status", "--format", "{nope}")
check("a bad --format is explained", code == 2 and "Fields:" in out, out)
for args in (("volume", "nan"), ("sleep", "nan"), ("sleep", "-5"), ("repeat", "sideways"), ("open", "https://example.com")):
    check("ctl %s is refused" % " ".join(args), ctl(*args)[0] == 2, ctl(*args))

third = launch("https://example.com/nope")
check("a launch with a useless link still hands over cleanly", third.wait(10) == 0)

main.send_signal(signal.SIGTERM)
again = launch()
try:
    code = main.wait(10)
except subprocess.TimeoutExpired:
    code = "still running"
check("logout / SIGTERM closes it cleanly", code == 0, (code, main.stderr.read()[-600:] if code != "still running" else ""))
check("reopening while it is still closing works", until(lambda: ctl("status")[0] == 0) and again.poll() is None)

again.send_signal(signal.SIGSTOP)
stuck = launch(wait=3)
code = stuck.wait(20)
check("a frozen instance is reported, not doubled", code == 1 and "isn't responding" in stuck.stderr.read(), code)
again.send_signal(signal.SIGCONT)
ctl("quit")
check("quit command exits", until(lambda: again.poll() == 0, 10), again.poll())

print("\n%d failure(s)" % len(failures))
for p in pair + [third, again, stuck]:
    if p.poll() is None:
        p.kill()
sys.exit(1 if failures else 0)
