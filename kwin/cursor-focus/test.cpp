#include "policy.h"
#include <cassert>
#include <iostream>

static WindowState good()
{
    WindowState w;
    w.exists = true;
    w.normalOrDialog = true;
    w.onCurrentDesktop = true;
    return w;
}

int main()
{
    FocusPolicy p;
    assert(!p.consume(0, false, false));
    p.keyboard(10, true);
    assert(p.consume(20, false, false));
    assert(!p.consume(21, false, false));
    std::cout << "PASS keyboard token required and consumed once\n";
    p.keyboard(100, true); p.cancel(); assert(!p.consume(110, false, false));
    std::cout << "PASS pointer/touch cancellation\n";
    p.keyboard(100, false); assert(!p.consume(110, false, false));
    std::cout << "PASS unmodified typing cannot arm\n";
    p.keyboard(100, true); assert(!p.consume(351, false, false));
    std::cout << "PASS stale keyboard token expires\n";
    p.keyboard(100, true); assert(!p.consume(110, true, false));
    assert(!p.consume(111, false, false));
    std::cout << "PASS guarded activation discards token\n";
    p.keyboard(100, true); assert(!p.consume(110, false, true));
    assert(!p.consume(111, false, false));
    std::cout << "PASS pointer already inside never snaps or loops\n";

    // key(now, pressed, isModifierKey, modifierHeld)
    FocusPolicy k;
    k.key(100, true, false, true);   // Alt+Tab press arms
    k.key(900, false, true, false);  // Alt released 800 ms later re-arms
    assert(k.consume(950, false, false));
    k.key(1000, false, true, false); // a bare modifier release never arms
    assert(!k.consume(1010, false, false));
    k.key(2000, true, true, true);   // pressing a modifier itself never arms
    assert(!k.consume(2010, false, false));
    std::cout << "PASS modifier release re-arms only a live token\n";

    FocusPolicy a; a.onlyOutside = false;
    a.keyboard(100, true); assert(a.consume(110, false, true));
    std::cout << "PASS always mode warps inside the window too\n";

    assert(eligible(good(), false));
    { auto w = good(); w.exists = false; assert(!eligible(w, false)); }
    { auto w = good(); w.fullScreen = true; assert(!eligible(w, false)); }
    { auto w = good(); w.minimized = true; assert(!eligible(w, false)); }
    { auto w = good(); w.hidden = true; assert(!eligible(w, false)); }
    { auto w = good(); w.onCurrentDesktop = false; assert(!eligible(w, false)); }
    { auto w = good(); w.normalOrDialog = false; assert(!eligible(w, false)); }
    { auto w = good(); w.moveResize = true; assert(!eligible(w, false)); }
    assert(!eligible(good(), true)); // global block: drag, button, lock, constraint
    std::cout << "PASS fullscreen, hidden pad, drag/resize, lock and shell windows are skipped\n";

    auto t = targetPoint(100, 200, 800, 400, 50, 50);
    assert(t.x == 500 && t.y == 400);
    t = targetPoint(0, 0, 1000, 1000, 5, 99); // clamped to 10..90 %
    assert(t.x == 100 && t.y == 900);
    std::cout << "PASS target point is a clamped frame percentage\n";
}
