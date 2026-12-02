#!/bin/bash
# usage: probe.sh  -> prints the POWERPROBE line
d=$(mktemp -d "${TMPDIR:-/tmp}"/powerprobe.XXXX); cp "$(dirname "$0")"/probe.js $d/p.js
since=$(date '+%Y-%m-%d %H:%M:%S')
timeout 5 qdbus6 org.kde.KWin /Scripting org.kde.kwin.Scripting.loadScript $d/p.js powerprobe >/dev/null
timeout 5 qdbus6 org.kde.KWin /Scripting org.kde.kwin.Scripting.start >/dev/null
sleep 0.4
while [ "$(timeout 5 qdbus6 org.kde.KWin /Scripting org.kde.kwin.Scripting.unloadScript powerprobe)" = true ]; do :; done
journalctl --user --since "$since" --no-pager -o cat | grep POWERPROBE | tail -1
