<p align="center"><a href="README.md">English</a> · <a href="README.uk.md">Українська</a> · <a href="README.ru.md">Русский</a></p>

<div align="center">

<img src="img/nota.svg" width="120" alt="nota">

# nota

**A YouTube Music player for Linux: lyrics light up letter by letter, colors come from the cover**

This is AI slop, sorry 🙏<br><sub>code, pictures and video made together with my friend Opus 5.6</sub>

![Linux](https://img.shields.io/badge/Linux-player-1f2430?style=flat-square&logo=linux&logoColor=white) ![NixOS](https://img.shields.io/badge/NixOS-flake-1f2430?style=flat-square&logo=nixos&logoColor=white) ![Qt](https://img.shields.io/badge/Qt_Quick-6-1f2430?style=flat-square&logo=qt&logoColor=white) ![Python](https://img.shields.io/badge/Python-3-1f2430?style=flat-square&logo=python&logoColor=white) ![build](https://img.shields.io/github/v/release/Menkar003/nota?style=flat-square&label=build&color=ff3355)

<img src="img/en/slova.webp" width="900" alt="Lyrics light up letter by letter">

</div>

https://github.com/user-attachments/assets/e9432e82-22ef-4327-9a2a-078f0ca39c56

<p align="center"><b>52-second video</b>, with sound</p>

## What it does

| What | How |
|---|---|
| 🎤 **Karaoke lyrics** | light up letter by letter: exactly with the voice when word timing is known, approximately when it isn't; sung words glow; click a line to jump there |
| 🎨 **Color from the cover** | buttons, background and lyrics adapt to every song |
| 🌀 **Visualizer** | 29 scenes and 24 filters, all moving to the music |
| 🎬 **Videos** | switch between the song and its video with one button; quality follows your connection, nothing is saved to your computer |
| 📻 **Endless similar songs** | the album ends, the music doesn't; you can pick a mood |
| 📚 **Your YouTube Music** | home, playlists, likes, library and history once you sign in |
| 📁 **Your own files** | music from your computer plays next to YouTube Music, or instead of it |
| 🔎 **Search** | tracks, videos and playlists, with past searches at hand |
| 🚫 **Fewer AI tracks** | known AI artists are hidden in similar songs, search and home; mark or bring back any of them yourself |
| 🌍 **Three languages** | English, Ukrainian, Russian |
| 🔄 **Updates itself** | one click, and the same song goes on from the same second |

## How it looks

<table>
<tr>
<td valign="top" width="50%"><img src="img/en/glavnaya.webp" alt="Home"><br><p align="center"><b>Home</b></p></td>
<td valign="top" width="50%"><img src="img/en/ochered.webp" alt="Queue"><br><p align="center"><b>The queue</b> slides in from the side and covers nothing</p></td>
</tr>
<tr>
<td valign="top"><img src="img/en/albom.webp" alt="Album"><br><p align="center"><b>Album</b></p></td>
<td valign="top"><img src="img/en/poisk.webp" alt="Search"><br><p align="center"><b>Search</b> with an artist card</p></td>
</tr>
<tr>
<td valign="top"><img src="img/en/volna.webp" alt="Wave"><br><p align="center"><b>Zen, Wave</b>: three shapes, the cover can spin as a disc</p></td>
<td valign="top"><img src="img/en/vizualizator.webp" alt="Visualizer"><br><p align="center"><b>Zen, visualizer</b></p></td>
</tr>
<tr>
<td valign="top"><img src="img/en/plastinka.webp" alt="Vinyl"><br><p align="center"><b>Vinyl</b> slides out of the sleeve and spins</p></td>
<td valign="top"><img src="img/en/cd.webp" alt="CD"><br><p align="center"><b>CD</b> instead of vinyl, if you like it better</p></td>
</tr>
</table>

### Make it yours

<div align="center"><img src="img/en/vid.webp" width="820" alt="Settings"></div>

Eight one-click themes, or set everything yourself: colors, background, fonts, corners, tile and lyrics size, glow, icon. The preview changes right away.

## Keyboard

| Everywhere | | In zen | |
|---|---|---|---|
| <kbd>Space</kbd> | pause | <kbd>I</kbd> | next view |
| <kbd>N</kbd> / <kbd>P</kbd> | next / previous | <kbd>V</kbd> | another effect or wave |
| <kbd>Z</kbd> | open or close zen | <kbd>R</kbd> | disc instead of the cover |
| <kbd>E</kbd> | queue | <kbd>Tab</kbd> | visualizer only |
| <kbd>/</kbd> | search | <kbd>←</kbd> / <kbd>→</kbd> | skip 5 seconds |
| <kbd>?</kbd> | the full list | <kbd>[</kbd> / <kbd>]</kbd> | shift lyrics earlier / later |

They work in Cyrillic layouts too.

## Install

```sh
curl -fsSL https://raw.githubusercontent.com/Menkar003/nota/main/install.sh | bash
```

For **Fedora, Ubuntu 22.04+, Debian 12+, Arch, openSUSE Tumbleweed** and similar. Run it without sudo: it asks for the password itself if mpv or ffmpeg is missing. It downloads about 350 MB once and keeps everything in its own folder. To remove: `nota-ytm --remove`.

nota is one app: YouTube Music, your own music files, or both side by side. Choose what you need at any time in “Settings” → “What's in nota”. It updates itself.

**NixOS:** try it with `nix run github:Menkar003/nota`. To keep it, add the flake and the module:

```nix
inputs.nota.url = "github:Menkar003/nota";
# in modules (or nota.homeModules.default for home-manager):
nota.nixosModules.default
{ programs.nota-ytm.enable = true; }
```

To see your playlists and likes, sign in at music.youtube.com in your browser (Firefox works best), then click “Sign in to YouTube Music” in nota. It never asks for your password. Access to YouTube Music is unofficial: YouTube doesn't approve of it and may restrict the account.

Windows and macOS are not supported yet.

nota is free software: © 2026 Menkar003, [GPL-3.0](LICENSE). Use it, change it, share it; if you share a changed version, keep its code open too.

Lyrics come from [LRCLIB](https://lrclib.net/), NetEase Cloud Music and YouTube Music: to find them, nota sends the artist, title, album and length of the song there, for your own files too.

Word timing comes from [Better Lyrics](https://better-lyrics.boidu.dev/) and LRCMux (`api.lrcmux.dev`): nota sends them the artist, title, album and length of the song.

For songs that aren't there, nota can time the words itself: “Settings” → “Word timing” → “Download the AI” (1.6 GB, optional). It listens to the song on your processor and sends it nowhere. The models are downloaded from their authors: [MMS](https://github.com/facebookresearch/fairseq/tree/main/examples/mms) (Meta, CC BY-NC 4.0, non-commercial use only) and [Demucs](https://github.com/adefossez/demucs) (MIT).

If the AI has already timed a song for someone else, you can take that timing ready-made and share yours: “Settings” → “Shared word timing”. Both switches start off, and while they are off nota never contacts this server. What is sent: the timing of the letters, the length of the song and a fingerprint of the lyrics; the song itself, its title, artist and lyrics are not sent. If the lyrics are publicly known, though, the fingerprint can reveal which song it is. You can remove yours in the same place.

Some visualizer effects are adapted from [lostjared/shaders](https://github.com/lostjared/shaders) by Jared Bruni ([MIT](licenses/lostjared-shaders-MIT.txt)).

---

<p align="center">An unofficial player, not affiliated with YouTube or Google. Covers, titles and lyrics belong to their owners and are shown only as examples.</p>
