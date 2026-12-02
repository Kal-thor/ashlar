// SPDX-License-Identifier: GPL-3.0-or-later
// Ashlar: cursor follows keyboard focus + popup-aware focus follows mouse.
// An effect only for its lifetime and config plumbing: it paints nothing.
// Decision logic lives in policy.h (cursor warp) and hover.h (hover focus),
// unit-tested by test.cpp and hover_test.cpp.
#include "hover.h"
#include "policy.h"
#include <effect/effect.h>
#include <effect/effecthandler.h>
#include <effect/effectwindow.h>
#include <input.h>
#include <input_event.h>
#include <input_event_spy.h>
#include <options.h>
#include <pointer_input.h>
#include <window.h>
#include <workspace.h>
#include <KConfig>
#include <KConfigGroup>
#include <QDebug>
#include <QElapsedTimer>
#include <QPointer>
#include <QTimer>
#include <functional>

namespace {
bool isModifierKey(Qt::Key key)
{
    switch (key) {
    case Qt::Key_Alt:
    case Qt::Key_AltGr:
    case Qt::Key_Meta:
    case Qt::Key_Super_L:
    case Qt::Key_Super_R:
    case Qt::Key_Hyper_L:
    case Qt::Key_Hyper_R:
    case Qt::Key_Control:
    case Qt::Key_Shift:
        return true;
    default:
        return false;
    }
}

KWin::Options::FocusPolicy parsePolicy(const QString &name)
{
    if (name == QLatin1String("FocusFollowsMouse")) return KWin::Options::FocusFollowsMouse;
    if (name == QLatin1String("FocusUnderMouse")) return KWin::Options::FocusUnderMouse;
    if (name == QLatin1String("FocusStrictlyUnderMouse")) return KWin::Options::FocusStrictlyUnderMouse;
    return KWin::Options::ClickToFocus;
}

// A KWin window reduced to the flags hover.h decides on.
HoverWin describe(const KWin::Window *w, const KWin::Window *active)
{
    HoverWin h;
    if (!w) return h;
    h.exists = true;
    h.visible = !w->isDeleted() && !w->isMinimized() && !w->isHidden() && !w->isHiddenByShowDesktop()
        && w->isOnCurrentDesktop() && w->isOnCurrentActivity() && w->readyForPainting();
    h.active = w == active;
    h.normal = w->isNormalWindow();
    h.dialog = w->isDialog();
    h.utility = w->isUtility();
    h.desktop = w->isDesktop();
    h.dock = w->isDock();
    h.menu = w->isMenu() || w->isPopupMenu() || w->isDropdownMenu() || w->isComboBox();
    h.popupWindow = w->isPopupWindow();
    h.tooltip = w->isTooltip() || w->isDNDIcon();
    h.appletPopup = w->isAppletPopup();
    h.notification = w->isNotification() || w->isCriticalNotification();
    h.osd = w->isOnScreenDisplay();
    h.transient = w->transientFor() != nullptr;
    h.keepAbove = w->keepAbove();
    h.skipTaskbar = w->skipTaskbar();
    h.skipPager = w->skipPager();
    h.skipSwitcher = w->skipSwitcher();
    h.fullScreen = w->isFullScreen();
    h.wantsInput = w->wantsInput() && !w->isLockScreen() && !w->isInputMethod() && !w->isOutline();
    h.resourceClass = w->resourceClass().toStdString();
    h.resourceName = w->resourceName().toStdString();
    return h;
}

uintptr_t id(const KWin::Window *w)
{
    return reinterpret_cast<uintptr_t>(w);
}
}

