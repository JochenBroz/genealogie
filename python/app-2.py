#!/usr/bin/env python3
"""
app.py v2  –  Genealogie Web-Interface
Dreiteilig: Suche + Fächer (links) | Stammdatenblatt (rechts)
"""
import argparse, sqlite3, math
from pathlib import Path
from flask import Flask, Response, jsonify, request, abort, send_from_directory

app  = Flask(__name__)
DB   = "genealogie.db"
DOCS = "./Documents"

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
        SELECT p.*, pl.historical_name AS birth_place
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
        SELECT e.year,e.month,e.day,pl.historical_name AS ort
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
               dp.person_role,dp.notes
        FROM document_person dp JOIN document d ON d.id=dp.document_id
        WHERE dp.person_id=? ORDER BY d.date_year
    """, (pid,)).fetchall()

    conn.close()
    return {
        'id': pid, 'sex': p['sex'],
        'birth_year':p['birth_year'],'birth_month':p['birth_month'],'birth_day':p['birth_day'],
        'birth_place':p['birth_place'],'confidence':p['confidence'],'notes':p['notes'],
        'death': dict(death) if death else None,
        'birth_name': name_at('birth_name') or name_at('family'),
        'given_name': name_at('given'),
        'name_changes': name_changes,
        'kekule_nr': kekule['kekule_nr'] if kekule else None,
        'parents': parents, 'siblings': siblings, 'families': families,
        'documents': [dict(d) for d in docs],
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
.gen-ctrl{display:flex;align-items:center;gap:4px}
.gen-ctrl span{font-size:11px;color:var(--ts)}
.gen-ctrl input[type=range]{width:60px}
canvas{display:block;width:100%;height:100%;cursor:default}
.faecher-canvas{flex:1;min-height:0;position:relative;border:.5px solid var(--bd);border-radius:var(--r);overflow:hidden;background:var(--s1)}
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
        <label>Ahnenfächer</label>
        <div style="display:flex;gap:8px;align-items:center">
          <div class="proband-ctrl">
            <span>Proband:</span>
            <input type="number" id="proband-id" value="1" min="1" onchange="loadFaecher()">
          </div>
          <div class="gen-ctrl">
            <span id="gen-label">Gen 7</span>
            <input type="range" id="gen-sl" min="2" max="12" value="7" step="1" oninput="onGenChange()">
          </div>
        </div>
      </div>
      <div class="faecher-canvas" id="faecher-wrap">
        <canvas id="faecher-cv"></canvas>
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
let activePid = null, highlightPid = null;
let faecherData = [], faecherHits = [], faecherProband = 1;
let searchTimer;

// ══════════════════════════════════════════════════════════════════════════
// Person-Formular  –  UI-Prototyp mit Dummy-Daten (Backend folgt in Schritt 2)
// ══════════════════════════════════════════════════════════════════════════

// Platzhalter-Datenquellen für die Autocomplete-Felder.
// Werden später durch /api/places, /api/families, /api/persons ersetzt.
const DUMMY_PLACES = [
  {id:1,name:'Ottweiler'}, {id:2,name:'Neunkirchen'}, {id:3,name:'Frankenthal'},
  {id:4,name:'St. Wendel'}, {id:5,name:'Wiebelskirchen'}, {id:6,name:'Homburg'},
  {id:7,name:'Wuppertal'}, {id:8,name:'Solingen'}, {id:9,name:'Oberbexbach'},
  {id:10,name:'Neustadt/Aisch'}, {id:11,name:'Landstuhl'}, {id:12,name:'Boizenburg'},
  {id:13,name:'Stennweiler'}, {id:14,name:'Ramsen/Pfalz'}, {id:15,name:'Breitenbach'},
];
const DUMMY_PERSONS = [
  {id:1,given:'Jochen',family:'Broz',birth_year:1972},
  {id:2,given:'Klaus Ingo',family:'Hoffmann',birth_year:1942},
  {id:3,given:'Ellenruth',family:'Kuckfitz',birth_year:1943},
  {id:589,given:'Pamela',family:'Broz',birth_year:1976},
  {id:590,given:'Emma',family:'Broz',birth_year:2007},
  {id:591,given:'Mara',family:'Broz',birth_year:2009},
  {id:592,given:'Marleen',family:'Broz',birth_year:2014},
  {id:593,given:'Wolfgang',family:'Broz',birth_year:1947},
  {id:594,given:'Hildegard',family:'Broz',birth_year:1949},
];
const DUMMY_FAMILIES = [
  {id:314,label:'Jochen Broz + Pamela Broz'},
  {id:315,label:'Wolfgang Broz + Hildegard Broz'},
  {id:316,label:'Klaus Ingo Hoffmann + Ellenruth Kuckfitz'},
];

let formState = null;

function esc(s) { return String(s==null?'':s).replace(/'/g,"\\'").replace(/"/g,'&quot;'); }

// ── Formular öffnen ──────────────────────────────────────────────────────
function newPersonForm(context) {
  // context-Varianten:
  //  {familyId, familyLabel, role:'child'}           – "+" in einer Nachkommensliste
  //  {forPersonId, forPersonLabel, role:'parent-new-family'} – "+ Neue Familie"
  //  undefined                                        – globaler "+ Neue Person"-Button
  const role = context?.role;
  formState = {
    vorname:'', nachname:'', geburtsname:'', sex:'',
    bt:'', bm:'', by:'', birthPlaceId:null, birthPlaceText:'',
    dt:'', dm:'', dy:'', deathPlaceId:null, deathPlaceText:'',
    notizen:'',
    relType: role === 'child' ? 'child' : role === 'parent-new-family' ? 'partner-new-family' : 'none',
    relLocked: !!role,
    relFamilyId: context?.familyId || null,
    relFamilyLabel: context?.familyLabel || '',
    relChildId: null, relChildLabel: '',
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

// ── generisches Autocomplete für Ort / Familie / Person ─────────────────
function acRender(key, query, list, labelFn, subFn, opts) {
  const box = document.getElementById('ac-'+key);
  if (!box) return;
  if (!query) { box.classList.remove('open'); box.innerHTML=''; return; }
  const q = query.toLowerCase();
  const matches = list.filter(it => labelFn(it).toLowerCase().includes(q)).slice(0, 8);
  let html = matches.map(it => `
    <div class="autocomplete-item" onclick="acPick('${key}', ${it.id}, '${esc(labelFn(it))}')">
      ${labelFn(it)}${subFn ? `<div class="aci-sub">${subFn(it)}</div>` : ''}
    </div>`).join('');
  if (opts?.allowNew && query.trim()) {
    html += `<div class="autocomplete-item new-item" onclick="acPickNew('${key}', '${esc(query.trim())}')">
      + „${query.trim()}" ${opts.newHint||'neu anlegen'}</div>`;
  }
  box.innerHTML = html || `<div class="autocomplete-item" style="color:var(--tm);cursor:default">Keine Treffer</div>`;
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
function acInput(key, value, list, labelFn, subFn, opts) {
  acRender(key, value, list, labelFn, subFn, opts);
}

function placeChipOrInput(key, idField, textField, placeholder) {
  const id = formState[idField], text = formState[textField], isNew = formState[textField+'IsNew'];
  if (id || (text && isNew)) {
    return `<div class="chip">${text}${isNew ? ' <span style="opacity:.7">(neu)</span>' : ''}
      <button type="button" onclick="acClear('${key}')" title="Ändern">✕</button></div>`;
  }
  const isPlace = key==='birthPlace' || key==='deathPlace' || key==='marriagePlace';
  return `<div class="autocomplete-wrap">
    <input type="text" id="inp-${key}" placeholder="${placeholder}" autocomplete="off"
      oninput="acInput('${key}', this.value, ${isPlace ? 'DUMMY_PLACES' : key==='relFamily' ? 'DUMMY_FAMILIES' : 'DUMMY_PERSONS'},
        ${isPlace ? "p=>p.name" : key==='relFamily' ? "f=>f.label" : "p=>p.family+', '+p.given"},
        ${key==='relChild' ? "p=>'ID '+p.id+(p.birth_year?' · *'+p.birth_year:'')" : 'null'},
        {allowNew:${isPlace}, newHint:'als neuen Ort anlegen'})"
      onblur="setTimeout(()=>document.getElementById('ac-${key}')?.classList.remove('open'),150)">
    <div class="autocomplete-list" id="ac-${key}"></div>
  </div>`;
}

// ── Formular rendern ─────────────────────────────────────────────────────
function renderPersonForm() {
  const s = formState;
  return `
  <div class="form-card">
    <div class="dummy-banner">🚧 UI-Prototyp – Speichern schreibt noch nichts in die Datenbank (folgt in Schritt 2).</div>
    <div class="form-title">+ Neue Person <span class="tag">Entwurf</span></div>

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

    <div class="form-field full"><label>Familienzuordnung</label>
      ${renderRelSection()}
    </div>

    <div class="form-actions">
      <button class="btn" onclick="cancelPersonForm()">Abbrechen</button>
      <button class="btn btn-primary" onclick="savePersonDummy()">Speichern</button>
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

// ── "Speichern" (Dummy) ───────────────────────────────────────────────────
function savePersonDummy() {
  const s = formState;
  if (!s.vorname.trim() && !s.nachname.trim()) {
    showToast('Bitte mindestens Vor- oder Nachname eingeben.');
    return;
  }
  // Baut bewusst dasselbe JSON-Format wie person_add.py, damit das später
  // 1:1 an einen POST /api/person-Endpunkt gehen kann.
  const payload = {
    action: 'add',
    vorname: s.vorname || undefined,
    nachname: s.nachname || undefined,
    geburtsname: s.geburtsname || undefined,
    sex: s.sex || undefined,
    geburt: (s.by || s.birthPlaceText) ? {
      datum: [s.by, s.bm, s.bt].some(Boolean) ? [s.by,s.bm,s.bt].filter(Boolean).join('-') : undefined,
      ort: s.birthPlaceText || undefined,
      ort_neu: !!s.birthPlaceTextIsNew,
    } : undefined,
    tod: (s.dy || s.deathPlaceText) ? {
      datum: [s.dy, s.dm, s.dt].some(Boolean) ? [s.dy,s.dm,s.dt].filter(Boolean).join('-') : undefined,
      ort: s.deathPlaceText || undefined,
      ort_neu: !!s.deathPlaceTextIsNew,
    } : undefined,
    notizen: s.notizen || undefined,
    beziehungen: [],
  };
  if (s.relType === 'child' && s.relFamilyId) {
    payload.beziehungen.push({typ:'kind_von_family', family_id: s.relFamilyId});
  } else if (s.relType === 'parent' && s.relChildId) {
    payload.beziehungen.push({typ:'elternteil_von', child_id: s.relChildId});
  } else if (s.relType === 'partner-new-family' && s.forPersonId) {
    payload.beziehungen.push({
      typ: 'partner_neue_familie',
      for_person_id: s.forPersonId,
      union_type: s.unionType,
      heirat: (s.my || s.marriagePlaceText) ? {
        datum: [s.my,s.mm,s.mt].filter(Boolean).join('-') || undefined,
        ort: s.marriagePlaceText || undefined,
        ort_neu: !!s.marriagePlaceTextIsNew,
      } : undefined,
    });
  }
  showToast('Formular gültig ✓ (Dummy – noch nicht gespeichert)\n\n' + JSON.stringify(payload, null, 2));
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
  document.querySelectorAll('[data-id]').forEach(el => {
    el.classList.toggle('highlighted', parseInt(el.dataset.id) === pid);
  });
  drawFaecher();
}

// ── Person laden ───────────────────────────────────────────────────────────
async function loadPerson(pid) {
  activePid = pid;
  document.querySelectorAll('.result-item').forEach(el =>
    el.classList.toggle('active', parseInt(el.dataset.id) === pid));
  const res = await fetch(`/api/person/${pid}`);
  if (!res.ok) { document.getElementById('right').innerHTML = `<div class="welcome"><p>Person ${pid} nicht gefunden.</p></div>`; return; }
  const d = await res.json();
  document.getElementById('right').innerHTML = renderStamm(d);
  document.getElementById('hinfo').textContent =
    `${d.birth_name||'?'}, ${d.given_name||'?'} · ID ${pid}`;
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

  // ── Eltern nebeneinander ──
  if (d.parents && (d.parents.parent_1 || d.parents.parent_2)) {
    html += `<div class="stamp-section"><div class="sec-label">Kind von</div><div class="grid2">`;
    [['Elternteil 1', d.parents.parent_1], ['Elternteil 2', d.parents.parent_2]].forEach(([lbl,p]) => {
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
        html += `<div class="card" style="opacity:.4"><div style="font-size:11px;color:var(--tm)">${lbl}</div><div style="font-size:12px;color:var(--ts)">Unbekannt</div></div>`;
      }
    });
    html += `</div></div>`;
  }

  // ── Hauptperson ──
  html += `<div class="stamp-section">
    <div class="card" style="border:2px solid var(--ac)" data-id="${d.id}">
      <div class="person-header">
        <div class="avatar av-p" style="width:52px;height:52px;font-size:16px">${ini(gn,bn)}</div>
        <div>
          <div class="person-name">${bn}, ${gn}</div>
          <div class="person-sub">ID ${d.id}${d.kekule_nr?' · Kekule '+d.kekule_nr:''} · ${sexLabel}</div>
        </div>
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
    d.documents.forEach(doc => {
      html += `<div class="doc-card">
        <div style="display:flex;align-items:flex-start;gap:8px">
          <div style="flex:1">
            <div class="doc-title">${doc.title}</div>
            <div class="doc-meta">${typeLabel[doc.doc_type]||doc.doc_type}${doc.date_year?' · '+doc.date_year:''}${doc.source?' · <em>'+doc.source+'</em>':''}</div>
            ${doc.notes?`<div class="doc-meta" style="font-style:italic;margin-top:2px">${doc.notes}</div>`:''}
          </div>
          ${doc.file_path?`<a class="doc-link" href="/docs/${doc.file_path}" target="_blank" title="Dokument öffnen">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="flex-shrink:0"><path d="M18 13v6a2 2 0 01-2 2H5a2 2 0 01-2-2V8a2 2 0 012-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>
            öffnen</a>`:''}
        </div>
      </div>`;
    });
    html += `</div>`;
  }

  return html;
}
function tr(l,v) { return `<tr><td>${l}</td><td>${v}</td></tr>`; }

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
}

function onGenChange() {
  const v = document.getElementById('gen-sl').value;
  document.getElementById('gen-label').textContent = `Gen ${v}`;
  loadFaecher();
}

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

  const mg = parseInt(document.getElementById('gen-sl').value);
  const cx = W/2, cy = H-4;
  const ir = Math.min(W,H)*0.06;
  const or = Math.min(W*0.49, H*0.97);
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
      const aS = Math.PI+(pos/sl2)*Math.PI;
      const aE = Math.PI+((pos+1)/sl2)*Math.PI;

      const isHL = p && (p.id === highlightPid || p.id === activePid);
      const isEmpty = !p;

      ctx.beginPath();
      if (g===0) ctx.arc(cx,cy,r1,0,2*Math.PI);
      else { ctx.arc(cx,cy,r1,aS,aE); ctx.arc(cx,cy,r0,aE,aS,true); ctx.closePath(); }

      if (isHL) {
        ctx.fillStyle = '#FFB800';
        ctx.globalAlpha = 0.95;
      } else {
        ctx.fillStyle = isEmpty ? ecol() : col(k);
        ctx.globalAlpha = isEmpty ? 0.18 : 0.85;
      }
      ctx.fill();
      ctx.globalAlpha = 1;

      // Rahmen
      ctx.strokeStyle = isHL ? '#FF8800' :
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
          ctx.rotate(am+Math.PI/2);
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
    ap.add_argument('--db',   default='genealogie.db')
    ap.add_argument('--docs', default='./Documents')
    ap.add_argument('--port', type=int, default=5000)
    ap.add_argument('--host', default='127.0.0.1')
    args = ap.parse_args()
    DB = args.db; DOCS = args.docs
    if not Path(DB).exists():
        print(f"Fehler: {DB} nicht gefunden"); exit(1)
    print(f"\n  Genealogie v2")
    print(f"  DB:   {DB}")
    print(f"  Docs: {DOCS}")
    print(f"  URL:  http://{args.host}:{args.port}\n")
    app.run(host=args.host, port=args.port, debug=False)
