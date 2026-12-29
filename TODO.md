# MediaKiosk – TODO / další etapy

## Otevřené závady z ověření na cílovém moOde

- [x] **HBO a webový zvuk:** uživatel 2. 12. 2026 potvrdil funkční zvuk i HBO na cílovém zařízení. Tím není potvrzena kompatibilita všech DRM služeb ani regulace všech rendererů moOde.
- [x] **Ovládání TV:** uživatel 2. 12. 2026 potvrdil funkční ovládání a uspání.
- [ ] **Probuzení Panasonic Viera:** uživatel potvrdil funkční ovládání po doplnění TV ovladače, probouzení stále nefunguje. Příčina v TV nebo jejím nastavení není potvrzená; přesný model zatím není známý.
- [ ] **Neviditelný kurzor na TV:** uživatel 2. 12. 2026 hlásí, že kurzor nevidí ani po předchozím odstranění `-nocursor` ze spravovaného profilu; příčina zůstává nepotvrzená. Nejprve ověřit efektivní `systemctl cat localdisplay.service` a skutečné argumenty běžícího X (`ps -eo args | grep -E "[X]org|[x]init"`), nikoli pouze zálohu `/var/lib/mediakiosk/cursor.json`. V grafické relaci dále porovnat `xinput list`, `xrandr --query` a `xdotool getmouselocation --shell` před pohybem touchpadu a po něm: rozlišit nehybný ukazatel, polohu mimo TV a skrytý kurzor. Prověřit také procesy `unclutter`/`xbanish` a rozdíl mezi fyzickou myší a virtuálním touchpadem. `--show-cursor` řeší pouze skutečně přítomné `-nocursor`, není potvrzenou opravou této závady. Při kontrole 2. 12. bylo SSH na `192.168.100.102` nedostupné (`No route to host`); aktuální konfigurace zařízení nebyla přečtena.

## Zásady projektu (neměnit)

- [ ] moOde zůstává samostatný backend, žádný patch jeho kódu ani konfigurace.
- [ ] Trvalý Master Volume a Mute na pravé straně; dolní aplikační lišta, pevný TV přepínač vpravo dole.
- [ ] Výstup přepíná pouze uživatel, bez detekce typu obsahu; výjimka: ztráta TV / nemožnost zobrazit obsah.
- [ ] Jedna relace webové aplikace, žádná druhá instance přehrávání kvůli TV. Žádné obcházení DRM.

## Etapa 1 – dodaná implementace, praktická akceptace ještě otevřena

Implementováno v kódu:
- [x] Python / PySide6, hlavní Qt Widgets UI,  [x] Embedded browser, navigace, katalog a vlastní URL, pořadí/aktivace/odstranění aplikací.
- [x] Perzistentní profil a volitelný keepAlive.
- [x] Master Volume / Mute přes ALSA, asynchronní polling, limit příkazů a indikace kon] Ruční přesun stejného widgetu mezi lokálním a TV oknem; placeholder dálkového ovládání.
- [x] Nastavení ALSA karty, mixeru a displejů; konfigurační soubor.
- [x] Instalační skript závislostí, README a unit testy čisté logiky.

Akceptační testy (RPi nebo Linux PC; nezaškrtnuté = neověřené):
- [X] Instalace Qt WebEngine, běh bez root a bez vypnutí sandboxu.
- [X] Zobrazení moOde UI na 7" displeji a touch ovládání bez překryvu master panelu.
- [X] Změnit katalog, restartovat, ověřit zachování nastavení a přihlášení.
- [ ] Vybrat HDMI výstupy, přesunout přehrávané nechráněné video na TV a zpět bez vytvoření nové relace; ověřit kontinuitu zvuku a videa.
- [ ] Přepnout webovou aplikaci při aktivní TV a ověřit, že výstup zůstává nezměněn; otestovat nepovolený výstup, jeden monitor a odpojení HDMI.
- [ ] Ověřit master mixer u MPD, Bluetooth, Spotify Connect, AirPlay a webového zvuku; sledovat přepisy mixeru při připojení/odpojení rendererů.
- [ ] Ověřit bezpečné hlasitosti, nativní mute / náhradní minimum, ztrátu ALSA zařízení a opětovné načtení.
- [ ] Ověřit Wayland/Labwc nebo X11 na skutečném moOde; zaznamenat grafickou a zvukovou konfiguraci.

## Etapa 2 – virtuální ovladač a externí aplikace

Dodaná implementace pro X11 (praktická akceptace níže zůstává otevřená):
- [x] `InputManager` s evdev/uinput, vyváženými událostmi a uvolněním při změně cíle/režimu, omezené udev pravidlo `0660` pro samostatnou skupinu.
- [x] Multimédia, CZ/EN popisky fyzické klávesnice podle uživatelem nastaveného XKB, modifikátory a opakování.
- [x] Touchpad s relativním pohybem, kliky, držením pro drag a dvouprstým scrollem.
- [x] Ovladač místo placeholderu při TV; master panel a aplikační lišta zachovány.
- [x] Externí aplikace v nastavení, validované executable/JSON argumenty, QProcess start/stop/restart a keepAlive.
- [x] X11 adaptér pro hledání jednoznačného okna podle PID, umístění a ověření aktivního okna před vstupem.
- [x] 23 unit/offscreen testů; skutečný pomocný proces otestován, fyzická TV a uinput nikoli.

