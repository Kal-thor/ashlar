"""ashlar-doctor: each check turns gathered facts into OK/WARN/FAIL lines."""
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import ashlar_doctor as doc  # noqa: E402


def statuses(results):
    return {r["name"]: r["status"] for r in results}


class ScriptsTest(unittest.TestCase):
    def test_enabled_and_loaded_is_ok(self):
        r = doc.check_scripts({"scripts": {"ashlar-swallow": {"installed": True, "enabled": True, "loaded": True}}})
        self.assertEqual(statuses(r), {"script swallow": "ok"})

    def test_enabled_but_not_loaded_fails_with_start_hint(self):
        r = doc.check_scripts({"scripts": {"ashlar-swallow": {"installed": True, "enabled": True, "loaded": False}}})
        self.assertEqual(r[0]["status"], "fail")
        self.assertIn("Scripting.start", r[0]["fix"])

    def test_krohnkite_not_loaded_never_suggests_a_live_reload(self):
        r = doc.check_scripts({"scripts": {"krohnkite": {"installed": True, "enabled": True, "loaded": False}}})
        self.assertEqual(r[0]["status"], "fail")
        self.assertIn("log out", r[0]["fix"].lower())
        self.assertNotIn("Scripting", r[0]["fix"])

    def test_disabled_script_is_ok(self):
        r = doc.check_scripts({"scripts": {"ashlar-pip": {"installed": True, "enabled": False, "loaded": False}}})
        self.assertEqual(r[0]["status"], "ok")
        self.assertIn("off", r[0]["message"])

    def test_missing_package_fails_with_install_hint(self):
        r = doc.check_scripts({"scripts": {"ashlar-pip": {"installed": False, "enabled": True, "loaded": False}}})
        self.assertEqual(r[0]["status"], "fail")
        self.assertIn("kpackagetool6", r[0]["fix"])


class EffectsTest(unittest.TestCase):
    def test_effect_paused_by_battery_saver_is_ok(self):
        r = doc.check_effects({"effects": {"diminactive": {"installed": True, "enabled": True, "loaded": False,
                                                           "paused": True}}})
        self.assertEqual(r[0]["status"], "ok")
        self.assertIn("battery saver", r[0]["message"])

    def test_enabled_effect_not_loaded_fails_with_load_hint(self):
        r = doc.check_effects({"effects": {"ashlar_scratchpad_dim": {"installed": True, "enabled": True, "loaded": False,
                                                              "paused": False}}})
        self.assertEqual(r[0]["status"], "fail")
        self.assertIn("loadEffect ashlar_scratchpad_dim", r[0]["fix"])


class BuildsTest(unittest.TestCase):
    def facts(self, state="ok", enabled=True, loaded=True, running="v2 + zen", installed="v2 + zen"):
        return {"builds": [{"name": "border", "label": "animated border", "state": state, "kwin": True,
                            "want": "x", "have": "y"}],
                "markers": {"border": {"effect": "kwin4_effect_shapecorners", "enabled": enabled, "loaded": loaded,
                                       "running": running, "installed": installed}}}

    def test_current_build_loaded_is_ok(self):
        self.assertEqual(statuses(doc.check_builds(self.facts())),
                         {"build border": "ok", "loaded border": "ok"})

    def test_stale_kwin_plugin_fails_with_rebuild_hint(self):
        r = [x for x in doc.check_builds(self.facts(state="stale")) if x["name"] == "build border"][0]
        self.assertEqual(r["status"], "fail")
        self.assertIn("ashlar-rebuild", r["fix"])

    def test_older_build_running_asks_for_relogin(self):
        r = [x for x in doc.check_builds(self.facts(running="v2")) if x["name"] == "loaded border"][0]
        self.assertEqual(r["status"], "warn")
        self.assertIn("log out", r["fix"].lower())

    def test_no_marker_for_this_kwin_means_stock_plugin(self):
        r = [x for x in doc.check_builds(self.facts(running=None)) if x["name"] == "loaded border"][0]
        self.assertEqual(r["status"], "warn")
        self.assertIn("not our build", r["message"])

    def test_disabled_plugin_skips_the_journal_check(self):
        self.assertEqual(statuses(doc.check_builds(self.facts(enabled=False, loaded=False, running=None))),
                         {"build border": "ok"})


