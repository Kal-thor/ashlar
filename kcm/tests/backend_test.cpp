#include <QSignalSpy>
#include "ashlar.h"
#include <QTest>
#include <QFile>
#include <QDir>
#include <KConfig>
#include <KConfigGroup>
#include <QQmlEngine>
#include <QQmlContext>
#include <QQmlComponent>
#include <KLocalizedContext>
#include <KLocalizedString>
#include <QQuickWindow>
#include <QQuickItem>
#include <QJsonDocument>
#include <QJsonArray>
#include <QJsonObject>
#include <QFileInfo>
#include <QDBusConnection>
#include <QDBusMessage>
#include <QSettings>
#include <QStandardPaths>
#include <QPainter>
#include <QLinearGradient>
#include <QJSValue>
#include <functional>


// The page builds each tab (its own FormLayout) only when it is first shown. Find a control
// by objectName: in the tabs built so far first, otherwise by opening tab after tab. The
// tab holding it is left current, so a grab shows it. Not found = absent from every tab.
template<typename T = QObject>
static T *tabChild(QObject *page, const char *name)
{
    auto holderTab = [page](QObject *o) {
        for (QObject *p = o; p && p != page; p = p->parent())
            if (p->objectName().startsWith(QLatin1String("tab_"))) return p->property("tab").toInt();
        return -1;
    };
    T *found = page->findChild<T *>(QString::fromLatin1(name));
    for (int i = 0; !found && i < page->property("tabCount").toInt(); ++i) {
        page->setProperty("currentTab", i);
        found = page->findChild<T *>(QString::fromLatin1(name));
    }
    if (found && holderTab(found) >= 0) page->setProperty("currentTab", holderTab(found));
    return found;
}

