#!/usr/bin/env bash
# ashlar-keybinds against the real kglobalaccel, in a throwaway nested KWin (nothing in your
# session is touched). Exports YOUR shortcuts read-only, then imports them into a fresh
# sandbox user, the way a new machine would get them:
#   tools/tests/keybinds-nested-test.sh
# Checks: import (everything) succeeds, a second import changes nothing, a custom command
# .desktop file is recreated, an action whose KWin script isn't loaded yet keeps the imported
# key when the script later registers its own default, the backup undoes the import, and the
# login queue (queue + apply-pending) works once.
set -u
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
tool="$here/../ashlar_keybinds.py"
py=${ASHLAR_PY:-$HOME/.local/share/ashlar/venv/bin/python}
sand=$(mktemp -d "${TMPDIR:-/tmp}/ashlar-keybinds-nested.XXXXXX")
trap 'rm -rf "$sand"' EXIT
"$py" "$tool" export "$sand/mine.json" >/dev/null || { echo "FAIL export of your shortcuts"; exit 1; }
mkdir -p "$sand/home" "$sand/run"; chmod 700 "$sand/run"

cat > "$sand/inner.sh" <<'EOF'
set -u
export HOME=$SAND/home XDG_CONFIG_HOME=$SAND/home/.config XDG_DATA_HOME=$SAND/home/.local/share \
       XDG_STATE_HOME=$SAND/home/.local/state XDG_CACHE_HOME=$SAND/home/.cache XDG_RUNTIME_DIR=$SAND/run
unset WAYLAND_DISPLAY DISPLAY
kwin_wayland --virtual --no-lockscreen --socket ashlar-kb-test >"$SAND/kwin.log" 2>&1 &
kwin=$!
for _ in $(seq 60); do qdbus6 org.kde.kglobalaccel /kglobalaccel >/dev/null 2>&1 && break; sleep 0.25; done
fails=0
check() { if eval "$2"; then echo "PASS $1"; else echo "FAIL $1"; fails=$((fails + 1)); fi; }
owner() { qdbus6 org.kde.kglobalaccel /kglobalaccel org.kde.KGlobalAccel.action $(($1)) | sed -n 2p; }
j() { "$PY" "$TOOL" --json "$@"; }

before=$(j export "$SAND/before.json")
# a fake Ashlar action the file gives Meta+F12 to; its script registers Meta+F11 only later
"$PY" - "$SAND/mine.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
d["shortcuts"].append({"component": "kwin", "componentName": "KWin", "action": "AshlarTestLate",
                       "name": "Ashlar test (late)", "keys": [0x10000000 | 0x0100003b], "defaults": []})
json.dump(d, open(sys.argv[1], "w"))
PY
r=$(j import "$SAND/mine.json")
check "import of everything succeeds" '[ "$(echo "$r" | jq -r .ok)" = true ]'
check "a backup was written" '[ -f "$(echo "$r" | jq -r .backup)" ]'
backup=$(echo "$r" | jq -r .backup)
r2=$(j import --dry-run "$SAND/mine.json")
check "a second import changes nothing" '[ "$(echo "$r2" | jq ".plan.changes | length")" = 0 ] && [ "$(echo "$r2" | jq ".plan.freed | length")" = 0 ]'
for f in $(jq -r '.desktopFiles | keys[]' "$SAND/mine.json"); do
    k=$(jq --arg f "$f" '[.shortcuts[] | select(.component == $f) | .keys[0]][0]' "$SAND/mine.json")
    check "custom command $f recreated and bound" '[ -f "$XDG_DATA_HOME/applications/$f" ] && [ "$(qdbus6 org.kde.kglobalaccel /kglobalaccel org.kde.KGlobalAccel.action "$k" | sed -n 1p)" = "$f" ]'
done
echo 'registerShortcut("AshlarTestLate", "Ashlar test (late)", "Meta+F11", function () {});' > "$SAND/late.js"
qdbus6 org.kde.KWin /Scripting org.kde.kwin.Scripting.loadScript "$SAND/late.js" ashlar-kb-late >/dev/null
qdbus6 org.kde.KWin /Scripting org.kde.kwin.Scripting.start >/dev/null; sleep 1
check "a script loaded later keeps the imported key" '[ "$(owner 0x1100003b)" = AshlarTestLate ] && [ -z "$(owner 0x1100003a)" ]'
u=$(j import "$backup")
check "importing the backup undoes it" '[ "$(echo "$u" | jq -r .ok)" = true ]'
d=$(j import --dry-run "$SAND/before.json")
check "back to the state before" '[ "$(echo "$d" | jq ".plan.changes | length")" = 0 ]'
j queue --only-ashlar "$SAND/mine.json" >/dev/null
a=$(j apply-pending)
check "queued file applied at 'login'" '[ "$(echo "$a" | jq -r .ok)" = true ] && [ "$(echo "$a" | jq -r .scope)" = ashlar ]'
check "and only once" '[ "$(j apply-pending | jq -r .nothing)" = true ]'
kill $kwin; wait $kwin 2>/dev/null
exit $fails
EOF
SAND=$sand PY=$py TOOL=$tool timeout 180 dbus-run-session -- bash "$sand/inner.sh" 2>&1 | grep -E "^(PASS|FAIL)"
rc=${PIPESTATUS[0]}
[ "$rc" = 0 ] && echo "all passed" || echo "$rc failure(s)"
exit "$rc"
