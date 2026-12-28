{ lib
, stdenvNoCC
, python3
, qt6
, makeDesktopItem
, copyDesktopItems
, mpv-unwrapped
, ffmpeg-headless
, deno
, glib
, xdg-utils
, util-linux
, autoUpdate ? true      # нота сама качает свои новые версии
}:
let
  python = python3.withPackages (p: with p; [
    pyside6
    numpy
    pillow
    mutagen
    rich
    dbus-fast
    ytmusicapi
    cryptography      # подпись обновлений
    yt-dlp
    yt-dlp-ejs        # без него YouTube не отдаёт звук Premium
    secretstorage     # вход из Chrome/Brave: ключ лежит в связке паролей
  ]);
in
stdenvNoCC.mkDerivation {
  pname = "nota-ytm";
  version = "0.1.0";

  src = lib.fileset.toSource {
    root = ../.;
    fileset = lib.fileset.intersection (lib.fileset.unions [ ../nota ../icon ../nota_start.py ]) (lib.fileset.fileFilter (f: !(f.hasExt "pyc")) ../.);
  };

  nativeBuildInputs = [ qt6.wrapQtAppsHook copyDesktopItems ];
  buildInputs = [ qt6.qtbase qt6.qtdeclarative qt6.qtmultimedia qt6.qtsvg qt6.qtwayland ];

  dontBuild = true;
  dontWrapQtApps = true;

  installPhase = ''
    runHook preInstall
    mkdir -p $out/share/nota-ytm
    cp -r nota icon nota_start.py $out/share/nota-ytm/
    ${python}/bin/python -m compileall -q $out/share/nota-ytm/nota
    install -Dm644 icon/nota-ytm.svg $out/share/icons/hicolor/scalable/apps/nota-ytm.svg
    runHook postInstall
  '';

  postFixup = ''
    makeQtWrapper ${python}/bin/python $out/bin/nota-ytm \
      --add-flags "-u $out/share/nota-ytm/nota_start.py" \
      ${lib.optionalString (!autoUpdate) "--set NOTA_UPDATE 0"} \
      --prefix PATH : ${lib.makeBinPath [ mpv-unwrapped ffmpeg-headless deno glib xdg-utils util-linux ]}
  '';

  desktopItems = [
    (makeDesktopItem {
      name = "nota-ytm";
      desktopName = "nota YouTube";
      comment = "YouTube Music player";
      exec = "nota-ytm";
      icon = "nota-ytm";
      categories = [ "AudioVideo" "Audio" "Player" ];
      startupWMClass = "nota-ytm";
    })
    (makeDesktopItem {      # ссылки из Telegram и других программ: включает nota-ytm --links on; без mimeTypes, чтобы не стать браузером самовольно
      name = "nota-ytm-links";
      desktopName = "nota — links";
      exec = "nota-ytm --link %u";
      noDisplay = true;
    })
  ];

  passthru = { inherit python; };

  meta = {
    description = "YouTube Music player";
    mainProgram = "nota-ytm";
    platforms = lib.platforms.linux;
  };
}
