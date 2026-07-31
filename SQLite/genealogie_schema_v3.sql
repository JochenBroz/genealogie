-- =============================================================
--  Genealogie-Datenbank Schema  v3
--  SQLite  |  UTF-8  |  PRAGMA foreign_keys=ON
--  Neu in v3:
--    - document          (Metadaten + Hash + Thumbnail)
--    - document_person   (Brücke Dokument ↔ Person)
--    - document_event    (Brücke Dokument ↔ Event)
--    - document_family   (Brücke Dokument ↔ Familie)
-- =============================================================

PRAGMA foreign_keys = ON;
PRAGMA journal_mode  = WAL;

-- -------------------------------------------------------------
-- 1. ORTE
-- -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS place (
    id              INTEGER PRIMARY KEY,
    historical_name TEXT    NOT NULL,
    modern_name     TEXT,
    region          TEXT,
    country_code    TEXT    DEFAULT 'DE',
    lat             REAL,
    lng             REAL,
    notes           TEXT,
    UNIQUE (historical_name)
);

-- -------------------------------------------------------------
-- 2. NAMEN
-- -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS name (
    id          INTEGER PRIMARY KEY,
    value       TEXT    NOT NULL,
    name_part   TEXT    NOT NULL
                CHECK (name_part IN ('given','family','birth_name','alias')),
    UNIQUE (value, name_part)
);

-- -------------------------------------------------------------
-- 3. PERSONEN
-- -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS person (
    id              INTEGER PRIMARY KEY,
    sex             TEXT    CHECK (sex IN ('M','F','X') OR sex IS NULL),
    birth_year      INTEGER,
    birth_month     INTEGER CHECK (birth_month BETWEEN 1 AND 12
                                   OR birth_month IS NULL),
    birth_day       INTEGER CHECK (birth_day   BETWEEN 1 AND 31
                                   OR birth_day   IS NULL),
    birth_place_id  INTEGER REFERENCES place(id),
    confidence      TEXT    NOT NULL DEFAULT 'exact'
                    CHECK (confidence IN
                           ('exact','ca','estimated','unknown')),
    notes           TEXT
);

-- -------------------------------------------------------------
-- 4. NAMEN-ZUORDNUNG
-- -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS person_name (
    id          INTEGER PRIMARY KEY,
    person_id   INTEGER NOT NULL REFERENCES person(id) ON DELETE CASCADE,
    name_id     INTEGER NOT NULL REFERENCES name(id),
    name_part   TEXT    NOT NULL
                CHECK (name_part IN
                       ('given','family','birth_name','alias')),
    valid_from  INTEGER,
    valid_until INTEGER,
    sort_order  INTEGER NOT NULL DEFAULT 1,
    UNIQUE (person_id, name_id)
);

-- -------------------------------------------------------------
-- 5. FAMILIE
-- -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS family (
    id              INTEGER PRIMARY KEY,
    parent_1_id     INTEGER REFERENCES person(id),
    parent_2_id     INTEGER REFERENCES person(id),
    union_type      TEXT    NOT NULL DEFAULT 'unknown'
                    CHECK (union_type IN
                           ('married','partnership','unknown','none')),
    confidence      TEXT    NOT NULL DEFAULT 'exact'
                    CHECK (confidence IN
                           ('exact','ca','estimated','unknown')),
    notes           TEXT,
    CHECK (parent_1_id IS NULL OR parent_2_id IS NULL
           OR parent_1_id != parent_2_id)
);

-- -------------------------------------------------------------
-- 6. FAMILIE ↔ KIND
-- -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS family_child (
    id              INTEGER PRIMARY KEY,
    family_id       INTEGER NOT NULL REFERENCES family(id)
                            ON DELETE CASCADE,
    child_id        INTEGER NOT NULL REFERENCES person(id)
                            ON DELETE CASCADE,
    relation_type   TEXT    NOT NULL DEFAULT 'biological'
                    CHECK (relation_type IN
                           ('biological','adoptive','step','foster')),
    confidence      TEXT    NOT NULL DEFAULT 'exact'
                    CHECK (confidence IN
                           ('exact','ca','estimated','unknown')),
    UNIQUE (family_id, child_id)
);