class KWinTest(unittest.TestCase):
    def test_updated_kwin_since_login_warns(self):
        r = doc.check_kwin({"kwin": {"pid": 801, "started": 100.0, "libkwin_ctime": 200.0, "plugin_path_ok": True,
                                     "version": "6.8.3-1"}})
        self.assertIn("warn", [x["status"] for x in r])

    def test_missing_plugin_path_fails(self):
        r = doc.check_kwin({"kwin": {"pid": 801, "started": 300.0, "libkwin_ctime": 200.0, "plugin_path_ok": False,
                                     "version": "6.8.2-2.1"}})
        self.assertIn("fail", [x["status"] for x in r])

    def test_no_kwin_fails(self):
        self.assertEqual(doc.check_kwin({"kwin": None})[0]["status"], "fail")


class ShortcutsTest(unittest.TestCase):
    def facts(self, rows, conflicts=(), enabled=("ashlar-scratchpad",)):
        return {"shortcuts": {"rows": rows, "conflicts": list(conflicts)},
                "scripts": {s: {"installed": True, "enabled": s in enabled, "loaded": True}
                            for s in ("ashlar-scratchpad", "ashlar-zen")}}

    def setUp(self):
        self.expected = doc.EXPECTED_SHORTCUTS
        doc.EXPECTED_SHORTCUTS = [("kwin", "ScratchpadToggle", "Meta+S", "ashlar-scratchpad"),
                                  ("kwin", "ZenToggle", "Meta+Z", "ashlar-zen")]

    def tearDown(self):
        doc.EXPECTED_SHORTCUTS = self.expected

    def test_owned_shortcuts_summarise_as_ok(self):
        r = doc.check_shortcuts(self.facts([("kwin", "ScratchpadToggle", "Toggle", ["Meta+S"])]))
        self.assertEqual([x["status"] for x in r], ["ok"])
        self.assertIn("1 of 1", r[0]["message"])

    def test_key_taken_by_another_action_fails_and_names_the_owner(self):
        r = doc.check_shortcuts(self.facts([("kwin", "ScratchpadToggle", "Toggle", []),
                                            ("org.kde.spectacle.desktop", "_launch", "Spectacle", ["Meta+S"])]))
        bad = [x for x in r if x["status"] == "fail"][0]
        self.assertIn("org.kde.spectacle.desktop", bad["message"])

    def test_rebound_action_warns(self):
        r = doc.check_shortcuts(self.facts([("kwin", "ScratchpadToggle", "Toggle", ["Meta+Shift+S"])]))
        self.assertIn("warn", [x["status"] for x in r])

    def test_conflicts_from_the_cheat_sheet_data_warn(self):
        r = doc.check_shortcuts(self.facts([("kwin", "ScratchpadToggle", "Toggle", ["Meta+S"])],
                                           conflicts=[{"key": "Meta+S", "labels": ["A", "B"]}]))
        self.assertIn("warn", [x["status"] for x in r])

    def test_kglobalaccel_unreachable_fails(self):
        r = doc.check_shortcuts({"shortcuts": {"error": "no daemon"}, "scripts": {}})
        self.assertEqual(r[0]["status"], "fail")


