"""Étape 1 — Numérisation.

macOS réel, par ordre de priorité : 1) la commande configurée (scan.command,
avec {output}) ; 2) ImageCaptureCore via pagescan (sous-processus dédié,
scan_helper.py) — le framework qu'Image Capture utilise, sans GUI ni
autorisation d'accès assistive. Validé sur EPSON Perfection V37/V370.
Partout ailleurs / en mode simulation : page d'exemple générée (tests).
"""
import importlib.util
import platform
import subprocess
import sys
from pathlib import Path

from ..config_store import format_name
from ..imaging import make_sample_page


def run_scan(cfg, work_dir, date, logger):
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    out = work_dir / format_name(cfg["scan"]["page_filename"], date=date)
    mode = cfg["scan"].get("mode", "auto")
    if mode == "auto" and platform.system() == "Darwin":
        command = cfg["scan"].get("command", "").strip()
        if command:
            logger.info("Scan macOS (commande configurée) : %s", command)
            subprocess.run(command.format(output=str(out)), shell=True, check=True, timeout=600)
            if not out.exists():
                raise RuntimeError(f"La commande de scan n'a pas produit le fichier attendu : {out}")
            return out
        if importlib.util.find_spec("pagescan") is None:
            raise RuntimeError(
                "Scan macOS non configuré : installer pneuma-pagescan (pip install pneuma-pagescan) "
                "ou renseigner « Commande de scan » dans Paramètres > Scan, ou passer le mode en simulation."
            )
        # ImageCaptureCore exige le thread principal : scan en sous-processus dédié.
        repo_root = Path(__file__).resolve().parents[2]
        logger.info("Scan macOS via ImageCaptureCore (pagescan), %d dpi…", int(cfg["scan"].get("dpi", 300)))
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "aquarelle.steps.scan_helper", str(out),
                 str(int(cfg["scan"].get("dpi", 300))), cfg["scan"].get("device", "")],
                cwd=str(repo_root), capture_output=True, text=True, timeout=420,
            )
        except subprocess.TimeoutExpired as e:
            raise RuntimeError("Scan macOS : dépassement du délai (420 s) — scanner éteint, bloqué ou sans page ?") from e
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()[-500:]
            raise RuntimeError(f"Échec du scan ImageCaptureCore : {detail}")
        if proc.stdout.strip():
            logger.info("%s", proc.stdout.strip())
        if not out.exists() or out.stat().st_size == 0:
            raise RuntimeError(f"Le scan n'a pas produit le fichier attendu : {out}")
        return out
    if mode == "test":
        # Mode test : utiliser une image brute existante au lieu de scanner
        test_image = cfg["scan"].get("test_image", "").strip()
        if not test_image:
            raise RuntimeError("Mode test : aucun fichier test_image configuré dans scan.test_image")
        test_path = Path(test_image)
        if not test_path.exists():
            raise RuntimeError(f"Mode test : fichier test_image introuvable : {test_path}")
        import shutil
        shutil.copy2(test_path, out)
        logger.info("Scan en mode TEST : copie de l'image brute existante %s", test_path)
        return out

    logger.warning("Scan en mode SIMULATION (génération d'une page d'exemple) — pas de scanner réel.")
    return make_sample_page(out, cfg)
