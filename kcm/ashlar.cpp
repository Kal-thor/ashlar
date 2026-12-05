#include "ashlar.h"

#include <KApplicationTrader>
#include <KConfig>
#include <KConfigGroup>
#include <KGlobalAccel>
#include <KPluginFactory>
#include <KService>

#include <QCollator>
#include <QKeySequence>

#include <QColor>
#include <QGuiApplication>
#include <QWindow>
#include <QDBusConnection>
#include <QDBusMessage>
#include <QProcess>
#include <QDir>
#include <QJsonDocument>
#include <QJsonArray>
#include <QJsonObject>
#include <QFileInfo>
#include <QStandardPaths>
#include <QUrl>
#include <QSettings>
#include <QFile>
#include <sys/stat.h>
#include <KPluginMetaData>
#include <KPackage/PackageLoader>

K_PLUGIN_CLASS_WITH_JSON(Ashlar, "kcm_ashlar.json")

namespace
{
constexpr QChar SEP(0x1f);

void callKWin(const QString &path, const QString &iface, const QString &method, const QVariantList &args = {})
{
    auto msg = QDBusMessage::createMethodCall(QStringLiteral("org.kde.KWin"), path, iface, method);
    msg.setArguments(args);
    QDBusConnection::sessionBus().call(msg, QDBus::NoBlock);
}
} // namespace

Ashlar::Ashlar(QObject *parent, const KPluginMetaData &data)
    : KQuickConfigModule(parent, data)
{
    setButtons(Apply | Default);
}

QString Ashlar::pendingKey(const QString &file, const QString &group, const QString &key)
{
    return file + SEP + group + SEP + key;
}

void Ashlar::bump()
{
    ++m_revision;
    Q_EMIT revisionChanged();
}

const KConfig &Ashlar::readConfig(const QString &file) const
{
    // Same path KConfig resolves a SimpleConfig name to.
    const QString path = QDir::isAbsolutePath(file) ? file
        : QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + QLatin1Char('/') + file;
    QByteArray stamp("missing");
    struct stat st;
    if (::stat(QFile::encodeName(path).constData(), &st) == 0) {
        // KConfig saves through QSaveFile (rename), so a write changes the inode too.
        stamp = QByteArray::number(qulonglong(st.st_ino)) + ':' + QByteArray::number(qlonglong(st.st_size)) + ':'
            + QByteArray::number(qlonglong(st.st_mtim.tv_sec)) + '.' + QByteArray::number(qlonglong(st.st_mtim.tv_nsec));
    }
    CachedConfig &cached = m_configCache[file];
    if (!cached.config || cached.stamp != stamp) {
        cached.config = std::make_shared<KConfig>(file, KConfig::SimpleConfig);
        cached.stamp = stamp;
    }
    return *cached.config;
}

QVariant Ashlar::uiState(const QString &key, const QVariant &fallback) const
{
    const KConfig state(QStandardPaths::writableLocation(QStandardPaths::GenericStateLocation)
                            + QStringLiteral("/ashlar/kcm-state"), KConfig::SimpleConfig);
    const KConfigGroup g(&state, QStringLiteral("Page"));
    return g.hasKey(key) ? g.readEntry(key.toUtf8().constData(), fallback) : fallback;
}

void Ashlar::setUiState(const QString &key, const QVariant &value)
{
    const QString dir = QStandardPaths::writableLocation(QStandardPaths::GenericStateLocation) + QStringLiteral("/ashlar");
    QDir().mkpath(dir);
    KConfig state(dir + QStringLiteral("/kcm-state"), KConfig::SimpleConfig);
    KConfigGroup g(&state, QStringLiteral("Page"));
    if (g.readEntry(key.toUtf8().constData(), QVariant()) == value) {
        return;
    }
    g.writeEntry(key.toUtf8().constData(), value);
    state.sync();
}

bool Ashlar::unitEnabled(const QString &unit) const
{
    const auto it = m_unitCache.constFind(unit);
    if (it != m_unitCache.constEnd()) {
        return *it;
    }
    QProcess p;
    p.start(QStringLiteral("systemctl"), {QStringLiteral("--user"), QStringLiteral("is-enabled"), unit});
    p.waitForFinished(3000);
    const bool enabled = p.exitCode() == 0;
    m_unitCache.insert(unit, enabled);
    return enabled;
}