Původní požadavky a jejich otevřená praktická akceptace (zaškrtnout až po ověření):

- [ ] `InputManager`: virtuální vstupní zařízení Linux evdev/uinput. Oddělit oprávnění pomocí cíleného udev pravidla nebo omezené systémové služby; žádný root GUI, žádný world-writable /dev/uinput. Ověřit focus a správné cílové okno.
- [ ] `MultimediaKeysWidget`: Play/Pause, Stop, Next, Previous, Rewind, FastForward; emitovat odpovídající KEY_* události a key-up + SYN. MPRIS jako volitelný backend pro kompatibilní přehrávače, nikoli náhrada master mixeru.
- [ ] `VirtualKeyboardWidget`: plná CZ/EN klávesnice, diakritika podle XKB layoutu, čísla, symboly, navigační blok, Esc, Tab, F1–F12, Ctrl/Alt/Shift/Super, AltGr, opakování, kombinace kláves a uvolnění při ztrátě fokusu/ukončení.
- [ ] `TouchpadWidget`: relativní pohyb, levý/pravý klik, držení a drag & drop, dvouprstý scroll.
- [ ] Nahradit informační plochu při TV skutečným `RemoteControlWidget` s přepínáním Multimédia / Klávesnice / Touchpad. Master Volume a aplikační lišta zůstávají vždy viditelné.
- [ ] Externí aplikace: konfigurovatelné executable + argumenty (bez shellu), správa procesů pomocí QProcess, kontrola stavu, ukončování, restart a chování při přepnutí. Chromium --app URL a Kodi jako předlohy až po funkční implementaci.
- [ ] Integrace se správcem oken: umístění externího okna na uživatelem vybraný výstup, focus, návrat, případný fullscreen, pravidla Labwc. Nativní cizí okno nelze jednoduše reparentovat na Waylandu.
- [ ] Ověřit DRM službu přímo v podporovaném externím prohlížeči; při nekompatibilitě transparentní hláška, nikoli zachytávání chráněného videa. Žádné automatické přepínání TV.
- [ ] Volitelné: nativní plugin widgety, mapování ovladače na konkrétní přehrávače, externí aplikace v katalogu.

Akceptace: klávesnice a touchpad na malém displeji spolehlivě ovládají aplikaci na TV; uvolnění všech stisknutých kláves při změně režimu; žádná oprávnění navíc; ruční přepnutí obsahu zachová relaci.

## Etapa 3 – nasazení a provoz

Dodaná implementace (návod: [OPERATIONS.md](OPERATIONS.md)):
- [x] Přenositelný zdrojový balíček 0.3.2 a SHA-256, uživatelská instalace/aktualizace/odinstalace zachovávající data.
- [x] Oprava potvrzeného pádu při nepřístupném uinput (UInputError): hlavní okno pokračuje bez virtuálního ovladače; regresní testy a dočtení konce chybového logu.
- [x] Profil pro moOde bez desktopu: náhrada Chromium v xinit, zachování serverových argumentů (-nocursor), přípravy displeje a původního browseru jako fallback; vendor soubory beze změny.
- [x] X11 ovládání bez window manageru (focus, geometrie, parkování), frameless okna.
- [x] Výslovný XDG autostart v existující grafické relaci, správce jedné relace, omezené restarty, stop/status a rotované logy.
- [x] Ruční CEC detekce/příprava/dotazy/zapnutí/standby, časové limity, žádné Active Source/routing povely.
- [x] Volitelné sledování CEC standby se spárováním adaptéru uživatelem a ochranou před opožděnými odpověďmi.
- [x] Připnutí původního TV výstupu, Qt geometrie/hotplug a čtení fyzického DRM/EDID; fallback bez automatického návratu na TV.
- [x] Volitelný evdev enkodér s cíleným zařízením, grab, obnovením připojení a společným master backendem.
- [x] Skládání rychlých kroků hlasitosti, zahození čekajících zápisů při chybě mixeru, žádný zápis při startu/obnově.
- [x] Dokumentace záloh, návratu k původnímu prohlížeči a cíleného udev pravidla enkodéru.

Praktická akceptace (původní požadavky; zatím neuzavírat podle unit testů):