class UnitsTest(unittest.TestCase):
    def unit(self, **kw):
        base = {"LoadState": "loaded", "ActiveState": "active", "SubState": "waiting", "UnitFileState": "enabled",
                "Result": "success", "matches_source": True}
        base.update(kw)
        return base

    def test_enabled_path_waiting_is_ok(self):
        r = doc.check_units({"units": {"ashlar-krohnkite-guard.path": self.unit()}})
        self.assertEqual(r[0]["status"], "ok")

    def test_enabled_path_inactive_fails(self):
        r = doc.check_units({"units": {"ashlar-krohnkite-guard.path": self.unit(ActiveState="inactive", SubState="dead")}})
        self.assertEqual(r[0]["status"], "fail")
        self.assertIn("systemctl --user start ashlar-krohnkite-guard.path", r[0]["fix"])

    def test_disabled_optional_unit_is_ok(self):
        r = doc.check_units({"units": {"ashlar-login-order.service": self.unit(
            UnitFileState="disabled", ActiveState="inactive", SubState="dead")}})
        self.assertEqual(r[0]["status"], "ok")

    def test_disabled_rebuild_watcher_warns(self):
        r = doc.check_units({"units": {"ashlar-rebuild.path": self.unit(
            UnitFileState="disabled", ActiveState="inactive", SubState="dead")}})
        self.assertEqual(r[0]["status"], "warn")

    def test_battery_saver_enabled_must_run(self):
        r = doc.check_units({"units": {"ashlar-battery-saver.service": self.unit(
            ActiveState="failed", SubState="failed", Result="exit-code")}})
        self.assertEqual(r[0]["status"], "fail")

    def test_failed_oneshot_fails(self):
        r = doc.check_units({"units": {"ashlar-reopen.service": self.unit(
            ActiveState="failed", SubState="failed", Result="exit-code")}})
        self.assertEqual(r[0]["status"], "fail")
        self.assertIn("journalctl --user -u ashlar-reopen.service", r[0]["fix"])

    def test_missing_unit_file_fails(self):
        r = doc.check_units({"units": {"ashlar-krohnkite-guard.path": self.unit(LoadState="not-found")}})
        self.assertEqual(r[0]["status"], "fail")

    def test_installed_unit_differing_from_source_warns(self):
        r = doc.check_units({"units": {"ashlar-krohnkite-guard.path": self.unit(matches_source=False)}})
        self.assertEqual(r[0]["status"], "warn")

    def test_obsolete_border_rebuild_units_warn(self):
        r = doc.check_units({"units": {"ashlar-border-rebuild.path": self.unit()}})
        self.assertEqual(r[0]["status"], "warn")
        self.assertIn("disable", r[0]["fix"])


class GuardHelperTest(unittest.TestCase):
    def test_guard_exit_codes_map_to_levels(self):
        for code, level in ((0, "ok"), (1, "fail"), (2, "warn")):
            r = doc.check_guard({"guard": {"code": code, "summary": "73 ok"}})
            self.assertEqual(r[0]["status"], level)

    def test_helper_reply_is_ok(self):
        self.assertEqual(doc.check_helper({"helper": {"ok": True, "detail": "app.slice", "ms": 80}})[0]["status"],
                         "ok")

    def test_helper_failure_fails(self):
        r = doc.check_helper({"helper": {"ok": False, "detail": "timeout", "ms": 5000}})
        self.assertEqual(r[0]["status"], "fail")


