# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project overview

A personal genealogy (Ahnenforschung) toolkit: a SQLite database plus a set of standalone Python scripts (no package structure, no `requirements.txt`, no tests, no linter config). One script runs a local Flask web UI for browsing the family tree; the others are one-shot CLI tools for importing/exporting data. All UI text, CLI output, and most comments are in German — match that when editing user-facing strings.

This is a git repository with a private GitHub remote (`github.com/JochenBroz/genealogie`). `.gitignore` excludes the DB, backups, and the data/document staging folders (`Documents/`, `JSON/`, `toImport/`, `to-extern/`, `from-extern/`) — only code, schema, and JSON import files are tracked. Commit after meaningful changes with a descriptive German message; the user pushes personally (don't `git push`).

## Requirements & decision log

`../ANFORDERUNGEN.md` (project root) is the living requirements/backlog document and the actual source of truth for *why* the code looks the way it does — read it before non-trivial changes. Workflow: new ideas start as Backlog entries, get discussed (decisions and rationale recorded inline, including reversed/superseded decisions), then implemented and moved to the matching section (`A`–`F`) with a dated implementation note. Propose non-trivial changes before implementing them; update `ANFORDERUNGEN.md` and commit alongside the code change, not as an afterthought.

## Directory layout

This `python/` folder holds only the scripts. The actual data lives one level up, in the `Genealogie/` root:

```
Genealogie/
├── genealogie.db              # live SQLite database (also genealogie-1.db, "genealogie Kopie.db" as ad-hoc snapshots)
├── backups/                   # timestamped DB backups (genealogie_YYYYMMDD_HHMMSS.db)
├── Documents/                 # imported source documents (photos, scans, certificates…)
├── JSON/, toImport/, from-extern/, to-extern/  # staging areas for JSON import/export files
├── SQLite/genealogie_schema_v3.sql   # canonical schema (also duplicated under from-extern/)
└── python/                    # ← this directory, all scripts below
```

Every script defaults to a **relative** `--db genealogie.db` (and `app.py` to `--docs ./Documents`), which only resolves correctly if you run from the `Genealogie/` root, e.g.:

```bash
cd ..   # from python/ up to Genealogie/
python3 python/app.py --db genealogie.db --docs ./Documents
```
or pass explicit paths (`--db ../genealogie.db`) when running from inside `python/`.

## Running the scripts

No dependency manifest exists; install what's needed ad hoc:
```bash
pip install flask          # required by app.py / app-2.py
pip install Pillow         # optional, for doc_import.py thumbnails (degrades gracefully if absent)
pip install pymupdf        # optional, PDF thumbnails (first page) in doc_import.py (since 2026-11-05)
```

**Web UI** — `app.py --db genealogie.db --docs ./Documents --port 5000` (see "Two Flask apps" below).

**Import a person or update one** (`person_add.py`) — reads a JSON array of `{"action": "add"|"update", ...}` entries, validates every entry against the live DB *before* writing anything (two-phase: validate all, then import all):
```bash
python3 person_add.py import.json --db genealogie.db --dry-run   # preview first
python3 person_add.py import.json --db genealogie.db --verbose
```
Since v3 (2026-09-26) a JSON file can reference persons created earlier in the same file (`"ref": "x"` → `"@x"` wherever a person id is expected), link children via `{"typ": "kind_von", "eltern": [...]}` (family found or created), list multiple marriages, add `tod`/`heirat` in `update`, append notes (`notizen_anhaengen`) and set `event.source` via `quelle`. Any error in phase 2 now aborts and rolls back the whole run.

**Bulk ancestor import from JSON** (`import_ahnen.py`) — loads `ahnen_daten_gesamt.json` (a flat list keyed by Kekule number) in five ordered, independently re-runnable steps: `1 places`, `2 persons`, `3 events`, `4 families`, `5 ahnentafel`.
```bash
python3 import_ahnen.py --steps 1 2 --dry-run
python3 import_ahnen.py   # all steps
```

**Recompute Kekule numbers** after any parentage edit (`rebuild_kekule.py`) — re-derives `ahnentafel_entry` purely from `family`/`family_child`, diffs against what's stored, and reports added/changed/removed before writing:
```bash
python3 rebuild_kekule.py --db genealogie.db --proband 1 --dry-run
python3 rebuild_kekule.py --db genealogie.db --proband 1
```

**Document import/verification** (`doc_import.py`, subcommands):
```bash
python3 doc_import.py import photo.jpg --db genealogie.db --docs-dir ./Documents \
  --type photo --title "..." --date 1934-06-18 --person-id 4 --person-role subject
python3 doc_import.py verify genealogie.db --docs-dir ./Documents   # checks file_hash integrity
python3 doc_import.py list   genealogie.db
python3 doc_import.py thumbs genealogie.db --docs-dir ./Documents   # backfill missing thumbnails (--all, --dry-run)
```
`make_thumbnail()` flattens transparency onto white and applies EXIF orientation before saving JPEG (RGBA PNGs used to fail silently); PDFs are rendered via PyMuPDF. `app.py` serves thumbnails from the DB via `/api/thumb/<doc_id>`.
Note the default `--docs-dir` in `doc_import.py` is `./docs` (lowercase), but the real folder is `Documents/` (capital, as used by `app.py`'s `DOCS` default) — always pass `--docs-dir` explicitly to avoid writing into the wrong place.

**GEDCOM export** (`gedcom_export.py`) — for uploading to FamilySearch/Ancestry/Gramps. Living persons (no death event, born after `--cutoff`, default computed from current year) are anonymized by default:
```bash
python3 gedcom_export.py --db genealogie.db --out export.ged
python3 gedcom_export.py --db genealogie.db --out export.ged --include-living --verbose
```

**Geocode `place` rows** (`geocode_places.py`) — resolves `historical_name`/`modern_name` via Nominatim (OpenStreetMap), writes `lat`/`lng`. Safe by default: `--dry-run` first, only unambiguous matches are written unless `--write-warned`; distance-bias re-ranking (`--near`/`--radius`, default 80 km around Neunkirchen/Saar) picks the locally plausible candidate over global Nominatim "importance"; `--manual <place_id> <lat> <lng>` for one-off corrections. Rate-limited to ≥1 req/s per Nominatim's usage policy — a full `--dry-run` over ~120 places takes a couple of minutes.
```bash
python3 geocode_places.py --db genealogie.db --dry-run
python3 geocode_places.py --db genealogie.db --manual 97 49.4071 7.2107
```

## Two Flask apps — read this before editing either

`app.py` and `app-2.py` are two *different* UIs over the same DB/API shape, and the naming is misleading:

- **`app.py`** is the current one (its own docstring calls itself "v2"): a single-page, three-pane layout (search + a Fächer/Karte view-toggle on the left, Stammdatenblatt on the right), all in one file with an f-string `HTML` blob. The left pane has two interchangeable views sharing the same Proband/Generationstiefe controls: the classic Ahnenfächer (full-circle radial diagram on an inline `<canvas>`, Kekule-bit-position angles, `drawFaecher()`) and the Ahnenkarte (Leaflet/OSM map, one point per birthplace/deathplace sized by ancestor count, `renderKarte()`/`/api/karte/<pid>`) — clicking a map point expands it in-place into an "Ahnenkreis" (concentric per-generation ring SVG, `buildAhnenkreisSvg()`). This is the one to modify for UI work unless told otherwise. Highlighting (since 2026-11-05, C-012): hover uses `highlightPid`/`setHighlight()`, a person *set* uses `highlightSet`/`setHighlightSet()` (dims other map places); one orange style (`HL_FILL`/`HL_STROKE` in JS, `--hl-fill`/`--hl-stroke` in CSS) across fan, map points and Ahnenkreis segments; `updateKarteHighlight()` also draws temporary dashed "ghost" points for non-ancestors from `/api/karte`'s `others`. Document cards list co-linked persons (`others` from `/api/person`, role `author` excluded) via `toggleDocPersons()`/`jumpFromDoc()`. See `../GENEALOGIE_WEBAPP.md` for a German overview.
- **`app-2.py`** is the older, multi-page predecessor (separate `/person/<id>` and `/faecher/<id>` routes via `render_template_string`, Jinja `{{ }}` templating for the fan chart data). Treat it as legacy/reference, not the active app.

Both independently re-implement the same DB-reading helpers (`get_ancestors`, `build_stammdaten`, `search_persons`, the `NAME_SQL`/`FAECHER_QUERY` snippets, `person_name_at`/`pname`) — there is no shared module. If you fix a bug in one app's query logic, check whether the same bug exists in the other file.

## Data model (`SQLite/genealogie_schema_v3.sql`)

Core entities and how they connect — this shape is why the query helpers in `app.py` look the way they do:

- **`person`** — minimal biographical facts only (`sex`, `birth_year/month/day`, `birth_place_id`, `confidence`, `notes`). No name columns.
- **`name` + `person_name`** — names are decoupled from persons and *time-scoped*. `name_part` is one of `given/family/birth_name/alias`. `person_name.valid_from`/`valid_until` let a person's family name change over time (e.g. marriage). Given names are treated as constant (first match wins); family names are resolved "as of a year" by every helper named `pname`/`person_name_at`/`name_at`.
- **`family` + `family_child`** — there is no direct `person.parent_id`. A `family` row holds `parent_1_id`/`parent_2_id` (order is arbitrary at insert time — see below), and `family_child` links children to it with a `relation_type` (`biological/adoptive/step/foster`).
- **`event` + `event_participant` + `event_role`** — a generic events model (`birth/death/baptism/marriage/divorce/burial/emigration/immigration/residence/other`), with participants attached via role strings validated against the `event_role` catalog (roles are scoped per `event_type`, e.g. `groom`/`bride` only for `marriage`). Births and deaths are stored as `event` rows, not `person` columns beyond the birth basics duplicated onto `person` for convenience.
- **`document` + `document_person`/`document_event`/`document_family`** — hybrid storage: metadata, SHA-256 `file_hash`, and an optional ≤20KB JPEG `thumbnail` BLOB live in SQLite; the actual file lives on disk at a path relative to `--docs-dir`. `doc_import.py verify` re-hashes files on disk and flags drift.
- **`ahnentafel` + `ahnentafel_entry`** — precomputed Kekule ancestor numbering (see below) for one root/proband person, rebuilt by `rebuild_kekule.py` or `import_ahnen.py` step 5.
- **`confidence`** (`exact/ca/estimated/unknown`) appears on nearly every table — a source-reliability flag threaded through GEDCOM export (`CONF_PREFIX` maps it to `ABT`/`EST`/`BEF`) and the UI's "Datensicherheit" badge.

Useful ad-hoc lookups (from `person_add.py`'s own docstring):
```bash
sqlite3 genealogie.db "SELECT * FROM v_person_full WHERE nachname='Broz';"
sqlite3 genealogie.db "SELECT id, parent_1_id, parent_2_id FROM family;"
sqlite3 genealogie.db "SELECT role, event_type FROM event_role ORDER BY event_type;"
```
Views worth knowing: `v_person_full`, `v_vater`, `v_mutter`, `v_event_full`, `v_person_documents`.

### Kekule numbering convention

The fan chart and `ahnentafel_entry` both use Kekule-von-Stradonitz numbering: proband = 1, father = 2k, mother = 2k+1, recursively. Because `family.parent_1_id`/`parent_2_id` don't inherently encode which is the father, every traversal (`app.py:get_ancestors`, `rebuild_kekule.py:get_parents`, `import_ahnen.py:sex_from_kekule`) normalizes order by checking `person.sex`: if parent_1 is female and parent_2 is male, they're swapped before assigning 2k (father) / 2k+1 (mother). This logic is duplicated, not shared — keep any fix consistent across all three files.

## Conventions to preserve when editing

- Scripts default to safe, non-destructive dry runs (`--dry-run`) wherever they mutate the DB; validate-then-write two-phase import in `person_add.py` is intentional (all-or-nothing per invocation) — don't collapse it into a single pass.
- `INSERT OR IGNORE` + read-back is the established upsert pattern for `place`/`name` lookups (`upsert_place`/`upsert_name`/`get_or_create_*`) — reuse it rather than introducing `ON CONFLICT` clauses.
- `PRAGMA foreign_keys = ON` is set explicitly per-connection in scripts that write (SQLite doesn't enable it by default) — keep this when opening new write connections.
