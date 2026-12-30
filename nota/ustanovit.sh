#!/bin/bash
# Установщик ноты для Fedora, Ubuntu, Debian, Mint, Arch, Manjaro, openSUSE и похожих. На NixOS — см. README
#   bash ustanovit.sh            поставить или обновить
#   bash ustanovit.sh --files    то же, но сразу со своей музыкой с диска (потом это меняется во «Внешнем виде»)
#   bash ustanovit.sh --udalit   удалить (вход, настройки и кэш остаются, если не добавить --vsyo)
set -euo pipefail
export PYTHONSAFEPATH=1          # python не должен брать модули из папки, в которой его запустили: там может лежать чужой pip.py
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# код один, имён два: nota-ytm — открывается с YouTube Music, nota — со своей музыкой. Папки и команды у них разные, могут стоять рядом
FILES=; case "${1:-}" in files | --files) FILES=1; shift ;; esac
[ "$(cat "$HERE/name.txt" 2>/dev/null)" != nota ] || FILES=1          # запущен из уже поставленной ноты
if [ -z "$FILES" ]; then N=nota-ytm; CMD=nota-ytm; TITLE="nota YouTube"; else N=nota; CMD=nota-qt; TITLE=nota; fi
DATA=${XDG_DATA_HOME:-$HOME/.local/share}; ROOT=$DATA/$N; APP=$ROOT/ustanovka; BIN=$HOME/.local/bin/$CMD
DESK=$DATA/applications/$CMD.desktop; LINKS=$DATA/applications/$N-links.desktop; ICON=$DATA/icons/hicolor/scalable/apps/$N.svg
L=${NOTA_LANG:-${LC_ALL:-${LC_MESSAGES:-${LANG:-en}}}}; case ${L:0:2} in ru | be | kk) L=ru ;; uk) L=uk ;; *) L=en ;; esac
t() { case $L in ru) printf %s "$1" ;; uk) printf %s "$2" ;; *) printf %s "$3" ;; esac; }      # t "по-русски" "українською" "in English"
say() { printf '\033[1;35m♪\033[0m %s\n' "$*"; }
die() { printf '\033[1;31m%s\033[0m %s\n' "$(t 'Не вышло:' 'Не вийшло:' 'Failed:')" "$*" >&2; exit 1; }

[ "$(id -u)" != 0 ] || die "$(t "запусти без sudo, от своего имени. Пароль спрошу сам, когда понадобится." "запусти без sudo, від свого імені. Пароль спитаю сам, коли знадобиться." "run it without sudo, as yourself. It will ask for the password when needed.")"

if [ -e "$BIN" ] && [ "$(readlink "$BIN")" != "$APP/zapusk.sh" ]; then die "$(t "$BIN уже есть, и поставил его не я. Убери его и запусти ещё раз." "$BIN вже є, і поставив його не я. Прибери його й запусти ще раз." "$BIN already exists and wasn't put there by this installer. Move it away and run again.")"; fi
if [ "${1:-}" = --udalit ] || [ "${1:-}" = --remove ]; then
	[ -x "$BIN" ] && "$BIN" --links off >/dev/null 2>&1 || true
	rm -rf "$APP" "$APP.novaya" "$APP.staraya" "$ROOT/znachok" "$ROOT/app" "$ROOT/ytdlp" "$ROOT/ytdlp.novaya"; rm -f "$BIN" "$DESK" "$LINKS" "$ICON"
	if [ "${2:-}" = --vsyo ] || [ "${2:-}" = --all ]; then rm -rf "$ROOT" "${XDG_CONFIG_HOME:-$HOME/.config}/$N" "${XDG_CACHE_HOME:-$HOME/.cache}/$N" "${XDG_STATE_HOME:-$HOME/.local/state}/$N"; fi
	say "$(t "Нота удалена. Системные mpv и ffmpeg остались: ими могут пользоваться другие программы." "Ноту видалено. Системні mpv та ffmpeg залишились: ними можуть користуватися інші програми." "nota is removed. The system's mpv and ffmpeg stay: other apps may be using them.")"; exit 0
fi
[ -z "${1:-}" ] || die "$(t "не знаю «$1». Можно без ничего или --udalit" "не знаю «$1». Можна без нічого або --remove" "unknown option: $1. Use no options, or --remove")"

