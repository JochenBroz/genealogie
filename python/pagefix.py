"""pagefix.py – Aufbereitung abfotografierter Seiten (Ahnenforschung Großvater).

Schritte: Drehen -> Finger (Hautton) erkennen -> Inhalts-Box -> Seitenkanten (Hough)
-> perspektivisch entzerren -> Beleuchtung/Weißabgleich über Papier-Fit -> Tonwerte
-> Fingerreste im Rand mit Papierfarbe füllen (nur außerhalb des Inhalts).
Die Originale werden nie verändert.

Aufruf:
    python3 pagefix.py QUELLORDNER ZIELORDNER [--pages 14 24 ...] [--debug]
Ergebnis: ZIELORDNER/Seite_NNN.jpg und ZIELORDNER/bericht.csv (Seiten mit review=1 prüfen).
"""
import cv2, numpy as np, os, re, sys, csv, argparse, time

DW = 1200  # Arbeitsauflösung für die Erkennung


def to_lab_f(img):
    return cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)


def paper_wb(sm):
    """Grobe Weißabgleich-Faktoren aus den hellsten Pixeln im Bildzentrum."""
    h, w = sm.shape[:2]
    c = sm[h // 5:4 * h // 5, w // 5:4 * w // 5].reshape(-1, 3).astype(np.float32)
    L = c.mean(1)
    p = c[L > np.percentile(L, 70)]
    ref = p.mean(0)
    return ref.max() / ref


def skin_mask(sm_wb):
    lab = to_lab_f(sm_wb)
    L, a, b = lab[..., 0], lab[..., 1] - 128, lab[..., 2] - 128
    paper_a = np.median(a)
    m = ((a - paper_a) > 9) & (L > 40) & (L < 235)
    m = m.astype(np.uint8) * 255
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    # nur große Blobs, die den Bildrand berühren (Finger kommt immer von außen)
    k, lab_, st, _ = cv2.connectedComponentsWithStats(m)
    out = np.zeros_like(m)
    h, w = m.shape
    for i in range(1, k):
        x, y, bw, bh, area = st[i]
        touches = x <= 2 or y <= 2 or x + bw >= w - 2 or y + bh >= h - 2
        compact = area > 0.35 * bw * bh and max(bw, bh) < 4 * min(bw, bh)
        if touches and compact and area > 0.002 * h * w:
            out[lab_ == i] = 255
    return cv2.dilate(out, np.ones((9, 9), np.uint8))


def content_box(sm_wb, skin):
    L = cv2.cvtColor(sm_wb, cv2.COLOR_BGR2GRAY)
    bg = cv2.medianBlur(L, 51)
    ink = ((bg.astype(np.int16) - L) > 35).astype(np.uint8)
    ink[skin > 0] = 0
    h, w = L.shape
    mg = int(0.004 * min(h, w)) + 1
    ink[:mg] = 0; ink[-mg:] = 0; ink[:, :mg] = 0; ink[:, -mg:] = 0
    ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    # lange, dünne Strukturen sind Seitenkanten/Schatten, keine Schrift -> raus
    k, lab_, st, _ = cv2.connectedComponentsWithStats(ink)
    for i in range(1, k):
        x, y, bw, bh, area = st[i]
        if max(bw, bh) > 0.12 * min(h, w) and min(bw, bh) < 0.03 * min(h, w) and max(bw, bh) / max(1, min(bw, bh)) > 12:
            ink[lab_ == i] = 0
    # Tinte zu Blöcken zusammenfassen; kleine/dünne Blöcke am Bildrand (Schatten,
    # Nachbarseiten, Korb) verwerfen
    blocks = cv2.dilate(ink, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (25, 25)))
    k, lab_, st, _ = cv2.connectedComponentsWithStats(blocks)
    b = int(0.02 * min(h, w))
    for i in range(1, k):
        x, y, bw, bh, area = st[i]
        touches = x <= b or y <= b or x + bw >= w - b or y + bh >= h - b
        if area < 0.0015 * h * w:          # Staub, Lochung, Einzelpunkte
            ink[lab_ == i] = 0; continue
        b4 = int(0.04 * min(h, w))
        near = x <= b4 or y <= b4 or x + bw >= w - b4 or y + bh >= h - b4
        if near and area < 0.004 * h * w:  # Eckwellen/Schatten am Seitenrand
            ink[lab_ == i] = 0; continue
        if touches and (area < 0.03 * h * w or min(bw, bh) < 0.06 * min(h, w)
                        or max(bw, bh) > 6 * min(bw, bh)):
            ink[lab_ == i] = 0
    ys, xs = np.nonzero(ink)
    x0, x1 = np.percentile(xs, [0.05, 99.95]); y0, y1 = np.percentile(ys, [0.05, 99.95])
    return np.array([x0, y0, x1, y1]), ink


