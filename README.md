# MediaKiosk 0.1.0 – etapa 1

Samostatný celoobrazovkový multimediální frontend pro Raspberry Pi 5 (a běžný Linux PC). Python 3 + PySide6 / Qt Widgets. moOde zůstává nezměněné: jeho webové rozhraní je pouze jedna z konfigurovatelných aplikací.

## Instalace a první spuštění

Používej účet běžného uživatele s přístupem k ALSA a existující grafickou relací X11 nebo Wayland. Neinstaluj aplikaci jako root. Doporučený systém: Raspberry Pi OS 64bit / Debian Trixie. Na existujícím moOde nejprve ověř verzi (`cat /etc/os-release`) a dostupnost balíčků; na starším systému se návod může lišit. Není nutná reinstalace moOde ani instalace LIVI.

```sh
cd MediaKiosk
./deploy/install.sh
/usr/bin/python3 main.py --windowed
```

Skript pouze instaluje systémové závislosti, nenastavuje autostart, nevypíná stávající lokální prohlížeč ani neupravuje moOde. Balíčky lze nainstalovat i přímo:

```sh
sudo apt install python3 python3-pyside6.qtwidgets python3-pyside6.qtwebenginewidgets alsa-utils qt6-wayland
```

PySide6 QtWebEngineWidgets je v Debianu Trixie dostupný i pro arm64: https://packages.debian.org/trixie/python3-pyside6.qtwebenginewidgets . Instalace na konkrétní verzi moOde / Raspberry Pi OS není laboratorně ověřena.

Pro vývoj na PC lze použít také venv a `pip install -r requirements.txt`, jsou-li pro danou architekturu a Python dostupná kola. Nepoužívej `sudo pip` ani nevypínej Chromium sandbox.

Po prvním ověření lze spustit celoobrazovkově:

```sh
/usr/bin/python3 main.py
```

V moOde se ujisti, že jeho původní lokální prohlížeč již nezabírá displej. Zatím ho ukonči ručně nebo použij jeho vlastní nastavení lokálního UI, pokud je dostupné. Zachovej běžící grafickou relaci. Nespouštěj současně headless compositor LIVI na stejném DRM zařízení. Automatické spuštění kiosku je etapa 3. Z celoobrazovkového okna lze při testu odejít pomocí Alt+F4 (pokud jej správce oken obsluhuje) nebo přes ukončení procesu z SSH.

## Ovládání

```
+-----------------------------------------------+--------+
|                                               | MASTER |
| Obsah: webová aplikace                        |   +    |
| nebo informace o přesunu na TV                | slider |
|                                               |   -    |
|                                               | Mute   |
+-----------------------------------------------+--------+
| moOde | YouTube | Web | ... | Nastavení       | TV --> |
+-----------------------------------------------+--------+
```

- Výchozí velikost je 1024 × 600, pravý sloupec 80 px a dolní řádek 64 px; rozložení se přizpůsobí dostupné ploše.
- Nastavení je vždy dostupné v dolní liště. Přidej předlohu z katalogu nebo vlastní HTTP(S) URL, uprav název, ikonu (text/emoji), pořadí, povolení, zachování relace a povolení TV. Výchozí aplikace jsou moOde, YouTube a Web. Další předlohy nejsou automaticky aktivní.
- `TV →` přesune existující obsahový widget do samostatného celoobrazovkového okna na druhém displeji. `← Zpět` ho vrátí. Nejde o zrcadlení ani novou relaci. Výběr aplikace nemění zvolený výstup. Aplikaci bez povolení TV nelze v externím režimu vybrat, dokud uživatel nepřepne zpět.
- Webový fullscreen nepřepíná fyzický výstup; skryje pouze navigační lištu prohlížeče. Master Volume a aplikační lišta zůstávají na malém displeji.
- Pokud TV zmizí, compositor odmítne umístění nebo uživatel odstraní všechny dostupné aplikace v nastavení, je bezpečný návrat na lokální obrazovku povolenou výjimkou. Změna nastavení, která zakáže externí výstup právě používané aplikaci, také vyvolá návrat.
- Ve verzi 0.1 je na malém displeji při přesunu obsahu informační plocha, nikoli hotový dálkový ovladač. Na TV zatím ovládej obsah fyzickou klávesnicí/myší. Virtuální vstup je etapa 2.

## Nastavení zvuku (důležité)

Před prvním experimentem ztlum externí zesilovač. Zjisti kartu a mixer:

```sh
aplay -l
amixer scontrols
amixer -c 0 scontrols
amixer -c 0 -M sget DAC
```

V Nastavení → Zvuk vyber kartu (číslo nebo ALSA ID, prázdné znamená výchozí), název mixeru a bezpečný limit. Výchozí prvek `DAC` je pouze předpoklad pro HiFiBerry DAC2 HD, ověř ho na skutečném zařízení. Výchozí limit příkazů z kiosku je 60 %, nikoli bezpečná univerzální poslechová úroveň. Nastav podle zesilovače.