class ConfigTest(unittest.TestCase):
    def facts(self, kwinrc=None, kdeglobals=None, battery=None):
        rc = {"Plugins": {"krohnkiteEnabled": "true"}, "Script-krohnkite": {"floatSkipPagerWindows": "true"}}
        for g, kv in (kwinrc or {}).items():
            rc.setdefault(g, {}).update(kv)
        return {"kwinrc": rc, "kdeglobals": kdeglobals or {}, "battery": battery or {"active": False,
                                                                                     "profile": "balanced"}}

    def test_sane_config_is_ok(self):
        self.assertEqual({x["status"] for x in doc.check_config(self.facts())}, {"ok"})

    def test_scratchpad_needs_float_skip_pager(self):
        r = doc.check_config(self.facts({"Script-krohnkite": {"floatSkipPagerWindows": "false"}}))
        self.assertIn("fail", [x["status"] for x in r])

    def test_layout_order_zero_warns(self):
        r = doc.check_config(self.facts({"Script-krohnkite": {"monocleLayoutOrder": "0"}}))
        self.assertIn("warn", [x["status"] for x in r])

    def test_focus_under_mouse_warns(self):
        r = doc.check_config(self.facts({"Windows": {"FocusPolicy": "FocusStrictlyUnderMouse"}}))
        self.assertIn("warn", [x["status"] for x in r])


    def test_bad_float_sizes_warn(self):
        r = doc.check_config(self.facts({"Script-ashlar-float-tools": {"Sizes": "40,abc,300"}}))
        self.assertIn("warn", [x["status"] for x in r])

    def test_animations_left_off_without_battery_saver_warns(self):
        r = doc.check_config(self.facts(kdeglobals={"KDE": {"AnimationDurationFactor": "0"}}))
        self.assertIn("warn", [x["status"] for x in r])

    def test_battery_saver_stuck_on_warns(self):
        r = doc.check_config(self.facts(battery={"active": True, "profile": "balanced"}))
        bad = [x for x in r if x["status"] == "warn"][0]
        self.assertIn("ashlar-battery-saver --off", bad["fix"])

    IO = "Effect-ashlar_inactive_opacity"

    def test_inactive_transparency_is_a_checked_effect(self):
        self.assertEqual(doc.EFFECTS["ashlar_inactive_opacity"], ("js", False))

    def test_transparency_sane_settings_are_ok(self):
        r = doc.check_config(self.facts({"Plugins": {"ashlar_inactive_opacityEnabled": "true",
                                                     "diminactiveEnabled": "true"},
                                         self.IO: {"Opacity": "90", "Mode": "alongside"}}))
        self.assertEqual({x["status"] for x in r}, {"ok"})

    def test_transparency_bad_opacity_warns(self):
        r = doc.check_config(self.facts({self.IO: {"Opacity": "5"}}))
        self.assertIn("warn", [x["status"] for x in r])

    def test_transparency_instead_of_dimming_with_dim_on_warns(self):
        r = doc.check_config(self.facts({"Plugins": {"ashlar_inactive_opacityEnabled": "true",
                                                     "diminactiveEnabled": "true"},
                                         self.IO: {"Mode": "instead"}}))
        bad = [x for x in r if x["status"] == "warn"]
        self.assertTrue(bad and "instead" in bad[0]["message"])

    def test_native_translucency_inactive_doubles_up_warns(self):
        r = doc.check_config(self.facts({"Plugins": {"ashlar_inactive_opacityEnabled": "true",
                                                     "translucencyEnabled": "true"},
                                         "Effect-translucency": {"Inactive": "80"}}))
        self.assertIn("warn", [x["status"] for x in r])


class ReportTest(unittest.TestCase):
    def test_exit_code_fail_beats_warn(self):
        self.assertEqual(doc.exit_code([{"status": "ok"}, {"status": "warn"}, {"status": "fail"}]), 1)
        self.assertEqual(doc.exit_code([{"status": "ok"}, {"status": "warn"}]), 2)
        self.assertEqual(doc.exit_code([{"status": "ok"}]), 0)

    def test_text_lines_have_level_and_fix(self):
        text = doc.format_text([{"area": "kwin", "name": "x", "status": "fail", "message": "broken", "fix": "do y"}],
                               quiet=False)
        self.assertIn("FAIL", text)
        self.assertIn("fix: do y", text)

    def test_quiet_hides_ok_lines(self):
        text = doc.format_text([{"area": "a", "name": "x", "status": "ok", "message": "fine", "fix": ""}], quiet=True)
        self.assertNotIn("fine", text)

    def test_parse_kconfig_handles_nested_groups(self):
        parsed = doc.parse_kconfig("[Plugins]\na=true\n[Script-krohnkite][Sub]\nb=1\n\n# c\n[Desktops]\nName_1=One\n")
        self.assertEqual(parsed["Plugins"], {"a": "true"})
        self.assertEqual(parsed["Script-krohnkite][Sub"], {"b": "1"})
        self.assertEqual(parsed["Desktops"]["Name_1"], "One")