QVariant Ashlar::get(const QString &file, const QString &group, const QString &key, const QVariant &fallback) const
{
    const auto it = m_pending.constFind(pendingKey(file, group, key));
    if (it != m_pending.constEnd()) {
        return it->isValid() ? *it : fallback;   // invalid = staged deletion (unset)
    }
    if (isUnit(file)) {
        return unitEnabled(key);
    }
    if (isLookAndFeel(file)) {
        // Full cascade: Global Themes also keep the ID in kdedefaults.
        KConfig globals(QStringLiteral("kdeglobals"));
        return KConfigGroup(&globals, QStringLiteral("KDE")).readEntry("LookAndFeelPackage", QStringLiteral("org.kde.breeze.desktop"));
    }
    // Fresh read whenever the file changed: KWin and other tools write these files too.
    const KConfigGroup g(&readConfig(file), group);
    if (!g.hasKey(key)) {
        return fallback;
    }
    // QML hands JS numbers over as doubles; keep integral settings integral.
    QVariant typed = fallback;
    if (fallback.typeId() == QMetaType::Double && fallback.toDouble() == qRound(fallback.toDouble())) {
        typed = QVariant(qRound(fallback.toDouble()));
    }
    return g.readEntry(key.toUtf8().constData(), typed);
}

void Ashlar::set(const QString &file, const QString &group, const QString &key, const QVariant &value)
{
    QVariant v = value;
    if (v.typeId() == QMetaType::Double && v.toDouble() == qRound(v.toDouble())) {
        v = QVariant(qRound(v.toDouble()));
    }
    if (get(file, group, key, QVariant()) == v) {
        return;
    }
    m_pending.insert(pendingKey(file, group, key), v);
    setNeedsSave(true);
    bump();
}

void Ashlar::unset(const QString &file, const QString &group, const QString &key)
{
    const QString pk = pendingKey(file, group, key);
    if (KConfigGroup(&readConfig(file), group).hasKey(key)) {
        if (m_pending.contains(pk) && !m_pending.value(pk).isValid()) return;
        m_pending.insert(pk, QVariant());          // Apply deletes it
    } else if (!m_pending.remove(pk)) {
        return;                                    // absent and nothing staged: nothing to do
    }
    setNeedsSave(true);
    bump();
}

bool Ashlar::tryMenuAnimation()
{
    auto message = QDBusMessage::createMethodCall(QStringLiteral("org.kde.kglobalaccel"), QStringLiteral("/component/kwin"),
        QStringLiteral("org.kde.kglobalaccel.Component"), QStringLiteral("invokeShortcut"));
    message.setArguments({QStringLiteral("ShowCheatSheet")});
    const auto reply = QDBusConnection::sessionBus().call(message, QDBus::Block, 3000);
    return reply.type() != QDBusMessage::ErrorMessage;
}

void Ashlar::load()
{
    m_unitCache.clear();
    m_configCache.clear();
    m_shortcutCache.clear();
    m_pending.clear();
    setNeedsSave(false);
    bump();
}

void Ashlar::defaults()
{
    Q_EMIT defaultsRequested();
}

void Ashlar::setError(const QString &error)
{
    m_error = error;
    Q_EMIT errorChanged();
}

bool Ashlar::runRulesTool(const QString &command, QByteArray *output)
{
    QProcess process;
    process.start(QDir::homePath() + QStringLiteral("/.local/bin/ashlar-rules"), {command});
    if (!process.waitForStarted(3000) || !process.waitForFinished(15000)) {
        process.kill();
        process.waitForFinished();
        setError(QStringLiteral("Rules helper could not complete: ") + process.errorString());
        return false;
    }
    if (process.exitStatus() != QProcess::NormalExit || process.exitCode() != 0) {
        setError(QStringLiteral("Rules helper failed: ") + QString::fromUtf8(process.readAllStandardError()));
        return false;
    }
    if (output) *output = process.readAllStandardOutput();
    return true;
}

