#!/usr/bin/env -S ${HOME}/.local/share/ashlar/venv/bin/python
"""Rebuild the compiled parts of the Ashlar setup when they go stale.

Three things here are compiled against the system, and silently stop working
when it changes underneath them:

  border          patched rounded-corners effect (animated gradient border),
                  built against KWin + the installed rounded-corners package
  cursorfocus     kwin/cursor-focus, the "cursor follows focus" + popup-aware hover KWin plugin,
                  built against KWin's private API
  keymode         kwin/resize-mode, the Meta+R resize mode's keyboard-grab
                  plugin, built against KWin's private API
  profile-watch   tools/profile-watch, the small power-profile watcher the
                  battery saver runs (libsystemd; only its source matters)

Each has a stamp in ~/.local/state/ashlar/<name>.stamp: a hash of its
source (for the border: upstream commit + patch hash) plus the KWin package
version for the KWin plugins. A mismatch means "rebuild".

    ashlar-rebuild --check [--json]   report only (exit 0 ok, 2 rebuild needed)
    ashlar-rebuild                    rebuild whatever is stale
    ashlar-rebuild NAME...            rebuild these even if up to date
    ashlar-rebuild --auto             what ashlar-rebuild.service runs: rebuild
                                          stale parts, notify (log out and in to load
                                          rebuilt KWin plugins), then run ashlar-doctor
                                          and notify about new failures

A plugin built for an older KWin doesn't load, so after a KWin update the
corners/border would quietly fall back to the stock effect and cursor-follows-
focus would do nothing. Rebuilt KWin plugins are never reloaded live: the
running KWin is still the old one, and replacing loaded plugin code needs a new
login anyway.

A binary that exists without a stamp (built before this tool) is "adopted":
if it is newer than its sources and than the installed libkwin, its stamp is
written without building.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
HOME = Path.home()
LIBKWIN = Path("/usr/lib/libkwin.so.6")
PACKAGES = ("kwin", "kwin-effect-rounded-corners-git")


class BuildError(Exception):
    pass


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def sources_hash(paths: list[Path]) -> str:
    h = hashlib.sha256()
    for p in paths:
        h.update(p.name.encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()[:12]


def packages() -> dict:
    try:
        out = subprocess.run(["pacman", "-Q", *PACKAGES], capture_output=True, text=True).stdout
    except FileNotFoundError:
        # Not Arch: no rounded-corners package (the border is unavailable); KWin's own version still
        # keys the plugin stamps, so a KWin update still triggers a rebuild.
        try:
            v = subprocess.run(["kwin_wayland", "--version"], capture_output=True, text=True).stdout
        except FileNotFoundError:
            return {}
        m = re.search(r"\d+\.\d+(?:\.\d+)*", v)
        return {"kwin": m.group(0)} if m else {}
    return dict(line.split()[:2] for line in out.splitlines() if len(line.split()) >= 2)


def run(cmd: list[str], **kw) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        tail = (r.stderr or r.stdout).strip().splitlines()[-6:]
        raise BuildError(f"{Path(cmd[0]).name} failed: " + " | ".join(tail))


def install_atomic(built: Path, dest: Path) -> None:
    """Copy next to dest, then rename: a process that has the old file mapped keeps it."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name("." + dest.name + ".new")
    shutil.copyfile(built, tmp)
    tmp.chmod(0o755)
    os.replace(tmp, dest)


class Target:
    def __init__(self, name, label, installed, stamp, sources, kwin, want, build):
        self.name, self.label = name, label
        self.installed, self.stamp, self.sources = installed, stamp, sources
        self.kwin = kwin          # built against KWin: needs a new login to load a rebuild
        self._want, self.build = want, build

    def want(self, pkgs: dict) -> str | None:
        return self._want(self, pkgs)


