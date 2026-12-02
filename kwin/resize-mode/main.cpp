// SPDX-License-Identifier: GPL-3.0-or-later
// Ashlar: keyboard resize mode (Hyprland "submap" style).
//
// Meta+R (registered by the float-tools script) calls Toggle() on this effect's
// D-Bus object. While active the effect holds KWin's *effect keyboard grab*:
// arrows/H/J/L/K never reach clients, every press is classified by policy.h and
// dispatched to a float-tools action via kglobalaccel invokeShortcut. Global
// shortcuts still run first (KWin's GlobalShortcutFilter precedes the effects
// filter), so Meta+R toggles off and Meta+arrows still navigate.
//
// Nothing is persisted: the grab lives only in this KWin process, so a crash,
// an unload or a KWin restart can never leave plain keys captured.
// Exit: Esc/Enter/Meta+R/any unmapped key, focus change, desktop switch, screen
// lock, the window closing, unload, or [Script-ashlar-float-tools] ResizeModeTimeout s idle.
#include "policy.h"
#include <core/rendertarget.h>
#include <core/renderviewport.h>
#include <effect/effect.h>
#include <effect/effecthandler.h>
#include <effect/effectwindow.h>
#include <opengl/glshader.h>
#include <opengl/glshadermanager.h>
#include <opengl/gltexture.h>
#include <KConfig>
#include <KConfigGroup>
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDebug>
#include <QElapsedTimer>
#include <QFontMetrics>
#include <QGuiApplication>
#include <QImage>
#include <QKeyEvent>
#include <QPainter>
#include <QPainterPath>
#include <QPalette>
#include <QTimer>
#include <epoxy/gl.h>

namespace {
const QString s_path = QStringLiteral("/io/github/kal_thor/Ashlar/KeyMode");
}

class KeyMode : public KWin::Effect {
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "io.github.kal_thor.Ashlar.KeyMode")
public:
    KeyMode()
    {
        m_idle.setSingleShot(true);
        connect(&m_idle, &QTimer::timeout, this, [this] { stop(QStringLiteral("timeout")); });
        connect(KWin::effects, &KWin::EffectsHandler::windowActivated, this, [this](KWin::EffectWindow *w) {
            if (m_active && w != m_target) stop(QStringLiteral("focus"));
        });
        connect(KWin::effects, &KWin::EffectsHandler::desktopChanged, this, [this] { stop(QStringLiteral("desktop")); });
        connect(KWin::effects, &KWin::EffectsHandler::screenLockingChanged, this, [this](bool locked) {
            if (locked) stop(QStringLiteral("lock"));
        });
        connect(KWin::effects, &KWin::EffectsHandler::windowClosed, this, [this](KWin::EffectWindow *w) {
            if (w == m_target) stop(QStringLiteral("closed"));
        });
        QDBusConnection::sessionBus().registerObject(s_path, this,
            QDBusConnection::ExportScriptableSlots | QDBusConnection::ExportScriptableSignals);
        qInfo() << "ASHLAR_KEYMODE: v1 loaded";
    }
    ~KeyMode() override
    {
        stop(QStringLiteral("unload"));
        QDBusConnection::sessionBus().unregisterObject(s_path);
        if (m_texture && KWin::effects->makeOpenGLContextCurrent()) m_texture.reset();
    }

    bool isActive() const override { return m_active && m_indicator; }
    int requestedEffectChainPosition() const override { return 99; }   // paint over everything

    void grabbedKeyboardEvent(QKeyEvent *e) override
    {
        const Qt::KeyboardModifiers mods = e->modifiers();
        keymode::Mods m;
        m.shift = mods & Qt::ShiftModifier;
        m.ctrl = mods & Qt::ControlModifier;
        m.alt = mods & Qt::AltModifier;
        m.meta = mods & Qt::MetaModifier;
        handle(e->key(), m, e->type() == QEvent::KeyRelease);
    }

    void prePaintScreen(KWin::ScreenPrePaintData &data) override
    {
        if (m_active && m_indicator) data.paint = data.paint.united(m_rect);
        KWin::effects->prePaintScreen(data);
    }

    bool paintScreen(const KWin::RenderTarget &renderTarget, const KWin::RenderViewport &viewport, int mask,
                     const KWin::Region &deviceRegion, KWin::LogicalOutput *screen) override
    {
        if (!KWin::effects->paintScreen(renderTarget, viewport, mask, deviceRegion, screen)) return false;
        if (!m_active || !m_indicator || screen != m_screen || !KWin::effects->isOpenGLCompositing()) return true;
        const qreal scale = viewport.scale();
        if (!m_texture || m_textureScale != scale) {
            m_texture = KWin::GLTexture::upload(indicatorImage(scale));
            m_textureScale = scale;
            if (!m_texture) return true;
        }
        KWin::ShaderBinder binder(KWin::ShaderTrait::MapTexture | KWin::ShaderTrait::TransformColorspace);
        QMatrix4x4 mvp = viewport.projectionMatrix();
        mvp.translate(m_rect.x() * scale, m_rect.y() * scale);
        binder.shader()->setUniform(KWin::GLShader::Mat4Uniform::ModelViewProjectionMatrix, mvp);
        binder.shader()->setColorspaceUniforms(KWin::ColorDescription::sRGB, renderTarget.colorDescription(),
                                               KWin::RenderingIntent::Perceptual);
        glEnable(GL_BLEND);
        glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
        m_texture->render(QSizeF(m_rect.width() * scale, m_rect.height() * scale));
        glDisable(GL_BLEND);
        return true;
    }