void Ashlar::save()
{
    setError({});
    // Restore Zen's saved values before disabling its script. Do this before
    // writing staged edits so explicitly edited border/gap settings win.
    const auto zenEnabled = pendingKey(QStringLiteral("kwinrc"), QStringLiteral("Plugins"), QStringLiteral("ashlar-zenEnabled"));
    if (m_pending.contains(zenEnabled) && !m_pending.value(zenEnabled).toBool()) {
        QProcess restoreZen;
        restoreZen.start(QDir::homePath() + QStringLiteral("/.local/bin/ashlar-zen"), {QStringLiteral("--off")});
        if (!restoreZen.waitForStarted(3000) || !restoreZen.waitForFinished(15000)
            || restoreZen.exitStatus() != QProcess::NormalExit || restoreZen.exitCode() != 0) {
            restoreZen.kill(); restoreZen.waitForFinished();
            setError(QStringLiteral("Could not restore Zen mode. Run ashlar-zen --off and retry."));
            return;
        }
    }
    const bool rulesChanged = m_pending.contains(pendingKey(QStringLiteral("kwinrc"), QStringLiteral("Script-ashlar-app-rules"), QStringLiteral("RuleList")));
    QHash<QString, KConfig *> files;
    QStringList scriptsOff;
    QStringList pluginsOn;
    QString newTheme;
    bool themeExtras = false;
    for (auto it = m_pending.cbegin(); it != m_pending.cend(); ++it) {
        const QStringList parts = it.key().split(SEP);
        if (isLookAndFeel(parts[0])) {
            newTheme = it.value().toString();
            continue;
        }
        themeExtras = themeExtras || (parts[0] == QLatin1String("ashlarrc")
            && (parts[1] == QLatin1String("Theme") || parts[1].startsWith(QLatin1String("ThemeBorder-"))));
        // [Plugins] <id>Enabled: switch that KWin script or effect now, not at next login.
        if (parts[0] == QLatin1String("kwinrc") && parts[1] == QLatin1String("Plugins")
            && parts[2].endsWith(QLatin1String("Enabled"))) {
            (it.value().toBool() ? pluginsOn : scriptsOff) << parts[2].chopped(int(qstrlen("Enabled")));
        }
        if (isUnit(parts[0])) {
            // --now starts or stops it too (a path unit starts watching at once).
            // --no-block: don't wait for a oneshot's run (ashlar-rebuild.service sleeps 20 s first).
            const bool on = it.value().toBool();
            QProcess::execute(QStringLiteral("systemctl"),
                              {QStringLiteral("--user"), on ? QStringLiteral("enable") : QStringLiteral("disable"),
                               QStringLiteral("--now"), QStringLiteral("--no-block"), parts[2]});
            continue;
        }
        KConfig *&config = files[parts[0]];
        if (!config) {
            config = new KConfig(parts[0], KConfig::SimpleConfig);
        }
        KConfigGroup g(config, parts[1]);
        const QVariant &v = it.value();
        if (!v.isValid()) {
            g.deleteEntry(parts[2].toUtf8().constData());   // staged by unset()
        } else if (v.typeId() == QMetaType::QColor) {
            // KConfig's own colour format ("r,g,b[,a]"), which KConfigXT readers expect.
            g.writeEntry(parts[2].toUtf8().constData(), v.value<QColor>());
        } else {
            g.writeEntry(parts[2].toUtf8().constData(), v);
        }
    }
    bool synced = true;
    for (KConfig *config : std::as_const(files)) {
        synced = config->sync() && synced;
        delete config;
    }
    if (!synced) {
        setError(QStringLiteral("Could not save settings. Check file permissions and try Apply again."));
        return;
    }
    // The helper reads kwinrc itself: all staged files must be on disk first.
    // Keep pending changes on failure, so Apply can retry compilation.
    if (rulesChanged && !runRulesTool(QStringLiteral("apply"))) return;
    if (!applyTheme(newTheme, themeExtras)) return; // keep edits staged on failure
    m_pending.clear();
    m_unitCache.clear();
    m_configCache.clear();
    setNeedsSave(false);

    // Restore pins while their script still owns the saved flags/desktops.
    // Do this before reconfigure or unloading; otherwise that state is lost.
    if (scriptsOff.contains(QStringLiteral("ashlar-pin-window"))) {
        auto restore = QDBusMessage::createMethodCall(QStringLiteral("org.kde.kglobalaccel"),
            QStringLiteral("/component/kwin"), QStringLiteral("org.kde.kglobalaccel.Component"),
            QStringLiteral("invokeShortcut"));
        restore.setArguments({QStringLiteral("UnpinAllWindows")});
        QDBusConnection::sessionBus().call(restore);
    }
    // Effects reload in place. Scripts pick up settings on KWin reconfigure, and
    // Krohnkite (0.9.10+) restarts itself when its config changed.
    const QString effects = QStringLiteral("org.kde.kwin.Effects");
    callKWin(QStringLiteral("/Effects"), effects, QStringLiteral("reconfigureEffect"),
             {QStringLiteral("kwin4_effect_shapecorners")});
    callKWin(QStringLiteral("/Effects"), effects, QStringLiteral("reconfigureEffect"),
             {QStringLiteral("ashlar_scratchpad_dim")});
    callKWin(QStringLiteral("/Effects"), effects, QStringLiteral("reconfigureEffect"),
             {QStringLiteral("diminactive")});
    callKWin(QStringLiteral("/Effects"), effects, QStringLiteral("reconfigureEffect"),
             {QStringLiteral("ashlar_cursorfocus")});
    callKWin(QStringLiteral("/Effects"), effects, QStringLiteral("reconfigureEffect"),
             {QStringLiteral("ashlar_inactive_opacity")});
    // Menu animation: the effect's dim timing; the overlays read the keys on every open.
    callKWin(QStringLiteral("/Effects"), effects, QStringLiteral("reconfigureEffect"),
             {QStringLiteral("ashlar_overlay_fade")});
    callKWin(QStringLiteral("/KWin"), QStringLiteral("org.kde.KWin"), QStringLiteral("reconfigure"));
    // Scripts switched off stop now; "start" loads any enabled script that isn't running.
    const QString scripting = QStringLiteral("org.kde.kwin.Scripting");
    // Each id is a script or an effect; the call for the other kind does nothing.
    for (const QString &id : std::as_const(scriptsOff)) {
        callKWin(QStringLiteral("/Scripting"), scripting, QStringLiteral("unloadScript"), {id});
        callKWin(QStringLiteral("/Effects"), effects, QStringLiteral("unloadEffect"), {id});
    }
    for (const QString &id : std::as_const(pluginsOn)) {
        callKWin(QStringLiteral("/Effects"), effects, QStringLiteral("loadEffect"), {id});
    }
    callKWin(QStringLiteral("/Scripting"), scripting, QStringLiteral("start"));
    bump();
}

