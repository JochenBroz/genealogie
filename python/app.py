#!/usr/bin/env python3
"""
app.py v3  –  Genealogie Web-Interface
Dreiteilig: Suche + Fächer (links) | Stammdatenblatt (rechts)
Backend für "Person hinzufügen/bearbeiten" nutzt dieselben Helfer wie
person_add.py (upsert_place, upsert_name, process_beziehungen) und ruft
nach jeder strukturellen Änderung rebuild_kekule.rebuild() auf.
"""
import argparse, sqlite3, math, sys
from pathlib import Path
from flask import Flask, Response, jsonify, request, abort, send_from_directory

# person_add.py und rebuild_kekule.py liegen im selben Verzeichnis wie
# app.py (siehe python/CLAUDE.md).
sys.path.insert(0, str(Path(__file__).resolve().parent))
import person_add
import rebuild_kekule

app  = Flask(__name__)
DB   = "genealogie.db"
DOCS = "./Documents"
PROBAND_ID = 1   # für Kekule-Neuberechnung nach Strukturänderungen; per --proband überschreibbar

# ── DB helpers ────────────────────────────────────────────────────────────────

def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c

NAME_SQL = """
    (SELECT n.value FROM person_name pn JOIN name n ON n.id=pn.name_id
     WHERE pn.person_id=p.id AND pn.name_part='given'
     ORDER BY pn.sort_order LIMIT 1) AS vorname,
    (SELECT n.value FROM person_name pn JOIN name n ON n.id=pn.name_id
     WHERE pn.person_id=p.id
     AND pn.name_part IN ('birth_name','family')
     ORDER BY CASE pn.name_part WHEN 'birth_name' THEN 0 ELSE 1 END,
              COALESCE(pn.valid_from,0) LIMIT 1) AS nachname
"""

def person_card(conn, pid, birth_year=None):
    row = conn.execute(f"""
        SELECT p.id, p.sex, p.birth_year, p.birth_month, p.birth_day, {NAME_SQL}
        FROM person p WHERE p.id=?
    """, (pid,)).fetchone()
    if not row: return None
    return dict(row)

def get_ancestors(pid, max_gen=10):
    conn = db()
    def fetch(p):
        if not p: return None
        r = conn.execute(f"""
            SELECT p.id, p.sex, p.birth_year,
                (SELECT n.value FROM person_name pn JOIN name n ON n.id=pn.name_id
                 WHERE pn.person_id=p.id AND pn.name_part='given' LIMIT 1) AS vn,
                (SELECT n.value FROM person_name pn JOIN name n ON n.id=pn.name_id
                 WHERE pn.person_id=p.id
                 AND pn.name_part IN ('birth_name','family')
                 ORDER BY CASE pn.name_part WHEN 'birth_name' THEN 0 ELSE 1 END LIMIT 1) AS nn,
                pl.historical_name AS bp
            FROM person p LEFT JOIN place pl ON pl.id=p.birth_place_id
            WHERE p.id=?
        """, (p,)).fetchone()
        return dict(r) if r else None
    def parents(p):
        row = conn.execute("""
            SELECT f.parent_1_id, f.parent_2_id FROM family_child fc
            JOIN family f ON f.id=fc.family_id WHERE fc.child_id=? LIMIT 1
        """, (p,)).fetchone()
        if not row: return None, None
        v, m = row['parent_1_id'], row['parent_2_id']
        def sx(x):
            if not x: return None
            r = conn.execute("SELECT sex FROM person WHERE id=?", (x,)).fetchone()
            return r['sex'] if r else None
        if sx(v)=='F' and sx(m)=='M': return m, v
        return v, m
    result = {}
    def rec(p, k, g):
        if g > max_gen or not p: return
        d = fetch(p)
        if d: result[k] = d
        v, m = parents(p)
        if g < max_gen:
            rec(v, k*2,   g+1)
            rec(m, k*2+1, g+1)
    rec(pid, 1, 0)
    conn.close()
    return result

def build_stammdaten(pid):
    conn = db()
    p = conn.execute("""
        SELECT p.*, pl.historical_name AS birth_place, pl.lat AS birth_lat, pl.lng AS birth_lng
        FROM person p LEFT JOIN place pl ON pl.id=p.birth_place_id
        WHERE p.id=?
    """, (pid,)).fetchone()
    if not p:
        conn.close()
        return None

    by = p['birth_year'] or 0

    names = conn.execute("""
        SELECT n.value, pn.name_part, pn.valid_from, pn.valid_until
        FROM person_name pn JOIN name n ON n.id=pn.name_id
        WHERE pn.person_id=? ORDER BY pn.name_part, COALESCE(pn.valid_from,0)
    """, (pid,)).fetchall()

    def name_at(part):
        cs = [n for n in names if n['name_part']==part
              and (n['valid_from'] is None or n['valid_from']<=by)]
        return cs[-1]['value'] if cs else None

    name_changes = [{'value':n['value'],'from':n['valid_from'],'until':n['valid_until']}
                    for n in names if n['name_part']=='family' and n['valid_from'] is not None]

    death = conn.execute("""
        SELECT e.year,e.month,e.day,pl.historical_name AS ort,
               pl.id AS place_id, pl.lat AS lat, pl.lng AS lng
        FROM event_participant ep JOIN event e ON e.id=ep.event_id AND e.event_type='death'
        LEFT JOIN place pl ON pl.id=e.place_id
        WHERE ep.person_id=? AND ep.role='deceased' LIMIT 1
    """, (pid,)).fetchone()

    parents_row = conn.execute("""
        SELECT f.parent_1_id, f.parent_2_id, f.id AS fid
        FROM family_child fc JOIN family f ON f.id=fc.family_id
        WHERE fc.child_id=? LIMIT 1
    """, (pid,)).fetchone()

    def pname(ppid, year):
        if not ppid: return None
        ns = conn.execute("""
            SELECT n.value, pn.name_part, pn.valid_from, pn.valid_until
            FROM person_name pn JOIN name n ON n.id=pn.name_id WHERE pn.person_id=?
            ORDER BY pn.name_part, COALESCE(pn.valid_from,0)
        """, (ppid,)).fetchall()
        y = year or 0
        given = family = None
        for n in ns:
            vf = n['valid_from'] or 0; vu = n['valid_until'] or 9999
            if n['name_part']=='given' and given is None: given=n['value']
            if n['name_part']=='family' and vf<=y<=vu: family=n['value']
            if n['name_part']=='birth_name' and family is None: family=n['value']
        pr = conn.execute("SELECT birth_year,sex FROM person WHERE id=?", (ppid,)).fetchone()
        return {'id':ppid,'given':given,'family':family,
                'birth_year':pr['birth_year'] if pr else None,
                'sex': pr['sex'] if pr else None}

    parents = None
    if parents_row:
        p1 = pname(parents_row['parent_1_id'], by)
        p2 = pname(parents_row['parent_2_id'], by)
        parents = {'parent_1':p1,'parent_2':p2,'family_id':parents_row['fid']}

    siblings = []
    if parents_row:
        sibs = conn.execute("""
            SELECT p.id, p.birth_year, p.birth_month, p.birth_day, p.sex,
                   pl.historical_name AS bp
            FROM family_child fc JOIN person p ON p.id=fc.child_id
            LEFT JOIN place pl ON pl.id=p.birth_place_id
            WHERE fc.family_id=? AND fc.child_id!=?
            ORDER BY p.birth_year, p.birth_month
        """, (parents_row['fid'], pid)).fetchall()
        for s in sibs:
            sn = pname(s['id'], s['birth_year'])
            siblings.append({'id':s['id'],'given':sn['given'] if sn else '?',
                             'family':sn['family'] if sn else '?',
                             'birth_year':s['birth_year'],'birth_month':s['birth_month'],
                             'birth_day':s['birth_day'],'birth_place':s['bp'],'sex':s['sex']})

    own_fams = conn.execute("""
        SELECT f.id,f.parent_1_id,f.parent_2_id,f.union_type,
               e.year AS hy,e.month AS hm,e.day AS hd,pl.historical_name AS hort
        FROM family f
        LEFT JOIN family_event fe ON fe.family_id=f.id
        LEFT JOIN event e ON e.id=fe.event_id AND e.event_type='marriage'
        LEFT JOIN place pl ON pl.id=e.place_id
        WHERE f.parent_1_id=? OR f.parent_2_id=?
        ORDER BY f.id
    """, (pid,pid)).fetchall()

    families = []
    for fam in own_fams:
        partner_id = fam['parent_2_id'] if fam['parent_1_id']==pid else fam['parent_1_id']
        partner = pname(partner_id, by) if partner_id else None
        children = conn.execute("""
            SELECT p.id,p.birth_year,p.birth_month,p.birth_day,p.sex,
                   pl.historical_name AS bp
            FROM family_child fc JOIN person p ON p.id=fc.child_id
            LEFT JOIN place pl ON pl.id=p.birth_place_id
            WHERE fc.family_id=? ORDER BY p.birth_year,p.birth_month
        """, (fam['id'],)).fetchall()
        ch = []
        for c in children:
            cn = pname(c['id'], c['birth_year'])
            ch.append({'id':c['id'],'given':cn['given'] if cn else '?',
                       'family':cn['family'] if cn else '?',
                       'birth_year':c['birth_year'],'birth_month':c['birth_month'],
                       'birth_day':c['birth_day'],'birth_place':c['bp'],'sex':c['sex']})
        families.append({'family_id':fam['id'],'union_type':fam['union_type'],
                         'partner':partner,'heirat_year':fam['hy'],'heirat_month':fam['hm'],
                         'heirat_day':fam['hd'],'heirat_ort':fam['hort'],'children':ch})

    kekule = conn.execute(
        "SELECT kekule_nr FROM ahnentafel_entry WHERE person_id=? LIMIT 1", (pid,)
    ).fetchone()

    # Dokumente
    docs = conn.execute("""
        SELECT d.id,d.title,d.doc_type,d.date_year,d.file_path,d.source,
               d.mime_type, (d.thumbnail IS NOT NULL) AS has_thumb,
               dp.person_role,dp.notes
        FROM document_person dp JOIN document d ON d.id=dp.document_id
        WHERE dp.person_id=? ORDER BY d.date_year
    """, (pid,)).fetchall()

    # C-012 (05.11.2026): weitere mit dem Dokument verknuepfte Personen –
    # ohne die Person selbst und ohne Rolle 'author'. Hat jemand mehrere Rollen
    # am selben Dokument, zaehlt die staerkste (subject vor mentioned).
    ROLE_RANK = {'subject': 0, 'mentioned': 1}
    others_by_doc = {}
    doc_ids = sorted({r['id'] for r in docs})
    if doc_ids:
        ph = ','.join('?' * len(doc_ids))
        orows = conn.execute(f"""
            SELECT dp.document_id AS doc_id, dp.person_role AS role,
                   p.id, p.birth_year, {NAME_SQL},
                   (SELECT e.year FROM event_participant ep JOIN event e ON e.id=ep.event_id
                    WHERE ep.person_id=p.id AND e.event_type='death' AND ep.role='deceased'
                    LIMIT 1) AS death_year
            FROM document_person dp JOIN person p ON p.id=dp.person_id
            WHERE dp.document_id IN ({ph}) AND dp.person_id<>? AND dp.person_role<>'author'
        """, (*doc_ids, pid)).fetchall()
        for r in orows:
            per_doc = others_by_doc.setdefault(r['doc_id'], {})
            cur = per_doc.get(r['id'])
            if cur is None or ROLE_RANK.get(r['role'], 9) < ROLE_RANK.get(cur['role'], 9):
                per_doc[r['id']] = {'id': r['id'], 'vn': r['vorname'] or '', 'nn': r['nachname'] or '',
                                    'by': r['birth_year'], 'dy': r['death_year'], 'role': r['role']}
    def _others(doc_id):
        lst = list(others_by_doc.get(doc_id, {}).values())
        lst.sort(key=lambda o: (ROLE_RANK.get(o['role'], 9),
                                o['by'] if o['by'] is not None else 9999, o['nn'], o['vn']))
        return lst

    conn.close()
    return {
        'id': pid, 'sex': p['sex'],
        'birth_year':p['birth_year'],'birth_month':p['birth_month'],'birth_day':p['birth_day'],
        'birth_place':p['birth_place'],'confidence':p['confidence'],'notes':p['notes'],
        'birth_place_id':p['birth_place_id'],'birth_lat':p['birth_lat'],'birth_lng':p['birth_lng'],
        'death': dict(death) if death else None,
        'birth_name': name_at('birth_name') or name_at('family'),
        'given_name': name_at('given'),
        'name_changes': name_changes,
        'kekule_nr': kekule['kekule_nr'] if kekule else None,
        'parents': parents, 'siblings': siblings, 'families': families,
        'documents': [{**dict(d), 'others': _others(d['id'])} for d in docs],
    }

def search_persons(q):
    conn = db()
    qp = f"%{q}%"
    # Nach Name
    name_rows = conn.execute("""
        SELECT DISTINCT p.id, p.birth_year, p.birth_month,
               vn.value AS vorname, nn.value AS nachname,
               pl.historical_name AS birth_place, 'name' AS match_type
        FROM person p
        LEFT JOIN person_name pn_vn ON pn_vn.person_id=p.id AND pn_vn.name_part='given'
        LEFT JOIN name vn ON vn.id=pn_vn.name_id
        LEFT JOIN person_name pn_nn ON pn_nn.person_id=p.id
             AND pn_nn.name_part IN ('family','birth_name')
        LEFT JOIN name nn ON nn.id=pn_nn.name_id
        LEFT JOIN place pl ON pl.id=p.birth_place_id
        WHERE vn.value LIKE ? OR nn.value LIKE ?
        LIMIT 30
    """, (qp, qp)).fetchall()
    # Nach Ort (Geburt, Heirat, Tod)
    ort_rows = conn.execute("""
        SELECT DISTINCT p.id, p.birth_year, p.birth_month,
               vn.value AS vorname, nn.value AS nachname,
               pl2.historical_name AS birth_place,
               'ort:' || pl.historical_name AS match_type
        FROM person p
        JOIN event_participant ep ON ep.person_id=p.id
        JOIN event e ON e.id=ep.event_id
        JOIN place pl ON pl.id=e.place_id AND pl.historical_name LIKE ?
        LEFT JOIN person_name pn_vn ON pn_vn.person_id=p.id AND pn_vn.name_part='given'
        LEFT JOIN name vn ON vn.id=pn_vn.name_id
        LEFT JOIN person_name pn_nn ON pn_nn.person_id=p.id
             AND pn_nn.name_part IN ('family','birth_name')
        LEFT JOIN name nn ON nn.id=pn_nn.name_id
        LEFT JOIN place pl2 ON pl2.id=p.birth_place_id
        LIMIT 30
    """, (qp,)).fetchall()
    conn.close()
    seen = set()
    result = []
    for r in list(name_rows) + list(ort_rows):
        if r['id'] not in seen:
            seen.add(r['id'])
            result.append(dict(r))
    return result[:50]

# ── Schreib-Helfer für das Formular-Backend ────────────────────────────────
# Nutzt bewusst dieselben Bausteine wie person_add.py (upsert_place,
# upsert_name, process_beziehungen) statt eigener Parallel-Logik.

def _place_cache(conn):
    return {r[0]: r[1] for r in conn.execute("SELECT historical_name, id FROM place")}

def _name_cache(conn):
    return {(r[0], r[1]): r[2] for r in conn.execute("SELECT value, name_part, id FROM name")}

def _role_for_sex(sex):
    return 'groom' if sex == 'M' else 'bride' if sex == 'F' else 'participant'

