# MediaKiosk 0.3.2 – nasazení a provoz (akceptace otevřena)

Samostatný celoobrazovkový multimediální frontend pro Raspberry Pi 5 (a běžný Linux PC). Python 3 + PySide6 / Qt Widgets. moOde zůstává nezměněné: jeho webové rozhraní je pouze jedna z konfigurovatelných aplikací.

**moOde bez desktopu:** MediaKiosk nahrazuje Chromium jako klienta stávajícího xinit. Pro potvrzené `localdisplay.service`, účet `tonda` a `-- -nocursor` použij [postup náhrady prohlížeče](OPERATIONS.md#moode-bez-desktopu-náhrada-místního-prohlížeče); XDG autostart je pouze alternativa pro PC s desktopem.

Podrobnosti třetí etapy: **[Instalace balíčku, autostart, logy, HDMI-CEC, hotplug a enkodér](OPERATIONS.md)**. CEC a enkodér jsou standardně vypnuté; ovládání Panasonic Viera uživatel ověřil, probouzení zatím nefunguje.

## Správa přes AppSteward

MediaKiosk používá nativní životní cyklus AppStewardu: oddělené verze kódu,
konfiguraci, browser profil a logy. Jednotný vstup z checkoutu:

```sh
./mediakiosk.sh appsteward help
./mediakiosk.sh run --windowed
./mediakiosk.sh demo
./mediakiosk.sh appsteward try-stop
```

Pracovní režim `try-*` má vlastní data v `.appsteward/try`. Pro spravovanou
instalaci použij samostatnou instanci, například
`~/.local/share/appsteward/mediakiosk`, a `install --direct .`. Pokud běží
původní kiosk, nejprve jej ukonči. Aktivační hook odmítne kopírovat živý
browser profil. Jednorázově zkopíruje konfiguraci, přihlášení a logy a převezme
stabilní `~/.local/bin/mediakiosk`. Původní instalaci a původní data ponechá
pro návrat. Další aktualizace používají data instance a znovu je neimportují.

Uložené cíle a jejich stav:

```sh
./mediakiosk.sh appsteward targets
./mediakiosk.sh appsteward --target moode status
./mediakiosk.sh appsteward --target moode app-status
```

Závislosti, DRM, uinput, napájení a splash jsou samostatné systémové akce;
AppSteward rollback kódu je nevrací. Nativní aktivace sama nepřepisuje
systémové služby ani moOde xinit profil. Pokud profil již používá stabilní
launcher, po migraci stačí restart zobrazovací služby.
Podrobný postup a návrat popisuje [nativní převod](OPERATIONS.md#nativní-převod-na-appsteward).
Původní instalační postup níže zůstává pro kompatibilitu.

## Instalace a první spuštění

Používej účet běžného uživatele s přístupem k ALSA a existující grafickou relací X11 nebo Wayland. Neinstaluj aplikaci jako root. Doporučený systém: Raspberry Pi OS 64bit / Debian Trixie. Na existujícím moOde nejprve ověř verzi (`cat /etc/os-release`) a dostupnost balíčků; na starším systému se návod může lišit. Není nutná reinstalace moOde ani instalace LIVI.

```sh
cd MediaKiosk
./deploy/install.sh
~/.local/bin/mediakiosk --windowed
```

Instalátor nainstaluje závislosti a aplikaci do `~/.local`, při aktualizaci zachová konfiguraci a přihlášení. Běžící kiosk nejprve ukonči (`~/.local/bin/mediakiosk --stop`). Volitelný `--prefix /absolutní/cesta` mění umístění aplikace, `--skip-deps` přeskočí instalaci balíčků. `--autostart` zapne start při přihlášení do desktopu; pro moOde bez desktopu dál použij postup v OPERATIONS.md.

Síťová instalace ze stejného checkoutu přes SSH (na cíli musí existovat běžný účet, Python 3, tar a sudo):

```sh
./deploy/install.sh --remote tonda@raspberrypi.local
# Desktop PC, vlastní SSH port a autostart:
./deploy/install.sh --remote uzivatel@pc --port 2222 --autostart
```

Volitelná instalace systémového Widevine CDM pro DRM:

```sh
./deploy/install.sh --with-drm
./deploy/install.sh --remote tonda@raspberrypi.local --with-drm
```

Po restartu kiosku otevři v horní liště webového prohlížeče **DRM**. Podrobnosti a požadavky cílového systému: [DRM / Widevine](OPERATIONS.md#drm--widevine-pro-vestavěný-prohlížeč).

Volba `--reboot` po úspěšné instalaci a případném nastavení autostartu naplánuje restart cílového počítače za jednu minutu:

```sh
./deploy/install.sh --with-drm --reboot
./deploy/install.sh --remote tonda@raspberrypi.local --with-drm --reboot
```

Restart vyžaduje sudo; přes SSH se autorizuje v samostatném terminálu po dokončení přenosu. Při chybě instalace se neplánuje. Naplánovaný restart lze na cíli zrušit pomocí `sudo shutdown -c`. Spuštění kiosku po restartu vyžaduje nastavený moOde profil nebo desktopový autostart.

SSH používá běžné ověřování a kontrolu klíče serveru. Závislosti se instalují přes terminál se sudo, zdroje se přenesou do dočasného adresáře a po instalaci odstraní. Aplikace se automaticky nespouští; výstup a zvuk ověř na cíli. Instalátor neupravuje moOde ani jeho služby.

Balíčky lze nainstalovat i přímo:

```sh
sudo apt install python3 python3-pyside6.qtwidgets python3-pyside6.qtwebenginewidgets alsa-utils qt6-wayland python3-evdev xdotool wmctrl v4l-utils
```

PySide6 QtWebEngineWidgets je v Debianu Trixie dostupný i pro arm64: https://packages.debian.org/trixie/python3-pyside6.qtwebenginewidgets . Instalace na konkrétní verzi moOde / Raspberry Pi OS není laboratorně ověřena.

Pro vývoj na PC lze použít také venv a `pip install -r requirements.txt`, jsou-li pro danou architekturu a Python dostupná kola. Nepoužívej `sudo pip` ani nevypínej Chromium sandbox.

Po prvním ověření lze spustit celoobrazovkově:

```sh
/usr/bin/python3 main.py
```

Na moOde nezabíjej původní Chromium samostatně: jeho ukončení může zavřít i X server. Použij připravený xinit profil, který spustí MediaKiosk a po jeho ukončení vrátí původní prohlížeč. Nespouštěj současně headless compositor LIVI na stejném DRM zařízení. Postup uživatelské instalace, autostartu a bezpečného návratu popisuje [OPERATIONS.md](OPERATIONS.md). Z celoobrazovkového okna lze při testu odejít pomocí Alt+F4 (pokud jej správce oken obsluhuje) nebo přes ukončení procesu z SSH.

## Úvodní obrazovka a prázdná TV

Při spuštění kiosku se během načítání zobrazí úvodní obrazovka MediaKiosk. Stejný motiv vyplní připojenou TV, když na ní není obsah kiosku; text je „Připraveno k přehrávání“. Po ručním přesunu aplikace na TV pozadí ustoupí obsahu, po návratu se obnoví. Neposílá CEC povely a nemění vstup TV. Při jediném displeji se na místní ovládání nepokládá.

Stejný motiv lze zapnout i jako **systémový Plymouth splash před X11** na Raspberry Pi:

```sh
./deploy/install.sh --boot-splash --reboot
# nebo vzdáleně:
./deploy/install.sh --remote tonda@raspberrypi.local --boot-splash --reboot
```

Vyžaduje existující odpovídající initramfs obrazy. Na standardním 64bit moOde umí nově doplnit chybějící `auto_initramfs=1` až po jejich kontrole. Instalátor ověří předpoklady, zálohuje config.txt, boot parametry a Plymouth nastavení a zkontroluje přenos tématu do firmware initramfs. Neznámé zapojení bootu nepřepisuje. Při dalších aktualizacích už zapnutý splash automaticky obnovuje i bez opakování `--boot-splash`; původní záloha zůstává zachována. Motiv se vejde na menší z připojených boot displejů. Obnova a podrobnosti: [systémový splash](OPERATIONS.md#systémový-boot-splash-plymouth). Úplně první obraz firmware/bootloaderu před načtením Linuxu tato volba nenahrazuje.

Tlačítko **⏻** v dolní liště otevře nabídku restartu a vypnutí zařízení. Pro moOde bez desktopové autorizace doplň při instalaci `--power-controls`, například:

```sh
./deploy/install.sh --remote tonda@raspberrypi.local --boot-splash --power-controls --reboot
```

Pravidlo pro restart/vypnutí se omezí na instalující účet. Restart i vypnutí v GUI vyžadují potvrzení. [Podrobnosti a diagnostika splashe](OPERATIONS.md#napájení-z-lišty).

## Ovládání

```
+-----------------------------------------------+--------+
|                                               | MASTER |
| Obsah: webová aplikace                        |   +    |
| nebo dálkový ovladač pro TV                | slider |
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
- Při přesunu na TV se na malém displeji zobrazí záložky Multimédia / Klávesnice / Touchpad. Přípravu virtuálního vstupu a omezení viz níže.
- U externích aplikací je na TV touchpad vypnutý včetně klikání, přetahování a scrollu. Klávesnice a multimediální ovládání zůstávají dostupné. Při přepnutí na vestavěný webový přehrávač se touchpad opět zpřístupní.

Pokud běžící X v moOde používá argument `-nocursor`, lze jej odstranit ze spravovaného X profilu:

```sh
./deploy/install.sh --remote tonda@192.168.100.102 --show-cursor --reboot
```

Odstraní pouze `-nocursor` ze spravovaného drop-inu a zachová zálohu. Reboot je nutný pro nové spuštění X. Touchpad si pamatuje polohu ukazatele na TV mezi dotyky na malém displeji. Tento krok řeší pouze globální zákaz kurzoru v X; na cílovém zařízení zatím viditelnost kurzoru nepotvrdil. Další diagnostika je v [TODO](TODO.md).

## Dálkový ovladač TV

V dolní liště otevři **Ovladač TV**. Nabízí probuzení s ověřením stavu, uspání, HDMI kiosku, volbu HDMI 1–4 nebo vlastní CEC adresy, nabídku vstupů, šipky, OK, menu a hlasitost TV. Funguje i bez `/dev/uinput`. Vyber adaptér patřící TV v Nastavení → TV / CEC. Přímé přepínání vstupů závisí na podpoře TV; viz [podrobný postup](OPERATIONS.md#samostatný-ovladač-tv).

**Ovladač TV → kiosek přes CEC:** v Nastavení → TV / CEC vyber správný adaptér,
zaškrtni **Ovládat kiosek ovladačem TV přes CEC** a ulož. Potom na TV vyber
HDMI vstup Pi / zařízení MediaKiosk. Příjem připraví Playback adaptér bez
zapínání či přepínání TV. Šipky/OK, Zpět/nabídka, přehrávání, kanály a MASTER
používají ovládání kiosku; dostupná tlačítka závisejí na TV. Stav příjmu je
v nastavení a logu. [Mapování, diagnostika a omezení](OPERATIONS.md#příjem-tlačítek-tv-přes-hdmi-cec).


Uživatel 2. 12. 2026 potvrdil funkční zvuk, HBO a ovládání/uspání TV. Nové probouzení a přepínání vstupů čekají na ověření na zařízení.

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

### Směrování webového zvuku

Nastavení ALSA karty se nyní předává také webovému přehrávači, nikoli pouze mixeru. Při dostupném PulseAudio / PipeWire se hledá právě jeden sink se stejnou ALSA kartou. Pokud má karta více profilů či HDMI výstupů, vyplň konkrétní **PulseAudio / PipeWire sink** podle `pactl list short sinks`. Bez zvukového serveru dostane ALSA backend Chromium `plughw:KARTA,0`; jiné PCM (například sdílený dmix) vyplň do **ALSA PCM výstup** podle `aplay -L`. Prázdná karta i sink ponechají výstup grafické relace.

Po uložení výstupu restartuj kiosk. Nejednoznačný nebo chybějící sink při startu vypne webový zvuk a zobrazí důvod; nastavení lze opravit v GUI. Nastavení nemění systémový výchozí výstup ani směrování MPD/moOde. PCM volba se týká ALSA backendu; při aktivním PulseAudio rozhoduje sink. Přístup k DAC obsazenému MPD a sdílení zařízení vyžadují ověření na cíli.

Použité mechanismy: [PulseAudio PULSE_SINK](https://www.freedesktop.org/projects/pulseaudio/FAQ/) a [Chromium ALSA output device](https://chromium.googlesource.com/chromium/src/+/HEAD/media/base/media_switches.cc).

## Dva displeje

Vestavěná aplikace **Logo** zobrazuje pouze logo bez textu. Je dostupná pro oba
displeje; na Touch displeji ji lze vybrat i během přehrávání jiné aplikace na TV.
Při přesunu aplikace na TV kiosk průběžně vrací focus na velkou obrazovku,
včetně situace, kdy na Touch displeji běží Logo nebo Smart Home. Otevřené
nabídky a dialogy mají přednost; po jejich zavření se focus vrátí na TV.
Bez TV zůstává běžné ovládání lokální aplikace.

Nastavení → Displeje: vyber malý dotykový displej a TV podle jména výstupu. Při zrcadlení na Pi vyber profil **RPi Touch Display 2 + HDMI vedle sebe** a restartuj kiosek/grafickou relaci; vlastní start nastaví rozšířenou plochu ještě před inicializací Qt. Profil lze také uložit a použít přes akci `system-setup -- --display-layout` vybrané instance. Nativní DSI režim se ověřuje z `xrandr`; na současném Pi je to 1200×1920, po rotaci `left` plocha 1920×1200. Volba ovládacího displeje se použije při příštím spuštění; externí výstup při příštím ručním přesunu. Automatický výběr používá primární a jiný dostupný výstup. Při jediném výstupu je TV tlačítko neaktivní.

**Samostatné uspávání DSI a PWR na Pi 5:** po aktualizaci instance spusť
`./mediakiosk.sh appsteward --target moode action system-setup -- --display-power`
a obnov grafickou relaci nebo restartuj Pi kvůli nové skupině. Malý displej pak
zhasne po 5 minutách nečinnosti, TV při přenosu obsahu zůstane vzhůru.
Nabídka Napájení na obou obrazovkách zavře dialog po zapnutí/vypnutí TV nebo
úspěšné změně podsvitu. Ověření probuzení TV pokračuje na pozadí.
Při prázdné cestě podsvitu a zvoleném DSI displeji aplikace použije jediný nalezený
podsvit; více zařízení vyžaduje ruční výběr. Chybějící oprávnění nabídka vysvětlí,
jejich příprava nadále vyžaduje výše uvedený systémový krok.

Krátký stisk fyzického PWR (<1,5 s) přepíná jen podsvit malého displeje;
dotyk/klávesnice ho také probudí. Čas a PWR lze změnit v **Nastavení → Displeje**.
Nejde o vypnutí XRandR výstupu: okna, rotace a dotyk zůstávají na svém místě.
Podrobnosti a fyzické ověření: [provozní postup](OPERATIONS.md#samostatné-uspávání-dsi-a-fyzické-pwr-na-pi-5).


```sh
# Wayland (pokud compositor poskytuje wlr-output-management)
wlr-randr
# X11
xrandr --query
```

Oba výstupy musí být povolené v režimu rozšířené plochy. Na Waylandu je umístění top-level oken v kompetenci compositoru; `QWindow.setScreen()` je požadavek, nikoliv garance. Kiosk zkouší umístění a při detekci stejného monitoru vrátí obsah zpět. Problém lze řešit pravidly compositoru pro okna `MediaKiosk` a `MediaKiosk – TV`, nebo testem v X11 (`QT_QPA_PLATFORM=xcb /usr/bin/python3 main.py` z existující X11 relace). Plynulost reparentingu webového widgetu ani chování při odpojení HDMI není ověřeno na RPi.

Při ztrátě dotyku po připojení HDMI použij [postup pro dotyk a TV](OPERATIONS.md#dotyk-po-připojení-tv-x11). Pro X11 kiosk obnovuje mapování jednoho přímého dotykového zařízení na zvolený ovládací displej; instalátor doplňuje `xinput`. Pro Touch Display 2 (`11-0041 ili_v3`) na ovládacím `DSI-1-2` se před mapováním automaticky resetuje libinput kalibrace; celá dvojice se obnovuje i po změně HDMI. Není nutná ruční konfigurace po reinstalaci.

## Webové služby a relace

Každá aktivovaná aplikace má vlastní `QWebEngineView` s vlastním stavem stránky; sdílí perzistentní profil pro přihlášení. `keepAlive` zachovává instanci při přepnutí, včetně možného přehrávání na pozadí. Při vypnutí volby se instance po opuštění odstraní. Změna URL nebo odstranění aplikace instanci zruší. Nejde o oddělené bezpečnostní profily pro každou službu. Některé popupy, SSO a multimediální kodeky mohou být omezené; uživatelsky vyvolané HTTP(S) popupy se otevřou v témže widgetu. Widevine se automaticky načítá ze systémové instalace; doplnění balíčku, test kodeků a ověření služby popisuje [DRM / Widevine](OPERATIONS.md#drm--widevine-pro-vestavěný-prohlížeč). Funkčnost konkrétní služby vyžaduje skutečné přehrání. Externí aplikace lze přidat v Nastavení samostatným tlačítkem; webový katalog stále obsahuje pouze webové předlohy.

## Konfigurace a data

- Katalog: `config/application_catalog.json` (předlohy, ne uživatelské nastavení).
- Výchozí konfigurace: `config/defaults.json`.
- Uživatel: `$XDG_CONFIG_HOME/mediakiosk/config.json` nebo `~/.config/mediakiosk/config.json` (vytvoří se uložením Nastavení). Volitelně `--config /cesta/config.json`.
- Webová data: `$XDG_DATA_HOME/mediakiosk/browser` nebo `~/.local/share/mediakiosk/browser`.
- Pro reset konfigurace ukonči aplikaci a přejmenuj uživatelský config. Webové přihlášení zůstane, pokud neodstraníš browser data.

## Testování

Etapa 3: **49/49 testů prošlo**, včetně supervisoru, instalace/aktualizace/odinstalace a simulované obnovy ALSA. Ověřen byl i sestavený archiv po rozbalení. Podrobnosti a hardwarové limity: [OPERATIONS.md](OPERATIONS.md#ověření-a-akceptace).

```sh
python3 -m unittest discover -s tests -v
python3 -m compileall -q main.py mediakiosk tests
```

Aktuální ověření etapy 2: `/usr/bin/python3 -m unittest discover -s tests -v` – 23 testů, včetně offscreen Qt rozložení do 920 × 510 px, uvolnění modifikátorů při přepnutí režimu, nastavení externí aplikace a skutečného spuštění/restartu/ukončení pomocného procesu. Kontrola syntaxe Pythonu a `sh -n` obou instalačních skriptů prošla. Python bez PySide6 přeskočí čtyři Qt testy.

Offscreen test není akceptace na TV. Pokus spustit celé hlavní okno zde skončil na inicializaci Qt WebEngine / Chromium sandboxu (`sandbox_host_linux.cc: shutdown: Operation not permitted`); sandbox nebyl vypnut. Ve vývojovém prostředí chybí evdev, `/dev/uinput`, X11 window manager a skutečný druhý displej; injekce vstupů, umístění/focus oken, CZ XKB, dotyková gesta, DRM a běh na RPi zůstávají neověřené. Otevřené položky jsou v TODO.md.

## Struktura

`main.py` – vstupní bod; `mediakiosk/window.py` – UI a správa výstupů; `browser.py` – webové aplikace a profil; `audio.py` + `alsa.py` – audio controller; `settings.py` – nastavení; `config.py` – načítání/validace/atomický zápis konfigurace. Další etapy a otevřené body: [TODO.md](TODO.md).

## Etapa 2: příprava dálkového ovladače

Pro tuto implementaci použij existující **X11 relaci**, včetně holého xinit bez správce oken. Samotné nastavení `QT_QPA_PLATFORM=xcb` v čisté Wayland relaci nestačí k ovládání nativních Wayland oken. Cílení používá `xdotool` a umístění `wmctrl`; příkazy mají omezený čas a běží bez shellu. Před každým stiskem se aktivuje a ověří vybrané TV okno. U cizí aplikace se navíc požaduje právě jedno viditelné okno patřící PID spuštěného procesu. Při nejednoznačnosti se nový vstup zablokuje. Relativní myš přesune sdílený kurzor do cíle, pokud se nachází mimo jeho obdélník.

Závislosti instaluje `deploy/install.sh`. Přístup k virtuálnímu zařízení se nastavuje zvlášť, explicitním spuštěním:

```sh
./deploy/setup-input.sh
# odhlášení a nové přihlášení pro načtení členství ve skupině
ls -l /dev/uinput
id
```

Přípravu lze nyní provést i vzdáleným instalátorem: `./deploy/install.sh --remote tonda@192.168.100.102 --input-controls --reboot`.

Skript vytvoří skupinu `mediakiosk-input`, přidá aktuální účet a nainstaluje pravidlo pro **pouze** `/dev/uinput` s režimem `0660`. Načte modul `uinput` a zapíše jeho načítání při bootu do `/etc/modules-load.d/mediakiosk-uinput.conf`. Členství dovoluje systémovou injekci vstupů všem procesům daného účtu, proto používej důvěryhodný kiosk účet. Nevytváří se přístup ke čtení ostatních vstupních zařízení. GUI běží bez root; bez evdev či oprávnění je ovladač vypnutý a ukazuje důvod. Po opravě závislostí/oprávnění kiosk restartuj.

- Multimédia ve vestavěném prohlížeči ovládají přímo webové video: Play/Pause, zastavení a posun ±10 s. Další/předchozí používá dostupná tlačítka YouTube; u jiných služeb není univerzální přepnutí titulu. Externím aplikacím se dál posílají Linux `KEY_*`. Master mixer zůstává samostatný.
- Klávesnice poskytuje fyzické kódy kláves, F1–F12, čísla, symboly, navigaci a přepínatelné modifikátory Ctrl/Alt/Shift/Super/AltGr. Běžné klávesy se při držení opakují. Caps používá běžnou systémovou přepínací klávesu.
- Volba CZ/EN mění **popisky**, nikoli rozložení operačního systému. Nastav v cílové X11 relaci odpovídající XKB `cz` (QWERTZ) nebo `us`, například pomocí systémového nastavení klávesnice. Shift a AltGr vytvářejí symboly podle tohoto XKB. Přepnutí popisků uvolní modifikátory.
- Touchpad: jeden prst relativní pohyb, dva prsty svislý/vodorovný scroll. Levé/Pravé jsou stisk/uvolnění; pro drag zapni „Držet levé“, proveď pohyb a tlačítko znovu vypni. Fyzická myš může ovládat tutéž plochu tažením.
- Změna režimu/aplikace, návrat z TV, skrytí ovladače a ukončení uvolňují držené klávesy i tlačítka. Kontrola fokusu každých 200 ms uvolní vstupy při přechodu do jiného okna než kiosk nebo vybraný cíl. Chyba zařízení uzavře virtuální zařízení.

### Domácnost (sdílená Qt knihovna, Wayland i X11)

V **Nastavení → Aplikace → Domácnost (Qt)** vyber stabilní popis instalace
`~/.local/share/smart-home-terminal/dashboard.json` nebo přímo
`libsmart-home-dashboard.so`. Při výběru `.so` nastav také absolutní adresář
instance Smart Home. Předvyplněný nový adresář `~/.local/share/smart-home-terminal/embedded`
slouží jako samostatný profil; nečte nastavení ani účet kiosku. Existující
spravovaná instance má vlastní konfiguraci a credentials, které určí descriptor.
Pokud už máš Domácnost z první fáze, vyber ji v seznamu a stiskni stejné
**Domácnost (Qt)**: výběrem knihovny se položka převede bez změny ID a bez duplikace.
Uložení nastavení je stále výslovné.

Dashboard je skutečný widget uvnitř kiosku, používá stejnou knihovnu jako
samostatná Smart Home aplikace. GUI a WebEngine sdílejí hlavní GUI vlákno;
síťový a datový backend Smart Home má vlastní `QThread` a komunikuje přes
queued signály. Webové vykreslení, nativní klient HA, mapy, radar a přihlášení
zůstávají implementované ve smart-home. Není potřeba správa cizích oken ani
`xdotool`. Domácnost je **pouze na malém displeji**; přesun na TV je zakázaný
i pro starší konfigurace a volbu nelze v nastavení zapnout. Jiné aplikace
lze na TV přesouvat dál.

Sestavení ve smart-home: `cmake --build build/terminal --target smart-home-terminal`.
Vznikne aplikace i `build/terminal/libsmart-home-dashboard.so`. Instalátor
Qt a aktivace přes AppSteward vydávají stabilní `dashboard.json`, který
obsahuje cestu knihovny a adresář instance, žádné tokeny. Po aktualizaci
**restartuj MediaKiosk**, aby načetl novou verzi. PySide6 kiosku a knihovna
musejí používat shodnou verzi Qt; neshoda se zobrazí jako chyba v záložce.
Používej odpovídající systémové balíčky Qt/PySide6.

Volba **Bez připojení k HA** otevře skutečné rozhraní bez spojení a bez
ukázkových entit. Přihlášení je vložený průvodce uvnitř Domácnosti, který neotevírá samostatné
modální okno a neblokuje lištu kiosku. Credentials nejsou
v konfiguraci kiosku ani ve webové stránce. Při zachování relace zůstává
widget při přepínání záložek stejný. Starší externí integrace z první fáze
zůstává čitelná, ale na Waylandu ji převeď na knihovnu.

Offline test skutečného načtení a ukončení widgetu (bez účtu HA):
`/usr/bin/python3 tests/smart_home_library_smoke.py --library ../smart-home/build/terminal/libsmart-home-dashboard.so`.
Pro test bez desktopu přidej `QT_QPA_PLATFORM=offscreen`.
Regrese aktivace bez přihlášení v celém kiosku:
`/usr/bin/python3 tests/smart_home_kiosk_smoke.py --library ../smart-home/build/terminal/libsmart-home-dashboard.so`.

### Dashboard místo ovladače TV

Při přesunu libovolné aplikace na TV zůstávají v dolní liště povolené jen
její záložka a aplikace se skrytým příznakem `canOverlayRemote: true`.
Ostatní záložky jsou do návratu obsahu na malý displej zakázané.
Příznak má zatím pouze vestavěná Domácnost; automaticky platí i pro její
starší uložené konfigurace. V nastavení pro něj není přepínač.

Kliknutí na Domácnost zobrazí dashboard na malém displeji místo ovladače.
Aplikace na TV běží dál ve stejné instanci. Kliknutí zpět na záložku
aplikace označenou **· TV** obnoví její ovladač, včetně ovládání Živé TV.
Tlačítko **← Zpět** vrátí TV obsah na malý displej a znovu povolí všechny
záložky. Přesun samotné Domácnosti na TV zůstává zakázaný.
Při odpojení TV se také zavře místní překrytí a obnoví běžný režim.

### Externí aplikace

Nastavení → Aplikace → Externí aplikace: vyplň spustitelný soubor a argumenty jako JSON pole, například executable `/usr/bin/chromium` a argumenty:

```json
["--user-data-dir=/home/UZIVATEL/.local/share/mediakiosk/chromium", "--app=https://example.org"]
```

Nahraď cestu skutečnou absolutní cestou svého účtu; proměnné ani `~` se nerozbalují. Jde o příklad konfigurace, nikoli ověřenou instalaci Chromium. Samostatný profil brání předání URL již běžícímu nespravovanému procesu. Nepoužívej `--no-sandbox`. Pro Kodi zvol binární soubor, který zůstává běžet a vlastní okno; shellový launcher, démonizace nebo aplikace předávající okno jinému PID nejsou podporované cíle. Nevytvářej druhou instanci při změně výstupu.

Panel aplikace poskytuje Spustit/Ukončit/Restartovat a stav procesu. Ukončení po 2,5 s eskaluje na kill; zavření kiosku má omezené čekání. `keepAlive` zachová proces a minimalizuje jeho okno při přepnutí aplikace; bez této volby proces ukončí. Odstranění nebo změna executable/argumentů proces ukončí také. Spravován je přímý proces QProcess, nikoli nezávisle odpojené procesy.

Při ručním TV přepnutí se umístí stejné cizí okno na vybraný výstup, při návratu do obsahové oblasti kiosku pod panelem procesu. Cizí okno se nevkládá do Qt widgetu. Aplikace vyžadující vlastní fullscreen mohou na lokálním monitoru překrýt ovládání; jejich chování vyžaduje ověření/pravidla správce oken. Při přepnutí webové aplikace zůstává jedna původní relace. Zjištění typu obsahu nikdy samo nepřepne výstup.

**Wayland/Labwc:** procesy lze spouštět, ale tato verze nemá ověřující adaptér pro cílení nativních cizích oken a virtuální ovladač neodesílá vstupy. Umístění je nutné řešit pravidly konkrétní verze compositoru; univerzální automatické pravidlo se neinstaluje. Plná Wayland integrace je otevřený bod etapy 2.

DRM lze nejprve ověřit přímo ve vestavěném prohlížeči tlačítkem **DRM**: zkontroluje H.264/AAC a vytvoření Widevine CDM. Potom ověř přihlášení, zvuk a skutečné přehrávání ve službě. Pokud služba Qt WebEngine nepodporuje, použij podporovaný externí prohlížeč se samostatným profilem. Kiosk nepřibaluje Widevine a nezachytává chráněné video.

Při přesunu obsahu na TV MediaKiosk v X11 vypne spořič (`xset s 0 0`)
i úsporné vypínání obrazu DPMS a každých 15 sekund blokování obnoví.
Při návratu na místní displej, ztrátě TV nebo běžném ukončení obnoví původní
časování spořiče a stav zapnutí DPMS. Instalátor přidává `x11-xserver-utils`.
Po násilném ukončení procesu se původní stav automaticky neobnoví.
Tato funkce neovládá vlastní časovač vypnutí v televizoru ani Wayland compositor.

Virtuální kurzor webové aplikace na TV se zobrazuje vlastní bílou šipkou v
průchozím X11 okně s `X11BypassWindowManagerHint`. Tvarová maska nevyžaduje
kompozitor, šipka nepřebírá focus ani kliknutí a její hrot odpovídá virtuální
pozici používané touchpadem. Zobrazí se při prvním použití touchpadu; při změně
aplikace nebo návratu z TV se skryje. Omezení touchpadu pro externí aplikace
zůstává v platnosti. Zobrazení nad videem a doručení kliknutí je třeba ověřit
na cílovém X11 zařízení.

## Správa přes AppSteward

MediaKiosk poskytuje vlastní integrační kontrakt v `deploy/appsteward.py`:
manifest, kontrolu instalace bez GUI, kontrolu nečinnosti a katalog aplikací.
AppSteward vybírá Git verzi a uchovává konfiguraci, browser profil a logy uvnitř
instance; stávající `deploy/session.py` dál zajišťuje běh GUI a omezené restarty.
Postup inicializace, migrace a napojení na moOde je v
[OPERATIONS.md – AppSteward](OPERATIONS.md#správa-a-migrace-přes-appsteward).


AppSteward kontrakt je verzovaný jako `deploy/appsteward.template.json`.
Místní `deploy/appsteward.json` s hosty a cestami je ignorovaný Gitem;
AppSteward jej při uložení prvního cíle vytvoří ze šablony. Distribuční
balíčky obsahují šablonu.

### Živá TV / DVB-T2 (Tvheadend)

V **Nastavení → Živá TV → Zobrazovat záložku Živá TV** lze zapnout
samostatnou položku ve spodní liště. Ve výchozím stavu je vypnutá; platí to
i pro starší konfigurace bez sekce `liveTV`.
Na malém displeji je ovládání ve výchozím stavu skryté. Dotyk obrazu
vyvolá překrytí; dotyk volné plochy nebo tlačítko **← Zpět k obrazu**
jej opět skryje. Toto tlačítko je pouze v překrytí na malém displeji. Ovládací prvky
a pořady reagují na dotyk vlastní akcí a překrytí nezavírají.
Vlevo je EPG, vpravo seznam kanálů. Nahoře jsou tři tlačítka vedle sebe: **Seznam /
Detail kanálu / Detail pořadu**. Seznam zobrazuje časovou osu zarovnanou
s řádky kanálů a značku **Teď**. Tažením po ose lze procházet čas,
tlačítko **Teď** obnoví aktuální výřez. Klepnutí na pořad otevře jeho detail. Bez explicitního výběru se v detailu
zobrazuje právě vysílaný pořad aktuálního kanálu. Přepnutí kanálu zruší
explicitní výběr a detail opět sleduje aktuální vysílání.
Dole je místo pro červené tlačítko (HbbTV zatím není připojené).
Aktuálně vybraný kanál je uprostřed alespoň pěti pozic; na vyšším displeji
se zobrazí více pozic. Nad seznamem a pod ním jsou tlačítka pro předchozí
a další kanál. Na koncích seznamu zůstávají volné pozice, aby výběr zůstal
uprostřed. Hlasitost ovládá stávající master kiosku. Po přesunu
pomocí **TV →** zůstane na malém displeji stejné rozvržení trvale zobrazené;
na velké obrazovce je pouze plocha obrazu. **← Zpět** obsah vrátí.
Stanice a EPG se načítají z již naladěného Tvheadendu; vložený libmpv
přehrává nativní MPEG-TS/HEVC/AAC-LATM bez samostatného okna. Připojení,
profil a soukromý soubor s přihlášením nastavíš ve stejné kartě nastavení.
V téže kartě lze zaškrtnout **Uložit nové přihlášení** a zadat uživatele/heslo; uloží se do soukromého souboru instance s právy `600`. Tlačítka **↻ / ▶ / ■** obnoví seznam, spustí a zastaví stream. TV používá
stávající zvuk, master/mute a výstupní okna. Klientské závislosti doplní
`--with-tv`; Tvheadend a TV HAT se instalují/aktivují jen výslovnými přepínači.
[Instalace, bezpečná konfigurace a akceptace na Pi](OPERATIONS.md#dvb-t2-přes-tvheadend).

Interaktivní demo s ukázkovými kanály (bez tuneru a bez změn konfigurace):
`/usr/bin/python3 demo_live_tv.py`. Tlačítko **TV →** simuluje přechod na
samostatný ovládací panel; **← Zpět** vrátí obraz se skrytým ovládáním.
Snímky skrytého ovládání, překrytí i samostatného panelu lze vytvořit bez desktopu:
`QT_QPA_PLATFORM=offscreen /usr/bin/python3 demo_live_tv.py --screenshots /tmp/live-tv-demo`.

### DOBE TP4-018 (USB 3151:3000)

Výchozí profil `dobe-tp4-018` přijímá běžné Qt klávesové události pouze
v aktivním okně MediaKiosku (režim A). Nevyžaduje evdev čtení, root ani nová
oprávnění. Aplikace startuje i bez přijímače. V tomto režimu nelze odlišit
ovladač od běžné klávesnice ani potvrdit jeho připojení.

| Tlačítko / klávesa | Funkce |
| --- | --- |
| Šipky | Původní navigace aktivního prvku, včetně systémového opakování |
| OK a × / Return, Enter | Původní potvrzení, bez automatického opakování |
| △ / F1 | Přehrát/pozastavit |
| □ / F2 | Zastavit |
| ↩ / Pause | Zpět: zavřít ovládací překryv nebo historie prohlížeče |
| ≡ / F3 | Kontextová nabídka prvku s fokusem, pokud ji nabízí |
| ○ / Backspace | Hlavní nabídka: fokus na spodní lištu aplikací; přehrávání pokračuje |

OK a × mají identické hardwarové kódy a nelze je rozlišit. Symboly ostatních
tlačítek vycházejí z dodaného měření a je třeba je potvrdit na přijímači.
Při psaní textu zůstává Backspace editací; modální dialogy a otevřená menu
si ponechávají vlastní ovládání. Modifikované zkratky nejsou přemapovány.
Sémantické příkazy se provedou jednou na stisk, bez druhého časovače.

V uživatelském `config.json` lze doplnit `remoteInput` stejně jako v
`config/defaults.json`. `enabled: false` profil vypne; položky `bindings`
přepisují jednotlivé výchozí vazby, `null` konkrétní vazbu vypne. Podporované
klávesy jsou Up/Down/Left/Right/Return/Enter/F1/F2/Pause/F3/Backspace,
akce up/down/left/right/activate/play_pause/stop/back/context_menu/home.
Navigační akce ponechávají původní Qt chování klávesy; změna klávesy na jiný
směr není v tomto MVP implementována. Změny konfigurace se načtou po restartu.
Diagnostika je dostupná přes `MainWindow.remote_input.diagnostics()` a uvádí
profil, režim, obecný klávesnicový stav a poslední sémantickou akci;
běžné stisky ani text se nelogují.

Přehrávání webového média používá existující ovládání HTML přehrávače, nyní
i na místním displeji. U Živé TV F1 spouští/zastavuje stream a F2 jej zastaví;
pozastavení bez timeshiftu se nenabízí. Samostatná externí aplikace ve vlastním okně
nedodává klávesové události Qt MediaKiosku; její vyhrazené ovládání by
vyžadovalo další samostatně dohodnutý krok. Evdev backend není součástí MVP.

Lokálně ověřeno syntetickými Qt událostmi: mapování, neznámé klávesy,
stisk/uvolnění/opakování, deaktivace, konfigurace, textový vstup, dialogy,
cizí okno a směrování mediálních příkazů. Fyzický DOBE, probuzení/hotplug,
webové editory v Chromium, KDE/Wayland a Raspberry Pi zatím neověřeny.

Při zobrazení živé TV na velké obrazovce se vpravo otevře poloprůhledný
seznam stanic přes obraz. ↑/↓ posouvají zvýraznění (držení šipky opakuje
pohyb), OK/× potvrdí stanici a nabídku zavře. Procházení seznamu samo
nepřepíná kanál. Zpět nabídku zavře bez potvrzení. Skrytou nabídku znovu
otevře OK nebo šipka; šipka současně posune výběr. Na krajích seznamu
se výběr zastaví. Malý displej nadále zobrazuje původní panel stanic/EPG;
potvrzený kanál je sdílený mezi oběma displeji. Vstup funguje při fokusu
na TV i na místním panelu živé TV, nikoli při editaci nebo v dialogu.
Současně se seznamem se vlevo dole ukazuje poloprůhledné info o právě
sledované stanici a pořadu (název, čas a dostupný popis z EPG). Procházení
stanic informaci nemění, dokud stanici nepotvrdíš. Při chybějícím programu
se zobrazí dostupný název nebo informace o nedostupnosti EPG.

Vstupní filtr je připojen pouze k widgetům oken MediaKiosku, včetně nově
otevřených prvků. Globální Python filtr celé aplikace byl odstraněn po
pádech při balení interních Qt Quick hover událostí do PySide wrapperů na GX10.

V režimu pouze malého displeje funguje ovladač i nad místní živou TV:
↑/↓ otevřou panel stanic/EPG a zvolí předchozí/další stanici stejně jako
jeho tlačítka ▲/▼. Držení šipky opakuje volbu; na krajích se zastaví.
OK/× při fokusu na obrazu otevře nebo zavře panel, při fokusu na tlačítku
panelu provede jeho akci. Zpět panel zavře. TV překryvy zůstávají skryté.
OK/× (Return i Enter) aktivuje také běžné tlačítko s fokusem, včetně
spodní lišty aplikací po stisku ○. Držení OK akci neopakuje; modální
dialogy si ponechávají vlastní pravidla potvrzení.
Při fokusu na hlavním obsahu (obraz živé TV nebo webový pohled) ovládá
←/→ hlasitost MASTER po pěti procentních bodech, s opakováním při držení.
Používá stávající mixer a nastavený limit hlasitosti. Tlačítka lišty,
textová pole, dialogy a tlačítka ovládacích panelů si zachovávají vlastní navigaci.