// Spies see every event before KWin's filters (shortcuts) run. The spy's
// destructor uninstalls it, so unloading the effect is safe.
class FocusInput : public KWin::InputEventSpy {
public:
    FocusPolicy policy;
    QElapsedTimer clock;
    std::function<void(bool warp, const QPointF &pos)> onMotion;
    std::function<void(const QPointF &pos)> onPosition;
    FocusInput() { clock.start(); }
    void keyboardKey(KWin::KeyboardKeyEvent *event) override
    {
        const bool held = event->modifiers & (Qt::AltModifier | Qt::MetaModifier | Qt::ControlModifier);
        policy.key(clock.elapsed(), event->state == KWin::KeyboardKeyState::Pressed,
                   isModifierKey(event->key), held);
    }
    void pointerMotion(KWin::PointerMotionEvent *event) override
    {
        policy.cancel();
        if (onMotion) onMotion(event->warp, event->position);
    }
    void pointerButton(KWin::PointerButtonEvent *event) override
    {
        policy.cancel();
        if (onPosition) onPosition(event->position);
    }
    void pointerAxis(KWin::PointerAxisEvent *) override { policy.cancel(); }
    void touchDown(KWin::TouchDownEvent *) override { policy.cancel(); }
    void touchMotion(KWin::TouchMotionEvent *) override { policy.cancel(); }
    void tabletToolAxisEvent(KWin::TabletToolAxisEvent *) override { policy.cancel(); }
    void tabletToolTipEvent(KWin::TabletToolTipEvent *) override { policy.cancel(); }
    void swipeGestureBegin(KWin::PointerSwipeGestureBeginEvent *) override { policy.cancel(); }
};

class CursorFocus : public KWin::Effect {
    Q_OBJECT
public:
    CursorFocus()
    {
        m_lastPos = KWin::input()->globalPointer();
        m_hoverTimer.setSingleShot(true);
        m_raiseTimer.setSingleShot(true);
        connect(&m_hoverTimer, &QTimer::timeout, this, &CursorFocus::hoverTimeout);
        connect(&m_raiseTimer, &QTimer::timeout, this, &CursorFocus::raiseTimeout);
        spy.onMotion = [this](bool warp, const QPointF &pos) { motion(warp, pos); };
        spy.onPosition = [this](const QPointF &pos) { m_lastPos = pos; };
        qInfo() << "ASHLAR_CURSORFOCUS: popup-aware hover v3 loaded";
        reconfigure(ReconfigureAll);
        KWin::input()->installInputEventSpy(&spy);
        connect(KWin::effects, &KWin::EffectsHandler::windowActivated, this, &CursorFocus::activated);
        connect(KWin::workspace(), &KWin::Workspace::windowActivated, this, &CursorFocus::focusChanged);
        // KWin's reconfigure reloads kwinrc, which puts the native policy back
        // to FocusFollowsMouse: take hover focus over again in the same call.
        connect(KWin::options, &KWin::Options::configChanged, this, [this] { reconfigure(ReconfigureAll); });
        m_lastActivePopup = activeIsPopup();
    }
    ~CursorFocus() override
    {
        restoreNative();
    }
    bool isActive() const override { return false; } // never in the paint chain
    void reconfigure(ReconfigureFlags) override
    {
        KConfig config(QStringLiteral("kwinrc"), KConfig::SimpleConfig);
        KConfigGroup group(&config, QStringLiteral("Effect-ashlar_cursorfocus"));
        xPercent = group.readEntry("XPercent", 50);
        yPercent = group.readEntry("YPercent", 50);
        // Missing key = on: before v3 the plugin only warped, so an enabled
        // plugin without this key means "cursor follows focus".
        m_cursorFollows = group.readEntry("CursorFollowsFocus", true);
        spy.policy.onlyOutside = group.readEntry("OnlyOutside", true);
        spy.policy.cancel();
        m_skip = parseSkipList(group.readEntry("HoverSkipClasses", QString::fromLatin1(kDefaultHoverSkipClasses)).toStdString());
        m_debug = group.readEntry("HoverDebug", false);
        KConfigGroup windows(&config, QStringLiteral("Windows"));
        m_nativePolicy = windows.readEntry("FocusPolicy", QStringLiteral("ClickToFocus"));
        m_delay = std::clamp(windows.readEntry("DelayFocusInterval", 300), 0, 10000);
        m_autoRaise = windows.readEntry("AutoRaise", false);
        m_autoRaiseInterval = std::clamp(windows.readEntry("AutoRaiseInterval", 750), 0, 10000);
        const bool hover = popupAwareHover(group.readEntry("HoverFocus", false), m_nativePolicy.toStdString());
        if (hover) {
            if (KWin::options->focusPolicy() != KWin::Options::ClickToFocus) {
                KWin::options->setFocusPolicy(KWin::Options::ClickToFocus); // runtime only, kwinrc untouched
            }
            if (!m_forced) {
                qInfo() << "ASHLAR_CURSORFOCUS: hover mode popup-aware, delay" << m_delay
                        << "ms, raise" << m_autoRaise << "skip" << group.readEntry("HoverSkipClasses", QString::fromLatin1(kDefaultHoverSkipClasses));
            }
            m_forced = true;
        } else {
            restoreNative();
        }
        m_hoverOn = hover;
        cancelHover();
    }

private:
    // Put KWin's own focus policy back to what kwinrc says.
    void restoreNative()
    {
        if (!m_forced) return;
        m_forced = false;
        m_hoverOn = false;
        cancelHover();
        KWin::options->setFocusPolicy(parsePolicy(m_nativePolicy));
        KWin::options->setDelayFocusInterval(m_delay);
        KWin::options->setAutoRaise(m_autoRaise);
        KWin::options->setAutoRaiseInterval(m_autoRaiseInterval);
        qInfo() << "ASHLAR_CURSORFOCUS: hover mode native" << m_nativePolicy;
    }