-- -------------------------------------------------------------
-- 7. ROLLEN-KATALOG
-- -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS event_role (
    id          INTEGER PRIMARY KEY,
    role        TEXT    NOT NULL,
    event_type  TEXT,
    description TEXT,
    UNIQUE (role, event_type)
);

INSERT OR IGNORE INTO event_role (role, event_type, description) VALUES
  ('newborn',    'birth',       'Das geborene Kind'),
  ('mother',     'birth',       'Gebärende Mutter'),
  ('father',     'birth',       'Anwesender Vater'),
  ('midwife',    'birth',       'Hebamme'),
  ('physician',  'birth',       'Geburtsarzt/-ärztin'),
  ('witness',    'birth',       'Zeuge (Geburtsurkunde)'),
  ('groom',      'marriage',    'Bräutigam'),
  ('bride',      'marriage',    'Braut'),
  ('officiant',  'marriage',    'Priester / Standesbeamter'),
  ('witness',    'marriage',    'Trauzeuge'),
  ('guest',      'marriage',    'Hochzeitsgast'),
  ('deceased',   'death',       'Verstorbene Person'),
  ('informant',  'death',       'Meldende Person (Sterbeurkunde)'),
  ('witness',    'death',       'Zeuge (Sterbeurkunde)'),
  ('baptized',   'baptism',     'Täufling'),
  ('priest',     'baptism',     'Taufpriester'),
  ('godparent',  'baptism',     'Taufpate / Taufpatin'),
  ('emigrant',   'emigration',  'Auswandernde Person'),
  ('immigrant',  'immigration', 'Einwandernde Person'),
  ('participant', NULL,         'Allgemeine Beteiligung');

-- -------------------------------------------------------------
-- 8. EREIGNISSE
-- -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS event (
    id          INTEGER PRIMARY KEY,
    event_type  TEXT    NOT NULL
                CHECK (event_type IN (
                    'birth','death','baptism','marriage','divorce',
                    'burial','emigration','immigration',
                    'residence','other'
                )),
    year        INTEGER,
    month       INTEGER CHECK (month BETWEEN 1 AND 12
                                OR month IS NULL),
    day         INTEGER CHECK (day   BETWEEN 1 AND 31
                                OR day   IS NULL),
    place_id    INTEGER REFERENCES place(id),
    confidence  TEXT    NOT NULL DEFAULT 'exact'
                CHECK (confidence IN
                       ('exact','ca','estimated','unknown')),
    source      TEXT,
    notes       TEXT
);

-- -------------------------------------------------------------
-- 9. EREIGNIS-TEILNEHMER
-- -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS event_participant (
    id          INTEGER PRIMARY KEY,
    event_id    INTEGER NOT NULL REFERENCES event(id)
                        ON DELETE CASCADE,
    person_id   INTEGER          REFERENCES person(id)
                        ON DELETE SET NULL,
    role        TEXT    NOT NULL,
    confidence  TEXT    NOT NULL DEFAULT 'exact'
                CHECK (confidence IN
                       ('exact','ca','estimated','unknown')),
    notes       TEXT,
    UNIQUE (event_id, person_id, role)
);

-- -------------------------------------------------------------
-- 10. FAMILIE ↔ EREIGNIS
-- -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS family_event (
    id          INTEGER PRIMARY KEY,
    family_id   INTEGER NOT NULL REFERENCES family(id)
                        ON DELETE CASCADE,
    event_id    INTEGER NOT NULL REFERENCES event(id)
                        ON DELETE CASCADE,
    UNIQUE (family_id, event_id)
);

