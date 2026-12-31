"""Étape 5 — Export : archive non compressée + JPEG compressé pour les réseaux sociaux."""
from pathlib import Path

from PIL import Image

from ..config_store import format_name
from ..imaging import resize_to, save


def run_export(retouchees, cfg, archive_root, date, logger):
    archive_root = Path(archive_root)
    results = []
    fmt = cfg["export"]["archive_format"].lower()  # png | tiff
    ext = "tif" if fmt == "tiff" else "png"
    for i, src in enumerate(retouchees, start=1):
        with Image.open(src) as im:
            im.load()
            arch = archive_root / format_name(cfg["export"]["archive_filename"], date=date, index=i, ext=ext)
            save(im.convert("RGB"), arch)
            max_w = int(cfg["export"]["social_max_width_px"])
            social_im = resize_to(im.convert("RGB"), max_w, 0) if max_w and im.width > max_w else im.convert("RGB")
            soc = Path(src).parent / format_name(cfg["export"]["social_filename"], date=date, index=i)
            save(social_im, soc, jpeg_quality=int(cfg["export"]["jpeg_quality"]))
        logger.info("Export image %d : archive=%s social=%s", i, arch, soc)
        results.append({"archive": str(arch), "social": str(soc)})
    return results