bool Ashlar::snapshotSetup(const QString &name)
{
    setError({});
    KConfig saved(QStringLiteral("kwinrc"), KConfig::SimpleConfig);
    if (!KConfigGroup(&saved, QStringLiteral("Plugins")).readEntry("ashlar-desktop-memoryEnabled", false)) {
        setError(QStringLiteral("Enable Desktop Memory and Apply before capturing a setup."));
        return false;
    }
    if (name.trimmed().isEmpty()) {
        setError(QStringLiteral("Enter a setup name."));
        return false;
    }
    QJsonParseError parseError;
    const auto document = QJsonDocument::fromJson(get(QStringLiteral("kwinrc"), QStringLiteral("Script-ashlar-app-rules"),
        QStringLiteral("Setups"), QStringLiteral("[]")).toString().toUtf8(), &parseError);
    if (!document.isArray()) {
        setError(QStringLiteral("Saved setups are invalid JSON; capture was not saved."));
        return false;
    }
    auto setups = document.array();
    int replace = -1;
    for (int i = 0; i < setups.size(); ++i)
        if (setups[i].toObject().value(QStringLiteral("name")).toString().compare(name.trimmed(), Qt::CaseInsensitive) == 0) replace = i;
    if (replace < 0 && setups.size() >= 20) {
        setError(QStringLiteral("At most 20 setups can be saved. Remove one first."));
        return false;
    }
    QByteArray output;
    if (!runRulesTool(QStringLiteral("snapshot"), &output)) return false;
    const auto snapshot = QJsonDocument::fromJson(output);
    if (!snapshot.isArray() || snapshot.array().isEmpty()) {
        setError(QStringLiteral("No apps captured. Enable Desktop Memory and open some apps, then try again."));
        return false;
    }
    const QJsonObject setup{{QStringLiteral("name"), name.trimmed()}, {QStringLiteral("apps"), snapshot.array()}};
    if (replace < 0) setups.append(setup); else setups[replace] = setup;
    set(QStringLiteral("kwinrc"), QStringLiteral("Script-ashlar-app-rules"), QStringLiteral("Setups"),
        QString::fromUtf8(QJsonDocument(setups).toJson(QJsonDocument::Compact)));
    return true;
}

