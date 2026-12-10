#!/usr/bin/env python3
"""Install, upgrade or remove Ashlar for the current user (no sudo).

Run through ./install.sh and ./uninstall.sh at the top of a clone:

    ./install.sh [--dev] [--dry-run] [--no-border] [--no-build] [--yes] [-v]
    ./uninstall.sh [--purge] [--dry-run] [--yes]

Everything goes under ~/.local and ~/.config:

  ~/.local/share/ashlar/app/      runtime copy of the clone (tools/, themes/, kwin/, ...)
                                  (--dev: nothing is copied; commands point into the clone)
  ~/.local/share/ashlar/venv/     Python venv with jeepney (the helpers' shebangs use it)
  ~/.local/share/kwin/scripts|effects/ashlar-*   KWin scripts and JS effects (kpackagetool6)
  ~/.local/lib/qt6/plugins/       settings page (kcm_ashlar) and the compiled KWin plugins
  ~/.local/lib/ashlar/            battery-saver watcher
  ~/.local/bin/ashlar-*, ktheme   commands (symlinks into app/ or the clone)
  ~/.local/share/dbus-1/services/io.github.kal_thor.Ashlar.Helper.service
  ~/.config/plasma-workspace/env/ashlar.sh        QT_PLUGIN_PATH for the plugins above
  ~/.config/systemd/user/ashlar-*                 user units
  ~/.local/share/ashlar/install-manifest.json     what was installed (uninstall reads it)

Re-running is an upgrade: only what differs is touched. The running KWin is never
touched (no script reload, no reconfigure); new code loads at the next login.
User settings (kwinrc, shortcuts, Krohnkite) are not written by the installer.

Testing hooks (environment):
  ASHLAR_INSTALL_NO_SYSTEMCTL=1   don't call systemctl; enable/disable by writing the
                                  .wants symlinks directly (sandbox installs)
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import pwd
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
APP_MARKER = ".ashlar-app"          # file at the top of an installed app/ copy

# ~/.local/bin name -> file in the project
COMMANDS = {
    "ashlar-battery-saver": "tools/ashlar-battery-saver",
    "ashlar-doctor": "tools/ashlar_doctor.py",
    "ashlar-helper": "tools/ashlar-helper",
    "ashlar-login-order": "tools/ashlar-login-order",
    "ashlar-rebuild": "tools/ashlar_rebuild.py",
    "ashlar-reopen": "tools/ashlar-reopen",
    "ashlar-rules": "tools/ashlar_rules.py",
    "ashlar-theme-extras": "themes/theme-extras.py",
    "ashlar-themelib": "tools/ashlar_themelib.py",
    "ashlar-zen": "tools/ashlar_zen.py",
    "ashlar-krohnkite-guard": "tools/ashlar-krohnkite-guard",
    "ashlar-pad-monocle-key": "tools/ashlar-pad-monocle-key",
    "ashlar-keybinds": "tools/ashlar_keybinds.py",
    "ashlar-wallpaper-theme": "themes/ashlar-wallpaper-theme",
    "ashlar-aether-bridge": "themes/ashlar-aether-bridge",
    "ktheme": "themes/ktheme/ktheme.py",
}

# Units enabled on a first install. Every switch for them on the settings page defaults to
# on (System > Battery saver / Background helpers, Look > Theme changes elsewhere, and the
# page's Defaults button turns the battery saver on); ashlar-doctor warns when the rebuild
# watcher is off. ashlar-reopen does nothing until desktop memory has a list to reopen.
# They are enabled, not started: everything starts at the next login (the login-order fix
# reloads Krohnkite's config, which must not happen mid-session).
DEFAULT_ENABLED_UNITS = [
    "ashlar-rebuild.path", "ashlar-rebuild.service",
    "ashlar-krohnkite-guard.path", "ashlar-krohnkite-guard.service",
    "ashlar-theme-extras.path", "ashlar-theme-extras.service",
    "ashlar-battery-saver.service", "ashlar-login-order.service", "ashlar-reopen.service",
    "ashlar-keybinds-pending.service",
]
DBUS_NAME = "io.github.kal_thor.Ashlar.Helper.service"
DBUS_TEMPLATE = "tools/dbus/" + DBUS_NAME
ENV_TEXT = ("# Ashlar settings page: let System Settings find the locally built KCM (and our KWin effect builds).\n"
            'export QT_PLUGIN_PATH="$HOME/.local/lib/qt6/plugins${QT_PLUGIN_PATH:+:$QT_PLUGIN_PATH}"\n')
# relative to ~/.local
KCM_FILES = ["lib/qt6/plugins/plasma/kcms/systemsettings/kcm_ashlar.so", "share/applications/kcm_ashlar.desktop"]
PLUGIN_FILES = ["lib/qt6/plugins/kwin/effects/plugins/ashlar_cursorfocus.so",
                "lib/qt6/plugins/kwin/effects/plugins/ashlar_keymode.so",
                "lib/qt6/plugins/kwin/effects/plugins/kwin4_effect_shapecorners.so",
                "lib/ashlar/ashlar-profile-watch"]
STAMPS = ["animated-border.stamp", "cursorfocus.stamp", "keymode.stamp", "profile-watch.stamp", "kcm.stamp"]
REBUILD_TARGETS = ["border", "cursorfocus", "keymode", "profile-watch"]
JEEPNEY = "jeepney>=0.8,<1"

# What a copy install takes from the clone (paths relative to the project).
COPY_TOP = {"tools", "themes", "kwin", "rounded-corners", "LICENSE", "uninstall.sh"}   # app/VERSION is written
SKIP_DIRS = {".git", "__pycache__", "node_modules", "tests", "testdata", "live-test", "nested-test", "probe",
             "scratchpad-tests", "theme-test", "build"}
SKIP_DIR_GLOBS = ["build-*"]          # directories only: tools/build-animated-border is a file
SKIP_FILES = ["test_*.py", "test-*.py", "*live-test*.py", "*test*.cjs", "tst_*.qml", "*.md", "*.pyc",
              "live-*.js", ".gitignore"]

# Parts that need Krohnkite (told to the user when it is missing).
NEEDS_KROHNKITE = ("tiling itself, the scratchpad's tiling and Meta+M monocle, dwindle splits, Zen and smart-gap "
                   "overrides, the login-order fix and ashlar-krohnkite-guard")

# Distro package names for the preflight hints.
HINTS = {
    "arch": {"python": "python", "uv": "uv", "cmake": "cmake", "ninja": "ninja", "cxx": "base-devel",
             "ecm": "extra-cmake-modules", "qt": "qt6-base qt6-declarative",
             "kf": "kcmutils kconfig kcoreaddons ki18n kservice kglobalaccel kpackage", "kwin": "kwin",
             "epoxy": "libepoxy", "magick": "imagemagick", "ffmpeg": "ffmpeg", "qdbus6": "qt6-tools",
             "kpackagetool6": "kpackage", "notify-send": "libnotify", "libsystemd": "systemd-libs",
             "kconfig": "kconfig", "git": "git", "border": "kwin-effect-rounded-corners-git (AUR)",
             "vulkan": "vulkan-headers"},
    "fedora": {"python": "python3", "uv": "uv", "cmake": "cmake", "ninja": "ninja-build", "cxx": "gcc-c++",
               "ecm": "extra-cmake-modules", "qt": "qt6-qtbase-devel qt6-qtdeclarative-devel",
               "kf": "kf6-kcmutils-devel kf6-kconfig-devel kf6-kcoreaddons-devel kf6-ki18n-devel "
                     "kf6-kservice-devel kf6-kglobalaccel-devel kf6-kpackage-devel",
               "kwin": "kwin-devel", "epoxy": "libepoxy-devel", "magick": "ImageMagick",
               "ffmpeg": "ffmpeg-free (or ffmpeg from RPM Fusion)", "qdbus6": "qt6-qttools",
               "kpackagetool6": "kf6-kpackage", "notify-send": "libnotify", "libsystemd": "systemd-devel",
               "kconfig": "kf6-kconfig", "git": "git", "border": None, "vulkan": "vulkan-headers"},
    "debian": {"python": "python3 python3-venv", "uv": "uv (pipx install uv)", "cmake": "cmake",
               "ninja": "ninja-build", "cxx": "g++", "ecm": "extra-cmake-modules",
               "qt": "qt6-base-dev qt6-declarative-dev",
               "kf": "libkf6kcmutils-dev libkf6config-dev libkf6coreaddons-dev libkf6i18n-dev libkf6service-dev "
                     "libkf6globalaccel-dev libkf6package-dev",
               "kwin": "kwin-dev", "epoxy": "libepoxy-dev", "magick": "imagemagick (needs ImageMagick 7: `magick`)",
               "ffmpeg": "ffmpeg", "qdbus6": "qt6-tools-dev-tools", "kpackagetool6": "kpackagetool6",
               "notify-send": "libnotify-bin", "libsystemd": "libsystemd-dev pkg-config", "kconfig": "kf6-kconfig-bin",
               "git": "git", "border": None, "vulkan": "libvulkan-dev"},
    "suse": {"python": "python3", "uv": "uv", "cmake": "cmake", "ninja": "ninja", "cxx": "gcc-c++",
             "ecm": "kf6-extra-cmake-modules", "qt": "qt6-base-devel qt6-declarative-devel",
             "kf": "kf6-kcmutils-devel kf6-kconfig-devel kf6-kcoreaddons-devel kf6-ki18n-devel kf6-kservice-devel "
                   "kf6-kglobalaccel-devel kf6-kpackage-devel",
             "kwin": "kwin6-devel", "epoxy": "libepoxy-devel", "magick": "ImageMagick", "ffmpeg": "ffmpeg-7",
             "qdbus6": "qt6-tools-qdbus", "kpackagetool6": "kf6-kpackage", "notify-send": "libnotify-tools",
             "libsystemd": "systemd-devel", "kconfig": "kf6-kconfig", "git": "git", "border": None,
             "vulkan": "vulkan-headers"},
}

TIMEOUT_SHORT, TIMEOUT_PKG, TIMEOUT_VENV, TIMEOUT_BUILD = 20, 120, 600, 1800


def base_python() -> str:
    """The interpreter the helpers' venv is made from: the system Python even when the
    installer itself runs inside some other venv."""
    return getattr(sys, "_base_executable", None) or sys.executable


# ============================================================================ output

class Out:
    def __init__(self, stream=sys.stdout):
        self.stream = stream
        self.color = stream.isatty() and not os.environ.get("NO_COLOR")

    def _c(self, code, s):
        return f"\033[{code}m{s}\033[0m" if self.color else s

    def head(self, s):
        print(self._c("1", f"\n== {s}"), file=self.stream, flush=True)

    def ok(self, s):
        print(self._c("32", "  ok    ") + s, file=self.stream, flush=True)

    def info(self, s):
        print("        " + s, file=self.stream, flush=True)

    def act(self, s, dry):
        print(self._c("36", "  would " if dry else "  ->    ") + s, file=self.stream, flush=True)

    def warn(self, s):
        print(self._c("33", "  WARN  ") + s, file=self.stream, flush=True)

    def fail(self, s):
        print(self._c("31", "  FAIL  ") + s, file=self.stream, flush=True)


class StepError(Exception):
    def __init__(self, step, msg):
        super().__init__(f"{step}: {msg}")
        self.step = step


# ============================================================================ paths

class Paths:
    """Every location the installer touches, from HOME and the XDG variables."""

    def __init__(self, env=None):
        env = os.environ if env is None else env
        home = env.get("HOME") or ""
        if not home or not os.path.isabs(home) or os.path.realpath(home) == "/":
            raise SystemExit("HOME must be an absolute path other than /")
        self.home = Path(home)
        self.local = self.home / ".local"
        self.config = Path(env.get("XDG_CONFIG_HOME") or self.home / ".config")
        self.data = Path(env.get("XDG_DATA_HOME") or self.local / "share")
        self.cache = Path(env.get("XDG_CACHE_HOME") or self.home / ".cache")
        # The tools keep state in ~/.local/state/ashlar regardless of XDG_STATE_HOME.
        self.state = self.local / "state/ashlar"
        self.bin = self.local / "bin"
        self.share = self.data / "ashlar"
        self.app = self.share / "app"
        self.venv = self.share / "venv"
        self.manifest = self.share / "install-manifest.json"
        self.themes = self.share / "themes"
        self.scripts = self.data / "kwin/scripts"
        self.effects = self.data / "kwin/effects"
        self.units = self.config / "systemd/user"
        self.dbus = self.data / "dbus-1/services"
        self.envfile = self.config / "plasma-workspace/env/ashlar.sh"
        self.kwinrc = self.config / "kwinrc"
        self.cache_ashlar = self.cache / "ashlar"
        self.kcm_build = self.cache_ashlar / "build/kcm"
        self.libashlar = self.local / "lib/ashlar"
        self.roots = [self.local, self.home / ".config", self.home / ".cache"]

    def venv_python(self):
        return self.venv / "bin/python"


def inside_roots(p: Path, paths: Paths) -> bool:
    """True when p is strictly below ~/.local, ~/.config or ~/.cache and not one of the
    shared standard directories there (share, bin, lib, systemd/user, ...)."""
    p = Path(os.path.normpath(os.path.abspath(p)))
    protected = {Path(os.path.normpath(x)) for x in [
        *paths.roots, paths.local / "share", paths.local / "bin", paths.local / "lib", paths.local / "state",
        paths.local / "lib/qt6", paths.local / "lib/qt6/plugins", paths.data, paths.config, paths.cache,
        paths.units, paths.units.parent, paths.dbus, paths.scripts, paths.effects, paths.data / "kwin",
        paths.data / "applications", paths.data / "plasma", paths.data / "plasma/look-and-feel",
        paths.data / "color-schemes", paths.data / "konsole", paths.data / "wallpapers",
        paths.config / "plasma-workspace", paths.config / "plasma-workspace/env", paths.home]}
    if p in protected:
        return False
    for r in paths.roots:
        r = Path(os.path.normpath(r))
        if p != r and str(p).startswith(str(r) + os.sep):
            return True
    return False


def safe_remove(p: Path, paths: Paths) -> bool:
    """Remove a file, symlink or tree, but only inside the allowed roots. Returns True if removed."""
    if not str(p) or not inside_roots(p, paths):
        raise StepError("remove", f"refusing to remove {p}: outside ~/.local, ~/.config, ~/.cache")
    if p.is_symlink() or p.is_file():
        p.unlink()
        return True
    if p.is_dir():
        shutil.rmtree(p)
        return True
    return False


# ============================================================================ helpers

def run(cmd, step, timeout=TIMEOUT_SHORT, env=None, cwd=None, check=True):
    try:
        r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, timeout=timeout, env=env, cwd=cwd)
    except FileNotFoundError:
        raise StepError(step, f"{cmd[0]} not found")
    except subprocess.TimeoutExpired:
        raise StepError(step, f"timed out after {timeout}s: {shlex.join(map(str, cmd))}")
    if check and r.returncode != 0:
        tail = "\n".join((r.stderr.strip() or r.stdout.strip()).splitlines()[-12:])
        raise StepError(step, f"{shlex.join(map(str, cmd))} exited {r.returncode}\n{tail}")
    return r


def capture(cmd, timeout=TIMEOUT_SHORT, env=None):
    """stdout of a read-only probe, or None when it isn't there / fails."""
    try:
        r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, timeout=timeout, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def file_hash(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def same_file(a: Path, b: Path) -> bool:
    try:
        return (b.is_file() and not b.is_symlink() and a.stat().st_size == b.stat().st_size
                and a.read_bytes() == b.read_bytes()
                and (a.stat().st_mode & 0o111 != 0) == (b.stat().st_mode & 0o111 != 0))
    except OSError:
        return False


def version_string(src: Path = SRC) -> str:
    base = (src / "VERSION").read_text().strip() if (src / "VERSION").exists() else "0"
    if (src / ".git").exists():
        d = capture(["git", "-C", src, "describe", "--tags", "--always", "--dirty"])
        if d:
            return f"{base}+{d.strip()}"
    return base


def distro_family(os_release: str | None = None) -> str | None:
    if os_release is None:
        try:
            os_release = Path("/etc/os-release").read_text()
        except OSError:
            return None
    kv = dict(re.findall(r'^(\w+)="?([^"\n]*)"?', os_release, re.M))
    ids = (kv.get("ID", "") + " " + kv.get("ID_LIKE", "")).lower().split()
    for i in ids:
        if i in ("arch", "cachyos", "endeavouros", "manjaro"):
            return "arch"
        if i in ("fedora", "rhel"):
            return "fedora"
        if i in ("debian", "ubuntu"):
            return "debian"
        if i in ("suse", "opensuse") or i.startswith("opensuse"):
            return "suse"
    return None


def hint(key: str, fam: str | None) -> str:
    if fam and HINTS[fam].get(key):
        return f"install: {HINTS[fam][key]}"
    names = "; ".join(f"{f}: {h[key]}" for f, h in HINTS.items() if h.get(key))
    return f"packages: {names}" if names else ""


# ============================================================================ project inventory

def copy_file_list(src: Path = SRC) -> list[str]:
    """Project files (relative paths) that a copy install puts in app/."""
    files = None
    if (src / ".git").exists() and shutil.which("git"):
        out = capture(["git", "-C", src, "ls-files", "-co", "--exclude-standard"], timeout=30)
        if out is not None:
            files = [line for line in out.splitlines() if line]
    if files is None:
        files = []
        for root, dirs, names in os.walk(src):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not any(fnmatch.fnmatch(d, g) for g in SKIP_DIR_GLOBS)
                       and d not in ("private", "upstream", "docs")]
            rel = Path(root).relative_to(src)
            files += [str(rel / n) if str(rel) != "." else n for n in names]
    keep = []
    for rel in files:
        parts = Path(rel).parts
        if not parts or parts[0] not in COPY_TOP:
            continue
        if any(d in SKIP_DIRS or any(fnmatch.fnmatch(d, g) for g in SKIP_DIR_GLOBS) for d in parts[:-1]):
            continue
        name = parts[-1]
        if any(fnmatch.fnmatch(name, g) for g in SKIP_FILES):
            continue
        if parts[0] == "rounded-corners" and not name.endswith(".patch"):
            continue
        p = src / rel
        if not p.is_file() or p.is_symlink():
            continue
        keep.append(rel)
    return sorted(set(keep))