public Q_SLOTS:
    Q_SCRIPTABLE bool Toggle()
    {
        if (m_active) {
            stop(QStringLiteral("toggle"));
            return false;
        }
        return Enter();
    }
    Q_SCRIPTABLE bool Enter()
    {
        if (m_active) return true;
        KWin::EffectWindow *w = KWin::effects->activeWindow();
        if (!w || KWin::effects->isScreenLocked() || w->isDesktop() || w->isDock()) return false;
        if (!KWin::effects->grabKeyboard(this)) {   // another effect (overview, ...) has it
            m_lastExit = QStringLiteral("grab-refused");
            return false;
        }
        KConfig config(QStringLiteral("kwinrc"), KConfig::SimpleConfig);
        const KConfigGroup group(&config, QStringLiteral("Script-ashlar-float-tools"));
        m_timeoutMs = keymode::clampTimeout(group.readEntry("ResizeModeTimeout", 5)) * 1000;
        m_indicator = group.readEntry("ResizeModeIndicator", true);
        m_target = w;
        m_active = true;
        m_steps = 0;
        m_screen = w->screen();
        placeIndicator();
        m_idle.start(m_timeoutMs);
        qInfo() << "ASHLAR_KEYMODE: enter" << w->windowClass() << "timeout" << m_timeoutMs;
        Q_EMIT ActiveChanged(true);
        return true;
    }
    Q_SCRIPTABLE void Exit() { stop(QStringLiteral("dbus")); }
    Q_SCRIPTABLE bool Active() const { return m_active; }
    Q_SCRIPTABLE QString LastExit() const { return m_lastExit; }
    Q_SCRIPTABLE int Steps() const { return m_steps; }
    // Test hook: runs a named key ("Shift+Left", "Alt+h", "Escape") through the same
    // path as a grabbed key press. Returns the dispatched action, "exit", "ignore" or "".
    Q_SCRIPTABLE QString Key(const QString &name)
    {
        int key = 0;
        keymode::Mods m;
        if (!m_active || !keymode::parse(name.toStdString(), key, m)) return QString();
        return handle(key, m, false);
    }

Q_SIGNALS:
    Q_SCRIPTABLE void ActiveChanged(bool active);

private:
    QString handle(int key, keymode::Mods m, bool release)
    {
        if (!m_active) return QString();
        const keymode::Decision d = keymode::classify(key, m, release);
        if (d.verdict == keymode::Verdict::Ignore) return QStringLiteral("ignore");
        if (d.verdict == keymode::Verdict::Exit) {
            stop(QStringLiteral("key"));
            return QStringLiteral("exit");
        }
        m_idle.start(m_timeoutMs);
        ++m_steps;
        const QString action = QString::fromStdString(d.action);
        QDBusMessage call = QDBusMessage::createMethodCall(QStringLiteral("org.kde.kglobalaccel"),
            QStringLiteral("/component/kwin"), QStringLiteral("org.kde.kglobalaccel.Component"),
            QStringLiteral("invokeShortcut"));
        call << action;
        QDBusConnection::sessionBus().send(call);   // async: no added latency
        return action;
    }

    void stop(const QString &reason)
    {
        if (!m_active) return;
        m_active = false;
        m_idle.stop();
        m_target = nullptr;
        m_lastExit = reason;
        KWin::effects->ungrabKeyboard();
        if (m_indicator) KWin::effects->addRepaint(m_rect);
        qInfo() << "ASHLAR_KEYMODE: exit" << reason << "after" << m_steps << "steps";
        Q_EMIT ActiveChanged(false);
    }

    QString label() const
    {
        return QStringLiteral("RESIZE   ←↓↑→ / H J K L   ·   Shift bigger   ·   Alt move   ·   Esc done");
    }

    void placeIndicator()
    {
        const QFontMetrics fm(indicatorFont());
        const int w = fm.horizontalAdvance(label()) + 32, h = fm.height() + 14;
        const KWin::RectF area = KWin::effects->clientArea(KWin::PlacementArea, m_target);
        m_rect = KWin::Rect(int(area.x() + (area.width() - w) / 2), int(area.y() + area.height() - h - 24), w, h);
        m_texture.reset();   // rebuilt in paintScreen (GL context current there)
        KWin::effects->addRepaint(m_rect);
    }

    static QFont indicatorFont()
    {
        QFont f = QGuiApplication::font();
        f.setBold(true);
        return f;
    }

    QImage indicatorImage(qreal scale) const
    {
        QImage img(QSize(m_rect.width(), m_rect.height()) * scale, QImage::Format_ARGB32_Premultiplied);
        img.setDevicePixelRatio(scale);
        img.fill(Qt::transparent);
        const QPalette pal = QGuiApplication::palette();
        QPainter p(&img);
        p.setRenderHint(QPainter::Antialiasing);
        QColor bg = pal.color(QPalette::Window);
        bg.setAlphaF(0.92);
        QPainterPath path;
        const QRectF r(1, 1, m_rect.width() - 2, m_rect.height() - 2);
        path.addRoundedRect(r, r.height() / 2, r.height() / 2);
        p.fillPath(path, bg);
        p.setPen(QPen(pal.color(QPalette::Highlight), 2));
        p.drawPath(path);
        p.setPen(pal.color(QPalette::WindowText));
        p.setFont(indicatorFont());
        p.drawText(r, Qt::AlignCenter, label());
        return img;
    }

    QTimer m_idle;
    int m_timeoutMs = 5000;
    bool m_active = false;
    bool m_indicator = true;
    int m_steps = 0;
    QString m_lastExit;
    KWin::EffectWindow *m_target = nullptr;
    KWin::LogicalOutput *m_screen = nullptr;
    KWin::Rect m_rect;
    std::unique_ptr<KWin::GLTexture> m_texture;
    qreal m_textureScale = 0;
};

KWIN_EFFECT_FACTORY_ENABLED(KeyMode, "metadata.json", return true;)
#include "main.moc"