class BackendTest : public QObject {
    Q_OBJECT
private Q_SLOTS:
    void initTestCase() {
        KLocalizedString::setApplicationDomain("kcm_ashlar");
        if (QDir::homePath().contains("kcm-test.")) themeSetup();
    }
    void focusControls() {
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        auto cursor = tabChild<QObject>(page.data(), "cursorFocusEnabled");
        auto hover = tabChild<QObject>(page.data(), "hoverFocusEnabled");
        QVERIFY2(cursor && hover, "independent focus controls missing");
        auto aware = tabChild<QObject>(page.data(), "popupAwareHover");
        auto skip = tabChild<QObject>(page.data(), "hoverSkipClasses");
        QVERIFY2(aware && skip, "popup-aware hover controls missing");
        const QString cf = QStringLiteral("Effect-ashlar_cursorfocus");
        auto pluginOn = [&] { return kcm.get("kwinrc", "Plugins", "ashlar_cursorfocusEnabled", false).toBool(); };
        QVERIFY(!cursor->property("checked").toBool());
        QVERIFY(!hover->property("checked").toBool());
        QCOMPARE(skip->property("text").toString(), QString("krunner,org.kde.krunner,org.qt-project.qml"));
        // Hover on: native FFM in kwinrc (the fallback without the plugin) plus
        // popup-aware mode, which needs the plugin; the cursor warp stays off.
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setHoverFocus", Q_ARG(QVariant, true)));
        QCOMPARE(kcm.get("kwinrc", "Windows", "FocusPolicy", "").toString(), QString("FocusFollowsMouse"));
        QVERIFY(!kcm.get("kwinrc", "Windows", "AutoRaise", true).toBool());
        QVERIFY(kcm.get("kwinrc", cf, "HoverFocus", false).toBool());
        QVERIFY(aware->property("checked").toBool());
        QVERIFY(pluginOn());
        QVERIFY(!kcm.get("kwinrc", cf, "CursorFollowsFocus", true).toBool());
        QVERIFY(!cursor->property("checked").toBool());
        // Plain native hover: the plugin is not needed.
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setPopupAware", Q_ARG(QVariant, false)));
        QVERIFY(!kcm.get("kwinrc", cf, "HoverFocus", true).toBool());
        QVERIFY(!pluginOn());
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setPopupAware", Q_ARG(QVariant, true)));
        QVERIFY(pluginOn());
        // Cursor follows focus is its own key now; the plugin serves both.
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setCursorFollows", Q_ARG(QVariant, true)));
        QVERIFY(kcm.get("kwinrc", cf, "CursorFollowsFocus", false).toBool());
        QVERIFY(cursor->property("checked").toBool());
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setHoverFocus", Q_ARG(QVariant, false)));
        QCOMPARE(kcm.get("kwinrc", "Windows", "FocusPolicy", "").toString(), QString("ClickToFocus"));
        QVERIFY(pluginOn()); // still needed for the cursor warp
        QVERIFY(kcm.get("kwinrc", cf, "HoverFocus", false).toBool()); // remembered for next time
        QVERIFY(!skip->property("enabled").toBool());
        // Re-enabling hover keeps an explicit "popup-aware off" choice.
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setPopupAware", Q_ARG(QVariant, false)));
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setHoverFocus", Q_ARG(QVariant, true)));
        QVERIFY(!kcm.get("kwinrc", cf, "HoverFocus", true).toBool());
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setPopupAware", Q_ARG(QVariant, true)));
        QVERIFY(skip->property("enabled").toBool());
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setHoverFocus", Q_ARG(QVariant, false)));
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setCursorFollows", Q_ARG(QVariant, false)));
        QVERIFY(!pluginOn());
        // Older configs: an enabled plugin without the key means cursor follows focus.
        kcm.load(); // drop the staged edits above; nothing was saved yet
        KConfig disk("kwinrc", KConfig::SimpleConfig);
        KConfigGroup(&disk, "Plugins").writeEntry("ashlar_cursorfocusEnabled", true); disk.sync();
        kcm.load();
        QVERIFY(cursor->property("checked").toBool());
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setHoverFocus", Q_ARG(QVariant, false)));
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setCursorFollows", Q_ARG(QVariant, true)));
        QVERIFY(!KConfigGroup(&disk, "Windows").hasKey("FocusPolicy"));
        kcm.save(); disk.reparseConfiguration();
        QCOMPARE(KConfigGroup(&disk, "Windows").readEntry("FocusPolicy", QString()), QString("ClickToFocus"));
        QVERIFY(KConfigGroup(&disk, "Plugins").readEntry("ashlar_cursorfocusEnabled", false));
        QVERIFY(KConfigGroup(&disk, cf).readEntry("CursorFollowsFocus", false));
        // Cursor destination presets: centre-if-outside, centre-always, upper centre.
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setCursorPreset", Q_ARG(QVariant, 1)));
        QCOMPARE(kcm.get("kwinrc", cf, "OnlyOutside", true).toBool(), false);
        QCOMPARE(kcm.get("kwinrc", cf, "YPercent", 0).toInt(), 50);
        QCOMPARE(page->property("cursorPresetIndex").toInt(), 1);
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setCursorPreset", Q_ARG(QVariant, 2)));
        QCOMPARE(kcm.get("kwinrc", cf, "OnlyOutside", false).toBool(), true);
        QCOMPARE(kcm.get("kwinrc", cf, "YPercent", 0).toInt(), 30);
        QCOMPARE(page->property("cursorPresetIndex").toInt(), 2);
        kcm.set("kwinrc", cf, "XPercent", 70); // any other position is Custom
        QCOMPARE(page->property("cursorPresetIndex").toInt(), 3);
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setCursorPreset", Q_ARG(QVariant, 0)));
        QCOMPARE(page->property("cursorPresetIndex").toInt(), 0);
        QCOMPARE(kcm.get("kwinrc", cf, "XPercent", 0).toInt(), 50);
        kcm.save();
        KConfigGroup(&disk, cf).deleteGroup();
        if (!qEnvironmentVariableIsEmpty("KCM_SCREENSHOT_DIR")) {
            kcm.set("kwinrc", "Windows", "FocusPolicy", "FocusFollowsMouse");
            kcm.set("kwinrc", cf, "HoverFocus", true);
            auto item = qobject_cast<QQuickItem *>(page.data()); QVERIFY(item);
            QQuickWindow window; window.resize(1000, 900);
            item->setParentItem(window.contentItem()); item->setWidth(1000); item->setHeight(900);
            window.show(); QTest::qWait(700);
            auto flick = page->property("flickable").value<QObject *>(); QVERIFY(flick);
            flick->setProperty("contentY", tabChild<QQuickItem>(page.data(), "focusSection")->y() - 25);
            QTest::qWait(500);
            QVERIFY(window.grabWindow().save(qEnvironmentVariable("KCM_SCREENSHOT_DIR") + "/focus-pointer.png"));
            item->setParentItem(nullptr);
        }
        // Do not contaminate the isolated tests that follow.
        KConfigGroup(&disk, "Windows").deleteGroup();
        KConfigGroup(&disk, "Plugins").deleteEntry("ashlar_cursorfocusEnabled"); disk.sync();
    }
    void desktopLayoutControls() {
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        QVERIFY2(tabChild<QObject>(page.data(), "desktopLayoutsSection"), "per-desktop layout controls missing");
        QVERIFY(tabChild<QObject>(page.data(), "jumpLastWindowEnabled"));
        QCOMPARE(kcm.get("kwinrc", "Script-krohnkite", "screenDefaultLayout", "").toString(), QString());
        kcm.set("kwinrc", "Script-krohnkite", "screenDefaultLayout", "HDMI-1:Work:Tile,:Elsewhere:Spiral");
        QVariant ok;
        QVERIFY(QMetaObject::invokeMethod(page.data(), "assignDesktopLayout", Q_RETURN_ARG(QVariant, ok), Q_ARG(QVariant, "Work"), Q_ARG(QVariant, "binaryTree")));
        QVERIFY(ok.toBool());
        QCOMPARE(kcm.get("kwinrc", "Script-krohnkite", "screenDefaultLayout", "").toString(), QString(":Work:binaryTree,HDMI-1:Work:Tile,:Elsewhere:Spiral"));
        QVERIFY(QMetaObject::invokeMethod(page.data(), "assignDesktopLayout", Q_RETURN_ARG(QVariant, ok), Q_ARG(QVariant, "Bad:Name"), Q_ARG(QVariant, "monocle")));
        QVERIFY(!ok.toBool());
        QVERIFY(QMetaObject::invokeMethod(page.data(), "assignDesktopLayout", Q_RETURN_ARG(QVariant, ok), Q_ARG(QVariant, "Work"), Q_ARG(QVariant, "")));
        QCOMPARE(kcm.get("kwinrc", "Script-krohnkite", "screenDefaultLayout", "").toString(), QString("HDMI-1:Work:Tile,:Elsewhere:Spiral"));
        QVERIFY(QMetaObject::invokeMethod(page.data(), "applyDesktopLayoutPreset", Q_ARG(QVariant, 1)));
        auto rules = kcm.get("kwinrc", "Script-krohnkite", "screenDefaultLayout", "").toString();
        QVERIFY(rules.contains(":Desktop 1:binaryTree")); QVERIFY(rules.contains(":Desktop 3:monocle"));
        QCOMPARE(kcm.get("kwinrc", "Script-krohnkite", "layoutPerDesktop", false).toBool(), true);
        KConfig disk("kwinrc", KConfig::SimpleConfig);
        QVERIFY(!KConfigGroup(&disk, "Script-krohnkite").hasKey("screenDefaultLayout"));
        kcm.save(); disk.reparseConfiguration();
        QCOMPARE(KConfigGroup(&disk, "Script-krohnkite").readEntry("screenDefaultLayout", QString()), rules);
        if (!qEnvironmentVariableIsEmpty("KCM_SCREENSHOT_DIR")) {
            auto item=qobject_cast<QQuickItem *>(page.data()); QVERIFY(item);
            QQuickWindow window; window.resize(1000,900); item->setParentItem(window.contentItem()); item->setWidth(1000); item->setHeight(900);
            window.show(); QTest::qWait(500);
            QVERIFY2(tabChild<QObject>(page.data(), "desktopLayoutPreset")->property("width").toReal() >= 280, "desktop preset label is clipped");
            auto flick=page->property("flickable").value<QObject *>(); QVERIFY(flick);
            flick->setProperty("contentY",tabChild<QQuickItem>(page.data(), "desktopLayoutsSection")->y()-25);
            QTest::qWait(500); QVERIFY(window.grabWindow().save(qEnvironmentVariable("KCM_SCREENSHOT_DIR")+"/desktop-layouts.png")); item->setParentItem(nullptr);
        }
    }
    void renderEditor() {
        if (qEnvironmentVariableIsEmpty("KCM_SCREENSHOT_DIR")) QSKIP("Opt-in visual capture");
        Ashlar kcm(nullptr, KPluginMetaData());
        kcm.load();
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        auto item = qobject_cast<QQuickItem *>(page.data());
        QVERIFY(item);
        QQuickWindow window; window.resize(1000, 900);
        item->setParentItem(window.contentItem()); item->setWidth(1000); item->setHeight(900);
        QVERIFY(QMetaObject::invokeMethod(page.data(), "editRule", Q_ARG(QVariant, -1)));
        QMetaObject::invokeMethod(page.data(), "draftSet", Q_ARG(QVariant, "cls"), Q_ARG(QVariant, "org.kde.kate"));
        QMetaObject::invokeMethod(page.data(), "draftSet", Q_ARG(QVariant, "name"), Q_ARG(QVariant, "Kate"));
        window.show(); QTest::qWait(700);
        auto flick = page->property("flickable").value<QObject *>(); QVERIFY(flick);
        auto section = tabChild<QQuickItem>(page.data(), "appRulesSection"); QVERIFY(section);
        flick->setProperty("contentY", section->y() - 25);
        QTest::qWait(500);
        QVERIFY(window.grabWindow().save(qEnvironmentVariable("KCM_SCREENSHOT_DIR") + "/rules-editor.png"));
        page->setProperty("editingRule", -2);
        kcm.set("kwinrc", "Script-ashlar-app-rules", "Setups", "[{\"name\":\"Work\",\"apps\":[{\"app\":\"org.kde.kate\",\"desktop\":2}]}]");
        QTest::qWait(300);
        section = tabChild<QQuickItem>(page.data(), "savedSetupsSection"); QVERIFY(section);
        flick->setProperty("contentY", section->y() - 25);
        QTest::qWait(500);
        QVERIFY(window.grabWindow().save(qEnvironmentVariable("KCM_SCREENSHOT_DIR") + "/setups-editor.png"));
        section = tabChild<QQuickItem>(page.data(), "gapsSection"); QVERIFY(section);
        flick->setProperty("contentY", section->y() - 25);
        QTest::qWait(500);
        QVERIFY(window.grabWindow().save(qEnvironmentVariable("KCM_SCREENSHOT_DIR") + "/smart-gaps-pin.png"));
        item->setParentItem(nullptr);
    }
    void jumpLiveApply() {
        if (!qEnvironmentVariableIsSet("KCM_JUMP_ENABLED")) QSKIP("Opt-in jump runtime toggle");
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        kcm.set("kwinrc", "Plugins", "ashlar-jump-last-windowEnabled", qEnvironmentVariableIntValue("KCM_JUMP_ENABLED") != 0);
        kcm.save(); QTest::qWait(1200);
        QVERIFY2(kcm.errorText().isEmpty(), qPrintable(kcm.errorText()));
    }
    void zenLiveApply() {
        if (!qEnvironmentVariableIsSet("KCM_ZEN_ENABLED")) QSKIP("Opt-in Zen runtime toggle");
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        kcm.set("kwinrc", "Plugins", "ashlar-zenEnabled", qEnvironmentVariableIntValue("KCM_ZEN_ENABLED") != 0);
        kcm.save(); QTest::qWait(1200);
        QVERIFY2(kcm.errorText().isEmpty(), qPrintable(kcm.errorText()));
    }
    void zenControls() {
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        QVERIFY(tabChild<QObject>(page.data(), "ashlar-zenEnabled"));
        auto scope = tabChild<QObject>(page.data(), "zenScope"); QVERIFY(scope);
        QVERIFY(QMetaObject::invokeMethod(scope, "activated", Q_ARG(int, 1)));
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-zen", "Scope", "session").toString(), QStringLiteral("desktop"));
        auto preset = tabChild<QObject>(page.data(), "zenPreset"); QVERIFY(preset);
        QVERIFY(QMetaObject::invokeMethod(preset, "activated", Q_ARG(int, 1)));
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-zen", "Borders", true).toBool(), false);
        QVERIFY(QMetaObject::invokeMethod(preset, "activated", Q_ARG(int, 0)));
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-zen", "Borders", false).toBool(), true);
        if (!qEnvironmentVariableIsEmpty("KCM_SCREENSHOT_DIR")) {
            auto item = qobject_cast<QQuickItem *>(page.data()); QVERIFY(item);
            QQuickWindow window; window.resize(1000, 900);
            item->setParentItem(window.contentItem()); item->setWidth(1000); item->setHeight(900);
            window.show(); QTest::qWait(500);
            auto flick = page->property("flickable").value<QObject *>(); QVERIFY(flick);
            auto section = tabChild<QQuickItem>(page.data(), "ashlar-zenEnabled"); QVERIFY(section);
            flick->setProperty("contentY", section->y() - 65);
            QTest::qWait(500);
            QVERIFY(window.grabWindow().save(qEnvironmentVariable("KCM_SCREENSHOT_DIR") + "/zen-settings.png"));
            item->setParentItem(nullptr);
        }
    }
    void pinLiveApply() {
        if (!qEnvironmentVariableIsSet("KCM_PIN_ENABLED")) QSKIP("Opt-in pin runtime toggle");
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        const bool enabled = qEnvironmentVariableIntValue("KCM_PIN_ENABLED") != 0;
        kcm.set("kwinrc", "Plugins", "ashlar-pin-windowEnabled", enabled);
        kcm.save(); QTest::qWait(1200);
        QVERIFY2(kcm.errorText().isEmpty(), qPrintable(kcm.errorText()));
    }
    void smartGapsAndPinControls() {
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        QVERIFY(tabChild<QObject>(page.data(), "smartGapsPreset"));
        QVERIFY2(tabChild<QObject>(page.data(), "smartGapsShortcut"), "smart gaps shortcut control missing");
        QVERIFY(tabChild<QObject>(page.data(), "pinWindowEnabled"));
        QVERIFY(QMetaObject::invokeMethod(page.data(), "applySmartGaps", Q_ARG(QVariant, 1)));
        QCOMPARE(kcm.get("kwinrc", "Script-krohnkite", "soleWindowNoGaps", false).toBool(), true);
        QCOMPARE(kcm.get("kwinrc", "Script-krohnkite", "soleWindowNoBorders", false).toBool(), false);
        KConfig disk("kwinrc", KConfig::SimpleConfig);
        QVERIFY(!KConfigGroup(&disk, "Script-krohnkite").hasKey("soleWindowNoGaps"));
        kcm.save(); disk.reparseConfiguration();
        QVERIFY(KConfigGroup(&disk, "Script-krohnkite").readEntry("soleWindowNoGaps", false));
        QVERIFY(QMetaObject::invokeMethod(page.data(), "applySmartGaps", Q_ARG(QVariant, 0)));
        kcm.save(); disk.reparseConfiguration();
        QVERIFY(!KConfigGroup(&disk, "Script-krohnkite").readEntry("soleWindowNoGaps", true));
    }
    void floatingControls() {
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        QVERIFY2(tabChild<QObject>(page.data(), "floatingSection"), "Floating windows section missing");
        QVERIFY(tabChild<QObject>(page.data(), "floatToolsEnabled"));
        auto sizes = tabChild<QObject>(page.data(), "floatSizes"); QVERIFY(sizes);
        QCOMPARE(sizes->property("currentIndex").toInt(), 0);   // default 40,60,80
        QVERIFY(QMetaObject::invokeMethod(sizes, "activated", Q_ARG(int, 1)));
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-float-tools", "Sizes", "").toString(), QStringLiteral("50,80"));
        KConfig disk("kwinrc", KConfig::SimpleConfig);
        QVERIFY(!KConfigGroup(&disk, "Script-ashlar-float-tools").hasKey("Sizes"));
        kcm.save(); disk.reparseConfiguration();
        QCOMPARE(KConfigGroup(&disk, "Script-ashlar-float-tools").readEntry("Sizes", QString()), QStringLiteral("50,80"));
        kcm.set("kwinrc", "Script-ashlar-float-tools", "Sizes", "35,70"); QTest::qWait(50);
        QCOMPARE(sizes->property("currentIndex").toInt(), 3);   // unknown list shows Custom
        if (!qEnvironmentVariableIsEmpty("KCM_SCREENSHOT_DIR")) {
            auto item = qobject_cast<QQuickItem *>(page.data()); QVERIFY(item);
            QQuickWindow window; window.resize(1000, 900);
            item->setParentItem(window.contentItem()); item->setWidth(1000); item->setHeight(900);
            window.show(); QTest::qWait(700);
            auto flick = page->property("flickable").value<QObject *>(); QVERIFY(flick);
            flick->setProperty("contentY", tabChild<QQuickItem>(page.data(), "floatingSection")->y() - 25);
            QTest::qWait(500);
            QVERIFY(window.grabWindow().save(qEnvironmentVariable("KCM_SCREENSHOT_DIR") + "/floating-windows.png"));
            item->setParentItem(nullptr);
        }
    }
    // Fullscreen/fill and dwindle split controls (kwin/fullscreen-fill, kwin/dwindle-splits).
    void fullscreenSplitControls() {
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        QVERIFY2(tabChild<QObject>(page.data(), "fullscreenSection"), "Fullscreen and splits section missing");
        auto fill = tabChild<QObject>(page.data(), "fullscreenFillEnabled"); QVERIFY(fill);
        auto splits = tabChild<QObject>(page.data(), "dwindleSplitsEnabled"); QVERIFY(splits);
        auto osd = tabChild<QObject>(page.data(), "preselectOsd"); QVERIFY(osd);
        QVERIFY(tabChild<QObject>(page.data(), "toggleSplitKey"));
        QCOMPARE(osd->property("checked").toBool(), true);          // OSD on by default
        QVERIFY(QMetaObject::invokeMethod(osd, "toggle"));
        QVERIFY(QMetaObject::invokeMethod(osd, "toggled"));
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-dwindle-splits", "PreselectOsd", true).toBool(), false);
        QVERIFY(QMetaObject::invokeMethod(fill, "toggle"));
        QVERIFY(QMetaObject::invokeMethod(fill, "toggled"));
        QCOMPARE(kcm.get("kwinrc", "Plugins", "ashlar-fullscreen-fillEnabled", false).toBool(), true);
        KConfig disk("kwinrc", KConfig::SimpleConfig);
        QVERIFY(!KConfigGroup(&disk, "Script-ashlar-dwindle-splits").hasKey("PreselectOsd"));   // staged until Apply
        kcm.save(); disk.reparseConfiguration();
        QCOMPARE(KConfigGroup(&disk, "Script-ashlar-dwindle-splits").readEntry("PreselectOsd", true), false);
        QCOMPARE(KConfigGroup(&disk, "Plugins").readEntry("ashlar-fullscreen-fillEnabled", false), true);
        if (!qEnvironmentVariableIsEmpty("KCM_SCREENSHOT_DIR")) {
            auto item = qobject_cast<QQuickItem *>(page.data()); QVERIFY(item);
            QQuickWindow window; window.resize(1000, 900);
            item->setParentItem(window.contentItem()); item->setWidth(1000); item->setHeight(900);
            window.show(); QTest::qWait(700);
            auto flick = page->property("flickable").value<QObject *>(); QVERIFY(flick);
            flick->setProperty("contentY", tabChild<QQuickItem>(page.data(), "fullscreenSection")->y() - 25);
            QTest::qWait(500);
            QVERIFY(window.grabWindow().save(qEnvironmentVariable("KCM_SCREENSHOT_DIR") + "/fullscreen-splits.png"));
            item->setParentItem(nullptr);
        }
    }
    // Float memory section (kwin/float-memory: kwinrc [Script-ashlar-float-memory], state file).
    void floatMemoryControls() {
        const QString state = QStandardPaths::writableLocation(QStandardPaths::GenericStateLocation)
            + QStringLiteral("/ashlar/float-memory.conf");
        QDir().mkpath(QFileInfo(state).absolutePath());
        {
            QSettings s(state, QSettings::IniFormat);
            s.setValue("apps", QStringLiteral(R"({"org.kde.kwrite":{"cls":"org.kde.kwrite","app":"org.kde.kwrite","x":1,"y":2,"w":300,"h":200,"t":200},)"
                                              R"("org.kde.konsole":{"cls":"org.kde.konsole","app":"org.kde.konsole","x":3,"y":4,"w":900,"h":600,"t":100}})"));
        }
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        const QVariantList apps = kcm.floatMemoryApps();
        QCOMPARE(apps.size(), 2);
        QCOMPARE(apps[0].toMap()["key"].toString(), QStringLiteral("org.kde.konsole"));   // sorted by key
        QCOMPARE(apps[0].toMap()["w"].toInt(), 900);
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        QVERIFY2(tabChild<QObject>(page.data(), "floatMemorySection"), "Float memory section missing");
        auto enabled = tabChild<QObject>(page.data(), "floatMemoryEnabled"); QVERIFY(enabled);
        auto geometry = tabChild<QObject>(page.data(), "floatMemoryGeometry"); QVERIFY(geometry);
        auto list = tabChild<QObject>(page.data(), "floatMemoryList"); QVERIFY(list);
        QCOMPARE(enabled->property("checked").toBool(), true);    // on by default
        QCOMPARE(geometry->property("checked").toBool(), true);
        QCOMPARE(list->property("count").toInt(), 2);
        QVERIFY(QMetaObject::invokeMethod(page.data(), "forgetFloatApp", Q_ARG(QVariant, "org.kde.konsole")));
        const QJsonObject forget = QJsonDocument::fromJson(
            kcm.get("kwinrc", "Script-ashlar-float-memory", "Forget", "{}").toString().toUtf8()).object();
        QVERIFY(forget.value("org.kde.konsole").toDouble() > 200);
        QTest::qWait(50);
        QCOMPARE(list->property("count").toInt(), 1);
        QVERIFY(QMetaObject::invokeMethod(page.data(), "forgetAllFloatApps"));
        QVERIFY(kcm.get("kwinrc", "Script-ashlar-float-memory", "ForgetAllBefore", 0).toDouble() > 200);
        QTest::qWait(50);
        QCOMPARE(list->property("count").toInt(), 0);
        QVERIFY(QMetaObject::invokeMethod(geometry, "toggle"));
        QVERIFY(QMetaObject::invokeMethod(geometry, "toggled"));
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-float-memory", "RememberGeometry", true).toBool(), false);
        // The float rules box keeps float-memory's copy in step (explicit rules win).
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setRules", Q_ARG(QVariant, "org.kde.kate:")));
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-float-memory", "FloatRules", "").toString(), QStringLiteral("org.kde.kate:"));
        kcm.save();
        KConfig disk("kwinrc", KConfig::SimpleConfig);
        QCOMPARE(KConfigGroup(&disk, "Script-ashlar-float-memory").readEntry("RememberGeometry", true), false);
        QVERIFY(KConfigGroup(&disk, "Script-ashlar-float-memory").readEntry("ForgetAllBefore", 0.0) > 200);
        if (!qEnvironmentVariableIsEmpty("KCM_SCREENSHOT_DIR")) {
            QFile::remove(state);
            {
                QSettings s(state, QSettings::IniFormat);
                s.setValue("apps", QStringLiteral(R"({"org.kde.konsole":{"cls":"org.kde.konsole","app":"org.kde.konsole","x":3,"y":4,"w":900,"h":600,"t":9e15}})"));
            }
            kcm.load(); QTest::qWait(50);
            auto item = qobject_cast<QQuickItem *>(page.data()); QVERIFY(item);
            QQuickWindow window; window.resize(1000, 900);
            item->setParentItem(window.contentItem()); item->setWidth(1000); item->setHeight(900);
            window.show(); QTest::qWait(700);
            auto flick = page->property("flickable").value<QObject *>(); QVERIFY(flick);
            flick->setProperty("contentY", tabChild<QQuickItem>(page.data(), "floatMemorySection")->y() - 25);
            QTest::qWait(500);
            QVERIFY(window.grabWindow().save(qEnvironmentVariable("KCM_SCREENSHOT_DIR") + "/float-memory.png"));
            item->setParentItem(nullptr);
        }
        QFile::remove(state);
    }
    // Power menu section (kwin/power-menu, kwinrc [Script-ashlar-power-menu]).
    void powerMenuControls() {
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        QVERIFY2(tabChild<QObject>(page.data(), "powerSection"), "Power menu section missing");
        QVERIFY(tabChild<QObject>(page.data(), "powerMenuEnabled"));
        auto entryList = tabChild<QObject>(page.data(), "powerEntryList"); QVERIFY(entryList);
        QCOMPARE(entryList->property("count").toInt(), 7);
        int n = 0;
        for (const char *id : {"lock", "suspend", "hibernate", "logout", "reboot", "firmware", "shutdown"}) {
            QQuickItem *box = nullptr;
            QVERIFY(QMetaObject::invokeMethod(entryList, "itemAt", Q_RETURN_ARG(QQuickItem *, box), Q_ARG(int, n++)));
            QVERIFY2(box && box->objectName() == QStringLiteral("powerEntry_") + id, id);
            QVERIFY(box->property("checked").toBool());
        }
        auto confirm = tabChild<QObject>(page.data(), "powerConfirm"); QVERIFY(confirm);
        QCOMPARE(confirm->property("currentIndex").toInt(), 0);   // default: 5 s countdown
        QVERIFY(QMetaObject::invokeMethod(confirm, "activated", Q_ARG(int, 3)));   // ask to confirm
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-power-menu", "Confirm", "").toString(), QStringLiteral("confirm"));
        QVERIFY(QMetaObject::invokeMethod(confirm, "activated", Q_ARG(int, 1)));   // 3 s countdown
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-power-menu", "Confirm", "").toString(), QStringLiteral("countdown"));
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-power-menu", "CountdownSeconds", 0).toInt(), 3);
        QTest::qWait(50);
        QCOMPARE(confirm->property("currentIndex").toInt(), 1);
        kcm.set("kwinrc", "Script-ashlar-power-menu", "CountdownSeconds", 7); QTest::qWait(50);
        QCOMPARE(confirm->property("currentIndex").toInt(), 4);   // unknown length shows Custom
        // entries: switching one off keeps the others in menu order
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setPowerEntry", Q_ARG(QVariant, "reboot"), Q_ARG(QVariant, false)));
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-power-menu", "Entries", "").toString(),
                 QStringLiteral("lock,suspend,hibernate,logout,firmware,shutdown"));
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setPowerEntry", Q_ARG(QVariant, "reboot"), Q_ARG(QVariant, true)));
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-power-menu", "Entries", "").toString(),
                 QStringLiteral("lock,suspend,hibernate,logout,reboot,firmware,shutdown"));
        KConfig disk("kwinrc", KConfig::SimpleConfig);
        QVERIFY(!KConfigGroup(&disk, "Script-ashlar-power-menu").hasKey("Confirm"));
        kcm.save(); disk.reparseConfiguration();
        QCOMPARE(KConfigGroup(&disk, "Script-ashlar-power-menu").readEntry("CountdownSeconds", 0), 7);
        if (!qEnvironmentVariableIsEmpty("KCM_SCREENSHOT_DIR")) {
            auto item = qobject_cast<QQuickItem *>(page.data()); QVERIFY(item);
            QQuickWindow window; window.resize(1000, 900);
            item->setParentItem(window.contentItem()); item->setWidth(1000); item->setHeight(900);
            window.show(); QTest::qWait(700);
            auto flick = page->property("flickable").value<QObject *>(); QVERIFY(flick);
            flick->setProperty("contentY", tabChild<QQuickItem>(page.data(), "powerSection")->y() - 25);
            QTest::qWait(500);
            QVERIFY(window.grabWindow().save(qEnvironmentVariable("KCM_SCREENSHOT_DIR") + "/power-menu.png"));
            item->setParentItem(nullptr);
        }
    }
    // Keyboard window control (Floating windows section): resize mode + move/snap steps.
    void keyboardControls() {
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        auto mode = tabChild<QObject>(page.data(), "resizeModeEnabled"); QVERIFY(mode);
        QCOMPARE(mode->property("checked").toBool(), true);          // effect on by default
        auto move = tabChild<QObject>(page.data(), "moveStep"); QVERIFY(move);
        auto resize = tabChild<QObject>(page.data(), "resizeStep"); QVERIFY(resize);
        auto timeout = tabChild<QObject>(page.data(), "resizeModeTimeout"); QVERIFY(timeout);
        auto indicator = tabChild<QObject>(page.data(), "resizeModeIndicator"); QVERIFY(indicator);
        QCOMPARE(move->property("currentIndex").toInt(), 1);          // Normal 40 px
        QCOMPARE(resize->property("currentIndex").toInt(), 1);
        QCOMPARE(timeout->property("currentIndex").toInt(), 1);       // 5 s
        QCOMPARE(indicator->property("checked").toBool(), true);
        QVERIFY(QMetaObject::invokeMethod(move, "activated", Q_ARG(int, 0)));
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-float-tools", "MoveStep", 0).toInt(), 20);
        QVERIFY(QMetaObject::invokeMethod(resize, "activated", Q_ARG(int, 2)));
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-float-tools", "ResizeStep", 0).toInt(), 80);
        QVERIFY(QMetaObject::invokeMethod(timeout, "activated", Q_ARG(int, 2)));
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-float-tools", "ResizeModeTimeout", 0).toInt(), 10);
        QVERIFY(QMetaObject::invokeMethod(indicator, "toggled"));
        indicator->setProperty("checked", false); QVERIFY(QMetaObject::invokeMethod(indicator, "toggled"));
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-float-tools", "ResizeModeIndicator", true).toBool(), false);
        KConfig disk("kwinrc", KConfig::SimpleConfig);
        QVERIFY(!KConfigGroup(&disk, "Script-ashlar-float-tools").hasKey("MoveStep"));   // staged until Apply
        kcm.save(); disk.reparseConfiguration();
        QCOMPARE(KConfigGroup(&disk, "Script-ashlar-float-tools").readEntry("MoveStep", 0), 20);
        QCOMPARE(KConfigGroup(&disk, "Script-ashlar-float-tools").readEntry("ResizeModeTimeout", 0), 10);
        kcm.set("kwinrc", "Script-ashlar-float-tools", "MoveStep", 33); QTest::qWait(50);
        QCOMPARE(move->property("currentIndex").toInt(), 3);          // unknown value shows Custom
        kcm.set("kwinrc", "Script-ashlar-float-tools", "ResizeModeTimeout", 7); QTest::qWait(50);
        QCOMPARE(timeout->property("currentIndex").toInt(), 3);
        if (!qEnvironmentVariableIsEmpty("KCM_SCREENSHOT_DIR")) {
            auto item = qobject_cast<QQuickItem *>(page.data()); QVERIFY(item);
            QQuickWindow window; window.resize(1000, 900);
            item->setParentItem(window.contentItem()); item->setWidth(1000); item->setHeight(900);
            window.show(); QTest::qWait(700);
            auto flick = page->property("flickable").value<QObject *>(); QVERIFY(flick);
            flick->setProperty("contentY", tabChild<QQuickItem>(page.data(), "floatingSection")->y() - 25);
            QTest::qWait(500);
            QVERIFY(window.grabWindow().save(qEnvironmentVariable("KCM_SCREENSHOT_DIR") + "/keyboard-control.png"));
            item->setParentItem(nullptr);
        }
    }
    // Health check section: runs ~/.local/bin/ashlar-doctor --json without
    // blocking, shows problems (all rows on request) and offers the rebuild watcher toggle.
    void healthSection() {
        if (!QDir::homePath().contains("kcm-test.")) QSKIP("needs the isolated test HOME (run-backend.sh)");
        const QString doctor = QDir::homePath() + "/.local/bin/ashlar-doctor";
        QFile::remove(doctor);
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        kcm.runHealthCheck();
        QTRY_VERIFY(!kcm.property("healthRunning").toBool());
        QCOMPARE(kcm.property("health").toMap().value("status").toString(), QString("error"));   // not installed
        QFile f(doctor); QVERIFY(f.open(QIODevice::WriteOnly));
        f.write("#!/bin/sh\n[ \"$1\" = --json ] || exit 9\nsleep 0.3\ncat <<'EOF'\n"
                "{\"status\": \"fail\", \"exit\": 1, \"counts\": {\"ok\": 1, \"warn\": 1, \"fail\": 1}, \"results\": ["
                "{\"area\": \"KWin\", \"name\": \"kwin\", \"status\": \"ok\", \"message\": \"KWin fine\", \"fix\": \"\"},"
                "{\"area\": \"plugins\", \"name\": \"b\", \"status\": \"warn\", \"message\": \"old build\", \"fix\": \"log out and in\"},"
                "{\"area\": \"effects\", \"name\": \"e\", \"status\": \"fail\", \"message\": \"dim not loaded\", \"fix\": \"loadEffect\"}]}\n"
                "EOF\nexit 1\n");
        f.close(); f.setPermissions(f.permissions() | QFileDevice::ExeOwner);
        kcm.setUiState("LastTab", 0);   // a previous test may have left another tab current
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        QCOMPARE(page->property("currentTab").toInt(), 0);
        QVERIFY(!kcm.property("healthRunning").toBool());  // not at load: the page opens on another tab
        QVERIFY2(tabChild<QObject>(page.data(), "healthSection"), "Health check section missing");
        QVERIFY(kcm.property("healthRunning").toBool());   // showing the System tab starts a check, without blocking
        QTRY_VERIFY(!kcm.property("healthRunning").toBool());
        QCOMPARE(kcm.property("health").toMap().value("status").toString(), QString("fail"));
        auto summary = tabChild<QObject>(page.data(), "healthSummary"); QVERIFY(summary);
        QCOMPARE(summary->property("text").toString(), QString("1 failure, 1 warning, 1 OK"));
        auto rows = tabChild<QObject>(page.data(), "healthRepeater"); QVERIFY(rows);
        QCOMPARE(rows->property("count").toInt(), 2);   // warn + fail; OK rows hidden
        auto all = tabChild<QObject>(page.data(), "healthShowAll"); QVERIFY(all);
        all->setProperty("checked", true);
        QCOMPARE(rows->property("count").toInt(), 3);
        auto button = tabChild<QObject>(page.data(), "healthCheckButton"); QVERIFY(button);
        QVERIFY(QMetaObject::invokeMethod(button, "clicked"));
        QVERIFY(kcm.property("healthRunning").toBool());
        QTRY_VERIFY(!kcm.property("healthRunning").toBool());
        auto watcher = tabChild<QObject>(page.data(), "rebuildWatcher"); QVERIFY2(watcher, "rebuild watcher toggle missing");
        QVERIFY(!kcm.needsSave());
        if (!qEnvironmentVariableIsEmpty("KCM_SCREENSHOT_DIR")) {
            auto item = qobject_cast<QQuickItem *>(page.data()); QVERIFY(item);
            QQuickWindow window; window.resize(1000, 900);
            item->setParentItem(window.contentItem()); item->setWidth(1000); item->setHeight(900);
            window.show(); QTest::qWait(700);
            auto flick = page->property("flickable").value<QObject *>(); QVERIFY(flick);
            flick->setProperty("contentY", tabChild<QQuickItem>(page.data(), "healthSection")->y() - 25);
            QTest::qWait(500);
            QVERIFY(window.grabWindow().save(qEnvironmentVariable("KCM_SCREENSHOT_DIR") + "/health.png"));
            item->setParentItem(nullptr);
        }
        QFile::remove(doctor);
    }
    void snapshotRequiresMemory() {
        Ashlar kcm(nullptr, KPluginMetaData());
        kcm.load();
        QVERIFY(!kcm.snapshotSetup("Disabled"));
        QVERIFY(kcm.errorText().contains("Desktop Memory"));
    }
    void onlySavedSetupsLoad() {
        Ashlar kcm(nullptr, KPluginMetaData());
        kcm.load();
        bool allowed = true;
        QVERIFY(QMetaObject::invokeMethod(&kcm, "canLoadSetup", Q_RETURN_ARG(bool, allowed), Q_ARG(QString, QString("Missing"))));
        QVERIFY(!allowed);
    }
    void snapshotStagesUntilApply() {
        KConfig seed(QStringLiteral("kwinrc"), KConfig::SimpleConfig);
        KConfigGroup(&seed, "Plugins").writeEntry("ashlar-desktop-memoryEnabled", true);
        seed.sync();
        Ashlar kcm(nullptr, KPluginMetaData());
        kcm.load();
        bool ok = false;
        QVERIFY(QMetaObject::invokeMethod(&kcm, "snapshotSetup", Q_RETURN_ARG(bool, ok), Q_ARG(QString, QString("Work"))));
        QVERIFY(ok);
        const auto staged = kcm.get("kwinrc", "Script-ashlar-app-rules", "Setups", "[]").toString();
        QVERIFY(staged.contains("Work"));
        QVERIFY(staged.contains("konsole"));
        KConfig config(QStringLiteral("kwinrc"), KConfig::SimpleConfig);
        QVERIFY(!KConfigGroup(&config, "Script-ashlar-app-rules").hasKey("Setups"));
        QVERIFY(!kcm.errorText().size());
        kcm.load();
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-app-rules", "Setups", "[]").toString(), QString("[]"));
    }
    void ruleEditorStagesAndRemoves() {
        Ashlar kcm(nullptr, KPluginMetaData());
        kcm.load();
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        QVERIFY2(tabChild<QObject>(page.data(), "appRulesSection"), "Per-app rules section missing");
        QVERIFY(tabChild<QObject>(page.data(), "savedSetupsSection"));
        QVERIFY(QMetaObject::invokeMethod(page.data(), "editRule", Q_ARG(QVariant, -1)));
        const QVariantMap draft{{"name", "Editor Test"}, {"cls", "editor-test"}, {"app", ""}, {"tiling", "float"}};
        for (const auto &entry : draft.asKeyValueRange())
            QVERIFY(QMetaObject::invokeMethod(page.data(), "draftSet", Q_ARG(QVariant, entry.first), Q_ARG(QVariant, entry.second)));
        QVERIFY(QMetaObject::invokeMethod(page.data(), "stageRule"));
        QVERIFY(kcm.get("kwinrc", "Script-ashlar-app-rules", "RuleList", "[]").toString().contains("editor-test"));
        QVERIFY(QMetaObject::invokeMethod(page.data(), "removeRule", Q_ARG(QVariant, 0)));
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-app-rules", "RuleList", "[]").toString(), QString("[]"));
    }
    void liveTransparencyRoundTrip() {
        // Opt-in: Off then Hyprland (90%) through the page functions and the real
        // save() in the LIVE session; checks KWin loads/unloads the effect and leaves
        // Dim inactive alone (alongside), then restores the exact raw keys.
        if (!qEnvironmentVariableIsSet("KCM_LIVE_TRANSPARENCY_TEST")) QSKIP("Opt-in live transparency integration");
        auto kwin = [](const QString &path, const QString &iface, const QString &method, const QVariantList &args) {
            auto msg = QDBusMessage::createMethodCall("org.kde.KWin", path, iface, method);
            msg.setArguments(args);
            return QDBusConnection::sessionBus().call(msg).arguments().value(0);
        };
        auto loaded = [&](const QString &id) { return kwin("/Effects", "org.kde.kwin.Effects", "isEffectLoaded", {id}).toBool(); };
        const QString io = QStringLiteral("Effect-ashlar_inactive_opacity"), eff = QStringLiteral("ashlar_inactive_opacity");
        const QList<QPair<QString, QString>> keys{{"Plugins", "ashlar_inactive_opacityEnabled"}, {"Plugins", "diminactiveEnabled"},
            {io, "Opacity"}, {io, "Mode"}, {io, "FadeDuration"}, {io, "KeepAboveOpaque"}, {io, "ExcludeClasses"}};
        QMap<QString, QString> before; KConfig raw("kwinrc", KConfig::SimpleConfig);
        for (const auto &k : keys) { KConfigGroup g(&raw, k.first);
            if (g.hasKey(k.second)) before[k.first + "/" + k.second] = g.readEntry(k.second, QString()); }
        const bool effBefore = loaded(eff), dimBefore = loaded("diminactive");
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setTransparencyMode", Q_ARG(QVariant, false)));
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setTransparencyPreset", Q_ARG(QVariant, 0)));
        kcm.save(); QTest::qWait(600);
        const bool offEff = loaded(eff), offDim = loaded("diminactive");
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setTransparencyPreset", Q_ARG(QVariant, 2)));
        kcm.save(); QTest::qWait(600);
        const bool onEff = loaded(eff), onDim = loaded("diminactive");
        raw.reparseConfiguration();
        const int onOpacity = KConfigGroup(&raw, io).readEntry("Opacity", 0);
        for (const auto &k : keys) { KConfigGroup g(&raw, k.first); const auto id = k.first + "/" + k.second;
            if (before.contains(id)) g.writeEntry(k.second, before[id]); else g.deleteEntry(k.second); }
        raw.sync();
        kwin("/KWin", "org.kde.KWin", "reconfigure", {});
        if (effBefore != loaded(eff)) kwin("/Effects", "org.kde.kwin.Effects", effBefore ? "loadEffect" : "unloadEffect", {eff});
        kwin("/Effects", "org.kde.kwin.Effects", "reconfigureEffect", {eff}); QTest::qWait(500);
        QMap<QString, QString> after; raw.reparseConfiguration();
        for (const auto &k : keys) { KConfigGroup g(&raw, k.first);
            if (g.hasKey(k.second)) after[k.first + "/" + k.second] = g.readEntry(k.second, QString()); }
        qInfo() << "LIVE transparency round trip: off" << offEff << offDim << "on" << onEff << onDim << onOpacity
                << "restored" << loaded(eff) << loaded("diminactive") << after;
        QVERIFY(!offEff); QCOMPARE(offDim, dimBefore);
        QVERIFY(onEff); QCOMPARE(onDim, dimBefore); QCOMPARE(onOpacity, 90);
        QCOMPARE(after, before); QCOMPARE(loaded(eff), effBefore); QCOMPARE(loaded("diminactive"), dimBefore);
    }
    void liveFocusRoundTrip() {
        // Opt-in: briefly switches popup-aware hover off and on again in the LIVE
        // session through the real save() path, checks KWin's runtime state, then
        // restores the exact raw kwinrc keys (absent stays absent) and the
        // plugin's loaded state.
        if (!qEnvironmentVariableIsSet("KCM_LIVE_FOCUS_TEST")) QSKIP("Opt-in live focus integration");
        auto kwin = [](const QString &path, const QString &iface, const QString &method, const QVariantList &args) {
            auto msg = QDBusMessage::createMethodCall("org.kde.KWin", path, iface, method);
            msg.setArguments(args);
            return QDBusConnection::sessionBus().call(msg).arguments().value(0);
        };
        const QString eff = QStringLiteral("ashlar_cursorfocus");
        auto loaded = [&] { return kwin("/Effects", "org.kde.kwin.Effects", "isEffectLoaded", {eff}).toBool(); };
        auto policy = [&] {
            const auto info = kwin("/KWin", "org.kde.KWin", "supportInformation", {}).toString();
            for (const auto &line : info.split('\n')) if (line.startsWith("focusPolicy:")) return line.mid(12).trimmed();
            return QString();
        };
        const QString cf = QStringLiteral("Effect-ashlar_cursorfocus");
        const QList<QPair<QString, QString>> keys{{"Windows", "FocusPolicy"}, {"Windows", "AutoRaise"},
            {"Windows", "DelayFocusInterval"}, {"Plugins", "ashlar_cursorfocusEnabled"},
            {cf, "HoverFocus"}, {cf, "CursorFollowsFocus"}};
        QMap<QString, QString> before; KConfig raw("kwinrc", KConfig::SimpleConfig);
        for (const auto &k : keys) { KConfigGroup g(&raw, k.first);
            if (g.hasKey(k.second)) before[k.first + "/" + k.second] = g.readEntry(k.second, QString()); }
        const QString policyBefore = policy(); const bool loadedBefore = loaded();
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        // Off: click to focus, plugin unloaded.
        kcm.set("kwinrc", "Plugins", "ashlar_cursorfocusEnabled", false);
        kcm.set("kwinrc", "Windows", "FocusPolicy", "ClickToFocus");
        kcm.save(); QTest::qWait(500);
        const bool offLoaded = loaded(); const QString offPolicy = policy();
        // On, popup-aware: kwinrc says FocusFollowsMouse, the loaded plugin runs KWin as click-to-focus.
        kcm.set("kwinrc", "Plugins", "ashlar_cursorfocusEnabled", true);
        kcm.set("kwinrc", "Windows", "FocusPolicy", "FocusFollowsMouse");
        kcm.set("kwinrc", cf, "HoverFocus", true);
        kcm.set("kwinrc", cf, "CursorFollowsFocus", false);
        kcm.set("kwinrc", "Windows", "AutoRaise", false);
        kcm.save(); QTest::qWait(500);
        const bool onLoaded = loaded(); const QString onPolicy = policy();
        // Exact raw restore, then let KWin and the plugin re-read it.
        raw.reparseConfiguration();
        for (const auto &k : keys) { KConfigGroup g(&raw, k.first); const auto id = k.first + "/" + k.second;
            if (before.contains(id)) g.writeEntry(k.second, before[id]); else g.deleteEntry(k.second); }
        raw.sync();
        if (loadedBefore && !loaded()) kwin("/Effects", "org.kde.kwin.Effects", "loadEffect", {eff});
        if (!loadedBefore && loaded()) kwin("/Effects", "org.kde.kwin.Effects", "unloadEffect", {eff});
        kwin("/Effects", "org.kde.kwin.Effects", "reconfigureEffect", {eff});
        kwin("/KWin", "org.kde.KWin", "reconfigure", {}); QTest::qWait(500);
        qInfo() << "LIVE focus round trip: off" << offLoaded << offPolicy << "on" << onLoaded << onPolicy
                << "restored" << policy() << loaded() << "before" << policyBefore << loadedBefore << before;
        QVERIFY(!offLoaded); QCOMPARE(offPolicy, QString("ClickToFocus"));
        QVERIFY(onLoaded); QCOMPARE(onPolicy, QString("ClickToFocus")); // the plugin took over hover focus
        QCOMPARE(policy(), policyBefore); QCOMPARE(loaded(), loadedBefore);
    }
    void liveRoundTrip() {
        if (!qEnvironmentVariableIsSet("KCM_LIVE_TEST")) QSKIP("Opt-in live helper integration");
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        const auto oldRules = kcm.get("kwinrc", "Script-ashlar-app-rules", "RuleList", "[]").toString();
        const auto oldSetups = kcm.get("kwinrc", "Script-ashlar-app-rules", "Setups", "[]").toString();
        auto rules = QJsonDocument::fromJson(oldRules.toUtf8()).array();
        rules.append(QJsonObject{{"name", "KCM integration probe"}, {"cls", "ashlar-nonexistent-test-app"}, {"opacityActive", 90}});
        kcm.set("kwinrc", "Script-ashlar-app-rules", "RuleList", QString::fromUtf8(QJsonDocument(rules).toJson(QJsonDocument::Compact)));
        kcm.save();
        const bool applied = kcm.errorText().isEmpty();
        KConfig native("kwinrulesrc", KConfig::SimpleConfig);
        const bool compiled = KConfigGroup(&native, "kcm-integration-probe").readEntry("opacityactive", 0) == 90;
        const bool captured = kcm.snapshotSetup("Temporary KCM integration probe");
        const bool stagedOnly = !kcm.canLoadSetup("Temporary KCM integration probe");
        kcm.save();
        const bool loadable = kcm.canLoadSetup("Temporary KCM integration probe");
        // Always restore before assertions, including on an earlier failure.
        kcm.set("kwinrc", "Script-ashlar-app-rules", "RuleList", oldRules);
        kcm.set("kwinrc", "Script-ashlar-app-rules", "Setups", oldSetups);
        kcm.save();
        QVERIFY2(kcm.errorText().isEmpty(), qPrintable(kcm.errorText()));
        QVERIFY(applied); QVERIFY(compiled); QVERIFY(captured); QVERIFY(stagedOnly); QVERIFY(loadable);
        native.reparseConfiguration(); QVERIFY(!native.hasGroup("kcm-integration-probe"));
    }
    // ---- Theme switcher -------------------------------------------------
    static void writeFile(const QString &path, const QByteArray &text, bool exec = false) {
        QDir().mkpath(QFileInfo(path).path());
        QFile f(path); QVERIFY(f.open(QIODevice::WriteOnly)); f.write(text); f.close();
        if (exec) f.setPermissions(f.permissions() | QFileDevice::ExeOwner);
    }
    static QString readLog() {
        QFile f(QDir::homePath() + "/theme-calls.log");
        return f.open(QIODevice::ReadOnly) ? QString::fromUtf8(f.readAll()) : QString();
    }
    static void themeSetup() {
        if (!QDir::homePath().contains("kcm-test.")) qFatal("Theme fixtures require tests/run-backend.sh isolated HOME");
        QFile::remove(QDir::homePath() + "/config/ashlarrc");
        const QString lnf = QDir::homePath() + "/.local/share/plasma/look-and-feel/";
        writeFile(lnf + "test.other/metadata.json", R"({"KPackageStructure": "Plasma/LookAndFeel", "KPlugin": {"Id": "test.other", "Name": "Aaa Other", "Description": "d"}})");
        const QString previewPath = lnf + "test.other/contents/previews/preview.png";
        QDir().mkpath(QFileInfo(previewPath).absolutePath());
        QImage preview(16, 16, QImage::Format_RGB32);
        preview.fill(Qt::darkCyan);
        QVERIFY(preview.save(previewPath));
        QDir().mkpath(lnf + "io.github.kal_thor.ashlar.wallpapertheme.zzz/contents");   // a real package has contents/
        writeFile(lnf + "io.github.kal_thor.ashlar.wallpapertheme.zzz/metadata.json", R"({"KPackageStructure": "Plasma/LookAndFeel", "KPlugin": {"Id": "io.github.kal_thor.ashlar.wallpapertheme.zzz", "Name": "Zzz Ours"}})");
        const QString log = QDir::homePath() + "/theme-calls.log";
        writeFile(QDir::homePath() + "/stubbin/plasma-apply-lookandfeel",
            ("#!/bin/sh\necho \"lnf $*\" >> " + log + "\nkwriteconfig6 --file kdeglobals --group KDE --key LookAndFeelPackage \"$2\"\n").toUtf8(), true);
        writeFile(QDir::homePath() + "/.local/bin/ashlar-theme-extras", ("#!/bin/sh\necho \"extras $*\" >> " + log + "\n").toUtf8(), true);
        if (!qgetenv("PATH").startsWith(QDir::homePath().toUtf8()))
            qputenv("PATH", QByteArray(QDir::homePath().toUtf8() + "/stubbin:" + qgetenv("PATH")));
        KConfig globals(QStringLiteral("kdeglobals"), KConfig::SimpleConfig);
        KConfigGroup(&globals, "KDE").writeEntry("LookAndFeelPackage", "test.other");
        globals.sync();
        QFile::remove(log);
    }
    void globalThemesListed() {
        themeSetup();
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        const auto themes = kcm.globalThemes();
        QVERIFY(themes.size() >= 2);
        QCOMPARE(themes.first().toMap()["id"].toString(), QString("io.github.kal_thor.ashlar.wallpapertheme.zzz"));  // ours first
        QVERIFY(themes.first().toMap()["ours"].toBool());
        bool found = false;
        for (const auto &t : themes) {
            const auto m = t.toMap();
            if (m["id"] == "test.other") {
                found = true;
                QCOMPARE(m["name"].toString(), QString("Aaa Other"));
                QVERIFY(m["preview"].toString().startsWith("file://"));
                QVERIFY(m["preview"].toString().endsWith("/test.other/contents/previews/preview.png"));
                QVERIFY2(!QImage(QUrl(m["preview"].toString()).toLocalFile()).isNull(), "Theme preview must decode as an image");
                QVERIFY(!m["ours"].toBool());
            }
        }
        QVERIFY(found);
        QCOMPARE(kcm.get("lookandfeel", "", "package", "").toString(), QString("test.other"));
    }
    void themeStagesUntilApply() {
        themeSetup();
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        kcm.set("lookandfeel", "", "package", "io.github.kal_thor.ashlar.wallpapertheme.zzz");
        QCOMPARE(kcm.get("lookandfeel", "", "package", "").toString(), QString("io.github.kal_thor.ashlar.wallpapertheme.zzz"));
        QVERIFY(readLog().isEmpty());   // staged only
        kcm.save();
        QVERIFY2(kcm.errorText().isEmpty(), qPrintable(kcm.errorText()));
        QCOMPARE(readLog(), QString("lnf -a io.github.kal_thor.ashlar.wallpapertheme.zzz\nextras apply\n"));
        kcm.load();
        QCOMPARE(kcm.get("lookandfeel", "", "package", "").toString(), QString("io.github.kal_thor.ashlar.wallpapertheme.zzz"));
        // picking another theme and then the current one again must not re-apply it
        QFile::remove(QDir::homePath() + "/theme-calls.log");
        kcm.set("lookandfeel", "", "package", "test.other");
        kcm.set("lookandfeel", "", "package", "io.github.kal_thor.ashlar.wallpapertheme.zzz");
        kcm.save();
        QVERIFY(!readLog().contains("lnf"));
        // a border-mode change re-runs the extras for the current theme only
        kcm.set("ashlarrc", "Theme", "BorderMode", "keep");
        kcm.save();
        QCOMPARE(readLog(), QString("extras apply\n"));
        KConfig own(QStringLiteral("ashlarrc"), KConfig::SimpleConfig);
        QCOMPARE(KConfigGroup(&own, "Theme").readEntry("BorderMode", QString()), QString("keep"));
        // unrelated settings don't touch themes
        QFile::remove(QDir::homePath() + "/theme-calls.log");
        kcm.set("kwinrc", "Unrelated", "ThemeTest", 1);
        kcm.save();
        QVERIFY(readLog().isEmpty());
    }
    void renderLiveThemePicker() {
        if (qEnvironmentVariableIsEmpty("KCM_THEME_PREVIEW")) QSKIP("Opt-in read-only theme preview");
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        auto item = qobject_cast<QQuickItem *>(page.data()); QVERIFY(item);
        QQuickWindow window; window.resize(1100, 1000);
        item->setParentItem(window.contentItem()); item->setWidth(1100); item->setHeight(1000);
        window.show(); QTest::qWait(1200);
        auto flick = page->property("flickable").value<QObject *>(); QVERIFY(flick);
        auto section = tabChild<QQuickItem>(page.data(), "themeSection"); QVERIFY(section);
        flick->setProperty("contentY", section->y() - 25); QTest::qWait(300);
        QVERIFY(window.grabWindow().save(qEnvironmentVariable("KCM_THEME_PREVIEW")));
        qInfo().noquote() << "Current:" << page->property("themeId").toString();
        for (const auto &v : kcm.globalThemes()) qInfo().noquote() << v.toMap()["id"].toString() << v.toMap()["preview"].toString();
        item->setParentItem(nullptr);
    }
    void themeSectionQml() {
        themeSetup();
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        QVERIFY(tabChild<QObject>(page.data(), "themeSection"));
        QVERIFY(!tabChild<QObject>(page.data(), "themeGrid"));          // the page only links to the manager
        QVERIFY(tabChild<QObject>(page.data(), "manageThemes"));
        QCOMPARE(page->property("themeId").toString(), QString("test.other"));
        QCOMPARE(page->property("themeBorderMode").toString(), QString("tuned"));
        kcm.set("lookandfeel", "", "package", "io.github.kal_thor.ashlar.wallpapertheme.zzz");
        QCOMPARE(page->property("themeId").toString(), QString("io.github.kal_thor.ashlar.wallpapertheme.zzz"));
        QVERIFY(page->property("themeEntry").toMap()["ours"].toBool());
        if (!qEnvironmentVariableIsEmpty("KCM_SCREENSHOT_DIR")) {
            auto item = qobject_cast<QQuickItem *>(page.data());
            QQuickWindow window; window.resize(1000, 900);
            item->setParentItem(window.contentItem()); item->setWidth(1000); item->setHeight(900);
            kcm.set("ashlarrc", "Theme", "BorderMode", "custom");
            window.show(); QTest::qWait(900);
            QVERIFY(window.grabWindow().save(qEnvironmentVariable("KCM_SCREENSHOT_DIR") + "/theme-section.png"));
            item->setParentItem(nullptr);
        }
    }
    // Theme picker settings + theme library (tools/ashlar_themelib.py, real script in the
    // sandbox): plugin toggle staged until Apply; library changes saved at once; Manage themes window.
    void themePickerControls() {
        themeSetup();
        const QString lib = QDir::homePath() + "/.local/bin/ashlar-themelib";
        QFile::remove(lib);
        QVERIFY(QFile::link(QStringLiteral(SOURCE_DIR "/../tools/ashlar_themelib.py"), lib));
        QDir().mkpath(QDir::homePath() + "/themes-project");
        qputenv("ASHLAR_THEMES_DIR", QFile::encodeName(QDir::homePath() + "/themes-project"));
        qputenv("ASHLAR_THEME_DATA", QFile::encodeName(QDir::homePath() + "/themes-project"));
        QFile::remove(QDir::homePath() + "/config/ashlar-themes.json");
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        kcm.setUiState("LastTab", 0);   // open on Tiling: a previous test may have left Look current
        QSignalSpy finished(&kcm, &Ashlar::themeLibFinished);
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        QCOMPARE(finished.count(), 0);                                     // not at load: only the Look tab needs it
        QVERIFY(QMetaObject::invokeMethod(page.data(), "showTab", Q_ARG(QVariant, QVariant(QStringLiteral("look")))));
        QVERIFY(finished.wait(15000));                                     // the Look tab asks for the library when first shown
        QVERIFY2(finished.last().at(1).toBool(), qPrintable(finished.last().at(2).toString()));
        // first run: what the old picker showed (no keys = my wallpaper themes) starts on
        QCOMPARE(page->property("pickerCount").toInt(), 1);
        const auto ids = [&]() { QStringList out; for (const auto &t : page->property("gridThemes").toList()) out << t.toMap()["id"].toString(); return out; };
        QVERIFY(ids().contains("test.other") && ids().contains("io.github.kal_thor.ashlar.wallpapertheme.zzz"));
        QVERIFY(QFile::exists(QDir::homePath() + "/config/ashlar-themes.json"));
        QVERIFY(tabChild<QObject>(page.data(), "themePickerSection"));
        QVERIFY(tabChild<QObject>(page.data(), "manageThemes"));
        QVERIFY(!tabChild<QObject>(page.data(), "themePickerPreset"));        // replaced by the library
        auto enabled = tabChild<QObject>(page.data(), "themePickerEnabled"); QVERIFY(enabled);
        QVERIFY(enabled->property("checked").toBool());                  // on by default
        // library changes land at once (no Apply) and the grid/summary follow
        kcm.themeLib({"set", "test.other", "picker", "1"});
        QVERIFY(finished.wait(15000));
        QCOMPARE(page->property("pickerCount").toInt(), 2);
        kcm.themeLib({"rename", "test.other", "Renamed Other"});
        QVERIFY(finished.wait(15000));
        QCOMPARE(page->property("themeEntry").toMap()["name"].toString(), QString("Renamed Other"));
        kcm.themeLib({"set", "test.other", "hidden", "1"});
        QVERIFY(finished.wait(15000));
        QVERIFY(!ids().contains("test.other"));                           // hidden themes leave the grid
        QCOMPARE(page->property("pickerCount").toInt(), 1);
        kcm.themeLib({"bogus"});
        QVERIFY(finished.wait(15000));
        QVERIFY(!finished.last().at(1).toBool());
        QVERIFY(finished.last().at(2).toString().contains("unknown command"));
        // the Manage themes window opens on the same library
        QVERIFY(QMetaObject::invokeMethod(page.data(), "openThemeManager"));
        auto win = page->property("themeManagerWindow").value<QObject *>();
        QVERIFY2(win, "Theme Manager window must be created");
        QVERIFY(finished.wait(15000));                                    // it refreshes the library when shown
        auto grid = win->findChild<QObject *>("themeGrid"); QVERIFY(grid);
        QCOMPARE(grid->property("count").toInt(), page->property("gridThemes").toList().size());   // test.other is hidden
        if (!qEnvironmentVariableIsEmpty("KCM_SCREENSHOT_DIR")) {
            QTest::qWait(800);
            auto qw = qobject_cast<QQuickWindow *>(win); QVERIFY(qw);
            QVERIFY(qw->grabWindow().save(qEnvironmentVariable("KCM_SCREENSHOT_DIR") + "/theme-manager.png"));
        }
        QMetaObject::invokeMethod(win, "close");
        // Repeater delegates aren't findChild-able: go through the Repeater.
        auto extras = tabChild<QObject>(page.data(), "themeExtras"); QVERIFY(extras);
        QQuickItem *btopItem = nullptr;
        QVERIFY(QMetaObject::invokeMethod(extras, "itemAt", Q_RETURN_ARG(QQuickItem *, btopItem), Q_ARG(int, 1)));
        QObject *btop = btopItem; QVERIFY(btop);
        QCOMPARE(btop->objectName(), QString("themeExtra_Btop"));
        QVERIFY(btop->property("checked").toBool());
        // btop extra and the plugin switch stage like everything else
        btop->setProperty("checked", false); QVERIFY(QMetaObject::invokeMethod(btop, "toggled"));
        QCOMPARE(kcm.get("ashlarrc", "Theme", "Btop", true).toBool(), false);
        enabled->setProperty("checked", false); QVERIFY(QMetaObject::invokeMethod(enabled, "toggled"));
        KConfig disk("kwinrc", KConfig::SimpleConfig);
        QVERIFY(!KConfigGroup(&disk, "Plugins").hasKey("ashlar-theme-pickerEnabled"));   // staged until Apply
        kcm.save(); disk.reparseConfiguration();
        QCOMPARE(KConfigGroup(&disk, "Plugins").readEntry("ashlar-theme-pickerEnabled", true), false);
        KConfig own(QStringLiteral("ashlarrc"), KConfig::SimpleConfig);
        QCOMPARE(KConfigGroup(&own, "Theme").readEntry("Btop", true), false);
        QVERIFY(readLog().contains("extras apply"));     // a changed extra re-runs the theme extras
        enabled->setProperty("checked", true);
        kcm.defaults(); QTest::qWait(50);
        QCOMPARE(kcm.get("ashlarrc", "Theme", "Btop", false).toBool(), true);
        qunsetenv("ASHLAR_THEMES_DIR");
        qunsetenv("ASHLAR_THEME_DATA");
    }
    // Picker style: staged until Apply, written to [Script-ashlar-theme-picker] Style,
    // greyed out with the picker off, Defaults = grid, unknown values show as Grid.
    void themePickerStyleControls() {
        {   // themePickerControls leaves the picker switched off on disk
            KConfig rc("kwinrc", KConfig::SimpleConfig);
            KConfigGroup(&rc, "Plugins").writeEntry("ashlar-theme-pickerEnabled", true);
            KConfigGroup(&rc, "Script-ashlar-theme-picker").deleteEntry("Style");
            rc.sync();
        }
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        auto combo = tabChild<QObject>(page.data(), "themePickerStyle"); QVERIFY(combo);
        auto enabled = tabChild<QObject>(page.data(), "themePickerEnabled"); QVERIFY(enabled);
        QCOMPARE(combo->property("count").toInt(), 4);
        QCOMPARE(combo->property("currentIndex").toInt(), 0);                 // absent = Grid
        QCOMPARE(combo->property("currentText").toString(), QString("Grid"));
        QVERIFY(combo->property("enabled").toBool());
        QVERIFY(qobject_cast<QQuickItem *>(combo)->property("implicitWidth").toReal() > 0);
        KConfig disk("kwinrc", KConfig::SimpleConfig);
        const QStringList want = {"grid", "list", "carousel", "blades"};
        for (int i = 3; i >= 1; --i) {
            combo->setProperty("currentIndex", i);
            QVERIFY(QMetaObject::invokeMethod(combo, "activated", Q_ARG(int, i)));
            QCOMPARE(kcm.get("kwinrc", "Script-ashlar-theme-picker", "Style", "grid").toString(), want[i]);
        }
        disk.reparseConfiguration();
        QVERIFY(!KConfigGroup(&disk, "Script-ashlar-theme-picker").hasKey("Style"));   // staged until Apply
        QVERIFY(kcm.needsSave());
        kcm.save(); disk.reparseConfiguration();
        QCOMPARE(KConfigGroup(&disk, "Script-ashlar-theme-picker").readEntry("Style", QString()), QString("list"));
        kcm.load();
        QCOMPARE(combo->property("currentIndex").toInt(), 1);                 // follows the saved value
        // off: the style can't be changed
        enabled->setProperty("checked", false); QVERIFY(QMetaObject::invokeMethod(enabled, "toggled"));
        QVERIFY(!combo->property("enabled").toBool());
        kcm.load();
        QVERIFY(combo->property("enabled").toBool());
        // Defaults = grid
        kcm.defaults(); QTest::qWait(50);
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-theme-picker", "Style", "x").toString(), QString("grid"));
        QCOMPARE(combo->property("currentIndex").toInt(), 0);
        kcm.load();
        // an unknown value (hand-edited) shows as Grid, like the helper treats it
        KConfigGroup(&disk, "Script-ashlar-theme-picker").writeEntry("Style", "Fancy"); disk.sync();
        kcm.load();
        QCOMPARE(combo->property("currentIndex").toInt(), 0);
        KConfigGroup(&disk, "Script-ashlar-theme-picker").writeEntry("Style", " Blades"); disk.sync();
        kcm.load();
        QCOMPARE(combo->property("currentIndex").toInt(), 3);
        KConfigGroup(&disk, "Script-ashlar-theme-picker").deleteEntry("Style"); disk.sync();
    }
    // Opt-in, real HOME + real session: opens the Theme Manager window on screen with the real
    // library, saves a grab to $KCM_LIVE_THEME_MANAGER and keeps it open for
    // $KCM_LIVE_THEME_MANAGER_WAIT seconds (default 3) so it can be driven by hand.
    // Read-only unless someone clicks in it.
    void liveThemeManager() {
        const QString out = qEnvironmentVariable("KCM_LIVE_THEME_MANAGER");
        if (out.isEmpty()) QSKIP("Opt-in: KCM_LIVE_THEME_MANAGER=<png>");
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        QSignalSpy finished(&kcm, &Ashlar::themeLibFinished);
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        QVERIFY(QMetaObject::invokeMethod(page.data(), "showTab", Q_ARG(QVariant, QVariant(QStringLiteral("look")))));
        QVERIFY(finished.wait(15000));
        QVERIFY(QMetaObject::invokeMethod(page.data(), "openThemeManager"));
        auto win = qobject_cast<QQuickWindow *>(page->property("themeManagerWindow").value<QObject *>());
        QVERIFY(win);
        QVERIFY(finished.wait(15000));
        // Optional: select a theme and scroll its edit panel to the Wallpapers section (Phase 3), or with
        // KCM_LIVE_THEME_MANAGER_COLOURS=1|<keys JSON> open its colour editor (Phase 4, preview only: no save).
        const QString select = qEnvironmentVariable("KCM_LIVE_THEME_MANAGER_SELECT");
        const QString colours = qEnvironmentVariable("KCM_LIVE_THEME_MANAGER_COLOURS");
        if (!select.isEmpty()) {
            auto view = win->findChild<QObject *>(QStringLiteral("themeManagerView"));
            QVERIFY(view);
            view->setProperty("selectedId", select);
            QTest::qWait(500);
            if (!colours.isEmpty()) {
                QVERIFY(QMetaObject::invokeMethod(view, "editColoursById", Q_ARG(QVariant, select), Q_ARG(QVariant, false)));
                QVERIFY(finished.wait(30000));
                if (colours != QStringLiteral("1")) {
                    QVERIFY(QMetaObject::invokeMethod(view, "applyColourKeys", Q_ARG(QVariant, colours)));
                    QVERIFY(finished.wait(30000));
                }
                QTest::qWait(500);
            }
            auto wp = win->findChild<QQuickItem *>(colours.isEmpty() ? QStringLiteral("wallpaperPanel")
                                                                     : QStringLiteral("colourSection"));
            QVERIFY(wp);
            for (QQuickItem *p = wp->parentItem(); p; p = p->parentItem()) {
                if (p->metaObject()->indexOfProperty("contentY") >= 0) {
                    const qreal y = wp->mapToItem(p->property("contentItem").value<QQuickItem *>(), QPointF(0, 0)).y();
                    const qreal maxY = qMax<qreal>(0, p->property("contentHeight").toReal() - p->height());
                    p->setProperty("contentY", qMin(maxY, qMax<qreal>(0, y - (colours.isEmpty() ? 120 : 40))));
                    break;
                }
            }
        }
        QTest::qWait(1500);
        QVERIFY(win->grabWindow().save(out));
        const int wait = qEnvironmentVariableIntValue("KCM_LIVE_THEME_MANAGER_WAIT");
        QTest::qWait(1000 * (wait > 0 ? wait : 3));
        QMetaObject::invokeMethod(win, "close");
    }
    // Theme Manager Phase 5 through the real backend + themelib (sandbox; real ktheme, fake build.py): the
    // new-theme wizard analyses, previews and creates (lands in My themes, picker off, selected); export and
    // import round trip (a clash comes back renamed); Open Aether is disabled when Aether isn't installed.
    // KCM_SCREENSHOT_DIR=<dir> saves theme-wizard.png, theme-wizard-grey.png and theme-export.png.
    void themeWizardQml() {
        themeSetup();
        const QString tool = QDir::homePath() + "/.local/bin/ashlar-themelib";
        QFile::remove(tool);
        QVERIFY(QFile::link(QStringLiteral(SOURCE_DIR "/../tools/ashlar_themelib.py"), tool));
        const QString proj = QDir::homePath() + "/themes-phase5";
        QDir(proj).removeRecursively();
        writeFile(proj + "/themes.json", "{\"themes\": []}\n");
        writeFile(proj + "/build.py", R"PY(
import json, os, sys, time
from pathlib import Path
here = Path(__file__).resolve().parent
def render_preview(t, png, w=1600, h=1000):
    Path(png).parent.mkdir(parents=True, exist_ok=True)
    Path(png).write_bytes(b"preview")
if __name__ == "__main__":
    ids = sys.argv[sys.argv.index("--only") + 1:]
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    for t in json.loads((here / "themes.json").read_text())["themes"]:
        if t["id"] in ids:
            pid = t.get("package") or "io.github.kal_thor.ashlar.wallpapertheme." + t["id"]
            d = data / "plasma/look-and-feel" / pid
            (d / "contents/previews").mkdir(parents=True, exist_ok=True)
            (d / "metadata.json").write_text(json.dumps({"KPackageStructure": "Plasma/LookAndFeel", "KPlugin": {"Id": pid, "Name": t["name"]}}))
)PY");
        qputenv("ASHLAR_THEMES_DIR", QFile::encodeName(proj));
        qputenv("ASHLAR_THEME_DATA", QFile::encodeName(proj));
        qputenv("ASHLAR_AETHER", "");
        const QString pics = QDir::homePath() + "/Pictures";
        QDir().mkpath(pics);
        auto gradient = [](const QString &path, const char *a, const char *b) {
            QImage img(480, 300, QImage::Format_RGB32);
            QPainter painter(&img);
            QLinearGradient g(0, 0, 480, 300);
            g.setColorAt(0, QColor(a)); g.setColorAt(1, QColor(b));
            painter.fillRect(img.rect(), g);
            painter.end();
            return img.save(path);
        };
        const QString wp = pics + "/rusty-harbour_wallpaper-1920x1080.png";
        QVERIFY(gradient(wp, "#14202c", "#c8803c"));
        QVERIFY(gradient(pics + "/fog.png", "#2a2a2a", "#cfcfcf"));
        QFile::remove(QDir::homePath() + "/config/ashlar-themes.json");
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        QSignalSpy finished(&kcm, &Ashlar::themeLibFinished);
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        QVERIFY(QMetaObject::invokeMethod(page.data(), "showTab", Q_ARG(QVariant, QVariant(QStringLiteral("look")))));
        QVERIFY(finished.wait(15000));
        QVERIFY(QMetaObject::invokeMethod(page.data(), "openThemeManager"));
        auto win = qobject_cast<QQuickWindow *>(page->property("themeManagerWindow").value<QObject *>());
        QVERIFY(win);
        QVERIFY(finished.wait(15000));
        win->resize(1500, 900);
        auto view = win->findChild<QObject *>(QStringLiteral("themeManagerView")); QVERIFY(view);
        auto aether = win->findChild<QObject *>(QStringLiteral("openAether")); QVERIFY(aether);
        QVERIFY(!aether->property("enabled").toBool());                       // not installed (ASHLAR_AETHER="")
        QVERIFY(win->findChild<QObject *>(QStringLiteral("importButton")));
        // ---- wizard: grey picture first (named accents offered), then the real one
        QVERIFY(QMetaObject::invokeMethod(view, "openWizard"));
        auto wiz = win->findChild<QObject *>(QStringLiteral("themeWizard")); QVERIFY(wiz);
        QTRY_VERIFY(wiz->property("opened").toBool());
        const QString shots = qEnvironmentVariable("KCM_SCREENSHOT_DIR");
        QVERIFY(QMetaObject::invokeMethod(wiz, "chooseWallpaper", Q_ARG(QVariant, QVariant(pics + "/fog.png"))));
        QTRY_VERIFY_WITH_TIMEOUT(wiz->property("fresh").toBool(), 60000);
        auto jsMap = [](const QVariant &v) {
            return v.metaType() == QMetaType::fromType<QJSValue>() ? v.value<QJSValue>().toVariant().toMap() : v.toMap();
        };
        QVERIFY(jsMap(wiz->property("analysis")).value("grey").toBool());
        if (!shots.isEmpty()) { QTest::qWait(600); QVERIFY(win->grabWindow().save(shots + "/theme-wizard-grey.png")); }
        QVERIFY(QMetaObject::invokeMethod(wiz, "chooseWallpaper", Q_ARG(QVariant, QVariant(wp))));
        QTRY_VERIFY_WITH_TIMEOUT(wiz->property("fresh").toBool(), 60000);
        QCOMPARE(wiz->property("themeName").toString(), QString("Rusty Harbour"));
        QVERIFY(QMetaObject::invokeMethod(wiz, "choose", Q_ARG(QVariant, QVariant(QStringLiteral("tint"))),
                                          Q_ARG(QVariant, QVariant(QStringLiteral("soft")))));
        QTRY_VERIFY_WITH_TIMEOUT(wiz->property("fresh").toBool(), 60000);
        QVERIFY(wiz->property("canCreate").toBool());
        QVERIFY(jsMap(wiz->property("lint")).value("ok").toBool());
        if (!shots.isEmpty()) { QTest::qWait(600); QVERIFY(win->grabWindow().save(shots + "/theme-wizard.png")); }
        QVERIFY(QMetaObject::invokeMethod(wiz, "create"));
        QTRY_VERIFY_WITH_TIMEOUT(!wiz->property("visible").toBool(), 120000);
        const QString pid = "io.github.kal_thor.ashlar.wallpapertheme.rusty-harbour";
        QTRY_COMPARE(view->property("selectedId").toString(), pid);
        QCOMPARE(view->property("currentView").toString(), QString("folder:mine"));
        QVariantMap made;
        for (const auto &t : kcm.themeLibrary().value("themes").toList())
            if (t.toMap().value("id") == pid) made = t.toMap();
        QVERIFY(!made.isEmpty());
        QVERIFY(!made.value("picker").toBool());                              // new themes start off
        QCOMPARE(made.value("folders").toList(), QVariantList{QStringLiteral("mine")});
        QVERIFY(!readLog().contains("lnf"));                                   // never applied
        // ---- export (the panel's button runs this after the save dialog) and import it back
        const QString out = QDir::homePath() + "/rusty.ashlartheme";
        QVERIFY(QMetaObject::invokeMethod(view, "exportTo", Q_ARG(QVariant, QVariant(pid)),
                                          Q_ARG(QVariant, QVariant(QUrl::fromLocalFile(out).toString())),
                                          Q_ARG(QVariant, QVariant(QStringLiteral("Rusty Harbour")))));
        QTRY_VERIFY_WITH_TIMEOUT(QFile::exists(out) && !kcm.themeLibraryBusy(), 60000);
        QTRY_VERIFY(view->property("lastInfo").toString().startsWith("Saved rusty.ashlartheme"));
        if (!shots.isEmpty()) {          // a real right-click on the card: its menu with Export…
            std::function<QQuickItem *(QQuickItem *)> named = [&](QQuickItem *it) -> QQuickItem * {
                if (it->objectName() == QStringLiteral("card_") + pid) return it;
                for (QQuickItem *c : it->childItems())
                    if (QQuickItem *f = named(c)) return f;
                return nullptr;
            };
            QQuickItem *cardItem = named(win->contentItem());
            QVERIFY(cardItem);
            const QPointF at = cardItem->mapToScene(QPointF(cardItem->width() / 2, cardItem->height() / 3));
            QTest::mouseClick(win, Qt::RightButton, {}, at.toPoint());
            QTest::qWait(700);
            QVERIFY(win->grabWindow().save(shots + "/theme-export.png"));
            QTest::keyClick(win, Qt::Key_Escape);
            QTest::qWait(300);
        }
        QVERIFY(QMetaObject::invokeMethod(view, "importFrom", Q_ARG(QVariant, QVariant(QUrl::fromLocalFile(out).toString()))));
        QTRY_COMPARE_WITH_TIMEOUT(view->property("selectedId").toString(), pid + "-2", 120000);
        QVERIFY(view->property("lastInfo").toString().contains("Rusty Harbour (2)"));
        QMetaObject::invokeMethod(win, "close");
        qunsetenv("ASHLAR_THEMES_DIR");
        qunsetenv("ASHLAR_THEME_DATA");
        qunsetenv("ASHLAR_AETHER");
    }
    // Inactive transparency (ashlar_inactive_opacity): Off / presets / Custom,
    // alongside or instead of Dim inactive, battery-saver option.
    void transparencyControls() {
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        QVERIFY2(tabChild<QObject>(page.data(), "transparencySection"), "Inactive transparency section missing");
        auto preset = tabChild<QObject>(page.data(), "transparencyPreset"); QVERIFY(preset);
        QVERIFY(tabChild<QObject>(page.data(), "transparencyMode"));
        QVERIFY(tabChild<QObject>(page.data(), "transparencyFade"));
        QVERIFY(tabChild<QObject>(page.data(), "transparencyExclude"));
        QVERIFY(tabChild<QObject>(page.data(), "transparencyKeepAbove"));
        QVERIFY(tabChild<QObject>(page.data(), "saverTransparency"));
        const QString io = QStringLiteral("Effect-ashlar_inactive_opacity");
        const int presets = page->property("transparencyPresets").toList().size();
        QVERIFY(presets >= 3);
        QCOMPARE(page->property("transparencyPresetIndex").toInt(), 0);              // off when never set
        // Hyprland preset (index 2 = second preset): on, 90 %
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setTransparencyPreset", Q_ARG(QVariant, 2)));
        QVERIFY(kcm.get("kwinrc", "Plugins", "ashlar_inactive_opacityEnabled", false).toBool());
        QCOMPARE(kcm.get("kwinrc", io, "Opacity", 0).toInt(), 90);
        QCOMPARE(page->property("transparencyPresetIndex").toInt(), 2);
        kcm.set("kwinrc", io, "Opacity", 70);                                          // not a preset: Custom
        QCOMPARE(page->property("transparencyPresetIndex").toInt(), presets + 1);
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setTransparencyPreset", Q_ARG(QVariant, presets + 1)));
        QCOMPARE(kcm.get("kwinrc", io, "Opacity", 0).toInt(), 70);                    // Custom keeps the value
        // Instead of dimming turns Dim inactive off; Alongside turns it back on.
        kcm.set("kwinrc", "Plugins", "diminactiveEnabled", true);
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setTransparencyMode", Q_ARG(QVariant, true)));
        QCOMPARE(kcm.get("kwinrc", io, "Mode", "").toString(), QStringLiteral("instead"));
        QVERIFY(!kcm.get("kwinrc", "Plugins", "diminactiveEnabled", true).toBool());
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setTransparencyMode", Q_ARG(QVariant, false)));
        QCOMPARE(kcm.get("kwinrc", io, "Mode", "").toString(), QStringLiteral("alongside"));
        QVERIFY(kcm.get("kwinrc", "Plugins", "diminactiveEnabled", false).toBool());
        // Off while it replaced dimming gives dimming back.
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setTransparencyMode", Q_ARG(QVariant, true)));
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setTransparencyPreset", Q_ARG(QVariant, 0)));
        QVERIFY(!kcm.get("kwinrc", "Plugins", "ashlar_inactive_opacityEnabled", true).toBool());
        QVERIFY(kcm.get("kwinrc", "Plugins", "diminactiveEnabled", false).toBool());
        QCOMPARE(page->property("transparencyPresetIndex").toInt(), 0);
        // Turning it on again in instead mode switches dimming off again.
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setTransparencyPreset", Q_ARG(QVariant, 1)));
        QCOMPARE(kcm.get("kwinrc", io, "Opacity", 0).toInt(), 95);
        QVERIFY(!kcm.get("kwinrc", "Plugins", "diminactiveEnabled", true).toBool());
        KConfig disk("kwinrc", KConfig::SimpleConfig);
        kcm.save(); disk.reparseConfiguration();
        QVERIFY(KConfigGroup(&disk, "Plugins").readEntry("ashlar_inactive_opacityEnabled", false));
        QCOMPARE(KConfigGroup(&disk, io).readEntry("Opacity", 0), 95);
        QCOMPARE(KConfigGroup(&disk, io).readEntry("Mode", QString()), QStringLiteral("instead"));
        if (!qEnvironmentVariableIsEmpty("KCM_SCREENSHOT_DIR")) {
            auto item = qobject_cast<QQuickItem *>(page.data()); QVERIFY(item);
            QQuickWindow window; window.resize(1000, 900);
            item->setParentItem(window.contentItem()); item->setWidth(1000); item->setHeight(900);
            window.show(); QTest::qWait(700);
            auto flick = page->property("flickable").value<QObject *>(); QVERIFY(flick);
            flick->setProperty("contentY", tabChild<QQuickItem>(page.data(), "dimSection")->y() - 25);
            QTest::qWait(500);
            QVERIFY(window.grabWindow().save(qEnvironmentVariable("KCM_SCREENSHOT_DIR") + "/inactive-transparency.png"));
            item->setParentItem(nullptr);
        }
        KConfigGroup(&disk, io).deleteGroup();
        KConfigGroup(&disk, "Plugins").deleteEntry("ashlar_inactive_opacityEnabled");
        KConfigGroup(&disk, "Plugins").deleteEntry("diminactiveEnabled"); disk.sync();
    }
    // Menu animation: presets/speed/custom controls on the Look tab, staged until Apply,
    // saved into [Effect-ashlar_overlay_fade]; Defaults stages deleting them (absent = Fade, 100 ms).
    void menuAnimControls() {
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        const QString ma = QStringLiteral("Effect-ashlar_overlay_fade");
        QVERIFY2(tabChild<QObject>(page.data(), "menuAnimSection"), "Menus section missing");
        auto preset = tabChild<QObject>(page.data(), "menuAnimPreset"); QVERIFY(preset);
        auto speed = tabChild<QObject>(page.data(), "menuAnimSpeed"); QVERIFY(speed);
        auto dim = tabChild<QObject>(page.data(), "menuAnimDim"); QVERIFY(dim);
        auto card = tabChild<QObject>(page.data(), "menuAnimCardStyle"); QVERIFY(card);
        auto cardTime = tabChild<QObject>(page.data(), "menuAnimCardDuration"); QVERIFY(cardTime);
        auto easing = tabChild<QObject>(page.data(), "menuAnimEasing"); QVERIFY(easing);
        QVERIFY(tabChild<QObject>(page.data(), "menuAnimTry"));
        QCOMPARE(page->property("currentTab").toInt(), 2);                         // the Look tab
        QCOMPARE(page->property("menuAnimPresets").toList().size(), 7);
        QCOMPARE(page->property("menuAnimSpeeds").toList().size(), 3);
        // Never set: Fade, Normal shown, custom controls hidden, nothing staged
        QCOMPARE(page->property("menuAnimIndex").toInt(), 0);
        QVERIFY(!page->property("menuAnimSet").toBool());
        QCOMPARE(preset->property("currentIndex").toInt(), 0);
        QCOMPARE(speed->property("currentIndex").toInt(), 1);
        QVERIFY(!dim->property("visible").toBool()); QVERIFY(!easing->property("visible").toBool());
        QVERIFY(speed->property("visible").toBool());
        kcm.unset("kwinrc", ma, "MenuAnimation");                                  // absent: nothing to stage
        QVERIFY(!kcm.needsSave());
        // Pop: stages the preset and the shown speed
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setMenuAnimation", Q_ARG(QVariant, 1)));
        QVERIFY(kcm.needsSave());
        QCOMPARE(kcm.get("kwinrc", ma, "MenuAnimation", "").toString(), QStringLiteral("pop"));
        QCOMPARE(kcm.get("kwinrc", ma, "MenuSpeed", "").toString(), QStringLiteral("normal"));
        QCOMPARE(preset->property("currentIndex").toInt(), 1);
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setMenuSpeed", Q_ARG(QVariant, 0)));
        QCOMPARE(kcm.get("kwinrc", ma, "MenuSpeed", "").toString(), QStringLiteral("fast"));
        QCOMPARE(speed->property("currentIndex").toInt(), 0);
        // Custom: its controls appear, the speed hides
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setMenuAnimation", Q_ARG(QVariant, 6)));
        QVERIFY(page->property("menuAnimCustom").toBool());
        QVERIFY(dim->property("visible").toBool()); QVERIFY(card->property("visible").toBool());
        QVERIFY(cardTime->property("visible").toBool()); QVERIFY(easing->property("visible").toBool());
        QVERIFY(!speed->property("visible").toBool());
        QCOMPARE(card->property("currentIndex").toInt(), 1);                       // Pop by default
        QVERIFY(QMetaObject::invokeMethod(card, "activated", Q_ARG(int, 2)));       // Slide up
        QVERIFY(QMetaObject::invokeMethod(easing, "activated", Q_ARG(int, 1)));     // OutBack
        kcm.set("kwinrc", ma, "CustomCardDuration", 300);
        kcm.set("kwinrc", ma, "CustomDimDuration", 90);
        QCOMPARE(kcm.get("kwinrc", ma, "CustomCardStyle", "").toString(), QStringLiteral("slide"));
        QCOMPARE(kcm.get("kwinrc", ma, "CustomEasing", "").toString(), QStringLiteral("OutBack"));
        // None disables the speed
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setMenuAnimation", Q_ARG(QVariant, 5)));
        QVERIFY(!speed->property("enabled").toBool());
        QVERIFY(QMetaObject::invokeMethod(page.data(), "setMenuAnimation", Q_ARG(QVariant, 6)));
        // Apply writes them
        KConfig disk("kwinrc", KConfig::SimpleConfig);
        kcm.save(); disk.reparseConfiguration();
        QVERIFY(!kcm.needsSave());
        KConfigGroup g(&disk, ma);
        QCOMPARE(g.readEntry("MenuAnimation", QString()), QStringLiteral("custom"));
        QCOMPARE(g.readEntry("MenuSpeed", QString()), QStringLiteral("fast"));
        QCOMPARE(g.readEntry("CustomCardStyle", QString()), QStringLiteral("slide"));
        QCOMPARE(g.readEntry("CustomEasing", QString()), QStringLiteral("OutBack"));
        QCOMPARE(g.readEntry("CustomCardDuration", 0), 300);
        QCOMPARE(g.readEntry("CustomDimDuration", 0), 90);
        // An unknown value on disk shows as Fade (the doctor warns about it)
        g.writeEntry("MenuAnimation", "wobble"); disk.sync(); kcm.load();
        QCOMPARE(page->property("menuAnimIndex").toInt(), 0);
        g.writeEntry("MenuAnimation", "custom"); disk.sync(); kcm.load();
        // Defaults stages deleting every key (absent = the as-built Fade at 100 ms)
        kcm.defaults(); QTest::qWait(50);
        QVERIFY(!page->property("menuAnimSet").toBool());
        QCOMPARE(kcm.get("kwinrc", ma, "MenuAnimation", "absent").toString(), QStringLiteral("absent"));
        QCOMPARE(kcm.get("kwinrc", ma, "CustomEasing", "absent").toString(), QStringLiteral("absent"));
        kcm.load();                                    // never save() after defaults() (systemd units)
        QCOMPARE(kcm.get("kwinrc", ma, "MenuAnimation", "").toString(), QStringLiteral("custom"));
        // The same deletion through the reset function alone, saved
        QVERIFY(QMetaObject::invokeMethod(page.data(), "resetMenuAnimation"));
        QVERIFY(kcm.needsSave());
        kcm.save(); disk.reparseConfiguration();
        for (const char *k : {"MenuAnimation", "MenuSpeed", "CustomDimDuration", "CustomCardStyle", "CustomCardDuration", "CustomEasing"})
            QVERIFY2(!KConfigGroup(&disk, ma).hasKey(k), k);
        if (!qEnvironmentVariableIsEmpty("KCM_SCREENSHOT_DIR")) {
            QVERIFY(QMetaObject::invokeMethod(page.data(), "setMenuAnimation", Q_ARG(QVariant, 6)));
            auto item = qobject_cast<QQuickItem *>(page.data()); QVERIFY(item);
            QQuickWindow window; window.resize(1000, 900);
            item->setParentItem(window.contentItem()); item->setWidth(1000); item->setHeight(900);
            window.show(); QTest::qWait(700);
            auto flick = page->property("flickable").value<QObject *>(); QVERIFY(flick);
            flick->setProperty("contentY", tabChild<QQuickItem>(page.data(), "menuAnimSection")->y() - 120);
            QTest::qWait(500);
            QVERIFY(window.grabWindow().save(qEnvironmentVariable("KCM_SCREENSHOT_DIR") + "/menu-animation.png"));
            item->setParentItem(nullptr);
            kcm.load();
        }
        {   // explicit combo widths (laid out only once shown)
            auto item = qobject_cast<QQuickItem *>(page.data()); QVERIFY(item);
            QQuickWindow window; window.resize(1000, 900);
            item->setParentItem(window.contentItem()); item->setWidth(1000); item->setHeight(900);
            window.show(); QTest::qWait(400);
            for (auto *combo : {preset, speed})
                QVERIFY2(combo->property("width").toReal() >= 150, "combo has an explicit width");
            item->setParentItem(nullptr);
        }
        KConfigGroup(&disk, ma).deleteGroup(); disk.sync();
    }
    // Tabs: one FormLayout per tab, built on first show and kept. Settings are staged
    // in C++, so Apply/Defaults/needsSave cover tabs that were never opened.
    void tabs() {
        Ashlar kcm(nullptr, KPluginMetaData()); kcm.load();
        kcm.setUiState("LastTab", 0);
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("kcm", &kcm);
        engine.rootContext()->setContextObject(new KLocalizedContext(&engine));
        QQmlComponent component(&engine, QUrl::fromLocalFile(QStringLiteral(SOURCE_DIR "/ui/main.qml")));
        QScopedPointer<QObject> page(component.create());
        QVERIFY2(page, qPrintable(component.errorString()));
        const QStringList keys{"tiling", "windows", "look", "apps", "desktops", "system"};
        QCOMPARE(page->property("tabCount").toInt(), keys.size());
        QCOMPARE(page->property("currentTab").toInt(), 0);
        auto loader = [&](const QString &key) { return page->findChild<QObject *>("tab_" + key); };
        auto built = [&](const QString &key) { return loader(key)->property("item").value<QObject *>() != nullptr; };
        // Opening the page builds only the first tab, and asks for nothing the other tabs need.
        for (const auto &key : keys) QVERIFY2(loader(key), qPrintable(key));
        QVERIFY(built("tiling"));
        for (const auto &key : keys.mid(1)) QVERIFY2(!built(key), qPrintable(key + " built at load"));
        QVERIFY(page->findChild<QObject *>("gapsSection"));
        QVERIFY(!page->findChild<QObject *>("focusSection"));
        QVERIFY(page->property("appList").toList().isEmpty());          // apps() not called
        QVERIFY(!kcm.property("healthRunning").toBool());              // doctor not run
        QVERIFY(!kcm.property("themeLibraryBusy").toBool());           // theme library not asked
        // Staging, Apply and Defaults reach settings on tabs that were never built.
        KConfig disk("kwinrc", KConfig::SimpleConfig);
        kcm.set("kwinrc", "Script-ashlar-theme-picker", "Style", "blades");   // Look tab
        kcm.set("kwinrc", "Script-ashlar-pip", "Corner", "top-left");         // Windows tab
        QVERIFY(kcm.needsSave());
        QVERIFY(!built("look") && !built("windows"));
        kcm.save(); disk.reparseConfiguration();
        QVERIFY(!kcm.needsSave());
        QCOMPARE(KConfigGroup(&disk, "Script-ashlar-theme-picker").readEntry("Style", QString()), QString("blades"));
        QCOMPARE(KConfigGroup(&disk, "Script-ashlar-pip").readEntry("Corner", QString()), QString("top-left"));
        kcm.defaults(); QTest::qWait(50);
        QVERIFY(kcm.needsSave());
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-theme-picker", "Style", "x").toString(), QString("grid"));     // Look
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-pip", "Corner", "x").toString(), QString("bottom-right"));     // Windows
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-power-menu", "Confirm", "x").toString(), QString("countdown")); // Desktops & keys
        QCOMPARE(kcm.get("kwinrc", "BatterySaver", "Corners", true).toBool(), false);                     // System
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-scratchpad", "OverlayPercent", 0).toInt(), 97);                // Scratchpads & apps
        for (const auto &key : keys.mid(1)) QVERIFY2(!built(key), qPrintable(key + " built by Defaults"));
        // Never save Defaults in a test: they include systemd units, and systemctl --user is the real session's.
        kcm.load();
        QVERIFY(!kcm.needsSave());
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-pip", "Corner", "x").toString(), QString("top-left"));
        // An edit made outside the page (another tool) is seen: the config cache follows the file.
        KConfigGroup(&disk, "Script-ashlar-pip").writeEntry("Corner", "top-right"); disk.sync();
        QCOMPARE(kcm.get("kwinrc", "Script-ashlar-pip", "Corner", "x").toString(), QString("top-right"));
        // Every section lives on the tab it was put on.
        const QList<QPair<const char *, int>> where{
            {"gapsSection", 0}, {"ashlar-zenEnabled", 0}, {"desktopLayoutsSection", 0}, {"fullscreenSection", 0},
            {"floatingSection", 1}, {"floatMemorySection", 1}, {"pinWindowEnabled", 1}, {"focusSection", 1}, {"appRulesSection", 1},
            {"themeSection", 2}, {"dimSection", 2}, {"transparencySection", 2},
            {"savedSetupsSection", 3}, {"jumpLastWindowEnabled", 4}, {"powerSection", 4},
            {"saverTransparency", 5}, {"rebuildWatcher", 5}, {"healthSection", 5}};
        for (const auto &w : where) {
            QVERIFY2(tabChild<QObject>(page.data(), w.first), w.first);
            QCOMPARE(page->property("currentTab").toInt(), w.second);
        }
        for (const auto &key : keys) QVERIFY2(built(key), qPrintable(key + " not kept"));   // built tabs stay
        // The last tab is remembered (UI state, not a staged setting) and reopened.
        page->setProperty("currentTab", 4);
        QCOMPARE(kcm.uiState("LastTab", -1).toInt(), 4);
        QVERIFY(!kcm.needsSave());
        {
            QScopedPointer<QObject> again(component.create());
            QCOMPARE(again->property("currentTab").toInt(), 4);
            QVERIFY(again->findChild<QObject *>("tab_desktops")->property("item").value<QObject *>());
            QVERIFY(!again->findChild<QObject *>("tab_tiling")->property("item").value<QObject *>());
        }
        KConfigGroup(&disk, "Script-ashlar-pip").deleteGroup(); KConfigGroup(&disk, "Script-ashlar-theme-picker").deleteEntry("Style"); disk.sync();
        kcm.load();
        if (!qEnvironmentVariableIsEmpty("KCM_SCREENSHOT_DIR")) {
            // Every tab, scrolled a window-height at a time to its end.
            auto item = qobject_cast<QQuickItem *>(page.data()); QVERIFY(item);
            QQuickWindow window; window.resize(1000, 900);
            item->setParentItem(window.contentItem()); item->setWidth(1000); item->setHeight(900);
            window.show(); QTest::qWait(700);
            auto flick = page->property("flickable").value<QObject *>(); QVERIFY(flick);
            for (int i = 0; i < keys.size(); ++i) {
                page->setProperty("currentTab", i); QTest::qWait(600);
                const qreal step = flick->property("height").toReal() - 120;
                for (int n = 0; n < 8; ++n) {
                    const qreal maxY = qMax<qreal>(0, flick->property("contentHeight").toReal() - flick->property("height").toReal());
                    flick->setProperty("contentY", qMin(maxY, n * step)); QTest::qWait(300);
                    QVERIFY(window.grabWindow().save(qEnvironmentVariable("KCM_SCREENSHOT_DIR") + QStringLiteral("/tab-%1-%2-%3.png").arg(i).arg(keys[i]).arg(n)));
                    if (n * step >= maxY) break;
                }
            }
            item->setParentItem(nullptr);
        }
        kcm.setUiState("LastTab", 0);
    }
    void compilerAfterSync() {
        Ashlar kcm(nullptr, KPluginMetaData());
        kcm.load();
        const QString rules = QStringLiteral("[{\"name\":\"Test\",\"cls\":\"test\"}]");
        kcm.set("kwinrc", "Script-ashlar-app-rules", "RuleList", rules);
        QVERIFY(!QFile::exists(QDir::homePath() + "/called"));
        kcm.save();
        QFile called(QDir::homePath() + "/called");
        QVERIFY2(called.open(QIODevice::ReadOnly), "Apply must invoke rules compiler");
        QCOMPARE(QString::fromUtf8(called.readAll()).trimmed(), rules);
        called.close(); called.remove();
        kcm.set("kwinrc", "Unrelated", "Test", 1);
        kcm.save();
        QVERIFY(!QFile::exists(QDir::homePath() + "/called"));
    }
};
QTEST_MAIN(BackendTest)
#include "backend_test.moc"
