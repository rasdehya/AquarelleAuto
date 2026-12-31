"""Grosses poussières peintes en blanc dans un masque : recopie de morceaux voisins.
Usage : python 3_grosses.py propre.png masque_grosses.png"""
import sys
from commun import *

img = lire(sys.argv[1])
m = cv2.imread(sys.argv[2], cv2.IMREAD_GRAYSCALE)
if m is None or m.shape != img.shape[:2]:
    raise SystemExit("Masque absent ou de taille différente")
m = cv2.dilate((m > 127).astype(np.uint8) * 255, ellipse(5))

res = img.copy()
n, _, st, _ = cv2.connectedComponentsWithStats(m)
for x, y, w, h, _ in st[1:]:
    marge = max(60, 3 * max(w, h))
    y0, x0 = max(y - marge, 0), max(x - marge, 0)
    zone = res[y0:y + h + marge, x0:x + w + marge]
    trou = m[y0:y + h + marge, x0:x + w + marge]
    lab = cv2.cvtColor(zone, cv2.COLOR_BGR2LAB)
    sortie = np.zeros_like(lab)
    cv2.xphoto.inpaint(lab, 255 - trou, sortie, cv2.xphoto.INPAINT_SHIFTMAP)
    zone[trou > 0] = cv2.cvtColor(sortie, cv2.COLOR_LAB2BGR)[trou > 0]
cv2.imwrite("propre_final.png", res)
