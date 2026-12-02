// ashlar-profile-watch: run a command whenever the power profile changes.
//
//   ashlar-profile-watch CMD [ARGS...]
//
// Runs `CMD ARGS... <profile>` once at start and again each time
// power-profiles-daemon's ActiveProfile changes (PropertiesChanged on the
// system bus), one at a time. It replaces a Python D-Bus loop that sat idle
// at ~10 MB; this waits in sd_bus_wait() at a fraction of that.
// The battery saver (tools/ashlar-battery-saver) is the command.
//
// ASHLAR_PROFILE_BUS=<address> uses that bus instead (tests).
// Build: cc -O2 -o ashlar-profile-watch ashlar-profile-watch.c -lsystemd
// (tools/ashlar-rebuild does it and installs to ~/.local/lib/ashlar/).
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <systemd/sd-bus.h>
#include <unistd.h>

#define SERVICE "net.hadess.PowerProfiles"
#define OBJECT "/net/hadess/PowerProfiles"

static char **command;
static int command_len;
static char last[64];
static volatile sig_atomic_t stopping;

static void run(const char *profile)
{
    if (!profile || !*profile || strcmp(profile, last) == 0) {
        return;
    }
    snprintf(last, sizeof last, "%s", profile);
    pid_t pid = fork();
    if (pid == 0) {
        char **argv = calloc(command_len + 2, sizeof *argv);
        if (!argv) {
            _exit(127);
        }
        memcpy(argv, command, command_len * sizeof *argv);
        argv[command_len] = (char *)profile;
        execvp(argv[0], argv);
        perror("ashlar-profile-watch: exec");
        _exit(127);
    }
    if (pid > 0) {
        // Keep waiting through SIGTERM: on service stop the restore (ExecStopPost)
        // runs once this main process exits, so a switch in progress must finish first.
        while (waitpid(pid, NULL, 0) < 0 && errno == EINTR) {
        }
    }
}

static int on_changed(sd_bus_message *m, void *userdata, sd_bus_error *error)
{
    (void)userdata;
    (void)error;
    const char *iface = NULL;
    if (sd_bus_message_read(m, "s", &iface) < 0 || strcmp(iface, SERVICE) != 0) {
        return 0;
    }
    if (sd_bus_message_enter_container(m, 'a', "{sv}") < 0) {
        return 0;
    }
    while (sd_bus_message_enter_container(m, 'e', "sv") > 0) {
        const char *key = NULL;
        if (sd_bus_message_read(m, "s", &key) < 0) {
            return 0;
        }
        if (strcmp(key, "ActiveProfile") == 0) {
            const char *value = NULL;
            if (sd_bus_message_read(m, "v", "s", &value) >= 0) {
                run(value);
            }
        } else if (sd_bus_message_skip(m, "v") < 0) {
            return 0;
        }
        sd_bus_message_exit_container(m);
    }
    return 0;
}

static void on_term(int sig)
{
    (void)sig;
    stopping = 1;
}

int main(int argc, char **argv)
{
    if (argc < 2) {
        fprintf(stderr, "usage: ashlar-profile-watch CMD [ARGS...]  (runs CMD ARGS... <profile>)\n");
        return 2;
    }
    command = argv + 1;
    command_len = argc - 1;

    struct sigaction sa = {.sa_handler = on_term};
    sigaction(SIGTERM, &sa, NULL);
    sigaction(SIGINT, &sa, NULL);

    sd_bus *bus = NULL;
    const char *address = getenv("ASHLAR_PROFILE_BUS");
    int r;
    if (address && *address) {
        r = sd_bus_new(&bus);
        if (r >= 0) r = sd_bus_set_address(bus, address);
        if (r >= 0) r = sd_bus_set_bus_client(bus, 1);
        if (r >= 0) r = sd_bus_start(bus);
    } else {
        r = sd_bus_open_system(&bus);
    }
    if (r < 0) {
        fprintf(stderr, "ashlar-profile-watch: bus: %s\n", strerror(-r));
        return 1;
    }
    r = sd_bus_match_signal(bus, NULL, SERVICE, OBJECT, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                            on_changed, NULL);
    if (r < 0) {
        fprintf(stderr, "ashlar-profile-watch: match: %s\n", strerror(-r));
        return 1;
    }

    char *profile = NULL;
    sd_bus_error error = SD_BUS_ERROR_NULL;
    if (sd_bus_get_property_string(bus, SERVICE, OBJECT, SERVICE, "ActiveProfile", &error, &profile) >= 0) {
        printf("watching power profile, now: %s\n", profile);
        fflush(stdout);
        run(profile);
        free(profile);
    } else {
        fprintf(stderr, "ashlar-profile-watch: no profile yet (%s); waiting for changes\n",
                error.message ? error.message : "?");
    }
    sd_bus_error_free(&error);

    while (!stopping) {
        r = sd_bus_process(bus, NULL);
        if (r < 0) {
            fprintf(stderr, "ashlar-profile-watch: %s\n", strerror(-r));
            break;
        }
        if (r > 0) {
            continue;
        }
        r = sd_bus_wait(bus, UINT64_MAX);
        if (r < 0 && r != -EINTR) {
            fprintf(stderr, "ashlar-profile-watch: wait: %s\n", strerror(-r));
            break;
        }
    }
    sd_bus_flush_close_unref(bus);
    return stopping ? 0 : 1;
}
