// Keybind backup row (Export…/Import…, scope choice, dry-run preview) against a fake backend.
// QT_QPA_PLATFORM=offscreen /usr/lib/qt6/bin/qmltestrunner -input kcm/tests/tst_keybindbackup.qml
import QtQuick
import QtQuick.Controls as QQC2
import QtTest
import "../ui"

Item {
    id: suite
    width: 900; height: 700

    QtObject {
        id: fake
        property var calls: []
        property bool busy: false
        signal finished(var args, bool ok, string error, var result)
        function run(args) { calls = calls.concat([args]); return true }
        function reply(args, ok, error, result) { finished(args, ok, error || "", result || ({})) }
    }

    function plan(nChanges, nFreed, nSkipped) {
        const p = { inFile: 10, changes: [], freed: [], skipped: [], desktopFiles: [], registered: 0, duplicates: [] }
        for (let i = 0; i < nChanges; i++) p.changes.push({ component: "kwin", action: "A" + i, name: "Action " + i, old: "(none)", new: "Meta+" + i })
        for (let i = 0; i < nFreed; i++) p.freed.push({ component: "plasmashell", action: "F" + i, name: "Freed " + i, old: "Meta+" + i, new: "(none)", lost: "Meta+" + i, takenBy: ["Action " + i] })
        for (let i = 0; i < nSkipped; i++) p.skipped.push({ component: "kmix", action: "S" + i, name: "Skipped " + i, why: "not on this machine" })
        return p
    }

    KeybindBackup { id: kb; backend: fake; width: 600 }

    TestCase {
        name: "KeybindBackup"
        when: windowShown

        function init() { fake.calls = []; fake.busy = false; kb.status = ""; kb.importFile = ""; kb.preview = null }
        function find(name) { return findChild(kb, name) }
        function dialog() { return find("keybindsImportDialog") }

        function test_export_runs_tool_and_reports() {
            kb.exportTo("file:///home/u/Documents/my%20keys.json")
            compare(fake.calls, [["export", "/home/u/Documents/my keys.json"]])
            fake.reply(["export", "/home/u/Documents/my keys.json"], true, "", { ok: true, file: "/home/u/Documents/my keys.json", shortcuts: 228, desktopFiles: 1 })
            verify(kb.status.indexOf("228") >= 0, kb.status)
            verify(kb.status.indexOf("1 custom command") >= 0, kb.status)
            verify(find("keybindsStatus").visible)
        }

        function test_import_previews_everything_first() {
            kb.chooseImport("file:///tmp/k.json")
            compare(fake.calls, [["import", "/tmp/k.json", "--dry-run"]])
            tryCompare(dialog(), "opened", true)
            verify(dialog().width > 300 && dialog().height > 100, dialog().width + "x" + dialog().height)   // on the window, not squeezed into the row
            compare(kb.preview, null)
            fake.reply(["import", "/tmp/k.json", "--dry-run"], true, "", { ok: true, plan: suite.plan(3, 1, 2) })
            compare(kb.preview.changes.length, 3)
            const s = kb.summary(kb.preview)
            verify(s.indexOf("3 shortcuts change") >= 0 && s.indexOf("1 other action gives up a key") >= 0
                   && s.indexOf("2 skipped") >= 0, s)
            compare(find("keybindsPreviewList").count, 6)
            dialog().close()
        }

        function test_scope_switch_reruns_preview_and_ignores_stale_answers() {
            kb.chooseImport("file:///tmp/k.json")
            tryCompare(dialog(), "opened", true)
            const ashlar = find("keybindsScopeAshlar")
            ashlar.click()
            verify(ashlar.checked)
            compare(fake.calls[fake.calls.length - 1], ["import", "/tmp/k.json", "--dry-run", "--only-ashlar"])
            // the answer to the first (everything) preview arrives late: ignored
            fake.reply(["import", "/tmp/k.json", "--dry-run"], true, "", { ok: true, plan: suite.plan(9, 0, 0) })
            compare(kb.preview, null)
            fake.reply(["import", "/tmp/k.json", "--dry-run", "--only-ashlar"], true, "", { ok: true, plan: suite.plan(2, 0, 0) })
            compare(kb.preview.changes.length, 2)
            find("keybindsScopeAll").click()
            dialog().close()
        }

        function test_import_applies_with_scope_and_shows_undo() {
            kb.chooseImport("file:///tmp/k.json")
            tryCompare(dialog(), "opened", true)
            find("keybindsScopeAshlar").click()
            fake.reply(["import", "/tmp/k.json", "--dry-run", "--only-ashlar"], true, "", { ok: true, plan: suite.plan(2, 1, 0) })
            const importAction = find("keybindsDoImport")
            verify(importAction.enabled)
            importAction.clicked()
            compare(fake.calls[fake.calls.length - 1], ["import", "/tmp/k.json", "--only-ashlar"])
            fake.reply(["import", "/tmp/k.json", "--only-ashlar"], true, "", { ok: true, plan: suite.plan(2, 1, 0), backup: "/s/before-import-1.json" })
            tryCompare(dialog(), "opened", false)
            verify(kb.status.indexOf("Imported") === 0, kb.status)
            verify(kb.status.indexOf("/s/before-import-1.json") >= 0, kb.status)
            find("keybindsScopeAll").click()
        }

        function test_nothing_to_change_disables_import() {
            kb.chooseImport("file:///tmp/k.json")
            fake.reply(["import", "/tmp/k.json", "--dry-run"], true, "", { ok: true, plan: suite.plan(0, 0, 0) })
            verify(!find("keybindsDoImport").enabled)
            dialog().close()
        }

        function test_bad_file_closes_dialog_with_error() {
            kb.chooseImport("file:///tmp/bad.json")
            tryCompare(dialog(), "opened", true)
            fake.reply(["import", "/tmp/bad.json", "--dry-run"], false, "not an Ashlar keybinds export", { ok: false })
            tryCompare(dialog(), "opened", false)
            verify(kb.status.indexOf("not an Ashlar keybinds export") >= 0, kb.status)
        }

        function test_busy_disables_buttons() {
            fake.busy = true
            verify(!find("keybindsExport").enabled)
            verify(!find("keybindsImport").enabled)
            fake.busy = false
            verify(find("keybindsImport").enabled)
        }
    }
}