-- -------------------------------------------------------------
-- 11. DOKUMENTE
--
--  Speicherstrategie: Hybrid
--    • Metadaten, Hash, Thumbnail  → SQLite (diese Tabelle)
--    • Originaldatei               → Dateisystem (file_path)
--
--  file_path: relativer Pfad ab einem konfigurierten Basisverz.
--             z.B. "photos/1934_hochzeit.jpg"
--             Absoluter Pfad wird zur Laufzeit zusammengesetzt.
--
--  file_hash: SHA-256 des Originals als Hex-String (64 Zeichen)
--             Ermöglicht Integritätsprüfung: Datei verschoben/
--             verändert → Hash stimmt nicht mehr überein.
--
--  thumbnail: JPEG-Vorschau, ≤ 20 KB
--             Ausnahme vom "kein BLOB"-Prinzip:
--             Winzige Vorschau für UI ohne Dateizugriff.
--             NULL wenn nicht anwendbar (z.B. PDF ohne Preview).
--
--  doc_type: Vokabular
--    photo       Foto (Porträt, Gruppen-, Hochzeitsfoto …)
--    certificate Urkunde (Geburt, Tod, Heirat, Taufe …)
--    scan        Scan eines handschriftlichen Dokuments
--    id_card     Ausweis, Pass, Legitimation
--    letter      Brief, Postkarte
--    map         Landkarte, Lageplan
--    newspaper   Zeitungsausschnitt
--    other       Sonstiges
-- -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS document (
    id          INTEGER PRIMARY KEY,
    doc_type    TEXT    NOT NULL DEFAULT 'other'
                CHECK (doc_type IN (
                    'photo','certificate','scan',
                    'id_card','letter','map','newspaper','other'
                )),
    title       TEXT    NOT NULL,
    description TEXT,
    date_year   INTEGER,
    date_month  INTEGER CHECK (date_month BETWEEN 1 AND 12
                                OR date_month IS NULL),
    date_day    INTEGER CHECK (date_day   BETWEEN 1 AND 31
                                OR date_day   IS NULL),

    -- Dateisystem
    file_path   TEXT    NOT NULL,          -- relativ zum docs/-Basisverz.
    file_hash   TEXT    NOT NULL,          -- SHA-256, 64 Hex-Zeichen
    file_size   INTEGER NOT NULL,          -- Bytes
    mime_type   TEXT    NOT NULL           -- z.B. 'image/jpeg', 'application/pdf'
                DEFAULT 'application/octet-stream',

    -- Vorschau (Ausnahme-BLOB, nur kleine Thumbnails)
    thumbnail   BLOB,                      -- JPEG, ≤ 20 KB, NULL wenn n/a

    -- Herkunft & Qualität
    source      TEXT,                      -- "Landesarchiv Saarland, Sign. XY"
    confidence  TEXT    NOT NULL DEFAULT 'exact'
                CHECK (confidence IN
                       ('exact','ca','estimated','unknown')),
    notes       TEXT,
    created_at  TEXT    DEFAULT (datetime('now')),

    -- Eindeutigkeit: gleiche Datei nicht doppelt importieren
    UNIQUE (file_hash)
);

-- -------------------------------------------------------------
-- 12. BRÜCKE: Dokument ↔ Person
--
--  person_role: Rolle der Person auf/in diesem Dokument
--    subject     Person ist Hauptmotiv (Porträtfoto, Ausweis)
--    mentioned   Person wird im Dokument erwähnt
--    author      Person hat das Dokument erstellt
--    visible     Person auf Foto erkennbar (nicht Hauptmotiv)
-- -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS document_person (
    id          INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES document(id)
                        ON DELETE CASCADE,
    person_id   INTEGER NOT NULL REFERENCES person(id)
                        ON DELETE CASCADE,
    person_role TEXT    NOT NULL DEFAULT 'subject'
                CHECK (person_role IN
                       ('subject','mentioned','author','visible')),
    confidence  TEXT    NOT NULL DEFAULT 'exact'
                CHECK (confidence IN
                       ('exact','ca','estimated','unknown')),
    notes       TEXT,
    UNIQUE (document_id, person_id, person_role)
);

