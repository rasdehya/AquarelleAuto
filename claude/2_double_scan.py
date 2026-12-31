"""Poussières de la vitre. Scanner, tourner le carton de 180°, rescanner.
Usage : python 2_double_scan.py scan_0.png scan_180.png"""
import sys
from commun import *

a = lire(sys.argv[1])
b = cv2.rotate(lire(sys.argv[2]), cv2.ROTATE_180)
ga, gb = (cv2.cvtColor(x, cv2.COLOR_BGR2GRAY) for x in (a, b))

# recalage (position et légère rotation)
orb = cv2.ORB_create(8000)
ka, da = orb.detectAndCompute(ga, None)
kb, db = orb.detectAndCompute(gb, None)
m = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(da, db)
pa = np.float32([ka[x.queryIdx].pt for x in m])
pb = np.float32([kb[x.trainIdx].pt for x in m])
M, _ = cv2.estimateAffinePartial2D(pb, pa, ransacReprojThreshold=2)
taille = (a.shape[1], a.shape[0])
b = cv2.warpAffine(b, M, taille, flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)

# on ne prend le 2e scan que là où le 1er est nettement plus sombre
diff = cv2.subtract(cv2.cvtColor(b, cv2.COLOR_BGR2GRAY), ga)
masque = cv2.dilate((diff > 25).astype(np.uint8) * 255, ellipse(3))
res = a.copy(); res[masque > 0] = b[masque > 0]
cv2.imwrite("masque_double.png", masque)
cv2.imwrite("propre_double.png", res)