def _create_partner_family(conn, person_id, sex, bez, place_cache):
    """Verarbeitet den Beziehungstyp 'partner_neue_familie' (Web-UI-spezifisch,
    entspricht keinem CLI-Typ aus person_add.py): legt eine neue Familie mit
    person_id + for_person_id als Elternteile an, optional mit Heirats-Event."""
    for_id = bez.get('for_person_id')
    if not for_id or not person_add.exists(conn, 'person', for_id):
        raise ValueError(f"for_person_id={for_id} nicht gefunden")

    other = conn.execute("SELECT sex FROM person WHERE id=?", (for_id,)).fetchone()
    other_sex = other['sex'] if other else None
    if sex == 'F' and other_sex != 'F':
        p1, p2 = for_id, person_id
    else:
        p1, p2 = person_id, for_id

    existing = conn.execute(
        "SELECT id FROM family WHERE parent_1_id=? AND parent_2_id=?", (p1, p2)
    ).fetchone()
    if existing:
        fam_id = existing['id']
    else:
        union_type = bez.get('union_type') or 'unknown'
        fcur = conn.execute("""
            INSERT INTO family (parent_1_id, parent_2_id, union_type, confidence)
            VALUES (?,?,?, 'exact')
        """, (p1, p2, union_type))
        fam_id = fcur.lastrowid

    heirat = bez.get('heirat') or {}
    if heirat.get('datum') or heirat.get('ort'):
        hy, hm, hd, hconf = person_add.parse_date(heirat.get('datum') or '')
        hp = person_add.upsert_place(conn, (heirat.get('ort') or '').strip(), place_cache)
        ecur = conn.execute("""
            INSERT INTO event (event_type, year, month, day, place_id, confidence, source)
            VALUES ('marriage',?,?,?,?,?,'Web-Formular')
        """, (hy, hm, hd, hp, hconf))
        eid = ecur.lastrowid
        conn.execute("INSERT OR IGNORE INTO family_event (family_id, event_id) VALUES (?,?)", (fam_id, eid))
        conn.execute("""INSERT OR IGNORE INTO event_participant (event_id, person_id, role, confidence)
                         VALUES (?,?,?,?)""", (eid, p1, _role_for_sex(sex if p1==person_id else other_sex), hconf))
        conn.execute("""INSERT OR IGNORE INTO event_participant (event_id, person_id, role, confidence)
                         VALUES (?,?,?,?)""", (eid, p2, _role_for_sex(other_sex if p2==for_id else sex), hconf))
    return fam_id

def _update_person_simple(conn, pid, entry, place_cache, name_cache):
    """Aktualisiert NUR einfache Attribute einer bestehenden Person.
    Struktur (Familienzuordnung) bleibt bewusst unangetastet.
    Namen/Orte werden per Upsert + Umbiegen des Verweises korrigiert –
    NIE per direktem UPDATE auf name/place (das würde alle Personen treffen,
    die sich denselben Namens-/Ortswert teilen)."""
    if not person_add.exists(conn, 'person', pid):
        raise ValueError(f"person_id={pid} nicht gefunden")

    updates = {}
    if 'sex' in entry:
        sex = entry['sex'] or None
        if sex and sex not in ('M', 'F', 'X'):
            raise ValueError("Ungültiges Geschlecht")
        updates['sex'] = sex
    if 'notizen' in entry:
        updates['notes'] = entry['notizen'] or None

    gb = entry.get('geburt') or {}
    if gb.get('datum'):
        by, bm, bd, conf = person_add.parse_date(gb['datum'])
        updates['birth_year'] = by
        updates['birth_month'] = bm
        updates['birth_day'] = bd
        updates['confidence'] = conf
    if gb.get('ort'):
        updates['birth_place_id'] = person_add.upsert_place(conn, gb['ort'].strip(), place_cache)

    if updates:
        cols = ', '.join(f"{k}=?" for k in updates)
        conn.execute(f"UPDATE person SET {cols} WHERE id=?", list(updates.values()) + [pid])

    # Namen: bestehenden person_name-Verweis umbiegen statt name-Zeile zu ändern
    for field, part in [('vorname', 'given'), ('nachname', 'family'), ('geburtsname', 'birth_name')]:
        val = (entry.get(field) or '').strip()
        if not val:
            continue
        nid = person_add.upsert_name(conn, val, part, name_cache)
        existing = conn.execute("""
            SELECT id, name_id FROM person_name
            WHERE person_id=? AND name_part=? AND valid_from IS NULL
            ORDER BY sort_order LIMIT 1
        """, (pid, part)).fetchone()
        if existing:
            if existing['name_id'] != nid:
                conn.execute("UPDATE person_name SET name_id=? WHERE id=?", (nid, existing['id']))
        else:
            conn.execute("""INSERT OR IGNORE INTO person_name (person_id, name_id, name_part, sort_order)
                             VALUES (?,?,?,1)""", (pid, nid, part))

    # Sterbedatum/-ort: bestehendes Death-Event aktualisieren, sonst neu anlegen
    td = entry.get('tod') or {}
    if td.get('datum') or td.get('ort'):
        ty, tm_, td_, tconf = person_add.parse_date(td.get('datum') or '')
        death_place_id = person_add.upsert_place(conn, (td.get('ort') or '').strip(), place_cache) if td.get('ort') else None
        existing_ev = conn.execute("""
            SELECT e.id FROM event_participant ep JOIN event e ON e.id=ep.event_id
            WHERE ep.person_id=? AND ep.role='deceased' AND e.event_type='death' LIMIT 1
        """, (pid,)).fetchone()
        if existing_ev:
            fields = {'month': tm_, 'day': td_}
            if ty: fields['year'] = ty
            if death_place_id: fields['place_id'] = death_place_id
            cols = ', '.join(f"{k}=?" for k in fields)
            conn.execute(f"UPDATE event SET {cols} WHERE id=?", list(fields.values()) + [existing_ev['id']])
        else:
            ecur = conn.execute("""INSERT INTO event (event_type, year, month, day, place_id, confidence, source)
                                    VALUES ('death',?,?,?,?,?,'Web-Formular')""",
                                 (ty, tm_, td_, death_place_id, tconf))
            conn.execute("""INSERT OR IGNORE INTO event_participant (event_id, person_id, role, confidence)
                             VALUES (?,?,'deceased',?)""", (ecur.lastrowid, pid, tconf))

# ── Routen ────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    from flask import Response
    return Response(HTML, mimetype='text/html')

@app.route("/api/search")
def api_search():
    q = request.args.get('q','').strip()
    if len(q) < 2: return jsonify([])
    return jsonify(search_persons(q))

@app.route("/api/person/<int:pid>")
def api_person(pid):
    d = build_stammdaten(pid)
    if not d: abort(404)
    return jsonify(d)

@app.route("/api/faecher/<int:pid>")
def api_faecher(pid):
    mg = int(request.args.get('gen', 8))
    anc = get_ancestors(pid, mg)
    if not anc: abort(404)
    data = [{'k':k,'vn':v.get('vn',''),'nn':v.get('nn',''),
              'by':v.get('birth_year'),'bp':v.get('bp',''),'id':v.get('id')}
            for k,v in anc.items()]
    max_gen = max((int(math.log2(k)) for k in anc if k>0), default=0)
    return jsonify({'data':data,'max_gen':min(max_gen,12)})

@app.route("/api/karte/<int:pid>")
def api_karte(pid):
    """C-011: Geodaten (Geburts- und Sterbeort) aller Ahnen des aktuellen Probanden,
    für Ahnenkreis-Karte. Personen ohne Ortszuordnung oder ohne Koordinaten für den
    jeweiligen Ort (birth/death) werden vom Client wie unbekannte Orte behandelt –
    sie tauchen im jeweiligen Modus schlicht nicht auf.

    Anders als /api/faecher wird hier standardmäßig keine Generationstiefe vom
    Regler übernommen (entschieden 01.08.2026): get_ancestors() rekursiert ohnehin
    nur so tief, wie echte Eltern-Kind-Verknüpfungen existieren, ein künstliches
    Limit brächte für die Karte keinen Vorteil. GEN_CEILING ist nur ein technisches
    Sicherheitsnetz gegen pathologische Daten, keine echte fachliche Grenze."""
    GEN_CEILING = 40
    gen_param = request.args.get('gen')
    mg = int(gen_param) if gen_param else GEN_CEILING
    anc = get_ancestors(pid, mg)
    if not anc: abort(404)
    ids = [v['id'] for v in anc.values() if v.get('id')]
    conn = db()
    geo = {}
    if ids:
        placeholders = ','.join('?' * len(ids))
        rows = conn.execute(f"""
            SELECT p.id,
                   p.birth_place_id AS b_pid, bpl.lat AS b_lat, bpl.lng AS b_lng,
                   COALESCE(bpl.modern_name, bpl.historical_name) AS b_name,
                   ds.place_id AS d_pid, dpl.lat AS d_lat, dpl.lng AS d_lng,
                   COALESCE(dpl.modern_name, dpl.historical_name) AS d_name
            FROM person p
            LEFT JOIN place bpl ON bpl.id = p.birth_place_id
            LEFT JOIN (
                SELECT ep.person_id, e.place_id FROM event_participant ep
                JOIN event e ON e.id = ep.event_id
                WHERE e.event_type='death' AND ep.role='deceased'
            ) ds ON ds.person_id = p.id
            LEFT JOIN place dpl ON dpl.id = ds.place_id
            WHERE p.id IN ({placeholders})
        """, ids).fetchall()
        geo = {r['id']: dict(r) for r in rows}
    # Stufe 1b (05.11.2026): alle Nicht-Ahnen mit Geburts- oder Sterbeort-Koordinaten,
    # damit der Client sie beim Highlighting als "Geisterpunkte" zeigen kann.
    anc_ids = set(ids)
    orows = conn.execute(f"""
        SELECT p.id, p.birth_year, {NAME_SQL},
               p.birth_place_id AS b_pid, bpl.lat AS b_lat, bpl.lng AS b_lng,
               COALESCE(bpl.modern_name, bpl.historical_name) AS b_name,
               ds.place_id AS d_pid, dpl.lat AS d_lat, dpl.lng AS d_lng,
               COALESCE(dpl.modern_name, dpl.historical_name) AS d_name
        FROM person p
        LEFT JOIN place bpl ON bpl.id = p.birth_place_id
        LEFT JOIN (
            SELECT ep.person_id, e.place_id FROM event_participant ep
            JOIN event e ON e.id = ep.event_id
            WHERE e.event_type='death' AND ep.role='deceased'
        ) ds ON ds.person_id = p.id
        LEFT JOIN place dpl ON dpl.id = ds.place_id
        WHERE bpl.lat IS NOT NULL OR dpl.lat IS NOT NULL
    """).fetchall()
    others = {}
    for r in orows:
        if r['id'] in anc_ids or r['id'] in others:
            continue
        others[r['id']] = {
            'id': r['id'], 'vn': r['vorname'] or '', 'nn': r['nachname'] or '', 'by': r['birth_year'],
            'b_pid': r['b_pid'], 'b_lat': r['b_lat'], 'b_lng': r['b_lng'], 'b_name': r['b_name'],
            'd_pid': r['d_pid'], 'd_lat': r['d_lat'], 'd_lng': r['d_lng'], 'd_name': r['d_name'],
        }
    conn.close()
    data = []
    for k, v in anc.items():
        g = geo.get(v.get('id'), {})
        gen = int(math.log2(k)) if k > 0 else 0
        data.append({
            'k': k, 'gen': gen, 'id': v.get('id'), 'vn': v.get('vn', ''), 'nn': v.get('nn', ''),
            'by': v.get('birth_year'),
            'b_pid': g.get('b_pid'), 'b_lat': g.get('b_lat'), 'b_lng': g.get('b_lng'), 'b_name': g.get('b_name'),
            'd_pid': g.get('d_pid'), 'd_lat': g.get('d_lat'), 'd_lng': g.get('d_lng'), 'd_name': g.get('d_name'),
        })
    # ungecappt (anders als /api/faecher): Karte hat keine feste Regler-Tiefe mehr,
    # max_gen spiegelt die tatsaechlich tiefste vorkommende Generation als
    # Skalen-Anker fuer die Farbdarstellung (genColor auf dem Client).
    max_gen = max((d['gen'] for d in data), default=0)
    return jsonify({'data': data, 'max_gen': max(max_gen, 1), 'others': list(others.values())})

# ── Autocomplete-Endpunkte für das Formular ────────────────────────────────

@app.route("/api/places")
def api_places():
    q = request.args.get('q', '').strip()
    if len(q) < 1: return jsonify([])
    conn = db()
    rows = conn.execute("""
        SELECT id, historical_name AS name FROM place
        WHERE historical_name LIKE ? OR modern_name LIKE ?
        ORDER BY historical_name LIMIT 15
    """, (f'%{q}%', f'%{q}%')).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route("/api/persons")
def api_persons_lookup():
    q = request.args.get('q', '').strip()
    if len(q) < 2: return jsonify([])
    conn = db()
    qp = f'%{q}%'
    rows = conn.execute(f"""
        SELECT p.id, p.birth_year, {NAME_SQL}
        FROM person p
        WHERE p.id IN (
            SELECT pn.person_id FROM person_name pn JOIN name n ON n.id=pn.name_id
            WHERE n.value LIKE ?
        )
        LIMIT 20
    """, (qp,)).fetchall()
    conn.close()
    return jsonify([{'id': r['id'], 'given': r['vorname'], 'family': r['nachname'],
                      'birth_year': r['birth_year']} for r in rows])

@app.route("/api/families")
def api_families_lookup():
    q = request.args.get('q', '').strip().lower()
    if len(q) < 2: return jsonify([])
    conn = db()
    rows = conn.execute("""
        SELECT f.id,
          (SELECT n.value FROM person_name pn JOIN name n ON n.id=pn.name_id
           WHERE pn.person_id=f.parent_1_id AND pn.name_part IN ('family','birth_name') LIMIT 1) AS p1f,
          (SELECT n.value FROM person_name pn JOIN name n ON n.id=pn.name_id
           WHERE pn.person_id=f.parent_1_id AND pn.name_part='given' LIMIT 1) AS p1g,
          (SELECT n.value FROM person_name pn JOIN name n ON n.id=pn.name_id
           WHERE pn.person_id=f.parent_2_id AND pn.name_part IN ('family','birth_name') LIMIT 1) AS p2f,
          (SELECT n.value FROM person_name pn JOIN name n ON n.id=pn.name_id
           WHERE pn.person_id=f.parent_2_id AND pn.name_part='given' LIMIT 1) AS p2g
        FROM family f
    """).fetchall()
    conn.close()
    result = []
    for r in rows:
        parts = []
        if r['p1f'] or r['p1g']: parts.append(f"{r['p1f'] or '?'}, {r['p1g'] or '?'}")
        if r['p2f'] or r['p2g']: parts.append(f"{r['p2f'] or '?'}, {r['p2g'] or '?'}")
        label = ' + '.join(parts) or f"Familie #{r['id']}"
        if q in label.lower():
            result.append({'id': r['id'], 'label': label})
    return jsonify(result[:20])

# ── Person anlegen / bearbeiten ────────────────────────────────────────────