Aplikace používá `amixer -M ... sget` a `sset` přes QProcess, bez shellu a bez zápisu do mixeru při startu. Hodnoty se načítají každou sekundu. Pokud mixer neexistuje, ovládání se vypne a ikona ALSA ukáže chybu v tooltipu. Mono/stereo hodnoty jsou čteny, pro zobrazení se používá vyšší kanál a změna hlasitosti nastaví kanály společně. Nativní Mute se používá, pokud má ALSA prvek přepínač; jinak je náhradou nastavení na 0 % a obnovení předchozí hodnoty v rámci běhu kiosku, pokud jiný proces hlasitost nezměnil. Minimum nemusí u každého DAC znamenat ticho.

**Omezení:** moOde může při změně rendereru přepsat stejný hardwarový mixer, a tím překročit i limit kiosku. Kiosk takovou změnu pouze zobrazí a upozorní na ni, neprosazuje limit automaticky. Nelze tvrdit, že jde o nezávislý koncový stupeň nebo že je regulace funkční pro všechny zdroje, dokud to neověříš s MPD, Bluetooth a Spotify Connect. Pokud jsou jednotlivé zdroje směrovány na jiná zařízení, ovladač je neovlivní. Zvuk Qt WebEngine navíc závisí na zvukovém backendu systému a na dostupnosti zařízení při přehrávání z moOde. Případná nezávislá hardwarová regulace zesilovače / samostatný mixer je další etapa.

## Dva displeje

Nastavení → Displeje: vyber malý dotykový displej a TV podle jména výstupu. Volba ovládacího displeje se použije při příštím spuštění; externí výstup při příštím ručním přesunu. Automatický výběr používá primární a jiný dostupný výstup. Při jediném výstupu je TV tlačítko neaktivní.

```sh
# Wayland (pokud compositor poskytuje wlr-output-management)
wlr-randr
# X11
xrandr --query
```

Oba výstupy musí být povolené v režimu rozšířené plochy. Na Waylandu je umístění top-level oken v kompetenci compositoru; `QWindow.setScreen()` je požadavek, nikoliv garance. Kiosk zkouší umístění a při detekci stejného monitoru vrátí obsah zpět. Problém lze řešit pravidly compositoru pro okna `MediaKiosk` a `MediaKiosk – TV`, nebo testem v X11 (`QT_QPA_PLATFORM=xcb /usr/bin/python3 main.py` z existující X11 relace). Plynulost reparentingu webového widgetu ani chování při odpojení HDMI není ověřeno na RPi.

## Webové služby a relace

Každá aktivovaná aplikace má vlastní `QWebEngineView` s vlastním stavem stránky; sdílí perzistentní profil pro přihlášení. `keepAlive` zachovává instanci při přepnutí, včetně možného přehrávání na pozadí. Při vypnutí volby se instance po opuštění odstraní. Změna URL nebo odstranění aplikace instanci zruší. Nejde o oddělené bezpečnostní profily pro každou službu. Některé popupy, SSO a multimediální kodeky mohou být omezené; uživatelsky vyvolané HTTP(S) popupy se otevřou v témže widgetu. Widevine/DRM (HBO Max, Spotify Web apod.) není garantováno. Externí Chromium a nativní aplikace budou řešeny ve druhé etapě; katalog nyní nabízí jen skutečně implementovaný typ `web`.

## Konfigurace a data

- Katalog: `config/application_catalog.json` (předlohy, ne uživatelské nastavení).
- Výchozí konfigurace: `config/defaults.json`.
- Uživatel: `$XDG_CONFIG_HOME/mediakiosk/config.json` nebo `~/.config/mediakiosk/config.json` (vytvoří se uložením Nastavení). Volitelně `--config /cesta/config.json`.
- Webová data: `$XDG_DATA_HOME/mediakiosk/browser` nebo `~/.local/share/mediakiosk/browser`.
- Pro reset konfigurace ukonči aplikaci a přejmenuj uživatelský config. Webové přihlášení zůstane, pokud neodstraníš browser data.

## Testování

```sh
python3 -m unittest discover -s tests -v
python3 -m compileall -q main.py mediakiosk tests
```

Výsledek při přípravě balíčku: 9/9 jednotkových testů konfigurace a čisté ALSA logiky prošlo, všechny Python soubory prošly kontrolou syntaxe a instalační skript `sh -n`. PySide6 a `amixer` nebyly v testovacím prostředí dostupné, proto nebylo spuštěno GUI ani skutečný mixer. Nejde o ověřenou instalaci na Raspberry Pi; viz akceptační checklist v TODO.md.

## Struktura

`main.py` – vstupní bod; `mediakiosk/window.py` – UI a správa výstupů; `browser.py` – webové aplikace a profil; `audio.py` + `alsa.py` – audio controller; `settings.py` – nastavení; `config.py` – načítání/validace/atomický zápis konfigurace. Další etapy a otevřené body: [TODO.md](TODO.md).
