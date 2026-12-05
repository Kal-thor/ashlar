#pragma once

#include <KQuickConfigModule>

#include <KConfig>

#include <QElapsedTimer>
#include <QHash>
#include <QVariant>

#include <memory>

// Generic settings page over several config files. QML reads values with get()
// and stages edits with set(); Apply writes them and pokes KWin to reload.
class Ashlar : public KQuickConfigModule
{
    Q_OBJECT
    // Bumped whenever staged or saved values change, so QML bindings that
    // mention it re-read through get().
    Q_PROPERTY(int revision READ revision NOTIFY revisionChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY errorChanged)
    // Last ashlar-doctor --json report ({status, counts, results: [{area, name, status,
    // message, fix}]}), or {status: "error", error} if it couldn't run.
    Q_PROPERTY(QVariantMap health READ health NOTIFY healthChanged)
    Q_PROPERTY(bool healthRunning READ healthRunning NOTIFY healthChanged)
    // Theme library (tools/ashlar_themelib.py view: {current, folders, themes, unsorted,
    // pickerCount, trash}); empty until the first themeLib() call finishes.
    Q_PROPERTY(QVariantMap themeLibrary READ themeLibrary NOTIFY themeLibraryChanged)
    Q_PROPERTY(bool themeLibraryBusy READ themeLibraryBusy NOTIFY themeLibraryBusyChanged)
    Q_PROPERTY(bool keybindsBusy READ keybindsBusy NOTIFY keybindsBusyChanged)

public:
    Ashlar(QObject *parent, const KPluginMetaData &data);

    int revision() const { return m_revision; }
    QString errorText() const { return m_error; }
    QVariantMap health() const { return m_health; }
    bool healthRunning() const { return m_healthProcess != nullptr; }
    QVariantMap themeLibrary() const { return m_themeLibrary; }
    bool themeLibraryBusy() const { return m_themeLibProcess != nullptr; }
    bool keybindsBusy() const { return m_keybindsProcess != nullptr; }

    // Runs `ashlar-themelib <args...>` in the background, one call at a time (queued).
    // Changes are written at once (not staged until Apply). Each call ends with
    // themeLibFinished(args, ok, error, result) and, when it carried one, a new themeLibrary.
    Q_INVOKABLE void themeLib(const QStringList &args);
    // Runs `ashlar-keybinds --json <args>` (export FILE | import FILE [--only-ashlar] [--dry-run])
    // without blocking; ends with keybindsFinished(args, ok, error, result). One at a time.
    // Changes are made at once by the tool (KDE's shortcut service), not staged until Apply.
    Q_INVOKABLE bool keybinds(const QStringList &args);
    // Makes a QML Window a dialog of the System Settings window that has focus (the page itself
    // renders off-screen, so Qt can't find a real parent): KWin centres it and Krohnkite floats it.
    Q_INVOKABLE bool makeDialogOfFocusedWindow(QObject *window) const;

    // Runs ~/.local/bin/ashlar-doctor --json in the background (read-only, ~1 s).
    Q_INVOKABLE void runHealthCheck();