bool Ashlar::canLoadSetup(const QString &name) const
{
    // Never resolve an unsaved/reordered index against the running script.
    if (m_pending.contains(pendingKey(QStringLiteral("kwinrc"), QStringLiteral("Script-ashlar-app-rules"), QStringLiteral("Setups")))) return false;
    KConfig saved(QStringLiteral("kwinrc"), KConfig::SimpleConfig);
    const auto setups = QJsonDocument::fromJson(KConfigGroup(&saved, QStringLiteral("Script-ashlar-app-rules")).readEntry("Setups", QStringLiteral("[]")).toUtf8()).array();
    for (int i = 0; i < qMin(20, int(setups.size())); ++i)
        if (setups[i].toObject().value(QStringLiteral("name")).toString() == name) return true;
    return false;
}

bool Ashlar::loadSetup(const QString &name)
{
    setError({});
    if (!canLoadSetup(name)) {
        setError(QStringLiteral("Apply setup changes before loading a saved setup."));
        return false;
    }
    KConfig saved(QStringLiteral("kwinrc"), KConfig::SimpleConfig);
    const auto setups = QJsonDocument::fromJson(KConfigGroup(&saved, QStringLiteral("Script-ashlar-app-rules")).readEntry("Setups", QStringLiteral("[]")).toUtf8()).array();
    for (int i = 0; i < qMin(20, int(setups.size())); ++i) {
        if (setups[i].toObject().value(QStringLiteral("name")).toString() != name) continue;
        auto message = QDBusMessage::createMethodCall(QStringLiteral("org.kde.kglobalaccel"), QStringLiteral("/component/kwin"),
            QStringLiteral("org.kde.kglobalaccel.Component"), QStringLiteral("invokeShortcut"));
        message.setArguments({QStringLiteral("SetupLoad%1").arg(i + 1)});
        const auto reply = QDBusConnection::sessionBus().call(message, QDBus::Block, 3000);
        if (reply.type() == QDBusMessage::ErrorMessage) {
            setError(QStringLiteral("Could not load setup: ") + reply.errorMessage());
            return false;
        }
        return true;
    }
    return false;
}

bool Ashlar::makeDialogOfFocusedWindow(QObject *window) const
{
    auto *w = qobject_cast<QWindow *>(window);
    QWindow *top = QGuiApplication::focusWindow();
    while (top && top->transientParent()) {
        top = top->transientParent();
    }
    if (!w || !top || top == w) {
        return false;
    }
    w->setTransientParent(top);
    return true;
}

void Ashlar::themeLib(const QStringList &args)
{
    m_themeLibQueue << args;
    if (!m_themeLibProcess) {
        startThemeLib();
    }
}

