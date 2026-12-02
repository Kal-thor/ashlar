#!/usr/bin/env python3
"""Check a 10-second isolated KWin idle-border probe log (not screenshots).

Instrument Shader::animatedAngle in a TEST build with:
 qInfo() << "BORDER_FRAME_PROBE" << std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now().time_since_epoch()).count();

Run that build with isolated XDG_CONFIG_HOME and QT_PLUGIN_PATH under
 dbus-run-session -- kwin_wayland --virtual --width 800 --height 600
 --socket border-cadence-test --no-lockscreen --no-global-shortcuts
 --no-kactivities --exit-with-session <idle QWidget client lasting 10 seconds>

Enable gradient + rotation in isolated kwinrc; the client must not update itself.
A screenshot or screen recorder would add damage and hide the original bug.
The probes must never be installed into the real user's KWin.

This tests sustained repaint scheduling, NOT an absolute latency guarantee.
Max/p95 gaps are printed separately so render stalls are not concealed.
"""
import re
import statistics
import sys
from pathlib import Path

times = [int(v) for v in re.findall(r"BORDER_FRAME_PROBE (\d+)", Path(sys.argv[1]).read_text())]
assert len(times) > 450, f"Idle animation stopped or severely stalled: {len(times)} frames in 10s"
span = times[-1] - times[0]
assert span > 9000, f"Animation stopped early, paint span only {span}ms"
gaps = [b - a for a, b in zip(times, times[1:])]
print(f"PASS sustained idle animation: {len(times)} frames spanning {span}ms")
print(f"Frame intervals: median={statistics.median(gaps)}ms, p95={sorted(gaps)[int(len(gaps)*.95)]}ms, max={max(gaps)}ms")