    void cancelHover()
    {
        m_tracker.pending = 0;
        m_pending.clear();
        m_hoverTimer.stop();
    }

    void log(const char *what, const KWin::Window *w) const
    {
        if (m_debug) {
            qInfo() << "ASHLAR_HOVER:" << what << (w ? w->resourceClass() : QString()) << (w ? w->caption() : QString());
        }
    }

    bool globallyBlocked() const
    {
        auto pointer = KWin::input()->pointer();
        auto ws = KWin::workspace();
        return KWin::effects->isScreenLocked() || pointer->buttons() != Qt::NoButton || pointer->isConstrained()
            // The window menu (Alt+F3) is an internal popup window: hover.h pauses for it.
            || ws->moveResizeWindow() || !ws->focusChangeEnabled()
            || KWin::effects->hasActiveFullScreenEffect() || KWin::effects->isMouseInterception();
    }

    bool paused() const
    {
        if (globallyBlocked()) return true;
        const auto active = KWin::workspace()->activeWindow();
        std::vector<HoverWin> all;
        for (const auto w : KWin::workspace()->stackingOrder()) all.push_back(describe(w, active));
        return hoverPaused(all, m_skip);
    }

    bool eligibleTarget(const KWin::Window *target) const
    {
        if (!target) return false;
        const auto active = KWin::workspace()->activeWindow();
        const HoverWin a = describe(active, active);
        return hoverTarget(describe(target, active), active ? &a : nullptr, m_skip);
    }

    bool activeIsPopup() const
    {
        const auto active = KWin::workspace()->activeWindow();
        return active && popupKind(describe(active, active), m_skip) != PopupKind::None;
    }

    void motion(bool warp, const QPointF &pos)
    {
        const QPointF before = m_lastPos;
        m_lastPos = pos;
        if (!m_hoverOn) return;
        auto in = KWin::input();
        // Both looked up in the current layout: a window that moved or opened
        // under a still pointer is never "entered".
        KWin::Window *was = warp ? nullptr : in->findToplevel(before);
        KWin::Window *now = warp ? nullptr : in->findToplevel(pos);
        const bool isPaused = !warp && (was != now || m_tracker.resume) && paused();
        const bool ok = !warp && now && eligibleTarget(now);
        switch (m_tracker.motion(warp, id(was), id(now), isPaused, ok)) {
        case HoverAction::Schedule:
            m_pending = now;
            m_hoverTimer.start(m_delay);
            log("schedule", now);
            break;
        case HoverAction::Cancel:
            m_pending.clear();
            m_hoverTimer.stop();
            log(isPaused ? "paused" : "cancel", now);
            break;
        case HoverAction::None:
            if (isPaused) log("paused", now);
            break;
        }
    }