def line_x_at(l, y):
    x1, y1, x2, y2 = l
    return x1 + (x2 - x1) * (y - y1) / (y2 - y1 + 1e-9)


def line_y_at(l, x):
    x1, y1, x2, y2 = l
    return y1 + (y2 - y1) * (x - x1) / (x2 - x1 + 1e-9)


def find_edges(sm_wb, box, skin, ink):
    h, w = sm_wb.shape[:2]
    L = cv2.cvtColor(sm_wb, cv2.COLOR_BGR2GRAY)
    e = cv2.Canny(cv2.GaussianBlur(L, (0, 0), 1.5), 10, 30)
    e[skin > 0] = 0
    ls = cv2.HoughLinesP(e, 1, np.pi / 720, 60, minLineLength=int(0.15 * min(h, w)), maxLineGap=20)
    ls = [] if ls is None else ls.reshape(-1, 4).astype(np.float32)  # cv2 4.x: (N,1,4), 5.x: (N,4)
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    pad = 6
    cand = {"top": [], "bottom": [], "left": [], "right": []}
    inkd = cv2.dilate(ink, np.ones((5, 5), np.uint8))
    def crosses_ink(l):
        m = np.zeros_like(inkd); cv2.line(m, (int(l[0]), int(l[1])), (int(l[2]), int(l[3])), 1, 1)
        # Linie auf ganze Bildbreite/-höhe verlängern, dann Tinte darauf zählen
        return np.count_nonzero(m & inkd) > 3
    def extend(l):
        if abs(l[2] - l[0]) >= abs(l[3] - l[1]):
            return np.float32([0, line_y_at(l, 0), w - 1, line_y_at(l, w - 1)])
        return np.float32([line_x_at(l, 0), 0, line_x_at(l, h - 1), h - 1])
    for l in ls:
        if crosses_ink(extend(l)):
            continue
        dx, dy = l[2] - l[0], l[3] - l[1]
        ang = np.degrees(np.arctan2(dy, dx)) % 180
        if min(ang, 180 - ang) < 8:          # horizontal
            yc = line_y_at(l, cx)
            if yc < y0 - pad: cand["top"].append((yc, l))
            elif yc > y1 + pad: cand["bottom"].append((yc, l))
        elif abs(ang - 90) < 8:              # vertikal
            xc = line_x_at(l, cy)
            if xc < x0 - pad: cand["left"].append((xc, l))
            elif xc > x1 + pad: cand["right"].append((xc, l))
    # Innerste Kante gewinnt: darunterliegende Seiten stehen außen über
    edges = {}
    edges["top"] = max(cand["top"], key=lambda t: t[0])[1] if cand["top"] else np.float32([0, 0, w, 0])
    edges["bottom"] = min(cand["bottom"], key=lambda t: t[0])[1] if cand["bottom"] else np.float32([0, h - 1, w, h - 1])
    edges["left"] = max(cand["left"], key=lambda t: t[0])[1] if cand["left"] else np.float32([0, 0, 0, h])
    edges["right"] = min(cand["right"], key=lambda t: t[0])[1] if cand["right"] else np.float32([w - 1, 0, w - 1, h])
    found = {k: bool(v) for k, v in cand.items()}
    return edges, found


