#!/bin/bash
# goto.sh X Y : closed-loop pointer move with ydotool (relative moves are accelerated)
tx=$1; ty=$2
for i in $(seq 10); do
  c=$("$(dirname "$0")"/probe.sh | grep -o '"cursor":\[[0-9,]*\]' | grep -o '[0-9]*,[0-9]*'); cx=${c%,*}; cy=${c#*,}
  dx=$((tx-cx)); dy=$((ty-cy))
  if [ ${dx#-} -le 6 ] && [ ${dy#-} -le 6 ]; then echo "at $cx,$cy"; exit 0; fi
  mx=$((dx*2/3)); my=$((dy*2/3)); [ $mx -eq 0 ] && mx=$((dx>0?1:(dx<0?-1:0))); [ $my -eq 0 ] && my=$((dy>0?1:(dy<0?-1:0)))
  timeout 5 ydotool mousemove -- $mx $my; sleep 0.15
done
echo "gave up at $cx,$cy"; exit 1