[ -d "$HERE/nota/qt" ] || die "$(t "рядом нет папки nota. Распакуй архив целиком и запусти установщик из него." "поруч немає теки nota. Розпакуй архів повністю й запусти встановлювач з нього." "there is no nota folder next to me. Unpack the whole archive and run the installer from it.")"
case $(uname -m) in x86_64 | aarch64) ;; *) die "$(t "процессор $(uname -m) не поддерживается: для него нет готового Qt" "процесор $(uname -m) не підтримується: для нього немає готового Qt" "$(uname -m) is not supported: there is no prebuilt Qt for it")" ;; esac
[ ! -e /etc/NIXOS ] || die "$(t "это NixOS, для неё другой способ: см. README" "це NixOS, для неї інший спосіб: див. README" "this is NixOS, it has its own way: see the README")"
glibc=$(getconf GNU_LIBC_VERSION 2>/dev/null | awk '{print $2}') || true
[ -n "$glibc" ] || die "$(t "нужна обычная glibc. Alpine и другие системы на musl не подойдут." "потрібна звичайна glibc. Alpine та інші системи на musl не підійдуть." "glibc is required. Alpine and other musl systems won't work.")"
[ "$(printf '%s\n' 2.34 "$glibc" | sort -V | head -1)" = 2.34 ] || die "$(t "система старовата (glibc $glibc, нужна от 2.34): Ubuntu 22.04, Debian 12, Fedora 35 или новее" "система застара (glibc $glibc, потрібна від 2.34): Ubuntu 22.04, Debian 12, Fedora 35 або новіші" "the system is too old (glibc $glibc, 2.34+ needed): Ubuntu 22.04, Debian 12, Fedora 35 or newer")"

# --- системные программы: только то, чего нет
root() { if command -v sudo >/dev/null; then sudo "$@"; elif command -v doas >/dev/null; then doas "$@"; else die "$(t "нет sudo. Поставь сам: $*" "немає sudo. Постав сам: $*" "no sudo. Install this yourself: $*")"; fi; }
py() { local p; for p in python3 python3.14 python3.13 python3.12 python3.11; do command -v $p >/dev/null && $p -c 'import sys; sys.exit(not (3, 11) <= sys.version_info[:2] <= (3, 15))' 2>/dev/null && { echo $p; return; }; done; return 1; }
if command -v apt-get >/dev/null; then
	want="mpv ffmpeg xdg-utils libglib2.0-bin python3 python3-venv libegl1 libgl1 libopengl0 libfontconfig1 libxkbcommon0 libxkbcommon-x11-0 libdbus-1-3 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxcb-shape0 libxcb-xinerama0 libwayland-cursor0 libwayland-egl1 libpulse0"
	has() { dpkg-query -W -f '${Status}' "$1" 2>/dev/null | grep -q 'ok installed'; }
	put() { root apt-get update -qq; root env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "$@"; }
elif command -v dnf >/dev/null; then
	want="mpv xdg-utils glib2 python3 mesa-libEGL mesa-libGL libglvnd-opengl fontconfig libxkbcommon libxkbcommon-x11 dbus-libs xcb-util-cursor xcb-util-wm xcb-util-keysyms libwayland-cursor libwayland-egl pulseaudio-libs"
	command -v ffmpeg >/dev/null || want="$want ffmpeg-free"
	has() { rpm -q "$1" >/dev/null 2>&1; }
	put() { root dnf install -y "$@"; }
elif command -v pacman >/dev/null; then
	want="mpv ffmpeg xdg-utils glib2 python libglvnd fontconfig libxkbcommon libxkbcommon-x11 dbus xcb-util-cursor xcb-util-wm xcb-util-keysyms wayland libpulse"
	has() { pacman -Qq "$1" >/dev/null 2>&1; }
	put() { root pacman -S --needed --noconfirm "$@"; }
elif command -v zypper >/dev/null; then
	want="mpv xdg-utils glib2-tools python3 libEGL.so.1()(64bit) libGL.so.1()(64bit) libOpenGL.so.0()(64bit) libgthread-2.0.so.0()(64bit) fontconfig libxkbcommon0 libxkbcommon-x11-0 libdbus-1-3 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libwayland-cursor0 libwayland-egl1 libpulse0"
	command -v ffmpeg >/dev/null || want="$want ffmpeg"
	has() { rpm -q --whatprovides "$1" >/dev/null 2>&1; }
	put() { root zypper --non-interactive install --no-recommends "$@"; }
else
	want=""
	for c in mpv ffmpeg gdbus xdg-open; do command -v $c >/dev/null || die "$(t "незнакомый дистрибутив. Поставь сам mpv, ffmpeg, glib2, xdg-utils и python 3.11 или новее с модулем venv, потом запусти меня ещё раз (сейчас нет: $c)" "незнайомий дистрибутив. Постав сам mpv, ffmpeg, glib2, xdg-utils і python 3.11 або новіший з модулем venv, потім запусти мене ще раз (зараз немає: $c)" "unknown distribution. Install mpv, ffmpeg, glib2, xdg-utils and python 3.11+ with venv yourself, then run me again (missing now: $c)")"; done