- [ ] Autostart ve skutečné grafické relaci (XDG autostart nebo user systemd s importem Wayland/X11 prostředí), restart při pádu, logy a odinstalace. Nevypínat grafickou relaci moOde; dokumentovat bezpečný návrat k původnímu prohlížeči.
- [ ] HDMI-CEC: detekovat adaptéry a schopnosti konkrétní plazmové TV, manuální zapnutí/vypnutí; nepřepínat automaticky zdroj ani výstup bez souhlasu uživatele.
- [ ] Robustní hotplug: TV vypnutá, připojení/odpojení, změna rozlišení, EDID, detekce fyzického displeje, fallback na lokální výstup. Nepřesouvat zpět na TV automaticky.
- [ ] Hardwarový enkodér a mute; ovládání stejného master backendu jako GUI.
- [ ] Ochrana hlasitosti: otestovat konflikty moOde, limity, chování při startu a obnově. Pokud ALSA mixer není skutečně nezávislý, posoudit samostatný hardwarový koncový mixer/zesilovač nebo jinou nezávislou audio cestu, beze změn moOde. Nezvyšovat automaticky hlasitost bez explicitní politiky.
- [ ] Volitelné samostatné nastavení výstupů (HiFiBerry/HDMI/USB), pokud bude potřeba.
- [ ] Instalace/odinstalace jako samostatný balíček pro ARM64 i PC, test čistého systému, dokumentace konfigurace a zálohování.

## Mimo rozsah, pokud nebude výslovný požadavek

Integrace Android Auto/CarPlay, vlastní streamovací backendy, fork moOde/LIVI, zrcadlení chráněného videa, nový multimediální přehrávač. Konektory Spotify Connect, Bluetooth, AirPlay a UPnP nadále zajišťuje moOde.

- [x] Uživatel potvrdil zobrazení systémového boot splashe na Pi.
- [ ] Ověřit opravené vycentrování a velikost boot splashe na dotykovém displeji i připojené TV; dosavadní boot zobrazil posunutý a oříznutý motiv.

- [x] Uživatel potvrdil opravené vycentrování boot splashe na obou displejích.
- [ ] Ověřit potlačení krátkého probliknutí textového loginu tty1 při přechodu ze splashe do kiosku.


## Poslední potvrzení uživatele

- [x] Vypnutí a restart z GUI fungují.
- [x] Dotyk při připojené TV funguje.
- [x] Hlasitost funguje (bez rozšíření potvrzení na všechny kombinace rendererů).
- [ ] Virtuální klávesnice: uživatel hlásí chybu „input device“, přesný výpis je potřeba doplnit. Fyzický dotyk tím není dotčen.


## DVB-T2 / Tvheadend – integrace a fyzická akceptace

- [x] Asynchronní Tvheadend adaptér, stránkování, Basic/Digest, soukromé údaje instance, UUID a EPG.
- [x] Vložený libmpv/OpenGL zdroj v dosavadní LiveTvPage a sdílené DSI/HDMI správě, bez ffplay GUI.
- [x] Společné audio směrování/master, asynchronní MPD stop, uvolnění streamu a omezená obnova.
- [x] Volitelné instalační kroky pro klienta, existující/nový Tvheadend a idempotentní TV HAT overlay se zálohou.
- [ ] Fyzická akceptace cílového Pi podle [provozního checklistu](OPERATIONS.md#diagnostika-a-akceptace): 1080p50 HEVC/AAC-LATM, A/V sync, DAC/HDMI, MPD přechody, tuner a výpadek signálu, HDMI hotplug a dotyk po reinstalaci/restartu.


## Živá TV – hlášení po nasazení

- [x] Získat log pádů: 18:49:22 a 18:54:42 potvrzeno vyčerpání deskriptorů, selhání Mesa a SIGSEGV celého GUI. Velmi přesná shoda s libmpv #17217; doplněno omezené ošetření volitelného GL sync na Pi a měření deskriptorů.
- [ ] Po nasazení na Pi potvrdit odstranění růstu deskriptorů a pádů alespoň 20min přehráváním/přepínáním; ověřit výkon synchronizace glFinish na 1080p50.
- [x] Ošetřit opožděné odpovědi starého loadfile a síťového spojení při přepnutí.
- [x] Read-only porovnání channel/list a channel/grid přes `diagnostics --tv-channels`, bez streamování, ladění či admin práv.
- [x] Doplnění chybějících kanálů vyřešil uživatel; další ladění multiplexů není rozpracované.


## Samostatné uspávání a PWR

- [x] Nezávislé zhasnutí podsvitu DSI po nečinnosti, bez odstranění výstupu; TV při přenosu obsahu zůstává chráněná.
- [x] Volitelný krátký stisk fyzického PWR Pi 5, s inhibitorovým životním cyklem a uvolněním po pádu GUI; nastavení a idempotentní systémová příprava.
- [ ] Fyzicky ověřit DSI idle / dotyk / PWR s HDMI i bez něj, nový boot a opakovanou instalaci podle OPERATIONS.md.
- [x] Volitelný příjem CEC tlačítek přes neblokující Linux follower, bez duplicit kernel RC; propojení se stejnou Qt navigací, médii, kanály a MASTER jako dosavadní ovládání.
- [ ] Fyzicky ověřit CEC tlačítka na konkrétní TV, včetně držení, dialogů, HDMI hotplug a restartu. Implementace a simulované testy nejsou důkazem přijatých stisků z TV.
- Uživatelská zpětná vazba po ošetření GL fences: další pád nezaznamenán; délka zkoušky a dlouhodobý trend deskriptorů nebyly dodány.
