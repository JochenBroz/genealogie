-- ================================================================
-- Wiederherstellungs-Script genealogie.db
-- Nachzug aller Korrekturen vom heutigen Tag
-- Ausführen mit: sqlite3 genealogie.db < restore_korrekturen.sql
-- ================================================================

PRAGMA foreign_keys = ON;

-- ----------------------------------------------------------------
-- 1. Duplikate 602, 603, 604 bereinigen
-- ----------------------------------------------------------------
DELETE FROM person_name WHERE person_id IN (602, 603, 604);
DELETE FROM person WHERE id IN (602, 603, 604);

-- ----------------------------------------------------------------
-- 2. Ottilie Lander (id=384) – Geburtsjahr war fälschlich 1685
--    (das ist ihr Sterbejahr bzw. Heiratsjahr)
-- ----------------------------------------------------------------
UPDATE person SET birth_year=NULL, birth_month=NULL, birth_day=NULL,
    confidence='unknown' WHERE id=384;

-- Geburtsevent (id=593) korrigieren
UPDATE event SET year=NULL, confidence='unknown' WHERE id=593;

-- Heiratsevent (id=592) auf 1685 korrigieren
UPDATE event SET year=1685, month=NULL, day=NULL, confidence='ca' WHERE id=592;

-- Todesevent (id=594) auf 11.02.1685 korrigieren
UPDATE event SET year=1685, month=2, day=11, confidence='exact' WHERE id=594;

-- ----------------------------------------------------------------
-- 3. Dietrich Braun (id=383) – Tod 09.06.1700 Wiebelskirchen
-- ----------------------------------------------------------------
INSERT INTO event (event_type, year, month, day, place_id, confidence, source)
VALUES ('death', 1700, 6, 9,
    (SELECT id FROM place WHERE historical_name='Wiebelskirchen'),
    'exact', 'Ahnentafel Großvater');

INSERT INTO event_participant (event_id, person_id, role, confidence)
VALUES (last_insert_rowid(), 383, 'deceased', 'exact');

-- Dietrich als Bräutigam beim Heiratsevent 592
INSERT OR IGNORE INTO event_participant (event_id, person_id, role, confidence)
VALUES (592, 383, 'groom', 'ca');

-- ----------------------------------------------------------------
-- 4. Ruth Helene Lieselotte Commercon (id=7) – Tod 21.01.1979 Homburg
-- ----------------------------------------------------------------
INSERT INTO event (event_type, year, month, day, place_id, confidence, source)
VALUES ('death', 1979, 1, 21,
    (SELECT id FROM place WHERE historical_name='Homburg'),
    'exact', 'Ahnentafel Großvater');

INSERT INTO event_participant (event_id, person_id, role, confidence)
VALUES (last_insert_rowid(), 7, 'deceased', 'exact');

-- ----------------------------------------------------------------
-- 5. Klaus Ingo Hoffmann (id=2) – Tod 11.02.2023 St. Wendel
-- ----------------------------------------------------------------
INSERT INTO event (event_type, year, month, day, place_id, confidence, source)
VALUES ('death', 2023, 2, 11,
    (SELECT id FROM place WHERE historical_name='St. Wendel'),
    'exact', 'Familienwissen');

INSERT INTO event_participant (event_id, person_id, role, confidence)
VALUES (last_insert_rowid(), 2, 'deceased', 'exact');

-- ----------------------------------------------------------------
-- 6. Kirchlingen (Geburtsort Johannes Einz) – Geodaten ergänzen
-- ----------------------------------------------------------------
UPDATE place SET
    modern_name  = 'Kirchlindach',
    region       = 'Kanton Bern',
    country_code = 'CH',
    lat          = 46.980,
    lng          = 7.459,
    notes        = 'Historischer Name Kirchlingen, heute Kirchlindach, ca. 10 km nördlich von Bern. Herkunftsort der Familie Einz laut Häuser- und Familienchronik Ottweiler 1870.'
WHERE historical_name = 'Kirchlingen';

-- ----------------------------------------------------------------
-- 7. Einz-Linie: Familie 117 parent_2 auf NULL (Frau unbekannt)
--    und neue Familie 318 für Johannes Einz (606) → Johann Peter (234)
-- ----------------------------------------------------------------
UPDATE family SET parent_2_id = NULL WHERE id = 117;

