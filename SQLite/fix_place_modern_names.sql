-- fix_place_modern_names.sql (B-006)
-- modern_name für Orte nachtragen, die Nominatim unter der historischen
-- Schreibweise nicht findet. Die historische Schreibweise bleibt unangetastet;
-- geocode_places.py bevorzugt modern_name bei der Suche.
--
-- Anwenden:   sqlite3 genealogie.db < SQLite/fix_place_modern_names.sql
-- Danach:     python3 python/geocode_places.py --db genealogie.db --dry-run
--             (die Orte haben weiterhin lat/lng = NULL und werden neu versucht)

-- ── Sichere Fälle ────────────────────────────────────────────────────────────
-- J/I-Verwechslung alter Schrift (Fraktur/Kurrent):
UPDATE place SET modern_name = 'Imsweiler'                WHERE id = 41;  -- "Jmsweiler"
UPDATE place SET modern_name = 'Ixheim, Zweibrücken'      WHERE id = 42;  -- "Jxheim"

-- Verkürzte/abweichende Schreibweisen:
UPDATE place SET modern_name = 'Herren-Sulzbach'          WHERE id = 35;  -- "Herrensulzbach" (Lkr. Kusel)
UPDATE place SET modern_name = 'Niederlinxweiler'         WHERE id = 68;  -- "Niederlinxweil"
UPDATE place SET modern_name = 'Oberlinxweiler'           WHERE id = 70;  -- "O.Linxweil"
UPDATE place SET modern_name = 'Schiffweiler'             WHERE id = 83;  -- "Schiffweile" (Tippfehler;
                                                                          -- ACHTUNG: Dublette zum bestehenden
                                                                          -- Ort "Schiffweiler" – ggf. später mergen)
UPDATE place SET modern_name = 'Sinnerthal, Neunkirchen'  WHERE id = 89;  -- "Sinnertal"

-- Polnische Herkunft der Kukfisz-Linie (Josef Kukfisz *1856):
UPDATE place SET modern_name = 'Rozdrażewo', country_code = 'PL' WHERE id = 80;  -- "Rozdrazewo"

-- ── Wahrscheinlich, aber bitte prüfen ───────────────────────────────────────
-- Kindenheim (Leiningerland/Pfalz)? "Kindernheim" mit eingeschobenem r wäre plausibel.
-- Maria Elisabetha Krickmann *1674.
UPDATE place SET modern_name = 'Kindenheim'               WHERE id = 46;  -- "Kindernheim"

-- ── Unsichere Fälle: erst recherchieren, dann einkommentieren ───────────────
-- [ 20] "Crummenau"   → Krummenau? (Hunsrück, RLP?) – Wendel *1832, Reuter *1858
-- UPDATE place SET modern_name = 'Krummenau' WHERE id = 20;
--
-- [ 26] "Exweiler"    → unklar; evtl. Eiweiler (mehrere im Saarland) oder Wüstung.
--                       Kremp *1685 – Familie auch in Herren-Sulzbach (Lkr. Kusel).
--
-- [ 58] "Maurenbach"  → unklar. Johann Jost Hild *1683.
--
-- [ 76] "Reichelsh"   → Reichelsheim – aber welches? (Odenwald / Wetterau)
-- UPDATE place SET modern_name = 'Reichelsheim' WHERE id = 76;
--
-- [ 79] "Rosentalerhof" → Rosenthalerhof (Pfalz, bei Kerzenheim)? Anna Maria Kurz *1680.
-- UPDATE place SET modern_name = 'Rosenthalerhof, Kerzenheim' WHERE id = 79;
--
-- [ 87] "Schorrbach"  → evtl. Schorbach (Pays de Bitche, Moselle, Frankreich)?
--                       Passt zur offenen Forschungsfrage Familie Schild/Schilt (*1688).
-- UPDATE place SET modern_name = 'Schorbach', country_code = 'FR' WHERE id = 87;
--
-- [107] "Weitsberg"   → unklar. Katharina Krämer *1689.
