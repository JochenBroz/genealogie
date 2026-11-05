# CLAUDE.md – Genealogie (Familienchronik Hoffmann/Broz)

Ahnenforschungs-Projekt von Jochen: SQLite-Datenbank `genealogie.db` plus Python-Skripte und eine
lokale Flask-Web-App. Sprache in Gesprächen, UI-Texten, Commit-Messages und Doku: **Deutsch**.

## Dokumentation – zuerst lesen

@python/CLAUDE.md

- `ANFORDERUNGEN.md` – Anforderungen und Entscheidungslog (das *Warum*), Backlog. Vor nicht-trivialen
  Änderungen lesen, im selben Zug wie die Code-Änderung ergänzen.
- `GENEALOGIE_WEBAPP.md` – deutsche Technik-Übersicht (App, API, Skripte, Fallstricke, Verlauf).
- `GENEALOGIE_PROJEKT.md` (nur im claude.ai-Projekt) – Forschungsprotokoll mit Personen-/Familien-/
  Dokument-IDs, Quellen und offenen Fragen.

## Arbeitsregeln

1. **Erst Vorschläge, dann Code.** Varianten mit Vor-/Nachteilen vorstellen, Jochen entscheidet.
   UI-Prototyp und Backend gern in getrennten Stufen.
2. **Vor jeder schreibenden Aktion auf `genealogie.db`** (Import, SQL-Korrektur, `thumbs`):
   `./backups/backup_genealogie.sh` ausführen.
3. **Testen** gegen eine Kopie der DB; Python mit `python3 -m py_compile`, das in `app.py`
   eingebettete JavaScript mit `node --check`.
4. **Git:** nach sinnvollen Schritten committen (deutsche Message); **gepusht wird von Jochen**.
5. Alle Skripte aus diesem Ordner heraus starten (relative Pfade), z. B.
   `python3 python/app.py --db genealogie.db --docs Documents --proband 1`.
   Bei `doc_import.py` immer `--docs-dir Documents` angeben (Default `./docs` ist falsch).

## Fachliche Fallstricke

- **IDs sind kontextabhängig:** Personen-, Familien-, Event- und Dokument-IDs nie verwechseln
  (z. B. 318/319 sind Personen, keine Familien). Dokumente in der UI als „Dok <id>“.
- **Namenskorrekturen** nie per direktem `UPDATE name SET value=…`, wenn die `name`-Zeile von mehreren
  Personen genutzt wird – stattdessen neue Zeile anlegen (upsert) und `person_name` umhängen.
- **Strukturelle Familien-Änderungen** (Eltern umhängen) laufen manuell per SQL, danach
  `python3 python/rebuild_kekule.py --db genealogie.db --proband 1` (erst mit `--dry-run`).
- **Quellen gegenprüfen:** Daten über unabhängige Quellen plausibilisieren (z. B. Geburtsjahr eines
  Kindes vs. Heiratsjahr der Eltern). Unsichere Lesungen als `estimated` erfassen und vermerken.
- Frauen werden unter ihrem **Geburtsnamen** geführt.
