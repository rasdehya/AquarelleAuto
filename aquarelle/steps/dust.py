"""Étape 3 bis — Anti-poussière.

Le moteur est appliqué APRÈS les Niveaux, sur l'image redimensionnée.
Porté des prototypes validés sur page7 (comparaison numérotée, voir DECISIONS.md) :
- claude_7_auto (n°7, Claude « 1_auto ») : seuil adaptatif au grain (k), noyau 19.
- claude_7a_k3 / claude_7b_k8 / claude_7c_noyau13 : variantes k=3 (sensible), k=8
  (moins sensible), noyau blackhat 13.
- claude_8_nettoyage (n°8, Claude « scipt_nettoyage ») : 3 échelles blackhat
  (7/11/19 px) avec protection des traits (grands composants blackhat 19 exclus),
  FSR pour les moyennes, Telea pour les petites, médiane pour les minuscules.
- claude_8a_seuils_haut (28/24/21) / claude_8b_seuils_bas (15/13/11) /
  claude_8c_aires_elargies (minuscules 2-15, petites 16-80, moyennes 81-220,
  protection >220) / claude_8d_protection21 (dilatation de protection 21 px).
- pillow_med3_s25 / pillow_med5_s40 : médiane Pillow 3/5 px, remplacement des
  aberrants >25/>40 (prototypes n°2-3).
- cv_median5_s25 / cv_nlm_h10 : médian OpenCV 5 px seuil 25 / débruitage NLM
  pleine image h=10, gabarit 7, recherche 21 (prototype n°4 / n°5).
- inpaint_compact_s60 : candidats = médiane 9 px − original > 60, composants
  ≤ 400 px et tenus ≤ 24 px repeints par Telea (prototype n°6).
Les numéros renvoient à DECISIONS.md. Méthode : Paramètres > Photoshop >
« Filtre anti-poussière par défaut » (`photoshop.filtre_poussiere`).
"""
import numpy as np
from PIL import Image, ImageFilter


def remove_dust(img, method):
    """img : PIL.Image RGB ; retourne une PIL.Image RGB. method : clé Paramètres."""
    if not method or method == "aucun":
        return img
    if method not in _METHODS:
        raise ValueError(f"filtre_poussiere : valeur {method!r} hors liste {sorted(_METHODS)}")
    method_fn = _METHODS[method]
    return method_fn(img)


# ---------- utilitaires OpenCV (import paresseux) ----------

def _cv2():
    try:
        import cv2  # noqa: F401
        return cv2
    except ImportError as e:
        raise RuntimeError(
            "Filtre anti-poussière : OpenCV requis (paquet opencv-contrib-python-headless) "
            "et numpy. Installez-les dans l'environnement (requirements.txt)."
        ) from e


def _to_bgr(img):
    cv2 = _cv2()
    return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)


def _to_rgb(bgr):
    cv2 = _cv2()
    return Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))


def _ellipse(n):
    cv2 = _cv2()
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n))


# ---------- n°7 — seuil adaptatif au grain ----------

def _claude_7(img, k=5, noyau=19):
    cv2 = _cv2()
    bgr = _to_bgr(img)
    L = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)[:, :, 0]
    e = cv2.morphologyEx(L, cv2.MORPH_BLACKHAT, _ellipse(noyau)).astype(np.float32)
    grain = cv2.blur(np.minimum(e, 30), (101, 101))
    brut = (e > np.maximum(k * grain, 10)).astype(np.uint8)

    _, lab, st, _ = cv2.connectedComponentsWithStats(brut)
    w, h, aire = st[:, 2], st[:, 3], st[:, 4]
    allonge = np.maximum(w, h) > 30  # probablement un trait ou un cheveu
    ok = (aire >= 2) & (aire <= 220) & ~allonge
    ok[0] = False
    masque = ok[lab].astype(np.uint8) * 255

    traits = ((~ok[lab]) & (brut > 0)).astype(np.uint8)
    masque[cv2.dilate(traits, _ellipse(5)) > 0] = 0
    masque = cv2.dilate(masque, _ellipse(3))

    return _to_rgb(cv2.inpaint(bgr, masque, 2, cv2.INPAINT_TELEA))


# ---------- n°8 — 3 échelles blackhat + protection des traits ----------