fi
need=(); for p in $want; do has "$p" || need+=("$p"); done
if [ ${#need[@]} -gt 0 ]; then
	say "$(t "Ставлю из твоей системы: ${need[*]}" "Ставлю з твоєї системи: ${need[*]}" "Installing from your system: ${need[*]}")"
	put "${need[@]}" || die "$(t "система не поставила пакеты (что именно, написано выше)" "система не поставила пакунки (що саме, написано вище)" "the system didn't install the packages (details above)")"
fi
for c in mpv ffmpeg; do command -v $c >/dev/null || die "$(t "$c так и не появился" "$c так і не з'явився" "$c is still missing")"; done
if ! py >/dev/null && command -v apt-get >/dev/null; then say "$(t "Твой python старый, ставлю рядом 3.11" "Твій python старий, ставлю поруч 3.11" "Your python is old, adding 3.11 next to it")"; put python3.11 python3.11-venv || true; fi      # Ubuntu 22.04
P=$(py) || die "$(t "нужен python от 3.11 до 3.15, а есть $(python3 -V 2>&1)" "потрібен python від 3.11 до 3.15, а є $(python3 -V 2>&1)" "python 3.11 to 3.15 is needed, you have $(python3 -V 2>&1)")"

# --- нота и библиотеки: в свою папку, системный python не трогаю. Собираю рядом и подменяю в конце: оборвётся — прежняя цела
say "$(t "Качаю библиотеки (около 350 МБ, один раз)" "Завантажую бібліотеки (близько 350 МБ, один раз)" "Downloading libraries (about 350 MB, once)")"
rm -rf "$APP.novaya"; mkdir -p "$APP.novaya" "$(dirname "$BIN")" "$(dirname "$DESK")" "$(dirname "$ICON")"
trap 'rm -rf "$APP.novaya"' EXIT
cp -r "$HERE/nota" "$HERE/icon" "$APP.novaya/"; cp "$HERE/nota_start.py" "$HERE/ustanovit.sh" "$APP.novaya/"; echo $N > "$APP.novaya/name.txt"
$P -m venv "$APP.novaya/venv" || die "$(t "python не смог создать свою папку (venv)" "python не зміг створити свою теку (venv)" "python couldn't create its folder (venv)")"
V=$APP.novaya/venv
# потолок версий — чтобы завтрашняя несовместимая библиотека не сломала установку; yt-dlp без потолка: ему надо поспевать за YouTube
pip() { "$V/bin/python" -m pip install -q --disable-pip-version-check --retries 10 --timeout 60 --only-binary :all: "$@"; }
{ pip --upgrade "pip>=26.2" && pip "PySide6==6.12.1" "numpy<3" "pillow<14" "mutagen<2" "rich<16" "dbus-fast<6" "ytmusicapi<2" "cryptography<52" "secretstorage<4" "yt-dlp[default,deno]"; } || die "$(t "библиотеки не скачались. Проверь интернет и запусти ещё раз." "бібліотеки не завантажились. Перевір інтернет і запусти ще раз." "the libraries didn't download. Check your connection and run it again.")"
for Q in "$V"/lib*/python3*/site-packages/PySide6; do                    # браузер внутри Qt ноте не нужен, а это полгигабайта; на Fedora он в lib64
	rm -rf "$Q"/Qt/lib/libQt6WebEngine* "$Q"/Qt/libexec/QtWebEngineProcess "$Q"/Qt/resources/qtwebengine* "$Q"/Qt/resources/v8_context* "$Q"/Qt/translations/qtwebengine_locales "$Q"/QtWebEngine* "$Q"/Qt/qml/QtWebEngine
done
cat > "$APP.novaya/ytdlp.py" <<'PY'
"""Свежий yt-dlp: YouTube меняется, и старый перестаёт играть. Раз в сутки качает новый в сторону, встаёт он при следующем запуске."""
import json, os, re, shutil, subprocess, sys, time, urllib.request
from importlib.metadata import version
from pathlib import Path
root = Path(sys.argv[1]); new, mark = root / "ytdlp.novaya", root / "ytdlp.kogda"
nums = lambda v: tuple(map(int, re.findall(r"\d+", v)[:3]))
if mark.is_file() and time.time() - mark.stat().st_mtime < 86400: sys.exit()
d = json.load(urllib.request.urlopen("https://pypi.org/pypi/yt-dlp/json", timeout=30))["info"]
mark.touch()
if nums(d["version"]) <= nums(version("yt-dlp")): sys.exit()
ejs = [m[0] for x in d["requires_dist"] or [] if (m := re.match(r"yt-dlp-ejs==[\w.]+", x))]
tmp = root / f"ytdlp.tmp{os.getpid()}"
try:
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "--no-deps", "--only-binary", ":all:", "--target", tmp, f"yt-dlp=={d['version']}", *ejs], check=True)
    subprocess.run([sys.executable, "-c", "import yt_dlp, yt_dlp_ejs; yt_dlp.YoutubeDL({'quiet': True})"], env={**os.environ, "PYTHONPATH": str(tmp)}, check=True)
    shutil.rmtree(new, ignore_errors=True); tmp.rename(new)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
