"""Étape 3 — Retouche (locale, Python/Pillow).

Le flux automatique n'appelle PLUS Adobe Photoshop : la retouche est faite
localement (redimensionnement, nettoyage des bords, niveaux). Photoshop
(l'application) n'intervient que via le bouton « Prendre la main dans
Photoshop » de la Preview (voir open_manual), puis les fichiers sont relus
depuis le disque à la validation (voir pipeline.py).
"""
import platform
import subprocess
from pathlib import Path

from PIL import Image

from ..config_store import format_name
from ..imaging import apply_levels, crop_border, resize_to, save
from . import dust


def _local_retouch(src, cfg, index):
    ps = cfg["photoshop"]
    with Image.open(src) as im:
        im = im.convert("RGB")
        im = resize_to(im, int(ps["target_width_px"]), int(ps["target_height_px"]))
        im = crop_border(im, int(ps["border_crop_px"]))
        im = apply_levels(im, int(ps[f"levels_{index}_input_black"]),
                          int(ps[f"levels_{index}_input_white"]),
                          int(ps["levels_output_black"]), int(ps["levels_output_white"]),
                          gamma=float(ps.get(f"levels_{index}_gamma", 1.0)))
        return im


def run_photoshop(src_files, cfg, work_dir, date, logger):
    outs = []
    for i, src in enumerate(src_files, start=1):
        outs.append(Path(work_dir) / format_name(cfg["photoshop"]["filename"], date=date, index=i))
    method = cfg["photoshop"].get("filtre_poussiere", "claude_8_nettoyage")
    logger.info("Retouche locale via Pillow — Photoshop (application) non utilisé en automatique. Filtre anti-poussière : %s", method)
    for i, (src, out) in enumerate(zip(src_files, outs), start=1):
        niveaux_path = Path(work_dir) / format_name(cfg["photoshop"].get("niveaux_filename", "{date}_{index}_niveaux.png"),
                                                    date=date, index=i)
        logger.info("Retouche image %d — niveaux : noir=%s gamma=%s blanc=%s",
                    i, cfg["photoshop"].get(f"levels_{i}_input_black"),
                    cfg["photoshop"].get(f"levels_{i}_gamma", 1.0),
                    cfg["photoshop"].get(f"levels_{i}_input_white"))
        im = _local_retouch(src, cfg, i)
        save(im, niveaux_path)
        if method != "aucun":
            logger.info("Anti-poussière image %d : %s", i, method)
            im = dust.remove_dust(im, method)
        else:
            logger.info("Anti-poussière image %d : aucun (étape sautée)", i)
        save(im, out)
    return outs


def niveaux_paths(cfg, work_dir, date, count):
    """Chemins des images intermédiaires après niveaux (pour la Preview)."""
    return [Path(work_dir) / format_name(cfg["photoshop"].get("niveaux_filename", "{date}_{index}_niveaux.png"),
                                         date=date, index=i)
            for i in range(1, count + 1)]


def open_manual(files, cfg, logger):
    """« Prendre la main dans Photoshop » : ouvre les images, sans timeout côté état."""
    if platform.system() == "Darwin":
        app_name = cfg["photoshop"].get("app_name", "Adobe Photoshop")
        paths = ", ".join(f'"{Path(f).resolve()}"' for f in files)
        script = f'tell application "{app_name}"\nopen {{{paths}}}\nactivate\nend tell'
        try:
            subprocess.run(["osascript", "-e", script], check=True, timeout=120,
                           capture_output=True, text=True)
        except Exception as e:  # Photoshop fermé/verrouillé : l'utilisateur ouvre à la main
            logger.warning("Ouverture Photoshop automatique impossible (%s) — ouvrir les fichiers manuellement : %s", e, files)
            return False
        return True
    logger.warning("Session manuelle en SIMULATION (hors macOS) : corriger directement les fichiers retouchés sur disque.")
    return False
