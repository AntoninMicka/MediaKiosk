# MediaKiosk 0.3.2 – nasazení a provoz

Implementace třetí etapy je připravena k praktické akceptaci. moOde backend a renderery zůstávají samostatné. Na moOde se nahrazuje místní Chromium prostřednictvím samostatného systemd drop-inu pro xinit; původní služba a `.xinitrc` se nepřepisují. Profil se nejprve pouze připraví, jeho aktivace je samostatný krok. Uživatel potvrdil ovládání Panasonic Viera, probouzení zatím nefunguje. Přesný model není známý a enkodér není vybraný.

## Balíček a instalace

Na vývojovém stroji:

```sh
python3 deploy/build-release.py
cd dist
sha256sum -c mediakiosk-0.3.2.tar.gz.sha256
```

Vznikne archiv Python zdrojů použitelný na ARM64 i PC, nikoli předinstalované Qt nebo ověřený obraz Raspberry Pi. Na cílovém Debianu/RPi OS s dostupnými balíčky:

```sh
tar -xzf mediakiosk-0.3.2.tar.gz
cd mediakiosk-0.3.2
./deploy/install.sh
/usr/bin/python3 deploy/manage.py install
~/.local/bin/mediakiosk --windowed
```

`deploy/install.sh` přes sudo instaluje systémové závislosti včetně v4l-utils. Neaktivuje uinput, enkodér ani autostart. Uživatelský instalátor kopíruje aplikaci do `~/.local/lib/mediakiosk` a launcher do `~/.local/bin/mediakiosk`. Alternativu určuje `--prefix /absolutní/cesta`; stejný prefix musíš uvádět při všech dalších akcích. Launcher nepoužívá shell, zvládá mezery v cestě a spouští `/usr/bin/python3`.

Při aktualizaci nejdříve ukonči běžící kiosk (`--stop`), pak spusť instalátor z nově rozbaleného balíčku. Kopie se připraví vedle cíle a přepne přejmenováním. Cíl bez instalačního manifestu se nepřepisuje. Konfigurace a webová data se nekopírují ani nemažou. Uživatelský prefix není určen pro zápis jinými účty.

## moOde bez desktopu: náhrada místního prohlížeče

Pro uživatelovu potvrzenou instalaci platí: `localdisplay.service`, `User=tonda`, `ExecStart=/usr/bin/xinit -- -nocursor`. X server spouští jako hlavního klienta `~/.xinitrc`, v němž běží Chromium v popředí. **XDG autostart zde nepoužívej. Neinstaluj desktop ani další compositor.** Samotné zabití Chromium může ukončit xinit i X server.

Profil připrav pod účtem **tonda** po instalaci MediaKiosk. Skutečný soubor se čte na cílovém zařízení, nekopíruj z chatu text se ztracenými novými řádky:

```sh
mkdir -p "$HOME/.config/mediakiosk"
systemctl cat localdisplay.service > "$HOME/.config/mediakiosk/localdisplay.effective.service"
/usr/bin/python3 "$HOME/.local/lib/mediakiosk/deploy/moode.py" \
  --xinitrc "$HOME/.xinitrc" \
  --service-file "$HOME/.config/mediakiosk/localdisplay.effective.service" \
  --unit localdisplay.service \
  --output "$HOME/.config/mediakiosk/moode-profile"
```

Generátor ověří shodu uživatele služby s aktuálním účtem, xinit bez vlastního klienta a právě jeden samostatný foreground příkaz Chromium. Zachová serverové argumenty za `--` kromě `-nocursor`, aby byl použitelný ukazatel na TV; původní argumenty uloží do manifestu. Nerozpoznaný profil odmítne místo odhadu. Existující výstupní složku nepřepisuje.

Výstup obsahuje původní `.xinitrc`, snímek efektivní služby, manifest a `client.sh`. Klient zachovává původní přípravu/rotaci displeje, touch monitor i podmínky WebUI/Peppy. Přímo před původní Chromium vloží **foreground spuštění MediaKiosk přes Qt xcb**. Po ukončení MediaKiosk, chybě konfigurace nebo vyčerpání restartů pokračuje původním Chromium ve stejné X relaci. Původní `.xinitrc`, databáze moOde, audio služby ani vendor unit se nemění. Lokální WebUI musí být v moOde zapnuté; při zvoleném Peppy zůstává původní Peppy větev.

Před aktivací zkontroluj rozdíl a výsledný drop-in:

```sh
diff -u "$HOME/.xinitrc" "$HOME/.config/mediakiosk/moode-profile/client.sh"
cat "$HOME/.config/mediakiosk/moode-profile/90-mediakiosk.conf"
```

`diff` vrací 1 při nalezené změně, což je zde očekávané. Drop-in má zachovat účet tonda a změnit pouze klienta xinit:

```ini
[Service]
# MediaKiosk managed moOde browser replacement
ExecStart=
ExecStart=/usr/bin/xinit "/home/tonda/.config/mediakiosk/moode-profile/client.sh" --
```

Aktivace na cílovém moOde (restartuje pouze místní zobrazovací relaci, obraz během toho krátce zhasne):

```sh
# Pokud tento soubor již existuje, nejdříve ho posuď; nepřepisuj jiný profil.
test ! -e /etc/systemd/system/localdisplay.service.d/90-mediakiosk.conf && \
  sudo install -D -m 0644 "$HOME/.config/mediakiosk/moode-profile/90-mediakiosk.conf" \
  /etc/systemd/system/localdisplay.service.d/90-mediakiosk.conf
# Pokračuj pouze po úspěšné instalaci správného drop-inu.
sudo systemctl daemon-reload
sudo systemctl restart localdisplay.service
systemctl status localdisplay.service --no-pager
```

Příkaz `~/.local/bin/mediakiosk --stop` pak ukončí kiosk a klient pokračuje původním Chromium. **Nezastavuj celou localdisplay.service pro běžný návrat k prohlížeči**: tím bys zastavil i X server. Pro opětovný start kiosku v tomto profilu restartuj localdisplay.service.

Trvalý návrat před odinstalací:

```sh
# cmp musí potvrdit, že odstraňuješ právě svůj nezměněný drop-in.
sudo cmp "$HOME/.config/mediakiosk/moode-profile/90-mediakiosk.conf" \
  /etc/systemd/system/localdisplay.service.d/90-mediakiosk.conf && \
  sudo rm /etc/systemd/system/localdisplay.service.d/90-mediakiosk.conf
# Po úspěšném odstranění:
sudo systemctl daemon-reload
sudo systemctl restart localdisplay.service
```

Neruš vendor službu ani ostatní drop-iny. Uživatelský odinstalátor odmítne odstranit aplikaci, dokud vidí aktivní drop-in MediaKiosk. Vygenerovaný klient je snímek původního skriptu: po aktualizaci moOde nebo změně jeho lokální zobrazovací konfigurace porovnej zdroj s uloženým originálem a připrav nový profil. Nepředpokládá se automatické přepsání spravovaného profilu.

Na holém X11 aplikace používá frameless okna s explicitní geometrií. Bez EWMH window manageru cílení používá `windowfocus`/`getwindowfocus`, umístění `windowmove`/`windowsize` a parkování `windowunmap`; při návratu se stejné okno znovu mapuje. Tato cesta má automatické testy s nahrazenými X11 příkazy, skutečné X11/QtWebEngine na Raspberry Pi čeká na akceptaci.

