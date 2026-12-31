"""Opérations image (Pillow) + page d'exemple de simulation."""
import hashlib
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def metadata(path):
    """Métadonnées lues depuis le disque (jamais mises en cache par l'appelant)."""
    p = Path(path)
    with Image.open(p) as im:
        return {
            "path": str(p),
            "name": p.name,
            "width": im.width,
            "height": im.height,
            "format": (im.format or "").lower(),
            "size_bytes": p.stat().st_size,
            "mtime": p.stat().st_mtime,
            "sha256": sha256_of(p),
        }


def apply_levels(im, in_black, in_white, out_black, out_white, gamma=1.0):
    """Équivalent Pillow du filtre Niveau (sortie = LUT). gamma : 1,00 = neutre."""
    if in_white <= in_black:
        raise ValueError("Niveaux : entrée noir >= entrée blanc")
    if gamma <= 0:
        raise ValueError("Niveaux : gamma doit être > 0 (1,00 = neutre)")
    lut = []
    for v in range(256):
        t = (v - in_black) / (in_white - in_black)
        t = max(0.0, min(1.0, t))
        if gamma != 1.0:
            t = t ** (1.0 / gamma)
        lut.append(round(out_black + t * (out_white - out_black)))
    return im.convert("RGB").point(lut * 3)


def crop_border(im, px):
    if px <= 0:
        return im
    w, h = im.size
    if px * 2 >= w or px * 2 >= h:
        raise ValueError(f"Nettoyage des bords ({px}px) trop grand pour une image de {w}x{h}")
    return im.crop((px, px, w - px, h - px))


def resize_to(im, target_w, target_h):
    w, h = im.size
    tw = target_w if target_w and target_w > 0 else None
    th = target_h if target_h and target_h > 0 else None
    if tw and th:
        return im.resize((tw, th), Image.LANCZOS)
    if tw:
        return im.resize((tw, round(h * tw / w)), Image.LANCZOS)
    if th:
        return im.resize((round(w * th / h), th), Image.LANCZOS)
    return im


def scaled_copy(im, max_width):
    """Copie réduite pour l'écran (pleine résolution conservée par l'appelant)."""
    if im.width <= max_width:
        return im.copy()
    h = round(im.height * max_width / im.width)
    return im.resize((max_width, h), Image.LANCZOS)


def save(im, path, fmt=None, jpeg_quality=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    im2 = im.convert("RGB") if (fmt or path.suffix.lower()) in (".jpg", ".jpeg", ".tif", ".tiff") else im
    kwargs = {"format": fmt} if fmt else {}
    if path.suffix.lower() in (".jpg", ".jpeg"):
        kwargs["format"] = "JPEG"
        if jpeg_quality:
            kwargs["quality"] = int(jpeg_quality)
    im2.save(path, **kwargs)
    return path


def make_sample_page(path, cfg):
    """Page synthétique : deux rectangles délimités par les coordonnées de découpe.

    Sert aux tests et au mode simulation. Sur le Mac réel, le scan remplace ce fichier.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    w, h = int(cfg["scan"]["page_width_px"]), int(cfg["scan"]["page_height_px"])
    page = Image.new("RGB", (w, h), "white")
    draw = ImageDraw.Draw(page)
    colors = [(205, 225, 245), (245, 222, 200)]
    for i, rect in enumerate(cfg["decoupe"]["images"]):
        x, y = int(rect["x"]), int(rect["y"])
        rw, rh = int(rect["width"]), int(rect["height"])
        # dégradé simple pour rendre les niveaux visibles
        base = Image.new("RGB", (rw, rh), colors[i % len(colors)])
        bd = ImageDraw.Draw(base)
        for k in range(0, rh, 37):
            shade = max(0, 255 - (k * 255 // max(rh, 1)))
            bd.line([(0, k), (rw, k)], fill=(shade, shade, shade), width=6)
        page.paste(base, (x, y))
        draw.rectangle([x, y, x + rw - 1, y + rh - 1], outline="black", width=5)
        draw.rectangle([x + 30, y + 30, x + 430, y + 110], fill="white", outline="black", width=3)
        draw.text((x + 45, y + 55), f"AquarelleAuto image {i + 1}", fill="black")
    if path.suffix.lower() == ".png":
        page.save(path, format="PNG")
    else:
        page.save(path)
    return path
