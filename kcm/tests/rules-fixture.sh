#!/bin/sh
if [ -f "$HOME/fail" ]; then echo 'fixture failure' >&2; exit 1; fi
case "$1" in
apply) kreadconfig6 --file kwinrc --group Script-ashlar-app-rules --key RuleList > "$HOME/called" ;;
snapshot) printf '%s\n' '[{"app":"org.kde.konsole","cls":"konsole","desktop":2,"count":1}]' ;;
*) exit 2 ;;
esac