    void hoverTimeout()
    {
        KWin::Window *target = m_pending;
        m_pending.clear();
        KWin::Window *under = KWin::input()->findToplevel(m_lastPos);
        const bool ok = target && m_tracker.fire(id(under), paused(), eligibleTarget(target));
        if (!ok) {
            log("skip", target);
            return;
        }
        m_ownFocus = target;
        KWin::workspace()->requestFocus(target); // no raise, like KWin's own delayed focus
        log("focus", target);
        if (m_autoRaise) {
            m_raise = target;
            m_raiseTimer.start(m_autoRaiseInterval);
        }
    }

    void raiseTimeout()
    {
        KWin::Window *w = m_raise;
        m_raise.clear();
        if (w && KWin::workspace()->activeWindow() == w && KWin::input()->findToplevel(m_lastPos) == w) {
            KWin::workspace()->raiseWindow(w);
        }
    }

    // Any focus change. Our own hover focus keeps the tracker state; anything
    // else (keyboard, click, a closing popup) cancels a pending hover.
    void focusChanged(KWin::Window *w)
    {
        const bool fromPopup = m_lastActivePopup;
        m_lastActivePopup = activeIsPopup();
        if (w && w == m_ownFocus) {
            m_ownFocus.clear();
            return;
        }
        m_ownFocus.clear();
        m_raise.clear();
        m_raiseTimer.stop();
        m_tracker.activated(fromPopup);
        m_pending.clear();
        m_hoverTimer.stop();
    }

    // Cursor follows keyboard focus.
    void activated(KWin::EffectWindow *w)
    {
        auto pointer = KWin::input()->pointer();
        bool globalBlock = KWin::effects->isScreenLocked() || pointer->buttons() != Qt::NoButton
            || pointer->isConstrained() || !pointer->supportsWarping() || !m_cursorFollows;
        for (auto other : KWin::effects->stackingOrder()) {
            if (other->isUserMove() || other->isUserResize()) {
                globalBlock = true;
            }
        }
        WindowState state;
        if (w) {
            state.exists = true;
            state.deleted = w->isDeleted();
            state.minimized = w->isMinimized();
            state.hidden = w->isHidden();
            state.onCurrentDesktop = w->isOnCurrentDesktop() && w->isOnCurrentActivity();
            state.normalOrDialog = w->isNormalWindow() || w->isDialog();
            state.fullScreen = w->isFullScreen();
            state.moveResize = w->isUserMove() || w->isUserResize();
        }
        const QPointF pos = KWin::input()->globalPointer();
        const bool inside = w && w->frameGeometry().contains(pos);
        // Always consume: the token is single-use even when the warp is skipped.
        if (!spy.policy.consume(spy.clock.elapsed(), !eligible(state, globalBlock), inside)) {
            return;
        }
        const auto frame = w->frameGeometry();
        const Point t = targetPoint(frame.x(), frame.y(), frame.width(), frame.height(), xPercent, yPercent);
        // The warp's own motion event reaches the spy too (warp=true): it finds
        // no token and never counts as hover motion.
        if (m_debug) qInfo() << "ASHLAR_HOVER: warp to" << t.x << t.y;
        KWin::input()->warpPointer(QPointF(t.x, t.y));
    }

    FocusInput spy;
    int xPercent = 50;
    int yPercent = 50;
    bool m_cursorFollows = true;
    // popup-aware hover focus
    bool m_hoverOn = false;
    bool m_forced = false; // KWin's runtime policy was switched to ClickToFocus by us
    bool m_debug = false;
    bool m_autoRaise = false;
    bool m_lastActivePopup = false;
    int m_delay = 300;
    int m_autoRaiseInterval = 750;
    QString m_nativePolicy = QStringLiteral("ClickToFocus");
    SkipList m_skip;
    HoverTracker m_tracker;
    QPointF m_lastPos;
    QTimer m_hoverTimer;
    QTimer m_raiseTimer;
    QPointer<KWin::Window> m_pending;
    QPointer<KWin::Window> m_ownFocus;
    QPointer<KWin::Window> m_raise;
};

KWIN_EFFECT_FACTORY_ENABLED(CursorFocus, "metadata.json", return false;)
#include "main.moc"