def intersect(l1, l2):
    x1, y1, x2, y2 = l1; x3, y3, x4, y4 = l2
    d = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    px = ((x1 * y2 - y1 * x2) * (x3 - x4) - (x1 - x2) * (x3 * y4 - y3 * x4)) / d
    py = ((x1 * y2 - y1 * x2) * (y3 - y4) - (y1 - y2) * (x3 * y4 - y3 * x4)) / d
    return np.float32([px, py])


def flatten_illumination(img, content_mask):
    """Papier-Hintergrund pro Kanal mit 2D-Polynom (Grad 3) fitten und herausdividieren.
    Erledigt Weißabgleich und Vignette in einem Schritt, ohne Fotos auszuwaschen."""
    h, w = img.shape[:2]
    s = 400 / max(h, w)
    sm = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA).astype(np.float32)
    cm = cv2.resize(content_mask, (sm.shape[1], sm.shape[0]), interpolation=cv2.INTER_NEAREST)
    gray = sm.mean(2)
    loc = cv2.dilate(gray, np.ones((15, 15)))                      # lokales Papierweiß
    paper = (gray > 0.85 * loc) & (cm == 0)
    yy, xx = np.nonzero(paper)
    X = xx / sm.shape[1] - 0.5; Y = yy / sm.shape[0] - 0.5
    terms = lambda X, Y: np.stack([np.ones_like(X), X, Y, X * X, X * Y, Y * Y, X ** 3, X * X * Y, X * Y * Y, Y ** 3], 1)
    A = terms(X, Y)
    gy, gx = np.mgrid[0:h:8, 0:w:8]
    G = terms((gx / w - 0.5).ravel(), (gy / h - 0.5).ravel())
    out = np.empty_like(img, dtype=np.float32)
    for c in range(3):
        v = sm[..., c][paper]
        coef = None
        for _ in range(3):  # robust: Ausreißer (Schatten, Tinte) verwerfen
            coef, *_ = np.linalg.lstsq(A, v, rcond=None)
            r = v - A @ coef
            keep = np.abs(r) < 2.5 * r.std()
            A_, v_ = A[keep], v[keep]
            coef, *_ = np.linalg.lstsq(A_, v_, rcond=None)
        field = (G @ coef).reshape(gy.shape).astype(np.float32)
        field = cv2.resize(field, (w, h), interpolation=cv2.INTER_CUBIC)
        out[..., c] = img[..., c].astype(np.float32) / np.maximum(field, 1)
    return out  # Papier ~ 1.0


def tone(img_f, paper_target=0.96):
    """Tonwerte: Papier -> paper_target, Schwarzpunkt aus dunkelsten 0.2 %, leichte Gamma."""
    g = img_f.mean(2)
    black = np.percentile(g, 0.2)
    x = (img_f - black) / (1.0 - black)
    x = np.clip(x, 0, 1.05) ** 1.15 * paper_target
    return np.clip(x * 255, 0, 255).astype(np.uint8)


