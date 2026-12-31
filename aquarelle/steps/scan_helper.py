"""Helper macOS de scan, exécuté en sous-processus (thread principal requis par ImageCaptureCore).

Usage : python -m aquarelle.steps.scan_helper <fichier_sortie.png> <dpi> [filtre_nom_scanner]

Utilise le framework ImageCaptureCore (celui d'Image Capture) via le paquet
pneuma-pagescan : balayage à plat (flatbed), transfert fichier, PNG.
"""
import shutil
import sys
from pathlib import Path


def main(argv):
    if len(argv) < 3:
        print("usage: scan_helper <output.png> <dpi> [device substring]", file=sys.stderr)
        return 2
    out = Path(argv[1])
    dpi = int(argv[2])
    wanted = argv[3] if len(argv) > 3 else ""
    try:
        import pagescan
    except ImportError as e:
        print(f"pagescan (pneuma-pagescan) non installé : {e}", file=sys.stderr)
        return 2
    scanners = [d for d in pagescan.list_scanners() if not wanted or wanted.lower() in d.name.lower()]
    if not scanners:
        print(f"Aucun scanner trouvé (filtre={wanted!r}). Scanners visibles : "
              f"{[d.name for d in pagescan.list_scanners()]}", file=sys.stderr)
        return 2
    dev = scanners[0]
    print(f"Scanner sélectionné : {dev.name} ({dev.id})")
    result = pagescan.scan(dev.id, source="flatbed", dpi=dpi, color="color", timeout=300)
    if not result.pages:
        print("Aucune page reçue du scanner.", file=sys.stderr)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = out.parent / ".scan_tmp"
    paths = pagescan.save(result.pages, str(tmp_dir), format="png", prefix="page")
    if out.exists():
        out.unlink()
    shutil.move(str(paths[0]), str(out))
    shutil.rmtree(tmp_dir, ignore_errors=True)
    print(f"Page scannée : {out} ({result.pages[0].width}x{result.pages[0].height})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