void Ashlar::startThemeLib()
{
    if (m_themeLibQueue.isEmpty()) {
        return;
    }
    const QStringList args = m_themeLibQueue.takeFirst();
    QString tool = qEnvironmentVariable("ASHLAR_THEMELIB");
    if (tool.isEmpty()) {
        tool = QDir::homePath() + QStringLiteral("/.local/bin/ashlar-themelib");
    }
    auto *p = new QProcess(this);
    m_themeLibProcess = p;
    Q_EMIT themeLibraryBusyChanged();
    auto finish = [this, p, args](const QString &failure) {
        if (m_themeLibProcess != p) {
            return;
        }
        QVariantMap result;
        QString error = failure;
        if (error.isEmpty()) {
            QJsonParseError parseError;
            result = QJsonDocument::fromJson(p->readAllStandardOutput(), &parseError).object().toVariantMap();
            if (parseError.error != QJsonParseError::NoError || !result.contains(QStringLiteral("ok"))) {
                error = QStringLiteral("ashlar-themelib gave no answer: ")
                    + QString::fromUtf8(p->readAllStandardError()).trimmed().right(300);
                result.clear();
            } else if (!result.value(QStringLiteral("ok")).toBool()) {
                error = result.value(QStringLiteral("error")).toString();
            }
        }
        const QVariantMap state = result.value(QStringLiteral("state")).toMap();
        m_themeLibProcess = nullptr;
        p->deleteLater();
        const QString cur = QStringLiteral("current");
        // "state" only reads; it means a change only if the theme in use moved meanwhile (the
        // picker or System Settings switched it while the page was open).
        const bool themeMoved = !m_themeLibrary.isEmpty() && !state.isEmpty() && m_themeLibrary.value(cur) != state.value(cur);
        // An unchanged answer (the Theme Manager re-reads the library each time its window is activated)
        // doesn't re-render the grid, which would reset its scroll position.
        if (!state.isEmpty() && state != m_themeLibrary) {
            m_themeLibrary = state;
            Q_EMIT themeLibraryChanged();
        }
        // Renames, duplicates and switches change what KDE lists/uses: re-read through get().
        // A colour preview (Theme Manager, several a second while picking) changes nothing on
        // disk, and neither does a plain "state" (asked for when the page's Look tab opens):
        // re-reading every setting then cost ~0.4 s of GUI time right after the page appeared.
        // The same goes for the new-theme wizard's analysis/preview, starting Aether and an export.
        const QString cmd = args.value(0);
        static const QStringList readOnly = {QStringLiteral("colour-preview"), QStringLiteral("wizard-analyze"),
                                             QStringLiteral("wizard-preview"), QStringLiteral("aether-open"),
                                             QStringLiteral("export")};
        if (!readOnly.contains(cmd) && (cmd != QStringLiteral("state") || themeMoved)) {
            bump();
        }
        Q_EMIT themeLibFinished(args, error.isEmpty(), error, result);
        if (m_themeLibQueue.isEmpty()) {
            Q_EMIT themeLibraryBusyChanged();
        } else {
            startThemeLib();
        }
    };
    // Exit 1 carries {"ok": false, "error"}; only a crash or a missing tool has no answer.
    connect(p, &QProcess::finished, this, [finish](int, QProcess::ExitStatus status) {
        finish(status == QProcess::NormalExit ? QString() : QStringLiteral("ashlar-themelib crashed"));
    });
    connect(p, &QProcess::errorOccurred, this, [finish, tool](QProcess::ProcessError e) {
        if (e == QProcess::FailedToStart) {
            finish(QStringLiteral("ashlar-themelib isn't installed (%1)").arg(tool));
        }
    });
    p->start(tool, args);
}

void Ashlar::runHealthCheck()
{
    if (m_healthProcess) {
        return;
    }
    auto *p = new QProcess(this);
    m_healthProcess = p;
    auto finish = [this, p](const QString &error) {
        if (m_healthProcess != p) {
            return;
        }
        QVariantMap report;
        if (error.isEmpty()) {
            QJsonParseError parseError;
            const auto doc = QJsonDocument::fromJson(p->readAllStandardOutput(), &parseError);
            report = doc.object().toVariantMap();
            if (parseError.error != QJsonParseError::NoError || !report.contains(QStringLiteral("results"))) {
                report = {{QStringLiteral("status"), QStringLiteral("error")},
                          {QStringLiteral("error"), QVariant(QStringLiteral("ashlar-doctor gave no report: ")
                               + QString::fromUtf8(p->readAllStandardError()).trimmed().left(300))}};
            }
        } else {
            report = {{QStringLiteral("status"), QStringLiteral("error")}, {QStringLiteral("error"), error}};
        }
        m_health = report;
        m_healthProcess = nullptr;
        p->deleteLater();
        Q_EMIT healthChanged();
    };
    // Exit codes 0/1/2 all carry a report; only a crash or a missing tool is an error.
    connect(p, &QProcess::finished, this, [finish](int, QProcess::ExitStatus status) {
        finish(status == QProcess::NormalExit ? QString() : QStringLiteral("ashlar-doctor crashed"));
    });
    connect(p, &QProcess::errorOccurred, this, [finish](QProcess::ProcessError e) {
        if (e == QProcess::FailedToStart) {
            finish(QStringLiteral("ashlar-doctor isn't installed (~/.local/bin/ashlar-doctor)"));
        }
    });
    Q_EMIT healthChanged();
    p->start(QDir::homePath() + QStringLiteral("/.local/bin/ashlar-doctor"), {QStringLiteral("--json")});
}