    Q_INVOKABLE QVariant get(const QString &file, const QString &group, const QString &key,
                             const QVariant &fallback) const;
    Q_INVOKABLE void set(const QString &file, const QString &group, const QString &key, const QVariant &value);
    // Stages deleting a key (Apply removes it; get() then returns the fallback). For settings whose
    // absence means "as before", e.g. the menu animation keys on Defaults.
    Q_INVOKABLE void unset(const QString &file, const QString &group, const QString &key);
    // Opens the keybind cheat sheet (invokeShortcut ShowCheatSheet) to preview the menu animation.
    // Shows the applied values: the effect's dim reads kwinrc, so the page asks for Apply first.
    Q_INVOKABLE bool tryMenuAnimation();
    Q_INVOKABLE void openShortcuts();
    Q_INVOKABLE bool snapshotSetup(const QString &name);
    Q_INVOKABLE bool canLoadSetup(const QString &name) const;
    Q_INVOKABLE bool loadSetup(const QString &name);
    // Installed apps for pickers: [{id, name, icon}], by name. id = .desktop file id without ".desktop".
    Q_INVOKABLE QVariantList apps() const;
    // The key(s) an action is bound to right now, e.g. "Meta+Return", or "" if none.
    Q_INVOKABLE QString shortcutText(const QString &component, const QString &action) const;
    // Installed Global Themes: [{id, name, description, preview (file URL or ""), ours}].
    // The current/staged one is get("lookandfeel", "", "package", "").
    Q_INVOKABLE QVariantList globalThemes() const;
    // Apps float-memory remembers as floating, from ~/.local/state/ashlar/float-memory.conf:
    // [{key, cls, app, x, y, w, h, t (ms when recorded)}], sorted by key.
    Q_INVOKABLE QVariantList floatMemoryApps() const;
    // Small UI state of the page itself (e.g. "LastTab"), in ~/.local/state/ashlar/kcm-state.
    // Written at once: it isn't a setting, so it's never staged and Apply ignores it.
    Q_INVOKABLE QVariant uiState(const QString &key, const QVariant &fallback) const;
    Q_INVOKABLE void setUiState(const QString &key, const QVariant &value);

    void load() override;
    void save() override;
    void defaults() override;

Q_SIGNALS:
    void revisionChanged();
    void defaultsRequested();
    void errorChanged();
    void healthChanged();
    void themeLibraryChanged();
    void themeLibraryBusyChanged();
    void themeLibFinished(const QStringList &args, bool ok, const QString &error, const QVariantMap &result);
    void keybindsBusyChanged();
    void keybindsFinished(const QStringList &args, bool ok, const QString &error, const QVariantMap &result);

private:
    static QString pendingKey(const QString &file, const QString &group, const QString &key);
    void bump();
    void setError(const QString &error);
    bool runRulesTool(const QString &command, QByteArray *output = nullptr);
    QString m_error;
    QVariantMap m_health;
    class QProcess *m_healthProcess = nullptr;
    void startThemeLib();
    QVariantMap m_themeLibrary;
    QList<QStringList> m_themeLibQueue;
    class QProcess *m_themeLibProcess = nullptr;
    class QProcess *m_keybindsProcess = nullptr;

    // get()/set() with file "systemd" treat key as a user unit name and the value
    // as whether it's enabled. Cached per load, since asking systemctl is a process.
    static bool isUnit(const QString &file) { return file == QLatin1String("systemd"); }
    // get()/set() with file "lookandfeel" stage a Global Theme; Apply runs
    // plasma-apply-lookandfeel (KDE stays the source of truth), then theme extras.
    static bool isLookAndFeel(const QString &file) { return file == QLatin1String("lookandfeel"); }
    bool applyTheme(QString package, bool extrasChanged);
    bool unitEnabled(const QString &unit) const;
    mutable QHash<QString, bool> m_unitCache;

    // Parsed config files for get(), re-parsed only when the file on disk changed (inode,
    // size or mtime differ): other tools write them too, but parsing the 40 KB kwinrc on
    // every get() was ~1 ms each, ~300 ms to open the page. Cleared on load/save.
    struct CachedConfig {
        std::shared_ptr<KConfig> config;
        QByteArray stamp;
    };
    const KConfig &readConfig(const QString &file) const;
    mutable QHash<QString, CachedConfig> m_configCache;
    // Key labels: each KGlobalAccel lookup is a D-Bus round trip. Kept for 2 s, so one
    // binding pass shares them and a key changed meanwhile shows on the next edit.
    mutable QHash<QString, QString> m_shortcutCache;
    mutable QElapsedTimer m_shortcutAge;

    QHash<QString, QVariant> m_pending;
    int m_revision = 0;
};