def kwin_packages(src: Path = SRC) -> list[dict]:
    """KWin scripts and JS effects: [{type, id, src}] from kwin/*/metadata.json with contents/."""
    out = []
    for meta in sorted((src / "kwin").glob("*/metadata.json")):
        d = meta.parent
        if not (d / "contents").is_dir():
            continue
        try:
            m = json.loads(meta.read_text())
        except ValueError:
            continue
        kind = m.get("KPackageStructure")
        pid = m.get("KPlugin", {}).get("Id")
        if kind in ("KWin/Script", "KWin/Effect") and pid:
            out.append({"type": kind, "id": pid, "src": d})
    return out


def package_files(d: Path) -> dict[str, Path]:
    """metadata.json + contents/** of a package dir (no caches), relative path -> file."""
    res = {}
    if (d / "metadata.json").is_file():
        res["metadata.json"] = d / "metadata.json"
    for p in sorted((d / "contents").rglob("*")) if (d / "contents").is_dir() else []:
        if p.is_file() and "__pycache__" not in p.parts and not p.name.endswith(".pyc"):
            res[str(p.relative_to(d))] = p
    return res


def package_differs(src: Path, installed: Path) -> bool:
    a, b = package_files(src), package_files(installed)
    if a.keys() != b.keys():
        return True
    return any(a[k].read_bytes() != b[k].read_bytes() for k in a)