-- -------------------------------------------------------------
-- 13. BRÜCKE: Dokument ↔ Event
--
--  doc_role: Bezug des Dokuments zum Event
--    primary_source  Dokument ist Primärquelle (Geburtsurkunde)
--    photo           Foto vom Event (Hochzeitsfoto)
--    secondary       Sekundärquelle (Zeitungsbericht)
-- -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS document_event (
    id          INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES document(id)
                        ON DELETE CASCADE,
    event_id    INTEGER NOT NULL REFERENCES event(id)
                        ON DELETE CASCADE,
    doc_role    TEXT    NOT NULL DEFAULT 'primary_source'
                CHECK (doc_role IN
                       ('primary_source','photo','secondary')),
    notes       TEXT,
    UNIQUE (document_id, event_id)
);

-- -------------------------------------------------------------
-- 14. BRÜCKE: Dokument ↔ Familie
--
--  Für Dokumente die sich auf eine Familie als Ganzes beziehen
--  (Familienstammbuch, Familienfoto, Heiratsurkunde die der
--  family direkt zugeordnet werden soll).
-- -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS document_family (
    id          INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES document(id)
                        ON DELETE CASCADE,
    family_id   INTEGER NOT NULL REFERENCES family(id)
                        ON DELETE CASCADE,
    doc_role    TEXT    NOT NULL DEFAULT 'primary_source'
                CHECK (doc_role IN
                       ('primary_source','photo','secondary')),
    notes       TEXT,
    UNIQUE (document_id, family_id)
);

-- -------------------------------------------------------------
-- 15. AHNENTAFEL
-- -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ahnentafel (
    id              INTEGER PRIMARY KEY,
    title           TEXT    NOT NULL,
    root_person_id  INTEGER NOT NULL REFERENCES person(id),
    created_at      TEXT    DEFAULT (date('now'))
);

CREATE TABLE IF NOT EXISTS ahnentafel_entry (
    id              INTEGER PRIMARY KEY,
    ahnentafel_id   INTEGER NOT NULL REFERENCES ahnentafel(id)
                            ON DELETE CASCADE,
    person_id       INTEGER NOT NULL REFERENCES person(id),
    kekule_nr       INTEGER NOT NULL,
    UNIQUE (ahnentafel_id, kekule_nr),
    UNIQUE (ahnentafel_id, person_id)
);

-- =============================================================
--  TRIGGER
-- =============================================================

CREATE TRIGGER IF NOT EXISTS trg_no_circular_family
BEFORE INSERT ON family_child
BEGIN
    SELECT RAISE(ABORT,
        'Zirkularität: Kind ist bereits Elternteil dieser Familie')
    WHERE NEW.child_id IN (
        SELECT parent_1_id FROM family
        WHERE id = NEW.family_id AND parent_1_id IS NOT NULL
        UNION
        SELECT parent_2_id FROM family
        WHERE id = NEW.family_id AND parent_2_id IS NOT NULL
    );
END;

CREATE TRIGGER IF NOT EXISTS trg_no_duplicate_parent
BEFORE INSERT ON family
BEGIN
    SELECT RAISE(ABORT,
        'parent_1 und parent_2 dürfen nicht identisch sein')
    WHERE NEW.parent_1_id IS NOT NULL
      AND NEW.parent_1_id = NEW.parent_2_id;
END;

CREATE TRIGGER IF NOT EXISTS trg_role_matches_event_type
BEFORE INSERT ON event_participant
BEGIN
    SELECT RAISE(ABORT, 'Rolle passt nicht zum Event-Typ')
    WHERE NOT EXISTS (
        SELECT 1 FROM event_role er
        JOIN  event e ON e.id = NEW.event_id
        WHERE er.role = NEW.role
          AND (er.event_type = e.event_type
               OR er.event_type IS NULL)
    );
