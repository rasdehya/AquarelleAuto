"""Étape 2 — Découpe.

Deux modes (réglable dans Paramètres > Découpe) :
- ``fixed`` : positions fixes de la configuration (comportement historique) ;
- ``contours`` : détection des cartons par leurs bords — les cartons n'ont pas
  toujours la même taille. Principe validé sur la page réelle EPSON V37 :
  les bords horizontaux des cartons sont des lignes longues et droites qui
  dominent très nettement la projection du gradient (couverture 65-83 %
  contre ≤14 % pour les motifs) ; l'étendue du segment de la ligne du bas
  donne la largeur du carton. Si la détection échoue, repli sur les
  coordonnées fixes (ou erreur, selon ``decoupe.fallback``).

Le seuillage fond/papier, lui, échoue sur ces pages (papier blanc sur fond
de scanner quasi blanc) : il n'est pas utilisé ici.
"""
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageStat

from ..config_store import format_name
from ..imaging import save, scaled_copy


def _row_sums(grad_img):
    """Sommes par ligne d'une image de gradient (via resize BOX sur 1 colonne)."""
    w, h = grad_img.size
    return [v * w for v in grad_img.resize((1, h), Image.BOX).getdata()]


def _col_sums(grad_img):
    w, h = grad_img.size
    return [v * h for v in grad_img.resize((w, 1), Image.BOX).getdata()]


def _peaks(values, nms_dist=12, limit=60):
    """Indices des pics par force décroissante, distance minimale entre pics."""
    order = sorted(range(len(values)), key=lambda i: values[i], reverse=True)
    chosen = []
    for i in order:
        if all(abs(i - j) > nms_dist for j in chosen):
            chosen.append(i)
        if len(chosen) >= limit:
            break
    return sorted(chosen)


def _coverage(pixels, thr):
    n = len(pixels)
    return (sum(1 for v in pixels if v > thr) / n) if n else 0.0


def _segment(pixels, thr, gap):
    """Étendue du segment dominant d'une ligne de bord.

    Les pixels > thr sont regroupés en clusters séparés par au plus ``gap``
    indices (un bord réel peut être quasi invisible sur une portion : ombre
    différente, reflet, coin). On retourne l'étendue du cluster fusionné
    contenant le plus de pixels de bord — jamais un sous-segment arbitraire,
    qui mordrait le carton dès qu'un trou dépasse le coin.
    """
    xs = [i for i, v in enumerate(pixels) if v > thr]
    if not xs:
        return None
    best, start, prev, count = (xs[0], xs[0], 1), xs[0], xs[0], 1
    for x in xs[1:]:
        if x - prev > gap:
            if count > best[2]:
                best = (start, prev, count)
            start, count = x, 0
        prev = x
        count += 1
    if count > best[2]:
        best = (start, prev, count)
    return best[0], best[1]  # indices inclus


def _content_fraction(small, x0, y0, x1, y1, bg):
    crop = small.crop((max(0, x0), max(0, y0), max(0, x1), max(0, y1)))
    if crop.size[0] == 0 or crop.size[1] == 0:
        return 0.0
    lut = [255 if abs(v - bg) > 25 else 0 for v in range(256)]
    binary = crop.point(lut)
    return ImageStat.Stat(binary).mean[0] / 255.0


