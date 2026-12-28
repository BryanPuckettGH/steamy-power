<img src="docs/images/logo.svg" width="96" align="right" alt="">

# Steamy Power

**Fan and power for handhelds on SteamOS, in plain words.** A [Decky Loader](https://decky.xyz/) plugin, made on the original Lenovo Legion Go. Until December 2026 it was called Steamy Legion.

Pick the kind of game you play, and the power, the fan and the light follow. If your Legion Go roars for no reason, one button finds out why. It only says "fixed" when the measured fan speed agrees.

[**Install**](#install) · [**Which handhelds**](#which-handhelds) · [**What it does**](#what-it-does) · [**Fan too loud?**](#fan-too-loud) · [**Get help**](#get-help)

![Steamy Power on a Legion Go, a ROG Ally X and a Steam Deck](docs/images/panel.png)

*The pictures come from pretend handhelds on a computer, not from real ones.*

<a href="https://www.buymeacoffee.com/builtbyaveteran"><img src="docs/images/coffee-button.png" width="217" height="50" alt="Buy me a coffee"></a>

## Which handhelds

The app finds out which handheld it is on and shows only what works there. The first time you open it, it tells you which one it found. If that is ever wrong, for example after a change to the BIOS, pick the right one from a list under Advanced, "Your handheld".

| Handheld | Power | Fan | Tried for real |
|---|---|---|---|
| **Legion Go** | One press, or your own watts | Full control, checked against the measured speed | **Yes** |
| Legion Go 2, Legion Go S | One press, or your own watts | Lenovo's own, or yours after a [fan test](#the-fan-test) | Not yet |
| ROG Ally, Ally X, Xbox Ally, Xbox Ally X | One press, or your own watts (not on the X20) | ASUS's own, or cooler | Not yet |
| Steam Deck LCD and OLED | One press, or your own watts | Valve's own, or cooler after a [fan test](#the-fan-test) | Not yet |
| MSI Claw | One press, MSI's three modes | MSI's own, or cooler | Not yet |
| Zotac Zone | One press, or your own watts | Zotac's own | Not yet |
| GPD, AYANEO, ONEXPLAYER, AOKZOE, AYN | Temperatures, battery, graphics and processor only | Not changed | Not yet |

It is made for SteamOS. Bazzite should work too, but that was only tried on pretend handhelds.

**"Not yet" means exactly that:** it is built from the Linux drivers and from what owners measured, and tested on pretend versions of those handhelds. The app says so too. On a handheld it does not know, it changes nothing.

Do you own one of these? [Two minutes of your time](https://github.com/BryanPuckettGH/steamy-power/issues/new?template=handheld.yml) turn a "Not yet" into a "Yes". The watts for each model are in [docs/HANDHELDS.md](docs/HANDHELDS.md).

## Install

You need [Decky Loader](https://decky.xyz/). If another app sets your fan or power, such as SimpleDeckyTDP, PowerControl or Legion of Fans, turn it off in Decky first and restart the handheld once: what it set stays until then. LegionGoRemapper can stay.

**With one command** (Desktop Mode, Konsole)

```bash
curl -fL https://raw.githubusercontent.com/BryanPuckettGH/steamy-power/main/install.sh | bash
```

**From the zip**, with nothing to type

1. On the handheld, download [SteamyPower.zip](https://github.com/BryanPuckettGH/steamy-power/releases/latest/download/SteamyPower.zip). Do not unzip it.
2. In Game Mode open Decky, go to its settings, General, and turn on Developer mode.
3. In the new Developer tab choose **Install Plugin from ZIP File** and pick the file.

Everything is off at first, and nothing on the device has changed yet. Only the [warning for an almost empty battery](#a-warning-you-cannot-miss) is on.

**Updates** come from inside the app. When you open the app and there is a new version, a window shows what changed: update now, wait until tomorrow, or skip that version. Nothing is installed without a press, and your settings are kept.

**You have Steamy Legion?** Update it in the app as always. It is the same app with a new name, and all your settings, backups and the PIN stay. Decky's own list says Steamy Legion until you restart the handheld.

## What it does

### One question: how do you want to control it?

- **Together:** pick Indie games, Mid-size games, AAA games or Full power. That one choice sets everything.
- **Separately:** pick the fan and the power on their own, for example a quiet fan at 15 W, or your own watts.
- **Off:** the app leaves the fan and the power alone, and puts back what was there before.

Picked while a game runs, a choice is remembered for that game.

On the original Legion Go it looks like this. Other handhelds have [their own numbers](docs/HANDHELDS.md).

| Together | Fan | Lenovo mode | Light |
|---|---|---|---|
| Indie games | Quiet | Quiet, about 8 W | Blue |
| Mid-size games | Balanced | Balanced, about 15 W | White |
| AAA games | Loud | Performance, about 20 W | Red |
| Full power | Loud | Custom, 30 W with short bursts up to 41 W | Purple |

### Other settings on battery and plugged in

Low watts on the go, full power at the desk. The app switches by itself when you plug in, or at a battery level you choose, or never.

### A warning you cannot miss

Steam's own message for a low battery is small and gone after a moment. At 5% this app puts a big one in the middle of the screen: save your game and find a charger. It turns green when the charger is in, and stays until someone presses the button.

- **Your game is paused** while the warning is there, and goes on afterwards. An online game may lose its connection, so you can turn the pause off.
- **The lights join in.** With [Glowy Lights](https://github.com/BryanPuckettGH/glowy-lights) the controller lights flash red. On the original Legion Go the power button turns red too, which it can only do while a game is paused or none is running.
- **Change it** under Battery and alerts: another percentage, no pause, or no warning at all. **Show me the warning** lets you see it right away.

Pausing has not been tried on a real handheld yet.

### Help me save my game

**Help me save my game** is there for an almost empty battery: everything goes to low, with a message on screen. If you like, it also dims the screen and turns off Wi-Fi and Bluetooth. All of it goes back when the charger is in.

<img src="docs/images/switch.png" width="560" alt="The window that decides when settings change">

### Your own fan speeds

Drag the fan speed for each temperature, or change it with the controller. From 90°C on it stays at 100%.

<img src="docs/images/curve.png" width="560" alt="The window for your own fan speeds">

### A fan profile made for your own handheld

On the original Legion Go, press **Make my own fan profile**. A test of about 5 minutes, 8 at most, finds out how much fan **your own device needs in your own environment**:

1. Hold it exactly how you normally play, and press Start. If your hands or a case usually cover the vents, keep them covered.
2. It checks that nothing else is using much power. Then it begins with no load, then adds a light, a medium and a heavy one. It starts with the slowest fan, which only gets faster when it gets too warm.
3. You see the temperature and fan speed for each load. Press **Use it**, and all choices use that fan.

Full power is more than the test can measure, so there the fan gets faster to be safe. The test stops if it gets too hot, a game starts, or the charger goes in or out, and your settings come back. If the loads come out too much alike, there is no profile. The first run on a real Legion Go (3.7.0) gave a wrong one, so 3.8.0 measures differently. That way has only been tried on a pretend Legion Go so far.

### The fan test

New, and still being tried out. On a Steam Deck, a Legion Go 2 or a Legion Go S nobody can promise that the fan listens to an app. So the app finds out, when you press **Test the fan**:

1. It asks the fan for two different speeds and measures both. If one way does not work, it tries the next.
2. It undoes each way again and checks that too. Afterwards everything is as it was.
3. If the fan followed, you can pick its speed from then on, and the app remembers which way works on your handheld. If not, it says why, and you can send us the report. Nothing is sent by itself.

It takes 1 or 2 minutes. No test, no change: until it has passed, the fan stays with the maker. What each way does is in [docs/HANDHELDS.md](docs/HANDHELDS.md#the-fan-test).

### The full diagnostic

The person behind this app only owns a Legion Go, so the settings for every other handheld are based on what others wrote about it. After the update to 3.9.999, Steamy asks once whether you want to help: **Help**, then **Run the full diagnostic**. Answer three questions, put the handheld down, and leave it alone for about 20 to 35 minutes. It measures how warm your handheld gets, what its fan does and how much power it uses, and sends the result. What is sent, and to whom, is under [Privacy](#privacy). You can stop it at any time, and your settings come back.

### And also

- **Temperatures, fan speed and watts** in one look, with a history for this session.
- **Graphics and processor**, for those who want them, under Advanced.
- **Battery:** how long it still lasts with what you picked, and a charge limit that you can lift for one full charge.
- **Charging:** how many watts go into the battery, what your charger offers, and a plain answer when the battery goes down although it is plugged in. The watts at the battery are measured. The charger's are what it promised when you plugged it in, because nothing in a Legion Go tells what flows through the cable.
- **A charger that is too weak:** a window says how fast it charges and offers fewer watts, so that you can play and charge at once. Your own choice comes back when you unplug. You can turn it off.
- **Streaming from your PC:** when a stream starts, a window offers Indie games, because your PC does the hard work. Your own choice comes back when the stream ends. Works with Steam Remote Play, the Steam Link app and Moonlight, has not been tried on a real handheld yet, and can be turned off.
- **Battery health:** how much a full battery still holds compared with a new one, and its charge cycles. The battery counts both itself, the app only reads them. Not every handheld reports everything.
- **Battery test:** measures what the battery really gives. A checklist turns green when the charger is in, the battery is at 100% and no game is running. You press Start, unplug it, and it runs down to about 5% over a few hours with the same power, fan and brightness all the time. Then you see what it holds now, what it held when new and what is lost (percent, Wh and mAh), and how long a new one would have lasted. It is an estimate: the test stops before empty, and the watts come from the battery's own sensor. It saves every 10 seconds, so a sudden power cut loses a few seconds at most. At the end it counts down two minutes and turns the handheld off, unless someone is there to stop it. All settings come back afterwards, also after a crash.
- **Is the fan dirty?** Original Legion Go only. With the fan at one speed the processor works a little, then a lot, for 5 to 12 minutes. How many degrees each extra watt adds shows how well the heat gets out, whatever the room is like. You see where yours is between clean and dusty, with a short cleaning guide. The limits come from three published tests and one owner's before and after, so it is a good guess. Your own test right after cleaning is the better thing to compare with.
- **Heat:** a warning when it gets hot, and lower watts when it stays hot.
- **Six languages:** English, Spanish, German, French, Portuguese and Chinese. The app follows the language of Steam. A computer translated them, so [corrections are welcome](https://github.com/BryanPuckettGH/steamy-power/issues/new/choose).
- **Kid Mode:** a four digit PIN in front of every setting. It cannot stop someone from removing the app or using Desktop Mode. Forgot the PIN? Uninstall the app in Decky's settings and install it again.
- **Save and restore settings** as named files on the desktop, an SD card or a USB drive.
- **Made to go together:** [Glowy Lights](https://github.com/BryanPuckettGH/glowy-lights) for stick lights and startup movies, and [Remappy Buttons](https://github.com/BryanPuckettGH/remappy-buttons) for back buttons, vibration and the touchpad. The apps can install and open each other, and one PIN covers all of them.

## Privacy

- **Two things are sent by themselves, once per installation and once after each update:** the model of your handheld and the version of the app, for example "Legion Go, 3.7.0". That shows which handhelds to work on first. The app fetches a tiny file from GitHub that is named after them, and GitHub counts how often. No name, no account and no serial number is sent. The code is in [counter.py](py_modules/steamy/counter.py).
- **The full diagnostic** is only sent if you start it. It runs all tests once (about 20 to 35 minutes) and then sends the result by itself, which the window says before you press Start: fan, heat, power and battery for each second, the busiest programs, your answers about the room and the fan, and technical details such as model, BIOS and Steamy's settings. No name, no account, no games and no serial number. It goes to a private mailbox on Cloudflare that only Bryan can read. The code is in [results.py](py_modules/steamy/results.py).
- **Reports** hold no names, games or serial numbers, and are only sent when you do it.

## Fan too loud?

An original Legion Go can roar all the time, whatever you set. On the first one this app was tried on, Lenovo's full speed setting was stuck on. The app found it, turned it off, and the fan went from 7,400 to about 1,500 RPM. By ear, it stayed calm after two full power offs and a sleep. The whole story with all numbers is in [docs/DIAGNOSIS.md](docs/DIAGNOSIS.md).

To check yours: close any game, open **Help** and press **Find out why the fan is loud** while it is loud. It takes about 4 minutes, gets loud, and changes the power light for a while. Then it tells you what it found:

| It says | It means |
|---|---|
| The fan is quiet and does what it is told | Software control works. Run it again when the noise is back |
| Steamy Power can slow it down | Pick one of the choices at the top |
| Lenovo's full speed setting was stuck on | Found and turned off |
| Lenovo's full speed setting turns itself back on | The firmware or another tool sets it again |
| The fan chip thinks it is hot | One of the chip's own sensors is the likely problem. No plugin can safely correct that |
| The fan calms down in another power mode | The noise depends on the mode |
| Nothing changes this fan | The chip is not taking orders. If the fan is quiet in the BIOS, the fan itself is fine |
| It reacts, but not to its speed table | This way of steering does not work on this unit or BIOS |

This check is for the original Legion Go (83E1) only. A small recorder also runs all the time and only reads: it writes down when the fan starts and stops roaring, after every wake-up too, and who changed the power mode.

## Get help

- **Something is wrong, or you have a handheld with "Not yet":** open **Help** in the app and save a report. It lands on your desktop as a text file, with no serial number, no names and no games in it. Then [open an issue](https://github.com/BryanPuckettGH/steamy-power/issues/new/choose). The app also shows a code you can scan with a phone.
- **The Decky button is gone:** Steam changed in December 2026, and the new one needs Decky 4.0.0 or newer. Update Steam, then [install Decky again](https://decky.xyz/) over the old one.
- **Something feels off:** pick **Off**. Everything goes back to how it was.

## Safety

- It needs to run as root, like every app that sets watts or fans on Linux.
- On the original Legion Go it writes to the fan chip itself, through a route Lenovo does not document. On a Legion Go 2 or Legion Go S it does that only after you start the fan test. Everywhere else it only uses switches that Linux or SteamOS offer.
- It changes no file of SteamOS. What it needs to steer a fan after the test is kept in memory and is gone after a restart.
- 100% fan from 90°C, or whenever the temperature cannot be read, while it controls the fan.
- The hot steps never go below the maker's own minimums. Any unexpected error hands the fan back.
- It checks the real fan speed after every request. If the fan ignores it three times, the maker's own control gets the fan back and you are told what to do next.
- Turning it off, disabling it or uninstalling it puts back what was there before. A crash is cleaned up at the next start.
- It asks GitHub for the newest version number when you open it, at most every 6 hours. That question holds nothing about you or the device. The model is counted [once](#privacy).

Use it at your own risk. It is not made by or connected with Lenovo, ASUS, Valve, MSI or any other maker.

## Develop

```bash
pnpm install
pnpm test          # needs python3 and pytest
pnpm run typecheck
pnpm run package   # the two zips in download/
```

`download/SteamyPower.zip` is built by hand with the last command and committed, and so is `download/SteamyLegion.zip`: the same app under its old name, because copies installed under it accept nothing else (`rename.py` says why). Raise the version in `package.json` with each new one, and say what changed in `changes.json`, in plain words: once it is on `main`, every installed copy offers it as an update. GitHub runs the tests on every push, and one of them fails if the zips were not rebuilt. When they pass, GitHub also puts the zip out as a release. The install command and the download link take that one, because GitHub counts its downloads; the app itself only counts its model once and each version once (`counter.py`), with files in releases of their own, `handheld-count` and `version-count-3.7` and so on. Never delete those releases or replace their files: the count would start from 0 again.

Test versions have a version like `3.9.0-alpha.1` and lie on the branch `alpha`, built the same way. Only a copy with developer mode on can get one: press the version under **About this app** five times. **Back to the normal version** there works from any test version, and brings back the settings from before it. A test version must never be on `main`.

| File | Holds |
|---|---|
| `main.py` | What the panel can ask for, and the loop that keeps an eye on things |
| `py_modules/steamy/devices.py` | Which handheld is this? Found by itself, or picked by hand |
| `py_modules/steamy/handhelds.py` | What each handheld can do, and its watts |
| `py_modules/steamy/charging.py` | What the battery and the charger say: charging speed, the charger's watts, health |
| `py_modules/steamy/batterytest.py` | The battery test: a steady load, what comes out of the battery, the result |
| `py_modules/steamy/fantune.py` | The fan profile made for one handheld: the test, and how its fan speeds are worked out |
| `py_modules/steamy/coolingtest.py` | The test for a dusty fan: what it measures, and where its limits come from |
| `py_modules/steamy/power.py` | Watts, power modes, graphics, processor, charge limit, putting everything back |
| `py_modules/steamy/fan.py` | The Legion Go's fan: control, speed check, recovery |
| `py_modules/steamy/curvefan.py` | Fans that Linux can steer: ROG Ally, MSI Claw |
| `py_modules/steamy/fantest.py` | The fan test, and which ways it tries on which handheld |
| `py_modules/steamy/deckfan.py`, `tablefan.py`, `portfan.py` | Those ways: Steam Deck, Lenovo's own speed table, the fan chip of newer Legions |
| `py_modules/steamy/diagnose.py` | Why is the fan loud? |
| `py_modules/steamy/rename.py`, `src/rename.ts` | How an installed copy gets the new name, with all its settings |
| `py_modules/steamy/hw.py` | The only code that touches the Legion Go's fan chip |
| `src/strings/` | Every visible word, one file per language. `src/say.ts` decides which of them to say |
| `tests/fakes.py`, `tests/fans.py`, `tests/handheld_sim.py` | The pretend Legion Go, pretend fans, and 23 other pretend handhelds |

To add a handheld, start in `handhelds.py`. Every model there is tried by `tests/test_handhelds.py` on its own. To add a language, copy `src/strings/en.ts`, translate it and name it in `src/strings/index.ts`. `pnpm run typecheck` tells you what is missing.

## Say thanks

The app is free. If it helped you, you can buy me a coffee: press the button, or scan the code with a phone.

<a href="https://www.buymeacoffee.com/builtbyaveteran"><img src="docs/images/coffee-button.png" width="217" height="50" alt="Buy me a coffee"></a>

<a href="https://www.buymeacoffee.com/builtbyaveteran"><img src="docs/images/coffee-qr.png" width="200" alt="QR code for buymeacoffee.com/builtbyaveteran"></a>

## Credits

Built on code from [Legion of Fans](https://github.com/marcodifatta/legion-of-fans) by marcodifatta, which itself follows [SimpleDeckyTDP](https://github.com/aarron-lee/SimpleDeckyTDP) by Aarron Lee for power handling. The way to the fan chip of the Legion Go 2 is from [Legion Go 2 Companion](https://github.com/Rayekkk/LegionGo2Companion) by Rayek, who measured it on a real one. All three are BSD-3-Clause and their notices are in [LICENSE](LICENSE).

What other handhelds can do was learned from the Linux drivers, from Valve's steamos-manager ([public copy](https://github.com/evlaV/steamos-manager)), and from people who tried it on their own: [Legion Go S Control](https://github.com/alexjm19/legion-go-s-control) by alexjm19, [Decky Ally Companion](https://github.com/bassobr/Decky-Ally-Companion) by bassobr, [Ally Fix](https://github.com/lonsdaleite/Ally-Fix) by lonsdaleite, [Handheld Daemon](https://github.com/hhd-dev/hhd), [Legate](https://github.com/Maikuh/legate), [Panel de Control](https://github.com/Hooandee/panel-de-control) and [LeGo Decky Toolbox](https://github.com/kazzzzzzzzzzuya/LeGo-decky-toolbox). No code was copied from these. None of these projects endorse this one.
