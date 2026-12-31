<p align="center"><a href="README.md">English</a> · <a href="README.uk.md">Українська</a> · <a href="README.ru.md">Русский</a></p>

<div align="center">

<img src="img/nota.svg" width="120" alt="nota">

# nota

**Плеєр для YouTube Music на Linux: слова горять по літерах, а кольори беруться з обкладинки**

Це ШІ-слоп, вибачте 🙏<br><sub>код, картинки й відео зроблені разом із моїм другом Опусом 5.6</sub>

![Linux](https://img.shields.io/badge/Linux-%D0%BF%D0%BB%D0%B5%D1%94%D1%80-1f2430?style=flat-square&logo=linux&logoColor=white) ![NixOS](https://img.shields.io/badge/NixOS-flake-1f2430?style=flat-square&logo=nixos&logoColor=white) ![Qt](https://img.shields.io/badge/Qt_Quick-6-1f2430?style=flat-square&logo=qt&logoColor=white) ![Python](https://img.shields.io/badge/Python-3-1f2430?style=flat-square&logo=python&logoColor=white) ![Сборка](https://img.shields.io/github/v/release/Menkar003/nota?style=flat-square&label=%D0%B7%D0%B1%D1%96%D1%80%D0%BA%D0%B0&color=ff3355)

<img src="img/uk/slova.webp" width="900" alt="Слова пісні загоряються по літерах">

</div>

https://github.com/user-attachments/assets/9b56e654-11b1-41bd-983d-8a93fb8c8c76

<p align="center"><b>Відео на 52 секунди</b>, зі звуком</p>

## Що вміє

| Що | Як це |
|---|---|
| 🎤 **Слова як у караоке** | загоряються по літерах: де відомий час кожного слова — точно за голосом, де ні — приблизно; проспіване світиться; клік по рядку перемотує туди |
| 🎨 **Колір з обкладинки** | кнопки, фон і слова підлаштовуються під кожну пісню |
| 🌀 **Візуалізатор** | 29 сцен і 24 фільтри, усі рухаються під музику |
| 🎬 **Кліпи** | пісня або кліп, однією кнопкою; якість під твій інтернет, на комп'ютер нічого не зберігається |
| 📻 **Схожі без кінця** | альбом закінчився, а музика ні; можна вибрати настрій |
| 📚 **Твій YouTube Music** | головна, плейлисти, вподобання, бібліотека та історія після входу |
| 📁 **Свої файли** | музика з комп'ютера грає поруч з YouTube Music або замість нього |
| 🔎 **Пошук** | треки, відео та плейлисти, минулі запити під рукою |
| 🚫 **Менше ШІ-треків** | відомі ШІ-виконавці сховані у схожих, пошуку й на головній; будь-кого можна позначити чи повернути самому |
| 🌍 **Три мови** | українська, англійська, російська |
| 🔄 **Оновлюється сама** | один клік, і грає та сама пісня з тієї ж секунди |

## Який вигляд має

<table>
<tr>
<td valign="top" width="50%"><img src="img/uk/glavnaya.webp" alt="Головна"><br><p align="center"><b>Головна</b></p></td>
<td valign="top" width="50%"><img src="img/uk/ochered.webp" alt="Черга"><br><p align="center"><b>Черга</b> виїжджає збоку й нічого не закриває</p></td>
</tr>
<tr>
<td valign="top"><img src="img/uk/albom.webp" alt="Альбом"><br><p align="center"><b>Альбом</b></p></td>
<td valign="top"><img src="img/uk/poisk.webp" alt="Пошук"><br><p align="center"><b>Пошук</b> з карткою виконавця</p></td>
</tr>
<tr>
<td valign="top"><img src="img/uk/volna.webp" alt="Хвиля"><br><p align="center"><b>Zen, «Хвиля»</b>: три форми, обкладинка може крутитися диском</p></td>
<td valign="top"><img src="img/uk/vizualizator.webp" alt="Візуалізатор"><br><p align="center"><b>Zen, візуалізатор</b></p></td>
</tr>
<tr>
<td valign="top"><img src="img/uk/plastinka.webp" alt="Платівка"><br><p align="center"><b>Платівка</b> виїжджає з обкладинки й крутиться</p></td>
<td valign="top"><img src="img/uk/cd.webp" alt="CD"><br><p align="center"><b>CD</b> замість платівки, якщо він тобі ближчий</p></td>
</tr>
</table>

### Під себе

<div align="center"><img src="img/uk/vid.webp" width="820" alt="Налаштування"></div>

Вісім готових тем в один клік або все своє: кольори, фон, шрифти, кути, розмір плиток і слів, світіння, значок. Приклад поруч змінюється одразу.

## Клавіші

| Усюди | | У zen | |
|---|---|---|---|
| <kbd>Пробіл</kbd> | пауза | <kbd>I</kbd> | наступний вигляд |
| <kbd>N</kbd> / <kbd>P</kbd> | наступна / попередня | <kbd>V</kbd> | інший ефект або хвиля |
| <kbd>Z</kbd> | відкрити або закрити zen | <kbd>R</kbd> | диск замість обкладинки |
| <kbd>E</kbd> | черга | <kbd>Tab</kbd> | лише візуалізатор |
| <kbd>/</kbd> | пошук | <kbd>←</kbd> / <kbd>→</kbd> | перемотування на 5 секунд |
| <kbd>?</kbd> | увесь список | <kbd>[</kbd> / <kbd>]</kbd> | зсунути слова раніше / пізніше |

Працюють і в українській розкладці.

## Як встановити

```sh
curl -fsSL https://raw.githubusercontent.com/Menkar003/nota/main/install.sh | bash
```

Для **Fedora, Ubuntu 22.04+, Debian 12+, Arch, openSUSE Tumbleweed** та схожих. Запускай без sudo: пароль він спитає сам, якщо бракує mpv чи ffmpeg. Один раз завантажить близько 350 МБ і складе все у свою теку. Видалити: `nota-ytm --remove`.

Нота — одна програма: YouTube Music, твої файли або все разом. Що потрібно, обираєш будь-коли: «Налаштування» → «Що в ноті». Оновлюється сама.

**NixOS:** спробувати: `nix run github:Menkar003/nota`. Залишити назавжди: додай flake і модуль:

```nix
inputs.nota.url = "github:Menkar003/nota";
# у modules (для home-manager: nota.homeModules.default):
nota.nixosModules.default
{ programs.nota-ytm.enable = true; }
```

Щоб бачити свої плейлисти й вподобання, увійди на music.youtube.com у браузері (найкраще Firefox), а потім натисни в ноті «Увійти в YouTube Music». Пароль нота не питає. Доступ до YouTube Music неофіційний: YouTube цього не схвалює і може обмежити акаунт.

Windows і macOS поки не підтримуються.

nota — вільна програма: © 2026 Menkar003, [GPL-3.0](LICENSE). Користуйся, змінюй, поширюй; поширюєш змінену версію — відкрий і її код.

Тексти беруться з [LRCLIB](https://lrclib.net/), NetEase Cloud Music і YouTube Music: щоб їх знайти, нота надсилає туди виконавця, назву, альбом і довжину пісні, зокрема для твоїх файлів.

Час слів дають [Better Lyrics](https://better-lyrics.boidu.dev/) і LRCMux (`api.lrcmux.dev`): нота надсилає туди виконавця, назву, альбом і довжину пісні.

Для пісень, яких там немає, нота може поставити час слів сама: «Налаштування» → «Час слів» → «Завантажити ШІ» (1,6 ГБ, за бажанням). Він слухає пісню на твоєму процесорі й нікуди її не надсилає. Моделі завантажуються в самих авторів: [MMS](https://github.com/facebookresearch/fairseq/tree/main/examples/mms) (Meta, CC BY-NC 4.0, лише для некомерційного використання) і [Demucs](https://github.com/adefossez/demucs) (MIT).

Якщо пісню вже розібрав ШІ в когось іншого, час слів можна взяти готовим, а свій віддати іншим: «Налаштування» → «Спільний час слів». Обидва вимикачі спочатку вимкнені, і поки вони вимкнені, нота до цього сервера не звертається. Надсилаються час літер, довжина пісні й відбиток тексту; сама пісня, назва, виконавець і текст не надсилаються. Але якщо текст пісні відомий, за відбитком можна зрозуміти, що це за пісня. Своє можна прибрати там само.

Частину ефектів візуалізатора взято з [lostjared/shaders](https://github.com/lostjared/shaders), автор Jared Bruni ([MIT](licenses/lostjared-shaders-MIT.txt)).

---

<p align="center">Неофіційний плеєр, не пов'язаний із YouTube та Google. Обкладинки, назви й тексти пісень належать їхнім правовласникам і показані лише для прикладу.</p>