Referenční upstream: [služba localdisplay](https://github.com/moode-player/moode/blob/develop/lib/systemd/system/localdisplay.service), [xinitrc.default](https://github.com/moode-player/moode/blob/develop/home/xinitrc.default). Pro parametry konkrétní instalace je autoritou dodaný výpis, včetně jejího `-- -nocursor`.

## Volitelný XDG autostart pro PC s desktopem

Až po ručním ověření v grafické relaci:

```sh
/usr/bin/python3 deploy/manage.py enable-autostart
```

Vznikne `$XDG_CONFIG_HOME/autostart/mediakiosk.desktop` (výchozí `~/.config/autostart/mediakiosk.desktop`). Aplikaci spustí příští grafické přihlášení se skutečným DISPLAY/Wayland prostředím. Nezakládá se systémová služba ani nová grafická relace; není nutné přenášet prostředí přes user systemd. Relace musí podporovat XDG autostart; na ručně sestaveném Labwc je třeba ověřit, že jeho session launcher XDG autostart skutečně provádí. Samotný Labwc konfigurátor se tímto nástrojem neupravuje.

Správce relace:

- odmítá root a start bez DISPLAY/WAYLAND_DISPLAY;
- drží zámek jedné relace uživatele (používej launcher, nespouštěj vedle něj přímo `main.py`);
- po pádu čeká 2, 4, 8 a 10 sekund; pátý pád během 60 sekund ukončí restarty;
- po normálním ukončení ani chybě konfigurace (kód 2) nerestartuje;
- při zastavení pošle SIGTERM skupině GUI/procesů, čeká nejvýše 5 sekund a zbývající procesy ukončí SIGKILL;
- neobnovuje hlasitost ani nepřepíná obsah na TV při novém spuštění.

```sh
~/.local/bin/mediakiosk --status
~/.local/bin/mediakiosk --stop
/usr/bin/python3 deploy/manage.py disable-autostart
```

`--stop` lze použít i z SSH stejného uživatele. Bez XDG_RUNTIME_DIR používá správce zámek v uživatelském state adresáři; při SSH do běžící desktopové relace použij její XDG_RUNTIME_DIR, pokud jej SSH nepřevzalo. Ovládání používá souborový zámek a požadavek s identifikátorem konkrétní relace, nikoli socket, shell nebo zasílání signálu PID z neověřeného souboru.

Bezpečný návrat k moOde: vypni autostart kiosku, ukonči jej, pak spusť původní lokální prohlížeč stejným nastavením/nástrojem moOde, kterým byl při instalaci ručně vypnut. Jeho původní stav si před pokusem zaznamenej. Názvy služeb se liší podle instalace; kiosk žádnou z nich nevypíná a nesmí se ukončovat compositor nebo celá grafická relace.

## Logy, záloha a odinstalace

Logy launcheru a stdout/stderr GUI: `$XDG_STATE_HOME/mediakiosk/session.log` (výchozí `~/.local/state/mediakiosk/session.log`), maximálně 2 MiB + tři rotované soubory. Přímé spuštění `main.py` loguje do terminálu. U libovolných externích aplikací se zatím uchovává stav a návratový kód, jejich stdout/stderr se nearchivují.

Před zálohou aplikaci ukonči. Zálohuj samostatně:

- konfiguraci: `$XDG_CONFIG_HOME/mediakiosk/config.json`;
- browser profil: `$XDG_DATA_HOME/mediakiosk/browser`;
- případné vlastní profily externích prohlížečů podle jejich argumentů;
- vlastní udev pravidla a zvolené ALSA/CEC/displejové nastavení.

Výchozí XDG cesty jsou `~/.config`, `~/.local/share` a `~/.local/state`. Při obnově zapisuj profil pouze do zastaveného kiosku. Záloha browser profilu obsahuje přihlášení, patří tedy jen příslušnému uživateli.

```sh
/usr/bin/python3 deploy/manage.py uninstall
```

Odinstalátor ukončí relaci, odstraní vlastní autostart, launcher a instalační adresář. Zachová konfiguraci, přihlášení i logy. Systémové balíčky, skupiny a výslovně instalovaná udev pravidla ponechá, protože mohou být sdílené. Nepotřebné `70-mediakiosk-uinput.rules`/vlastní encoder pravidlo případně odstraň samostatně přes sudo, odeber příslušné členství ve skupině a znovu se přihlas. Nemaž pravidla ostatních zařízení ani balíčky používané moOde.

## Pád při startu: nepřístupné /dev/uinput

Potvrzený výpis z moOde ukázal pád při konstrukci `InputManager`: `evdev.uinput.UInputError: "/dev/uinput" cannot be opened for writing`. Verze 0.3.1 zachycovala pouze ImportError/OSError; UInputError je samostatná výjimka. Verze 0.3.2 ji zpracuje jako nedostupný virtuální vstup: hlavní okno pokračuje, virtuální ovladač zůstane vypnutý a ukazuje důvod. Regresní test ověřuje i skutečné vytvoření a zobrazení MainWindow s nahrazeným browser/GPU backendem; nepotvrzuje běh WebEngine na cílovém hardwaru.

Pro zpřístupnění virtuálního zařízení spusť na cílovém stroji **pod účtem tonda**, bez sudo před celým skriptem:

```sh
sh "$HOME/.local/lib/mediakiosk/deploy/setup-input.sh"
# Pokračuj jen pokud skript uspěl:
sudo systemctl restart localdisplay.service
```

Skript používá sudo pouze pro modul, vlastní udev pravidlo a cílenou skupinu. Restart systémové služby s `User=tonda` načte její nové doplňkové skupiny; pro ruční spouštění z původního SSH shellu je potřeba nové přihlášení. GUI nespouštěj jako root a neměň `/dev/uinput` na world-writable.

Jestli byl drop-in při předchozím návratu přejmenován na `.disabled`, restart zatím spustí původní Chromium. Obnov právě svůj zkontrolovaný drop-in podle sekce náhrady prohlížeče; původní `.xinitrc` se nepřepisuje. Pro aktualizaci na 0.3.2 spusť instalátor z nově rozbaleného balíčku; stávající klient i drop-in dál odkazují na stejný launcher, nemusí se znovu generovat.

Nefunkční dotyk v fallback Chromium nebyl těmito logy vysvětlen. Po opravě startu ověř fyzický dotyk v kiosku. Pokud nereaguje ani po restartu X relace, zjisti pod účtem tonda `DISPLAY=:0 xinput --list` a `DISPLAY=:0 xrandr --query`; bez tohoto důkazu neměň mapování ani nevypínej náhodná vstupní zařízení. Opakované `pgrep xinput` v journalu samo o sobě není chyba.

Zdroj typu výjimky: [python-evdev UInputError](https://python-evdev.readthedocs.io/en/stable/_modules/evdev/uinput.html); načítání skupin služby: [systemd.exec](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec).

## Displeje a HDMI hotplug

Ruční výběr TV připne konkrétní QScreen a jeho identitu. Signály změny geometrie aktualizují umístění stávajícího okna; jednou za sekundu se kontroluje původní výstup a čte `/sys/class/drm/card*-*/status` a EDID. Odpojení, zmizení původní obrazovky, změna dostupné EDID identity, nesprávné umístění nebo překrývající se displeje vrátí stejný obsah lokálně a uvolní vstupy. Jiný třetí monitor nenahradí vybranou TV. Návrat TV nezpůsobí automatický přesun zpět.

EDID hash je pouze interní identifikace fyzického displeje; neslouží jako uživatelské ovládání. Chybějící/nečitelná sysfs data sama o sobě nejsou důkazem odpojení. Stejná jména konektorů na více DRM kartách se nevyhodnocují jako jednoznačná. Wayland může poskytovat odlišná jména nebo skrývat fyzický výstup; tehdy je k dispozici jen důkaz QScreen a volitelně CEC. Reparenting webového widgetu a přesun cizích oken je stále nutné ověřit na cílovém compositoru.

Některá TV ve standby zachovává EDID/HPD a QScreen; pouhý hotplug pak vypnutí nepozná. Pro takový případ je k dispozici volitelné čtení CEC power status níže. TV, která nezpřístupní změnu přes Qt/DRM ani CEC, nemůže být spolehlivě detekována touto implementací.

## Panasonic Viera TV a HDMI-CEC

Nastavení → TV / CEC:

1. „Najít adaptéry“ vypíše `/dev/cecN`, neodesílá zapnutí ani přepnutí vstupu.
2. „Adaptér“ přečte schopnosti a adresy zvoleného adaptéru.
3. „Připravit“ výslovně nastaví adaptér jako CEC Playback s názvem MediaKiosk. Nedělej to na adaptéru spravovaném jinou aktivní aplikací.
4. „Zjistit TV“ požádá TV na logické adrese 0 o stav napájení, výrobce, CEC verzi a OSD jméno. Odpověď nebo konkrétní chyba se zobrazí v dialogu.
5. „Zapnout TV“ odešle Image View On, „Standby TV“ odešle Standby. Obě akce jsou pouze ruční, mají časový limit 8 sekund a samy nepřesunou obsah kiosku.

Samostatná stránka **Ovladač TV** nyní nabízí ruční Active Source pro skutečnou adresu kiosku a požadavek Set Stream Path pro zvolený HDMI zdroj. Tyto příkazy se neposílají při startu ani automatickém přepínání aplikací. **TV přesto může sama při Image View On změnit zdroj podle vlastního nastavení.** Před použitím to ověř na konkrétním Panasonic Viera modelu. Označení „FullHD plazma“ nestačí k potvrzení přítomnosti CEC/VIERA Link, podpory buzení nebo zachování HDMI ve standby. Chybějící `/dev/cecN` může znamenat nepodporovaný adaptér či ovladač; bez hardwaru se nesnažíme přidávat oprávnění naslepo. `cec-ctl` musí mít přístup k vybranému zařízení podle oprávnění distribuce, GUI nesmí běžet jako root.

Volba „Hlídání standby“ je standardně vypnutá. Zapni ji pouze po ověření, že zvolený CEC adaptér skutečně ovládá **vybraný TV výstup**. Při TV režimu se pak jednou za 10 s čte stav napájení. Potvrzené standby vyvolá lokální návrat, neodpovídající/neurčitý stav ne. Neodesílají se automatické povely napájení ani přípravy adaptéru. Opožděná odpověď z předchozí relace výstupu je ignorována.

## Hardwarový enkodér a bezpečná hlasitost

Podporovaný vstup je vyhrazené Linux evdev zařízení s relativní osou (výchozí REL_DIAL = 7) a tlačítkem (výchozí KEY_MUTE = 113). Surové GPIO kontakty vyžadují nejprve vhodný ovladač/Device Tree podle vybraného hardwaru; žádné piny ani overlay zatím nejsou předpokládány.

Nastavení → Enkodér: prázdné zařízení znamená vypnuto. Po výběru hardwaru zadej stabilní `/dev/input/by-id/...` nebo vlastní symlink, krok 1–10 %, REL/KEY kódy a případné obrácení směru. Vybrané zařízení se výhradně zachytí (`grab`), aby desktop paralelně neřídil jiný mixer. Proto nepoužívej běžnou klávesnici ani myš. Po odpojení se přístup zavře; opětovné otevření stejné cesty se zkouší každé 2 sekundy. Chybné/nepřístupné zařízení nezmění ALSA hlasitost.

Vzor `deploy/71-mediakiosk-encoder.rules.example` **se automaticky neinstaluje**. Až s konkrétním enkodérem zjisti přesné jméno pomocí `udevadm info --attribute-walk --name=/dev/input/eventN`, vytvoř cílenou skupinu/pravidlo a dej přístup pouze danému zařízení. Nepoužívej world-writable event zařízení ani plošné členství ve skupině input.

Enkodér volá stejný `AudioManager.adjust_volume` / `toggle_mute` jako GUI. Rychlé kroky se skládají s čekajícím požadavkem, příkazy respektují limit. Tlačítko reaguje jen na stisk, ignoruje autorepeat a filtruje odskoky 250 ms. SYN_DROPPED zahodí neplatné události do další synchronizace. Zavření kiosku zařízení uvolní.

Při startu, ztrátě mixeru ani jeho obnově se hlasitost automaticky nezapisuje. Chyba mixeru zahodí čekající změnu; obnova znovu jen čte. Překročení limitu jiným rendererem se ukáže jako konflikt, kiosk hodnotu automaticky nepřepisuje. Stále platí praktické ověření MPD/Bluetooth/Spotify Connect/AirPlay/webové audio. Pokud nemají společný nezávislý master, je nutné posoudit samostatný koncový hardwarový mixer/zesilovač. Tato implementace nemění audio routování moOde.

## Ověření a akceptace

```sh
/usr/bin/python3 -m unittest discover -s tests -v
/usr/bin/python3 -m compileall -q main.py mediakiosk deploy tests
sh -n deploy/install.sh deploy/setup-input.sh
```

Při přípravě 0.3.2 prošlo 49/49 testů, kontrola syntaxe Pythonu, `sh -n` a `git diff --check`. U sestaveného archivu byl ověřen SHA-256 a po rozbalení instalace, vytvoření autostartu a odinstalace v dočasném prefixu.

Automatické testy pokrývají čistou logiku, offscreen Qt, pomocné procesy a instalaci do dočasného prefixu. ALSA je při zkoušce obnovy nahrazena skutečně spuštěným testovacím `amixer` skriptem, nikoli fyzickým mixerem. Supervisor se testuje skutečným pomocným procesem bez GUI; výsledek nepotvrzuje akceptaci Qt WebEngine v grafické relaci. Čistý ARM64/PC systém, autostart při skutečném přihlášení, odpojení HDMI, Panasonic Viera CEC, enkodér a renderery jsou otevřené hardwarové testy v TODO.md.

Použité specifikace: [XDG autostart](https://specifications.freedesktop.org/autostart/latest/), [Desktop Entry Exec](https://specifications.freedesktop.org/desktop-entry/latest/exec-variables.html), [Qt QScreen](https://doc.qt.io/qt-6/qscreen.html), [Linux HDMI-CEC](https://kernel.org/doc/html/latest/admin-guide/media/cec.html).


## Dotyk po připojení TV (X11)

Připojení HDMI může rozšířit souřadnicovou plochu X11. Dotykový displej pak může mířit do celé plochy včetně TV. MediaKiosk nyní drží původní ovládací displej i při změně primárního monitoru a při změně rozložení obnoví vazbu jednoho rozpoznaného přímého dotykového zařízení na tento výstup. Používá asynchronní `xinput --map-to-output`, bez root a bez úprav konfigurace moOde. Relativní myš, touchpad ani virtuální dálkový ovladač se nemapují. Podrobnosti příkazu: [manuál xinput](https://manpages.debian.org/bookworm/xinput/xinput.1.en.html).

Pro Raspberry Pi Touch Display 2 10,1″ je součástí běžného startu profil
`11-0041 ili_v3` → `DSI-1-2`. Pokud je DSI ovládací displej (v ověřené
konfiguraci primární), funguje automaticky i při startu s HDMI; není nutná
ruční volba ani nový konfigurační soubor. Jiná explicitní volba ovládacího
displeje má nadále přednost. Bez zvoleného vlastního profilu rozložení a rotaci připravuje moOde.
Volitelný profil MediaKiosku popsaný níže nastaví DSI 1920 × 1200,
`left` (270°), a HDMI 1920 × 1080 napravo.

Vlastní launcher spustí GUI až za původní přípravou výstupů v generovaném
moOde klientu. Po inicializaci Qt/Xorg pak asynchronně provede v tomto pořadí:

```bash
xinput set-prop "11-0041 ili_v3" "libinput Calibration Matrix" 1 0 0 0 1 0 0 0 1
xinput --map-to-output "11-0041 ili_v3" DSI-1-2
```

Používá prostředí aktuální X relace, nikoli pevné `DISPLAY` či číselné ID.
Reset kalibrace odstraní duplicitní rotaci; `map-to-output` vypočte vazbu podle
aktuálního RandR výstupu včetně jeho rotace. Při změně geometrie nebo
připojení/odpojení HDMI se zopakuje celá dvojice. Chyba resetu zabrání
navazujícímu mapování a při dalším cyklu se pokus obnoví. Nepřítomnost zařízení,
chybějící `xinput` ani chyba příkazu nezastaví aplikaci; každý příkaz má časový
limit 1,5 s. Úspěch resetu i mapování a chyby se zapisují do `session.log`
(spravovaná instance: `state/mediakiosk/session.log`, běžná instalace: cesta níže).
Opakovaná instalace pouze aktualizuje kód a závislost `xinput`; nezapisuje
žádné další Xorg záznamy ani neupravuje systémové `.xinitrc`.

Akceptace na Pi po aktualizaci a restartu:

- S připojenou TV ověř hlavní okno na DSI a vedlejší okno na HDMI.
- Na DSI vyzkoušej všechny čtyři rohy, střed a tahy po celé ploše;
  žádný dotyk nesmí zasáhnout HDMI.
- Odpoj a znovu připoj HDMI, zopakuj dotykový test a zkontroluj log mapování.
- Restartuj bez TV a ověř stejnou orientaci i úplný rozsah dotyku.
- Zopakuj instalaci, restartuj a zopakuj test s TV; konfigurace musí přetrvat.

Ruční dvojici příkazů uživatel prakticky ověřil. Automatizovaná integrace
vyžaduje výše uvedenou fyzickou akceptaci; místní testy ji nenahrazují.

Na cíli doplň balíček `sudo apt-get install xinput` nebo znovu spusť instalátor. V Nastavení → Displeje vyber jméno malého displeje jako **Ovládací displej** a restartuj kiosk. Při automatickém výběru lze dotykový výstup bezpečně určit, pokud kiosk startuje pouze s malým displejem; tuto volbu pak drží i po připojení TV. Při startu s více displeji bez explicitní volby se mapování nemění, s výjimkou výše popsaného ovládacího výstupu `DSI-1-2`. Totéž platí, pokud je nalezeno více dotykových zařízení.

Ověření na zařízení: klepni do všech čtyř rohů a na tlačítka Nastavení/hlasitosti; připoj TV bez stisku TV → a zopakuj test; potom TV odpoj a znovu připoj. Ověř také start s oběma připojenými displeji. Výsledek této fyzické zkoušky není nahrazen automatickými testy.

Pokud dotyk dál nefunguje, pod účtem grafické relace pořiď výstupy před připojením i po něm:

```sh
DISPLAY=:0 xrandr --query
DISPLAY=:0 xinput --list --long
# Pro ID skutečného dotykového zařízení z předchozího výpisu:
DISPLAY=:0 xinput --list-props ID
journalctl -u localdisplay.service -b --no-pager -n 100
```

Mapování se vztahuje pouze na X11. V nativním Waylandu je vazba vstupu na výstup záležitostí compositoru. Chyby detekce a mapování jsou v `~/.local/state/mediakiosk/session.log`; žádné zařízení se automaticky nezakazuje. Pokud ovládací displej zmizí, dotyk se nepřesměruje na náhradní TV.


## DRM / Widevine pro vestavěný prohlížeč

Qt WebEngine podporuje systémový Widevine CDM, ale sám jej nedodává. Pro běžné DRM streamy je navíc potřeba sestavení Qt WebEngine s kodeky H.264/AAC. [Dokumentace Qt](https://doc.qt.io/qtforpython-6.8/overviews/qtwebengine-features.html). Raspberry Pi poskytuje balíček `libwidevinecdm0` ve svém [repozitáři](https://archive.raspberrypi.com/debian/pool/main/w/widevine/); dostupnost a vhodnou verzi určuje repozitář a architektura konkrétního cíle.

```sh
# Místní instalace / aktualizace:
./deploy/install.sh --with-drm
# Ze zdrojového checkoutu přes SSH:
./deploy/install.sh --remote tonda@raspberrypi.local --with-drm
# Máš-li již závislosti a CDM:
./deploy/install.sh --with-drm --skip-deps
```

Použij běžný účet a před aktualizací ukonči kiosk. Instalátor požádá apt o `libwidevinecdm0` pro aktuální architekturu; nepřidává cizí repozitáře a nestahuje knihovny z neověřených webů. Pokud balíček v repozitářích cíle není, instalace s `--with-drm` skončí chybou apt. U PC lze využít vlastní platnou systémovou instalaci Widevine, například z Chrome, a instalovat bez `--with-drm`.

Před importem Qt WebEngine se vyhledávají soubory balíčku pomocí `dpkg-query` a známá umístění v `/opt/WidevineCdm`, `/opt/google/chrome/WidevineCdm` a `/usr/lib/chromium*`. Načte se pouze knihovna se shodnou ELF architekturou jako běžící Python. Kontrola ELF potvrzuje jen architekturu, nikoli kompatibilitu CDM nebo úspěšné načtení. Cestu lze přepsat v Nastavení → DRM; musí vést přímo na důvěryhodnou `libwidevinecdm.so`. Po uložení restartuj kiosk. Bez vlastního nastavení se respektuje také `--widevine-path` v `QTWEBENGINE_CHROMIUM_FLAGS`. Nalezená cesta nebo chyba se vypíše do session logu. Nalezení knihovny neznamená úspěšné přehrání.

V horní liště webové aplikace otevři **DRM**. Lokální test nepřistupuje k licenci ani k účtu služby: zobrazí podporu H.264/AAC a požádá EME o Widevine s těmito kodeky, poté zkusí vytvořit CDM. `NotSupportedError` může znamenat chybějící či nekompatibilní CDM nebo chybějící kodeky. Samotné doplnění knihovny kodeky do Qt nepřidá.

Pro akceptaci přehraj chráněný titul v požadované službě na skutečném Raspberry Pi a TV a ověř zvuk, přihlášení a případná omezení výstupu/HDCP. Dostupnost licence a podpora konkrétní služby nejsou výsledkem testu EME potvrzené. Pokud služba tento prohlížeč odmítá, použij podporovaný externí Chromium/Chrome se samostatným profilem podle README. Přepnutí na TV zůstává ruční.


## Samostatný ovladač TV

Tlačítko **Ovladač TV** v dolní liště otevře samostatnou dotykovou stránku, dostupnou i při uspané TV a bez virtuálního vstupu `/dev/uinput`. Používá CEC adaptér z Nastavení → TV / CEC; případně jej lze pro aktuální ovládání zvolit přímo na stránce. Trvalou volbu ulož v Nastavení. Hlasitost na této stránce ovládá TV, zatímco pravý MASTER panel stále ovládá ALSA.

- **Probudit TV** nastaví adaptér jako Playback a pošle Image View On, Text View On a jednoznačné tlačítko Power On Function (včetně uvolnění). Nepoužívá přepínač Power Toggle a nevybírá vstup. Po 4 sekundách požádá o stav TV. Pouze odpověď On se zobrazí jako potvrzené probuzení; standby, timeout a chybějící odpověď jsou rozlišeny ve výpisu. Velmi pomalá TV může vyžadovat pozdější ruční „Zjistit stav“.
- **HDMI kiosku** nejprve přečte skutečnou Physical Address vybraného adaptéru a pak ji oznámí jako Active Source. Neoznamuje cizí HDMI port jako vlastní. Neznámá či neplatná adresa odeslání zablokuje.
- **Přepnout HDMI** odešle Set Stream Path. Výchozí HDMI 1–4 odpovídají obvyklým adresám 1.0.0.0 až 4.0.0.0; při zapojení přes receiver/switch lze ve stejném poli zadat skutečnou adresu, například 2.1.0.0. Podpora takového požadavku od přehrávacího zařízení se liší podle TV. Odeslání není potvrzením přepnutí.
- **Nabídka vstupů TV**, šipky a OK poskytují alternativu k přímé volbě. Menu, Zpět, TV hlasitost a Mute fungují podle podpory televizoru. Každý stisk posílá také uvolnění klávesy.

Při otevření ovladače je pozastaveno automatické hlídání standby, aby při ručním probouzení nevynucovalo návrat obsahu. CEC ovladač sám nikdy nepřesouvá obsah mezi monitory. Přípravu Playback používej pouze na adaptéru vyhrazeném kiosku.

Pokud TV stále nejde probudit, zkontroluj v jejím menu povolení HDMI-CEC/VIERA Link a případné probouzení přes HDMI. Model „Panasonic Viera FullHD plazma“ bez přesného označení neumožňuje potvrdit konkrétní nastavení. Pokud TV ve standby odpojí CEC/HDMI nebo adaptér ztratí platnou Physical Address, samotný nový povel to nemusí vyřešit. Pro další diagnostiku zkopíruj výpis po probuzení a po „Diagnostika adaptéru“ a uveď model TV.

Příkazy vycházejí z [v4l-utils cec-ctl](https://manpages.debian.org/testing/v4l-utils/cec-ctl.1.en.html) a [Linux CEC zpráv](https://github.com/torvalds/linux/blob/master/include/uapi/linux/cec-funcs.h). Automatické testy ověřují sestavení příkazů a posloupnost probuzení → ověření na pomocném procesu; nenahrazují fyzické probuzení ani přepnutí vstupu.


## Systémový boot splash (Plymouth)

Pro systémovou úvodní obrazovku před startem X11 použij volitelný krok instalátoru:

```sh
./deploy/install.sh --boot-splash
./deploy/install.sh --remote tonda@raspberrypi.local --boot-splash --reboot
# Lze kombinovat také s --with-drm a --autostart pro desktop.
```

Instalátor doplní `plymouth`, `plymouth-themes` a `initramfs-tools`. S `--skip-deps` musí být tyto balíčky již přítomné. Vygeneruje PNG pomocí stejného kreslení jako start aplikace a prázdná TV. Systémový krok vyžádá sudo; přes SSH běží až po instalaci aplikace v samostatném terminálu. Žádné skutečné nasazení ani restart nejsou ověřené lokálními testy.

Podporovaný cíl má `/boot/firmware/cmdline.txt` (nebo starší `/boot/cmdline.txt`), `config.txt` a existující firmware `initramfs*`. Pokud jako na ověřovaném moOde chybí `auto_initramfs=1`, lze ho při instalaci splashe doplnit: vyžaduje se standardní 64bit konfigurace, standardní kernel8/kernel_2712 a existující odpovídající initramfs pro každý přítomný kernel. Vlastní kernel, include a explicitní initramfs se automaticky nepřepisují. Pokud předpoklady chybějí, krok skončí s konkrétním důvodem před změnou boot konfigurace. Nemění kernel, DTB ani overlaye. Případné zapnutí `auto_initramfs=1` přidá jako označený blok `[all]` na konec config.txt až po úspěšném sestavení a kontrole obsahu firmware obrazů. Config.txt se zálohuje i obnovuje společně s cmdline. U nestandardního staršího moOde je potřeba ověřit jeho boot konfiguraci; tento postup není automatický instalátor GRUB na PC.

Do jednořádkového cmdline přidá `quiet splash plymouth.ignore-serial-consoles`. Zachovává root zařízení, serial konzoli i ostatní parametry. Téma se uloží do `/usr/share/plymouth/themes/mediakiosk`, výběr do `/etc/plymouth/plymouthd.conf`. Vychází z instalovaného distro tématu `script`, včetně obsluhy hesel, zpráv a klávesnice. Neznámou podobu skriptu odmítne. Provede `update-initramfs -u -k all` a pomocí `lsinitramfs` ověří přítomnost tématu ve firmware obrazech. Pokud distribuční hook téma do boot oddílu nepřenese, změny souborů vrátí a znovu sestaví původní initramfs. Pokud selže i tato obnova, vypíše důvod a instalátor neprovede požadovaný reboot.

První záloha zůstává v `/var/lib/mediakiosk/boot-splash/backup.json`. Opakované zapnutí s nezměněným nastavením ji nepřepisuje, ale obnoví téma a znovu sestaví initramfs. Pokud distribuce používá `update-alternatives default.plymouth`, nastaví se i tato volba a při obnově se vrátí původní režim a téma. `ShowDelay=0` odstraní prodlevu zobrazení; konfliktní `nosplash` a `plymouth.enable=0` se při explicitním zapnutí odstraní. Pro návrat spusť jako běžný uživatel:

```sh
/usr/bin/python3 ~/.local/lib/mediakiosk/deploy/boot-splash.py restore
```

Obnova vyžádá sudo, vrátí původní cmdline a Plymouth konfiguraci, znovu sestaví initramfs a odstraní vlastní téma. Jestliže byly chráněné soubory mezitím změněny jinak, automatická obnova odmítne přepsání; porovnej je se zálohou. Po selhání sestavení initramfs záloha zůstává a obnovu lze opakovat. Odinstalování samotné uživatelské aplikace systémový splash neodstraní; nejprve proveď tuto obnovu.

Plymouth zobrazuje motiv od inicializace grafického výstupu v Linuxu. Nenahrazuje nejčasnější obraz firmware/bootloaderu a neslibuje překrytí všech servisních chyb. Při prvním fyzickém ověření zkontroluj boot na malém displeji s TV i bez TV, případné výzvy a následný přechod do kiosku. Zdroj požadavků na boot parametry a initramfs: [dokumentace Raspberry Pi](https://www.raspberrypi.com/documentation/computers/configuration.html).


## Napájení z lišty

Tlačítko **⏻** nabídne restart a vypnutí počítače. Hlavní dotyková tlačítka mají minimální výšku 84 px, tlačítko Zpět a potvrzovací volby 72 px. Ukončení samotného kiosku bylo z nabídky odstraněno. Restart a vypnutí vyžadují potvrzení a používají `sudo -n /usr/bin/systemctl --no-ask-password reboot` nebo `poweroff`; bez oprávnění se zobrazí skutečná chyba. Ukončení kiosku není vypnutí počítače: v moOde profilu může pokračovat původní Chromium.

Pro relaci bez desktopové autorizace lze při vzdálené instalaci povolit omezené pravidlo:

```sh
./deploy/install.sh --remote tonda@raspberrypi.local --boot-splash --power-controls --reboot
```

Volba `--power-controls` doplní sudo a nainstaluje přesné sudoers pravidlo pro UID instalujícího účtu. Povolí pouze dva uvedené příkazy systemctl, bez shellu, libovolných argumentů nebo --force. Oprávnění platí pro všechny procesy tohoto účtu, nikoli jen GUI. GUI neběží jako root. Pravidlo lze na cíli odebrat:

```sh
/usr/bin/python3 ~/.local/lib/mediakiosk/deploy/setup-power.py --remove
```

Pokud splash stále není vidět, po restartu na cíli spusť a pošli kompletní výstup:

```sh
/usr/bin/python3 ~/.local/lib/mediakiosk/deploy/boot-splash.py status
```

Výpis ukáže skutečné `/proc/cmdline`, nastavení Plymouth, distribuční volbu tématu a stav/journal služby pro aktuální boot. Čtení journalu může být omezené oprávněními; pak lze stejný příkaz spustit přes sudo. Bez tohoto výpisu není potvrzená příčina neviditelného splashe na konkrétním moOde.

Na cíli uživatel doložil moOde bez auto_initramfs a existující initramfs8/initramfs_2712 pro kernely rpt-rpi-v8 a rpt-rpi-2712. Samotné obrazy na disku neznamenají, že je firmware načítá. Hláška Qt o registraci io.snapcraft není chyba, na které se boot-splash krok ve zveřejněném výpisu zastavil. moOde může config.txt při vlastní změně nastavení přegenerovat; v takovém případě nejprve porovnej původní zálohu, automatická obnova odmítá přepsat cizí změny.


### Zachování splashe při aktualizaci a více displejích

Běžná aktualizace instalátorem nyní automaticky zavolá `boot-splash.py refresh`, i když příkaz neobsahuje `--boot-splash`. Pokud systémový splash nikdy zapnutý nebyl, nic neaktivuje a nepotřebuje sudo. Pokud zapnutý je, obnoví jeho téma a initramfs a zachová první zálohu pro odinstalaci. Při SSH instalaci tento krok běží v samostatném terminálu po přenosu; vnitřní instalace přes stdin jej odloží. Sudo pro tuto obnovu může požadovat heslo. Chyba zabrání plánovanému rebootu. Při selhání aktualizace se vrací poslední instalované soubory a téma, nikoli původní stav před prvním zapnutím splashe.

Uživatel potvrdil zobrazení boot splashe, ale s připojenou TV byl na obou displejích posunutý a oříznutý. Původní kombinace největších rozměrů a posunů výstupů se nahrazuje výpočtem podle jednotlivých displejů. Motiv používá společný střed Plymouth ploch, velikost omezenou nejmenší šířkou/výškou a 8% okraje z každé strany. Přepočítá se při změně rozměrů a během heslového dialogu se skryje, aby nepřekrýval systémovou výzvu. Výpočet vychází z [implementace Plymouth sprite oken](https://raw.githubusercontent.com/endlessm/plymouth/master/src/plugins/splash/script/script-lib-sprite.c).

Testovací prostředí prověřuje geometrii pro současné displeje 1920×1080 a 1024×600, následnou změnu na 800×480 a odpojení TV. Není to fyzický boot test Plymouth na Pi; ten je potřeba po aktualizaci zopakovat s oběma výstupy. Pokud samotné moOde nebo jiný systémový nástroj přegeneruje config.txt, ochrana před přepsáním cizích změn zůstává aktivní a vypíše důvod. V takovém případě se aktualizace nemá označit jako hotová bez vyřešení boot nastavení.


### Probliknutí textového loginu po splashi

Při aktualizaci splashe instalátor zkontroluje efektivní `localdisplay.service`. Pokud spouští samostatný `/usr/bin/xinit` a nevyžaduje `getty@tty1.service`, přidá do zálohovaného cmdline `systemd.mask=getty@tty1.service` a `vt.global_cursor_default=0`. Tím při následujícím bootu vynechá přihlašovací prompt tty1 a skryje konzolový kurzor. SSH, serial konzole, ostatní tty i kernelové parametry konzole zůstávají zachované. Neprovádí `systemctl stop` ani restart aktuální grafické relace. Na desktopovém systému či při neověřeném startu X přes getty tento krok nepoužije.

Použitý parametr maskuje pouze uvedenou službu po dobu daného bootu: [systemd-debug-generator](https://www.freedesktop.org/software/systemd/man/latest/systemd-debug-generator.html). Vrácení původního cmdline přes `boot-splash.py restore` změnu odstraní pro následující boot. Při ručním návratu pouze loginu odeber z cmdline právě `systemd.mask=getty@tty1.service`; nejprve porovnej zálohu. Fyzický přechod splash → kiosk je po aktualizaci stále potřeba ověřit na zařízení.


### Dřívější ověření přes login1 a stavové texty při bootu

`setup-power.py` nyní po instalaci pravidla dotáže `CanReboot` i `CanPowerOff`. Instalace se označí jako úspěšná pouze při odpovědi `yes` pro obě akce. Dotazy nic nevypínají ani nerestartují. GUI volá přímo tutéž službu login1 a nevyužívá alternativní cesty systemctl. Existující pravidlo se při další instalaci automaticky obnoví a ověří; pokud ještě nainstalované není, použij výslovně `--power-controls`.

```sh
./deploy/install.sh --remote tonda@192.168.100.102 --power-controls --reboot
# Pouze kontrola existující autorizace na cíli (bez změny pravidla):
/usr/bin/python3 ~/.local/lib/mediakiosk/deploy/setup-power.py --check
```

Jestliže instalátor skončí na ověření práv, nepoužije plánovaný reboot a vypíše skutečný důvod. Výpis kontroly je potřeba uchovat pro další diagnostiku; samotná existence pravidla nepotvrzuje jeho účinnost. Oprávnění musí patřit účtu, pod kterým skutečně běží kiosk.

Uživatel upřesnil, že při bootu vidí spíše náběhové stavové texty služeb než login. Pro samostatný moOde xinit se proto do zálohovaného cmdline nově nastavuje `systemd.show_status=false`; potlačení getty samo tento výpis neřeší. Parametr nemění journal, SSH ani sériovou konzoli. Přímý výstup konkrétní služby na tty může vyžadovat další diagnostiku. [Dokumentace systemd ShowStatus](https://www.freedesktop.org/software/systemd/man/255/init.html).


### Napájení na moOde bez dostupného login1 (aktuální cesta)

Po selhání dotazu CanReboot na cílovém moOde byla cesta přes login1 nahrazena dvěma přesnými sudoers příkazy. GUI nyní volá `sudo -n /usr/bin/systemctl --no-ask-password reboot` nebo `poweroff`. GUI zůstává pod běžným účtem. Nevyžaduje se login1, polkit pravidlo ani interaktivní heslo při stisku tlačítka. Příčina nedostupnosti login1 na konkrétním cíli není samotným návratovým kódem potvrzená.

Instalátor vygeneruje `/etc/sudoers.d/mediakiosk-power-UID` s numerickým UID a přesnými argumenty obou příkazů, zkontroluje syntax přes `visudo -cf` a nainstaluje ho jako root:root s oprávněním 0440. Pak jako kiosk uživatel ověří oba příkazy pouze pomocí `sudo -n -l -- …`, tedy bez provedení rebootu či vypnutí. Chyba obsahuje skutečný stderr. Po úspěchu odstraní staré vlastní polkit pravidlo. `--refresh` rozpozná i starou polkit instalaci a převede ji na tuto cestu; `--remove` odstraní obě vlastní pravidla. Přístup do chráněných adresářů se kontroluje přes sudo, jejich oprávnění se nemění.

```sh
./deploy/install.sh --remote tonda@192.168.100.102 --power-controls --reboot
# Pouze nedestruktivní kontrola na cíli:
/usr/bin/python3 ~/.local/lib/mediakiosk/deploy/setup-power.py --check
```

Syntaktická kontrola pravidla a lokální testy nenahrazují skutečné ověření tlačítek na Pi. [Dokumentace sudo](https://www.sudo.ws/docs/man/sudo.man/) vysvětluje režim `-l` pro výpis oprávnění bez vykonání cílového příkazu.


### Přechod z Plymouth do pomaleji startujícího X

Uživatel i po potlačení stavových výpisů vidí text „boot stage final“. Přesný zdroj této konkrétní zprávy nebyl na cíli potvrzen. Pro ověřený samostatný moOde xinit se nově nastavuje standardní ukončení Plymouth s `--retain-splash`: daemon se ukončí, ale nevrátí obraz do textového režimu. Poslední snímek má zůstat do převzetí grafiky X serverem. [Dokumentace Plymouth](https://manpages.debian.org/trixie/plymouth/plymouth.1.en.html).

Instalátor čte efektivní ExecStart služby plymouth-quit a přijme pouze standardní příkaz `plymouth quit`. Přidá vlastní `/etc/systemd/system/plymouth-quit.service.d/90-mediakiosk.conf`, zachová vendor pořadí služeb a obnoví konfiguraci přes daemon-reload. Nic nezdržuje pomocí sleep, nepřidává čekání na X a nemění startovací skripty moOde. Drop-in se zahrnuje do první zálohy i kontroly změn a při restore se vrací/odstraňuje. Při chybě aktualizace zůstane předchozí funkční drop-in. Existující nespravovaný soubor stejného jména se nepřepíše.

Aktualizace stávající instalace opět stačí běžným příkazem s `--reboot`; už zapnutý splash se automaticky obnovuje. Fyzický přechod s pomalým startem X stále vyžaduje ověření. Pokud text přesto problikne, pošli výstup `boot-splash.py status`, který nyní obsahuje i logy plymouth-quit/localdisplay a efektivní definice obou služeb. Podle něj lze odlišit předčasný quit, přepnutí VT a přímý textový výstup konkrétní služby.


## Virtuální klávesnice a chyba vstupního zařízení

Funkční dotyk není potvrzením funkční virtuální klávesnice: ta potřebuje `/dev/uinput`, modul uinput a oprávnění účtu grafické služby. Přípravu lze spustit přímo z checkoutu i vzdáleně:

```sh
./deploy/install.sh --remote tonda@192.168.100.102 --input-controls --reboot
```

Volba spustí na cíli existující setup-input.sh v terminálu se sudo. Pravidlo udělí přístup pouze k `/dev/uinput` skupině mediakiosk-input, přidá instalující účet a nově uloží načítání modulu do `/etc/modules-load.d/mediakiosk-uinput.conf`. Po načtení modulu a udev pravidel čeká na dokončení udev a zkontroluje existenci znakového zařízení. Nepřidává účet do obecné skupiny input ani nepovoluje čtení všech event zařízení. Členství ve skupině se do již běžící služby nepřenese; potřebuje restart localdisplay.service nebo reboot.

Uživatel potvrdil funkční restart/vypnutí z GUI, dotyk s připojenou TV a hlasitost. Přesná chyba klávesnice „input device“ zatím není známá. Pokud příprava nepomůže, pošli kompletní chybu a výstupy `ls -l /dev/uinput`, `id` a `journalctl -u localdisplay.service -b --no-pager -n 60`. Pro kontrolu skupin skutečného běžícího procesu je autoritou `/proc/PID/status`, nikoli pouze členství nového SSH shellu. Zkouška konkrétní klávesy při TV přehrávání zůstává fyzickou akceptací.


### Dotyk virtuální klávesnice a touchpadu

Po opravě zápisu do uinput uživatel hlásí funkční mezerník/šipky, ale ne písmena a touchpad. Příčina na fyzickém cíli zatím není plně ověřená. Virtuální vstup nyní hlásí jen běžné klávesové/multimediální kódy a levé/pravé/prostřední tlačítko myši; nepředstírá současně herní ovladač, stylus ani dotykový displej pomocí všech BTN kódů.

Klávesy dostaly přímou obsluhu TouchBegin/TouchEnd/TouchCancel místo spoléhání pouze na syntetizované události myši při současné změně X fokusu. Zachovává se uvolnění klávesy i zrušení dotyku a opakování při držení. Touchpad navíc zpracuje krátké klepnutí jako levý klik; dvouprsté posuny se skládají i z malých pohybů. Jednoprstý pohyb zůstává relativní. Samostatná tlačítka myši a přepínač pro drag zůstávají dostupné.

Ověření na Pi: přesuň prohlížeč na TV, touchpadem vyber textové pole a zkontroluj kurzor. Pak otestuj písmena, Shift a Backspace. Bez aktivního textového pole může přehrávač přijímat mezerník a šipky jen jako zkratky přehrávání; to samo nepotvrzuje selhání písmen. Automatické testy ověřují nativní dotykové události kláves, jejich uvolnění/cancel, pohyb a klik touchpadu, skládání scrollu a deklarované uinput schopnosti. Nejde o fyzickou akceptaci dotyku a X fokusu na TV.


## Viditelný kurzor a přímé ovládání webového videa

X server v původním moOde profilu startoval s `-nocursor`. Tuto globální volbu nelze vyřešit pouze změnou Qt widgetu. Pro existující spravovaný profil použij `--show-cursor`; přes SSH jde o samostatný krok s terminálem a sudo po instalaci zdrojů. Helper `setup-cursor.py` upraví pouze `localdisplay.service.d/90-mediakiosk.conf` s identifikačním komentářem MediaKiosk a známým xinit ExecStart, zachová ostatní argumenty a provede daemon-reload. Záloha je `/var/lib/mediakiosk/cursor.json`; volba helperu `restore` vrátí původní drop-in, pokud se mezitím nezměnil. Kiosk ani X se během tohoto kroku neukončuje; změna se projeví po restartu X/zařízení. Nově generované profily už -nocursor nepřebírají. Ostatní správci grafické relace a vendor unit se nepřepisují.

Touchpad pamatuje vlastní pozici na ověřeném TV okně. Fyzický dotyk na malém displeji ji neresetuje doprostřed TV při každém pohybu. Kliky a scroll zůstávají přes uinput; pohyb používá ověřené a ohraničené souřadnice cílového X okna. Bez potvrzeného fokusu se vstup neodešle.

Multimediální panel pro vestavěné weby už nespoléhá na přijetí systémových media kláves. Prohledá stránku i její podřízené rámce, vybere připravené médium s prioritou aktivního přehrávání a ovládá běžné HTML video/audio API. Play/Pause čeká na výsledek play(), Stop pozastaví a vrátí na začátek dostupného rozsahu, posun je ±10 s v rozsahu seekable. Chyba či nepotvrzený příkaz se zobrazí ve stavu ovladače. Další/předchozí využívá dostupné ovládací prvky YouTube; nepodporované přepnutí titulu v jiné službě se neoznačuje jako úspěch. Externí aplikace dál dostávají mediální KEY_* události.

Procházení rámců používá [QWebEngineFrame od Qt 6.8](https://doc.qt.io/qt-6.8/qwebengineframe.html), tedy i cílovou instalaci 6.8.2. Příkazy se posílají jen ručně pro právě vybranou aplikaci na TV; odložený příkaz se při změně aplikace nepředá staré stránce. Nezjišťují se klíče DRM ani obsah streamu. Fyzické ověření na YouTube/HBO je stále potřeba po aktualizaci.

## Správa a migrace přes AppSteward

### Systémové funkce při převodu

Manifest obsahuje také systémové akce. `system-status` vypíše inventář
uinput, pravidel, skupin aktuálního procesu, nástrojů, xinit/kurzor a
Plymouth souborů. Nepoužívá sudo, nevypisuje obsah konfigurace ani záloh.
Nečitelný stav hlásí jako `unknown`; přítomnost pravidla nepotvrzuje
účinná oprávnění nebo fyzickou funkci. Skupiny SSH procesu nemusejí být
stejné jako skupiny běžící grafické služby.

```sh
appsteward --instance "$HOME/apps/mediakiosk" action system-status
appsteward --instance "$HOME/apps/mediakiosk" action system-setup -- \
  --dependencies --with-drm --input-controls --power-controls --show-cursor --boot-splash --dry-run
```

Po kontrole plánu vynech `--dry-run` a ponech pouze požadované přepínače.
Žádný výběr znamená chybu; samotné `check`, instalace kandidáta ani agent
tyto systémové změny automaticky neprovádějí. Systémové akce spouštěj pod
kiosk účtem, nikoli přes sudo před celým AppStewardem. Pomocné skripty si
vyžádají zvýšení oprávnění pro jednotlivé kroky.

Na čistém stroji připrav závislosti před instalací kandidáta ze zdrojového
checkoutu dostupného na tom stroji:

```sh
appsteward --source /cesta/MediaKiosk try-action system-setup -- --dependencies
```

`system-setup` používá stejné balíčky a helpery jako původní instalátor,
ale nekopíruje další aplikaci do legacy prefixu ani nezapíná XDG autostart.
DRM znamená instalaci distribučního Widevine a ověření nativní knihovny,
nikoli potvrzení přehrávání služby. CEC nástroje poskytuje `v4l-utils`;
oprávnění konkrétního CEC adaptéru a konfigurace ALSA/displejů zůstávají
předmětem cílového ověření. Uinput vyžaduje novou grafickou relaci kvůli
skupinám, změna kurzoru restart X, splash nový boot. Akce žádný restart
neprovádí. Pravidla enkodéru zůstávají cílenou ruční přípravou podle
skutečného zařízení; nevytváří se plošný přístup k `/dev/input`.

Po aktualizaci kódu a před dalším spuštěním výslovně proveď:

```sh
appsteward --instance "$HOME/apps/mediakiosk" action system-refresh -- --dry-run
# Po kontrole:
appsteward --instance "$HOME/apps/mediakiosk" action system-refresh
```

Tato fáze zachovává chování původního instalátoru: obnoví pouze již
zapnuté napájení a boot splash, nezapíná je nově. Systémové soubory jsou
sdílené na stroji a neleží v `releases/`; běžný `rollback` je nevrací.
Při chybě se další kroky neprovedou, již hotové dílčí změny mohou zůstat.
Při selhání initramfs nerestartuj před kontrolou a opravou podle výpisu
boot helperu. Původní zálohy `/var/lib/mediakiosk/cursor.json` a
`/var/lib/mediakiosk/boot-splash/` se při migraci nepřesouvají ani nemažou.

Samostatný návrat systémových funkcí používá původní helpery:

```sh
appsteward --instance "$HOME/apps/mediakiosk" action system-restore -- cursor --dry-run
# Alternativně komponenta power nebo boot-splash. Po kontrole vynech --dry-run.
```

Vrácení kurzoru a splashe chrání původní helpery kontrolou změněných
souborů. Po přepnutí xinit profilu může stará záloha kurzoru záměrně
odmítnout automatickou obnovu; nejprve porovnej profil. Odstranění uinput
skupiny/pravidel a systémových balíčků zůstává ruční, protože mohou být
sdílené. Vypnutí/vynucený restart nepatří do kontroly nebo automatické
aktualizace: `reboot-schedule` výslovně plánuje restart za minutu,
`reboot-cancel` ruší plánované vypnutí přes `shutdown -c`.

Akce `make-launcher` a `moode-profile` zpřístupňují generátory popsané
níže; nic neaktivují. Stávající `.xinitrc`, příprava displejů/dotyku,
nastavení zvuku, profily externích prohlížečů a další vlastní zásahy se
při převodu nejprve inventarizují a zachovají. Změny neznámé zdrojům
se nepovažují za automaticky podporované.

AppSteward 0.3.0 nabízí pro systémové akce hodinový timeout a terminál.
Na vzdáleném cíli nejprve obnov wrapper přes `bootstrap`. TUI terminál
vyžádá podle manifestu; v CLI použij například:

```sh
appsteward --host user@host --instance /home/user/apps/mediakiosk --tty \
  action system-setup -- --input-controls
```

Systémové akce setup/refresh/restore vyžadují zastavený AppSteward
launcher dané instance. Původní legacy kiosk nebo jiné instance je třeba
posoudit zvlášť. Nový kód nepřepisuje lokální instalační manifest: u dříve
inicializovaných instancí porovnej a výslovně doplň sekci `actions` z nové
šablony; zachovej místní zdroj, politiku, prostředí a credentials. Stejně
zkontroluj místní ignorovaný `deploy/appsteward.json`, který má před
šablonou přednost. Nepoužívej opakovaný `init` k přepsání konfigurace.

Integrační příkazy jsou součástí MediaKiosku v `deploy/appsteward.py`.
AppSteward se instaluje samostatně ze svého projektu; integrace jej nestahuje
ani nekopíruje jeho implementaci. Existující instalátor lze dál použít pro
původní způsob nasazení. Manifest AppStewardu nevolá tento instalátor ani sudo:
systémové balíčky a oprávnění pro uinput, enkodér, CEC, napájení a Widevine
připrav podle příslušných sekcí tohoto dokumentu před instalací instance.

V checkoutu MediaKiosku vygeneruj veřejný manifest. `--repository` je Git zdroj
**dostupný z cílového stroje**; místní cesta funguje pouze na stroji, kde existuje.
Nasazuje se commitnutý obsah zvolené větve, nikoli necommitnuté změny checkoutu.
Projekt zatím nemá nakonfigurovaný Git remote, proto zde není vymyšlená URL:

```sh
/usr/bin/python3 deploy/appsteward.py manifest \
  --repository "$PWD" --branch main > /tmp/mediakiosk-application.json

appsteward --instance "$HOME/apps/mediakiosk" init /tmp/mediakiosk-application.json
appsteward --instance "$HOME/apps/mediakiosk" help
appsteward --instance "$HOME/apps/mediakiosk" install
appsteward --instance "$HOME/apps/mediakiosk" action catalog
```

Pro vzdálenou instalaci použij stejný manifest se zdrojem dostupným z cíle
s přepínači AppStewardu `--host UŽIVATEL@STROJ`, `--remote-wrapper ABSOLUTNÍ_CESTA`
a `--instance ABSOLUTNÍ_CESTA_NA_CÍLI`. Credentials případného soukromého Git
zdroje nastav u dané instance podle dokumentace AppStewardu. Profil MediaKiosku
nedeklaruje nepoužívané MQTT/HA tokeny; přihlášení do webových služeb zůstávají
v lokálním browser profilu.

Instance používá:

- `config/mediakiosk/config.json`: nastavení;
- `data/mediakiosk/browser/`: přihlášení a browser profil;
- `state/mediakiosk/session.log`: rotované logy supervisoru;
- `releases/`: oddělené checkouty spravované AppStewardem.

Při migraci nejprve zastav původní kiosk jeho původním launcherem a ověř
`--status`. Potom **zkopíruj** původní konfiguraci a profil do nové instance.
Například při výchozích XDG cestách a dosud prázdné instanci:

```sh
mkdir -p "$HOME/apps/mediakiosk/config/mediakiosk" "$HOME/apps/mediakiosk/data/mediakiosk"
cp -a "$HOME/.config/mediakiosk/config.json" "$HOME/apps/mediakiosk/config/mediakiosk/"
cp -a "$HOME/.local/share/mediakiosk/browser" "$HOME/apps/mediakiosk/data/mediakiosk/"
```

Pokud zdroj neexistuje, kopírování příslušné části vynech; nové nastavení vychází
z defaults. Existující cílová data nepřepisuj bez posouzení. Původní instalaci,
profil i konfiguraci ponech pro návrat. Externí prohlížeče mohou mít vlastní
profil mimo XDG adresáře; jejich argumenty v konfiguraci se automaticky nemění.

Po kopírování zkontroluj nastavení a spusť z existující grafické relace:

```sh
appsteward --instance "$HOME/apps/mediakiosk" action diagnostics
appsteward --instance "$HOME/apps/mediakiosk" run -- --windowed
# Pro kiosk fullscreen vynech --windowed.
```

`check`/`diagnostics` načtou konfiguraci, importují Qt Widgets, Qt WebEngine a
evdev, zkontrolují potřebné příkazy včetně `xset` a syntaxi Pythonu. Nevytvářejí
QApplication, neotvírají browser profil a nepotvrzují živé přehrávání, DRM,
ALSA zařízení ani uinput oprávnění. Chybějící závislost odmítne kandidátní
instalaci. Není tím potvrzena funkčnost zařízení.

Start, stav a zastavení používají stejný supervisor jako původní launcher:

```sh
appsteward --instance "$HOME/apps/mediakiosk" status
appsteward --instance "$HOME/apps/mediakiosk" app-status
appsteward --instance "$HOME/apps/mediakiosk" stop
```

`status` ukazuje stav instalace AppStewardu, `app-status` stav běžící relace.
`stop` je asynchronní požadavek; před aktualizací počkej, až `app-status` vypíše
`Neběží.` a původní `run` skončí. Runtime zámek má při `APP_INSTANCE` samostatné
jméno odvozené od absolutní cesty instance, nezávislé na revizi. Ovládání proto
musí používat stejnou instanci a stejné `XDG_RUNTIME_DIR` jako její grafická
relace. Původní launcher mimo AppSteward tuto instanci neovládá. Dvě instance
nespouštěj současně na stejných fyzických displejích a browser datech.

Aktualizace jsou ve výchozím stavu ruční:

```sh
appsteward --instance "$HOME/apps/mediakiosk" check-update
# Po zastavení dané instance:
appsteward --instance "$HOME/apps/mediakiosk" agent --once --apply
appsteward --instance "$HOME/apps/mediakiosk" rollback
```

Agent ani rollback nepřerušují běžící kiosk. Vedle zámku AppStewardu používají
kontrolu nečinnosti supervisoru; nečitelný či neplatný stav nepovolí přepnutí.
Po změně verze je nutný nový start. Trvale běžící kiosk neaktualizuje samotné
zapnutí timeru. Rollback mění kód, nikoli sdílená data a přihlášení.

Nativní aktivace nyní přebírá stabilní launcher automaticky; viz
[nativní převod](#nativní-převod-na-appsteward). Následující generátor je
nízkoúrovňová alternativa pro vlastní cestu mimo `releases/`:

```sh
/usr/bin/python3 deploy/appsteward.py launcher \
  --wrapper "$HOME/.local/bin/appsteward" \
  --instance "$HOME/apps/mediakiosk" \
  --output "$HOME/.local/bin/mediakiosk-appsteward"
```

Generátor odmítne existující výstup a nic neaktivuje. Na desktopu po ověření
změň `Exec` ve svém MediaKiosk autostartu na absolutní cestu tohoto launcheru;
nezapínej současně původní autostart. Na moOde bez desktopu použij tento
launcher jako `--launcher` při přípravě nového profilu přes `deploy/moode.py`
podle sekce „moOde bez desktopu“. Původní `.xinitrc`, příprava displejů a
Chromium fallback zůstávají součástí tohoto postupu. Pokud už je drop-in
aktivní, použij uložený a zkontrolovaný původní snímek služby: generátor
nepřijímá jako výchozí profil již nahrazený xinit klient.

Nový profil nejprve porovnej; aktivuj jej až po ověření displejů, zvuku, TV,
touchpadu, viditelnosti kurzoru, blokování spořiče a zachování přihlášení.
U moOde `stop` vrátí klienta do původního Chromium; nový start kiosku poté
vyžaduje restart místní zobrazovací relace podle existujícího postupu.
Návrat k původní instalaci znamená obnovení předchozího zkontrolovaného
profilu/autostartu a start původního launcheru; novou instanci nemaž.

Lokální test interoperability lze spustit s cestou ke zdrojům AppStewardu:

```sh
APPSTEWARD_TEST_PROGRAM=/cesta/AppSteward/appsteward.py \
  /usr/bin/python3 -m unittest discover -s tests -p test_appsteward.py -v
```

Test používá dočasný Git repozitář a instanci. Kontrola GUI závislostí má
samostatné testy s náhradami importů/nástrojů; test životního cyklu wrapperu
používá kontrolu konfigurace, aby nevyžadoval skutečný GUI/input stack.
Nejde o migraci ani akceptaci provozního zařízení.

### Ladění přes AppSteward bez instalace

Z kořene checkoutu lze se současným AppStewardem spustit přímo pracovní verzi:

```sh
appsteward try-help
appsteward try-check
appsteward try-action catalog
appsteward try-run -- --windowed
# V dalším terminálu ve stejném checkoutu:
appsteward try-status
appsteward try-stop
```

Tyto generické akce čtou `deploy/appsteward.json` a používají i necommitnuté
změny. Nepotřebují `install`; systémové závislosti a grafická relace jsou dál
nutné. Vlastní ladicí konfigurace a profil jsou v
`.appsteward/try/config/mediakiosk/` a `.appsteward/try/data/mediakiosk/browser/`,
logy v `.appsteward/try/state/mediakiosk/`. Tento adresář Git ignoruje.
Původní přihlášení ani nastavení se do něj automaticky nekopírují.

Jiný checkout a jiná ladicí data se zadávají například takto:

```sh
appsteward --source /cesta/MediaKiosk --instance /tmp/mediakiosk-debug try-run -- --windowed
```

Stejné `--source`, `--instance` a `XDG_RUNTIME_DIR` použij i pro `try-status`
a `try-stop`. `try-run` zachovává supervisor, jeho omezené restarty a řádné
ukončení GUI. Instalovanou verzi a její runtime zámek nepřepíná. Nepouštěj
současně dva kiosky ovládající stejné fyzické výstupy. Nabídku generických
akcí a akcí manifestu zobrazí `appsteward try-list`.

### Interaktivní menu AppStewardu v terminálu

```sh
appsteward tui --try
```

Otevře curses menu pro ladění aktuálního checkoutu. Šipkami vyber akci,
Enter ji spustí, Tab přepíná zdrojový a instalovaný režim, `q` menu zavře.
Zdrojový režim používá stejné `.appsteward/try` jako ruční příkazy `try-*`.
`appsteward tui` začne v instalovaném režimu; dostupné jsou také vlastní akce
manifestu včetně katalogu a diagnostiky. Klávesami `s` a `i` lze změnit
zdrojovou složku a instanci aktuálního režimu.

Při spuštění akce se menu pozastaví a program dostane běžný terminál.
Po skončení stiskni Enter pro návrat do menu s návratovým kódem. Pro souběžné
zastavení běžícího kiosku použij v dalším terminálu `appsteward try-stop`,
případně `stop` pro instalovanou instanci. Na zařízení je nutný AppSteward
s podporou `tui` a standardní Python modul `curses`; GUI závislosti
MediaKiosku tím nejsou nahrazeny.

### Přímé nasazení z PC a připojení v TUI

Z aktuálního checkoutu MediaKiosku lze vytvořit instanci na Raspberry Pi
přímo, bez Git serveru a bez samostatného `init`. Příkazy spouštěj na PC:

```sh
appsteward --host tonda@192.168.100.102 bootstrap
appsteward --host tonda@192.168.100.102 \
  --remote-wrapper /home/tonda/.local/bin/appsteward \
  --instance /home/tonda/apps/mediakiosk install --direct .
```

Použij skutečnou cestu wrapperu vypsanou bootstrapem. Zdroj `.` je checkout
na PC; instance vzniká na cíli. Další nasazení používá stejné volby a
`update --direct .`. Cílové závislosti, oprávnění a konfiguraci připrav podle
předchozích sekcí; aktuální `check` musí projít i na cíli. Přímý přenos s nativním kontraktem po zastavení původního kiosku jednorázově
zkopíruje jeho konfiguraci a profil a převezme stabilní launcher. Systémový
moOde xinit profil nepřepisuje; převzetí launcheru může po restartu služby
spustit novou instanci. Podrobnosti jsou v nativním migračním postupu.

Pro ovládání z menu spusť na PC `appsteward tui`, stiskni `c` nebo vyber
`connect`, zadej SSH cíl, cestu wrapperu (prázdná = automatické hledání) a
absolutní cestu cílové instance. Hlavička pak označuje vzdálený stroj.
Zvol `bootstrap remote wrapper`, pokud na cíli wrapper chybí či je starší,
a potom `install: direct snapshot` nebo `update: direct snapshot`. Prázdná
zdrojová cesta použije místní checkout nastavený klávesou `s`.

Akce `agent: check once` a `agent: apply once` spouštějí vzdáleného agenta.
U Git instance pracuje s jejím upstreamem. U přímo instalované instance
hlásí `manual-source`; nový kód se posílá přímou aktualizací z PC.
`disconnect` vrací místní správu. Tab přepíná na místní ladění `try-*`
a zpět na připojenou vzdálenou instanci.

Přenos vynechává Git metadata, lokální credentials, `.env`, ladicí data a
běžné runtime/virtuální adresáře. Používá necommitnutý obsah zdrojů, ověřený
snapshot ukládá do samostatné cílové verze a zachovává cílovou konfiguraci,
přihlášení i rollback. Původní běžící kiosk nejprve zastav jeho launcherem. Aktivační hook pak
převezme původní prokazatelně vlastní launcher a existující desktopový
autostart; nové nastavení autostartu sám nezapíná.

### Místní manifest, uložené cíle a původní instalační cesta

Verzovaný `deploy/appsteward.template.json` je přenositelná šablona bez
skutečných hostů a místních cest. Ostrý `deploy/appsteward.json` je ignorovaný
Gitem a uchovává místní `deployments`. V tomto checkoutu byl zachován
existující cíl `moode` s původní instalační cestou a launcherem podle
starého instalátoru; v novém klonu je registr prázdný.

Pro známý místní cíl lze použít:

```sh
appsteward targets
appsteward --target moode status
appsteward --target moode install --direct .
appsteward --target moode update --direct .
```

Původní instalátor používá `PREFIX/lib/mediakiosk` a `PREFIX/bin/mediakiosk`,
výchozí prefix je `~/.local`. Konkrétní host a absolutní cesty patří pouze
do ostrého manifestu. Záznam `legacy: true` eviduje převzetí cesty podle
původního instalátoru; nedokládá dokončenou migraci. Při vlastním prefixu
oprav místní záznam podle cílové instalace.

Při jediné instalaci na hostu doplní cesty i `appsteward --host UŽIVATEL@STROJ status`.
V TUI otevři `connect` (nebo stiskni `c`), potom v podmenu vyber uložený
cíl nebo „Nové připojení…“. Escape či `q` vrací hlavní menu.
Úspěšná nová připojení a změny cílové instance se ukládají do ostrého
manifestu; při prvním zápisu se vytvoří ze šablony. Přímá instalace ukládá
adresu zvoleného cíle i při neúspěšném nasazení. Skutečně vybranou verzi
ověřuj samostatně přes `status` na cíli.

Samotný zápis spojení původní instalaci nemění. Instalace s nativním
kontraktem však po kontrole a zastavení staré relace přebírá launcher a
kopíruje data podle migračního postupu. Původní data i moOde xinit profil
zůstávají zachované; skutečný start nové instance se ověřuje samostatně.

Při regeneraci ostrého manifestu použij výstupní přepínač, aby zůstaly
zachované uložené cíle:

```sh
/usr/bin/python3 deploy/appsteward.py manifest \
  --repository "$PWD" --output deploy/appsteward.json
```

Přesměrování stdout do stejného souboru by ho vyprázdnilo ještě před čtením
uložených cílů. `--output` načte původní cíle a potom manifest atomicky vymění.
Bez ostrého souboru čte generátor šablonu. AppSteward umí šablonu přímo
použít pro nápovědu, TUI a ladění; pouhé prohlížení ostrý soubor nevytváří.
Do zdrojových a instalačních balíčků se distribuuje šablona, místní ostrý
soubor se vynechává.

### Starší vzdálený AppSteward a chyba --bundle

`unrecognized arguments: --bundle -` znamená, že cílový wrapper předchází
podpoře přímých snapshotů. V připojeném TUI vyber `bootstrap remote wrapper`,
po dokončení se vrať do menu a zopakuj přímou instalaci nebo aktualizaci.
Po lokální aktualizaci správce znovu otevři TUI.

AppSteward 0.2.0 ověřuje protokol přes read-only `capabilities` před odesláním
archivu. Dokud cílový wrapper protokol nepotvrdí, přímé akce jsou blokované;
Enter nabídne bootstrap. CLI vypíše konkrétní příkaz k obnově. Samotné
obnovení wrapperu je třeba následovat zvolenou akcí pro aplikaci.


## Nativní převod na AppSteward

Kontrakt obsahuje `prepare`, `check`, `activate`, `deactivate`, `run`, `stop`,
`status` a `idle`. Nová instance je oddělená od původního
`~/.local/lib/mediakiosk`. Stabilní launcher se přepne na AppSteward;
moOde klient, jeho fallback Chromium, vendor služba i systémový drop-in
zůstávají na svých původních místech. Desktopový autostart se převezme jen
pokud už existoval a prokazatelně patřil MediaKiosku. Nový desktopový start
se sám nezapíná.

Před instalací aktualizuj AppSteward a ověř inventář. Konfigurace převodu
může být v `INSTANCE/config/mediakiosk-management.json`: absolutní cesty
`legacyConfigHome`, `legacyDataHome`, `legacyStateHome`, `legacySource`,
`launcher` a `wrapper`. Výchozí zdrojové XDG cesty jsou uživatelské
`.config`, `.local/share` a `.local/state`; původní zdroje jsou
`.local/lib/mediakiosk`. Nejde o nové místo pro credentials: ty zůstávají
v privátním browser profilu a samostatných aplikacích.

Příklad nové lokální instance:

```sh
./mediakiosk.sh appsteward --instance "$HOME/.local/share/appsteward/mediakiosk" install --direct .
```

Před tím ukonči starou relaci jejím `mediakiosk --stop`; aktivace kontroluje
původní zámek i procesy a živá data nekopíruje. Pro vzdálený převod vyber
ověřený host, nový adresář instance a wrapper. Parametr `--no-save-target`
při `install --direct .` zachová původní uložený cíl do ověření výsledku.
Pouhé přidání spojení ani bootstrap nejsou dokončená migrace.

Import je jednorázová kopie, ne přesun. Odmítá přepsat neprázdná cílová data,
cizí spouštěče a neočekávané symlinky; vynechává dočasné Chromium Singleton
soubory, sockety a runtime zámky. Původní konfigurace, profil a instalační
adresář zůstávají zachované. Import má záznam `state/legacy-import.json`.
Po importu probíhají změny nastavení a přihlášení jen v nové instanci.

Aktivace zaznamená původní spouštěče a jejich práva do soukromého
`state/native-activation.json`. Následující aktualizace zachovají tento
výchozí bod návratu. Ručně změněný spouštěč se při obnově nepřepíše.
Akce `migration-plan` je pouze inventář; `activate-launchers` a
`restore-launchers` jsou výslovné operace se zastavenou aplikací.
`restore-launchers` obnoví původní launcher/autostart, ale nemaže žádná data.

Na moOde se zachovaným profilem ukončení starého kiosku vrátí původní
Chromium. Novou instanci pak spusť restartem `localdisplay.service`, nikoli
druhou ručně spuštěnou kopií ve stejné relaci. Ověř `status`, `app-status`,
skutečný proces GUI z vybrané verze a původní konfiguraci. Přihlášení, obraz,
zvuk, dotyk a HDMI/CEC potvrď na zařízení; kontrola procesu je nenahrazuje.

Spravovaná relace používá zámek a stop požadavky v
`INSTANCE/state/mediakiosk/session`, nezávisle na `XDG_RUNTIME_DIR` grafické
relace a SSH. Díky tomu stejné `app-status` a `stop` fungují z obou prostředí.

Aktualizace i rollback vyžadují zastavený kiosk. Po výběru verze znovu
spusť zobrazovací relaci. Návrat k úplně původní instalaci se provede akcí
`restore-launchers` a restartem zobrazovací služby. Staré instalační zdroje
se při převodu nemažou. Systémové oprávnění uinput, sudoers/polkit a Plymouth
zálohy ve `/var/lib/mediakiosk` zůstávají oddělené; spravují je existující
akce `system-status`, `system-setup`, `system-refresh` a `system-restore`.

Demo Živé TV je také akcí AppStewardu: `./mediakiosk.sh demo` v pracovním
režimu, případně `action live-tv-demo` ve vybrané instanci. Používá stejný
supervisor, takže se ukončuje přes odpovídající `stop` / `try-stop` a nesmí
běžet současně s kioskem v téže instanci.

## DVB-T2 přes Tvheadend

Režim **Živá TV** nyní načítá skutečné stanice a EPG z Tvheadendu a přehrává
původní HTTP MPEG-TS s profilem `pass`. Tuner vlastní výhradně Tvheadend.
MediaKiosk neladí, neotevírá `/dev/dvb` a nemění jeho sítě, muxy ani stanice.
Nevytváří PVR, timeshift ani HbbTV. Rozhlasové služby jsou dostupné ve stejném
seznamu; audio-only stream nečeká na video snímky. Samostatný DVB rádio režim
ani klasifikace podle názvů se nezavádí.

### Instalace TV podpory

U již funkčního Tvheadendu stačí doplnit klientské závislosti:

```sh
appsteward --instance "$HOME/apps/mediakiosk" action system-setup -- --with-tv --dry-run
# Po kontrole plánu:
appsteward --instance "$HOME/apps/mediakiosk" action system-setup -- --with-tv
```

Pokud máš zapnutou starší záložku Živá TV, chybějící nové TV závislosti
nesmějí zablokovat aktualizaci ostatních režimů. Běžný instalační `check`
proto hlásí konkrétní TV problémy jen jako upozornění; základní závislosti,
konfiguraci a syntaxi nadále vyžaduje. Výslovná kontrola připravenosti TV
vrací chybu, dokud nejsou její požadavky splněné:

```sh
# Na zdrojovém počítači, po aktualizaci cíle moode:
./mediakiosk.sh appsteward --target moode action system-setup -- --with-tv
./mediakiosk.sh appsteward --target moode action diagnostics -- --tv
```

Instalace závislostí potřebuje sudo a zastavený kiosk. Chyba přihlášení
má samostatnou zprávu: balíčky neopraví chybějící/nečitelný soukromý soubor,
jeho vlastníka či práva. Kontrola samotná přihlašovací údaje nemění ani
neověřuje spojení s Tvheadendem. Po doplnění závislostí spusť kiosk obvyklým
postupem; na moOde může být nutný nový start místní zobrazovací relace.

Používají se pouze balíčky repozitáře cílového OS: `libmpv2`,
`python3-pyside6.qtopenglwidgets`, `python3-pyside6.qtnetwork` a jejich závislosti.
Při chybějícím balíčku se instalace zastaví s výpisem APT; nepřidává cizí
repozitář. Volitelné přepínače stejné akce:

- `--with-tvheadend`: instalace balíčku `tvheadend`, klientských závislostí
  a kontrola skupiny `video` podle skutečného účtu služby.
- `--tvheadend-permissions`: pouze kontrola/doplnění `video` pro již běžící
  Tvheadend. Pokud účet nelze bezpečně určit, krok skončí bez změny oprávnění.
  Nová skupina vyžaduje restart služby; ten se neprovádí automaticky.
- `--tv-hat`: pouze na Pi 5 ověří aktivní `dtoverlay=rpi-tv` v
  `/boot/firmware/config.txt`. Chybějící overlay přidá do `[all]`, původní soubor
  nejprve uloží jako `config.txt.mediakiosk-tv-hat.bak`. Další spuštění jej
  neduplikuje a zálohu nepřepisuje. DAC, DSI a další položky zachová. Změna
  overlay vyžaduje restart zařízení, který helper jen oznámí.

Tyto možnosti použij jen pro komponenty, které potřebuješ doplnit. Ověřený
existující TV HAT a naladěný backend nepotřebují novou instalaci ani scan.
Původní instalátor `./deploy/install.sh` má stejné `--with-tv`,
`--with-tvheadend`, `--tv-hat` včetně lokální/SSH větve; nadále platí oddělení
původní instalace od instance spravované AppStewardem. `system-refresh`
při aktualizaci nepřidává HAT overlay ani neinstaluje Tvheadend.

### Nastavení a přihlášení

Přihlášení lze zadat přímo na Pi v **Nastavení → Živá TV**:
zaškrtni **Uložit nové přihlášení**, zadej uživatele a heslo Tvheadendu a ulož
nastavení. Pole **Soubor s přihlášením** může zůstat prázdné; při uložení
nových údajů se automaticky zvolí `INSTANCE/credentials/tvheadend.json`
(AppSteward). Samostatná instalace používá
`~/.config/mediakiosk/tvheadend.credentials.json`, případně odpovídající
`XDG_CONFIG_HOME`. Existující vlastní cesta zůstává podporovaná.

Heslo je při zadávání skryté, nikdy se nenačítá zpět do formuláře a není
součástí `config.json`. Soukromý soubor se vytvoří atomicky s právy `600`,
konfigurace obsahuje pouze jeho cestu. Bez zaškrtnutí se přihlášení nemění;
Zrušit nic nezapisuje. Toto jsou údaje k Tvheadendu, nikoli SSH heslo k Pi.
Ruční vytvoření souboru popsané níže je jen alternativa.

V **Nastavení → Živá TV** zapni záložku a vyplň backend, profil, timeout,
počet opakování a případně soubor s přihlášením. Výchozí backend je
`http://127.0.0.1:9981`, profil `pass`, timeout 8 sekund a nejvýše dvě opakování.
Vzdálená adresa vyžaduje HTTPS s platným certifikátem. HTTP je povoleno jen
pro loopback. URL nesmí obsahovat přihlášení, query ani cestu. Přesměrování
serveru se nesledují a chyby TLS se neignorují.

Fragment existujícího `config.json` (sloučit s dosavadní konfigurací):

```json
{
  "liveTV": {
    "enabled": true,
    "tvheadend": {
      "url": "http://127.0.0.1:9981",
      "profile": "pass",
      "timeout": 8,
      "retries": 2,
      "credentialsFile": "/absolutni/cesta/instance/config/mediakiosk/tvheadend.credentials.json",
      "mpdHost": "127.0.0.1",
      "mpdPort": 6600
    }
  }
}
```

Staré konfigurace zůstávají platné; nové hodnoty se doplní výchozími za běhu,
TV zůstává standardně vypnutá. Dosavadní `audio` a `display` se nemigrují.

Pro backend vytvoř samostatný účet MediaKiosk s přístupem k požadovaným
kanálům, EPG a streamingu, bez administrace a nahrávání. Nezapínej veřejný
anonymní přístup. API stavů tuneru/subskripcí vyžaduje vyšší oprávnění a
klient jej pro sledování nepoužívá. Zamítnutí seznamu profilů či detailního
seznamu kanálů nepovyšuje účet: klient použije povolený seznam kanálů nebo
ověří profil skutečným streamem.

V projektu nebylo obecné úložiště hesel pro mediální backendy. TV používá
soukromý soubor konkrétní lokální/vzdálené instance, mimo verzované soubory.
Soubor musí patřit účtu grafické relace a nesmí být čitelný skupinou/ostatními
(práva `600`); symlinky jsou odmítnuté. Vytvořit jej lze pod kiosk účtem
následujícím příkazem, který heslo nevypíše a nepřepíše existující soubor:

```sh
python3 - <<'PY'
import getpass, json, os
from pathlib import Path
path = Path(input('Absolutní cesta k soukromému souboru: ')).expanduser()
if not path.is_absolute(): raise SystemExit('Použij absolutní cestu.')
user = input('Tvheadend uživatel: ')
password = getpass.getpass('Tvheadend heslo: ')
path.parent.mkdir(parents=True, exist_ok=True)
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, 'w') as stream:
    json.dump({'username': user, 'password': password}, stream)
    stream.write('\n')
PY
```

Alternativně lze předat `MEDIAKIOSK_TVH_USERNAME` a `MEDIAKIOSK_TVH_PASSWORD`
v soukromém prostředí instance; neukládej je do veřejného manifestu, shellové
historie či diagnostického exportu. Soubor má před prostředím přednost.
Basic i Digest řeší Qt Network. Přehrávač nedostává hesla ani backend URL:
jediný dočasný loopback stream chráněný náhodnou cestou přeposílá původní
bajty a má omezené buffery. Žádné streamy se neukládají na disk. Nejde o timeshift; krátký vyrovnávací buffer
libmpv je omezen na 8 MiB a síťová přenosová vrstva má buffery po 512 KiB.

### Zrcadlení DSI/HDMI a náběh grafické relace

Zrcadlení je rozložení výstupů Xorg. Samotné přesunutí Qt okna na jiný
`QScreen` nezmění klonované výstupy na rozšířenou plochu.
V **Nastavení → Displeje → Rozložení při startu** vyber
**RPi Touch Display 2 + HDMI vedle sebe**. Výběr současně nastaví ovládací
výstup `DSI-1-2` a externí `HDMI-1`. Ulož a restartuj grafickou relaci
nebo Pi. Při dalším startu po přípravě Xorg/moOde a před vytvořením
`QApplication` provede vlastní start MediaKiosku tento profil:

```sh
xrandr --output DSI-1-2 --mode 1200x1920 --rotate left --primary --pos 0x0 \
       --output HDMI-1 --mode 1920x1080 --rotate normal --right-of DSI-1-2
```

Souřadnice HDMI se nevypočítávají ručně; `--right-of` zohlední otočený DSI.
Aktuálně ověřený ovladač Pi nabízí nativní DSI režim 1200 × 1920;
po rotaci `left` má tedy DSI plochu 1920 × 1200. Profil vybírá dostupný
nativní režim z `xrandr`, podporuje i ovladač nabízející 1920 × 1200
(s výslednou otočenou plochou 1200 × 1920). Bez připojeného HDMI se nastaví pouze
DSI. Před změnou se ověří připojené výstupy a podporované režimy, po změně
se rozložení znovu přečte. Pokud už odpovídá, nic se nenastavuje znovu.
Chybějící DSI, nepodporovaný režim či chyba `xrandr` se zapíše do
`session.log` a nezastaví aplikaci. Po inicializaci Qt a umístění oken podle stávajícího výběru displejů
následuje dosavadní mapování dotyku (reset libinput kalibrace a map-to-output
na DSI). Při připojení HDMI později za provozu se tímto
profilem rozložení znovu automaticky neprosazuje; pro jeho aplikaci znovu
spusť kiosk ve stávající relaci.

Profil lze také výslovně uložit a použít přes již existující systémovou akci,
po zastavení kiosku a aktualizaci kódu:

```sh
./mediakiosk.sh appsteward --target moode action system-setup -- --display-layout
```

Akce zapisuje pouze `display.layout/local/external` do konfigurace vybrané
instance, zachová audio i přihlášení a použije její Xorg relaci (`DISPLAY=:0`,
pokud SSH žádný displej nepředalo). Nepotřebuje sudo, neinstaluje balíčky
a nemění moOde služby. Pokud nastavení aktuální relace selže, vrátí chybu,
profil však zůstane uložen pro příští start. Pro výpis plánu lze přidat
`--dry-run`; samotné ověření lze číst v `session.log` a `xrandr --query`.

Výchozí volba **Ponechat rozložení systému** zachovává dosavadní chování.
Profil se neprovádí ve vývojovém `--windowed` režimu ani pod Waylandem.
Ukládá se v existující sekci `display` jako `layout: "pi-touch-display-2"`,
spolu s výběrem výstupů; další instalace jej zachová. Systémové `.xinitrc`
ani moOde služby se kvůli tomu neupravují. Profil sám nezapíná autostart:
náběh kiosku dál zajišťuje dosavadní spravovaný moOde klient/launcher.

Po restartu ověř v `DISPLAY=:0 xrandr --query`, že DSI je primární a obdélník
HDMI leží napravo, nikoli na stejném počátku. Zkontroluj hlavní okno na DSI,
vedlejší na HDMI, dotyk pouze na DSI a také start bez připojené TV.

### Ovládání, obraz a zvuk

Tlačítko **↻** obnoví stanice a EPG, **▶** spustí vybranou stanici a **■**
uvolní stream. Klepnutí na stanici ji také naladí. UUID je stabilní identita;
přenačtení či změna pořadí seznamu nepřepíná kanál podle indexu. Šipky,
OK a Zpět používají dosavadní fokus/navigaci. F1 přepíná spuštění/zastavení
živého streamu, F2 jej zastaví; bez timeshiftu se pauza nepředstírá.
Na DSI zůstává seznam a EPG při ručním přesunu přes **TV →**. Na HDMI
zůstává obraz ve stávajícím vedlejším okně a průhledné nabídky kanálů/pořadu.
Odpojení HDMI používá dosavadní návrat na místní displej.

WebEngine není použit k přehrávání původního DVB MPEG-TS. Izolovaný
`MpvVideo` vykresluje přes veřejné libmpv OpenGL render API do `QOpenGLWidget`
v existující `LiveTvPage`; nevzniká ffplay ani další samostatné okno přehrávače.
Poměr stran řeší libmpv a velikost widgetu dosavadní layout. Libmpv/FFmpeg
přebírá MPEG-TS, HEVC, AAC-LATM, A/V synchronizaci, změny formátu a čekání
na dekódovatelný začátek GOP. Dostupnost kodeků závisí na balíčku cílového OS.

Adaptér v `routing.py` přebírá existující vybraný Pulse sink (včetně volby
podle ALSA karty při startu webového zvuku), jinak nastavené ALSA PCM/kartu.
Nevytváří ALSA konfiguraci ani druhý regulátor: softwarová hlasitost přehrávače
zůstává 100 %, master/mute nadále ovládá dosavadní `AudioManager`.
Ověřený `plughw:CARD=DAC,DEV=0` lze zadat v **Zvuk → ALSA PCM výstup**;
není zakódován jako TV výstup. Změna audio směrování vyžaduje stejně jako
u webových médií restart kiosku.

Před streamem se zastaví dosavadní webové přehrávače a nový společný
asynchronní handoff pošle MPD `stop`, který na rozdíl od pauzy umožní
uvolnit ALSA. MPD host/port lze nastavit; případné heslo předávej pouze
v soukromém `MEDIAKIOSK_MPD_PASSWORD`. Odmítnutí příkazu či timeout TV
nespustí. Chybějící služba (odmítnuté TCP spojení) dovolí TV i bez MPD.
Zastavení, opuštění TV nebo ukončení kiosku zavře HTTP stream a zastaví
přehrávač; hudba se sama neobnovuje. Poté ji spusť obvyklým ovládáním moOde.

Při výpadku se zobrazí stav a zakryje starý obraz. Sleduje se postup
přehrávání i skutečně vykreslené nové snímky; audio-only služby video nevyžadují.
Časový limit nehybnosti je nejméně 15 s (nebo dvojnásobek timeoutu backendu).
Obnova streamu má omezený počet pokusů s odstupem 1 a 2 s. Po jejich
vyčerpání znovu stiskni **▶**. API metadata se obnovují každou minutu pouze
při aktivním TV režimu; dočasně vypnutý backend neblokuje ostatní aplikace.

Dotyk z předchozího úkolu zůstává v dosavadní startovací větvi: identita
libinput kalibrace a následné mapování ili_v3 na DSI po rozložení obrazovek.
TV logika neprovádí `xrandr` ani `xinput`.

### Diagnostika a akceptace

Při chybějících stanicích lze bez streamování a bez administrátorských práv
porovnat oba zdroje kanálů pod stejným účtem, který používá TV režim:

```sh
./mediakiosk.sh appsteward --target moode action diagnostics -- --tv-channels
```

Diagnostika vrátí dostupnost a počet záznamů `/api/channel/list` i
`/api/channel/grid`, viditelné UUID/názvy/čísla stanic a případné rozdíly.
Při zamítnutém API je výsledek „unavailable“, nikoli tvrzení, že multiplex
nemá žádné stanice. Nevypisuje heslo, backend URL ani soukromý soubor,
nevolá stavová/admin API a neotevírá stream nebo tuner.

Pokud chybějící stanice nejsou ani v jednom povoleném seznamu, ověř v
Tvheadendu naladění příslušného muxu, stav příjmu, namapování jeho služeb na
kanály a oprávnění účtu MediaKiosk. Původní hardwarové zadání uvádělo MUX 24
bez locku; jde o historické měření, nikoli aktuálně potvrzenou příčinu.
MediaKiosk nemá pevný filtr multiplexů ani vlastní ladění.

Při pádu po změně stanice rozlišuj ukončení celého GUI a chybu samotného
streamu. Supervisor v `state/mediakiosk/session.log` uvádí návratový kód
procesu, nově i název signálu při násilném ukončení. GUI má zapnutý Python
faulthandler; při zachytitelném nativním pádu přidá zásobník vláken bez jejich
lokálních hodnot. Pro určení příčiny dodávej čas pádu, názvy obou stanic a
příslušný úsek logu. Diagnostika sama zatím neprokazuje chybu kodeku,
hardwarového dekodéru či výpadek signálu.

Přepínání nyní přiřazuje chybu libmpv ke konkrétnímu `loadfile` požadavku:
opožděná chyba nahrazeného načítání/stopu nesmí zrušit novou stanici.
Síťové callbacky jsou navázány na původní socket/reply a ignorují se po
nahrazení streamu. Zátěžový test lze spustit s generovaným obrazem a tichým
zvukem:

```sh
python3 -m tests.tv_playback_smoke --rapid-switches 100 --switch-interval-ms 80
```

Místní průchod takovým testem nenahrazuje reprodukci pádu na cílovém Pi.

Bez zadávání hesla do argumentu příkazu:

```sh
TVH=http://127.0.0.1:9981
read -rp 'Tvheadend uživatel: ' TVH_USER
curl -fsS --anyauth -u "$TVH_USER" "$TVH/api/channel/list" | jq .
read -rp 'UUID stanice: ' CH
curl -fsS --anyauth -u "$TVH_USER" --get \
  --data-urlencode "channel=$CH" "$TVH/api/epg/events/grid" | jq .
systemctl status tvheadend.service --no-pager
journalctl -u tvheadend.service -b --no-pager -n 50
```

Nesdílej soukromý JSON ani proměnné prostředí; před sdílením logů backendu
zkontroluj jejich obsah. MediaKiosk vrací obecné stavy HTTP bez serverového
textu, přihlašovacích údajů nebo URL. Obvyklý log kiosku je `session.log`
v jeho existujícím stavovém adresáři.

Hláška libmpv/OpenGL nově rozlišuje inicializaci jádra a vytvoření render
kontextu, uvádí verzi kontextu Qt a číselný kód libmpv. Chyba se objeví také
v `session.log`. Výstup `check --tv` ověřuje knihovny a soukromé údaje;
neověřuje vytvoření grafického kontextu. Předávání adres GL funkcí podporuje
varianty Qt přijímající `bytes`, `QByteArray` i `str`; nepodporované volitelné
GL funkce vracejí nulový ukazatel, výjimky Pythonu nesmějí překročit C callback.
Pokud selže už `mpv_create` s nulovým ukazatelem, je nutné odlišit
numerické locale od chyby OpenGL. Český `LC_NUMERIC` s desetinnou čárkou
způsobil místně přesně tento návrat; libmpv vyžaduje `LC_NUMERIC=C`.
MediaKiosk jej proto nastaví po vytvoření `QApplication`, před spuštěním
pracovních vláken, a ověří ještě přímo před `mpv_create`. Nemění `LANG`,
`LC_TIME`, `LC_MONETARY` ani `QLocale`, takže jazyk UI a místní formát času
zůstávají zachované. Neobnovuje původní `LC_NUMERIC` za běhu přehrávače,
protože libmpv tento požadavek má po celou dobu svého běhu.
Viz také [Qt embedding a LC_NUMERIC v python-mpv](https://github.com/jaseg/python-mpv#pyqt-embedding).

Podklady: [Qt getProcAddress](https://doc.qt.io/qtforpython-6/PySide6/QtGui/QOpenGLContext.html#getProcAddress)
a [libmpv OpenGL render API](https://github.com/mpv-player/mpv/blob/master/include/mpv/render_gl.h).

Automatizované testy:

```sh
QT_QPA_PLATFORM=offscreen python3 -m unittest tests.test_tvheadend tests.test_tv_installation
# Volitelný test vyžaduje ffmpeg s libx265, Xvfb a TV klientské závislosti:
python3 -m tests.tv_playback_smoke --output /tmp/mediakiosk-tv-smoke
```

HTTP testy vyžadují povolené loopback sockety, jinak jsou označeny jako
vynechané. Nativní test generuje obraz a tichou AAC-LATM stopu, simuluje
Tvheadend a používá výstup `null`. Výsledkem jsou snímky a JSON protokol;
nejde o test fyzického DAC, televizoru nebo příjmu signálu.

Na cílovém Pi zaškrtni až po skutečném ověření:

- [ ] Stávající web/moOde režimy, hlasitost a mute fungují po aktualizaci.
- [ ] Obnova skutečných stanic a EPG; aktuální/následující pořad v místním čase,
  prázdné EPG a kanál bez metadat nepřeruší přehrávání.
- [ ] Dotyk, ovladač, opakovaný výběr stejné stanice a rychlé přepínání podle UUID.
- [ ] HEVC a AAC-LATM hrají se správnou synchronizací a poměrem stran na HDMI,
  hlavní DSI zůstává interaktivní. Zátěž při 1080p50 a souběžném kiosku je přijatelná.
- [ ] DAC+ / vybraný HDMI zvuk, master/mute a MPD → TV → ručně spuštěné MPD
  bez konfliktu zařízení. Samostatně ověř také DVB rádio → TV.
- [ ] Odpojení/připojení HDMI, restart Tvheadendu, chybná autentizace, neexistující
  profil/stanice, výpadek antény a návrat signálu mají čitelný stav a řízenou obnovu.
- [ ] Stop i opuštění TV uvolní subskripci/tuner pro další ladění.
- [ ] Opakovaná instalace a restart zachovají stanice, DAC/DSI overlaye,
  rozložení oken a správné omezení dotyku na DSI.

Podklady k rozhraním: [Tvheadend channel API](https://docs.tvheadend.org/documentation/development/json-api/api-description/channel),
[EPG API](https://docs.tvheadend.org/documentation/development/json-api/api-description/epg),
[libmpv render API](https://github.com/mpv-player/mpv/blob/master/include/mpv/render.h)
a [mpv audio-device](https://mpv.io/manual/stable/#audio).

Ověření implementace 29. 12. 2026: úplná sada `unittest discover -s tests
-p 'test_*.py'` skončila **213 testů, OK, 1 vynechaný** (volitelná interoperabilita
s externím AppStewardem). Loopback HTTP/MPD testy byly skutečně spuštěny.
Nativní smoke test prošel s libmpv 0.41.0 / Qt 6.10.2 v dočasném Xvfb:
generovaný HEVC 320 × 180 / 25 fps + tichá AAC-LATM stopa, Digest HTTP relay,
přesun obrazu mezi dvěma Qt okny, audio-only rádio, návrat k videu a uvolnění
streamu; nulový audio výstup, žádné chyby. Tento výsledek neověřuje výkon
1080p50, fyzické HDMI/DSI, DAC+, TV HAT ani skutečný Tvheadend/MPD na Pi.

Navazující diagnostika 29. 12. 2026: uživatelem dodaný výpis z Pi potvrdil
`layout=existing`, nativní DSI režim 1200×1920 a jeho otočenou geometrii
1920×1200. Knihovny na cíli: libmpv 0.40.0, PySide6 6.8.2.1. Uživatelský
test přímo na Pi potvrdil vytvořený a aktivní Qt OpenGL 3.1 kontext a
`libmpv OpenGL: OK` při `getProcAddress(bytes)`; žádné médium nepřehrával.
Lokální oprava předávání funkcí a detekce DSI režimu prošla 235 testy
(1 volitelný test vynechán) a nativním syntetickým HEVC/AAC-LATM smoke testem.
Aplikace opraveného profilu a úplné přehrávání na cílovém Pi po aktualizaci
zůstávají samostatným akceptačním krokem.

Oprava numerického locale: regresní test reprodukuje české `LC_NUMERIC`
po inicializaci Qt a ověřuje skutečné vytvoření jádra libmpv s nulovým
audio výstupem. Zároveň kontroluje zachování Qt locale `cs_CZ`, desetinné
čárky v Qt, `LC_TIME` a `LC_MONETARY`. Syntetický nativní přehrávací test
prošel také s `LANG=cs_CZ.UTF-8 LC_ALL=cs_CZ.UTF-8`; nejde o další fyzickou
akceptaci cílového Pi.
Úplná navazující sada po opravě locale: **238 testů, OK, 1 vynechaný**.

Ověření přepínání: celá místní sada prošla **244 testy, OK, 1 vynechaný**.
Syntetický HEVC/AAC-LATM test v Xvfb a českém locale prošel 100 rychlými
změnami TV/radio streamu po 80 ms. Původní občasný pád na Pi se při místním
testu nepodařilo reprodukovat ani před úpravou; ochrana proti zastaralým
událostem a nové logování tedy nejsou důkazem odstranění cílové příčiny.


### Pády GUI při vyčerpání deskriptorů (Pi / libmpv)

Dodaný log z 29. 12. 2026 potvrzuje v 18:49:22 a 18:54:42 `SIGSEGV`
po `export failed`, `Too many open files` a selhání alokace Mesa bufferu.
Nejde o důkaz odpojeného HDMI ani chybějícího xinput: proces v tu chvíli
nedokázal vytvořit ani rouru pro spuštění příkazu. Nedostupné čtení DRM
se proto nepovažuje za odpojení a chyba spuštění xinput uvádí skutečný důvod.

Velmi přesně odpovídá [úniku fences v libmpv #17217](https://github.com/mpv-player/mpv/issues/17217),
jehož [upstream oprava #17303](https://github.com/mpv-player/mpv/pull/17303)
přestává vytvářet fences pro externí swapchain libmpv. Pro instalovanou
knihovnu aplikace používá omezené náhradní řešení: pouze renderer V3D/VC4,
desktopové OpenGL 2.1–3.1, kde GL_ARB_sync není povinnou součástí jádra.
Libmpv nedostane volitelnou funkci vytváření fences a má `opengl-glfinish=yes`.
Synchronizace se dokončí přes glFinish, což může ovlivnit výkon. Funkce Qt,
prohlížeče, hardwarové dekódování ani limity deskriptorů se tím nemění.
Na OpenGL >=3.2 či OpenGL ES se tato cesta nezapíná; tam je potřeba opravená
knihovna. Po aktualizaci libmpv s upstream opravou lze náhradní řešení odstranit.

Při inicializaci TV se loguje verze OpenGL, renderer a zapnutí ochrany;
během přehrávání každých 30 sekund počet deskriptorů GUI a jeho limit.
Po uživatelském nasazení na Pi ověř alespoň 20 minut souvislého vysílání
s přepínáním, místním/TV oknem a skutečným 1080p50: počet nesmí soustavně
růst, nesmí se vracet `export failed`, obraz i zvuk musí zůstat plynulé.
Příslušné řádky z instance lze vypsat bez přihlašovacích údajů:

```bash
rg 'ochrana proti úniku|deskriptory|export failed|Too many open files|SIGSEGV' \
  ~/.local/share/appsteward/mediakiosk/state/mediakiosk/session.log
```

Volitelný místní test umí `--soak-seconds 60` a
`--exercise-pi-fence-workaround` spolu s `MESA_GL_VERSION_OVERRIDE=3.1
MESA_GLSL_VERSION_OVERRIDE=140`. Druhý přepínač simuluje pouze identitu
rendereru v testu; neověřuje ovladač V3D. Report obsahuje vzorky počtu
otevřených deskriptorů. Test používá generovaný obraz, ticho a nulový zvukový
výstup, ne fyzický tuner či televizor.


Místní ověření této úpravy: **247 testů, OK, 1 vynechaný** (volitelný
externí AppSteward). Nativní test se skutečným libmpv, vynuceným desktopovým
OpenGL 3.1 a simulovanou identitou V3D prošel 100 změnami TV/radio po 80 ms,
přesunem mezi dvěma okny a následným 60sekundovým přehráváním. Během
61 vzorků souvislého přehrávání bylo 111–120 deskriptorů (na konci 113),
bez soustavného růstu; žádné chyby,
stream byl uvolněn. Jde o místní softwarový renderer v Xvfb, ne reprodukci
úniku ovladače Pi. Přijetí opravy na fyzickém cíli zůstává otevřené.


### Samostatné uspávání DSI a fyzické PWR na Pi 5

Ochrana před automatickým zhasnutím během přenosu na TV zůstává aktivní.
Xorg DPMS je společný pro celou X obrazovku, proto malý displej používá
samostatný sysfs `bl_power`, nikoli `xrandr --off` nebo globální DPMS off.
Jeho usnutí nemění geometrii, dotyk, přehrávání ani polohu TV okna.
Ochrana TV při startu jednou probudí Xorg; při opakovaném vynucení každých
15 sekund už neresetuje čas nečinnosti malého displeje.

Z adresáře projektu na správcovském počítači, po aktualizaci kódu:

```bash
./mediakiosk.sh appsteward --target moode update --direct .
./mediakiosk.sh appsteward --target moode action system-setup -- --display-power
```

Akce nainstaluje potřebné balíčky a připraví pouze skupinu `mediakiosk-display`,
pravidlo `/etc/udev/rules.d/72-mediakiosk-display-power.rules` a konfiguraci
vybrané instance. Nezmění `.xinitrc`, logind.conf ani výchozí akci tlačítka
v celém systému. Opakování přepíše stejný soubor pravidla, zachová nastavený
čas nečinnosti a nevytvoří další kopii kiosku. Při více dostupných podsvitech
se nesmí hádat: přímo v prostředí cílové instance lze spustit
`python3 deploy/setup-display-power.py --backlight NÁZEV` podle
`ls /sys/class/backlight`. Musí být vybrán DSI ovládací displej.

**Nová grafická relace nebo restart Pi je nutný pro načtení nové skupiny.**
Samotná aktualizace/restart procesu GUI skupiny nepřidá. Skript nic nerestartuje,
nezhasíná ani nevypíná. GUI dále běží jako běžný uživatel.

Výchozí čas je 300 sekund, 0 znamená nikdy. Nastavuje se v Nastavení → Displeje;
konfigurace je `display.power` s poli `backlight`, `idleSeconds`, `powerButton`.
Čas nečinnosti se čte z XScreenSaver na jedné vlastní X11 přípojce; aktivita
vstupů Xorg (včetně klávesnice/ovladače) může malý displej probudit. Podsvit má
právo měnit jen připravený účet. Pokud podsvit nebo oprávnění chybí, start aplikace
pokračuje a PWR se nepřebírá. Při běžném ukončení se obnoví původní stav podsvitu.

Fyzické PWR se hledá podle jména `pwr_button` a ověřené jediné klávesy KEY_POWER,
nikoli čísla event zařízení. Pomocný proces běží bez root pod
`systemd-inhibit --what=handle-power-key --mode=block --no-ask-password`.
Teprve po získání inhibitoru převezme vyhrazené zařízení. Krátký dokončený
stisk pod 1,5 sekundy přepne podsvit; autorepeat, dlouhý stisk a poškozená
sekvence SYN_DROPPED se nepovažují za krátký stisk. PWR probuzení jednou
probudí také Xorg z případného globálního DPMS, stejně jako běžný vstup.
Dlouhý stisk není softwarové vypnutí: používej nabídku Napájení. Hardwarové
nouzové vypnutí firmware tímto softwarem nelze změnit.

Inhibitor žije jen s pomocným procesem. Zavření kiosku nebo EOF jeho stdin
při pádu GUI uvolní vstup i inhibitor; výchozí systémové chování se vrátí.
Nejde o inhibitor `sleep`/`shutdown` celého počítače. Log musí ukázat
`Fyzické PWR: připraveno` a přechody `Malý displej: uspán/probuzen`.
Pokud inhibitor či vstup nejdou otevřít, PWR není aktivní a skutečný důvod je v logu.

Fyzická akceptace na Pi dosud neprovedena:

- S obrazem na TV nechat DSI usnout; TV/video i zvuk pokračují a geometrie se nemění.
- Dotyk i krátký PWR probudí DSI; další krátký PWR jej zhasne bez vypnutí Pi.
- Stejné chování bez HDMI, včetně probuzení po globálním DPMS.
- Reinstalace a nový boot zachovají nastavení a funkci oprávnění.
- Po ukončení GUI není v `systemd-inhibit --list` jeho inhibitor a původní systémová obsluha PWR se vrátí.

### Příjem tlačítek TV přes HDMI-CEC

Příjem je volitelný: v **Nastavení → TV / CEC** vyber adaptér připojený k TV,
zaškrtni **Ovládat kiosek ovladačem TV přes CEC** a ulož. Konfigurační pole
je `cec.receiveKeys`, výchozí `false`. TV musí mít povolené CEC (Viera Link,
EasyLink apod.) a vybraný HDMI vstup Pi / přehrávač MediaKiosk v nabídce CEC.
Uložení příjmu připraví adaptér jako Playback s názvem MediaKiosk, ale nepošle
zapnutí TV, Active Source ani změnu vstupu. Registrace se použije znovu po
startu kiosku; ruční příprava před každým rebootem není nutná.

| Tlačítko předané TV | Akce kiosku |
| --- | --- |
| Šipky, OK/Select | Stejná kontextová navigace jako DOBE; OK aktivuje zaměřené tlačítko |
| Back | Zpět; v dialogu nativní Escape |
| Root Menu | Zaměřit lištu aplikací jako DOBE Home; v editoru nativní Home |
| Contents Menu | Kontextová nabídka |
| Play, Pause, Pause/Play Function | Společný přepínač Play/Pause jako DOBE (živá TV používá stop/start) |
| Stop / Stop Function | Zastavit přehrávání |
| Channel +/− | Další/předchozí stanice pouze v Živé TV |
| Volume +/−, Mute | Sdílený MASTER kiosku, pokud TV tyto klávesy vůbec předá |

Přijímač bere pouze přímé zprávy **od TV (logická adresa 0) pro adresu tohoto
adaptéru**. Broadcast Standby ani Power nevypínají Pi a nenahrazují fyzické PWR.
Nepodporované klávesy se neprovádějí; jejich kód se loguje jednou za konfiguraci,
číselné klávesy se nelogují jednotlivě. Vendor-specific protokoly ani zadávání
čísel stanice nejsou implementovány. TV si může Power/hlasitost/nabídku ponechat
pro vlastní ovládání; ne všechna tlačítka ovladače musí přes CEC posílat.

Podporované cíle jsou aktivní Qt okna kiosku, webové widgety a jeho vlastní
podřízené dialogy. Editorům a dialogům zůstávají nativní klávesy, ostatní globální
akce v nich nejsou spouštěny. CEC funguje nezávisle na zapnutí a přemapování DOBE.
Cizímu oknu nebo samostatné externí aplikaci se syntetické klávesy neposílají;
CEC nepřebírá focus jiné aplikace. Příkazy se předávají do Qt, nikoli do systému
přes uinput; samy proto neresetují Xorg idle a při ovládání TV neprobouzejí DSI.

Implementace používá neblokující Linux `CEC_RECEIVE` a běžný režim follower,
nikoli privilegovaný monitor. GUI nepotřebuje root ani nové capabilities,
ale účet musí mít přístup ke zvolenému `/dev/cecN` stejně jako při odesílání.
Aby se šipka/OK nevykonaly dvakrát, příprava přidává `--no-rc-passthrough`.
Tuto volbu respektují i ruční akce Připravit/Zapnout v kiosku při zapnutém příjmu.
Registrace Playback a vypnutý kernel RC passthrough zůstávají nastavené na adaptéru
po ukončení/odškrtnutí příjmu; zavře se pouze jeho descriptor. K návratu k běžné
kernelové klávesnici odškrtni příjem, ulož a použij Připravit. Po tomto návratu
může TV opět fungovat jako běžná klávesnice přes Xorg/DOBE profil.

Odpojení nebo chybějící adaptér nezastaví kiosek; spojení se obnovuje po 5 s.
Duplicitní stisky jsou omezené, opakuje se jen navigace/kanály/hlasitost;
chybějící release má časový limit. Ztracené zprávy, změny adres, přepnutí adaptéru
a staré zprávy po zablokování GUI ruší rozpracovaný stisk. Změna nastavení uvnitř
otevřeného dialogu nepřehraje zbytek fronty původního adaptéru. Menu Request z TV
obdrží neblokující Menu Status odpověď, bez změny zdroje nebo napájení.

Stav je v Nastavení → TV / CEC a v session.log:

```bash
rg 'CEC příjem|CEC tlačítko|CEC: nepodporované' \
  ~/.local/share/appsteward/mediakiosk/state/mediakiosk/session.log
```

Pokud je příjem připravený, ale TV nic neovládá, ověř vybraný adaptér a nastavení
TV; jiný program jako Kodi/cec-follower s výhradním přístupem může zprávy přebírat.
Pro samostatnou diagnostiku lze použít
`sudo cec-ctl --device=/dev/cecN --monitor` (N nahraď adaptérem TV).
Monitor nemění vstup ani napájení; na rozdíl od našeho followeru vyžaduje vyšší
oprávnění. Sleduj `User Control Pressed/Released` při šipkách a OK.

Podklady: [Linux CEC režimy a zpracování zpráv](https://docs.kernel.org/userspace-api/media/cec/cec-ioc-g-mode.html)
a [cec-ctl / RC passthrough](https://www.mankier.com/1/cec-ctl).

Fyzická akceptace na konkrétní TV je zatím otevřená: šipky a OK v místním/TV
okně, jedno provedení na stisk, držení šipek, kanály a hlasitost, editace textu,
dialog Nastavení, opětovné připojení HDMI a příjem po restartu kiosku/Pi.

Místní ověření uspávání/PWR: **256 testů, OK, 1 vynechaný**. Zahrnuje
časování krátkého/dlouhého stisku, SYN_DROPPED, uspání/probuzení a obnovu
podsvitu na testovacím souboru, uvolnění skutečného pomocného procesu po EOF,
opakovanou systémovou přípravu s nahrazenými privilegovanými příkazy a
zachování konfigurace. V dočasném Xvfb skutečný XScreenSaver idle při
opakovaném vynucení ochrany TV pokračoval z 1202 na 1405 ms. Test neměl
fyzický podsvit, PWR ani CEC adaptér; tyto části vyžadují uvedenou akceptaci
na Pi. Na cíli nebyly z této vývojové relace provedeny žádné změny.

Místní ověření CEC příjmu: **271 testů, OK, 1 vynechaný**. Samostatných
14 CEC testů prošlo také na Xorg/Xvfb. Ověřen je skutečný Qt socket notifier
nad testovací rourou, simulované ioctl/fronty, filtrace adres a TX echo,
stáří zpráv, opakování a ztracené release, ztracené zprávy, Menu Status,
odpojení/přepnutí adaptéru, 25 konfigurací bez růstu deskriptorů, editory,
modální dialog otevřený během stisku OK a zachování DOBE profilu. ABI velikosti
a čísla ioctl se porovnala s programem přeloženým proti místním linuxovým
hlavičkám. Skutečné CEC ioctl na fyzickém adaptéru, TV a její předávaná tlačítka
tím ověřeny nejsou; na Pi nebyly provedeny vzdálené změny.

### DOBE: vlastní nabídka velké obrazovky a automatické napájení TV

DOBE nyní ovládá velkou obrazovku. Home (○ / Backspace) otevře průhlednou
nabídku aplikací povolených pro TV (`allowExternalDisplay`). Šipky vybírají,
OK spustí výběr na TV a Zpět nabídku zavře. Pokud na TV není obsah, první
stisk otevře nabídku. Používá se stejná instance aplikace a její stav jako
na malém displeji. Domácnost může dál sloužit jako místní ovládací aplikace
pomocí `canOverlayRemote`; zařazení do TV nabídky určuje její povolení TV.

Přesun tlačítkem TV i výběrem přes DOBE při nastaveném CEC adaptéru ověří
stav TV, při standby ji probudí s ověřením, oznámí HDMI kiosku jako aktivní
zdroj a pak přesune obsah. Chyba nechá obsah na malém displeji a zobrazí stav
v dolní stavové liště. Bez nastaveného CEC adaptéru zůstává ruční přesun.

Návrat obsahu na malý displej spustí čas nečinnosti: po 5 minutách se na TV
a místním displeji objeví upozornění, po celkem 10 minutách odejde CEC standby.
Nový požadavek na obsah časovače zruší. Samotná nabídka ani čekací obrazovka
se nepovažují za přehrávaný obsah. Automatika začíná návratem obsahu,
nikoli pouhým spuštěním kiosku.

DOBE používá běžné klávesové události: stejné namapované klávesy fyzické
klávesnice mají také TV význam. Modifikované zkratky zůstávají nativní.
Ovládání cizích externích oken tímto Qt routerem není podporováno.

Hamburger DOBE (≡ / F3) při živé TV postupně přepíná **detail pořadu →
detail stanice → EPG** na velké obrazovce. Zpět zavře informační vrstvu;
Home dál otevírá nabídku aplikací. Šipky nahoru/dolů prohlížejí stanice bez
přeladění přehrávání, vlevo/vpravo posouvají čas EPG po půlhodinách. OK v EPG
otevře detail pořadu vybrané stanice v prohlíženém čase. Tlačítko Přehrát
stanici v této vrstvě záměrně přeladí. EPG obsahuje data dodaná backendem.

Automatický přesun při chybějící odpovědi na počáteční dotaz na stav také
zkusí probuzení. Po ověřeném probuzení zjistí adresu kiosku a odešle nejprve
**Set Stream Path** (výběr HDMI), potom **Active Source** (HDMI kiosku).
Tím odpovídá ruční sekvenci probuzení, ověření stavu a výběru vstupu.

CEC tlačítka používají stejnou TV nabídku a směrování jako DOBE, nezávisle
na lokálním fokusu a vybrané aplikaci. V modálních dialozích zůstávají nativní
klávesy. Samotná TV ale musí tlačítka na CEC sběrnici předávat; některé TV je
posílají až vybranému HDMI / aktivnímu přehrávači. Start kiosku záměrně nemění
TV vstup. Příjem tedy není důkazem aktivního zdroje ani úspěšného probuzení.

Automatické probuzení zachovává `cec.receiveKeys`, aby příkaz Playback
nezapínal zpět průchod duplicitních kláves do jádra. Ověření zapnutí se při
standby nebo neznámé odpovědi opakuje nejvýše třikrát, s odstupem 4 sekund
mezi dotazy (každý dotaz má vlastní omezený čas). Chyba přesunu uvádí krok
CEC a stavová lišta se znovu zobrazí i po předchozím úspěšném přesunu.
Podrobné výsledky kroků hledej pod `mediakiosk.tv_session` v `session.log`
(spravovaná instance `state/mediakiosk/session.log`, běžná instalace
`~/.local/state/mediakiosk/session.log`; přímé `main.py` v terminálu).