END;

CREATE TRIGGER IF NOT EXISTS trg_kekule_sex_hint
BEFORE INSERT ON ahnentafel_entry
WHEN NEW.kekule_nr > 1
BEGIN
    SELECT RAISE(IGNORE)
    WHERE (NEW.kekule_nr % 2 = 0
           AND (SELECT sex FROM person
                WHERE id = NEW.person_id) = 'F')
       OR (NEW.kekule_nr % 2 = 1
           AND (SELECT sex FROM person
                WHERE id = NEW.person_id) = 'M');
END;

-- Dokument-Hash darf nicht verändert werden
-- (Integrität: Hash muss zur Original-Datei passen)
CREATE TRIGGER IF NOT EXISTS trg_document_hash_immutable
BEFORE UPDATE OF file_hash ON document
BEGIN
    SELECT RAISE(ABORT,
        'file_hash ist unveraenderlich - neues Dokument anlegen statt Hash aendern')
    WHERE NEW.file_hash != OLD.file_hash;
END;

-- Thumbnail-Größe begrenzen (20 KB = 20480 Byte)
CREATE TRIGGER IF NOT EXISTS trg_thumbnail_size
BEFORE INSERT ON document
WHEN NEW.thumbnail IS NOT NULL
BEGIN
    SELECT RAISE(ABORT,
        'Thumbnail zu groß – maximal 20 KB erlaubt')
    WHERE length(NEW.thumbnail) > 20480;
END;

-- =============================================================
--  VIEWS
-- =============================================================

CREATE VIEW IF NOT EXISTS v_vater AS
SELECT fc.child_id, p.id AS vater_id, f.id AS family_id
FROM family_child fc
JOIN family f ON f.id = fc.family_id
JOIN person p ON p.id IN (f.parent_1_id, f.parent_2_id)
             AND p.sex = 'M';

CREATE VIEW IF NOT EXISTS v_mutter AS
SELECT fc.child_id, p.id AS mutter_id, f.id AS family_id
FROM family_child fc
JOIN family f ON f.id = fc.family_id
JOIN person p ON p.id IN (f.parent_1_id, f.parent_2_id)
             AND p.sex = 'F';

CREATE VIEW IF NOT EXISTS v_person_full AS
SELECT
    p.id,
    p.sex,
    p.birth_year,
    p.birth_month,
    p.birth_day,
    p.confidence,
    pl.historical_name  AS birth_place,
    pl.modern_name      AS birth_place_modern,
    pl.lat, pl.lng,
    (SELECT n.value FROM person_name pn
     JOIN name n ON n.id = pn.name_id
     WHERE pn.person_id = p.id AND pn.name_part = 'given'
     ORDER BY pn.sort_order LIMIT 1)  AS vorname,
    (SELECT n.value FROM person_name pn
     JOIN name n ON n.id = pn.name_id
     WHERE pn.person_id = p.id AND pn.name_part = 'family'
     ORDER BY pn.sort_order LIMIT 1)  AS nachname,
    (SELECT n.value FROM person_name pn
     JOIN name n ON n.id = pn.name_id
     WHERE pn.person_id = p.id AND pn.name_part = 'birth_name'
     ORDER BY pn.sort_order LIMIT 1)  AS geburtsname
FROM person p
LEFT JOIN place pl ON pl.id = p.birth_place_id;

CREATE VIEW IF NOT EXISTS v_event_full AS
SELECT
    e.id,
    e.event_type,
    e.year, e.month, e.day,
    e.confidence,
    e.source,
    pl.historical_name AS place_name,
    GROUP_CONCAT(
        COALESCE(
            (SELECT n.value FROM person_name pn
             JOIN name n ON n.id = pn.name_id
             WHERE pn.person_id = ep.person_id
               AND pn.name_part = 'given' LIMIT 1), '?'
        ) || ' ' ||
        COALESCE(
            (SELECT n.value FROM person_name pn
             JOIN name n ON n.id = pn.name_id
             WHERE pn.person_id = ep.person_id
               AND pn.name_part = 'family' LIMIT 1), '?'
        ) || ' [' || ep.role || ']', ' | '
    ) AS teilnehmer