bool Ashlar::keybinds(const QStringList &args)
{
    if (m_keybindsProcess) {
        return false;
    }
    QString tool = qEnvironmentVariable("ASHLAR_KEYBINDS");
    if (tool.isEmpty()) {
        tool = QDir::homePath() + QStringLiteral("/.local/bin/ashlar-keybinds");
    }
    auto *p = new QProcess(this);
    m_keybindsProcess = p;
    Q_EMIT keybindsBusyChanged();
    auto finish = [this, p, args](const QString &failure) {
        if (m_keybindsProcess != p) {
            return;
        }
        QVariantMap result;
        QString error = failure;
        if (error.isEmpty()) {
            QJsonParseError parseError;
            result = QJsonDocument::fromJson(p->readAllStandardOutput(), &parseError).object().toVariantMap();
            if (parseError.error != QJsonParseError::NoError || !result.contains(QStringLiteral("ok"))) {
                error = QStringLiteral("ashlar-keybinds gave no answer: ")
                    + QString::fromUtf8(p->readAllStandardError()).trimmed().right(300);
                result.clear();
            } else if (!result.value(QStringLiteral("ok")).toBool()) {
                error = result.value(QStringLiteral("error")).toString();
            }
        }
        m_keybindsProcess = nullptr;
        p->deleteLater();
        // An import changes key labels shown on this page (power menu, cheat sheet...).
        if (args.value(0) == QLatin1String("import") && !args.contains(QStringLiteral("--dry-run"))) {
            m_shortcutCache.clear();
            bump();
        }
        Q_EMIT keybindsBusyChanged();
        Q_EMIT keybindsFinished(args, error.isEmpty(), error, result);
    };
    // Exit 1 carries {"ok": false, "error"}; only a crash or a missing tool has no answer.
    connect(p, &QProcess::finished, this, [finish](int, QProcess::ExitStatus status) {
        finish(status == QProcess::NormalExit ? QString() : QStringLiteral("ashlar-keybinds crashed"));
    });
    connect(p, &QProcess::errorOccurred, this, [finish, tool](QProcess::ProcessError e) {
        if (e == QProcess::FailedToStart) {
            finish(QStringLiteral("ashlar-keybinds isn't installed (%1)").arg(tool));
        }
    });
    p->start(tool, QStringList{QStringLiteral("--json")} + args);
    return true;
}

void Ashlar::openShortcuts()
{
    QProcess::startDetached(QStringLiteral("systemsettings"), {QStringLiteral("kcm_keys")});
}

QVariantList Ashlar::floatMemoryApps() const
{
    const QString path = QStandardPaths::writableLocation(QStandardPaths::GenericStateLocation)
        + QStringLiteral("/ashlar/float-memory.conf");
    QVariantList out;
    if (!QFileInfo::exists(path))
        return out;
    const QSettings store(path, QSettings::IniFormat);
    const QJsonObject apps = QJsonDocument::fromJson(store.value(QStringLiteral("apps")).toString().toUtf8()).object();
    QStringList keys = apps.keys();
    keys.sort();
    for (const QString &key : keys) {
        QVariantMap entry = apps.value(key).toObject().toVariantMap();
        entry[QStringLiteral("key")] = key;
        out.append(entry);
    }
    return out;
}

QVariantList Ashlar::apps() const
{
    const KService::List services = KApplicationTrader::query([](const KService::Ptr &s) {
        return !s->noDisplay() && !s->exec().isEmpty();
    });
    QCollator collator;
    collator.setCaseSensitivity(Qt::CaseInsensitive);
    QList<KService::Ptr> sorted(services.begin(), services.end());
    std::sort(sorted.begin(), sorted.end(), [&collator](const KService::Ptr &a, const KService::Ptr &b) {
        return collator.compare(a->name(), b->name()) < 0;
    });
    QVariantList out;
    for (const KService::Ptr &s : std::as_const(sorted)) {
        out << QVariantMap{{QStringLiteral("id"), s->desktopEntryName()},
                           {QStringLiteral("name"), s->name()},
                           {QStringLiteral("icon"), s->icon()},
                           {QStringLiteral("cls"), s->property<QString>(QStringLiteral("StartupWMClass")).isEmpty()
                               ? s->desktopEntryName() : s->property<QString>(QStringLiteral("StartupWMClass"))}};
    }
    return out;
}

