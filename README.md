# myHome

Minimalistischer, lokaler Mobile-Einstiegspunkt (PWA) für die internen Dienste auf dem Heimserver **sdev** (`192.168.0.165`).

## Aufruf

- **Im Heimnetz:** `http://192.168.0.165`
- **Aktuelle Dienste:**
  - `01` **Cockpit** (`https://192.168.0.165:9090`)
  - `02` **my Music** / OwnTone (`https://192.168.0.165:3443`)
  - `03` **Kunst Fileshare** / FileBrowser (`https://192.168.0.165:8443`)
  - `04` **Kunst-Archiv** / Werkverwaltung (`https://192.168.0.165:8444`)
  - `05` **Docker** / Dozzle (`https://192.168.0.165:8445`)
  - `06` **scanStudio** / Canon LiDE 400 (`https://192.168.0.165:8446`)

## Als Android-App installieren (PWA)

1. `http://192.168.0.165` in **Android Chrome** öffnen.
2. Für den vollwertigen **Standalone-Vollbildmodus + Offline-App-Shell** über eine lokale HTTP-IP einmalig in Chrome öffnen:
   - `chrome://flags/#unsafely-treat-insecure-origin-as-secure`
   - Auf **Enabled** setzen und `http://192.168.0.165` eintragen, Chrome neu starten.
3. Im Chrome-Menü (`⋮`) **„App installieren“** bzw. **„Zum Startbildschirm hinzufügen“** wählen.

## Neuen Dienst hinzufügen

Einfach einen Eintrag in `config/services.json` ergänzen — ein Container-Neubau ist **nicht** nötig:

```json
{
  "id": "scanner",
  "name": "Scannen",
  "description": "Dokumentenscanner",
  "url": "http://192.168.0.165:8010",
  "protocol": "http",
  "port": 8010,
  "check": {
    "type": "http",
    "url": "http://127.0.0.1:8010/",
    "timeoutMs": 1500
  }
}
```

Für reine TCP-Dienste (ohne HTTP) genügt `"check": { "type": "tcp", "host": "127.0.0.1", "port": 445, "timeoutMs": 1500 }`.

## Betrieb mit Docker

```bash
docker compose up -d --build
docker compose logs -f
```

## Tests ausführen

```bash
python3 -m unittest discover -s tests -v
~/.bun/bin/bun test
```