class KeysReuseTest(unittest.TestCase):
    def test_cheat_sheet_builder_accepts_already_fetched_rows(self):
        import ashlar_keys
        rows = [("kwin", "ScratchpadToggle", "Toggle Scratchpad", ["Meta+S"]),
                ("kwin", "ZenToggle", "Zen", ["Meta+S"])]
        conflicts = ashlar_keys.build(rows)["conflicts"]
        self.assertEqual([c["key"] for c in conflicts], ["Meta+S"])


class ReadOnlyTest(unittest.TestCase):
    def test_checks_never_call_mutating_commands(self):
        """Every subprocess/D-Bus call the doctor makes without --fix is read-only."""
        source = (TOOLS / "ashlar_doctor.py").read_text()
        gather = source.split("def gather", 1)[1].split("\ndef ", 1)[0]
        for verb in ("kwriteconfig6", "unloadEffect", "loadEffect", "unloadScript", "loadScript", "Scripting.start",
                     "\"enable\"", "\"start\"", "\"restart\"", "--accept"):
            self.assertNotIn(verb, gather, f"gather() must stay read-only: found {verb}")
        self.assertIn("--read-only", gather, "ashlar-krohnkite-guard must run without saving its state")



class HoverFocusTest(unittest.TestCase):
    """Popup-aware focus follows mouse (kwin/cursor-focus v3)."""

    def facts(self, policy="FocusFollowsMouse", hover="true", enabled="true", loaded=True, runtime="ClickToFocus"):
        rc = {"Windows": {"FocusPolicy": policy}, "Plugins": {},
              "Effect-ashlar_cursorfocus": {}}
        if hover is not None:
            rc["Effect-ashlar_cursorfocus"]["HoverFocus"] = hover
        if enabled is not None:
            rc["Plugins"]["ashlar_cursorfocusEnabled"] = enabled
        return {"kwinrc": rc, "effects": {"ashlar_cursorfocus": {"enabled": enabled == "true", "loaded": loaded}},
                "focus_runtime": runtime}

    def one(self, facts):
        r = doc.check_hover_focus(facts)
        self.assertEqual(len(r), 1, r)
        return r[0]

    def test_popup_aware_running_is_ok(self):
        r = self.one(self.facts())
        self.assertEqual(r["status"], "ok")
        self.assertIn("popup-aware", r["message"])

    def test_old_build_still_native_warns_until_relogin(self):
        r = self.one(self.facts(runtime="FocusFollowsMouse"))
        self.assertEqual(r["status"], "warn")
        self.assertIn("log out", r["fix"].lower())

    def test_plugin_disabled_warns_popups_close(self):
        r = self.one(self.facts(enabled="false", loaded=False, runtime="FocusFollowsMouse"))
        self.assertEqual(r["status"], "warn")
        self.assertIn("settings page", r["fix"])

    def test_native_choice_and_off_are_ok(self):
        self.assertEqual(self.one(self.facts(hover="false", enabled=None, loaded=False,
                                             runtime="FocusFollowsMouse"))["status"], "ok")
        self.assertEqual(self.one(self.facts(policy="ClickToFocus", runtime="ClickToFocus"))["status"], "ok")

    def test_no_kwin_reports_nothing_runtime_related(self):
        r = self.one(self.facts(runtime=None, loaded=False))
        self.assertEqual(r["status"], "ok")

    def test_is_a_registered_check(self):
        self.assertIn(doc.check_hover_focus, doc.CHECKS)