QString Ashlar::shortcutText(const QString &component, const QString &action) const
{
    if (!m_shortcutAge.isValid() || m_shortcutAge.hasExpired(2000)) {
        m_shortcutCache.clear();
        m_shortcutAge.start();
    }
    const QString cacheKey = component + SEP + action;
    const auto cached = m_shortcutCache.constFind(cacheKey);
    if (cached != m_shortcutCache.constEnd()) {
        return *cached;
    }
    QStringList keys;
    const auto seqs = KGlobalAccel::self()->globalShortcut(component, action);
    for (const QKeySequence &seq : seqs) {
        if (!seq.isEmpty()) {
            keys << seq.toString(QKeySequence::NativeText);
        }
    }
    const QString text = keys.join(QStringLiteral(" / "));
    m_shortcutCache.insert(cacheKey, text);
    return text;
}

bool Ashlar::applyTheme(QString package, bool extrasChanged)
{
    // Compare against disk, not the staged get() value.
    KConfig globals(QStringLiteral("kdeglobals"));
    const QString live = KConfigGroup(&globals, QStringLiteral("KDE")).readEntry("LookAndFeelPackage", QStringLiteral("org.kde.breeze.desktop"));
    if (package == live) package.clear();
    if (!package.isEmpty()) {
        // KDE's own tool, so System Settings > Global Theme shows the same choice.
        if (QProcess::execute(QStringLiteral("plasma-apply-lookandfeel"), {QStringLiteral("-a"), package}) != 0) {
            setError(QStringLiteral("Could not apply the Global Theme ") + package);
            return false;
        }
    }
    if (package.isEmpty() && !extrasChanged) {
        return true;
    }
    // Runs now rather than waiting for the path watcher (which then sees no
    // change), so border/Konsole/Kate are done when Apply returns.
    const QString tool = QDir::homePath() + QStringLiteral("/.local/bin/ashlar-theme-extras");
    if (!QFileInfo::exists(tool) || QProcess::execute(tool, {QStringLiteral("apply")}) != 0) {
        setError(QStringLiteral("Theme extras helper is missing or failed. Run ashlar-theme-extras apply for diagnostics."));
        return false;
    }
    return true;
}

QVariantList Ashlar::globalThemes() const
{
    QVariantList out;
    QStringList seen;
    // The same list System Settings and plasma-apply-lookandfeel -l use.
    const auto packages = KPackage::PackageLoader::self()->listPackages(QStringLiteral("Plasma/LookAndFeel"));
    for (const KPluginMetaData &md : packages) {
        {
            const QString path = QFileInfo(md.fileName()).absolutePath();
            const QString id = md.pluginId();
            if (id.isEmpty() || seen.contains(id)) continue;   // a user copy hides the system one
            seen << id;
            const QString preview = path + QStringLiteral("/contents/previews/preview.png");
            out << QVariantMap{{QStringLiteral("id"), id},
                               {QStringLiteral("name"), md.name().isEmpty() ? id : md.name()},
                               {QStringLiteral("description"), md.description()},
                               {QStringLiteral("preview"), QFileInfo::exists(preview) ? QUrl::fromLocalFile(preview).toString() : QString()},
                               {QStringLiteral("ours"), id.startsWith(QLatin1String("io.github.kal_thor.ashlar.wallpapertheme."))}};
        }
    }
    QCollator collator;
    collator.setCaseSensitivity(Qt::CaseInsensitive);
    std::sort(out.begin(), out.end(), [&collator](const QVariant &a, const QVariant &b) {
        const auto ma = a.toMap(), mb = b.toMap();
        if (ma[QStringLiteral("ours")] != mb[QStringLiteral("ours")]) return ma[QStringLiteral("ours")].toBool();
        return collator.compare(ma[QStringLiteral("name")].toString(), mb[QStringLiteral("name")].toString()) < 0;
    });
    return out;
}

#include "ashlar.moc"
