// Test-only fake input driver for an ISOLATED nested kwin_wayland.
// Reads commands from stdin, one per line:
//   k <evdev code> <0|1>    key release/press
//   m <x> <y>               absolute pointer motion
//   b <evdev button> <0|1>  pointer button
//   s <ms>                  sleep
#include "fake-input-client.h"
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <wayland-client.h>

static struct org_kde_kwin_fake_input *fake;

static void global(void *d, struct wl_registry *r, uint32_t name, const char *iface, uint32_t ver)
{
    (void)d;
    if (strcmp(iface, "org_kde_kwin_fake_input") == 0) {
        fake = wl_registry_bind(r, name, &org_kde_kwin_fake_input_interface, ver < 4 ? ver : 4);
        fprintf(stderr, "FAKEIN: bound v%u\n", ver);
    }
}
static void global_remove(void *d, struct wl_registry *r, uint32_t n) { (void)d; (void)r; (void)n; }
static const struct wl_registry_listener listener = {global, global_remove};

int main(void)
{
    struct wl_display *dpy = wl_display_connect(NULL);
    if (!dpy) { fprintf(stderr, "FAKEIN: no display\n"); return 2; }
    struct wl_registry *reg = wl_display_get_registry(dpy);
    wl_registry_add_listener(reg, &listener, NULL);
    wl_display_roundtrip(dpy);
    if (!fake) { fprintf(stderr, "FAKEIN: fake input not offered\n"); return 3; }
    org_kde_kwin_fake_input_authenticate(fake, "cursorfocus-test", "isolated test");
    wl_display_roundtrip(dpy);
    char line[128];
    while (fgets(line, sizeof line, stdin)) {
        unsigned a, b; double x, y;
        if (sscanf(line, "k %u %u", &a, &b) == 2) org_kde_kwin_fake_input_keyboard_key(fake, a, b);
        else if (sscanf(line, "m %lf %lf", &x, &y) == 2)
            org_kde_kwin_fake_input_pointer_motion_absolute(fake, wl_fixed_from_double(x), wl_fixed_from_double(y));
        else if (sscanf(line, "b %u %u", &a, &b) == 2) org_kde_kwin_fake_input_button(fake, a, b);
        else if (sscanf(line, "s %u", &a) == 1) usleep(a * 1000);
        wl_display_roundtrip(dpy);
        printf("ok\n"); fflush(stdout);
    }
    wl_display_disconnect(dpy);
    return 0;
}
