#!/bin/sh
# Чистая Ubuntu: поставить всё нужное и прогнать проверку. sh proverki/ubuntu.sh (от root или с sudo; только в контейнере или на GitHub)
set -eu
D=$(cd "$(dirname "$0")" && pwd); S=; [ "$(id -u)" = 0 ] || S=sudo
export DEBIAN_FRONTEND=noninteractive
$S apt-get update -qq
$S apt-get install -y -qq --no-install-recommends mpv ffmpeg xdg-utils libglib2.0-bin python3 python3-venv ca-certificates libegl1 libgl1 libopengl0 \
  libgl1-mesa-dri libfontconfig1 libxkbcommon0 libxkbcommon-x11-0 libdbus-1-3 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxcb-shape0 \
  libxcb-xinerama0 libwayland-cursor0 libwayland-egl1 libpulse0 fonts-dejavu-core xvfb xauth dbus dbus-daemon >/dev/null
python3 -m venv /tmp/nota-venv
/tmp/nota-venv/bin/pip install -q --disable-pip-version-check "PySide6==6.12.1" "numpy<3" "pillow<14" "mutagen<2" "rich<16" "dbus-fast<6" \
  "ytmusicapi<2" "cryptography<52" "secretstorage<4" "yt-dlp[default,deno]"
QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1 xvfb-run -a -s "-screen 0 1400x900x24" dbus-run-session -- /tmp/nota-venv/bin/python "$D/proverka.py"
