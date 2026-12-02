#!/usr/bin/env python3
"""Run the KCM's actual theme colour expression in a real QML engine."""
import os, re, subprocess, tempfile
from pathlib import Path
source=(Path(__file__).resolve().parents[1]/'kcm/ui/main.qml').read_text()
expression=re.search(r'readonly property color themeSecond: (.*?)\n    readonly property color activeC2',source,re.S).group(1)
import tempfile
root=Path(tempfile.gettempdir())
with tempfile.TemporaryDirectory(prefix='theme-preview-',dir=root) as tmp:
 p=Path(tmp)/'main.qml'
 p.write_text("""import QtQuick
import org.kde.kirigami as Kirigami
import QtQuick.Controls as QQC2
QQC2.ApplicationWindow {
 property string rc: "Round-Corners"
 property int role: 14
 function g(group,key,fallback) { return role }
 SystemPalette { id: sys; colorGroup: SystemPalette.Active }
 readonly property var resolved: """+expression+"""
 Timer { interval: 200; running: true; onTriggered: {
  if (resolved === undefined || String(resolved) === "") {console.error("FAIL Link colour undefined"); Qt.exit(1); return}
  console.log("PASS Link colour resolves:",String(resolved))
  role=0; console.log("Text:",String(resolved))
  role=10; console.log("Window:",String(resolved))
  Qt.quit()
 } }
}
""")
 r=subprocess.run(['/usr/lib/qt6/bin/qml',str(p)],env=dict(os.environ,QT_QPA_PLATFORM='wayland',QT_FORCE_STDERR_LOGGING='1'),capture_output=True,text=True,timeout=15)
 print(r.stdout+r.stderr)
 raise SystemExit(r.returncode)