class WallpaperCheckTest(unittest.TestCase):
    """Theme Manager Phase 3: keys, missing files, timer copy, unreadable state."""
    BASE = {"package": "p", "count": 3, "timer": 15, "timer_config": 15, "recolour": False, "missing": [],
            "index": 1, "managed": True}

    def run_check(self, **kw):
        return doc.check_wallpapers({"wallpapers": dict(self.BASE, **kw)})

    def test_keys_expected(self):
        self.assertIn(("kwin", "WallpaperNext", "Meta+Ctrl+Shift+W", "ashlar-theme-picker"), doc.EXPECTED_SHORTCUTS)
        self.assertIn(("kwin", "WallpaperPrevious", "Meta+Ctrl+Alt+Shift+W", "ashlar-theme-picker"), doc.EXPECTED_SHORTCUTS)
        self.assertIn(doc.check_wallpapers, doc.CHECKS)

    def test_ok_summary(self):
        r = self.run_check()
        self.assertEqual(statuses(r), {"wallpapers": "ok"})
        self.assertIn("3 wallpaper(s), showing 2", r[0]["message"])
        self.assertIn("every 15 min", r[0]["message"])

    def test_timer_copy_out_of_step_warns(self):
        r = self.run_check(timer_config=0)
        self.assertEqual(statuses(r)["wallpaper timer"], "warn")
        self.assertIn("wallpaper refresh", [x for x in r if x["name"] == "wallpaper timer"][0]["fix"])

    def test_missing_files_warn(self):
        self.assertEqual(statuses(self.run_check(missing=["a.jpg"]))["wallpaper files"], "warn")

    def test_unreadable_state_warns(self):
        self.assertEqual(statuses(self.run_check(cycle_error="bad"))["wallpaper state"], "warn")

    def test_not_managed(self):
        r = self.run_check(managed=False, timer=0, timer_config=0)
        self.assertEqual(statuses(r), {"wallpapers": "ok"})
        self.assertIn("doesn't manage", r[0]["message"])

    def test_no_facts(self):
        self.assertEqual(doc.check_wallpapers({}), [])


if __name__ == "__main__":
    unittest.main()


class FloatMemoryTest(unittest.TestCase):
    RULES = "org.kde.kate:"

    def facts(self, enabled=True, copy=RULES, state='{"org.kde.konsole": {"x": 1}}', order=(10.0, 20.0)):
        rc = {"Plugins": {"ashlar-float-memoryEnabled": "true" if enabled else "false"},
              "Script-krohnkite": {"floatConfig": self.RULES, "floatSkipPagerWindows": "true"},
              "Script-ashlar-float-memory": {} if copy is None else {"FloatRules": copy}}
        return {"kwinrc": rc, "float_memory": {"enabled": enabled, "state": state,
                                               "loaded_at": order[0], "krohnkite_at": order[1]}}

    def test_in_step_is_ok_and_counts_apps(self):
        r = doc.check_float_memory(self.facts())
        self.assertEqual([x["status"] for x in r], ["ok"])
        self.assertIn("1 app", r[0]["message"])

    def test_rules_copy_out_of_step_warns_with_a_fix(self):
        r = doc.check_float_memory(self.facts(copy="old:"))
        self.assertEqual(statuses(r)["float-memory rules"], "warn")
        self.assertIn("Script-ashlar-float-memory", r[0]["fix"])

    def test_broken_state_file_warns(self):
        r = doc.check_float_memory(self.facts(state="{nope"))
        self.assertEqual(statuses(r)["float-memory state"], "warn")

    def test_loaded_after_krohnkite_warns_with_login_order(self):
        r = doc.check_float_memory(self.facts(order=(30.0, 20.0)))
        self.assertEqual(statuses(r)["float-memory order"], "warn")
        self.assertIn("ashlar-login-order", r[0]["fix"])

    def test_disabled_checks_nothing(self):
        self.assertEqual(doc.check_float_memory(self.facts(enabled=False, copy="old:", state="{nope")), [])

    def test_is_a_known_script(self):
        self.assertIn("ashlar-float-memory", doc.SCRIPTS)