def unit_sources(src: Path = SRC) -> dict[str, Path]:
    u = {p.name: p for p in sorted((src / "tools/systemd").glob("ashlar-*")) if p.suffix in (".service", ".path")}
    u.update({p.name: p for p in sorted((src / "themes").glob("ashlar-theme-extras.*"))
              if p.suffix in (".service", ".path")})
    return u


def wanted_by(unit_text: str) -> list[str]:
    targets, group = [], None
    for line in unit_text.splitlines():
        line = line.strip()
        if line.startswith("["):
            group = line
        elif group == "[Install]" and line.startswith("WantedBy="):
            targets += line.split("=", 1)[1].split()
    return targets


def dbus_service_text(template: str, bindir: Path) -> str:
    return template.replace("@BINDIR@", str(bindir))


def kcm_sources(src: Path = SRC) -> list[Path]:
    k = src / "kcm"
    return sorted([p for p in [k / "CMakeLists.txt", *k.glob("*.cpp"), *k.glob("*.h"), *k.glob("*.json"),
                               *(k / "ui").glob("*.qml")] if p.is_file()])


def kcm_stamp_value(src: Path = SRC) -> str:
    h = hashlib.sha256()
    for p in kcm_sources(src):
        h.update(str(p.relative_to(src)).encode() + b"\0" + p.read_bytes() + b"\0")
    return "src=" + h.hexdigest()[:12]


# ============================================================================ kwinrc

def clean_kwinrc(text: str) -> tuple[str, list[str]]:
    """Drop Ashlar's [Plugins] ashlar-*/ashlar_* keys and [Script-ashlar-*] / [Effect-ashlar_*] groups
    (including nested groups like [Script-ashlar-x][Sub]). Returns (new text, removed descriptions)."""
    out, removed = [], []
    group, drop = None, False
    for line in text.splitlines(keepends=True):
        m = re.match(r"^\[(.*)\]\s*$", line)
        if m:
            group = m.group(1)
            first = group.split("][", 1)[0]
            drop = first.startswith("Script-ashlar-") or first.startswith("Effect-ashlar_")
            if drop:
                removed.append(f"[{group}]")
                continue
            out.append(line)
            continue
        if drop:
            continue
        if group == "Plugins":
            k = line.split("=", 1)[0].strip()
            if "=" in line and re.match(r"^ashlar[-_].*Enabled$", k):
                removed.append(f"[Plugins] {k}")
                continue
        out.append(line)
    # collapse an emptied [Plugins] group and runs of blank lines left behind
    text2 = "".join(out)
    text2 = re.sub(r"\n{3,}", "\n\n", text2)
    return text2, removed


# ============================================================================ systemd

def real_home() -> str:
    try:
        return pwd.getpwuid(os.getuid()).pw_dir
    except KeyError:
        return ""


class Systemd:
    """systemctl --user, or a file-only stand-in for sandboxes (ASHLAR_INSTALL_NO_SYSTEMCTL=1)."""

    def __init__(self, paths: Paths, env=None):
        env = os.environ if env is None else env
        self.paths = paths
        self.simulate = env.get("ASHLAR_INSTALL_NO_SYSTEMCTL") == "1"
        self.mismatch = os.path.realpath(str(paths.home)) != os.path.realpath(real_home() or "/nonexistent")

    def guard(self, step):
        if not self.simulate and self.mismatch:
            raise StepError(step, "HOME is not your login home, so systemctl --user would act on the real "
                                  "session with the wrong paths. Set ASHLAR_INSTALL_NO_SYSTEMCTL=1 for sandbox installs.")

    def wants_links(self, unit: str) -> list[Path]:
        if not self.paths.units.is_dir():
            return []
        return [p for p in self.paths.units.glob(f"*.wants/{unit}") if p.is_symlink() or p.exists()]

    def is_enabled(self, unit: str) -> bool:
        if self.simulate or self.mismatch:
            return bool(self.wants_links(unit))
        r = capture(["systemctl", "--user", "is-enabled", unit])
        return r is not None and r.strip() in ("enabled", "enabled-runtime", "linked", "static")

    def daemon_reload(self):
        self.guard("units")
        if not self.simulate:
            run(["systemctl", "--user", "daemon-reload"], "units", timeout=60)

    def enable(self, units: list[str]):
        self.guard("units")
        if not self.simulate:
            run(["systemctl", "--user", "enable", *units], "units", timeout=60)
            return
        for u in units:
            for t in wanted_by((self.paths.units / u).read_text()):
                d = self.paths.units / f"{t}.wants"
                d.mkdir(parents=True, exist_ok=True)
                link = d / u
                if not link.is_symlink():
                    link.symlink_to(self.paths.units / u)

    def disable_stop(self, units: list[str]):
        self.guard("units")
        if not self.simulate:
            # --no-block: a oneshot that is running doesn't hold up the uninstall
            run(["systemctl", "--user", "disable", "--now", "--no-block", *units], "units", timeout=60, check=False)
            return
        for u in units:
            for link in self.wants_links(u):
                link.unlink()


# ============================================================================ preflight