@app.route("/api/person", methods=["POST"])
def api_person_create():
    entry = request.get_json(force=True, silent=True) or {}
    if not (entry.get('vorname') or '').strip() and not (entry.get('nachname') or '').strip():
        return jsonify({'error': 'Vor- oder Nachname erforderlich'}), 400
    sex = entry.get('sex') or None
    if sex and sex not in ('M', 'F', 'X'):
        return jsonify({'error': 'Ungültiges Geschlecht'}), 400

    beziehungen = entry.get('beziehungen') or []
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    place_cache = _place_cache(conn)
    name_cache  = _name_cache(conn)
    structural = False
    try:
        # Referenzen vorab prüfen, bevor irgendetwas geschrieben wird
        for bez in beziehungen:
            typ = bez.get('typ')
            if typ == 'kind_von_family' and not person_add.exists(conn, 'family', bez.get('family_id')):
                raise ValueError(f"family_id={bez.get('family_id')} nicht gefunden")
            if typ == 'elternteil_von' and not person_add.exists(conn, 'person', bez.get('child_id')):
                raise ValueError(f"child_id={bez.get('child_id')} nicht gefunden")
            if typ == 'partner_neue_familie' and not person_add.exists(conn, 'person', bez.get('for_person_id')):
                raise ValueError(f"for_person_id={bez.get('for_person_id')} nicht gefunden")

        gb = entry.get('geburt') or {}
        by, bm, bd, bconf = person_add.parse_date(gb.get('datum') or '')
        birth_place_id = person_add.upsert_place(conn, (gb.get('ort') or '').strip(), place_cache)

        cur = conn.execute("""
            INSERT INTO person (sex, birth_year, birth_month, birth_day, birth_place_id, confidence, notes)
            VALUES (?,?,?,?,?,?,?)
        """, (sex, by, bm, bd, birth_place_id, bconf, entry.get('notizen')))
        pid = cur.lastrowid

        for field, part in [('vorname', 'given'), ('nachname', 'family'), ('geburtsname', 'birth_name')]:
            val = (entry.get(field) or '').strip()
            if val:
                nid = person_add.upsert_name(conn, val, part, name_cache)
                conn.execute("""INSERT OR IGNORE INTO person_name (person_id, name_id, name_part, sort_order)
                                 VALUES (?,?,?,1)""", (pid, nid, part))

        td = entry.get('tod') or {}
        if td.get('datum') or td.get('ort'):
            ty, tm_, td_, tconf = person_add.parse_date(td.get('datum') or '')
            death_place_id = person_add.upsert_place(conn, (td.get('ort') or '').strip(), place_cache)
            ecur = conn.execute("""INSERT INTO event (event_type, year, month, day, place_id, confidence, source)
                                    VALUES ('death',?,?,?,?,?,'Web-Formular')""",
                                 (ty, tm_, td_, death_place_id, tconf))
            conn.execute("""INSERT OR IGNORE INTO event_participant (event_id, person_id, role, confidence)
                             VALUES (?,?,'deceased',?)""", (ecur.lastrowid, pid, tconf))

        for bez in beziehungen:
            typ = bez.get('typ')
            if typ in ('kind_von_family', 'elternteil_von', 'event_teilnehmer'):
                structural = structural or typ in ('kind_von_family', 'elternteil_von')
                person_add.process_beziehungen(conn, pid, sex, [bez], verbose=False)
            elif typ == 'partner_neue_familie':
                structural = True
                _create_partner_family(conn, pid, sex, bez, place_cache)

        conn.commit()
    except Exception as e:
        conn.rollback()
        conn.close()
        return jsonify({'error': str(e)}), 400
    conn.close()

    kekule_rebuilt = False
    if structural:
        try:
            rebuild_kekule.rebuild(DB, PROBAND_ID, dry_run=False)
            kekule_rebuilt = True
        except Exception as e:
            print(f"⚠ Kekule-Neuberechnung fehlgeschlagen: {e}")

    return jsonify({'id': pid, 'kekule_rebuilt': kekule_rebuilt}), 201

@app.route("/api/person/<int:pid>", methods=["PUT"])
def api_person_update(pid):
    entry = request.get_json(force=True, silent=True) or {}
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    place_cache = _place_cache(conn)
    name_cache  = _name_cache(conn)
    try:
        _update_person_simple(conn, pid, entry, place_cache, name_cache)
        conn.commit()
    except Exception as e:
        conn.rollback()
        conn.close()
        return jsonify({'error': str(e)}), 400
    conn.close()
    return jsonify({'id': pid})

@app.route("/api/thumb/<int:doc_id>")
def api_thumb(doc_id):
    """Dokument-Thumbnail (JPEG ≤ 20 KB) direkt aus der Datenbank."""
    conn = db()
    r = conn.execute("SELECT thumbnail FROM document WHERE id=?", (doc_id,)).fetchone()
    conn.close()
    if not r or r['thumbnail'] is None:
        abort(404)
    resp = Response(bytes(r['thumbnail']), mimetype='image/jpeg')
    resp.headers['Cache-Control'] = 'max-age=3600'
    return resp

@app.route("/docs/<path:filename>")
def serve_doc(filename):
    import os
    docs_abs = os.path.abspath(DOCS)
    return send_from_directory(docs_abs, filename)

# ── HTML ──────────────────────────────────────────────────────────────────────