class MarkerTest(unittest.TestCase):
    def test_binary_marker_stays_inside_one_string(self):
        import tempfile
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(b"\x00ASHLAR_CURSORFOCUS: hover mode native\x00\x00other\x00"
                    b"ASHLAR_CURSORFOCUS: popup-aware hover v3 loaded\x00")
        self.assertEqual(doc.binary_marker(Path(f.name), doc.MARKERS["cursorfocus"][1]), "popup-aware hover v3")
        Path(f.name).unlink()


class ThemePickerTest(unittest.TestCase):
    """kwin/theme-picker: expected key, leftover test pick, empty list."""

    def test_known_script_and_key(self):
        self.assertIn("ashlar-theme-picker", doc.SCRIPTS)
        self.assertIn(("kwin", "ThemePicker", "Meta+Ctrl+Shift+Space", "ashlar-theme-picker"), doc.EXPECTED_SHORTCUTS)

    def test_reports_offered_count(self):
        r = doc.check_theme_picker({"theme_picker": {"test_pick": False, "enabled": True, "offered": 5, "preset": "ours"}})
        self.assertEqual(statuses(r), {"theme picker": "ok"})
        self.assertIn("5 theme", r[0]["message"])

    def test_leftover_test_pick_warns(self):
        r = doc.check_theme_picker({"theme_picker": {"test_pick": True, "enabled": True, "offered": 5, "preset": "ours"}})
        self.assertEqual(statuses(r)["theme picker test"], "warn")
        self.assertIn("ashlar-themepicker-testpick", r[0]["fix"])

    def test_nothing_to_show_warns_unless_disabled(self):
        f = {"theme_picker": {"test_pick": False, "enabled": True, "offered": 0, "preset": "custom"}}
        self.assertEqual(statuses(doc.check_theme_picker(f))["theme picker"], "warn")
        f["theme_picker"]["enabled"] = False
        self.assertEqual(doc.check_theme_picker(f), [])

    def test_no_facts_no_results(self):
        self.assertEqual(doc.check_theme_picker({}), [])

    # picker styles
    def _style(self, style, **thumbs):
        t = {"files": 7, "mb": 2.0, "stale_tmp": 0, "missing": 0, "magick": True}
        t.update(thumbs)
        return doc.check_theme_picker({"theme_picker": {"test_pick": False, "enabled": True, "offered": 5,
                                                        "style": style, "thumbs": t}})

    def test_known_or_absent_style_is_ok(self):
        for s in (None, "grid", "list", "carousel", "blades", " Blades "):
            r = self._style(s)
            self.assertEqual(statuses(r), {"theme picker": "ok", "picker style": "ok"}, s)
        self.assertIn("2 made on the next open", self._style("blades", missing=2)[1]["message"])

    def test_unknown_style_warns(self):
        r = self._style("fancy")
        self.assertEqual(statuses(r)["picker style"], "warn")
        self.assertIn("fancy", r[1]["message"])
        self.assertIn("--delete", r[1]["fix"])

    def test_cache_problems_warn(self):
        self.assertEqual(statuses(self._style("grid", mb=500))["picker cache"], "warn")
        self.assertEqual(statuses(self._style("grid", stale_tmp=2))["picker cache"], "warn")
        self.assertEqual(statuses(self._style("blades", magick=False))["picker cache"], "warn")
        self.assertNotIn("picker cache", statuses(self._style("grid", magick=False)))   # only Blades needs it

    def test_thumb_cache_facts_are_read_only(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "k-1-10x10.jpg").write_bytes(b"x" * 1000)
            (p / ".k-2.99.tmp.jpg").write_bytes(b"x")
            old = time.time() - 3600
            os.utime(p / ".k-2.99.tmp.jpg", (old, old))
            before = sorted(os.listdir(p))
            f = doc.thumb_cache_facts(p, missing=1)
            self.assertEqual((f["files"], f["stale_tmp"], f["missing"]), (1, 1, 1))
            self.assertEqual(sorted(os.listdir(p)), before)
            self.assertEqual(doc.thumb_cache_facts(p / "absent")["files"], 0)


