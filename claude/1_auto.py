"""Détection adaptative au grain. Usage : python 1_auto.py scan.png [--clair] [--k 5]"""
import argparse
from commun import *

a = argparse.ArgumentParser()
a.add_argument("scan"); a.add_argument("--clair", action="store_true")
a.add_argument("--k", type=float, default=5, help="bas = plus sensible")
a = a.parse_args()

img = lire(a.scan)
L = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)[:, :, 0]
op = cv2.MORPH_TOPHAT if a.clair else cv2.MORPH_BLACKHAT
e = cv2.morphologyEx(L, op, ellipse(19)).astype(np.float32)

# niveau local du grain : le seuil monte là où le carton est rugueux
grain = cv2.blur(np.minimum(e, 30), (101, 101))
brut = (e > np.maximum(a.k * grain, 10)).astype(np.uint8)

_, lab, st, _ = cv2.connectedComponentsWithStats(brut)
w, h, aire = st[:, 2], st[:, 3], st[:, 4]
allonge = np.maximum(w, h) > 30          # probablement un trait ou un cheveu
ok = (aire >= 2) & (aire <= 220) & ~allonge
ok[0] = False
masque = ok[lab].astype(np.uint8) * 255

traits = ((~ok[lab]) & (brut > 0)).astype(np.uint8)
masque[cv2.dilate(traits, ellipse(5)) > 0] = 0
masque = cv2.dilate(masque, ellipse(3))

cv2.imwrite("masque.png", masque)
cv2.imwrite("propre.png", cv2.inpaint(img, masque, 2, cv2.INPAINT_TELEA))
apercu = img.copy(); apercu[masque > 0] = (0, 0, 255)
cv2.imwrite("apercu_rouge.png", apercu)