def targets(home: Path = HOME, project: Path = PROJECT, libkwin: Path = LIBKWIN) -> list[Target]:
    state = home / ".local/state/ashlar"
    plugins = home / ".local/lib/qt6/plugins/kwin/effects/plugins"
    cache = home / ".cache/ashlar"
    patch = project / "rounded-corners/animated-gradient.patch"
    cf = project / "kwin/cursor-focus"
    km = project / "kwin/resize-mode"
    pw = project / "tools/profile-watch/ashlar-profile-watch.c"

    def border_want(t, pkgs):
        m = re.search(r"\.g([0-9a-f]+)-[0-9]+$", pkgs.get("kwin-effect-rounded-corners-git", ""))
        if not m or "kwin" not in pkgs:
            return None
        return f"{m.group(1)} kwin={pkgs['kwin']} patch={file_hash(patch)}"

    def border_build(pkgs):
        # The existing builder (clone at the package's commit, patch, build, install).
        run([str(project / "tools/build-animated-border"), "--no-reload"])

    def cf_want(t, pkgs):
        return f"src={sources_hash(t.sources)} kwin={pkgs['kwin']}" if "kwin" in pkgs else None

    def cf_build(pkgs):
        bdir = cache / "cursorfocus-build"
        run(["cmake", "-S", str(cf), "-B", str(bdir), "-Wno-dev", "-DCMAKE_BUILD_TYPE=Release",
             "-DBUILD_TESTING=OFF", f"-DCMAKE_INSTALL_PREFIX={home}/.local", "-DKDE_INSTALL_QTPLUGINDIR=lib/qt6/plugins"])
        run(["cmake", "--build", str(bdir), "--target", "ashlar_cursorfocus"])
        install_atomic(bdir / "bin/kwin/effects/plugins/ashlar_cursorfocus.so",
                       plugins / "ashlar_cursorfocus.so")

    def km_build(pkgs):
        bdir = cache / "keymode-build"
        run(["cmake", "-S", str(km), "-B", str(bdir), "-Wno-dev", "-DCMAKE_BUILD_TYPE=Release",
             "-DBUILD_TESTING=OFF", f"-DCMAKE_INSTALL_PREFIX={home}/.local", "-DKDE_INSTALL_QTPLUGINDIR=lib/qt6/plugins"])
        run(["cmake", "--build", str(bdir), "--target", "ashlar_keymode"])
        install_atomic(bdir / "bin/kwin/effects/plugins/ashlar_keymode.so", plugins / "ashlar_keymode.so")

    def pw_want(t, pkgs):
        return f"src={sources_hash(t.sources)}"

    def pw_build(pkgs):
        out = cache / "ashlar-profile-watch"
        out.parent.mkdir(parents=True, exist_ok=True)
        run(["cc", "-O2", "-Wall", "-o", str(out), str(pw), "-lsystemd"])
        install_atomic(out, home / ".local/lib/ashlar/ashlar-profile-watch")

    t = [
        Target("border", "animated border (rounded corners)", plugins / "kwin4_effect_shapecorners.so",
               state / "animated-border.stamp", [patch], True, border_want, border_build),
        Target("cursorfocus", "cursor follows focus + popup-aware hover", plugins / "ashlar_cursorfocus.so",
               state / "cursorfocus.stamp",
               [cf / "main.cpp", cf / "policy.h", cf / "hover.h", cf / "CMakeLists.txt", cf / "metadata.json"], True,
               cf_want, cf_build),
        Target("keymode", "resize mode keyboard grab", plugins / "ashlar_keymode.so",
               state / "keymode.stamp",
               [km / "main.cpp", km / "policy.h", km / "CMakeLists.txt", km / "metadata.json"], True, cf_want, km_build),
        Target("profile-watch", "battery-saver watcher", home / ".local/lib/ashlar/ashlar-profile-watch",
               state / "profile-watch.stamp", [pw], False, pw_want, pw_build),
    ]
    for x in t:
        x.libkwin = libkwin
    return t


def status(t: Target, pkgs: dict) -> dict:
    want = t.want(pkgs)
    have = t.stamp.read_text().strip() if t.stamp.exists() else None
    if want is None:
        state = "unavailable"
    elif not t.installed.exists():
        state = "missing"
    elif have == want:
        state = "ok"
    elif have is None and adoptable(t):
        state = "adopt"
    else:
        state = "stale"
    return {"name": t.name, "label": t.label, "state": state, "want": want, "have": have,
            "installed": str(t.installed), "kwin": t.kwin}


def adoptable(t: Target) -> bool:
    built = t.installed.stat().st_mtime
    if any(s.stat().st_mtime > built for s in t.sources):
        return False
    # ctime, not mtime: pacman keeps the package's build-time mtimes.
    return not t.kwin or built >= t.libkwin.stat().st_ctime


def write_stamp(t: Target, want: str) -> None:
    t.stamp.parent.mkdir(parents=True, exist_ok=True)
    t.stamp.write_text(want + "\n")


def update(ts: list[Target], pkgs: dict, force: tuple = ()) -> list[dict]:
    """Build stale targets (and those named in force). Returns one entry per build attempted."""
    done = []
    for t in ts:
        st = status(t, pkgs)
        if st["state"] == "unavailable":
            continue
        if st["state"] == "adopt" and t.name not in force:
            write_stamp(t, st["want"])
            continue
        if st["state"] == "ok" and t.name not in force:
            continue
        try:
            t.build(pkgs)
        except (BuildError, OSError) as e:
            done.append({"name": t.name, "label": t.label, "ok": False, "error": str(e), "relogin": t.kwin})
            continue
        write_stamp(t, st["want"])
        done.append({"name": t.name, "label": t.label, "ok": True, "relogin": t.kwin})
    return done


