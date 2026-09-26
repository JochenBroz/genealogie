-- Manuelle Koordinaten für Orte, die geocode_places.py (Umkreis-Bias Neunkirchen) nicht gesetzt hat.
-- Vorschlag 26.09.2026 – Genauigkeit: Ortsmitte; "ca." = nur ungefähr (Kleinstort, aus Lagebeschreibung).
-- Nur Orte ohne Koordinaten werden angefasst (AND lat IS NULL).
BEGIN;
UPDATE place SET lat=49.8728, lng=8.6512, notes=COALESCE(notes||' | ','')||'Koordinaten manuell 26.09.2026' WHERE id=146 AND lat IS NULL; -- Darmstadt
UPDATE place SET lat=52.1380, lng=10.9670, notes=COALESCE(notes||' | ','')||'Koordinaten manuell 26.09.2026' WHERE id=147 AND lat IS NULL; -- Schöningen
UPDATE place SET lat=50.1109, lng=8.6821, notes=COALESCE(notes||' | ','')||'Koordinaten manuell 26.09.2026' WHERE id=149 AND lat IS NULL; -- Frankfurt am Main
UPDATE place SET lat=49.1040, lng=6.7070, country_code='FR', modern_name='Saint-Avold', notes=COALESCE(notes||' | ','')||'Koordinaten manuell 26.09.2026' WHERE id=158 AND lat IS NULL; -- St. Avold
UPDATE place SET lat=50.9990, lng=3.3270, country_code='BE', modern_name='Tielt', notes=COALESCE(notes||' | ','')||'Thielt = Tielt (Westflandern); Koordinaten manuell 26.09.2026' WHERE id=153 AND lat IS NULL;
UPDATE place SET lat=50.3249, lng=18.7857, country_code='PL', modern_name='Zabrze', notes=COALESCE(notes||' | ','')||'Hindenburg O.S. = Zabrze; Koordinaten manuell 26.09.2026' WHERE id=138 AND lat IS NULL;
UPDATE place SET lat=53.5720, lng=10.0150, modern_name='Hamburg-Uhlenhorst', notes=COALESCE(notes||' | ','')||'Koordinaten manuell 26.09.2026' WHERE id=139 AND lat IS NULL;
UPDATE place SET lat=53.5670, lng=10.0290, modern_name='Hamburg (Frauenklinik Finkenau)', notes=COALESCE(notes||' | ','')||'Finkenau = Frauenklinik in Hamburg-Uhlenhorst; Koordinaten manuell 26.09.2026' WHERE id=141 AND lat IS NULL;
UPDATE place SET lat=49.5383, lng=7.3988, notes=COALESCE(notes||' | ','')||'Koordinaten manuell 26.09.2026' WHERE id=131 AND lat IS NULL; -- Kusel
UPDATE place SET lat=49.6090, lng=7.4247, notes=COALESCE(notes||' | ','')||'Koordinaten manuell 26.09.2026 (Wikipedia)' WHERE id=132 AND lat IS NULL; -- Erzweiler
UPDATE place SET lat=53.5550, lng=10.7730, notes=COALESCE(notes||' | ','')||'Koordinaten manuell 26.09.2026' WHERE id=130 AND lat IS NULL; -- Gudow
UPDATE place SET lat=51.1770, lng=7.0630, modern_name='Solingen-Dorp', notes=COALESCE(notes||' | ','')||'Koordinaten manuell 26.09.2026' WHERE id=136 AND lat IS NULL;
UPDATE place SET lat=51.1840, lng=7.0460, notes=COALESCE(notes||' | ','')||'Koordinaten manuell 26.09.2026' WHERE id=137 AND lat IS NULL; -- Solingen-Wald
UPDATE place SET lat=49.0510, lng=8.2580, modern_name='Wörth am Rhein', notes=COALESCE(notes||' | ','')||'Annahme Wörth am Rhein (Nachbarort von Jockgrim, Bild 184); Koordinaten manuell 26.09.2026' WHERE id=151 AND lat IS NULL;
UPDATE place SET lat=50.0440, lng=7.4230, modern_name='Bell (Hunsrück)', notes=COALESCE(notes||' | ','')||'Koordinaten manuell 26.09.2026' WHERE id=142 AND lat IS NULL;
-- ungefähr (ca.)
UPDATE place SET lat=53.7560, lng=11.4300, notes=COALESCE(notes||' | ','')||'Koordinaten ca. (14 km nördlich Schwerin), manuell 26.09.2026' WHERE id=125 AND lat IS NULL; -- Zickhusen
UPDATE place SET lat=53.6670, lng=10.7320, modern_name='Ziethen (Lauenburg)', notes=COALESCE(notes||' | ','')||'Ziethen bei Ratzeburg (ehem. Fürstentum Ratzeburg/Mecklenburg-Strelitz); Koordinaten ca., manuell 26.09.2026' WHERE id=126 AND lat IS NULL;
UPDATE place SET lat=53.3930, lng=10.8500, notes=COALESCE(notes||' | ','')||'Koordinaten ca. (bei Boizenburg), manuell 26.09.2026' WHERE id=140 AND lat IS NULL; -- Lüttenmark
UPDATE place SET lat=51.4180, lng=7.4530, modern_name='Herdecke-Wittbräucke', notes=COALESCE(notes||' | ','')||'Koordinaten ca., manuell 26.09.2026' WHERE id=145 AND lat IS NULL;
UPDATE place SET lat=58.8100, lng=26.9500, country_code='EE', notes=COALESCE(notes||' | ','')||'Kasepää, Gemeinde Mustvee (ca. 4 km südl. Mustvee lt. Chronik); Koordinaten ca., manuell 26.09.2026' WHERE id=154 AND lat IS NULL;
UPDATE place SET lat=53.7800, lng=12.2000, notes=COALESCE(notes||' | ','')||'Mühl Rosin bei Güstrow; Koordinaten ca., manuell 26.09.2026' WHERE id=159 AND lat IS NULL;
COMMIT;
-- Bewusst offen: 79 Rosentalerhof, 107 Weitsberg (B-006), 128 Schlossberg (b. Kusel), 133 auf der Lanck,
--                143 Granzin (Post Lüttenmark), 144 Warthegau (Region), 152 Baltersbacherhof