def _claude_8(img, seuils=(22, 18, 16), aires=(2, 7, 8, 40, 41, 160),
              protection_min=160, protection_ellipse=5):
    """seuils: blackhat pour minuscules/petites/moyennes ; aires: amin/amax par catégorie."""
    cv2 = _cv2()
    bgr = _to_bgr(img)
    L = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)[:, :, 0]

    def composants(noyau, seuil):
        e = cv2.morphologyEx(L, cv2.MORPH_BLACKHAT, _ellipse(noyau))
        _, lab, st, _ = cv2.connectedComponentsWithStats((e > seuil).astype(np.uint8))
        return lab, st[:, cv2.CC_STAT_AREA]

    def choisir(lab, ids):
        return np.isin(lab, ids[ids != 0]).astype(np.uint8) * 255

    # traits du dessin à ne pas toucher (grands blackhat 19 px)
    lab, aire = composants(19, 16)
    dessin = cv2.dilate(choisir(lab, np.flatnonzero(aire > protection_min)),
                        _ellipse(protection_ellipse))

    def masque(noyau, seuil, amin, amax):
        lab, aire = composants(noyau, seuil)
        m = choisir(lab, np.flatnonzero((aire >= amin) & (aire <= amax)))
        m[dessin > 0] = 0
        return cv2.dilate(m, _ellipse(3))

    t1, t2, t3 = seuils
    a1min, a1max, a2min, a2max, a3min, a3max = aires
    m1 = masque(7, t1, a1min, a1max)
    m2 = masque(11, t2, a2min, a2max)
    m3 = masque(19, t3, a3min, a3max)

    res = bgr.copy()
    # moyennes : FSR — pour xphoto.inpaint, 0 = pixel à reconstruire, ≠0 = valide.
    fsr = np.zeros_like(res)
    cv2.xphoto.inpaint(res, 255 - m3, fsr, cv2.xphoto.INPAINT_FSR_BEST)
    res[m3 > 0] = fsr[m3 > 0]
    # petites : Telea
    res = cv2.inpaint(res, m2, 2, cv2.INPAINT_TELEA)
    # minuscules : médiane, uniquement sous le masque
    med = cv2.medianBlur(res, 7)
    res[m1 > 0] = med[m1 > 0]
    return _to_rgb(res)


def _claude_8_nettoyage(img):
    return _claude_8(img)  # valeurs par défaut = n°8 validé


def _claude_8a(img):
    return _claude_8(img, seuils=(28, 24, 21))


def _claude_8b(img):
    return _claude_8(img, seuils=(15, 13, 11))


def _claude_8c(img):
    return _claude_8(img, aires=(2, 15, 16, 80, 81, 220), protection_min=220)


def _claude_8d(img):
    return _claude_8(img, protection_ellipse=21)


# ---------- essais n°2-6 ----------

def _pillow_median(img, size, seuil):
    med = img.filter(ImageFilter.MedianFilter(size))
    a = np.asarray(img, dtype=np.int16)
    b = np.asarray(med, dtype=np.int16)
    diff = np.abs(a - b).max(axis=2)
    out = np.where((diff > seuil)[..., None], b, a).astype(np.uint8)
    return Image.fromarray(out)


def _cv_median5_s25(img):
    cv2 = _cv2()
    bgr = _to_bgr(img)
    med = cv2.medianBlur(bgr, 5)
    diff = np.abs(bgr.astype(np.int16) - med.astype(np.int16)).max(axis=2)
    out = np.where((diff > 25)[..., None], med, bgr).astype(np.uint8)
    return _to_rgb(out)


def _cv_nlm_h10(img):
    cv2 = _cv2()
    bgr = _to_bgr(img)
    out = cv2.fastNlMeansDenoisingColored(bgr, None, h=10, templateWindowSize=7, searchWindowSize=21)
    return _to_rgb(out)


def _inpaint_compact_s60(img):
    cv2 = _cv2()
    bgr = _to_bgr(img)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    med = cv2.medianBlur(gray, 9)
    cand = (cv2.subtract(med, gray) > 60).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(cand, connectivity=8)
    keep = np.zeros_like(cand)
    for i in range(1, n):
        if st[i, cv2.CC_STAT_AREA] <= 400 and st[i, cv2.CC_STAT_WIDTH] <= 24 and st[i, cv2.CC_STAT_HEIGHT] <= 24:
            keep[lab == i] = 1
    return _to_rgb(cv2.inpaint(bgr, keep * 255, 3, cv2.INPAINT_TELEA))


_METHODS = {
    "aucun": lambda img: img,
    "claude_7_auto": lambda img: _claude_7(img, k=5, noyau=19),
    "claude_7a_k3": lambda img: _claude_7(img, k=3, noyau=19),
    "claude_7b_k8": lambda img: _claude_7(img, k=8, noyau=19),
    "claude_7c_noyau13": lambda img: _claude_7(img, k=5, noyau=13),
    "claude_8_nettoyage": _claude_8_nettoyage,
    "claude_8a_seuils_haut": _claude_8a,
    "claude_8b_seuils_bas": _claude_8b,
    "claude_8c_aires_elargies": _claude_8c,
    "claude_8d_protection21": _claude_8d,
    "pillow_med3_s25": lambda img: _pillow_median(img, 3, 25),
    "pillow_med5_s40": lambda img: _pillow_median(img, 5, 40),
    "cv_median5_s25": _cv_median5_s25,
    "cv_nlm_h10": _cv_nlm_h10,
    "inpaint_compact_s60": _inpaint_compact_s60,
}