class OverlayFadeTest(unittest.TestCase):
    """ashlar_overlay_fade keeps Scale from zooming the overlay menus' dimmed backdrop."""

    def facts(self, enabled=True, loaded=True, installed=True, scale=True):
        return {"effects": {"ashlar_overlay_fade": {"installed": installed, "enabled": enabled,
                                                        "loaded": loaded, "paused": False}},
                "scale_loaded": scale}

    def test_is_a_checked_effect_on_by_default(self):
        self.assertEqual(doc.EFFECTS["ashlar_overlay_fade"], ("js", True))
        self.assertIn(doc.check_overlay_fade, doc.CHECKS)

    def test_loaded_is_quiet_here(self):        # check_effects prints its OK line
        self.assertEqual(doc.check_overlay_fade(self.facts()), [])

    def test_switched_off_while_scale_runs_warns(self):
        r = doc.check_overlay_fade(self.facts(enabled=False, loaded=False))
        self.assertEqual(r[0]["status"], "warn")
        self.assertIn("loadEffect ashlar_overlay_fade", r[0]["fix"])

    def test_off_without_scale_is_fine(self):
        self.assertEqual(doc.check_overlay_fade(self.facts(enabled=False, loaded=False, scale=False)), [])

    def test_enabled_not_loaded_is_left_to_check_effects(self):
        self.assertEqual(doc.check_overlay_fade(self.facts(loaded=False)), [])
        r = doc.check_effects(self.facts(loaded=False))
        self.assertEqual(r[0]["status"], "fail")

    # menu animation keys
    def with_keys(self, **keys):
        f = self.facts()
        f["kwinrc"] = {"Effect-ashlar_overlay_fade": keys}
        return f

    def test_valid_menu_animation_keys_are_quiet(self):
        self.assertEqual(doc.check_overlay_fade(self.with_keys(
            MenuAnimation="custom", MenuSpeed="relaxed", CustomDimDuration="120", CustomCardStyle="slide",
            CustomCardDuration="0", CustomEasing="OutBack", FadeInDuration="100")), [])
        self.assertEqual(doc.check_overlay_fade(self.with_keys(MenuAnimation=" Pop ", MenuSpeed="FAST")), [])

    def test_unknown_preset_speed_style_easing_warn(self):
        r = doc.check_overlay_fade(self.with_keys(MenuAnimation="wobble", MenuSpeed="warp",
                                                  CustomCardStyle="zoom", CustomEasing="outback"))
        self.assertEqual([x["status"] for x in r], ["warn"] * 4)
        self.assertIn("MenuAnimation='wobble'", r[0]["message"])
        self.assertIn("Menu animation", r[0]["fix"])

    def test_out_of_range_durations_warn(self):
        r = doc.check_overlay_fade(self.with_keys(CustomDimDuration="1500", CustomCardDuration="-1",
                                                  FadeOutDuration="fast"))
        self.assertEqual(len(r), 3)
        self.assertTrue(all("0-1000 ms" in x["message"] for x in r))

    def test_debug_flag_left_behind_warns(self):
        f = self.facts(); f["menuanim_debug"] = True
        r = doc.check_overlay_fade(f)
        self.assertEqual(r[0]["name"], "menu animation debug")
        self.assertIn(doc.MENUANIM_DEBUG_FLAG, r[0]["fix"])
        import ashlar_menuanim
        self.assertEqual(doc.MENUANIM_DEBUG_FLAG, ashlar_menuanim.DEBUG_FLAG)
