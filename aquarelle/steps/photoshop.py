"""Étape 3 — Retouche Photoshop automatisée.

macOS réel : ExtendScript généré depuis la configuration (scripts/photoshop_retouche.jsx),
exécuté via osascript. Hors Mac / mode simulation : équivalent Pillow, journalisé comme tel.
La session manuelle ouvre Photoshop puis relit les fichiers depuis le disque (voir pipeline).
"""
import platform
import subprocess
from pathlib import Path
from urllib.parse import quote

from PIL import Image

from ..config_store import format_name
from ..imaging import apply_levels, crop_border, resize_to, save

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = REPO_ROOT / "scripts" / "photoshop_retouche.jsx"


def _pillow_retouch(src, out, cfg):
    ps = cfg["photoshop"]
    with Image.open(src) as im:
        im = im.convert("RGB")
        im = resize_to(im, int(ps["target_width_px"]), int(ps["target_height_px"]))
        im = crop_border(im, int(ps["border_crop_px"]))
        im = apply_levels(im, int(ps["levels_input_black"]), int(ps["levels_input_white"]),
                          int(ps["levels_output_black"]), int(ps["levels_output_white"]))
        save(im, out)


def build_extendscript(cfg, files, out_files):
    """Génère le .jsx à partir du modèle du dépôt, valeurs issues de la seule configuration."""
    tpl = TEMPLATE.read_text(encoding="utf-8")
    ps = cfg["photoshop"]
    def js_str(s):
        return str(s).replace("\\", "\\\\").replace('"', '\\"')
    replacements = {
        "__TARGET_WIDTH__": str(int(ps["target_width_px"])),
        "__TARGET_HEIGHT__": str(int(ps["target_height_px"])),
        "__BORDER_CROP__": str(int(ps["border_crop_px"])),
        "__LEVELS_IN_BLACK__": str(int(ps["levels_input_black"])),
        "__LEVELS_IN_WHITE__": str(int(ps["levels_input_white"])),
        "__LEVELS_OUT_BLACK__": str(int(ps["levels_output_black"])),
        "__LEVELS_OUT_WHITE__": str(int(ps["levels_output_white"])),
        "__FILES_JSON__": js_str("|||".join([f"{a}|||{b}" for a, b in zip(files, out_files)])),
    }
    for key, val in replacements.items():
        tpl = tpl.replace(key, val)
    return tpl


def run_photoshop(src_files, cfg, work_dir, date, logger):
    outs = []
    for i, src in enumerate(src_files, start=1):
        outs.append(Path(work_dir) / format_name(cfg["photoshop"]["filename"], date=date, index=i))
    mode = cfg["photoshop"].get("mode", "auto")
    is_mac = platform.system() == "Darwin"
    if mode == "auto" and is_mac:
        jsx = build_extendscript(cfg, [str(Path(f).resolve()) for f in src_files],
                                 [str(o.resolve()) for o in outs])
        jsx_path = Path(work_dir) / "photoshop_retouche.jsx"
        jsx_path.write_text(jsx, encoding="utf-8")
        app_name = cfg["photoshop"].get("app_name", "Adobe Photoshop")
        # Timeouts en couches (skill photoshop-scripting) : sans « with timeout »,
        # AppleScript plafonne le do javascript à ~120 s et renvoie -1712.
        # Ici : budget JS 900 s, timeout AppleScript 900 s, kill Python à 960 s.
        encoded = quote(str(jsx_path), safe="/")
        script = (
            f'tell application "{app_name}"\n'
            "with timeout of 900 seconds\n"
            f"\tdo javascript \"$.evalFile(decodeURI('{encoded}'))\"\n"
            "end timeout\n"
            "end tell"
        )
        logger.info("Photoshop/ExtendScript via osascript (%s)", app_name)
        try:
            subprocess.run(["osascript", "-e", script], check=True, timeout=960,
                           capture_output=True, text=True)
        except subprocess.TimeoutExpired as e:
            raise RuntimeError(
                "Photoshop : script trop long (timeout 900 s dépassé côté AppleScript/Python). "
                "Vérifier qu'aucun dialogue n'est ouvert dans Photoshop sur le Mac."
            ) from e
        except subprocess.CalledProcessError as e:
            raise RuntimeError(
                f"Photoshop a refusé le script (application lancée ? fichier verrouillé ?) : {e.stderr or e.stdout}"
            ) from e
        except FileNotFoundError as e:
            raise RuntimeError("osascript introuvable sur cette machine.") from e
        for o in outs:
            if not o.exists():
                raise RuntimeError(f"Photoshop n'a pas produit le fichier attendu : {o}")
        return outs
    logger.warning("Retouche en mode SIMULATION (équivalent Pillow) — Photoshop réel non utilisé.")
    for src, out in zip(src_files, outs):
        _pillow_retouch(src, out, cfg)
    return outs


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