def notify_send(title: str, body: str, critical: bool) -> None:
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "--app-name=Ashlar",
                        "--icon=" + ("dialog-warning" if critical else "system-software-update"),
                        "--urgency=" + ("critical" if critical else "normal"), title, body], check=False)


def run_doctor() -> tuple[int, list[str]]:
    doctor = PROJECT / "tools/ashlar_doctor.py"
    r = subprocess.run([str(doctor), "--json"], capture_output=True, text=True)
    try:
        results = json.loads(r.stdout)["results"]
    except (ValueError, KeyError):
        return 1, [f"ashlar-doctor didn't run: {(r.stderr or r.stdout).strip()[:200]}"]
    return r.returncode, [f"{x['name']}: {x['message']}" for x in results if x["status"] == "fail"]


def auto(ts, pkgs, notify=notify_send, doctor=run_doctor, state_dir: Path | None = None) -> int:
    state_dir = state_dir or HOME / ".local/state/ashlar"
    code = 0
    done = update(ts, pkgs)
    good = [d for d in done if d["ok"]]
    bad = [d for d in done if not d["ok"]]
    if bad:
        code = 1
        notify("Ashlar: rebuild failed",
               "\n".join(f"{d['label']}: {d['error']}" for d in bad)
               + "\nRun ashlar-rebuild in a terminal for details.", True)
    if good:
        body = "Rebuilt: " + ", ".join(d["label"] for d in good) + f" (KWin {pkgs.get('kwin', '?')})."
        if any(d["relogin"] for d in good):
            body += "\nLog out and in to load them."
        notify("Ashlar: rebuilt after an update", body, False)

    doc_code, fails = doctor()
    seen_file = state_dir / "doctor-notified.json"
    try:
        seen = json.loads(seen_file.read_text()).get("fails", [])
    except (OSError, ValueError):
        seen = []
    if fails and sorted(fails) != sorted(seen):
        notify(f"Ashlar: {len(fails)} problem(s)",
               "\n".join(fails[:4]) + ("\n…" if len(fails) > 4 else "") + "\nRun ashlar-doctor for fixes.", True)
    state_dir.mkdir(parents=True, exist_ok=True)
    seen_file.write_text(json.dumps({"fails": sorted(fails)}) + "\n")
    if code or doc_code == 1:
        return 1
    return 2 if doc_code == 2 else 0


USAGE = """usage: ashlar-rebuild [--check [--json] | --auto | TARGET...]
  (no args)   rebuild every stale KWin plugin, install, no live reload
  TARGET...   force-rebuild the named targets
  --check     report each target's state; exit 2 if any is stale/missing
  --auto      what ashlar-rebuild.service runs after a KWin update
"""
KNOWN_FLAGS = {"--check", "--json", "--auto"}


def main(argv: list[str]) -> int:
    if "-h" in argv or "--help" in argv:
        print(USAGE + "targets: " + ", ".join(t.name for t in targets()))
        return 0
    bad = [a for a in argv if a.startswith("-") and a not in KNOWN_FLAGS]
    if bad:
        print("unknown option(s): " + " ".join(bad) + "\n" + USAGE, file=sys.stderr)
        return 2
    ts = targets()
    pkgs = packages()
    if "--check" in argv:
        rows = [status(t, pkgs) for t in ts]
        if "--json" in argv:
            print(json.dumps(rows, indent=1))
        else:
            for r in rows:
                print(f"{r['name']:14} {r['state']:11} {r['want'] or ''}")
        return 2 if any(r["state"] in ("stale", "missing") for r in rows) else 0
    if "--auto" in argv:
        return auto(ts, pkgs)
    names = tuple(a for a in argv if not a.startswith("-"))
    unknown = set(names) - {t.name for t in ts}
    if unknown:
        print("unknown target(s): " + ", ".join(sorted(unknown)) + "; known: " + ", ".join(t.name for t in ts))
        return 2
    done = update(ts, pkgs, force=names)
    for d in done:
        print(f"{d['name']}: " + ("rebuilt" if d["ok"] else "FAILED: " + d["error"]))
    if not done:
        print("everything is up to date")
    if any(d["ok"] and d["relogin"] for d in done):
        print("log out and in to load the rebuilt KWin plugin(s)")
    return 1 if any(not d["ok"] for d in done) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