FROM event e
LEFT JOIN place pl         ON pl.id  = e.place_id
LEFT JOIN event_participant ep ON ep.event_id = e.id
GROUP BY e.id;

-- Alle Dokumente einer Person (über alle Brücken)
CREATE VIEW IF NOT EXISTS v_person_documents AS
SELECT
    d.id          AS doc_id,
    d.doc_type,
    d.title,
    d.date_year,
    d.mime_type,
    d.file_path,
    d.file_hash,
    dp.person_id,
    dp.person_role,
    dp.confidence,
    'direct'      AS link_type
FROM document d
JOIN document_person dp ON dp.document_id = d.id
UNION ALL
-- Dokumente über Events der Person
SELECT
    d.id, d.doc_type, d.title, d.date_year,
    d.mime_type, d.file_path, d.file_hash,
    ep.person_id,
    'event_' || de.doc_role AS person_role,
    de.doc_role AS confidence,
    'via_event'  AS link_type
FROM document d
JOIN document_event de     ON de.document_id = d.id
JOIN event_participant ep  ON ep.event_id    = de.event_id
WHERE ep.person_id IS NOT NULL;

-- =============================================================
--  INDIZES
-- =============================================================
CREATE INDEX IF NOT EXISTS idx_person_birth_place  ON person(birth_place_id);
CREATE INDEX IF NOT EXISTS idx_person_name_person  ON person_name(person_id);
CREATE INDEX IF NOT EXISTS idx_person_name_name    ON person_name(name_id);
CREATE INDEX IF NOT EXISTS idx_family_parent1      ON family(parent_1_id);
CREATE INDEX IF NOT EXISTS idx_family_parent2      ON family(parent_2_id);
CREATE INDEX IF NOT EXISTS idx_family_child_family ON family_child(family_id);
CREATE INDEX IF NOT EXISTS idx_family_child_child  ON family_child(child_id);
CREATE INDEX IF NOT EXISTS idx_event_place         ON event(place_id);
CREATE INDEX IF NOT EXISTS idx_event_year          ON event(year);
CREATE INDEX IF NOT EXISTS idx_ep_event            ON event_participant(event_id);
CREATE INDEX IF NOT EXISTS idx_ep_person           ON event_participant(person_id);
CREATE INDEX IF NOT EXISTS idx_ep_role             ON event_participant(role);
CREATE INDEX IF NOT EXISTS idx_family_event_fam    ON family_event(family_id);
CREATE INDEX IF NOT EXISTS idx_family_event_ev     ON family_event(event_id);
CREATE INDEX IF NOT EXISTS idx_doc_type            ON document(doc_type);
CREATE INDEX IF NOT EXISTS idx_doc_hash            ON document(file_hash);
CREATE INDEX IF NOT EXISTS idx_doc_year            ON document(date_year);
CREATE INDEX IF NOT EXISTS idx_doc_person_doc      ON document_person(document_id);
CREATE INDEX IF NOT EXISTS idx_doc_person_per      ON document_person(person_id);
CREATE INDEX IF NOT EXISTS idx_doc_event_doc       ON document_event(document_id);
CREATE INDEX IF NOT EXISTS idx_doc_event_ev        ON document_event(event_id);
CREATE INDEX IF NOT EXISTS idx_doc_family_doc      ON document_family(document_id);
CREATE INDEX IF NOT EXISTS idx_doc_family_fam      ON document_family(family_id);
CREATE INDEX IF NOT EXISTS idx_ahnen_entry_person  ON ahnentafel_entry(person_id);