def _detect_stacked(small, cfg_d, logger, scale):
    """Détecte deux cartons empilés (ou un candidat unique) dans une vignette.

    Retourne une liste de boîtes (x, y, w, h) en coordonnées de la vignette,
    ou None si la détection n'aboutit pas à exactement deux cartons plausibles.
    """
    w, h = small.size
    grad_thr = int(cfg_d.get("contour_gradient", 20))
    line_cov = float(cfg_d.get("line_coverage", 0.35))
    min_size_small = max(10, int(cfg_d.get("min_size_px", 400)) // scale)

    gy = ImageChops.difference(small.crop((0, 1, w, h)), small.crop((0, 0, w, h - 1)))
    gx = ImageChops.difference(small.crop((1, 0, w, h)), small.crop((0, 0, w - 1, h)))
    strengths = _row_sums(gy)
    peak_rows = _peaks(strengths)
    peak_cov = {}
    dominant = []
    for r in peak_rows:
        cov = _coverage(list(gy.crop((0, r, w, r + 1)).getdata()), grad_thr)
        peak_cov[r] = cov
        if cov >= line_cov:
            dominant.append(r)
    if len(dominant) < 2:
        logger.debug("Contours: lignes dominantes insuffisantes (%s)", dominant)
        return None

    # Fond estimé depuis les coins (pour le score de contenu).
    corners = []
    for box in [(0, 0, 40, 40), (w - 40, 0, w, 40), (0, h - 40, 40, h), (w - 40, h - 40, w, h)]:
        corners.extend(small.crop(box).getdata())
    corners.sort()
    bg = corners[len(corners) // 2]

    bounds = [0] + [r + 1 for r in dominant] + [h]
    candidates = []
    for a, b in zip(bounds, bounds[1:]):
        if (b - a) < min_size_small:
            continue
        bottom_line = b - 1 if b < h else None
        top_line = a - 1 if a > 0 else None
        seg_line = bottom_line if bottom_line is not None else top_line
        if seg_line is None or seg_line < 0 or seg_line >= gy.size[1]:
            continue
        # Tolérance de fusion relative à la largeur (5 %) : un bord de carton
        # peut s'effacer localement (reflet, ombre) sans changer de ligne.
        seg_gap = max(15, int(0.05 * w))
        seg = _segment(list(gy.crop((0, seg_line, w, seg_line + 1)).getdata()), grad_thr, seg_gap)
        if seg is None:
            continue
        # Carton débordant du champ de scan : la ligne du bas peut démarrer
        # après le coin (gradient faible au bord). Snap au bord seulement si
        # le segment s'en approche ET qu'un gradient vertical fort longe le
        # bord du scan sur la bande (carton coupé par le cadre) — un vrai
        # bord de carton proche du cadre n'a pas cette signature.
        seg_l, seg_r = seg
        if seg_l * scale <= 100:
            col0 = list(gx.crop((0, a, 1, b)).getdata())
            if _coverage(col0, grad_thr) > 0.3:
                seg_l = 0
        if (w - 1 - seg_r) * scale <= 100:
            col_last = list(gx.crop((w - 2, a, w - 1, b)).getdata())
            if _coverage(col_last, grad_thr) > 0.3:
                seg_r = w - 1
        seg = (seg_l, seg_r)
        # Extension latérale par les verticales dominantes de la bande : les
        # extrémités d'un segment horizontal s'effacent près des coins ;
        # les colonnes où le gradient vertical est continu sur ≥15 % de la
        # hauteur de bande sont les bords gauche/droit du carton. On prend
        # l'union (segment horizontal ∪ verticales extrêmes plausibles).
        gw = gx.size[0]
        col_counts = [0] * gw
        for idx, v in enumerate(gx.crop((0, a, gw, b)).getdata()):
            if v > grad_thr:
                col_counts[idx % gw] += 1
        rows_n = max(1, b - a)
        vert = [x for x, c in enumerate(col_counts) if c / rows_n >= 0.15]
        if vert:
            seg_w0 = seg[1] - seg[0] + 1
            # Bord vertical = colonne portant un long segment continu
            # (≥60 % de la hauteur de bande, seuil abaissé comme pour l'ombre
            # horizontale). Le plus long segment prime sur la couverture.
            thr_v = max(8, grad_thr // 2)
            gap_v = max(15, int(0.05 * rows_n))

            def _seg_len(x):
                seg_v = _segment(list(gx.crop((x, a, x + 1, b)).getdata()), thr_v, gap_v)
                return (seg_v[1] - seg_v[0] + 1) if seg_v else 0

            long_segs = [(x, _seg_len(x)) for x in vert]
            lefts = [(x, ln) for x, ln in long_segs if ln >= 0.6 * rows_n and x < seg_l]
            rights = [(x, ln) for x, ln in long_segs if ln >= 0.6 * rows_n and x > seg_r]
            if lefts:
                x_best, ln_best = min(lefts)
                if ln_best >= 0.85 * rows_n or seg_l - x_best <= 0.35 * seg_w0:
                    seg_l = x_best
            if rights:
                x_best, ln_best = max(rights)
                if ln_best >= 0.85 * rows_n or x_best - seg_r <= 0.35 * seg_w0:
                    seg_r = x_best
            seg = (seg_l, seg_r)
        seg_w = seg[1] - seg[0] + 1
        if seg_w < min_size_small:
            continue
        content = _content_fraction(small, seg[0], a, seg[1] + 1, b, bg)
        if content < 0.08:
            continue
        candidates.append({
            "a": a, "b": b, "seg": seg, "score": seg_w * (b - a),
            "content": content, "bottom_line": bottom_line,
        })
    if len(candidates) < 2:
        logger.debug("Contours: candidats insuffisants (%d)", len(candidates))
        return None
    candidates.sort(key=lambda c: c["score"], reverse=True)
    selected = sorted(candidates[:2], key=lambda c: c["a"])

    boxes = []
    for i, cand in enumerate(selected):
        a, b = cand["a"], cand["b"]
        seg_l, seg_r = cand["seg"]
        # Raffinement du haut quand deux cartons se touchent : la frontière
        # partagée est le bas du carton précédent ; le vrai haut est le bord
        # du carton suivant — physiquement, le premier palier soutenu de
        # luminosité dans la bande de couvercle entre les deux cartons
        # (médiane par ligne sur la largeur du carton : insensible aux
        # traits du dessin, qui ne sont pas majoritaires sur une ligne).
        # Comme l'œil : on part du plateau du couvercle et on descend
        # jusqu'à la première chute durable.
        if i > 0 and selected[i - 1]["b"] == a:
            window_end = a + int(0.15 * (b - a))

            def _row_median(r):
                px = sorted(small.crop((seg_l, r, seg_r + 1, r + 1)).getdata())
                return px[len(px) // 2] if px else 255

            plateau_rows = [_row_median(r) for r in range(a + 3, min(a + 9, window_end))]
            if plateau_rows:
                plateau = sorted(plateau_rows)[len(plateau_rows) // 2]
                medians = {r: _row_median(r) for r in range(a + 3, window_end)}
                for r in range(a + 3, window_end - 4):
                    if medians[r] <= plateau - 4 and all(
                            medians[r + k] <= plateau - 4 for k in range(5)):
                        a = r
                        break
        boxes.append((seg_l, a, seg_r - seg_l + 1, b - a))
    return boxes


def _fit_line(points):
    """Droite des moindres carrés pondérée y = a*x + b, avec rejet d'aberrants."""
    pts = list(points)
    for _ in range(3):
        if len(pts) < 3:
            return None
        sw = sum(p[2] for p in pts)
        if sw <= 0:
            return None
        mx = sum(p[0] * p[2] for p in pts) / sw
        my = sum(p[1] * p[2] for p in pts) / sw
        sxx = sum(p[2] * (p[0] - mx) ** 2 for p in pts)
        if sxx <= 0:
            return None
        a = sum(p[2] * (p[0] - mx) * (p[1] - my) for p in pts) / sxx
        b = my - a * mx
        residuals = sorted(abs(p[1] - (a * p[0] + b)) for p in pts)
        mad = residuals[len(residuals) // 2]
        tol = min(25.0, max(8.0, 3 * 1.4826 * mad))
        kept = [p for p in pts if abs(p[1] - (a * p[0] + b)) <= tol]
        if len(kept) == len(pts) or len(kept) < 3:
            return a, b
        pts = kept
    return a, b


def _fit_carton_quads(page, boxes, cfg, logger):
    """Délimite chaque carton par ses lignes de démarcation carton/fond.

    Principe unique, en pleine résolution RVB, pour les quatre côtés et pour
    un carton posé de travers comme droit :

    - on échantillonne des profils perpendiculaires au bord (bande de 16 px),
      en partant du FOND (couvercle du scanner) vers le papier ;
    - le niveau du fond est lu en tête de profil ; le bord est le premier
      départ durable de ce niveau dans le profil, sans jamais regarder le
      contenu du dessin comme une preuve du bord ;
    - une ombre portée est un creux de luminance par rapport au fond,
      même léger : on la traverse et le bord est la remontée vers le papier
      (le papier se reconnaît alors à sa couleur propre, chaude, différente
      du fond neutre — la luminance seule ne suffit pas, ex. bord droit du
      petit carton : papier 248/246/239 contre fond 243/245/245) ;
    - si un creux d'ombre se termine par un retour au fond, ce n'est pas le
      bord : on repart de là ;
    - un côté collé au cadre du scan (carton coupé par le champ) se traite
      par la première zone claire stable après la ligne sombre du cadre ;
    - chaque profil vote une position ; une droite robuste (pente comprise)
      est ajustée sur les votes, une seconde passe resserre la fenêtre sur
      la droite obtenue ; les coins sont les intersections des droites.
      Pente négligeable (< ~0,17°) -> boîte axis-alignée (pixels d'origine,
      aucun rééchantillonnage) ; sinon quadrilatère redressé, jamais une
      coupe horizontale qui rognerait un carton incliné.

    La boîte approchée (vignette) ne sert qu'à localiser grossièrement le
    carton : les fenêtres de recherche sont larges (±500 px et bornées par
    les cartons voisins raffinés) car son segment peut être tronqué de
    plusieurs centaines de pixels (mesuré : 2088 au lieu de 2450 sur la
    page réelle). Retourne des items ("box", x, y, w, h) ou
    ("quad", nw, ne, se, sw, out_w, out_h).
    """
    import math

    rgb = page.convert("RGB")
    W, H = rgb.size
    thresh = float(cfg["decoupe"].get("edge_min_contrast", 6))
    dip_drop = max(3.0, thresh - 1.0)

    def _prefix(s):
        pr, pg, pb = [0.0], [0.0], [0.0]
        for r, g, b in s:
            pr.append(pr[-1] + r)
            pg.append(pg[-1] + g)
            pb.append(pb[-1] + b)
        return pr, pg, pb

    def _seg(pre, i, j):
        n = j - i
        return ((pre[0][j] - pre[0][i]) / n,
                (pre[1][j] - pre[1][i]) / n,
                (pre[2][j] - pre[2][i]) / n)

    def _med(vals):
        out = []
        for c in range(3):
            sv = sorted(v[c] for v in vals)
            out.append(sv[len(sv) // 2])
        return tuple(out)

    def _dist(a, b):
        return math.sqrt(sum((a[c] - b[c]) ** 2 for c in range(3)))

    def _lum(c):
        return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]

    def _col(cx, lo, hi):
        lo, hi = max(0, lo), min(H, hi)
        if hi - lo < 50:
            return []
        strip = rgb.crop((max(0, cx - 8), lo, min(W, cx + 8), hi)).resize((1, hi - lo), Image.BOX)
        return list(strip.getdata())

    def _row(cy, lo, hi):
        lo, hi = max(0, lo), min(W, hi)
        if hi - lo < 50:
            return []
        strip = rgb.crop((lo, max(0, cy - 8), hi, min(H, cy + 8))).resize((hi - lo, 1), Image.BOX)
        return list(strip.getdata())

    def _edge_vote(prof, lo, reverse):
        """Position du bord dans un profil, ou None. Voir docstring de la fonction."""
        s = list(prof[::-1] if reverse else prof)
        n = len(s)
        if n < 80:
            return None
        pre = _prefix(s)
        cover = _med(s[5:35])
        clum = _lum(cover)
        interior = _med(s[-35:-5])

        def mean(i, j):
            return _seg(pre, i, j)

        def coord(i):
            return lo + n - 1 - i if reverse else lo + i

        def refine(approx, before, after):
            for i in range(max(0, approx - 35), min(n - 20, approx + 25)):
                m = mean(i, i + 5)
                if _dist(m, after) < _dist(m, before) and all(
                        _dist(mean(i + k, i + k + 5), after) < _dist(mean(i + k, i + k + 5), before)
                        for k in (5, 10)):
                    return i
            return approx

        def is_dip(seg):
            return _dist(seg, cover) > thresh and _lum(seg) < clum - dip_drop

        i = 0
        while i + 20 < n:
            seg = mean(i, i + 20)
            dc = _dist(seg, cover)
            if is_dip(seg):
                dip = seg
                j = i
                resumed = False
                while j + 40 < n:
                    mj = mean(j, j + 20)
                    dcj = _dist(mj, cover)
                    lj = _lum(mj)
                    paper_like = ((lj >= clum - 4 and dcj > thresh - 1)
                                  or (dcj > 10 and _dist(mj, interior) < 0.5 * _dist(mj, dip)))
                    if paper_like and j > i:
                        # creux d'ombre, puis remontée : partir du creux local
                        best_i, best_lum = i, 1e18
                        for k in range(i, min(n - 5, j + 10)):
                            lk = _lum(mean(k, k + 5))
                            if lk < best_lum:
                                best_lum, best_i = lk, k
                        dip_level = mean(best_i, best_i + 5)
                        idx = j
                        for k in range(best_i, min(n - 20, j + 20)):
                            mk = mean(k, k + 5)
                            if _dist(mk, mj) < _dist(mk, dip_level) and all(
                                    _dist(mean(k + t, k + t + 5), mj) < _dist(mean(k + t, k + t + 5), dip_level)
                                    for t in (5, 10)):
                                idx = k
                                break
                        return coord(idx)
                    if lj >= clum - 4 and dcj <= thresh - 1:
                        i = j
                        resumed = True
                        break
                    if lj < _lum(dip):
                        dip = mj
                    j += 5
                if resumed:
                    continue
                return None
            if dc > thresh:
                if i + 40 < n and _dist(mean(i + 20, i + 40), cover) < thresh * 0.7:
                    i += 5
                    continue
                # un creux d'ombre juste devant : ne pas voter, le traverser
                ahead_dip = False
                for off in (20, 40):
                    if i + off + 20 < n and is_dip(mean(i + off, i + off + 20)):
                        ahead_dip = True
                        break
                if ahead_dip:
                    i += 5
                    continue
                # niveau papier pur, lu après le segment déclencheur
                after = mean(i + 20, i + 50) if i + 50 < n else seg
                if _dist(after, cover) <= thresh:
                    after = seg
                return coord(refine(i, cover, after))
            i += 5
        return None

    def _frame_vote(prof, lo, reverse):
        """Bord au cadre : première zone claire stable (niveau papier lu juste après)."""
        s = list(prof[::-1] if reverse else prof)
        n = len(s)
        if n < 90:
            return None
        pre = _prefix(s)
        paper = _med(s[30:75])
        for i in range(n - 30):
            m = _seg(pre, i, i + 15)
            if _lum(m) >= 215 and _dist(m, paper) < 22 and _lum(_seg(pre, i + 15, i + 30)) >= 215:
                return lo + n - 1 - i if reverse else lo + i
        return None

    def _robust(votes, n_coords):
        if len(votes) < max(10, n_coords // 4):
            return None
        line = _fit_line(votes)
        if line and abs(line[0]) <= 0.35:
            return line
        return None

    def _solve(getter, coords, window, reverse, frame=False):
        """Droite du bord : passe large, puis passe resserrée (±95 px) si possible."""
        votes = []
        for c in coords:
            lo, hi = window(c, None)
            prof = getter(c, lo, hi)
            v = _frame_vote(prof, lo, reverse) if frame else _edge_vote(prof, lo, reverse)
            if v is not None:
                votes.append((float(c), float(v), 1.0))
        line = _robust(votes, len(coords))
        if line is None or frame:
            return line
        votes2 = []
        for c in coords:
            lo, hi = window(c, line)
            prof = getter(c, lo, hi)
            v = _edge_vote(prof, lo, reverse)
            if v is not None:
                votes2.append((float(c), float(v), 1.0))
        line2 = _robust(votes2, len(coords))
        return line2 if line2 is not None else line

    def _wide(lo, hi):
        return lambda c, pred: (lo, hi)

    def _narrow(lo_bound, hi_bound):
        def win(c, pred):
            if pred is None:
                return lo_bound, hi_bound
            p = int(round(pred[0] * c + pred[1]))
            return max(lo_bound, p - 95), min(hi_bound, p + 95)
        return win

    # --- bandes sombres horizontales (ombre des bords bas), pleine résolution ---
    gray = rgb.convert("L")
    dark = gray.point([255 if v < 170 else 0 for v in range(256)])
    row_cov = [v / 255.0 for v in dark.resize((1, H), Image.BOX).getdata()]
    bands = []
    start = None
    for yy in range(H + 1):
        on = yy < H and row_cov[yy] > 0.20
        if on and start is None:
            start = yy
        elif not on and start is not None:
            peak = max(range(start, yy), key=lambda r: row_cov[r])
            bands.append((start, yy - 1, row_cov[peak]))
            start = None
    merged = []
    for b in bands:
        if merged and b[0] - merged[-1][1] <= 6:
            prev = merged[-1]
            merged[-1] = (prev[0], b[1], max(prev[2], b[2]))
        else:
            merged.append(b)
    bands = merged

    def _band_near(y1):
        # La bande du bas est celle qui se termine près du bas attendu.
        # Comparer les débuts peut attribuer au carton la bande du carton
        # suivant quand les remplissages sombres sont des bandes continues.
        cands = [b for b in bands if abs(b[1] - y1) <= 350]
        if not cands:
            return None
        return min(cands, key=lambda b: abs(b[1] - y1))

    def _overlap(a0, a1, b0, b1, pad=120):
        return a0 - pad < b1 and b0 - pad < a1

    coarse = [(x, y, x + w, y + h) for x, y, w, h in boxes]
    carton_band = [_band_near(y1) for _, _, _, y1 in coarse]
    lines = [{} for _ in coarse]

    def _at(line, c):
        return line[0] * c + line[1]

    for idx, (x0, y0, x1, y1) in enumerate(coarse):
        midx, midy = (x0 + x1) // 2, (y0 + y1) // 2
        band = carton_band[idx]
        xs = list(range(max(16, x0 - 250), min(W - 16, x1 + 450), 16))

        # ---- haut ----
        if y0 <= 12:
            coords = list(range(max(16, x0), min(W - 16, x1 + 450), 16))
            lines[idx]["top"] = _solve(_col, coords, _wide(0, min(H, 450)), False, frame=True) or (0.0, 0.0)
        else:
            lo_bound = 0
            for j, (ox0, oy0, ox1, oy1) in enumerate(coarse):
                if j != idx and oy1 <= y0 + 80 and _overlap(x0, x1, ox0, ox1):
                    bnd = (carton_band[j][1] + 7) if carton_band[j] else oy1 + 7
                    lo_bound = max(lo_bound, bnd)
            lo_bound = max(lo_bound, y0 - 700)
            hi_t = min(H, y1 - 80, y0 + 500)
            if hi_t - lo_bound >= 150 and xs:
                ln = _solve(_col, xs, _narrow(lo_bound, hi_t), False)
            else:
                ln = None
            lines[idx]["top"] = ln or (0.0, float(y0))
            if ln is None:
                logger.warning("Démarcation image %d : haut non résolu, boîte approchée", idx + 1)

        # ---- bas ----
        if y1 >= H - 12:
            lines[idx]["bot"] = (0.0, float(H))
        else:
            top_at = _at(lines[idx]["top"], midx)
            lo_b = max(int(top_at) + 100, (band[0] - 350) if band else y1 - 450)
            hi_b = min(H - 5, (band[1] + 81) if band else y1 + 450)
            for j, (ox0, oy0, ox1, oy1) in enumerate(coarse):
                if j != idx and oy0 >= y1 - 450 and oy0 < H and _overlap(x0, x1, ox0, ox1) and "top" in lines[j]:
                    hi_b = min(hi_b, int(_at(lines[j]["top"], midx)) - 6)
            if band:
                hi_b = max(hi_b, min(H - 5, band[1] + 10))
            if hi_b - lo_b >= 150 and xs:
                ln = _solve(_col, xs, _narrow(lo_b, hi_b), True)
            else:
                ln = None
            lines[idx]["bot"] = ln or (0.0, float(band[0]) if band else float(y1))
            if ln is None:
                logger.warning("Démarcation image %d : bas non résolu, repli bande/boîte", idx + 1)

        # ---- gauche ----
        top_at = _at(lines[idx]["top"], midx)
        bot_at = _at(lines[idx]["bot"], midx)
        ys_lo, ys_hi = int(top_at) + 40, int(bot_at) - 40
        if ys_hi - ys_lo < 100:
            ys_lo, ys_hi = y0 + 40, y1 - 40
        ys = list(range(max(16, ys_lo), min(H - 16, ys_hi), 16))
        if x0 <= 12:
            lines[idx]["left"] = _solve(_row, ys, _wide(0, min(W, 450)), False, frame=True) or (0.0, 0.0)
        elif x1 >= W - 12:
            lines[idx]["left"] = (0.0, float(x0))
        else:
            lo_bound = 0
            for j, (ox0, oy0, ox1, oy1) in enumerate(coarse):
                if j != idx and ox1 <= x0 + 80 and _overlap(y0, y1, oy0, oy1):
                    lo_bound = max(lo_bound, ox1 + 7)
            lo_bound = max(lo_bound, x0 - 700)
            hi_l = min(W, x1 - 80, x0 + 650)
            ln = _solve(_row, ys, _narrow(lo_bound, hi_l), False) if hi_l - lo_bound >= 150 and ys else None
            lines[idx]["left"] = ln or (0.0, float(x0))
            if ln is None:
                logger.warning("Démarcation image %d : gauche non résolu, boîte approchée", idx + 1)

        # ---- droite ----
        if x1 >= W - 12:
            lines[idx]["right"] = (0.0, float(W))
        else:
            hi_bound = W - 5
            for j, (ox0, oy0, ox1, oy1) in enumerate(coarse):
                if j != idx and ox0 >= x1 - 80 and _overlap(y0, y1, oy0, oy1) and "left" in lines[j]:
                    hi_bound = min(hi_bound, int(_at(lines[j]["left"], midy)) - 6)
            # Borne haute locale : le niveau du fond doit être lu près du bord ;
            # lu au bord opposé de la page, le dégradé d'éclairage du couvercle
            # dépasse le seuil et vote à tort (mesuré : vote à ~2480 au lieu
            # du bord réel à ~1720 quand la fenêtre va jusqu'au bord de page).
            hi_bound = min(hi_bound, x1 + 700)
            lo_r = max(x0 + 100, x1 - 750)
            ln = _solve(_row, ys, _narrow(lo_r, hi_bound), True) if hi_bound - lo_r >= 150 and ys else None
            lines[idx]["right"] = ln or (0.0, float(x1))
            if ln is None:
                logger.warning("Démarcation image %d : droite non résolue, boîte approchée", idx + 1)

    # --- coins : intersections des droites ---
    def _intersect(line_h, line_v):
        ah, bh = line_h
        av, bv = line_v
        denom = 1.0 - ah * av
        if abs(denom) < 1e-9:
            return (int(bv), int(bh))
        xx = (av * bh + bv) / denom
        return (int(round(xx)), int(round(ah * xx + bh)))

    out = []
    for idx, (x0, y0, x1, y1) in enumerate(coarse):
        L = lines[idx]
        nw = _intersect(L["top"], L["left"])
        ne = _intersect(L["top"], L["right"])
        se = _intersect(L["bot"], L["right"])
        sw = _intersect(L["bot"], L["left"])
        corners = [(max(0, min(W, cx)), max(0, min(H, cy))) for cx, cy in (nw, ne, se, sw)]
        nw, ne, se, sw = corners

        def _dist2(p, q):
            return math.hypot(p[0] - q[0], p[1] - q[1])

        # quadrilatère convexe d'aire suffisante, sinon boîte englobante
        def _cross(a, b, c):
            return (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])

        pts = [nw, ne, se, sw]
        crosses = [_cross(pts[i], pts[(i + 1) % 4], pts[(i + 2) % 4]) for i in range(4)]
        convex = all(c > 0 for c in crosses) or all(c < 0 for c in crosses)
        ow = int(round((_dist2(nw, ne) + _dist2(sw, se)) / 2))
        oh = int(round((_dist2(nw, sw) + _dist2(ne, se)) / 2))
        max_slope = max(abs(L["top"][0]), abs(L["bot"][0]), abs(L["left"][0]), abs(L["right"][0]))
        if convex and ow >= 50 and oh >= 50 and max_slope >= 0.003:
            logger.info("Démarcation image %d : %s -> quad %s taille %dx%d", idx + 1, (x0, y0, x1, y1), corners, ow, oh)
            out.append(("quad", nw, ne, se, sw, ow, oh))
        else:
            xs_ = [c[0] for c in corners]
            ys_ = [c[1] for c in corners]
            bx0, by0, bx1, by1 = min(xs_), min(ys_), max(xs_), max(ys_)
            if bx1 - bx0 < 50 or by1 - by0 < 50:
                bx0, by0, bx1, by1 = x0, y0, x1, y1
            box = (bx0, by0, bx1 - bx0, by1 - by0)
            logger.info("Démarcation image %d : %s -> box %s", idx + 1, (x0, y0, x1, y1), box)
            out.append(("box",) + box)
    return out


def item_corners(item):
    """Coins (nw, ne, se, sw) d'un item de découpe, pour l'affichage des lignes."""
    if item[0] == "quad":
        return [tuple(item[1]), tuple(item[2]), tuple(item[3]), tuple(item[4])]
    _, x, y, w, h = item
    return [(x, y), (x + w - 1, y), (x + w - 1, y + h - 1), (x, y + h - 1)]


def _deskew_coarse(small, cfg_d, logger, scale):
    """Boîtes approchées d'une vignette dont les cartons sont inclinés.

    La projection du gradient de _detect_stacked échoue dès ~2° (les lignes
    de bord s'étalent sur plusieurs rangées). On essaie donc la détection sur
    la vignette désinclinée par petits angles, puis on ramène les coins des
    boîtes dans le repère d'origine (boîte englobante axis-alignée : elle ne
    sert qu'au raffinement pleine résolution, qui ajuste les droites
    inclinées elles-mêmes). Retourne des boîtes en coordonnées de la vignette
    d'entrée, ou None.
    """
    import math

    w, h = small.size
    corners_px = []
    for box in [(0, 0, 40, 40), (w - 40, 0, w, 40), (0, h - 40, 40, h), (w - 40, h - 40, w, h)]:
        corners_px.extend(small.crop(box).getdata())
    corners_px.sort()
    bg = corners_px[len(corners_px) // 2]
    cx0, cy0 = (w - 1) / 2.0, (h - 1) / 2.0
    for angle in (2, -2, 4, -4, 6, -6, 1, -1, 3, -3, 5, -5):
        rotated = small.rotate(angle, resample=Image.BICUBIC, fillcolor=bg)
        boxes = _detect_stacked(rotated, cfg_d, logger, scale)
        if not boxes:
            continue
        a = math.radians(angle)
        ca, sa = math.cos(a), math.sin(a)
        mapped = []
        for (x, y, bw, bh) in boxes:
            pts = []
            for (px, py) in [(x, y), (x + bw, y), (x + bw, y + bh), (x, y + bh)]:
                dx, dy = px - cx0, py - cy0
                # inverse de PIL rotate(angle) : dest = (dx*ca + dy*sa, -dx*sa + dy*ca)
                pts.append((cx0 + dx * ca - dy * sa, cy0 + dx * sa + dy * ca))
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            mapped.append((int(min(xs)), int(min(ys)),
                           int(max(xs) - min(xs)), int(max(ys) - min(ys))))
        mapped.sort(key=lambda b: (b[1], b[0]))
        # Validation : la désinclinaison réussit pour les deux cartons à la fois
        # seulement s'ils ont des inclinaisons voisines ; sinon les boîtes
        # ramenées débordent de la page ou se recouvrent — on essaie l'angle
        # suivant plutôt que de raffiner une boîte inventée.
        min_small = max(10, int(cfg_d.get("min_size_px", 400)) // scale)
        valid = len(mapped) == 2
        if valid:
            for (x, y, bw, bh) in mapped:
                if x < -4 or y < -4 or x + bw > w + 4 or y + bh > h + 4 or bw < min_small or bh < min_small:
                    valid = False
                    break
        if valid:
            (ax, ay, aw, ah), (bx, by, bw2, bh2) = mapped
            inter_w = max(0, min(ax + aw, bx + bw2) - max(ax, bx))
            inter_h = max(0, min(ay + ah, by + bh2) - max(ay, by))
            if inter_w * inter_h > 0.3 * min(aw * ah, bw2 * bh2):
                valid = False
        if not valid:
            continue
        logger.info("Contours: cartons inclinés détectés après désinclinaison de %s° (vignette): %s",
                    angle, mapped)
        return mapped
    return None


def detect_contour_boxes(page, cfg, logger):
    """Retourne les deux items de découpe (box/quad, voir _fit_carton_quads),
    empilés ou côte à côte, ou None."""
    gray = page.convert("L")
    scale = 2 if max(gray.size) <= 6000 else 4
    small = gray.resize((gray.width // scale, gray.height // scale), Image.BOX)
    cfg_d = cfg["decoupe"]
    boxes = _detect_stacked(small, cfg_d, logger, scale)
    if boxes is not None:
        logger.info("Contours: cartons empilés détectés (vignette): %s", boxes)
        real = [(x * scale, y * scale, w * scale, h * scale) for x, y, w, h in boxes]
        return _fit_carton_quads(page, real, cfg, logger)
    # Cartons inclinés : désinclinaison de la seule boîte approchée.
    dboxes = _deskew_coarse(small, cfg_d, logger, scale)
    if dboxes is not None:
        real = [(x * scale, y * scale, w * scale, h * scale) for x, y, w, h in dboxes]
        return _fit_carton_quads(page, real, cfg, logger)
    # Repli : cartons côte à côte = empilés après rotation de 90°.
    # ROTATE_270 chez Pillow = rotation de 90° dans le sens horaire.
    rotated = small.transpose(getattr(Image, "Transpose", Image).ROTATE_270)
    rboxes = _detect_stacked(rotated, cfg_d, logger, scale)
    if rboxes is None:
        rboxes = _deskew_coarse(rotated, cfg_d, logger, scale)
    if rboxes is not None:
        h1 = small.height
        mapped = []
        for (x, y, bw, bh) in rboxes:
            mapped.append((y * scale, (h1 - (x + bw)) * scale, bh * scale, bw * scale))
        mapped.sort(key=lambda b: (b[1], b[0]))
        logger.info("Contours: cartons côte à côte détectés (vignette): %s", mapped)
        return _fit_carton_quads(page, mapped, cfg, logger)
    return None


def _fixed_boxes(page, cfg):
    rects = cfg["decoupe"]["images"]
    if len(rects) != 2:
        raise ValueError(f"Découpe : exactement 2 images attendues, {len(rects)} trouvées dans la configuration.")
    boxes = []
    for i, r in enumerate(rects, start=1):
        x, y, w, h = int(r["x"]), int(r["y"]), int(r["width"]), int(r["height"])
        if x < 0 or y < 0 or x + w > page.width or y + h > page.height:
            raise ValueError(
                f"Découpe image {i} hors page : x={x} y={y} {w}x{h} pour une page de {page.width}x{page.height}."
            )
        boxes.append((x, y, w, h))
    return boxes


def _save_contours_overlay(page, boxes, work_dir, date, logger):
    """Page annotée des lignes de démarcation retenues (Preview), ou None si échec."""
    try:
        overlay = page.convert("RGB").copy()
        draw = ImageDraw.Draw(overlay)
        width = max(4, min(overlay.size) // 500)
        for item in boxes:
            pts = item_corners(item)
            draw.line(pts + [pts[0]], fill=(255, 0, 0), width=width, joint="curve")
            r = width * 2
            for cx, cy in pts:
                draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 220, 0), outline=(255, 0, 0), width=max(2, width // 2))
        out = Path(work_dir) / f"{date}_contours.png"
        save(overlay, out)
        # version réduite pour l'écran (la pleine résolution reste sur disque)
        try:
            preview_path = Path(work_dir) / f"{date}_contours_preview.jpg"
            scaled_copy(overlay, 1400).save(preview_path, "JPEG", quality=85)
            preview = str(preview_path)
        except Exception as exc:
            logger.warning("Version réduite de l'overlay impossible : %s", exc)
            preview = None
        logger.info("Lignes de démarcation affichées dans la Preview : %s", out)
        return out, preview
    except Exception as exc:  # l'overlay est un diagnostic : ne jamais casser la découpe
        logger.warning("Overlay des lignes de démarcation impossible : %s", exc)
        return None


def run_crop_with_info(page_path, cfg, work_dir, date, logger):
    """Découpe + informations d'affichage (overlay des lignes et coins).

    Retourne (outs, info) où info = {"contours": chemin overlay ou None,
    "corners": [[[x, y] x4] par image]}.
    """
    work_dir = Path(work_dir)
    mode = cfg["decoupe"].get("mode", "fixed")
    with Image.open(page_path) as page:
        page.load()
        boxes = None
        if mode == "contours":
            boxes = detect_contour_boxes(page, cfg, logger)
            if boxes is None:
                if cfg["decoupe"].get("fallback", "fixed") == "error":
                    raise RuntimeError(
                        "Découpe par contours : deux cartons introuvables sur la page "
                        "(lignes dominantes absentes). Repositionner les cartons ou utiliser le mode fixe."
                    )
                logger.warning("Découpe par contours impossible : repli sur les coordonnées fixes.")
            else:
                margin = int(cfg["decoupe"].get("margin_px", 0))
                if margin > 0:
                    adjusted = []
                    for item in boxes:
                        if item[0] == "box":
                            _, x, y, w, h = item
                            adjusted.append(("box", x + margin, y + margin,
                                             max(10, w - 2 * margin), max(10, h - 2 * margin)))
                        else:
                            _, nw, ne, se, sw, ow, oh = item
                            cx = sum(c[0] for c in (nw, ne, se, sw)) / 4
                            cy = sum(c[1] for c in (nw, ne, se, sw)) / 4
                            f = max(0.0, 1.0 - margin / max(1, min(ow, oh)))
                            shrink = lambda c: (int(round(cx + (c[0] - cx) * f)),
                                                int(round(cy + (c[1] - cy) * f)))
                            adjusted.append(("quad", shrink(nw), shrink(ne), shrink(se), shrink(sw),
                                             int(ow * f), int(oh * f)))
                    boxes = adjusted
        if boxes is None:
            boxes = [("box",) + b for b in _fixed_boxes(page, cfg)]
        outs = []
        for i, item in enumerate(boxes, start=1):
            if item[0] == "quad":
                _, nw, ne, se, sw, ow, oh = item
                # Pillow QUAD attend (haut-gauche, bas-gauche, bas-droit, haut-droit).
                data = (nw[0], nw[1], sw[0], sw[1], se[0], se[1], ne[0], ne[1])
                logger.info("Découpe image %d : quadrilatère %s -> %dx%d (redressée)", i, (nw, ne, se, sw), ow, oh)
                crop = page.transform((ow, oh), Image.QUAD, data, resample=Image.BICUBIC)
            else:
                _, x, y, w, h = item
                x, y, w, h = int(x), int(y), int(w), int(h)
                if x < 0 or y < 0 or x + w > page.width or y + h > page.height:
                    if mode == "contours" and cfg["decoupe"].get("fallback", "fixed") != "error":
                        logger.warning("Boîte détectée %d hors page, repli fixe : %s", i, (x, y, w, h))
                        x, y, w, h = _fixed_boxes(page, cfg)[i - 1]
                    else:
                        raise ValueError(f"Découpe image {i} hors page : x={x} y={y} {w}x{h} pour une page de {page.width}x{page.height}.")
                logger.info("Découpe image %d : x=%d y=%d %dx%d", i, x, y, w, h)
                crop = page.crop((x, y, x + w, y + h))
            out = work_dir / format_name(cfg["decoupe"]["filename"], date=date, index=i)
            save(crop, out)
            outs.append(out)
        overlay = _save_contours_overlay(page, boxes, work_dir, date, logger)
        overlay_path, overlay_preview = (overlay if overlay else (None, None))
        info = {
            "contours": str(overlay_path) if overlay_path else None,
            "contours_preview": str(overlay_preview) if overlay_preview else None,
            "corners": [[[int(cx), int(cy)] for cx, cy in item_corners(item)] for item in boxes],
        }
    return outs, info


def run_crop(page_path, cfg, work_dir, date, logger):
    outs, _info = run_crop_with_info(page_path, cfg, work_dir, date, logger)
    return outs