class Preflight:
    def __init__(self, args, paths: Paths, out: Out, env=None):
        self.args, self.paths, self.out = args, paths, out
        self.env = os.environ if env is None else env
        self.fam = distro_family()
        self.hard: list[str] = []
        self.skipped: dict[str, str] = {}     # part -> why
        self.cap = {"kcm": False, "kwin_plugins": False, "border": False, "profile_watch": False,
                    "uv": False, "krohnkite": False, "ninja": False}
        self.kwin_version = None

    def need(self, ok, what, key, hard=True, lost=""):
        if ok:
            return True
        h = hint(key, self.fam)
        if hard:
            self.hard.append(what + (f" ({h})" if h else ""))
            self.out.fail(what + (f"\n        {h}" if h else ""))
        else:
            self.out.warn(what + (f": {lost}" if lost else "") + (f"\n        {h}" if h else ""))
        return False

    def run(self):
        o = self.out
        o.head("Preflight")
        if os.geteuid() == 0:
            self.hard.append("running as root")
            o.fail("Don't run the installer as root: Ashlar installs per user, under ~/.local and ~/.config.")
        # Plasma / KWin
        v = capture(["kwin_wayland", "--version"])
        m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", v or "")
        if m:
            self.kwin_version = m.group(0)
        if self.need(m is not None and m.group(1) == "6", f"KWin 6 (Plasma 6): found {self.kwin_version or 'none'}",
                     "kwin"):
            o.ok(f"KWin {self.kwin_version}")
            if (int(m.group(1)), int(m.group(2))) < (6, 8):
                o.warn("Ashlar is tested on Plasma 6.8; older 6.x versions may work")
        ps = capture(["plasmashell", "--version"], env={**self.env, "QT_QPA_PLATFORM": "offscreen",
                                                         "DBUS_SESSION_BUS_ADDRESS": "disabled:"})
        if ps:
            o.ok(ps.strip())
        elif shutil.which("plasmashell"):
            o.ok("plasmashell")
        else:
            o.warn("plasmashell not found: is this a Plasma desktop?")
        st = self.env.get("XDG_SESSION_TYPE", "")
        if st == "wayland":
            o.ok("Wayland session")
        else:
            o.warn(f"session type is '{st or 'unknown'}': Ashlar needs a Plasma *Wayland* session "
                   "(installing from here is fine; log into Plasma (Wayland) afterwards)")
        # Python
        if self.need(sys.version_info >= (3, 11), f"Python 3.11 or newer (running {sys.version.split()[0]})",
                     "python"):
            o.ok(f"Python {sys.version.split()[0]} ({base_python()})")
        self.cap["uv"] = bool(shutil.which("uv"))
        if self.cap["uv"]:
            o.ok("uv")
        else:
            has_venv = capture([sys.executable, "-c", "import venv, ensurepip"]) is not None
            self.need(has_venv, "uv, or Python's venv + ensurepip modules (for the helpers' venv)", "uv")
            if has_venv:
                o.ok("python -m venv (uv not found)")
        # runtime tools
        for tool, key, hard, lost in (
                ("kpackagetool6", "kpackagetool6", True, ""),
                ("qdbus6", "qdbus6", True, ""),
                ("kreadconfig6", "kconfig", False, "some helpers read settings with it"),
                ("kwriteconfig6", "kconfig", False, "some helpers write settings with it"),
                ("notify-send", "notify-send", False, "no desktop notifications from the helpers"),
                ("magick", "magick", False, "the theme tools can't build themes from pictures"),
                ("ffmpeg", "ffmpeg", False, "no themes from videos / video wallpapers")):
            if self.need(bool(shutil.which(tool)), f"{tool} not found", key, hard=hard, lost=lost):
                o.ok(tool)
        # Krohnkite
        kk = [d for d in (self.paths.scripts / "krohnkite", Path("/usr/share/kwin/scripts/krohnkite"))
              if (d / "metadata.json").is_file()]
        if kk:
            try:
                ver = json.loads((kk[0] / "metadata.json").read_text()).get("KPlugin", {}).get("Version", "?")
            except ValueError:
                ver = "?"
            self.cap["krohnkite"] = True
            o.ok(f"Krohnkite {ver} ({kk[0]})")
        else:
            o.warn("Krohnkite (the tiling script) is not installed. Ashlar installs anyway, but these need it: "
                   f"{NEEDS_KROHNKITE}.\n        Install it from System Settings > Window Management > KWin Scripts "
                   "> Get New... (search \"Krohnkite\"),\n        or from source: "
                   "https://codeberg.org/anametologin/Krohnkite (`make pkg`, then "
                   "`kpackagetool6 --type=KWin/Script --install pkg`). Then log out and in.")
        # XDG
        if self.paths.data != self.paths.local / "share":
            o.warn(f"XDG_DATA_HOME is {self.paths.data}; Ashlar's tools look in ~/.local/share for their KWin "
                   "scripts. Unsetting it is safest.")
        self.build_checks()
        return not self.hard

    def build_checks(self):
        o, a = self.out, self.args
        if a.no_build:
            for part in ("settings page (KCM)", "cursor focus + resize-mode plugins", "animated border",
                         "battery-saver watcher (C)"):
                self.skipped[part] = "--no-build"
            o.info("--no-build: skipping the settings page and the compiled plugins")
            return
        cmake = bool(shutil.which("cmake"))
        cxx = next((c for c in ("c++", "g++", "clang++") if shutil.which(c)), None)
        self.cap["ninja"] = bool(shutil.which("ninja"))
        lost = "or rerun with --no-build to skip the settings page and the compiled plugins"
        ok = self.need(cmake, "cmake not found (" + lost + ")", "cmake")
        ok = self.need(cxx is not None, "C++ compiler not found (" + lost + ")", "cxx") and ok
        if self.cap["ninja"]:
            o.ok("ninja")
        else:
            o.warn("ninja not found: building with make (slower)\n        " + hint("ninja", self.fam))
        if not ok:
            return
        o.ok(f"cmake, {cxx}")
        probe = self.cmake_probe()
        if probe is None:
            self.need(False, "the CMake probe didn't run (" + lost + ")", "ecm")
            return
        ok = self.need(probe.get("ECM"), "extra-cmake-modules (ECM) not found (" + lost + ")", "ecm")
        ok = self.need(probe.get("Qt6"), "Qt 6 development files (Core Gui Quick DBus Widgets) not found ("
                       + lost + ")", "qt") and ok
        ok = self.need(probe.get("KF6"), "KF6 development files (" + ", ".join(probe.get("KF6_missing", [])
                                                                              or ["KCMUtils ..."]) + ") not found ("
                       + lost + ")", "kf") and ok
        if ok:
            self.cap["kcm"] = True
            o.ok("ECM, Qt 6 and KF6 development files (settings page can be built)")
        kwin_ok = probe.get("KWin") and probe.get("epoxy")
        if kwin_ok and ok:
            self.cap["kwin_plugins"] = True
            o.ok("KWin development files (cursor focus, resize mode)")
        else:
            missing = [x for x in ("KWin", "epoxy") if not probe.get(x)]
            # KWin 6.8.4+ pulls in Vulkan from its CMake config: without the headers
            # find_package(KWin) fails even though kwin's own files are there.
            vulkan_cause = not probe.get("KWin") and probe.get("Vulkan") is False
            what = ("Vulkan headers not found (KWin's CMake config needs them)" if vulkan_cause
                    else f"KWin development files not found ({', '.join(missing)})")
            self.need(False, what, "vulkan" if vulkan_cause else "kwin", hard=False,
                      lost="skipping the compiled KWin plugins and the animated border: no cursor-follows-focus / "
                           "popup-aware hover focus, the Meta+R resize mode loses its keyboard grab, and the focus "
                           "border stays the stock one")
            self.skipped["cursor focus + resize-mode plugins"] = "no KWin headers"
            self.skipped["animated border"] = "no KWin headers"
        # profile watcher: cc + libsystemd
        cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
        sd = capture(["pkg-config", "--exists", "libsystemd"]) is not None or Path(
            "/usr/include/systemd/sd-bus.h").exists()
        if cc and sd:
            self.cap["profile_watch"] = True
            o.ok("libsystemd (battery-saver watcher)")
        else:
            self.need(False, "libsystemd development files not found", "libsystemd", hard=False,
                      lost="the battery saver uses its Python watcher instead of the small C one")
            self.skipped["battery-saver watcher (C)"] = "no libsystemd headers"
        # border: Arch's kwin-effect-rounded-corners-git package + our patch
        if a.no_border:
            self.skipped["animated border"] = "--no-border"
            o.info("--no-border: the animated focus border is not built")
        elif self.cap["kwin_plugins"]:
            pac = shutil.which("pacman")
            pk = capture(["pacman", "-Q", "kwin-effect-rounded-corners-git"]) if pac else None
            if pk and shutil.which("git"):
                self.cap["border"] = True
                o.ok(f"rounded corners: {pk.strip()} (animated border can be built)")
            else:
                why = ("needs the kwin-effect-rounded-corners-git package (Arch/AUR; the patch is built at that "
                       "package's upstream commit)" if pac else
                       "is built against the Arch package kwin-effect-rounded-corners-git; not available on this "
                       "distro yet")
                o.warn(f"animated border skipped: it {why}. Everything else works; the border stays stock.")
                self.skipped["animated border"] = "rounded-corners package not installed"

    def cmake_probe(self):
        tmp = Path(tempfile.mkdtemp(prefix="ashlar-probe-", dir=os.environ.get("TMPDIR") or None))
        try:
            (tmp / "CMakeLists.txt").write_text(r"""
cmake_minimum_required(VERSION 3.20)
project(ashlar_probe LANGUAGES CXX)
find_package(ECM 6.0 QUIET NO_MODULE)
message(STATUS "PROBE ECM=${ECM_FOUND}")
if(NOT ECM_FOUND)
  return()
endif()
set(CMAKE_MODULE_PATH ${ECM_MODULE_PATH})
find_package(Qt6 QUIET COMPONENTS Core Gui Quick DBus Widgets)
message(STATUS "PROBE Qt6=${Qt6_FOUND}")
foreach(c KCMUtils Config CoreAddons I18n Service GlobalAccel Package)
  find_package(KF6${c} QUIET)
  message(STATUS "PROBE KF6${c}=${KF6${c}_FOUND}")
endforeach()
find_package(Vulkan QUIET)
message(STATUS "PROBE Vulkan=${Vulkan_FOUND}")
find_package(KWin QUIET)
message(STATUS "PROBE KWin=${KWin_FOUND}")
find_package(epoxy QUIET)
message(STATUS "PROBE epoxy=${epoxy_FOUND}")
""")
            r = subprocess.run(["cmake", "-S", str(tmp), "-B", str(tmp / "b"), "-Wno-dev"],
                               capture_output=True, text=True, timeout=120)
            vals = dict(re.findall(r"PROBE (\w+)=(\S*)", r.stdout))
            truth = {k: v.upper() in ("1", "TRUE", "ON", "YES") for k, v in vals.items()}
            kf = {k: v for k, v in truth.items() if k.startswith("KF6")}
            truth["KF6"] = bool(kf) and all(kf.values())
            truth["KF6_missing"] = [k for k, v in kf.items() if not v]
            return truth
        except (OSError, subprocess.TimeoutExpired):
            return None
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