PY
cat > "$APP.novaya/zapusk.sh" <<'SH'
#!/bin/bash
A=$(cd "$(dirname "$(readlink -f "$0")")" && pwd); R=$(dirname "$A"); PY=$A/venv/bin/python
export PYTHONSAFEPATH=1          # не брать модули из текущей папки
case "${1:-}" in
--udalit | --remove) exec bash "$A/ustanovit.sh" "$@" ;;
--link | --links) ;;
*)
	if [ -d "$R/ytdlp.novaya" ]; then rm -rf "$R/ytdlp"; mv "$R/ytdlp.novaya" "$R/ytdlp"; fi
	# двойные скобки: проверка не остаётся «ребёнком» ноты и не висит потом зомби
	[ "${NOTA_UPDATE:-1}" = 0 ] || ( (sleep 20; [ -d "$R/ytdlp" ] && export PYTHONPATH="$R/ytdlp"; exec "$PY" "$A/ytdlp.py" "$R") >/dev/null 2>&1 & )
	;;
esac
[ -d "$R/ytdlp" ] && export PYTHONPATH="$R/ytdlp${PYTHONPATH:+:$PYTHONPATH}"
export PATH="$A/venv/bin:$PATH" NOTA_USTANOVKA=1
export NOTA_NAME=$(cat "$A/name.txt")
exec "$PY" -u "$A/nota_start.py" "$@"
SH
chmod +x "$APP.novaya/zapusk.sh"
PATH="$V/bin:$PATH" "$V/bin/python" -c "import PySide6.QtQuick, PySide6.QtMultimedia, numpy, PIL, mutagen, rich, dbus_fast, ytmusicapi, cryptography, yt_dlp, yt_dlp_ejs, secretstorage" || die "$(t "библиотеки скачались, но не открываются (ошибка выше). Скинь её в чат." "бібліотеки завантажились, але не відкриваються (помилка вище). Скинь її в чат." "the libraries downloaded but don't load (error above). Please report it.")"

grep -rlIF "$APP.novaya" "$V/bin" "$V/pyvenv.cfg" | while IFS= read -r f; do sed -i "s|$APP.novaya|$APP|g" "$f"; done      # venv помнит своё место, а папка сейчас переедет
rm -rf "$APP.staraya"; [ ! -d "$APP" ] || mv "$APP" "$APP.staraya"
mv "$APP.novaya" "$APP"; rm -rf "$APP.staraya" "$ROOT/ytdlp" "$ROOT/ytdlp.novaya"
ln -sfn "$APP/zapusk.sh" "$BIN"; install -m644 "$APP/icon/$N.svg" "$ICON"
printf '[Desktop Entry]\nType=Application\nName=%s\nComment=Music player\nComment[ru]=Музыкальный плеер\nComment[uk]=Музичний плеєр\nExec="%s"%s\nIcon=%s\nCategories=AudioVideo;Audio;Player;\nStartupWMClass=%s\n' "$TITLE" "$BIN" "$([ $N = nota ] && printf ' %%F\nMimeType=audio/mpeg;audio/flac;audio/x-flac;audio/ogg;audio/opus;audio/mp4;audio/x-m4a;audio/wav;audio/x-wav;audio/x-ape;audio/aac;audio/x-wavpack;')" $N $CMD > "$DESK"
printf '[Desktop Entry]\nType=Application\nName=nota — links\nName[ru]=nota — ссылки\nName[uk]=nota — посилання\nNoDisplay=true\nExec="%s" --link %%u\n' "$BIN" > "$LINKS"
command -v update-desktop-database >/dev/null && update-desktop-database -q "$DATA/applications" || true
say "$(t "Готово! Нота в меню программ: «$TITLE». Из терминала: $BIN" "Готово! Нота в меню програм: «$TITLE». З термінала: $BIN" "Done! Find “$TITLE” in your app menu. From a terminal: $BIN")"
say "$(t "Новые версии приходят сами. Удалить: $BIN --udalit" "Нові версії приходять самі. Видалити: $BIN --remove" "New versions arrive by themselves. To remove: $BIN --remove")"
