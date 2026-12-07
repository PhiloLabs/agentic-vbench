#!/bin/bash
# Start the virtual desktop and open the starter project in Kdenlive (run by the step's setup.sh, before the agent).
# Display :1 at 1920x1200, openbox, a session D-Bus and PulseAudio, as on the record run machines.
set -u
export DISPLAY=:1 QT_QPA_PLATFORM=xcb XDG_RUNTIME_DIR=/tmp/xdg-avb
mkdir -p "$XDG_RUNTIME_DIR" && chmod 700 "$XDG_RUNTIME_DIR"
nohup Xvfb :1 -screen 0 1920x1200x24 -nolisten tcp > /tmp/xvfb.log 2>&1 &
for _ in $(seq 1 50); do xdpyinfo -display :1 > /dev/null 2>&1 && break; sleep 0.2; done
nohup openbox > /tmp/openbox.log 2>&1 &
eval "$(dbus-launch --sh-syntax)"
pulseaudio --start --exit-idle-time=-1 > /dev/null 2>&1 || true
cd /workspace/materials
nohup kdenlive /workspace/materials/starter.kdenlive > /tmp/kdenlive.log 2>&1 &
# wait for the main window (title "<sequence> — Kdenlive"; the splash screen does not count), then fill the screen
main_win() { wmctrl -l | grep -v -i splash | grep -E -- "— Kdenlive$" | awk '{print $1}' | tail -1; }
for _ in $(seq 1 180); do [ -n "$(main_win)" ] && break; sleep 1; done
sleep 5
W=$(main_win)
[ -n "$W" ] && { wmctrl -i -r "$W" -b add,maximized_vert,maximized_horz; wmctrl -i -a "$W"; } 2>/dev/null
sleep 2
mkdir -p /logs/artifacts
echo "desktop up: main window ${W:-NONE}; title: $(xdotool getactivewindow getwindowname 2>/dev/null)" \
    | tee /logs/artifacts/desktop_start.txt
scrot -o /logs/artifacts/desktop_start.png 2>/dev/null || true
