<p align="center"><a href="README.md">English</a> · <a href="README.uk.md">Українська</a> · <a href="README.ru.md">Русский</a></p>

<div align="center">

<img src="img/nota.svg" width="120" alt="nota">

# nota

**Плеер для YouTube Music на Linux: слова горят по буквам, а цвета берутся из обложки**

Это ИИ-слоп, простите 🙏<br><sub>код, картинки и видео сделаны вместе с моим другом Опусом 5.6</sub>

![Linux](https://img.shields.io/badge/Linux-%D0%BF%D0%BB%D0%B5%D0%B5%D1%80-1f2430?style=flat-square&logo=linux&logoColor=white) ![NixOS](https://img.shields.io/badge/NixOS-flake-1f2430?style=flat-square&logo=nixos&logoColor=white) ![Qt](https://img.shields.io/badge/Qt_Quick-6-1f2430?style=flat-square&logo=qt&logoColor=white) ![Python](https://img.shields.io/badge/Python-3-1f2430?style=flat-square&logo=python&logoColor=white) ![Сборка](https://img.shields.io/github/v/release/Menkar003/nota?style=flat-square&label=%D1%81%D0%B1%D0%BE%D1%80%D0%BA%D0%B0&color=ff3355)

<img src="img/slova.webp" width="900" alt="Слова песни загораются по буквам">

</div>

https://github.com/user-attachments/assets/77685189-ca2d-4ba4-b04e-04b72c572b37

<p align="center"><b>Видео на 52 секунды</b>, со звуком</p>

## Что умеет

| Что | Как это |
|---|---|
| 🎤 **Слова как в караоке** | загораются по буквам: где известно время каждого слова — точно за голосом, где нет — примерно; спетое светится; клик по строке перематывает туда |
| 🎨 **Цвет от обложки** | кнопки, фон и слова подстраиваются под каждую песню |
| 🌀 **Визуализатор** | 29 сцен и 24 фильтра, все двигаются под музыку |
| 🎬 **Клипы** | песня или клип, одной кнопкой; качество под твой интернет, на компьютер ничего не сохраняется |
| 📻 **Похожие без конца** | альбом кончился, а музыка нет; можно выбрать настроение |
| 📚 **Твой YouTube Music** | главная, плейлисты, лайки, библиотека и история после входа |
| 📁 **Свои файлы** | музыка с компьютера играет рядом с YouTube Music или вместо него |
| 🔎 **Поиск** | треки, видео и плейлисты, прошлые запросы под рукой |
| 🚫 **Меньше ИИ-треков** | известные ИИ-исполнители спрятаны в похожих, поиске и на главной; любого можно отметить или вернуть самому |
| 🌍 **Три языка** | русский, украинский, английский |
| 🔄 **Обновляется сама** | нажал на плашку, и играет та же песня с той же секунды |

## Как выглядит

<table>
<tr>
<td valign="top" width="50%"><img src="img/glavnaya.webp" alt="Главная"><br><p align="center"><b>Главная</b></p></td>
<td valign="top" width="50%"><img src="img/ochered.webp" alt="Очередь"><br><p align="center"><b>Очередь</b> выезжает сбоку и ничего не закрывает</p></td>
</tr>
<tr>
<td valign="top"><img src="img/albom.webp" alt="Альбом"><br><p align="center"><b>Альбом</b></p></td>
<td valign="top"><img src="img/poisk.webp" alt="Поиск"><br><p align="center"><b>Поиск</b> с карточкой исполнителя</p></td>
</tr>
<tr>
<td valign="top"><img src="img/volna.webp" alt="Волна"><br><p align="center"><b>Zen, «Волна»</b>: три формы, обложка может крутиться диском</p></td>
<td valign="top"><img src="img/vizualizator.webp" alt="Визуализатор"><br><p align="center"><b>Zen, визуализатор</b></p></td>
</tr>
<tr>
<td valign="top"><img src="img/plastinka.webp" alt="Пластинка"><br><p align="center"><b>Пластинка</b> выезжает из обложки и крутится</p></td>
<td valign="top"><img src="img/cd.webp" alt="CD"><br><p align="center"><b>CD</b> вместо пластинки, если он тебе ближе</p></td>
</tr>
</table>

### Под себя

<div align="center"><img src="img/vid.webp" width="820" alt="Настройки"></div>

Восемь готовых тем в один щелчок или всё своё: цвета, фон, шрифты, углы, размер плиток и слов, свечение, значок. Пример рядом меняется сразу.

## Клавиши

| Везде | | В zen | |
|---|---|---|---|
| <kbd>Пробел</kbd> | пауза | <kbd>I</kbd> | следующий вид |
| <kbd>N</kbd> / <kbd>P</kbd> | следующая / прошлая | <kbd>V</kbd> | другой эффект или волна |
| <kbd>Z</kbd> | открыть или закрыть zen | <kbd>R</kbd> | диск вместо обложки |
| <kbd>E</kbd> | очередь | <kbd>Tab</kbd> | только визуализатор |
| <kbd>/</kbd> | поиск | <kbd>←</kbd> / <kbd>→</kbd> | перемотка на 5 секунд |
| <kbd>?</kbd> | весь список | <kbd>[</kbd> / <kbd>]</kbd> | сдвинуть слова раньше / позже |

Работают и в русской раскладке.

## Как поставить

```sh
curl -fsSL https://raw.githubusercontent.com/Menkar003/nota/main/install.sh | bash
```

Для **Fedora, Ubuntu 22.04+, Debian 12+, Arch, openSUSE Tumbleweed** и похожих. Запускай без sudo: пароль он спросит сам, если не хватает mpv или ffmpeg. Один раз скачает около 350 МБ и сложит всё в свою папку. Удалить: `nota-ytm --remove`.

Нота — одна программа: YouTube Music, твои файлы или всё сразу. Что нужно, выбираешь в любой момент: «Настройки» → «Что в ноте». Обновляется сама.

**NixOS:** попробовать: `nix run github:Menkar003/nota`. Оставить насовсем: добавь flake и модуль:

```nix
inputs.nota.url = "github:Menkar003/nota";
# в modules (для home-manager: nota.homeModules.default):
nota.nixosModules.default
{ programs.nota-ytm.enable = true; }
```

Чтобы видеть свои плейлисты и лайки, войди на music.youtube.com в браузере (лучше всего Firefox), а потом нажми в ноте «Войти в YouTube Music». Пароль нота не спрашивает. Доступ к YouTube Music неофициальный: YouTube это не одобряет и может ограничить аккаунт.

Windows и macOS пока не поддерживаются.

nota — свободная программа: © 2026 Menkar003, [GPL-3.0](LICENSE). Пользуйся, меняй, раздавай; раздаёшь изменённую версию — открой и её код.

Тексты берутся из [LRCLIB](https://lrclib.net/), NetEase Cloud Music и YouTube Music: чтобы их найти, нота отправляет туда исполнителя, название, альбом и длину песни, в том числе для твоих файлов.

Время слов дают [Better Lyrics](https://better-lyrics.boidu.dev/) и LRCMux (`api.lrcmux.dev`): нота отправляет туда исполнителя, название, альбом и длину песни.

Для песен, которых там нет, нота может поставить время слов сама: «Настройки» → «Время слов» → «Скачать ИИ» (1,6 ГБ, по желанию). Он слушает песню на твоём процессоре и никуда её не отправляет. Модели качаются у самих авторов: [MMS](https://github.com/facebookresearch/fairseq/tree/main/examples/mms) (Meta, CC BY-NC 4.0, только для некоммерческого использования) и [Demucs](https://github.com/adefossez/demucs) (MIT).

Если песню уже разобрал ИИ у кого-то другого, время слов можно взять готовым, а своё отдать другим: «Настройки» → «Общее время слов». Оба выключателя сначала выключены, и пока они выключены, нота к этому серверу не обращается. Уходят время букв, длина песни и отпечаток текста; сама песня, название, исполнитель и текст не уходят. Но если текст песни известен, по отпечатку можно понять, что это за песня. Своё можно убрать там же.

Часть эффектов визуализатора взята из [lostjared/shaders](https://github.com/lostjared/shaders), автор Jared Bruni ([MIT](licenses/lostjared-shaders-MIT.txt)).

---

<p align="center">Неофициальный плеер, не связан с YouTube и Google. Обложки, названия и тексты песен принадлежат их правообладателям и показаны только для примера.</p>