# ============================================================================ install plan

class Action:
    def __init__(self, step, what, fn=None, book=False):
        self.step, self.what, self.fn, self.book = step, what, fn, book


class Installer:
    def __init__(self, args, paths: Paths, out: Out, src: Path = SRC, env=None, caps=None, skipped=None):
        self.args, self.paths, self.out, self.src = args, paths, out, src
        self.env = os.environ if env is None else env
        self.caps = caps or {}
        self.skipped = dict(skipped or {})
        self.sd = Systemd(paths, self.env)
        self.dev = bool(args.dev)
        self.project = src if self.dev else paths.app      # where commands / rebuild point after install
        self.actions: list[Action] = []
        self.unchanged: dict[str, int] = {}
        self.old = self.read_manifest()
        self.m = {"version": version_string(src), "mode": "dev" if self.dev else "copy", "source": str(src),
                  "project": str(self.project), "app_files": [], "files": [], "dirs": [], "symlinks": [],
                  "packages": [], "units": [], "enabled_units": [], "kcm_files": [], "plugins": [],
                  "backups": list(self.old.get("backups", [])), "skipped": {}}
        self.soft_failures: list[str] = []

    # ------------------------------------------------------------------ helpers
    def read_manifest(self):
        try:
            return json.loads(self.paths.manifest.read_text())
        except (OSError, ValueError):
            return {}

    def add(self, step, what, fn=None, book=False):
        self.actions.append(Action(step, what, fn, book))

    def same(self, step):
        self.unchanged[step] = self.unchanged.get(step, 0) + 1

    def backup(self, p: Path) -> Path:
        b = p.with_name(p.name + ".ashlar-bak-" + time.strftime("%Y%m%d-%H%M%S"))
        shutil.copy2(p, b, follow_symlinks=False)
        self.m["backups"].append(str(b))
        return b

    # ------------------------------------------------------------------ plan
    def plan(self):
        self.plan_app()
        self.plan_venv()
        self.plan_packages()
        self.plan_commands()
        self.plan_dbus_env()
        self.plan_units()
        self.plan_keybinds()
        self.plan_kcm()
        self.plan_rebuild()
        self.plan_obsolete()
        self.m["skipped"] = self.skipped
        self.m["created_dirs"] = self.created_dirs()
        self.add("manifest", f"write {self.paths.manifest}", self.write_manifest, book=True)

    def plan_app(self):
        p = self.paths
        if self.dev:
            if p.app.exists() and (p.app / APP_MARKER).exists():
                self.add("app", f"remove the copy install {p.app} (--dev uses the clone)",
                         lambda: safe_remove(p.app, p))
            return
        if os.path.realpath(self.src) == os.path.realpath(p.app):
            raise StepError("app", f"run the installer from a clone, not from {p.app}")
        files = copy_file_list(self.src)
        self.m["app_files"] = files
        self.m["dirs"].append(str(p.app))
        want = set(files)
        changed = [f for f in files if not same_file(self.src / f, p.app / f)]
        # Only files an earlier install copied are removed; anything else in app/ is left alone.
        stale = sorted(x for x in set(self.old.get("app_files", [])) - want
                       if (p.app / x).is_file() or (p.app / x).is_symlink())
        version = self.m["version"]
        ver_differs = not (p.app / "VERSION").exists() or (p.app / "VERSION").read_text().strip() != version
        if changed or stale or not (p.app / APP_MARKER).exists():
            def do():
                p.app.mkdir(parents=True, exist_ok=True)
                (p.app / APP_MARKER).write_text("Ashlar runtime copy, managed by install.sh; don't edit.\n")
                for f in changed:
                    dst = p.app / f
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    tmp = dst.with_name("." + dst.name + ".new")
                    shutil.copy2(self.src / f, tmp)
                    os.replace(tmp, dst)
                for f in stale:
                    safe_remove(p.app / f, p)
                # directories emptied by removed files
                for d in sorted({(p.app / f).parent for f in stale}, key=lambda x: -len(x.parts)):
                    while d != p.app and d.is_dir() and not any(d.iterdir()):
                        d.rmdir()
                        d = d.parent
            self.add("app", f"copy {len(changed)} file(s) to {p.app}" + (f", remove {len(stale)} stale" if stale
                                                                           else ""), do)
            if self.args.verbose:
                for f in changed[:200]:
                    self.out.info(f"  {f}")
        else:
            self.same("app")
        # VERSION in app/ carries the full version (with the git commit)
        if ver_differs:
            self.add("app", f"write {p.app / 'VERSION'} ({version})",
                     lambda: (p.app.mkdir(parents=True, exist_ok=True), (p.app / "VERSION").write_text(version + "\n")),
                     book=True)

    def plan_venv(self):
        p = self.paths
        self.m["dirs"].append(str(p.venv))
        py = p.venv_python()
        ok = py.exists() and capture([py, "-c", "import jeepney"]) is not None
        if ok:
            self.same("venv")
            return
        broken = py.exists() or p.venv.exists()

        def do():
            if broken:
                safe_remove(p.venv, p)
            p.venv.parent.mkdir(parents=True, exist_ok=True)
            if self.caps.get("uv", shutil.which("uv")):
                run(["uv", "venv", "--quiet", "--python", base_python(), p.venv], "venv", timeout=TIMEOUT_VENV)
                run(["uv", "pip", "install", "--quiet", "--python", py, JEEPNEY], "venv", timeout=TIMEOUT_VENV)
            else:
                run([base_python(), "-m", "venv", p.venv], "venv", timeout=TIMEOUT_VENV)
                run([py, "-m", "pip", "install", "--quiet", JEEPNEY], "venv", timeout=TIMEOUT_VENV)
            if capture([py, "-c", "import jeepney"]) is None:
                raise StepError("venv", "jeepney didn't install into the venv")
        self.add("venv", ("recreate the broken" if broken else "create the") + f" venv {p.venv} (+ jeepney)", do)

    def plan_packages(self):
        p = self.paths
        for pkg in kwin_packages(self.src):
            kind, pid, src = pkg["type"], pkg["id"], pkg["src"]
            dest = (p.scripts if kind == "KWin/Script" else p.effects) / pid
            self.m["packages"].append({"type": kind, "id": pid})
            if dest.is_dir() and not package_differs(src, dest):
                self.same("packages")
                continue
            mode = "--upgrade" if (dest / "metadata.json").exists() else "--install"

            def do(kind=kind, pid=pid, src=src, mode=mode):
                tmp = Path(tempfile.mkdtemp(prefix=f"ashlar-pkg-{pid}-", dir=os.environ.get("TMPDIR") or None))
                try:
                    shutil.copy2(src / "metadata.json", tmp / "metadata.json")
                    shutil.copytree(src / "contents", tmp / "contents",
                                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
                    env = dict(self.env)
                    env["XDG_DATA_HOME"] = str(p.data)
                    r = run(["kpackagetool6", f"--type={kind}", mode, tmp], "packages", timeout=TIMEOUT_PKG,
                            env=env, check=False)
                    if r.returncode != 0 and mode == "--install":   # half-installed leftovers: upgrade instead
                        r = run(["kpackagetool6", f"--type={kind}", "--upgrade", tmp], "packages",
                                timeout=TIMEOUT_PKG, env=env, check=False)
                    if r.returncode != 0:
                        raise StepError("packages", f"kpackagetool6 {mode} {pid} failed: "
                                        + (r.stderr or r.stdout).strip()[-400:])
                finally:
                    shutil.rmtree(tmp, ignore_errors=True)
            self.add("packages", f"kpackagetool6 --type={kind} {mode} {pid}", do)

    def plan_commands(self):
        p = self.paths
        for name, rel in COMMANDS.items():
            link = p.bin / name
            target = self.project / rel
            self.m["symlinks"].append(str(link))
            if not self.dev and not (self.src / rel).exists():
                raise StepError("commands", f"{rel} is missing from the source tree")
            if link.is_symlink() and os.readlink(link) == str(target):
                self.same("commands")
                continue
            exists = link.exists() or link.is_symlink()
            regular = exists and not link.is_symlink()

            def do(link=link, target=target, regular=regular, exists=exists):
                p.bin.mkdir(parents=True, exist_ok=True)
                if regular:
                    self.backup(link)
                if exists:
                    link.unlink()
                link.symlink_to(target)
            was = f" (was {os.readlink(link)})" if link.is_symlink() else (" (backing up the file there)" if regular
                                                                           else "")
            self.add("commands", f"ln -s {target} {link}{was}", do)

    def write_text_action(self, step, path: Path, text: str, mode=None):
        self.m["files"].append(str(path))
        if path.is_file() and not path.is_symlink() and path.read_text() == text:
            self.same(step)
            return
        exists = path.exists() or path.is_symlink()

        def do():
            path.parent.mkdir(parents=True, exist_ok=True)
            if exists:
                self.backup(path)
                path.unlink()
            path.write_text(text)
            if mode:
                path.chmod(mode)
        self.add(step, f"{'update' if exists else 'write'} {path}" + (" (old copy backed up)" if exists else ""), do)

    def plan_dbus_env(self):
        tmpl = (self.src / DBUS_TEMPLATE).read_text()
        self.write_text_action("dbus", self.paths.dbus / DBUS_NAME, dbus_service_text(tmpl, self.paths.bin))
        self.write_text_action("env", self.paths.envfile, ENV_TEXT)

    def plan_units(self):
        p = self.paths
        srcs = unit_sources(self.src)
        changed, new = [], []
        for name, sp in srcs.items():
            dst = p.units / name
            self.m["units"].append(name)
            if not (dst.exists() or dst.is_symlink()):
                new.append(name)
            if same_file(sp, dst):
                self.same("units")
                continue
            changed.append(name)

            def do(sp=sp, dst=dst):
                p.units.mkdir(parents=True, exist_ok=True)
                if dst.is_symlink():
                    dst.unlink()
                shutil.copyfile(sp, dst)
                dst.chmod(0o644)
            self.add("units", f"copy {name} to {p.units}", do)
        if changed:
            self.add("units", "systemctl --user daemon-reload" + (" (simulated)" if self.sd.simulate else ""),
                     self.sd.daemon_reload)
        # Enable only units this run installs for the first time: on an upgrade the user's
        # choices (settings page) stand.
        enable = [u for u in DEFAULT_ENABLED_UNITS if u in new and u in srcs]
        prev = set(self.old.get("enabled_units", []))
        self.m["enabled_units"] = sorted(prev | set(enable) | {u for u in DEFAULT_ENABLED_UNITS
                                                                 if u in srcs and u not in new
                                                                 and self.sd.is_enabled(u)})
        if enable:
            self.add("units", "systemctl --user enable " + " ".join(enable)
                     + (" (simulated: .wants links)" if self.sd.simulate else "") + "; they start at the next login",
                     lambda: self.sd.enable(enable))

    def plan_keybinds(self):
        """--keys FILE: queue an ashlar-keybinds export; ashlar-keybinds-pending.service applies it
        once at the next login, after KWin has started (the running session is never touched)."""
        src = getattr(self.args, "keys", None)
        if not src:
            return
        import ashlar_keybinds as kb
        data = kb.load_export(src)    # already checked in main(); re-read so the queue is what was checked
        only = bool(getattr(self.args, "keys_only_ashlar", False))
        dst = Path(self.env.get("XDG_STATE_HOME") or self.paths.local / "state") / "ashlar" / "keybinds-pending.json"
        n = sum(1 for r in data["shortcuts"] if not only or r["component"] == kb.ASHLAR_COMPONENT)

        def do():
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name("." + dst.name + ".new")
            tmp.write_text(json.dumps({"scope": "ashlar" if only else "all", "source": str(Path(src).resolve()),
                                       "queued": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "data": data},
                                      indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            os.replace(tmp, dst)
        self.add("keybinds", f"queue {n} shortcut(s) from {src} ("
                 + ("only Ashlar's keys" if only else "every shortcut in the file, replacing yours")
                 + f"): applied once at the next login, previous keys backed up first ({dst})", do)

    def plan_kcm(self):
        p = self.paths
        self.m["kcm_files"] = [str(p.local / f) for f in KCM_FILES]
        if not self.caps.get("kcm"):
            self.skipped.setdefault("settings page (KCM)", "build tools missing")
            return
        stamp = p.state / "kcm.stamp"
        want = kcm_stamp_value(self.src)
        so = p.local / KCM_FILES[0]
        have = stamp.read_text().strip() if stamp.exists() else None
        if so.exists() and have == want:
            self.same("kcm")
            return
        if so.exists() and have is None and all(s.stat().st_mtime <= so.stat().st_mtime
                                                for s in kcm_sources(self.src)):
            # installed before the installer existed and newer than every source: adopt it
            self.add("kcm", f"record {stamp} (installed settings page is newer than its sources)",
                     lambda: (stamp.parent.mkdir(parents=True, exist_ok=True), stamp.write_text(want + "\n")),
                     book=True)
            return

        def do():
            b = p.kcm_build
            gen = ["-G", "Ninja"] if self.caps.get("ninja") else []
            if b.exists() and (b / "CMakeCache.txt").exists() and gen and "CMAKE_GENERATOR:INTERNAL=Ninja" not in \
                    (b / "CMakeCache.txt").read_text():
                safe_remove(b, p)
            run(["cmake", "-S", self.src / "kcm", "-B", b, *gen, "-Wno-dev", "-DCMAKE_BUILD_TYPE=Release",
                 "-DBUILD_TESTING=OFF", f"-DCMAKE_INSTALL_PREFIX={p.local}", "-DKDE_INSTALL_QTPLUGINDIR=lib/qt6/plugins"],
                "kcm", timeout=300)
            run(["cmake", "--build", b, "--parallel"], "kcm", timeout=TIMEOUT_BUILD)
            run(["cmake", "--install", b], "kcm", timeout=120)
            im = b / "install_manifest.txt"
            if im.exists():
                self.m["kcm_files"] = sorted(set(self.m["kcm_files"]) | set(im.read_text().split()))
            stamp.parent.mkdir(parents=True, exist_ok=True)
            stamp.write_text(want + "\n")
        self.add("kcm", f"build the settings page in {p.kcm_build} and install it to {p.local}", do)

    def rebuild_status(self):
        """ashlar-rebuild --check --json from the source tree (read-only; exit 2 = rebuild needed)."""
        try:
            r = subprocess.run([sys.executable, str(self.src / "tools/ashlar_rebuild.py"), "--check", "--json"],
                               capture_output=True, text=True, timeout=60, env=dict(self.env))
            return json.loads(r.stdout)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return None

    def plan_rebuild(self):
        p = self.paths
        self.m["plugins"] = [str(p.local / f) for f in PLUGIN_FILES]
        allowed = {"border": self.caps.get("border"), "cursorfocus": self.caps.get("kwin_plugins"),
                   "keymode": self.caps.get("kwin_plugins"), "profile-watch": self.caps.get("profile_watch")}
        if not any(allowed.values()):
            return
        rows = self.rebuild_status()
        if rows is None:
            self.add("rebuild", "ashlar-rebuild (couldn't read its --check output; building every target)",
                     lambda: self.do_rebuild([t for t in REBUILD_TARGETS if allowed[t]]))
            return
        todo = []
        for r in rows:
            n = r["name"]
            if not allowed.get(n):
                continue
            if r["state"] in ("ok", "adopt"):
                self.same("rebuild")
            elif r["state"] == "unavailable":
                self.skipped.setdefault(r["label"], "ashlar-rebuild: its package isn't installed")
            else:
                todo.append(n)
        if todo:
            self.add("rebuild", f"ashlar-rebuild {' '.join(todo)} (builds in {p.cache_ashlar}; "
                                "no live reload)", lambda: self.do_rebuild(todo))

    def do_rebuild(self, targets):
        py = self.paths.venv_python()
        exe = py if py.exists() else Path(sys.executable)
        env = dict(self.env)
        r = run([exe, self.project / "tools/ashlar_rebuild.py", *targets], "rebuild", timeout=TIMEOUT_BUILD,
                env=env, check=False)
        for line in r.stdout.strip().splitlines():
            self.out.info(line)
        if r.returncode != 0:
            self.soft_failures.append("rebuild")
            self.out.fail("ashlar-rebuild failed for some parts (the rest is installed): "
                          + (r.stderr.strip() or r.stdout.strip())[-600:])

    def plan_obsolete(self):
        """Things an older install put there that this version no longer ships."""
        p = self.paths
        if not self.old:
            return
        cur_pkgs = {(x["type"], x["id"]) for x in self.m["packages"]}
        for x in self.old.get("packages", []):
            if (x["type"], x["id"]) not in cur_pkgs:
                self.add("cleanup", f"kpackagetool6 --type={x['type']} --remove {x['id']} (no longer shipped)",
                         lambda x=x: remove_package(x["type"], x["id"], p, self.env))
        for s in set(self.old.get("symlinks", [])) - set(self.m["symlinks"]):
            q = Path(s)
            if q.is_symlink():
                self.add("cleanup", f"remove {q} (no longer shipped)", lambda q=q: safe_remove(q, p))
        old_units = set(self.old.get("units", [])) - set(self.m["units"])
        if old_units:
            def do():
                self.sd.disable_stop(sorted(old_units))
                for u in old_units:
                    if (p.units / u).exists():
                        safe_remove(p.units / u, p)
                self.sd.daemon_reload()
            self.add("cleanup", "disable and remove units no longer shipped: " + " ".join(sorted(old_units)), do)

    def created_dirs(self) -> list[str]:
        """Parent directories this install creates (uninstall removes them again when empty)."""
        p = self.paths
        targets = [*self.m["symlinks"], *self.m["files"], *self.m["kcm_files"], *self.m["plugins"],
                   *[str(p.units / u) for u in self.m["units"]], str(p.app), str(p.venv), str(p.manifest),
                   str(p.state / "kcm.stamp"), str(p.kcm_build),
                   *[str((p.scripts if x["type"] == "KWin/Script" else p.effects) / x["id"]) for x in self.m["packages"]]]
        srcs = unit_sources(self.src)
        targets += [str(p.units / f"{t}.wants") for u in self.m["units"] if u in srcs
                    for t in wanted_by(srcs[u].read_text())]
        made = set(self.old.get("created_dirs", []))
        for t in targets:
            d = Path(t).parent if not t.endswith(".wants") else Path(t)
            chain = []
            while d != p.home and str(d).startswith(str(p.home) + os.sep):
                chain.append(d)
                d = d.parent
            for c in chain:
                if not c.exists():
                    made.add(str(c))
        return sorted(made, key=lambda s: (-s.count(os.sep), s))

    def write_manifest(self, complete=True):
        p = self.paths
        self.m["installed"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        self.m["complete"] = complete
        self.m["dirs"] = sorted(set(self.m["dirs"]))
        p.manifest.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.manifest.with_name(p.manifest.name + ".new")
        tmp.write_text(json.dumps(self.m, indent=1, sort_keys=True) + "\n")
        os.replace(tmp, p.manifest)

    # ------------------------------------------------------------------ run
    def execute(self, dry: bool) -> int:
        o = self.out
        steps = []
        for a in self.actions:
            if a.step not in steps:
                steps.append(a.step)
        changes = [a for a in self.actions if not a.book]
        o.head("Plan" + (" (dry run: nothing is changed)" if dry else ""))
        for step, n in self.unchanged.items():
            o.ok(f"{step}: {n} item(s) up to date")
        for part, why in self.skipped.items():
            o.info(f"skipped: {part} ({why})")
        if not self.actions:
            o.ok("nothing to do")
        for a in self.actions:
            o.act(f"[{a.step}] {a.what}" + (" (bookkeeping)" if a.book else ""), dry)
            if dry:
                continue
            try:
                if a.fn:
                    a.fn()
            except StepError as e:
                o.fail(f"step '{e.step}' failed: {e}")
                self.try_partial_manifest()
                return 1
            except (OSError, subprocess.SubprocessError) as e:
                o.fail(f"step '{a.step}' failed: {e}")
                self.try_partial_manifest()
                return 1
        o.head("Summary")
        o.info(f"{len(changes)} change(s), {len(self.actions) - len(changes)} bookkeeping action(s)"
               + (" would be made" if dry else ""))
        if self.soft_failures:
            o.fail("failed step(s): " + ", ".join(self.soft_failures) + " (the rest is installed)")
            return 1
        if not dry and changes:
            o.info("Done. Log out and back in to load Ashlar (the running KWin is not touched).")
            o.info("Then open System Settings > Ashlar to switch features on, and run ashlar-doctor.")
            if not self.dev:
                o.info(f"To remove it later: {self.paths.app / 'uninstall.sh'} (or ./uninstall.sh in a clone)")
        return 0

    def try_partial_manifest(self):
        try:
            self.write_manifest(complete=False)
            self.out.info(f"partial install recorded in {self.paths.manifest}; ./uninstall.sh can remove it")
        except OSError:
            pass


def remove_package(kind, pid, paths: Paths, env=None):
    env = dict(os.environ if env is None else env)
    env["XDG_DATA_HOME"] = str(paths.data)
    r = run(["kpackagetool6", f"--type={kind}", "--remove", pid], "packages", timeout=TIMEOUT_PKG, env=env,
            check=False)
    d = (paths.scripts if kind == "KWin/Script" else paths.effects) / pid
    if r.returncode != 0 and d.exists():
        safe_remove(d, paths)


# ============================================================================ uninstall

def known_items(paths: Paths, src: Path = SRC) -> dict:
    """What an Ashlar install can leave behind, by name (used with or without a manifest)."""
    pk = []
    for base, kind, pat in ((paths.scripts, "KWin/Script", "ashlar-*"), (paths.effects, "KWin/Effect", "ashlar_*")):
        if base.is_dir():
            pk += [{"type": kind, "id": d.name} for d in sorted(base.glob(pat)) if d.is_dir()]
    for x in kwin_packages(src) if (src / "kwin").is_dir() else []:
        if x["id"] not in {y["id"] for y in pk}:
            pk.append({"type": x["type"], "id": x["id"]})
    units = sorted({*unit_sources(src)} | ({u.name for u in paths.units.glob("ashlar-*")
                                            if u.suffix in (".service", ".path")} if paths.units.is_dir() else set()))
    links = []
    for name, rel in COMMANDS.items():
        link = paths.bin / name
        if name == "ktheme":   # generic name: only ours when it points at themes/ktheme/ktheme.py
            if link.is_symlink() and os.readlink(link).endswith("themes/ktheme/ktheme.py"):
                links.append(str(link))
        elif link.exists() or link.is_symlink():
            links.append(str(link))
    files = [str(paths.dbus / DBUS_NAME), str(paths.envfile)] + [str(paths.local / f) for f in KCM_FILES + PLUGIN_FILES]
    return {"packages": pk, "units": units, "symlinks": links, "files": files}


def theme_package_items(paths: Paths) -> list[Path]:
    """Ashlar-built Global Themes and the colour scheme / Konsole scheme / wallpaper named in each."""
    out = []
    lnf = paths.data / "plasma/look-and-feel"
    for d in sorted(lnf.glob("io.github.kal_thor.ashlar.*")) if lnf.is_dir() else []:
        out.append(d)
        try:
            txt = (d / "contents/defaults").read_text()
        except OSError:
            continue
        s, group = None, None
        for line in txt.splitlines():
            if line.startswith("["):
                group = line.strip()
            elif group == "[kdeglobals][General]" and line.startswith("ColorScheme="):
                s = line.split("=", 1)[1].strip()
        if s:
            if s and "/" not in s and s not in (".", ".."):
                out += [paths.data / "color-schemes" / f"{s}.colors", paths.data / "konsole" / f"{s}.colorscheme",
                        paths.data / "wallpapers" / s]
    bt = paths.config / "btop/themes"
    out += sorted(bt.glob("ashlar-*.theme")) if bt.is_dir() else []
    return [p for p in out if p.exists() or p.is_symlink()]


class Uninstaller:
    def __init__(self, args, paths: Paths, out: Out, src: Path = SRC, env=None):
        self.args, self.paths, self.out, self.src = args, paths, out, src
        self.env = os.environ if env is None else env
        self.sd = Systemd(paths, self.env)
        try:
            self.m = json.loads(paths.manifest.read_text())
        except (OSError, ValueError):
            self.m = {}
        self.actions: list[Action] = []

    def add(self, step, what, fn):
        self.actions.append(Action(step, what, fn))

    def plan(self):
        p, m, k = self.paths, self.m, known_items(self.paths, self.src)
        if not m:
            self.out.warn(f"no install manifest ({p.manifest}); removing by known names")
        # units
        units = sorted(set(m.get("units", [])) | set(k["units"]))
        present = [u for u in units if (p.units / u).exists() or (p.units / u).is_symlink() or self.sd.wants_links(u)]
        if present:
            def units_do():
                self.sd.disable_stop(present)
                for u in present:
                    for link in self.sd.wants_links(u):
                        safe_remove(link, p)
                    if (p.units / u).exists() or (p.units / u).is_symlink():
                        safe_remove(p.units / u, p)
                for d in p.units.glob("*.wants") if p.units.is_dir() else []:
                    if d.is_dir() and not any(d.iterdir()):
                        d.rmdir()
                self.sd.daemon_reload()
            self.add("units", "disable, stop and remove " + " ".join(present)
                     + (" (simulated systemctl)" if self.sd.simulate else ""), units_do)
        # KWin packages
        seen = set()
        for x in [*m.get("packages", []), *k["packages"]]:
            if x["id"] in seen:
                continue
            seen.add(x["id"])
            d = (p.scripts if x["type"] == "KWin/Script" else p.effects) / x["id"]
            if d.exists():
                self.add("packages", f"kpackagetool6 --type={x['type']} --remove {x['id']}",
                         lambda x=x: remove_package(x["type"], x["id"], p, self.env))
        # commands: only symlinks (or files listed in the manifest)
        for s in sorted(set(m.get("symlinks", [])) | set(k["symlinks"])):
            q = Path(s)
            if q.is_symlink() or q.exists():
                self.add("commands", f"remove {q}", lambda q=q: safe_remove(q, p))
        # single files: KCM, plugins, D-Bus, env
        for s in sorted(set(m.get("files", [])) | set(m.get("kcm_files", [])) | set(m.get("plugins", []))
                        | set(k["files"])):
            q = Path(s)
            if q.is_symlink() or q.exists():
                self.add("files", f"remove {q}", lambda q=q: safe_remove(q, p))
        # our directories
        dirs = [p.app, p.venv, p.libashlar, p.cache_ashlar]
        for d in dirs:
            if d.exists():
                self.add("files", f"remove {d}/", lambda d=d: safe_remove(d, p))
        for s in STAMPS:
            q = p.state / s
            if q.exists():
                self.add("files", f"remove {q}", lambda q=q: safe_remove(q, p))
        # kwinrc
        if p.kwinrc.is_file():
            new, removed = clean_kwinrc(p.kwinrc.read_text())
            if removed:
                def kw(new=new):
                    b = p.kwinrc.with_name("kwinrc.ashlar-bak-" + time.strftime("%Y%m%d-%H%M%S"))
                    shutil.copy2(p.kwinrc, b)
                    self.out.info(f"kwinrc backed up to {b}")
                    tmp = p.kwinrc.with_name(".kwinrc.ashlar-new")
                    tmp.write_text(new)
                    os.replace(tmp, p.kwinrc)
                self.add("kwinrc", f"remove {len(removed)} Ashlar entr(y/ies) from kwinrc (backup first): "
                         + ", ".join(removed[:6]) + (" ..." if len(removed) > 6 else ""), kw)
        # user data
        if self.args.purge:
            lnf = capture(["kreadconfig6", "--file", str(p.config / "kdeglobals"), "--group", "KDE", "--key",
                           "LookAndFeelPackage"]) or ""
            if "io.github.kal_thor.ashlar." in lnf:
                self.out.warn(f"the Global Theme in use ({lnf.strip()}) is an Ashlar theme: pick another one in "
                              "System Settings > Colors & Themes first, or Plasma falls back to its default")
            self.out.info("theme extras changed Konsole/Kate/btop settings when themes were applied; "
                          "`ashlar-theme-extras reset` (before uninstalling) puts the recorded originals back")
            for q in [p.share, p.state, p.config / "ashlarrc", p.config / "ashlar-themes.json",
                      p.config / "ashlar-themes.lock", *theme_package_items(p)]:
                if q.exists() or q.is_symlink():
                    self.add("purge", f"remove {q}" + ("/" if q.is_dir() else ""), lambda q=q: safe_remove(q, p))
        else:
            if p.manifest.exists():
                self.add("files", f"remove {p.manifest}", lambda: safe_remove(p.manifest, p))
            kept = [str(q) for q in (p.themes, p.state, p.config / "ashlarrc", p.config / "ashlar-themes.json")
                    if q.exists()]
            n = len(theme_package_items(p))
            if kept or n:
                self.out.info("keeping your data (use --purge to remove it): " + ", ".join(kept)
                              + (f", {n} theme file(s)/package(s)" if n else ""))
        created = [Path(d) for d in m.get("created_dirs", [])] + [p.share]

        def prune():
            for d in sorted(created, key=lambda x: -len(x.parts)):
                # rmdir only (never a tree), anywhere under ~/.local, ~/.config or ~/.cache
                ok = any(d == r or str(d).startswith(str(r) + os.sep) for r in p.roots)
                if ok and d.is_dir() and not d.is_symlink() and not any(d.iterdir()):
                    d.rmdir()
        self.add("files", "remove the directories the install created, where now empty", prune)

    def execute(self, dry: bool) -> int:
        o = self.out
        o.head("Uninstall plan" + (" (dry run: nothing is changed)" if dry else ""))
        if not self.actions:
            o.ok("nothing of Ashlar is installed")
            return 0
        for a in self.actions:
            o.act(f"[{a.step}] {a.what}", True)
        if dry:
            return 0
        if not self.args.yes:
            if not sys.stdin.isatty():
                o.fail("not a terminal: rerun with --yes to confirm")
                return 1
            ans = input("\nRemove all of this? [y/N] ").strip().lower()
            if ans not in ("y", "yes"):
                o.info("nothing removed")
                return 1
        o.head("Removing")
        failed = []
        for a in self.actions:
            o.act(f"[{a.step}] {a.what}", False)
            try:
                a.fn()
            except (StepError, OSError, subprocess.SubprocessError) as e:
                o.fail(f"step '{a.step}' failed: {e}")
                failed.append(a.step)
        if failed:
            o.fail("failed step(s): " + ", ".join(dict.fromkeys(failed)))
            return 1
        o.info("Ashlar is removed. Log out and back in: the running KWin still has its scripts loaded.")
        o.info("Shortcuts the scripts registered stay listed in System Settings > Shortcuts until you remove them.")
        return 0


# ============================================================================ main

def parse(argv):
    cmd = argv[0] if argv and argv[0] in ("install", "uninstall") else None
    if cmd is None:
        raise SystemExit("usage: ashlar_install.py install|uninstall [options] (use ./install.sh / ./uninstall.sh)")
    if cmd == "install":
        ap = argparse.ArgumentParser(prog="install.sh", description=(
            "Install or upgrade Ashlar for this user (no sudo; ~/.local and ~/.config). Re-running upgrades: only "
            "what differs is changed. The running KWin is never touched: log out and in afterwards."))
        ap.add_argument("--dev", action="store_true",
                        help="symlink the commands to this clone instead of copying it to ~/.local/share/ashlar/app")
        ap.add_argument("--no-border", action="store_true", help="don't build the animated focus border")
        ap.add_argument("--no-build", action="store_true",
                        help="skip the compiled parts (settings page, KWin plugins, border, battery-saver watcher)")
        ap.add_argument("--yes", "-y", action="store_true", help="accepted for symmetry; install doesn't prompt")
        ap.add_argument("--keys", metavar="FILE",
                        help="also put your own keybinds on this machine: a file from 'ashlar-keybinds export' "
                             "(or Ashlar's settings page). Applied once at the next login; every shortcut in the "
                             "file replaces the one here. Without it you get Ashlar's default keys")
        ap.add_argument("--keys-only-ashlar", action="store_true",
                        help="with --keys: take only the window-manager keys from the file (Ashlar, Krohnkite, "
                             "KWin) and leave KDE's and the apps' shortcuts as they are here")
    else:
        ap = argparse.ArgumentParser(prog="uninstall.sh", description=(
            "Remove Ashlar: units, KWin scripts/effects, settings page, plugins, commands, D-Bus and env files, "
            "Ashlar's kwinrc entries (backed up first). Keeps themes, ~/.config/ashlarrc, ashlar-themes.json and "
            "state unless --purge."))
        ap.add_argument("--purge", action="store_true",
                        help="also remove themes (data and Ashlar-built Global Themes), settings and state")
        ap.add_argument("--yes", "-y", action="store_true", help="don't ask for confirmation")
    ap.add_argument("--dry-run", "-n", action="store_true", help="print every action, change nothing")
    ap.add_argument("--verbose", "-v", action="store_true", help="list more detail")
    a = ap.parse_args(argv[1:])
    a.command = cmd
    for k in ("dev", "no_border", "no_build", "purge", "keys_only_ashlar"):
        setattr(a, k, getattr(a, k, False))
    a.keys = getattr(a, "keys", None)
    if a.keys_only_ashlar and not a.keys:
        ap.error("--keys-only-ashlar needs --keys FILE")
    return a


def main(argv=None) -> int:
    args = parse(sys.argv[1:] if argv is None else argv)
    out = Out()
    paths = Paths()
    try:
        if args.command == "uninstall":
            u = Uninstaller(args, paths, out)
            u.plan()
            return u.execute(args.dry_run)
        print(f"Ashlar {version_string()} ({'dev: commands point at ' + str(SRC) if args.dev else 'copy install'})"
              + (" -- dry run" if args.dry_run else ""))
        if args.keys:
            import ashlar_keybinds as kb
            try:
                kb.load_export(args.keys)
            except kb.KeybindError as e:
                out.fail(f"--keys: {e}")
                return 2
        pf = Preflight(args, paths, out)
        if not pf.run():
            out.fail("preflight failed: nothing was changed. Install the missing parts above and run again.")
            return 2
        inst = Installer(args, paths, out, caps=pf.cap, skipped=pf.skipped)
        inst.plan()
        return inst.execute(args.dry_run)
    except StepError as e:
        out.fail(f"step '{e.step}' failed: {e}")
        return 1
    except KeyboardInterrupt:
        out.fail("interrupted")
        return 130


if __name__ == "__main__":
    sys.exit(main())