-- Familie Johannes Einz (606) als Vater von Johannes (234)
INSERT OR IGNORE INTO family (parent_1_id, parent_2_id, union_type, confidence, notes)
VALUES (606, NULL, 'unknown', 'estimated',
    'Johannes Einz aus Kirchlingen/Kanton Bern, Schuster, †1730 Neunkirchen. Frau unbekannt. Quelle: Häuser- und Familienchronik Ottweiler 1870.');

INSERT OR IGNORE INTO family_child (family_id, child_id, relation_type, confidence)
SELECT MAX(id), 234, 'biological', 'exact' FROM family;

-- ----------------------------------------------------------------
-- 8. Reinshagen: Familie 317 (Johann Nicol. 598 + Barbara 599)
--    → Kind Johann Nicolaus (597)
-- ----------------------------------------------------------------
INSERT OR IGNORE INTO family (parent_1_id, parent_2_id, union_type, confidence, notes)
VALUES (598, 599, 'married', 'estimated',
    'Erste Ehe von Johann Nicol. Reinshagen (Helleparter) und Barbara. Quelle: Häuser- und Familienchronik Ottweiler 1870, S. 18. Heiratsdatum nicht überliefert, vor 1646.');

INSERT OR IGNORE INTO family_child (family_id, child_id, relation_type, confidence)
SELECT MAX(id), 597, 'biological', 'exact' FROM family;

-- ----------------------------------------------------------------
-- 9. document_person für document_id=7 (Häuserchronik Ottweiler)
--    Einz-Personen ergänzen
-- ----------------------------------------------------------------
INSERT OR IGNORE INTO document_person (document_id, person_id, person_role, confidence, notes)
VALUES
    (7, 606, 'mentioned', 'exact', 'Johannes Einz, Stammvater aus Kirchlingen/Bern, Schuster, †1730 Neunkirchen.'),
    (7, 171, 'mentioned', 'exact', 'Johann Peter Einz, geb. Wellesweiler, wohnte Oberbexbach.'),
    (7, 103, 'mentioned', 'exact', 'Johann Philipp Einz, Sohn II, geb. Oberbexbach, †29.09.1829.'),
    (7, 65,  'mentioned', 'exact', 'M. Katharina Philippina Einz, geb. 26.07.1788, Tochter II/2.'),
    (7, 607, 'mentioned', 'exact', 'Johann Jakob Einz, geb. 04.12.1786, Sohn II/1.'),
    (7, 608, 'mentioned', 'exact', 'Maria Elisabeth Einz, geb. 11.11.1790, Tochter II/3.'),
    (7, 609, 'mentioned', 'exact', 'Johann Philipp Einz, geb. 28.07.1795, Sohn II/4.'),
    (7, 610, 'mentioned', 'exact', 'Johann Georg Einz, geb. 07.10.1797, Sohn II/5.'),
    (7, 611, 'mentioned', 'exact', 'Louise Philippine Einz, geb. 12.12.1799, Tochter II/6.');

-- ----------------------------------------------------------------
-- Abschlusskontrolle
-- ----------------------------------------------------------------
SELECT '=== Personen ===' AS info, COUNT(*) AS anzahl FROM person
UNION ALL SELECT '=== Familien ===', COUNT(*) FROM family
UNION ALL SELECT '=== Events ===', COUNT(*) FROM event
UNION ALL SELECT '=== document_person ===', COUNT(*) FROM document_person;

SELECT 'Duplikate 602-604:', COUNT(*) FROM person WHERE id IN (602,603,604);
SELECT 'Klaus Ingo Tod:', year FROM event e
    JOIN event_participant ep ON ep.event_id=e.id
    WHERE ep.person_id=2 AND e.event_type='death';
SELECT 'Ruth Tod:', year FROM event e
    JOIN event_participant ep ON ep.event_id=e.id
    WHERE ep.person_id=7 AND e.event_type='death';
SELECT 'Dietrich Braun Tod:', year FROM event e
    JOIN event_participant ep ON ep.event_id=e.id
    WHERE ep.person_id=383 AND e.event_type='death';
