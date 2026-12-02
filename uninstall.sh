#!/usr/bin/env bash
# Remove Ashlar for the current user. ./uninstall.sh --help for options (--purge, --yes, --dry-run).
set -euo pipefail
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
for c in python3 python3.14 python3.13 python3.12 python3.11; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
        exec "$(command -v "$c")" "$here/tools/ashlar_install.py" uninstall "$@"
    fi
done
echo "Ashlar needs Python 3.11 or newer as python3 (Arch: python, Fedora/openSUSE: python3, Debian/Ubuntu: python3)." >&2
exit 2