def calm_paper(img):
    """Farbrauschen glätten (nur Chroma, Helligkeit bleibt scharf) und Papier
    entsättigen, damit keine gelb/blauen Flecken entstehen. Fotos und Tinte behalten Farbe."""
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)
    L, a, b = lab[..., 0], lab[..., 1] - 128, lab[..., 2] - 128
    a = cv2.GaussianBlur(a, (0, 0), 4); b = cv2.GaussianBlur(b, (0, 0), 4)
    w = np.clip((L - 190) / 35, 0, 1)            # je heller (= Papier), desto neutraler
    w = cv2.GaussianBlur(w, (0, 0), 3)
    k = 1 - 0.85 * w
    lab[..., 1] = a * k + 128; lab[..., 2] = b * k + 128
    return cv2.cvtColor(np.clip(lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)


def process(src_file, out_dir, n, dbg_dir=None):
    im = cv2.imread(src_file)
    if im is None:
        raise IOError(f"Bild nicht lesbar: {src_file}")
    im = cv2.rotate(im, cv2.ROTATE_90_CLOCKWISE)
    H, W = im.shape[:2]
    s = DW / max(H, W)
    sm = cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    wb = paper_wb(sm)
    sm_wb = np.clip(sm * wb, 0, 255).astype(np.uint8)

    skin = skin_mask(sm_wb)
    box, ink = content_box(sm_wb, skin)
    edges, found = find_edges(sm_wb, box, skin, ink)
    # Sicherheitsnetz: keine Kante darf Inhalt abschneiden -> ggf. nach außen schieben
    ys, xs = np.nonzero(ink)
    pad = 4
    for side in ("left", "right", "top", "bottom"):
        l = edges[side].copy()
        if side in ("left", "right"):
            d = xs - line_x_at(l, ys)
            shift = (d.max() + pad) if side == "right" else (d.min() - pad)
            if (side == "right" and shift > 0) or (side == "left" and shift < 0):
                l[[0, 2]] += shift
        else:
            d = ys - line_y_at(l, xs)
            shift = (d.max() + pad) if side == "bottom" else (d.min() - pad)
            if (side == "bottom" and shift > 0) or (side == "top" and shift < 0):
                l[[1, 3]] += shift
        edges[side] = l
    q = np.float32([intersect(edges["top"], edges["left"]), intersect(edges["top"], edges["right"]),
                    intersect(edges["bottom"], edges["right"]), intersect(edges["bottom"], edges["left"])])
    q[:, 0] = np.clip(q[:, 0], 0, sm.shape[1] - 1); q[:, 1] = np.clip(q[:, 1], 0, sm.shape[0] - 1)
    Q = q / s
    ow = int(round((np.linalg.norm(Q[1] - Q[0]) + np.linalg.norm(Q[2] - Q[3])) / 2))
    oh = int(round((np.linalg.norm(Q[3] - Q[0]) + np.linalg.norm(Q[2] - Q[1])) / 2))
    M = cv2.getPerspectiveTransform(Q, np.float32([[0, 0], [ow, 0], [ow, oh], [0, oh]]))
    page = cv2.warpPerspective(im, M, (ow, oh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)

    # Masken ins entzerrte Seitenkoordinatensystem übertragen
    Ms = M @ np.diag([1 / s, 1 / s, 1])
    skin_p = cv2.warpPerspective(skin, Ms, (ow, oh), flags=cv2.INTER_NEAREST)
    ink_p = cv2.warpPerspective(ink * 255, Ms, (ow, oh), flags=cv2.INTER_NEAREST)
    content = cv2.dilate(ink_p, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (61, 61)))

    flat = flatten_illumination(page, cv2.bitwise_or(content, skin_p))
    out = tone(flat)
    out = calm_paper(out)

    # Fingerreste: nur füllen, wo kein Inhalt ist; sonst Seite markieren
    skin_p = cv2.dilate(skin_p, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (91, 91)))
    overlap = int(np.count_nonzero((skin_p > 0) & (ink_p > 0)))
    fill = (skin_p > 0) & (content == 0)
    if fill.any():
        ring = (cv2.dilate(fill.astype(np.uint8), np.ones((81, 81), np.uint8)) > 0) & ~fill & (content == 0)
        ring_px = out[ring].reshape(-1, 3).astype(np.float32)
        paper_col = np.median(ring_px, 0)
        grain_sd = float(np.median(np.abs(ring_px.mean(1) - np.median(ring_px.mean(1))))) * 1.4826
        g = np.random.default_rng(n).normal(0, 1, out.shape[:2]).astype(np.float32)
        g = cv2.GaussianBlur(g, (0, 0), 1.2); g *= min(grain_sd * 0.5, 2.0) / (g.std() + 1e-6)
        filled = np.clip(paper_col[None, None] + g[..., None], 0, 255)
        soft = np.clip(cv2.GaussianBlur(fill.astype(np.float32), (0, 0), 10) * 2, 0, 1)[..., None]
        soft[content > 0] = 0
        out = (out * (1 - soft) + filled * soft).astype(np.uint8)

    # Seitenkante: schmalen Rand abschneiden (Schatten der Kante / Nachbarseite),
    # aber nie in den Inhalt hinein
    t = int(0.006 * max(ow, oh))
    ys, xs = np.nonzero(ink_p)
    pad = 10
    tl = max(0, min(t, xs.min() - pad)); tr = max(0, min(t, ow - 1 - xs.max() - pad))
    tt = max(0, min(t, ys.min() - pad)); tb = max(0, min(t, oh - 1 - ys.max() - pad))
    out = out[tt:oh - tb, tl:ow - tr]

    cv2.imwrite(os.path.join(out_dir, f"Seite_{n:03d}.jpg"), out, [cv2.IMWRITE_JPEG_QUALITY, 92])
    missing = [k for k, v in found.items() if not v]
    reasons = []
    if overlap > 0: reasons.append("Finger über Inhalt")
    if len(missing) >= 2: reasons.append("Kanten unsicher: " + "/".join(missing))
    info = dict(seite=n, breite=out.shape[1], hoehe=out.shape[0],
                kanten_fehlen=" ".join(missing), finger_px=int(fill.sum()),
                finger_ueber_inhalt_px=overlap, review=int(bool(reasons)), grund="; ".join(reasons))
    if dbg_dir:
        os.makedirs(dbg_dir, exist_ok=True)
        vis = sm.copy()
        vis[skin > 0] = (0.5 * vis[skin > 0] + [0, 0, 127]).astype(np.uint8)
        x0, y0, x1, y1 = box.astype(int)
        cv2.rectangle(vis, (x0, y0), (x1, y1), (255, 0, 0), 2)
        cv2.polylines(vis, [np.int32(q)], True, (0, 255, 0), 3)
        cv2.imwrite(os.path.join(dbg_dir, f"det_{n:03d}.jpg"), vis)
    return info


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src"); ap.add_argument("out")
    ap.add_argument("--pages", type=int, nargs="*", help="nur diese Seitennummern")
    ap.add_argument("--debug", action="store_true", help="Erkennungsbilder nach OUT/_debug schreiben")
    ap.add_argument("--skip-existing", action="store_true", help="bereits erzeugte Seiten überspringen")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    files = {}
    for f in os.listdir(a.src):
        m = re.search(r"(\d+)\.jpe?g$", f, re.I)
        if m: files[int(m.group(1))] = os.path.join(a.src, f)
    pages = sorted(a.pages or files)
    report = os.path.join(a.out, "bericht.csv")
    rows = {}
    if os.path.exists(report):
        with open(report, newline="", encoding="utf-8") as fh:
            rows = {int(r["seite"]): r for r in csv.DictReader(fh)}
    fields = ["seite", "breite", "hoehe", "kanten_fehlen", "finger_px", "finger_ueber_inhalt_px", "review", "grund"]
    t0 = time.time()
    for i, n in enumerate(pages, 1):
        if n not in files:
            print(f"Seite {n}: keine Datei", flush=True); continue
        if a.skip_existing and os.path.exists(os.path.join(a.out, f"Seite_{n:03d}.jpg")) and n in rows:
            continue
        try:
            info = process(files[n], a.out, n, os.path.join(a.out, "_debug") if a.debug else None)
        except Exception as e:
            info = dict(seite=n, review=1, grund=f"Fehler: {e}")
        rows[n] = info
        with open(report, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=fields); w.writeheader()
            for k in sorted(rows): w.writerow({f: rows[k].get(f, "") for f in fields})
        print(f"[{i}/{len(pages)}] Seite {n} {'PRÜFEN: ' + info['grund'] if int(info['review']) else 'ok'}"
              f"  ({time.time() - t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
