#!/bin/bash
set -eu
sandbox=$(mktemp -d "${TMPDIR:?}/kcm-test.XXXXXX")
trap 'rm -rf "$sandbox"' EXIT
export QT_NO_XDG_DESKTOP_PORTAL=1 HOME="$sandbox" XDG_CONFIG_HOME="$sandbox/config" XDG_STATE_HOME="$sandbox/state" QT_QPA_PLATFORM=offscreen
mkdir -p "$HOME/.local/bin" "$XDG_CONFIG_HOME"
cp "$(dirname "$0")/rules-fixture.sh" "$HOME/.local/bin/ashlar-rules"
# Screenshots in a real palette: KCM_TEST_KDEGLOBALS=<a kdeglobals> is copied into the sandbox (read only).
if [ -n "${KCM_TEST_KDEGLOBALS:-}" ]; then cp "$KCM_TEST_KDEGLOBALS" "$XDG_CONFIG_HOME/kdeglobals"; fi
chmod +x "$HOME/.local/bin/ashlar-rules"
dbus-run-session -- "$@"