HTML = r"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Genealogie</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css">
<script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js"></script>
<style>
*,*::before,*::after{box-sizing:border-box;margin:0;padding:0}
:root{
  --bg:#f5f4f0;--s2:#fff;--s1:#f0ede8;--s0:#e8e5e0;
  --bd:rgba(0,0,0,.1);--bds:rgba(0,0,0,.18);
  --tx:#1a1a18;--ts:#6b6960;--tm:#9c9a92;
  --ac:#185fa5;--acb:#e6f1fb;--act:#0c447c;
  --sc:#0f6e56;--scb:#e1f5ee;
  --wab:#faeeda;--wat:#854f0b;
  --r:8px;
}
@media(prefers-color-scheme:dark){:root{
  --bg:#1a1a18;--s2:#242422;--s1:#2e2e2c;--s0:#191917;
  --bd:rgba(255,255,255,.1);--bds:rgba(255,255,255,.18);
  --tx:#e8e6e0;--ts:#9c9a92;--tm:#6b6960;
  --ac:#5da8f0;--acb:#042c53;--act:#85c4f8;
  --sc:#5dcaa5;--scb:#04342c;
  --wab:#412402;--wat:#ef9f27;
}}
body{font-family:system-ui,-apple-system,sans-serif;background:var(--bg);color:var(--tx);font-size:14px;height:100vh;overflow:hidden;display:flex;flex-direction:column}
header{padding:.6rem 1.25rem;border-bottom:.5px solid var(--bd);display:flex;align-items:center;gap:12px;background:var(--s2);flex-shrink:0}
header h1{font-size:15px;font-weight:500}
header span{color:var(--ts);font-size:13px}
.layout{display:grid;grid-template-columns:50% 1fr;flex:1;overflow:hidden}
/* ─── Links ─── */
.left{display:flex;flex-direction:column;border-right:.5px solid var(--bd);overflow:hidden}
.search-box{padding:10px 12px;border-bottom:.5px solid var(--bd);flex-shrink:0}
.search-box input{width:100%;padding:7px 10px;border:.5px solid var(--bd);border-radius:var(--r);background:var(--s1);color:var(--tx);font-size:13px}
.search-box input:focus{outline:2px solid var(--ac);outline-offset:-1px}
.results{overflow-y:auto;max-height:180px;padding:6px;display:grid;grid-template-columns:1fr 1fr;gap:4px}
.result-item{padding:6px 8px;border-radius:var(--r);cursor:pointer;border:.5px solid transparent;margin-bottom:3px}
.result-item:hover{background:var(--acb);border-color:var(--bd)}
.result-item.active{background:var(--acb);border-color:var(--ac)}
.result-item.highlighted{outline:2px solid var(--ac);outline-offset:-1px}
.result-name{font-weight:500;font-size:13px}
.result-meta{font-size:11px;color:var(--ts)}
.result-tag{font-size:10px;padding:1px 5px;border-radius:99px;background:var(--wab);color:var(--wat);margin-left:4px}
.faecher-wrap{flex:1;display:flex;flex-direction:column;padding:10px 12px;overflow:hidden;min-height:0}
.faecher-header{display:flex;align-items:center;justify-content:space-between;margin-bottom:6px;flex-shrink:0}
.faecher-header label{font-size:11px;color:var(--ts);font-weight:500;text-transform:uppercase;letter-spacing:.05em}
.proband-ctrl{display:flex;align-items:center;gap:4px}
.proband-ctrl span{font-size:11px;color:var(--ts)}
.proband-ctrl input{width:50px;font-size:12px;padding:2px 5px;border:.5px solid var(--bd);border-radius:var(--r);background:var(--s1);color:var(--tx)}
.proband-ctrl button{font-size:11px;padding:2px 7px;border:.5px solid var(--bd);border-radius:var(--r);background:var(--s1);color:var(--tx);cursor:pointer;white-space:nowrap}
.proband-ctrl button:disabled{opacity:.4;cursor:default}
.proband-ctrl button:not(:disabled):hover{background:var(--acb)}
.gen-ctrl{display:flex;align-items:center;gap:4px}
.gen-ctrl span{font-size:11px;color:var(--ts)}
.gen-ctrl input[type=range]{width:60px}
canvas{display:block;width:100%;height:100%;cursor:default}
.faecher-canvas{flex:1;min-height:0;position:relative;border:.5px solid var(--bd);border-radius:var(--r);overflow:hidden;background:var(--s1)}
.view-toggle{display:flex;border:.5px solid var(--bd);border-radius:var(--r);overflow:hidden}
.view-toggle button{font-size:11px;padding:3px 10px;border:none;background:var(--s1);color:var(--ts);cursor:pointer}
.view-toggle button.active{background:var(--ac);color:#fff}
.view-toggle button:not(.active):hover{background:var(--s0)}
.basis-ctrl{display:flex;align-items:center;gap:4px}
.basis-ctrl span{font-size:11px;color:var(--ts)}
#karte-cv{width:100%;height:100%;background:var(--s1)}
.leaflet-div-icon{background:transparent;border:none}
.ahnenkreis-label{font-family:system-ui,-apple-system,sans-serif;font-weight:600;fill:#fff;text-anchor:middle;pointer-events:none;text-shadow:0 1px 2px rgba(0,0,0,.5)}
.ahnenkreis-icon path{cursor:pointer}
/* Einheitliches Hinweis-Highlighting (Fächer, Karte, Ahnenkreis) – synchron halten mit HL_FILL/HL_STROKE im JS */
:root{--hl-fill:#FFB800;--hl-stroke:#FF8800}
.ahnenkreis-icon path.highlighted{fill:var(--hl-fill);stroke:var(--hl-stroke);stroke-width:2px}
/* C-012: weitere Personen eines Dokuments */
.doc-actions{display:flex;flex-direction:column;align-items:flex-end;gap:4px;flex-shrink:0}
.doc-thumb-link{flex-shrink:0;line-height:0;text-decoration:none}
.doc-thumb{width:48px;height:48px;object-fit:contain;border-radius:4px;border:.5px solid var(--bd);background:var(--s2);flex-shrink:0}
.doc-thumb-ph{display:flex;align-items:center;justify-content:center;font-size:9.5px;font-weight:600;letter-spacing:.3px;color:var(--ts);line-height:1}
.doc-ppl-btn{font:inherit;font-size:11px;color:var(--ts);background:none;border:.5px solid var(--bd);border-radius:10px;padding:1px 7px;cursor:pointer;white-space:nowrap}
.doc-ppl-btn:hover{color:var(--tx);border-color:var(--hl-stroke)}
.doc-card.open .doc-ppl-btn{color:var(--tx);border-color:var(--hl-stroke)}
.doc-ppl{margin-top:6px;border-top:.5px solid var(--bd);padding-top:5px}
.doc-ppl-head{font-size:10.5px;color:var(--ts);margin-bottom:3px}
.doc-ppl-row{display:flex;align-items:baseline;gap:6px;font-size:12px;color:var(--tx);padding:2px 4px;border-radius:4px;cursor:pointer}
.doc-ppl-row:hover,.doc-ppl-row.highlighted{background:rgba(255,184,0,.18)}
.doc-ppl-row.mentioned .doc-ppl-name{opacity:.75}
.doc-ppl-mark{width:12px;text-align:center;flex-shrink:0}
.doc-ppl-mark.vis{color:var(--hl-stroke)}
.doc-ppl-mark.ghost{color:var(--hl-stroke);opacity:.75}
.doc-ppl-mark.none{color:var(--ts)}
.doc-ppl-yrs{color:var(--ts);font-size:11px}
.doc-ppl-role{margin-left:auto;color:var(--ts);font-size:10.5px}
.doc-card.doc-flash{animation:docFlash 1.6s ease-out}
@keyframes docFlash{0%{box-shadow:0 0 0 3px var(--hl-fill)}100%{box-shadow:0 0 0 0 transparent}}
.active-person-icon{cursor:pointer}
.active-person-pulse{transform-origin:50% 50%;animation:activePersonPulse 1.8s ease-out infinite}
@keyframes activePersonPulse{0%{transform:scale(.6);opacity:.9}100%{transform:scale(1.7);opacity:0}}
.karte-tip{position:absolute;bottom:8px;left:8px;font-size:11px;color:var(--ts);background:var(--s2);padding:4px 8px;border-radius:var(--r);border:.5px solid var(--bd);pointer-events:none;opacity:.9;z-index:400}
/* ─── Rechts ─── */
.right{overflow-y:auto;padding:14px;background:var(--bg)}
.stamp-section{margin-bottom:10px}
.sec-label{font-size:10px;font-weight:500;color:var(--tm);text-transform:uppercase;letter-spacing:.06em;margin-bottom:6px}
.card{background:var(--s2);border:.5px solid var(--bd);border-radius:12px;padding:10px 14px}
.card.accent{border:2px solid var(--ac)}
.card.clickable{cursor:pointer;transition:border-color .15s}
.card.clickable:hover{border-color:var(--ac)}
.card.highlighted{outline:2px solid var(--ac);outline-offset:1px}
.person-header{display:flex;align-items:center;gap:10px;margin-bottom:10px;padding-bottom:10px;border-bottom:.5px solid var(--bd)}
.avatar{width:40px;height:40px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:13px;font-weight:500;flex-shrink:0}
.av-m{background:var(--acb);color:var(--act)}
.av-f{background:var(--scb);color:var(--sc)}
.av-p{background:#ede8fd;color:#4a2db5}
.person-name{font-size:16px;font-weight:500}
.person-sub{font-size:12px;color:var(--ts)}
.fields{width:100%;border-collapse:collapse;font-size:13px}
.fields td{padding:3px 0;vertical-align:top}
.fields td:first-child{color:var(--ts);width:36%;padding-right:8px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.grid3{display:grid;grid-template-columns:repeat(3,1fr);gap:6px}
.mini-card{background:var(--s2);border:.5px solid var(--bd);border-radius:var(--r);padding:7px 9px;cursor:pointer;transition:border-color .15s}
.mini-card:hover{border-color:var(--ac)}
.mini-card.highlighted{outline:2px solid var(--ac);outline-offset:1px}
.mini-label{font-size:10px;color:var(--tm);margin-bottom:2px}
.mini-name{font-size:12px;font-weight:500;color:var(--ac)}
.mini-meta{font-size:11px;color:var(--ts)}
.child-card{background:var(--s2);border:.5px solid var(--bd);border-radius:var(--r);padding:6px 8px;cursor:pointer;text-align:center;transition:border-color .15s}
.child-card:hover{border-color:var(--ac)}
.child-card.highlighted{outline:2px solid var(--ac);outline-offset:1px}
.child-av{width:28px;height:28px;border-radius:50%;margin:0 auto 4px;display:flex;align-items:center;justify-content:center;font-size:10px;font-weight:500}
.child-name{font-size:11px;font-weight:500;color:var(--ac)}
.child-meta{font-size:10px;color:var(--ts)}
.doc-card{background:var(--s1);border:.5px solid var(--bd);border-radius:var(--r);padding:7px 10px;margin-bottom:5px}
.doc-title{font-size:13px;font-weight:500;color:var(--tx)}
.doc-id{flex-shrink:0;font-family:ui-monospace,Menlo,monospace;font-size:10.5px;line-height:1.4;color:var(--ts);border:.5px solid var(--bd);border-radius:4px;padding:0 5px;margin-top:1px;white-space:nowrap}
.doc-meta{font-size:11px;color:var(--ts);margin-top:2px}
.doc-link{font-size:12px;color:var(--ac);text-decoration:none;display:inline-flex;align-items:center;gap:3px;margin-top:4px}
.doc-link:hover{text-decoration:underline}
.badge{display:inline-block;font-size:10px;padding:1px 6px;border-radius:99px;margin-right:3px}
.badge-m{background:var(--acb);color:var(--act)}
.badge-f{background:var(--scb);color:var(--sc)}
.welcome{display:flex;flex-direction:column;align-items:center;justify-content:center;height:100%;gap:8px;color:var(--ts)}
.welcome h2{font-size:18px;font-weight:500;color:var(--tx)}
#tooltip{position:fixed;background:var(--s2);border:.5px solid var(--bds);border-radius:var(--r);padding:7px 11px;font-size:12px;pointer-events:none;display:none;max-width:220px;line-height:1.6;z-index:999;box-shadow:0 2px 8px rgba(0,0,0,.12)}
/* ─── Buttons ─── */
.btn{font-size:12px;font-weight:500;padding:6px 12px;border-radius:var(--r);border:.5px solid var(--bd);background:var(--s1);color:var(--tx);cursor:pointer;transition:border-color .15s,background .15s}
.btn:hover{border-color:var(--ac)}
.btn-primary{background:var(--ac);border-color:var(--ac);color:#fff}
.btn-primary:hover{opacity:.9}
.btn-ghost{background:transparent;border-color:transparent;color:var(--ts)}
.btn-ghost:hover{color:var(--tx);background:var(--s1)}
.btn-sm{font-size:11px;padding:4px 9px}
.add-card{background:transparent;border:1.5px dashed var(--bd);border-radius:var(--r);padding:6px 8px;cursor:pointer;display:flex;align-items:center;justify-content:center;gap:4px;color:var(--ts);font-size:12px;transition:border-color .15s,color .15s;min-height:64px}
.add-card:hover{border-color:var(--ac);color:var(--ac)}
.add-card-row{padding:9px;min-height:0}
/* ─── Formular ─── */
.form-card{background:var(--s2);border:.5px solid var(--bd);border-radius:12px;padding:14px}
.form-title{font-size:14px;font-weight:500;margin-bottom:10px;display:flex;align-items:center;gap:8px}
.form-title .tag{font-size:10px;font-weight:500;padding:2px 7px;border-radius:99px;background:var(--acb);color:var(--act)}
.form-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.form-field{display:flex;flex-direction:column;gap:3px;margin-bottom:10px}
.form-field.full{grid-column:1/-1}
.form-field label{font-size:11px;color:var(--ts);font-weight:500}
.form-field input[type=text],.form-field input[type=number],.form-field select,.form-field textarea{
  padding:6px 9px;border:.5px solid var(--bd);border-radius:var(--r);background:var(--s1);color:var(--tx);font-size:13px;font-family:inherit}
.form-field input:focus,.form-field select:focus,.form-field textarea:focus{outline:2px solid var(--ac);outline-offset:-1px}
.form-field textarea{resize:vertical;min-height:44px}
.date-row{display:grid;grid-template-columns:1fr 1fr 1.3fr;gap:5px}
.date-row input{text-align:center}
.autocomplete-wrap{position:relative}
.autocomplete-list{position:absolute;top:100%;left:0;right:0;margin-top:2px;background:var(--s2);border:.5px solid var(--bds);border-radius:var(--r);box-shadow:0 4px 14px rgba(0,0,0,.14);max-height:190px;overflow-y:auto;z-index:50;display:none}
.autocomplete-list.open{display:block}
.autocomplete-item{padding:6px 9px;cursor:pointer;font-size:12px;border-bottom:.5px solid var(--bd)}
.autocomplete-item:last-child{border-bottom:none}
.autocomplete-item:hover,.autocomplete-item.sel{background:var(--acb)}
.autocomplete-item .aci-sub{font-size:10px;color:var(--ts)}
.autocomplete-item.new-item{color:var(--ac);font-weight:500}
.chip{display:inline-flex;align-items:center;gap:6px;background:var(--acb);color:var(--act);border-radius:99px;padding:4px 10px 4px 8px;font-size:12px;font-weight:500}
.chip button{background:none;border:none;color:var(--act);cursor:pointer;font-size:13px;line-height:1;padding:0}
.radio-group{display:flex;flex-direction:column;gap:6px}
.radio-opt{display:flex;align-items:flex-start;gap:8px;padding:8px 9px;border:.5px solid var(--bd);border-radius:var(--r);cursor:pointer;transition:border-color .15s}
.radio-opt:hover{border-color:var(--ac)}
.radio-opt.checked{border-color:var(--ac);background:var(--acb)}
.radio-opt input{margin-top:2px}
.radio-opt .ro-label{font-size:12px;font-weight:500}
.radio-opt .ro-sub{font-size:11px;color:var(--ts);margin-top:2px}
.radio-opt .ro-body{margin-top:8px;display:none}
.radio-opt.checked .ro-body{display:block}
.form-actions{display:flex;gap:8px;justify-content:flex-end;margin-top:14px;padding-top:12px;border-top:.5px solid var(--bd)}
.form-hint{font-size:11px;color:var(--tm);margin-top:2px}
.dummy-banner{background:var(--wab);color:var(--wat);font-size:11px;padding:6px 10px;border-radius:var(--r);margin-bottom:10px}
.toast{position:fixed;bottom:20px;left:50%;transform:translateX(-50%);background:var(--s2);border:.5px solid var(--bds);border-radius:var(--r);padding:10px 16px;font-size:12px;box-shadow:0 4px 14px rgba(0,0,0,.18);z-index:1000;max-width:420px;white-space:pre-wrap}
</style>
</head>
<body>
<header>
  <h1>Genealogie</h1>
  <span id="hinfo">Datenbank geladen</span>
  <div style="flex:1"></div>
  <button class="btn btn-primary" onclick="newPersonForm()">+ Neue Person</button>
</header>
<div class="layout">
  <div class="left">
    <div class="search-box">
      <input id="q" type="search" placeholder="Name oder Ort suchen…" autocomplete="off" oninput="onSearch(this.value)">
      <div class="results" id="results"></div>
    </div>
    <div class="faecher-wrap">
      <div class="faecher-header">
        <label id="view-label">Ahnenfächer</label>
        <div style="display:flex;gap:8px;align-items:center">
          <div class="view-toggle">
            <button id="view-btn-faecher" class="active" onclick="switchView('faecher')">Fächer</button>
            <button id="view-btn-karte" onclick="switchView('karte')">Karte</button>
          </div>
          <div class="basis-ctrl" id="basis-ctrl" style="display:none">
            <span>Ort:</span>
            <select id="basis-sel" onchange="onBasisChange()">
              <option value="birth">Geburt</option>
              <option value="death">Tod</option>
            </select>
          </div>
          <div class="proband-ctrl">
            <span>Proband:</span>
            <input type="number" id="proband-id" value="1" min="1" onchange="loadCurrentView(true)">
            <button id="proband-pull" onclick="pullProband()" disabled
                    title="Geöffnete Person als Proband übernehmen">← aktuelle Person</button>
          </div>
          <div class="gen-ctrl" id="gen-ctrl">
            <span id="gen-label">Gen 7</span>
            <input type="range" id="gen-sl" min="2" max="12" value="7" step="1" oninput="onGenChange()">
          </div>
        </div>
      </div>
      <div class="faecher-canvas" id="faecher-wrap">
        <canvas id="faecher-cv"></canvas>
      </div>
      <div class="faecher-canvas" id="karte-cv-wrap" style="display:none">
        <div id="karte-cv"></div>
        <div class="karte-tip">Punktgröße = Personenzahl · Klick auf einen Ort öffnet den Ahnenkreis</div>
      </div>
    </div>
  </div>
  <div class="right" id="right">
    <div class="welcome">
      <h2>Willkommen</h2>
      <p>Name oder Ort suchen, oder Proband-ID links eingeben.</p>
    </div>
  </div>
</div>
<div id="tooltip"></div>

<script>
let activePid = null, highlightPid = null, lastPersonData = null;
// Einheitliches Hinweis-Highlighting (orange) – synchron halten mit --hl-fill/--hl-stroke im CSS.
const HL_FILL = '#FFB800', HL_STROKE = '#FF8800';
// Menge hervorgehobener Personen (z.B. alle Personen eines Dokuments). Anders als
// highlightPid (Hover, eine Person) blendet sie auf der Karte die übrigen Orte ab.
let highlightSet = new Set();
let faecherData = [], faecherHits = [], faecherProband = 1;
let searchTimer;

// ══════════════════════════════════════════════════════════════════════════
// Person-Formular  –  Anlegen & Bearbeiten (funktionale Version)
// ══════════════════════════════════════════════════════════════════════════

let formState = null;

function esc(s) { return String(s==null?'':s).replace(/'/g,"\\'").replace(/"/g,'&quot;'); }
function escHtml(s) { return String(s==null?'':s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }

// ── Formular öffnen ──────────────────────────────────────────────────────
function newPersonForm(context) {
  // context-Varianten:
  //  {familyId, familyLabel, role:'child'}                    – "+" in einer Nachkommensliste
  //  {forPersonId, forPersonLabel, role:'parent-new-family'}  – "+ Neue Familie"
  //  {childId, childLabel, slotLabel, role:'parent-of-child'} – "+ Elternteil hinzufügen"
  //  undefined                                                 – globaler "+ Neue Person"-Button
  const role = context?.role;
  formState = {
    mode: 'new',
    vorname:'', nachname:'', geburtsname:'', sex:'',
    bt:'', bm:'', by:'', birthPlaceId:null, birthPlaceText:'',
    dt:'', dm:'', dy:'', deathPlaceId:null, deathPlaceText:'',
    notizen:'',
    relType: role === 'child' ? 'child' : role === 'parent-new-family' ? 'partner-new-family'
             : role === 'parent-of-child' ? 'parent' : 'none',
    relLocked: !!role,
    relFamilyId: context?.familyId || null,
    relFamilyLabel: context?.familyLabel || '',
    relChildId: context?.childId || null,
    relChildLabel: context?.childLabel || '',
    relSlotLabel: context?.slotLabel || '',
    forPersonId: context?.forPersonId || null,
    forPersonLabel: context?.forPersonLabel || '',
    unionType: 'unknown',
    mt:'', mm:'', my:'', marriagePlaceId:null, marriagePlaceText:'',
  };
  document.getElementById('right').innerHTML = renderPersonForm();
  document.getElementById('f-vorname')?.focus();
}

function cancelPersonForm() {
  formState = null;
  if (activePid) loadPerson(activePid);
  else document.getElementById('right').innerHTML =
    `<div class="welcome"><h2>Willkommen</h2><p>Name oder Ort suchen, oder Proband-ID links eingeben.</p></div>`;
}

// ── Bearbeiten-Modus: einfache Attribute einer bestehenden Person ────────
// Bewusst OHNE Familienzuordnung – strukturelle Änderungen (Umhängen an
// eine andere Familie) sind hier ausgeklammert, siehe Chat-Absprache.
function editPersonForm() {
  const d = lastPersonData;
  if (!d) return;
  formState = {
    mode: 'edit',
    personId: d.id,
    vorname: d.given_name || '',
    nachname: d.birth_name || '',
    geburtsname: '',
    sex: d.sex || '',
    bt: pad2(d.birth_day), bm: pad2(d.birth_month), by: d.birth_year || '',
    birthPlaceId: null, birthPlaceText: d.birth_place || '',
    dt: pad2(d.death?.day), dm: pad2(d.death?.month), dy: d.death?.year || '',
    deathPlaceId: null, deathPlaceText: d.death?.ort || '',
    notizen: d.notes || '',
    relType: 'none', relLocked: false,
  };
  document.getElementById('right').innerHTML = renderPersonForm();
  document.getElementById('f-vorname')?.focus();
}

// ── Autocomplete: Ort / Familie / Person – live gegen die Datenbank ──────
let acDebounce;
function acInput(key, value) {
  clearTimeout(acDebounce);
  const box = document.getElementById('ac-'+key);
  const minLen = (key === 'relFamily' || key === 'relChild') ? 2 : 1;
  if (!value || value.trim().length < minLen) {
    if (box) { box.classList.remove('open'); box.innerHTML = ''; }
    return;
  }
  acDebounce = setTimeout(() => acFetch(key, value.trim()), 220);
}

async function acFetch(key, query) {
  const isPlace = key==='birthPlace' || key==='deathPlace' || key==='marriagePlace';
  const endpoint = isPlace ? `/api/places?q=${encodeURIComponent(query)}`
    : key==='relFamily' ? `/api/families?q=${encodeURIComponent(query)}`
    : `/api/persons?q=${encodeURIComponent(query)}`;
  let list = [];
  try {
    const res = await fetch(endpoint);
    if (res.ok) list = await res.json();
  } catch (e) { /* Netzwerkfehler ignorieren, zeigt "Keine Treffer" */ }

  const labelFn = isPlace ? (p=>p.name) : key==='relFamily' ? (f=>f.label) : (p=>`${p.family||'?'}, ${p.given||'?'}`);
  const subFn = key==='relChild' ? (p=>'ID '+p.id+(p.birth_year?' · *'+p.birth_year:'')) : null;

  const box = document.getElementById('ac-'+key);
  if (!box) return;
  let html = list.map(it => `
    <div class="autocomplete-item" onclick="acPick('${key}', ${it.id}, '${esc(labelFn(it))}')">
      ${labelFn(it)}${subFn ? `<div class="aci-sub">${subFn(it)}</div>` : ''}
    </div>`).join('');
  if (isPlace) {
    html += `<div class="autocomplete-item new-item" onclick="acPickNew('${key}', '${esc(query)}')">
      + „${query}" als neuen Ort anlegen</div>`;
  } else if (!html) {
    html = `<div class="autocomplete-item" style="color:var(--tm);cursor:default">Keine Treffer</div>`;
  }
  box.innerHTML = html;
  box.classList.add('open');
}

function acPick(key, id, label) {
  applyAc(key, id, label, false);
}
function acPickNew(key, text) {
  applyAc(key, null, text, true);
}
function applyAc(key, id, label, isNew) {
  const map = {
    birthPlace:    ['birthPlaceId','birthPlaceText'],
    deathPlace:    ['deathPlaceId','deathPlaceText'],
    marriagePlace: ['marriagePlaceId','marriagePlaceText'],
    relFamily:     ['relFamilyId','relFamilyLabel'],
    relChild:      ['relChildId','relChildLabel'],
  };
  const [idKey, textKey] = map[key];
  formState[idKey] = id;
  formState[textKey] = label;
  formState[textKey+'IsNew'] = isNew;
  document.getElementById('right').innerHTML = renderPersonForm();
}
function acClear(key) {
  applyAc(key, null, '', false);
  setTimeout(() => document.getElementById('inp-'+key)?.focus(), 0);
}

function placeChipOrInput(key, idField, textField, placeholder) {
  const id = formState[idField], text = formState[textField], isNew = formState[textField+'IsNew'];
  if (id || text) {
    return `<div class="chip">${text}${isNew ? ' <span style="opacity:.7">(neu)</span>' : ''}
      <button type="button" onclick="acClear('${key}')" title="Ändern">✕</button></div>`;
  }
  return `<div class="autocomplete-wrap">
    <input type="text" id="inp-${key}" placeholder="${placeholder}" autocomplete="off"
      oninput="acInput('${key}', this.value)"
      onblur="setTimeout(()=>document.getElementById('ac-${key}')?.classList.remove('open'),150)">
    <div class="autocomplete-list" id="ac-${key}"></div>
  </div>`;
}

// ── Formular rendern ─────────────────────────────────────────────────────
function renderPersonForm() {
  const s = formState;
  const isEdit = s.mode === 'edit';
  return `
  <div class="form-card">
    <div class="form-title">${isEdit ? `✎ Person bearbeiten (ID ${s.personId})` : '+ Neue Person'}</div>
    ${isEdit ? `<div class="form-hint" style="margin-bottom:10px">Nur einfache Attribute. Familienzuordnung ändern (Umhängen an eine andere Familie) ist hier bewusst nicht möglich – das läuft vorerst weiter direkt über SQL.</div>` : ''}
    ${s.errorMsg ? `<div class="dummy-banner" style="background:#fbe4e4;color:#a23b3b">⚠ ${escHtml(s.errorMsg)}</div>` : ''}

    <div class="form-grid">
      <div class="form-field"><label>Vorname</label>
        <input type="text" id="f-vorname" value="${esc(s.vorname)}" oninput="s('vorname',this.value)"></div>
      <div class="form-field"><label>Nachname</label>
        <input type="text" id="f-nachname" value="${esc(s.nachname)}" oninput="s('nachname',this.value)"></div>
      <div class="form-field"><label>Geburtsname (falls abweichend)</label>
        <input type="text" value="${esc(s.geburtsname)}" oninput="s('geburtsname',this.value)"></div>
      <div class="form-field"><label>Geschlecht</label>
        <select onchange="sSelect('sex',this.value)">
          <option value="" ${s.sex===''?'selected':''}>–</option>
          <option value="M" ${s.sex==='M'?'selected':''}>männlich</option>
          <option value="F" ${s.sex==='F'?'selected':''}>weiblich</option>
          <option value="X" ${s.sex==='X'?'selected':''}>divers/unbekannt</option>
        </select></div>
    </div>

    <div class="form-field full"><label>Geburtsdatum</label>
      <div class="date-row">
        <input type="number" placeholder="TT" min="1" max="31" value="${esc(s.bt)}" oninput="s('bt',this.value)">
        <input type="number" placeholder="MM" min="1" max="12" value="${esc(s.bm)}" oninput="s('bm',this.value)">
        <input type="number" placeholder="JJJJ" min="1" max="2100" value="${esc(s.by)}" oninput="s('by',this.value)">
      </div>
    </div>
    <div class="form-field full"><label>Geburtsort</label>
      ${placeChipOrInput('birthPlace','birthPlaceId','birthPlaceText','Ort suchen oder neu anlegen…')}
      <div class="form-hint">Bekannten Ort aus der Liste wählen, oder einen neuen Namen eintippen und „neu anlegen" wählen.</div>
    </div>

    <div class="form-field full"><label>Sterbedatum (optional)</label>
      <div class="date-row">
        <input type="number" placeholder="TT" min="1" max="31" value="${esc(s.dt)}" oninput="s('dt',this.value)">
        <input type="number" placeholder="MM" min="1" max="12" value="${esc(s.dm)}" oninput="s('dm',this.value)">
        <input type="number" placeholder="JJJJ" min="1" max="2100" value="${esc(s.dy)}" oninput="s('dy',this.value)">
      </div>
    </div>
    <div class="form-field full"><label>Sterbeort (optional)</label>
      ${placeChipOrInput('deathPlace','deathPlaceId','deathPlaceText','Ort suchen oder neu anlegen…')}
    </div>

    <div class="form-field full"><label>Notizen</label>
      <textarea oninput="s('notizen',this.value)">${esc(s.notizen)}</textarea></div>

    ${isEdit ? '' : `<div class="form-field full"><label>Familienzuordnung</label>
      ${renderRelSection()}
    </div>`}

    <div class="form-actions">
      <button class="btn" onclick="cancelPersonForm()">Abbrechen</button>
      <button class="btn btn-primary" id="btn-save" onclick="${isEdit ? 'saveEditPerson()' : 'savePerson()'}" ${s.saving?'disabled':''}>${s.saving?'Speichert…':'Speichern'}</button>
    </div>
  </div>`;
}

function renderRelSection() {
  const s = formState;
  if (s.relType === 'partner-new-family') {
    // Kontext kam aus dem "+ Neue Familie"-Button -> die neue Person wird Partner/-in
    return `<div class="radio-opt checked" style="cursor:default">
      <div style="flex:1">
        <div class="ro-label">Neue Familie mit ${s.forPersonLabel || ('Person #'+s.forPersonId)}</div>
        <div class="ro-sub">Diese Person wird als Partner/-in in einer neuen Familie eingetragen.</div>
        <div class="ro-body" style="display:block">
          <div class="form-grid" style="margin-top:6px">
            <div class="form-field"><label>Verbindungsart</label>
              <select onchange="sSelect('unionType',this.value)">
                <option value="unknown" ${s.unionType==='unknown'?'selected':''}>unbekannt</option>
                <option value="married" ${s.unionType==='married'?'selected':''}>verheiratet</option>
                <option value="partnership" ${s.unionType==='partnership'?'selected':''}>Partnerschaft</option>
                <option value="none" ${s.unionType==='none'?'selected':''}>keine formale Verbindung</option>
              </select></div>
            <div class="form-field"><label>Heiratsdatum</label>
              <div class="date-row">
                <input type="number" placeholder="TT" value="${esc(s.mt)}" oninput="s('mt',this.value)">
                <input type="number" placeholder="MM" value="${esc(s.mm)}" oninput="s('mm',this.value)">
                <input type="number" placeholder="JJJJ" value="${esc(s.my)}" oninput="s('my',this.value)">
              </div></div>
            <div class="form-field full"><label>Heiratsort</label>
              ${placeChipOrInput('marriagePlace','marriagePlaceId','marriagePlaceText','Ort suchen oder neu anlegen…')}
            </div>
          </div>
        </div>
      </div>
    </div>`;
  }
  if (s.relLocked) {
    if (s.relType === 'parent') {
      // Kontext kam aus "+ Elternteil hinzufügen" -> Kind ist schon fest, Person wird Elternteil
      return `<div class="radio-opt checked" style="cursor:default">
        <div>
          <div class="ro-label">${s.relSlotLabel || 'Elternteil'} von ${s.relChildLabel || ('Person #'+s.relChildId)}</div>
          <div class="ro-sub">Wird als Elternteil eingetragen. Existiert für das Kind schon eine Familie mit freiem Elternteil-Platz, wird dort ergänzt – sonst wird eine neue Familie angelegt.</div>
        </div>
      </div>`;
    }
    // Kontext kam aus der Nachkommensliste einer Familie -> fest vorgegeben
    return `<div class="radio-opt checked" style="cursor:default">
      <div>
        <div class="ro-label">Kind in Familie</div>
        <div class="ro-sub">${s.relFamilyLabel || ('Familie #'+s.relFamilyId)} · wird als Nachkomme dieser Familie eingetragen</div>
      </div>
    </div>`;
  }
  const opt = (val, label, sub, body) => `
    <label class="radio-opt ${s.relType===val?'checked':''}">
      <input type="radio" name="reltype" value="${val}" ${s.relType===val?'checked':''} onchange="sSelect('relType','${val}')">
      <div style="flex:1">
        <div class="ro-label">${label}</div>
        <div class="ro-sub">${sub}</div>
        <div class="ro-body">${body||''}</div>
      </div>
    </label>`;
  return `<div class="radio-group">
    ${opt('none','Keine Zuordnung','Person ohne Eltern-/Kind-Verknüpfung anlegen')}
    ${opt('child','Kind einer bestehenden Familie','Ordnet die Person als Nachkomme einer Familie zu', `
      ${placeChipOrInput('relFamily','relFamilyId','relFamilyLabel','Familie suchen (z. B. Elternnamen)…')}
      <div class="form-hint">Familie nicht gefunden? Erst einen Elternteil über „Elternteil eines Kindes" oder im bestehenden Datensatz anlegen.</div>`)}
    ${opt('parent','Elternteil eines bestehenden Kindes','Legt bei Bedarf automatisch eine neue Familie an', `
      ${placeChipOrInput('relChild','relChildId','relChildLabel','Kind suchen…')}`)}
  </div>`;
}

function s(field, value) {
  formState[field] = value;
  // Textfelder: kein Re-Render, sonst geht bei jedem Tastendruck der Fokus verloren.
}
function sSelect(field, value) {
  formState[field] = value;
  // Select/Radio feuern nur bei Auswahl (nicht pro Tastendruck) -> Re-Render ok,
  // wird gebraucht damit z.B. der Familien-/Kind-Sucher unter dem Radio erscheint.
  document.getElementById('right').innerHTML = renderPersonForm();
}

// F-001: Tag/Monat immer zweistellig (3 → "03"), sonst verwirft parse_date
// im Backend Monat und Tag. joinDate baut "YYYY-MM-DD"/"YYYY-MM"/"YYYY".
const pad2 = v => (v == null || v === '') ? '' : String(v).padStart(2, '0');
const joinDate = (y, m, t) =>
  [y, pad2(m), pad2(t)].filter(Boolean).join('-') || undefined;
// Unplausible Kombinationen abfangen (Tag ohne Monat würde als Monat gedeutet)
function dateError(y, m, t, label) {
  if ((t && !m) || (m && !y)) return `${label}: unvollständige Angabe – Tag braucht Monat, Monat braucht Jahr.`;
  if (m && (+m < 1 || +m > 12)) return `${label}: Monat muss 1–12 sein.`;
  if (t && (+t < 1 || +t > 31)) return `${label}: Tag muss 1–31 sein.`;
  return null;
}
function validateDates(s) {
  return dateError(s.by, s.bm, s.bt, 'Geburtsdatum')
      || dateError(s.dy, s.dm, s.dt, 'Sterbedatum')
      || dateError(s.my, s.mm, s.mt, 'Heiratsdatum');
}

function buildCommonFields(s) {
  return {
    vorname: s.vorname || undefined,
    nachname: s.nachname || undefined,
    geburtsname: s.geburtsname || undefined,
    sex: s.sex || undefined,
    geburt: (s.by || s.birthPlaceText) ? {
      datum: joinDate(s.by, s.bm, s.bt),
      ort: s.birthPlaceText || undefined,
    } : undefined,
    tod: (s.dy || s.deathPlaceText) ? {
      datum: joinDate(s.dy, s.dm, s.dt),
      ort: s.deathPlaceText || undefined,
    } : undefined,
    notizen: s.notizen || undefined,
  };
}

// ── "Speichern" – neue Person anlegen (POST /api/person) ─────────────────
async function savePerson() {
  const s = formState;
  if (!s.vorname.trim() && !s.nachname.trim()) {
    s.errorMsg = 'Bitte mindestens Vor- oder Nachname eingeben.';
    document.getElementById('right').innerHTML = renderPersonForm();
    return;
  }
  const dateErr = validateDates(s);
  if (dateErr) {
    s.errorMsg = dateErr;
    document.getElementById('right').innerHTML = renderPersonForm();
    return;
  }
  const payload = { action: 'add', ...buildCommonFields(s), beziehungen: [] };
  if (s.relType === 'child' && s.relFamilyId) {
    payload.beziehungen.push({typ: 'kind_von_family', family_id: s.relFamilyId});
  } else if (s.relType === 'parent' && s.relChildId) {
    payload.beziehungen.push({typ: 'elternteil_von', child_id: s.relChildId});
  } else if (s.relType === 'partner-new-family' && s.forPersonId) {
    payload.beziehungen.push({
      typ: 'partner_neue_familie',
      for_person_id: s.forPersonId,
      union_type: s.unionType,
      heirat: (s.my || s.marriagePlaceText) ? {
        datum: joinDate(s.my, s.mm, s.mt),
        ort: s.marriagePlaceText || undefined,
      } : undefined,
    });
  }

  s.saving = true; s.errorMsg = null;
  document.getElementById('right').innerHTML = renderPersonForm();
  try {
    const res = await fetch('/api/person', {
      method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Unbekannter Fehler beim Speichern.');
    formState = null;
    showToast(`Person angelegt (ID ${data.id})${data.kekule_rebuilt ? ' · Kekule-Nummern neu berechnet' : ''} ✓`);
    await loadPerson(data.id);
    await loadFaecher();
  } catch (e) {
    s.saving = false;
    s.errorMsg = e.message;
    document.getElementById('right').innerHTML = renderPersonForm();
  }
}

// ── "Speichern" im Bearbeiten-Modus (PUT /api/person/<id>) ───────────────
// WICHTIG: Namensänderungen laufen serverseitig NIE per UPDATE name ...,
// das würde alle Personen mit demselben Namenswert treffen – stattdessen
// upsert_name() + person_name.name_id für diese Person umbiegen. Ebenso
// bei Orten: birth_place_id auf eine (ggf. neue) place-Zeile umbiegen,
// niemals den bestehenden Ortsnamen selbst überschreiben.
async function saveEditPerson() {
  const s = formState;
  if (!s.vorname.trim() && !s.nachname.trim()) {
    s.errorMsg = 'Bitte mindestens Vor- oder Nachname eingeben.';
    document.getElementById('right').innerHTML = renderPersonForm();
    return;
  }
  const dateErr = validateDates(s);
  if (dateErr) {
    s.errorMsg = dateErr;
    document.getElementById('right').innerHTML = renderPersonForm();
    return;
  }
  const payload = { action: 'update', person_id: s.personId, ...buildCommonFields(s) };

  s.saving = true; s.errorMsg = null;
  document.getElementById('right').innerHTML = renderPersonForm();
  try {
    const res = await fetch(`/api/person/${s.personId}`, {
      method: 'PUT', headers: {'Content-Type':'application/json'}, body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Unbekannter Fehler beim Speichern.');
    const savedId = s.personId;
    formState = null;
    showToast('Änderungen gespeichert ✓');
    await loadPerson(savedId);
  } catch (e) {
    s.saving = false;
    s.errorMsg = e.message;
    document.getElementById('right').innerHTML = renderPersonForm();
  }
}

function showToast(msg) {
  document.querySelectorAll('.toast').forEach(t => t.remove());
  const t = document.createElement('div');
  t.className = 'toast';
  t.textContent = msg;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 7000);
}

// ── Suche ──────────────────────────────────────────────────────────────────
function onSearch(v) {
  clearTimeout(searchTimer);
  if (!v || v.length < 2) { document.getElementById('results').innerHTML = ''; return; }
  searchTimer = setTimeout(async () => {
    const res = await fetch(`/api/search?q=${encodeURIComponent(v)}`);
    const data = await res.json();
    const el = document.getElementById('results');
    if (!data.length) { el.innerHTML = '<div style="font-size:12px;color:var(--tm);padding:4px 8px">Keine Treffer</div>'; return; }
    el.innerHTML = data.map(p => {
      const tag = p.match_type && p.match_type.startsWith('ort:')
        ? `<span class="result-tag">${p.match_type.replace('ort:','')}</span>` : '';
      return `<div class="result-item" data-id="${p.id}"
        onclick="loadPerson(${p.id})"
        onmouseenter="setHighlight(${p.id})"
        onmouseleave="setHighlight(null)">
        <div class="result-name">${p.nachname||'?'}, ${p.vorname||'?'}${tag}</div>
        <div class="result-meta">ID ${p.id}${p.birth_year?' · *'+p.birth_year:''}</div>
      </div>`;
    }).join('');
  }, 180);
}

// ── Highlight-Koordination ─────────────────────────────────────────────────
function setHighlight(pid) {
  highlightPid = pid;
  applyHighlightClasses();
  drawFaecher();
  updateKarteHighlight();
}

// Setzt die Personenmenge fuer das Mengen-Highlighting (leer/null = aus).
function setHighlightSet(ids) {
  highlightSet = new Set(ids || []);
  applyHighlightClasses();
  drawFaecher();
  updateKarteHighlight();
}

// .highlighted-Klasse: Hover-Person ueberall; Mengen-Personen nur in den
// Ahnenkreis-Segmenten (die Stammdatenblatt-Karten bleiben beim Hover-Verhalten).
function applyHighlightClasses() {
  document.querySelectorAll('[data-id]').forEach(el => {
    const id = parseInt(el.dataset.id);
    const inSet = highlightSet.has(id) && !!el.closest('.ahnenkreis-icon');
    el.classList.toggle('highlighted', id === highlightPid || inSet);
  });
}

// ── Person laden ───────────────────────────────────────────────────────────
// C-010: geöffnete Person als Fächer-Proband übernehmen (Pull vom Fächer aus)
function pullProband() {
  if (!activePid) return;
  document.getElementById('proband-id').value = activePid;
  loadCurrentView(true);
}

async function loadPerson(pid) {
  activePid = pid;
  // C-012: offene Dokument-Personenliste samt Mengen-Highlighting zuruecksetzen;
  // auch einen "haengenden" Hover (Element verschwindet beim Neu-Rendern) loesen.
  openDocIdx = null;
  highlightPid = null;
  setHighlightSet([]);
  document.getElementById('proband-pull').disabled = false;
  document.querySelectorAll('.result-item').forEach(el =>
    el.classList.toggle('active', parseInt(el.dataset.id) === pid));
  const res = await fetch(`/api/person/${pid}`);
  if (!res.ok) { document.getElementById('right').innerHTML = `<div class="welcome"><p>Person ${pid} nicht gefunden.</p></div>`; return; }
  const d = await res.json();
  lastPersonData = d;
  document.getElementById('right').innerHTML = renderStamm(d);
  document.getElementById('hinfo').textContent =
    `${d.birth_name||'?'}, ${d.given_name||'?'} · ID ${pid}`;
  updateActiveMarker();
}

// ── Stammdatenblatt rendern ────────────────────────────────────────────────
function fmt(y,m,d,pl) {
  if (!y && !pl) return '–';
  let dt = '';
  if (y) dt = (d&&m) ? `${String(d).padStart(2,'0')}.${String(m).padStart(2,'0')}.${y}`
               : m   ? `${String(m).padStart(2,'0')}.${y}` : String(y);
  return [dt, pl].filter(Boolean).join(' · ');
}
function ini(g,f) { return ((g||'?')[0]+(f||'?')[0]).toUpperCase(); }
function avCls(sex) { return sex==='M'?'av-m':sex==='F'?'av-f':'av-m'; }
function miniCard(p, label) {
  if (!p) return `<div class="mini-card" style="opacity:.4"><div class="mini-label">${label}</div><div class="mini-meta">Unbekannt</div></div>`;
  const sexBadge = p.sex ? `<span class="badge ${p.sex==='M'?'badge-m':'badge-f'}">${p.sex==='M'?'männlich':'weiblich'}</span>` : '';
  return `<div class="mini-card" data-id="${p.id}"
    onclick="loadPerson(${p.id})"
    onmouseenter="setHighlight(${p.id})"
    onmouseleave="setHighlight(null)">
    <div class="mini-label">${label} ${sexBadge}</div>
    <div class="mini-name">${p.family||'?'}, ${p.given||'?'}</div>
    <div class="mini-meta">ID ${p.id}${p.birth_year?' · *'+p.birth_year:''}</div>
  </div>`;
}
function childCard(c) {
  return `<div class="child-card" data-id="${c.id}"
    onclick="loadPerson(${c.id})"
    onmouseenter="setHighlight(${c.id})"
    onmouseleave="setHighlight(null)">
    <div class="child-av ${avCls(c.sex)}">${ini(c.given,c.family)}</div>
    <div class="child-name">${c.family||'?'}</div>
    <div class="child-meta">${c.given||'?'}</div>
    <div class="child-meta">${c.birth_year||'?'}${c.birth_place?' · '+c.birth_place:''}</div>
  </div>`;
}

function renderStamm(d) {
  const bn = d.birth_name||'?', gn = d.given_name||'?';
  const sexLabel = d.sex==='M'?'männlich':d.sex==='F'?'weiblich':'–';
  const unionLabel = {married:'verheiratet',partnership:'Partnerschaft',unknown:'unbekannt',none:'keine formale Verbindung'};
  const typeLabel = {photo:'Foto',certificate:'Urkunde',scan:'Scan',id_card:'Ausweis',letter:'Brief',map:'Karte',newspaper:'Zeitung',other:'Sonstiges'};
  let html = '';

  // ── Eltern nebeneinander (immer anzeigen, auch wenn beide unbekannt) ──
  {
    const childLabel = `${bn}, ${gn}`;
    const p1 = d.parents ? d.parents.parent_1 : null;
    const p2 = d.parents ? d.parents.parent_2 : null;
    html += `<div class="stamp-section"><div class="sec-label">Kind von</div><div class="grid2">`;
    [['Elternteil 1', p1], ['Elternteil 2', p2]].forEach(([lbl,p]) => {
      if (p) {
        html += `<div class="card clickable" data-id="${p.id}"
          onclick="loadPerson(${p.id})"
          onmouseenter="setHighlight(${p.id})"
          onmouseleave="setHighlight(null)">
          <div style="display:flex;align-items:center;gap:8px">
            <div class="avatar ${avCls(p.sex)}" style="width:32px;height:32px;font-size:11px">${ini(p.given,p.family)}</div>
            <div>
              <div style="font-size:11px;color:var(--tm);margin-bottom:1px">${lbl}</div>
              <div style="font-weight:500;color:var(--ac);font-size:13px">${p.family||'?'}, ${p.given||'?'}</div>
              <div style="font-size:11px;color:var(--ts)">ID ${p.id}${p.birth_year?' · *'+p.birth_year:''}</div>
            </div>
          </div>
        </div>`;
      } else {
        html += `<div class="add-card" style="min-height:52px" onclick="newPersonForm({role:'parent-of-child', childId:${d.id}, childLabel:'${esc(childLabel)}', slotLabel:'${lbl}'})">
          + ${lbl} hinzufügen
        </div>`;
      }
    });
    html += `</div></div>`;
  }

  // ── Hauptperson ──
  html += `<div class="stamp-section">
    <div class="card" style="border:2px solid var(--ac)" data-id="${d.id}">
      <div class="person-header">
        <div class="avatar av-p" style="width:52px;height:52px;font-size:16px">${ini(gn,bn)}</div>
        <div style="flex:1">
          <div class="person-name">${bn}, ${gn}</div>
          <div class="person-sub">ID ${d.id}${d.kekule_nr?' · Kekule '+d.kekule_nr:''} · ${sexLabel}</div>
        </div>
        <button class="btn btn-sm btn-ghost" title="Attribute bearbeiten" onclick="editPersonForm()">✎ Bearbeiten</button>
      </div>
      <table class="fields">
        ${tr('Geburtsname',`<strong>${bn}, ${gn}</strong>`)}
        ${d.name_changes.map(nc=>{
          const bis = nc.until ? `bis ${nc.until}` : 'bis heute';
          return tr(`Name ab ${nc.from}`,`<strong>${nc.value}, ${gn}</strong> <span style="font-size:11px;color:var(--tm)">${bis}</span>`);
        }).join('')}
        ${tr('Geburt', fmt(d.birth_year,d.birth_month,d.birth_day,d.birth_place))}
        ${d.death ? tr('Tod', fmt(d.death.year,d.death.month,d.death.day,d.death.ort)) : ''}
        ${d.confidence && d.confidence!=='exact' ? tr('Datensicherheit',`<span style="font-size:11px;padding:1px 6px;border-radius:99px;background:var(--wab);color:var(--wat)">${{ca:'ca.',estimated:'geschätzt',unknown:'unbekannt'}[d.confidence]||d.confidence}</span>`) : ''}
        ${d.notes ? tr('Notizen',`<span style="color:var(--ts);font-size:12px;font-style:italic">${d.notes}</span>`) : ''}
      </table>
    </div></div>`;

  // ── Geschwister ──
  if (d.siblings && d.siblings.length) {
    html += `<div class="stamp-section">
      <div class="sec-label">Geschwister (${d.siblings.length})</div>
      <div style="display:flex;flex-wrap:wrap;gap:6px">
        ${d.siblings.map(s => `<div class="mini-card" data-id="${s.id}"
          onclick="loadPerson(${s.id})"
          onmouseenter="setHighlight(${s.id})"
          onmouseleave="setHighlight(null)" style="flex:1;min-width:140px">
          <div class="mini-name">${s.family||'?'}, ${s.given||'?'}</div>
          <div class="mini-meta">*${s.birth_year||'?'}${s.birth_place?' · '+s.birth_place:''}</div>
        </div>`).join('')}
      </div></div>`;
  }

  // ── Eigene Familien ──
  d.families.forEach((fam, fi) => {
    html += `<div class="stamp-section">
      <div class="sec-label">Eigene Familie${d.families.length>1?' '+(fi+1):''}</div>`;

    // Partner-Karte
    if (fam.partner) {
      html += `<div class="card clickable" data-id="${fam.partner.id}"
        onclick="loadPerson(${fam.partner.id})"
        onmouseenter="setHighlight(${fam.partner.id})"
        onmouseleave="setHighlight(null)" style="margin-bottom:8px">
        <div style="display:flex;align-items:center;gap:8px">
          <div class="avatar ${avCls(fam.partner.sex)}" style="width:36px;height:36px;font-size:12px">${ini(fam.partner.given,fam.partner.family)}</div>
          <div style="flex:1">
            <div style="font-weight:500;color:var(--ac)">${fam.partner.family||'?'}, ${fam.partner.given||'?'}</div>
            <div style="font-size:12px;color:var(--ts)">ID ${fam.partner.id}${fam.partner.birth_year?' · *'+fam.partner.birth_year:''}</div>
          </div>
          <div style="text-align:right;font-size:12px;color:var(--ts)">
            ${fam.heirat_year ? fmt(fam.heirat_year,fam.heirat_month,fam.heirat_day,null)+'<br>'+( fam.heirat_ort||'') : ''}
            <div style="margin-top:2px"><span style="font-size:11px;padding:1px 6px;border-radius:99px;background:var(--${fam.union_type==='married'?'scb':'wab'});color:var(--${fam.union_type==='married'?'sc':'wat'})">${unionLabel[fam.union_type]||fam.union_type}</span></div>
          </div>
        </div>
      </div>`;
    }

    // Kinder
    const famLabel = `${bn}, ${gn}${fam.partner ? ' + '+(fam.partner.family||'?')+', '+(fam.partner.given||'?') : ''}`;
    html += `<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(110px,1fr));gap:6px">
        ${fam.children.map(c => `<div class="child-card" data-id="${c.id}"
          onclick="loadPerson(${c.id})"
          onmouseenter="setHighlight(${c.id})"
          onmouseleave="setHighlight(null)">
          <div class="child-av ${avCls(c.sex)}">${ini(c.given,c.family)}</div>
          <div class="child-name">${c.family||'?'}</div>
          <div class="child-meta">${c.given||'?'}</div>
          <div class="child-meta">${c.birth_year||'?'}</div>
          <div class="child-meta">${c.birth_place||''}</div>
        </div>`).join('')}
        <div class="add-card" onclick="newPersonForm({familyId:${fam.family_id}, familyLabel:'${esc(famLabel)}', role:'child'})">
          + neue Person
        </div>
      </div>`;
    if (!fam.children.length) {
      html += `<div style="font-size:12px;color:var(--tm);padding:4px 0 0">Keine Kinder erfasst</div>`;
    }
    html += `</div>`;
  });

  // ── Neue Familie anlegen ──
  html += `<div class="stamp-section">
    <div class="add-card add-card-row" onclick="newPersonForm({role:'parent-new-family', forPersonId:${d.id}, forPersonLabel:'${esc(bn+', '+gn)}'})">
      + Neue Familie (Partner/-in ${d.sex==='F'?'und Kind':'oder Kind'} hinzufügen)
    </div>
  </div>`;

  // ── Quellen & Dokumente ──
  if (d.documents && d.documents.length) {
    html += `<div class="stamp-section"><div class="sec-label">Quellen &amp; Dokumente (${d.documents.length})</div>`;
    d.documents.forEach((doc, i) => {
      html += `<div class="doc-card" data-doc-idx="${i}">
        <div style="display:flex;align-items:flex-start;gap:8px">
          ${docThumb(doc)}
          <div style="flex:1;min-width:0">
            <div style="display:flex;align-items:flex-start;gap:6px">
              <span class="doc-id" title="Dokument-ID (Tabelle document)">Dok ${doc.id}</span>
              <div class="doc-title">${doc.title}</div>
            </div>
            <div class="doc-meta">${typeLabel[doc.doc_type]||doc.doc_type}${doc.date_year?' · '+doc.date_year:''}${doc.source?' · <em>'+doc.source+'</em>':''}</div>
            ${doc.notes?`<div class="doc-meta" style="font-style:italic;margin-top:2px">${doc.notes}</div>`:''}
          </div>
          <div class="doc-actions">
          ${doc.file_path?`<a class="doc-link" href="/docs/${doc.file_path}" target="_blank" title="Dokument öffnen">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="flex-shrink:0"><path d="M18 13v6a2 2 0 01-2 2H5a2 2 0 01-2-2V8a2 2 0 012-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>
            öffnen</a>`:''}
          ${docPplButton(doc, i)}
          </div>
        </div>
        <div class="doc-ppl" id="doc-ppl-${i}" hidden></div>
      </div>`;
    });
    html += `</div>`;
  }

  return html;
}
function tr(l,v) { return `<tr><td>${l}</td><td>${v}</td></tr>`; }

// ── C-012: weitere Personen eines Dokuments (05.11.2026) ─────────────────
// 👥-Zaehler an der Dokumentkarte klappt die Liste auf; dabei werden alle
// darstellbaren Personen im offenen Bild (Faecher bzw. Karte) per
// setHighlightSet() orange hervorgehoben. Immer nur ein Dokument offen.
let openDocIdx = null;

// Vorschaubild links in der Dokumentkarte (05.11.2026): Thumbnail aus der DB,
// sonst Platzhalter mit Dateityp. Klick oeffnet das Dokument wie "öffnen".
function docThumb(doc) {
  const mime = doc.mime_type || '';
  const ph = mime === 'application/pdf' ? 'PDF'
           : mime.startsWith('text/') ? 'TXT'
           : mime.startsWith('image/') ? 'BILD' : 'DOK';
  const inner = doc.has_thumb
    ? `<img class="doc-thumb" src="/api/thumb/${doc.id}" loading="lazy" alt="">`
    : `<div class="doc-thumb doc-thumb-ph">${ph}</div>`;
  return doc.file_path
    ? `<a class="doc-thumb-link" href="/docs/${doc.file_path}" target="_blank" title="Dokument öffnen">${inner}</a>`
    : inner;
}
const DOC_ROLE_LABEL = { subject: 'betroffen', mentioned: 'erwähnt' };
const VIS_MARK = { vis: '◉', ghost: '◌', none: '○' };

function docPplButton(doc, i) {
  const n = (doc.others || []).length;
  if (!n) return '';
  return `<button class="doc-ppl-btn" onclick="toggleDocPersons(${i})" title="Weitere mit diesem Dokument verknüpfte Personen">👥 ${n} <span class="doc-ppl-chev">▸</span></button>`;
}

// 'vis' = im Bild hervorgehoben (Ahne), 'ghost' = Karte: Geisterpunkt (kein Ahne),
// 'none' = im aktuellen Bild nicht darstellbar
function personVisibility(pid) {
  if (viewMode === 'karte') {
    if (!karteData) return 'none';
    const pfx = mapBasis === 'birth' ? 'b' : 'd';
    if (karteData.data.some(p => p.id === pid && p[pfx + '_lat'] != null)) return 'vis';
    if ((karteData.others || []).some(p => p.id === pid && p[pfx + '_lat'] != null)) return 'ghost';
    return 'none';
  }
  return faecherData.some(p => p.id === pid) ? 'vis' : 'none';
}

function visTitle(v) {
  const ort = mapBasis === 'birth' ? 'Geburtsort' : 'Sterbeort';
  if (viewMode === 'karte') return {
    vis: 'Auf der Karte (Ahne)',
    ghost: 'Auf der Karte als Geisterpunkt (kein Ahne des Probanden)',
    none: `Nicht auf der Karte (kein ${ort} mit Koordinaten)`
  }[v];
  return {
    vis: 'Im Ahnenfächer',
    none: 'Nicht im Ahnenfächer (kein Ahne des Probanden oder außerhalb der Generationstiefe)'
  }[v];
}

function renderDocPersons(i) {
  const box = document.getElementById('doc-ppl-' + i);
  const doc = lastPersonData && lastPersonData.documents[i];
  if (!box || !doc) return;
  const others = doc.others || [];
  const vis = others.map(o => personVisibility(o.id));
  const nVis = vis.filter(v => v === 'vis').length;
  const nGhost = vis.filter(v => v === 'ghost').length;
  const head = viewMode === 'karte'
    ? `Auf der Karte: ${nVis} Ahnen${nGhost ? ' + ' + nGhost + ' weitere' : ''} von ${others.length}`
    : `Im Fächer: ${nVis} von ${others.length}`;
  let rows = '';
  others.forEach((o, j) => {
    const yrs = (o.by || o.dy) ? `${o.by || '?'}–${o.dy || '?'}` : '';
    rows += `<div class="doc-ppl-row${o.role === 'mentioned' ? ' mentioned' : ''}" data-id="${o.id}"
        onmouseenter="setHighlight(${o.id})" onmouseleave="setHighlight(null)"
        onclick="jumpFromDoc(${o.id}, ${doc.id})" title="Zu dieser Person springen">
      <span class="doc-ppl-mark ${vis[j]}" title="${visTitle(vis[j])}">${VIS_MARK[vis[j]]}</span>
      <span class="doc-ppl-name">${escHtml((o.nn || '?') + ', ' + (o.vn || '?'))}</span>
      <span class="doc-ppl-yrs">${yrs}</span>
      <span class="doc-ppl-role">${DOC_ROLE_LABEL[o.role] || escHtml(o.role || '')}</span>
    </div>`;
  });
  box.innerHTML = `<div class="doc-ppl-head">${head}</div>` + rows;
}

function closeDocPersons() {
  if (openDocIdx == null) return;
  const card = document.querySelector(`.doc-card[data-doc-idx="${openDocIdx}"]`);
  if (card) {
    card.classList.remove('open');
    const chev = card.querySelector('.doc-ppl-chev');
    if (chev) chev.textContent = '▸';
  }
  const box = document.getElementById('doc-ppl-' + openDocIdx);
  if (box) { box.hidden = true; box.innerHTML = ''; }
  openDocIdx = null;
}

function toggleDocPersons(i) {
  const wasOpen = openDocIdx === i;
  closeDocPersons();
  if (wasOpen) { setHighlightSet([]); return; }
  const doc = lastPersonData && lastPersonData.documents[i];
  const card = document.querySelector(`.doc-card[data-doc-idx="${i}"]`);
  const box = document.getElementById('doc-ppl-' + i);
  if (!doc || !card || !box) return;
  openDocIdx = i;
  card.classList.add('open');
  const chev = card.querySelector('.doc-ppl-chev');
  if (chev) chev.textContent = '▾';
  box.hidden = false;
  renderDocPersons(i);
  setHighlightSet((doc.others || []).map(o => o.id));
}

// ◉/◌/○ nach Wechsel von Ansicht, Proband, Generationstiefe oder Kartenbasis aktualisieren
function refreshDocPersons() {
  if (openDocIdx != null) renderDocPersons(openDocIdx);
}

// Absprung aus der Liste: Person laden, dasselbe Dokument dort ansteuern,
// kurz aufblinken lassen und dessen Personenliste gleich wieder oeffnen.
async function jumpFromDoc(pid, docId) {
  await loadPerson(pid);
  if (!lastPersonData || lastPersonData.id !== pid) return;
  const i = lastPersonData.documents.findIndex(dd => dd.id === docId);
  if (i < 0) return;
  const card = document.querySelector(`.doc-card[data-doc-idx="${i}"]`);
  if (!card) return;
  card.scrollIntoView({ block: 'center', behavior: 'smooth' });
  card.classList.add('doc-flash');
  setTimeout(() => card.classList.remove('doc-flash'), 1700);
  if ((lastPersonData.documents[i].others || []).length) toggleDocPersons(i);
}

// ── Fächerdiagramm ────────────────────────────────────────────────────────
const GEN_COLS = {
  0:'#7B5EA7',1:'#4A90D9',2:'#C0507A',3:'#20A0A0',4:'#D04060',
  5:'#8060C0',6:'#C05020',7:'#4080C0',8:'#A0C040',9:'#C04080',
  10:'#20C0A0',11:'#E06020'
};
function col(k) { if(k===1) return '#7B5EA7'; return k%2===0?'#4A90D9':'#C0507A'; }
function ecol() { return window.matchMedia('(prefers-color-scheme:dark)').matches?'#3a3836':'#d8d5ce'; }

async function loadFaecher() {
  const pid = parseInt(document.getElementById('proband-id').value) || 1;
  faecherProband = pid;
  const gen = parseInt(document.getElementById('gen-sl').value);
  const res = await fetch(`/api/faecher/${pid}?gen=${gen}`);
  if (!res.ok) return;
  const d = await res.json();
  faecherData = d.data;
  drawFaecher();
  refreshDocPersons();
}

function onGenChange() {
  const v = document.getElementById('gen-sl').value;
  document.getElementById('gen-label').textContent = `Gen ${v}`;
  loadCurrentView(false);
}

function loadCurrentView(fit) {
  if (viewMode === 'karte') loadKarte(!!fit); else loadFaecher();
}

// ══════════════════════════════════════════════════════════════════════════
// C-011: Ahnenkarte – Punkte je Ort + Ahnenkreis beim Anklicken
// ══════════════════════════════════════════════════════════════════════════
let viewMode = 'faecher';          // 'faecher' | 'karte'
let mapBasis = 'birth';            // 'birth' | 'death'
let karteData = null;              // letzte /api/karte-Antwort (roh)
let karteMap = null;               // Leaflet-Map-Instanz
let karteRenderer = null;          // eigener SVG-Renderer (fuer Gradient-Defs)
let karteLayer = null;             // LayerGroup mit den Orts-Punkten
let karteGhostLayer = null;        // Stufe 1b: temporaere Geisterpunkte (Nicht-Ahnen)
let karteMarkersByPlace = {};      // place_id -> Leaflet-Marker
let karteMarkerColors = {};        // place_id -> urspruengliche Randfarbe (fuer Hover-Reset)
let karteGroups = {};              // letzte in renderKarte() berechneten Orts-Gruppen
let karteMarkerOrder = [];         // place_ids in Zeichenreihenfolge (groesste zuerst)
let karteRaised = false;           // wurden Punkte per bringToFront() nach vorn geholt?
let ahnenkreisMarker = null;       // aktuell offener Ahnenkreis (divIcon-Marker)
let ahnenkreisPlaceId = null;
let activeMarker = null;           // fester Marker fuer die Person im offenen Stammdatenblatt

function switchView(mode) {
  viewMode = mode;
  document.getElementById('view-btn-faecher').classList.toggle('active', mode === 'faecher');
  document.getElementById('view-btn-karte').classList.toggle('active', mode === 'karte');
  document.getElementById('view-label').textContent = mode === 'faecher' ? 'Ahnenfächer' : 'Ahnenkarte';
  document.getElementById('faecher-wrap').style.display = mode === 'faecher' ? '' : 'none';
  document.getElementById('karte-cv-wrap').style.display = mode === 'karte' ? '' : 'none';
  document.getElementById('basis-ctrl').style.display = mode === 'karte' ? 'flex' : 'none';
  // C-011 (01.08.2026): Kartenansicht arbeitet ohne Generationstiefe-Limit,
  // der Regler bleibt nur fuer den Ahnenfaecher relevant und wird hier ausgeblendet.
  document.getElementById('gen-ctrl').style.display = mode === 'karte' ? 'none' : 'flex';
  if (mode === 'karte') {
    if (!karteMap) initKarte();
    loadKarte(true);
    setTimeout(() => karteMap && karteMap.invalidateSize(), 60);
  }
  refreshDocPersons();
}

function onBasisChange() {
  mapBasis = document.getElementById('basis-sel').value;
  closeAhnenkreis();
  renderKarte();
  updateActiveMarker();
  refreshDocPersons();
}

function initKarte() {
  karteMap = L.map('karte-cv', { zoomControl: true }).setView([49.35, 7.18], 8);
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 18, attribution: '&copy; OpenStreetMap-Mitwirkende'
  }).addTo(karteMap);
  karteRenderer = L.svg({ padding: 0.5 }).addTo(karteMap);
  karteLayer = L.layerGroup().addTo(karteMap);
  karteGhostLayer = L.layerGroup().addTo(karteMap);
  karteMap.on('click', () => closeAhnenkreis());
}

// Liefert das <defs>-Element im eigenen SVG-Renderer (angelegt falls noetig)
// und leert es, damit bei jedem renderKarte() nur die aktuell gueltigen
// Gradienten enthalten sind.
function ensureKarteDefs() {
  const svg = karteRenderer._container;
  let defs = svg.querySelector('defs');
  if (!defs) {
    defs = document.createElementNS('http://www.w3.org/2000/svg', 'defs');
    svg.insertBefore(defs, svg.firstChild);
  }
  defs.innerHTML = '';
  return defs;
}

// Radialer Farbverlauf je Ort: Zentrum = juengste dort vertretene Generation,
// Rand = aelteste – nutzt dieselbe Sepia-Skala wie der Ahnenkreis (genColor),
// damit Punkt- und Kreisdarstellung farblich konsistent bleiben.
function addPlaceGradient(defs, placeId, gMin, gMax, maxGenSlider) {
  const id = `karte-grad-${placeId}`;
  const grad = document.createElementNS('http://www.w3.org/2000/svg', 'radialGradient');
  grad.setAttribute('id', id);
  grad.setAttribute('cx', '50%'); grad.setAttribute('cy', '50%'); grad.setAttribute('r', '50%');
  const stop0 = document.createElementNS('http://www.w3.org/2000/svg', 'stop');
  stop0.setAttribute('offset', '0%');
  stop0.setAttribute('stop-color', genColor(gMin, maxGenSlider));
  const stop1 = document.createElementNS('http://www.w3.org/2000/svg', 'stop');
  stop1.setAttribute('offset', '100%');
  stop1.setAttribute('stop-color', genColor(gMax, maxGenSlider));
  grad.appendChild(stop0); grad.appendChild(stop1);
  defs.appendChild(grad);
  return id;
}

async function loadKarte(fit) {
  const pid = parseInt(document.getElementById('proband-id').value) || 1;
  faecherProband = pid;
  // Kein Gen-Parameter (01.08.2026): die Karte arbeitet ohne Generationstiefe-Limit,
  // get_ancestors() rekursiert serverseitig ohnehin nur so tief wie echte Daten reichen.
  const res = await fetch(`/api/karte/${pid}`);
  if (!res.ok) return;
  karteData = await res.json();
  closeAhnenkreis();
  renderKarte(fit);
  updateActiveMarker();
  refreshDocPersons();
}

function karteGroupByPlace() {
  const groups = {};
  if (!karteData) return groups;
  const pfx = mapBasis === 'birth' ? 'b' : 'd';
  for (const p of karteData.data) {
    const placeId = p[pfx + '_pid'], lat = p[pfx + '_lat'], lng = p[pfx + '_lng'];
    // Personen ohne Ort oder ohne Koordinaten: wie unbekannter Ort behandelt, tauchen nicht auf.
    if (placeId == null || lat == null || lng == null) continue;
    if (!groups[placeId]) groups[placeId] = { lat, lng, name: p[pfx + '_name'], persons: [] };
    groups[placeId].persons.push(p);
  }
  return groups;
}

function accentColor() {
  return getComputedStyle(document.body).getPropertyValue('--ac').trim() || '#185fa5';
}

// Fixer dunkler Sepia-Ton fuer die Aussenkontur der unaufgefalteten Karten-
// Punkte (01.08.2026) -- gleiche Farbfamilie wie genColor(), aber unabhaengig
// von der jeweiligen Generation, damit auch Orte mit nur jungen (hellen)
// Generationen als Punkt klar erkennbar bleiben.
const KARTE_STROKE = 'hsl(35,60%,26%)';

function renderKarte(fit) {
  if (!karteMap) return;
  karteLayer.clearLayers();
  karteMarkersByPlace = {};
  karteMarkerColors = {};
  karteRaised = false;
  const groups = karteGroupByPlace();
  karteGroups = groups;
  const bounds = [];
  // Farbskala-Anker (01.08.2026): seit die Karte ohne Regler-Limit arbeitet,
  // orientiert sich genColor() an der tatsaechlich tiefsten vorkommenden
  // Generation (vom Server geliefert) statt an der Reglerposition.
  const maxGenKarte = (karteData && karteData.max_gen) || 1;
  const defs = ensureKarteDefs();
  // Groesste zuerst zeichnen, kleinste zuletzt (01.08.2026): SVG-Malreihenfolge
  // entspricht der Hinzufuege-Reihenfolge -- so liegen kleine Punkte oben und
  // werden nicht von grossen verdeckt.
  const placeIds = Object.keys(groups).sort((a, b) => groups[b].persons.length - groups[a].persons.length);
  karteMarkerOrder = placeIds;
  for (const placeId of placeIds) {
    const g = groups[placeId];
    bounds.push([g.lat, g.lng]);
    const n = g.persons.length;
    const gens = g.persons.map(p => p.gen);
    const gMin = Math.min(...gens), gMax = Math.max(...gens);
    const gradId = addPlaceGradient(defs, placeId, gMin, gMax, maxGenKarte);
    const radius = 5 + Math.sqrt(n) * 4;
    // Aussenkontur (01.08.2026): bewusst NICHT genColor(gMax,...), das war bei
    // Orten mit nur jungen Generationen (heller Farbanteil der Skala) selbst
    // zu hell und ging auf hellem Kartenuntergrund unter. Fester dunkler
    // Sepia-Ton statt datenabhaengiger Farbe, damit die Kontur immer erkennbar
    // bleibt -- Faellung bleibt die eigentliche Generations-Information.
    const col = KARTE_STROKE;
    const marker = L.circleMarker([g.lat, g.lng], {
      renderer: karteRenderer, radius,
      color: col, weight: 1.5,
      fillOpacity: .8, fillColor: `url(#${gradId})`
    }).addTo(karteLayer);
    marker.bindTooltip(`${g.name || 'Unbekannter Ort'} (${n})`, { direction: 'top' });
    marker.on('click', e => { L.DomEvent.stopPropagation(e); openAhnenkreis(placeId, g); });
    karteMarkersByPlace[placeId] = marker;
    karteMarkerColors[placeId] = col;
  }
  if (fit && bounds.length) karteMap.fitBounds(bounds, { padding: [30, 30], maxZoom: 11 });
  updateKarteHighlight();
}

// Einheitliches Karten-Highlighting (05.11.2026): Orte der Hover-Person
// (highlightPid) und der Personenmenge (highlightSet) werden orange gefuellt und
// nach vorn geholt. Nur bei einer Personenmenge treten die uebrigen Orte zurueck
// (beim Hover einer Einzelperson nicht, sonst flackert die Karte). Bei offenem
// Ahnenkreis bleibt dessen Abblendung bestehen; der Kreis-Ort selbst ist unsichtbar.
//
// Stufe 1b – Geisterpunkte: hervorgehobene Personen, die keine Ahnen des
// Probanden sind (karteData.others), erscheinen nur waehrend des Highlightings
// als orange gestrichelte Kontur. Liegt ihr Ort an einem Ahnen-Punkt, bekommt
// dieser Punkt die gestrichelte Kontur; sonst entsteht ein temporaerer Punkt.
// Personen ohne Koordinaten erscheinen nicht.
function updateKarteHighlight() {
  if (!karteMap || !karteData) return;
  const pfx = mapBasis === 'birth' ? 'b' : 'd';
  const isTarget = id => highlightSet.has(id) || (highlightPid != null && id === highlightPid);
  const hl = new Set();
  let setActive = false;
  for (const p of karteData.data) {
    if (!isTarget(p.id)) continue;
    const pl = p[pfx + '_pid'];
    if (pl == null || !karteMarkersByPlace[pl]) continue;
    if (highlightSet.has(p.id)) setActive = true;
    hl.add(String(pl));
  }
  const ghosts = {};   // place_id -> { lat, lng, name, persons }
  for (const p of (karteData.others || [])) {
    if (!isTarget(p.id)) continue;
    const pl = p[pfx + '_pid'], lat = p[pfx + '_lat'], lng = p[pfx + '_lng'];
    if (pl == null || lat == null || lng == null) continue;
    if (highlightSet.has(p.id)) setActive = true;
    const key = String(pl);
    (ghosts[key] = ghosts[key] || { lat, lng, name: p[pfx + '_name'], persons: [] }).persons.push(p);
  }
  const kreis = ahnenkreisPlaceId != null ? String(ahnenkreisPlaceId) : null;
  const dimOthers = kreis != null || setActive;
  // Zeichenreihenfolge wiederherstellen, falls zuvor Punkte nach vorn geholt wurden
  if (karteRaised) {
    karteMarkerOrder.forEach(pl => karteMarkersByPlace[pl] && karteMarkersByPlace[pl].bringToFront());
    karteRaised = false;
  }
  const front = [];
  for (const [pl, m] of Object.entries(karteMarkersByPlace)) {
    if (pl === kreis) { m.setStyle({ opacity: 0, fillOpacity: 0, dashArray: null }); continue; }
    if (hl.has(pl)) {
      m.setStyle({ color: HL_STROKE, weight: 3, dashArray: null, opacity: 1, fillColor: HL_FILL, fillOpacity: .95 });
      front.push(pl);
    } else if (ghosts[pl]) {
      m.setStyle({ color: HL_STROKE, weight: 2.5, dashArray: '4 3', opacity: 1,
                   fillColor: `url(#karte-grad-${pl})`, fillOpacity: dimOthers ? .3 : .8 });
      front.push(pl);
    } else {
      m.setStyle({
        color: karteMarkerColors[pl], weight: 1.5, dashArray: null, fillColor: `url(#karte-grad-${pl})`,
        opacity: dimOthers ? .15 : 1, fillOpacity: dimOthers ? .08 : .8
      });
    }
  }
  if (front.length) {
    const fs = new Set(front);
    karteMarkerOrder.forEach(pl => fs.has(pl) && karteMarkersByPlace[pl].bringToFront());
    karteRaised = true;
  }
  if (karteGhostLayer) {
    karteGhostLayer.clearLayers();
    for (const [pl, g] of Object.entries(ghosts)) {
      if (karteMarkersByPlace[pl] || pl === kreis) continue;
      const names = g.persons.map(p => `${p.vn || '?'} ${p.nn || '?'}`).join(', ');
      L.circleMarker([g.lat, g.lng], {
        renderer: karteRenderer, radius: 7, color: HL_STROKE, weight: 2.5, dashArray: '4 3',
        fillColor: HL_FILL, fillOpacity: .1
      }).bindTooltip(`${escHtml(g.name || 'Unbekannter Ort')}: ${escHtml(names)} (nicht in der Ahnenkarte)`,
                     { direction: 'top' })
        .addTo(karteGhostLayer);
    }
  }
}

// C-011: fester, immer sichtbarer Marker fuer die Person, deren Stammdatenblatt
// gerade offen ist (activePid/lastPersonData) – unabhaengig davon, ob sie Teil
// der aktuell geladenen Ahnen-Daten ist. Klick oeffnet den Ahnenkreis, falls am
// Ort bereits Ahnen-Daten vorliegen, sonst wird nur dorthin gezoomt.
function updateActiveMarker() {
  if (activeMarker) { karteMap && karteMap.removeLayer(activeMarker); activeMarker = null; }
  if (!karteMap || !lastPersonData) return;
  let placeId, lat, lng;
  if (mapBasis === 'birth') {
    placeId = lastPersonData.birth_place_id; lat = lastPersonData.birth_lat; lng = lastPersonData.birth_lng;
  } else {
    const d = lastPersonData.death;
    placeId = d && d.place_id; lat = d && d.lat; lng = d && d.lng;
  }
  if (lat == null || lng == null) return;
  // Wenn am selben Ort gerade der Ahnenkreis offen ist, nicht zusaetzlich anzeigen.
  if (ahnenkreisPlaceId != null && String(ahnenkreisPlaceId) === String(placeId)) return;
  const svg = `<svg width="26" height="26" viewBox="0 0 26 26" xmlns="http://www.w3.org/2000/svg">`
    + `<circle cx="13" cy="13" r="10" fill="none" stroke="${accentColor()}" stroke-width="2" class="active-person-pulse"/>`
    + `<circle cx="13" cy="13" r="4" fill="${accentColor()}"/>`
    + `</svg>`;
  const icon = L.divIcon({ html: svg, className: 'active-person-icon', iconSize: [26, 26], iconAnchor: [13, 13] });
  activeMarker = L.marker([lat, lng], { icon, interactive: true, zIndexOffset: 800 }).addTo(karteMap);
  activeMarker.bindTooltip(`${lastPersonData.given_name || ''} ${lastPersonData.birth_name || ''}`.trim(), { direction: 'top' });
  activeMarker.on('click', e => {
    L.DomEvent.stopPropagation(e);
    const g = karteGroups[placeId];
    if (g) openAhnenkreis(placeId, g);
    else karteMap.setView([lat, lng], Math.max(karteMap.getZoom(), 11));
  });
}

// ── Ahnenkreis ───────────────────────────────────────────────────────────
// Farbskala: einfarbige Sepia-Helligkeitsrampe nach absoluter Generation
// (siehe ANFORDERUNGEN.md C-011). L interpoliert 88% (Gen 1) → 20% (Gen = Regler-Max).
function genColor(gen, maxGen) {
  const span = Math.max(maxGen - 1, 1);
  const t = Math.min(Math.max((gen - 1) / span, 0), 1);
  const L = 88 - t * (88 - 20);
  return `hsl(35,55%,${L.toFixed(0)}%)`;
}

function closeAhnenkreis() {
  if (ahnenkreisMarker) { karteMap.removeLayer(ahnenkreisMarker); ahnenkreisMarker = null; }
  ahnenkreisPlaceId = null;
  updateKarteHighlight();   // stellt Normalzustand bzw. aktives Mengen-Highlighting wieder her
  updateActiveMarker();
}

function openAhnenkreis(placeId, group) {
  if (ahnenkreisPlaceId === placeId) { closeAhnenkreis(); return; }
  closeAhnenkreis();
  ahnenkreisPlaceId = placeId;
  const maxGen = (karteData && karteData.max_gen) || 1;

  // andere Orte treten transparent zurueck, Kreis-Ort selbst wird ausgeblendet
  // (hervorgehobene Orte bleiben orange sichtbar) – siehe updateKarteHighlight()
  updateKarteHighlight();

  const { svg, size } = buildAhnenkreisSvg(group.persons, maxGen, group.name);
  const icon = L.divIcon({ html: svg, className: 'ahnenkreis-icon', iconSize: [size, size], iconAnchor: [size / 2, size / 2] });
  ahnenkreisMarker = L.marker([group.lat, group.lng], { icon, interactive: true, zIndexOffset: 1000 }).addTo(karteMap);
  ahnenkreisMarker.on('click', e => L.DomEvent.stopPropagation(e));
  applyHighlightClasses();   // Mengen-/Hover-Personen im neuen Kreis markieren
  updateActiveMarker();
}

// Baut das Ahnenkreis-SVG: Ring je Generation (kompakter Radius ab juengster
// belegter Generation, echte Luecken bleiben sichtbar), Segmente je Person
// innerhalb eines Rings gleich breit, aber nach Kekule-Bitmuster sortiert/
// gruppiert (Vaterlinie = gerade Kekule-Nr. zuerst, Mutterlinie danach) –
// siehe ANFORDERUNGEN.md C-011 fuer die Begruendung dieses Kompromisses.
function buildAhnenkreisSvg(persons, maxGen, placeName) {
  const byGen = {};
  persons.forEach(p => { (byGen[p.gen] = byGen[p.gen] || []).push(p); });
  const gens = Object.keys(byGen).map(Number).sort((a, b) => a - b);
  const base = gens[0];
  const ringW = 16, pad = 4;
  const outerR = pad + (gens[gens.length - 1] - base + 1) * ringW;
  const size = outerR * 2 + 20;
  const cx = size / 2, cy = size / 2;

  const polar = (r, aDeg) => {
    const a = (aDeg - 90) * Math.PI / 180;
    return [cx + r * Math.cos(a), cy + r * Math.sin(a)];
  };
  const wedgePath = (r0, r1, a0, a1) => {
    const [x0a, y0a] = polar(r1, a0), [x1a, y1a] = polar(r1, a1);
    const large = (a1 - a0) % 360 > 180 ? 1 : 0;
    if (r0 <= 0.01) {
      const [cx0, cy0] = [cx, cy];
      return `M ${cx0} ${cy0} L ${x0a} ${y0a} A ${r1} ${r1} 0 ${large} 1 ${x1a} ${y1a} Z`;
    }
    const [x0b, y0b] = polar(r0, a1), [x1b, y1b] = polar(r0, a0);
    return `M ${x0a} ${y0a} A ${r1} ${r1} 0 ${large} 1 ${x1a} ${y1a} L ${x0b} ${y0b} A ${r0} ${r0} 0 ${large} 0 ${x1b} ${y1b} Z`;
  };

  let paths = '';
  gens.forEach(gen => {
    const slot = gen - base;
    const r0 = slot * ringW, r1 = (slot + 1) * ringW;
    const ppl = byGen[gen].slice().sort((a, b) => {
      const pa = a.k % 2, pb = b.k % 2; // 0 = Vaterlinie zuerst, 1 = Mutterlinie
      if (pa !== pb) return pa - pb;
      return a.k - b.k;
    });
    const n = ppl.length;
    const col = genColor(gen, maxGen);
    ppl.forEach((p, i) => {
      // Kleiner Spalt (.8°) auch bei n===1: ein SVG-Kreisbogen mit identischem
      // Start-/Endpunkt (0°/360°) hat Laenge null und rendert nicht (in Safari
      // gar nicht, in Chrome nur als Artefakt) – siehe ANFORDERUNGEN.md C-011.
      const a0 = (360 / n) * i + .8, a1 = (360 / n) * (i + 1) - .8;
      const title = escHtml(`${p.vn || '?'} ${p.nn || '?'}${p.by ? ' *' + p.by : ''} · Gen ${gen}`);
      // data-id + setHighlight() statt eigener Farblogik: nutzt dieselbe
      // Hervorhebung wie im Rest der App (Stammdatenblatt-Karten <-> Fächer),
      // damit Hover in beide Richtungen synchron bleibt. Klick oeffnet die
      // Person wie im Ahnenfaecher.
      paths += `<path d="${wedgePath(r0, r1, a0, a1)}" `
             + `fill="${col}" stroke="${escHtml(getBg())}" stroke-width="1" data-id="${p.id}" `
             + `onmouseenter="setHighlight(${p.id})" onmouseleave="setHighlight(null)" `
             + `onclick="loadPerson(${p.id})"><title>${title}</title></path>`;
    });
  });
  // Fuehrungslinien fuer unbelegte (Luecken-)Ringe
  let guides = '';
  for (let g = gens[0]; g <= gens[gens.length - 1]; g++) {
    if (byGen[g]) continue;
    const slot = g - base, r = (slot + 1) * ringW;
    guides += `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="var(--border,#d8d5ce)" stroke-width="1" stroke-dasharray="2,3"/>`;
  }
  const label = escHtml(placeName || '');
  const svg = `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" xmlns="http://www.w3.org/2000/svg">`
    + guides + paths
    + `<text x="${cx}" y="${size - 4}" class="ahnenkreis-label" font-size="11">${label}</text>`
    + `</svg>`;
  return { svg, size };
}
function getBg() { return getComputedStyle(document.body).getPropertyValue('--s1').trim() || '#f0ede8'; }

function drawFaecher() {
  const cv = document.getElementById('faecher-cv');
  const wrap = document.getElementById('faecher-wrap');
  const dpr = window.devicePixelRatio || 1;
  const W = wrap.clientWidth, H = wrap.clientHeight;
  cv.style.width = W+'px'; cv.style.height = H+'px';
  cv.width = Math.round(W*dpr); cv.height = Math.round(H*dpr);
  const ctx = cv.getContext('2d');
  ctx.setTransform(dpr,0,0,dpr,0,0);
  ctx.clearRect(0,0,W,H);

  // C-011 (01.08.2026): Ahnenfaecher als voller Ahnenkreis statt Halbkreis --
  // nutzt die Canvas-Flaeche besser aus. Logik (Kekule-Bitposition = fester
  // Winkel, Vater-/Mutterlinien-Farbe, Highlighting) bleibt unveraendert,
  // nur der Winkelbereich wechselt von [pi, 2*pi] auf den vollen Kreis.
  const mg = parseInt(document.getElementById('gen-sl').value);
  const cx = W/2, cy = H/2;
  const ir = Math.min(W,H)*0.06;
  const or = Math.min(W,H)*0.49;
  const rw = (or-ir)/Math.max(mg,1);
  faecherHits = [];

  const lk = {};
  faecherData.forEach(a => lk[a.k] = a);

  for (let g=0; g<=mg; g++) {
    const r0 = g===0 ? 0 : ir+(g-1)*rw;
    const r1 = g===0 ? ir : ir+g*rw;
    const sl2 = g===0 ? 1 : Math.pow(2,g);

    for (let pos=0; pos<sl2; pos++) {
      const k = Math.pow(2,g)+pos;
      const p = lk[k] || null;
      const aS = (pos/sl2)*2*Math.PI;
      const aE = ((pos+1)/sl2)*2*Math.PI;

      const isHL = p && (p.id === highlightPid || p.id === activePid || highlightSet.has(p.id));
      const isEmpty = !p;

      ctx.beginPath();
      if (g===0) ctx.arc(cx,cy,r1,0,2*Math.PI);
      else { ctx.arc(cx,cy,r1,aS,aE); ctx.arc(cx,cy,r0,aE,aS,true); ctx.closePath(); }

      if (isHL) {
        ctx.fillStyle = HL_FILL;
        ctx.globalAlpha = 0.95;
      } else {
        ctx.fillStyle = isEmpty ? ecol() : col(k);
        ctx.globalAlpha = isEmpty ? 0.18 : 0.85;
      }
      ctx.fill();
      ctx.globalAlpha = 1;

      // Rahmen
      ctx.strokeStyle = isHL ? HL_STROKE :
        window.matchMedia('(prefers-color-scheme:dark)').matches ?
        'rgba(255,255,255,0.12)' : 'rgba(255,255,255,0.75)';
      ctx.lineWidth = isHL ? 2 : 0.7;
      ctx.stroke();

      // Label
      if (p && g>=1 && g<=5 && rw>14) {
        const rm=(r0+r1)/2, am=(aS+aE)/2, al=rm*(aE-aS);
        if (al>20) {
          ctx.save();
          ctx.translate(cx+rm*Math.cos(am), cy+rm*Math.sin(am));
          // Im vollen Kreis (anders als im frueheren Halbkreis) landet die
          // obere Haelfte sonst kopfueber -- Rotation bei Bedarf um 180° kippen,
          // damit der Text ueberall lesbar bleibt.
          let rot = am+Math.PI/2;
          if (Math.cos(rot) < 0) rot += Math.PI;
          ctx.rotate(rot);
          ctx.fillStyle='#fff';
          ctx.font=`500 ${Math.min(Math.max(rw*0.26,7),12)}px system-ui,sans-serif`;
          ctx.textAlign='center'; ctx.textBaseline='middle';
          if (al>26) ctx.fillText((p.nn||'').slice(0,11),0,0);
          ctx.restore();
        }
      }
      faecherHits.push({k,g,p,cx,cy,r0:g===0?0:r0,r1,aS,aE,ic:g===0});
    }
  }
}

// Fächer Mouse
const fCv = document.getElementById('faecher-cv');
const tt = document.getElementById('tooltip');

function faecherPos(e) {
  const r = fCv.getBoundingClientRect(), dpr=window.devicePixelRatio||1;
  return {
    x:(e.clientX-r.left)*(fCv.width/dpr)/r.width,
    y:(e.clientY-r.top)*(fCv.height/dpr)/r.height
  };
}
function faecherHit(mx,my) {
  for (let i=faecherHits.length-1;i>=0;i--) {
    const h=faecherHits[i]; if(!h.p) continue;
    const dx=mx-h.cx,dy=my-h.cy,rd=Math.sqrt(dx*dx+dy*dy);
    if(h.ic){if(rd<=h.r1)return h;continue;}
    if(rd<h.r0||rd>h.r1)continue;
    let a=Math.atan2(dy,dx); if(a<0)a+=2*Math.PI;
    const as=((h.aS%(2*Math.PI))+2*Math.PI)%(2*Math.PI);
    const ae=((h.aE%(2*Math.PI))+2*Math.PI)%(2*Math.PI);
    if(as<=ae?a>=as&&a<=ae:a>=as||a<=ae)return h;
  }
  return null;
}

fCv.addEventListener('mousemove', e => {
  const pos=faecherPos(e), h=faecherHit(pos.x,pos.y);
  if (h && h.p) {
    setHighlight(h.p.id);
    tt.innerHTML=`<strong>Kekule ${h.k}</strong> · Gen ${h.g}<br>${h.p.vn||''} <strong>${h.p.nn||''}</strong>${h.p.by?'<br>*'+h.p.by+(h.p.bp?' · '+h.p.bp:''):''}`;
    tt.style.left=(e.clientX+14)+'px';
    tt.style.top=(e.clientY-10)+'px';
    tt.style.display='block';
    fCv.style.cursor='pointer';
  } else {
    setHighlight(null);
    tt.style.display='none';
    fCv.style.cursor='default';
  }
});
fCv.addEventListener('click', e => {
  const pos=faecherPos(e), h=faecherHit(pos.x,pos.y);
  if (h && h.p && h.p.id) loadPerson(h.p.id);
});
fCv.addEventListener('mouseleave', () => { setHighlight(null); tt.style.display='none'; });

// Resize
const ro = new ResizeObserver(() => drawFaecher());
ro.observe(document.getElementById('faecher-wrap'));
window.matchMedia('(prefers-color-scheme:dark)').addEventListener('change', drawFaecher);

// Start
loadFaecher();
</script>
</body>
</html>"""

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--db',      default='genealogie.db')
    ap.add_argument('--docs',    default='./Documents')
    ap.add_argument('--port',    type=int, default=5000)
    ap.add_argument('--host',    default='127.0.0.1')
    ap.add_argument('--proband', type=int, default=1,
                     help='Proband-ID für automatische Kekule-Neuberechnung nach Strukturänderungen')
    args = ap.parse_args()
    DB = args.db; DOCS = args.docs; PROBAND_ID = args.proband
    if not Path(DB).exists():
        print(f"Fehler: {DB} nicht gefunden"); exit(1)
    print(f"\n  Genealogie v3")
    print(f"  DB:      {DB}")
    print(f"  Docs:    {DOCS}")
    print(f"  Proband: {PROBAND_ID} (für Kekule-Neuberechnung)")
    print(f"  URL:     http://{args.host}:{args.port}\n")
    app.run(host=args.host, port=args.port, debug=False)
