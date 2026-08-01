# Familienchronik Hoffmann/Broz

*Von der handschriftlichen Ahnentafel des Großvaters zur interaktiven Ahnenkarte.*

Eine private Genealogie-Webanwendung: SQLite-Datenbank plus eine schlanke Flask-App, die
Ahnenfächer, Kartenansicht und Stammdatenblätter in einer einzigen Seite vereint — ganz ohne
Cloud, Account oder Drittanbieter.

![Ahnenkarte](screenshot-karte.png)

## Features

- **Ahnenfächer** — klassisches radiales Kekule-Diagramm als voller Kreis, Vater-/Mutterlinie
  farblich getrennt, jede Person per Klick als neuer Wurzelpunkt wählbar.
- **Ahnenkarte** — ein Punkt pro Geburts-/Sterbeort aller bekannten Vorfahren auf einer
  OpenStreetMap-Karte, Punktgröße nach Personenzahl, Farbverlauf von jüngster zu ältester
  Generation. Klick auf einen Ort faltet ihn zum **Ahnenkreis** auf: ein konzentrisches
  Ringdiagramm, das zeigt, welche Generationen an genau diesem Ort gelebt haben.
- **Stammdatenblatt** — Lebensdaten mit Konfidenz-Kennzeichnung, Namen inklusive
  Geburtsname/Namensänderungen, Familie, Geschwister, Kinder, verknüpfte Quellen und Dokumente.
- **Person anlegen/bearbeiten** direkt im Browser, mit Autocomplete für Orte, Personen und
  Familien.
- **Dokumentenverwaltung** mit Hash-Integritätsprüfung (Urkunden, Fotos, Scans).
- **GEDCOM-Export** für FamilySearch/Ancestry/Gramps, mit automatischer Anonymisierung
  lebender Personen.
- **Geocoding-Werkzeug** für die Orts-Tabelle (Nominatim/OpenStreetMap, mit Sicherheitsnetz
  gegen falsche Treffer).

![Ahnenfächer](screenshot-faecher.png)

## Loslegen

### Voraussetzungen

- Python 3.9 oder neuer
- `pip install flask` (Pillow optional, für Dokumenten-Thumbnails)

### Starten

```bash
git clone git@github.com:JochenBroz/genealogie.git
cd genealogie
pip install flask

python3 python/app.py --db genealogie.db --docs ./Documents --port 5000
```

Danach im Browser: **http://127.0.0.1:5000**

> Die eigentliche Datenbank (`genealogie.db`), Dokumente und Backups sind bewusst **nicht**
> Teil dieses Repositories (siehe `.gitignore`) — hier landen ausschließlich Code, Schema und
> Import-Vorlagen, keine echten Personendaten. Wer die App als Ausgangspunkt für eine eigene
> Familienforschung nutzen möchte, legt sich mit `SQLite/genealogie_schema_v3.sql` eine leere
> Datenbank an und befüllt sie über `python/person_add.py` oder `python/import_ahnen.py`.

## Projektstruktur

```
Genealogie/
├── python/app.py                    # Web-App (Flask, single-file)
├── python/*.py                      # CLI-Werkzeuge (Import, Export, Geocoding, Kekule …)
├── SQLite/genealogie_schema_v3.sql  # Datenbankschema
├── ANFORDERUNGEN.md                 # Anforderungen, Entscheidungen, Backlog
└── python/CLAUDE.md                 # technischer Überblick für die Code-Arbeit
```

## Datenmodell (Kurzfassung)

Normalisiert statt "eine große Personentabelle": Namen sind von Personen entkoppelt und
zeitlich gültig (Namensänderung bei Heirat), Eltern-Kind-Beziehungen laufen über `family`/
`family_child` statt über eine feste `parent_id`, und Lebensereignisse (Geburt, Tod, Heirat,
Auswanderung, …) sind ein generisches Event-Modell mit rollenbasierten Teilnehmern. Jede
Angabe trägt eine Konfidenz (`exact/ca/estimated/unknown`), die bis in den GEDCOM-Export und
die Web-UI durchgereicht wird. Details in `python/CLAUDE.md`.

## Scripts

| Script | Zweck |
|---|---|
| `app.py` | Web-Oberfläche (Suche, Ahnenfächer, Ahnenkarte, Stammdatenblatt) |
| `person_add.py` | Personen per JSON anlegen/aktualisieren (validiert vor dem Schreiben) |
| `import_ahnen.py` | Initialbefüllung aus einer Kekule-indizierten JSON-Datei |
| `rebuild_kekule.py` | Kekule-Nummerierung nach Strukturänderungen neu berechnen |
| `doc_import.py` | Dokumente importieren und Datei-Integrität prüfen |
| `gedcom_export.py` | Export nach GEDCOM, lebende Personen automatisch anonymisiert |
| `geocode_places.py` | Orte per OpenStreetMap geokodieren |

## Dokumentation

- **[ANFORDERUNGEN.md](ANFORDERUNGEN.md)** — das lebende Anforderungsdokument: was umgesetzt
  ist, welche Entscheidungen warum getroffen wurden, was noch aussteht.
- **[python/CLAUDE.md](python/CLAUDE.md)** — technischer Einstieg für die Arbeit am Code.

## Über dieses Projekt

Ausgangspunkt war die handschriftliche Ahnentafel meines Großvaters. Aus der Digitalisierung
wurde nach und nach eine vollständige Genealogie-Anwendung — Datenmodell, Web-UI, Kartendarstellung
und Import/Export-Werkzeuge, entstanden in enger Zusammenarbeit mit Claude: Ideen und
Testergebnisse von mir, Umsetzung, Gegenvorschläge und laufende Dokumentation von der KI. Das
Ergebnis wächst weiter, während neue Dokumente und Erkenntnisse aus der Familienforschung
dazukommen.

---

*Privates Projekt für die eigene Familienforschung — nicht zur Weiterverwendung mit fremden
Personendaten vorgesehen.*
