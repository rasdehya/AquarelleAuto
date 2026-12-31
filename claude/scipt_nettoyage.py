# pip install opencv-contrib-python numpy
# (désinstallez d'abord opencv-python s'il est présent)
import cv2, numpy as np

img = cv2.imread("scan.png")
L = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)[:, :, 0]

def ellipse(n):
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n))

def composants(noyau, seuil):
    e = cv2.morphologyEx(L, cv2.MORPH_BLACKHAT, ellipse(noyau))
    _, lab, st, _ = cv2.connectedComponentsWithStats((e > seuil).astype(np.uint8))
    return lab, st[:, cv2.CC_STAT_AREA]

def choisir(lab, ids):
    return np.isin(lab, ids[ids != 0]).astype(np.uint8) * 255

# traits du dessin à ne pas toucher
lab, aire = composants(19, 16)
dessin = cv2.dilate(choisir(lab, np.flatnonzero(aire > 160)), ellipse(5))

def masque(noyau, seuil, amin, amax):
    lab, aire = composants(noyau, seuil)
    m = choisir(lab, np.flatnonzero((aire >= amin) & (aire <= amax)))
    m[dessin > 0] = 0
    return cv2.dilate(m, ellipse(3))

m1 = masque(7, 22, 2, 7)
m2 = masque(11, 18, 8, 40)
m3 = masque(19, 16, 41, 160)
for nom, m in [("minuscules", m1), ("petites", m2), ("moyennes", m3)]:
    cv2.imwrite(f"masque_{nom}.png", m)

res = img.copy()

# moyennes : FSR (ici, 0 = zone à reconstruire)
fsr = np.zeros_like(res)
cv2.xphoto.inpaint(res, 255 - m3, fsr, cv2.xphoto.INPAINT_FSR_BEST)
res[m3 > 0] = fsr[m3 > 0]

# petites : Telea
res = cv2.inpaint(res, m2, 2, cv2.INPAINT_TELEA)

# minuscules : médiane, uniquement sous le masque
med = cv2.medianBlur(res, 7)
res[m1 > 0] = med[m1 > 0]

cv2.imwrite("propre.png", res)