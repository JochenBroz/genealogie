-- Korrekturen nach Abgleich mit der Chronik Erwin Hoffmann (Entscheidung Jochen, 26.09.2026)
-- 1) Katharina Keßler (Kekulé 19): Geburtsjahr 1864 -> 1856 (Chronik Bild 155)
UPDATE person SET birth_year = 1856 WHERE id = 19 AND birth_year = 1864;
UPDATE event SET year = 1856,
       source = COALESCE(source,'') || ' | Jahr korrigiert 1864→1856 nach Chronik Erwin Hoffmann, Bild 155 (26.09.2026)'
 WHERE id = 38 AND event_type = 'birth' AND year = 1864;
-- 2) Mina Schild (Kekulé 9): Sterbeort Wiebelskirchen -> Neunkirchen (Ev. Krankenhaus, Chronik Bild 061)
UPDATE event SET place_id = (SELECT id FROM place WHERE historical_name = 'Neunkirchen'),
       notes = COALESCE(notes || ' | ', '') || 'Ev. Krankenhaus Neunkirchen (Chronik Erwin Hoffmann, Bild 061)',
       source = COALESCE(source,'') || ' | Sterbeort korrigiert Wiebelskirchen→Neunkirchen nach Chronik Erwin Hoffmann, Bild 061 (26.09.2026)'
 WHERE id = 14 AND event_type = 'death'
   AND place_id = (SELECT id FROM place WHERE historical_name = 'Wiebelskirchen');
