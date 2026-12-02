# source me: refuse unless the dry-run helper owns the name and the flag file exists
P=$(cat ${POWER_HELPER_PID_FILE:?set POWER_HELPER_PID_FILE})
OWNER=$(busctl --user status io.github.kal_thor.Ashlar.Helper 2>/dev/null | sed -n 's/^PID=//p')
if [ "$OWNER" != "$P" ] || ! tr '\0' '\n' < /proc/$P/environ | grep -qx ASHLAR_POWER_DRY_RUN=1 || [ ! -e $XDG_RUNTIME_DIR/ashlar-power-dryrun ] || [ "$(timeout 5 qdbus6 org.freedesktop.ScreenSaver /ScreenSaver org.freedesktop.ScreenSaver.GetActive)" != false ]; then
  echo "GUARD: not safe (owner=$OWNER ours=$P)"; exit 1; fi
echo "GUARD ok: dry-run helper $P owns io.github.kal_thor.Ashlar.Helper"
