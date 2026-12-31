"""Étape 6 — Publication Facebook / Instagram.

Défaut sûr : « preparation » — un dossier par session contient, pour chaque
image, le JPEG social et un fichier texte (légende + hashtags) prêts à poster.
Aucune publication automatique par défaut : l'API Meta officielle exige un
compte professionnel et une application validée ; on ne bricole pas d'envoi
fragile. Le mode meta_api lève une erreur claire tant que le branchement
réel n'a pas été configuré et vérifié sur le Mac (voir DECISIONS.md).
Rien ne part sans le clic explicite « Valider » de l'écran Preview.
"""
import os
from pathlib import Path


def run_publication(exports, cfg, work_dir, date, logger, for_test=False):
    pub_cfg = cfg["publication"]
    mode = pub_cfg.get("mode", "preparation")
    out_dir = Path(work_dir) / "publication"
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for i, exp in enumerate(exports, start=1):
        caption = pub_cfg["caption_template"].replace("{date}", date).replace("{index}", str(i))
        hashtags = pub_cfg.get("hashtags", "").strip()
        text = caption + ("\n" + hashtags if hashtags else "") + "\n"
        txt = out_dir / f"{date}_{i}_publication.txt"
        txt.write_text(text + f"\nImage : {exp['social']}\n", encoding="utf-8")
        written.append(str(txt))
    if mode == "preparation":
        logger.info("Publication PRÉPARÉE (aucun envoi) : %s", written)
        return written
    if mode == "meta_api":
        if for_test:
            raise RuntimeError("Test de l'étape Publication : mode meta_api refusé en test (aucun envoi réel pendant un test).")
        token = os.environ.get("META_ACCESS_TOKEN", "")
        page_id = os.environ.get("META_PAGE_ID", "")
        if not token or not page_id:
            raise RuntimeError(
                "Publication meta_api non configurée : compte professionnel + application Meta validée requis "
                "(variables d'environnement META_ACCESS_TOKEN et META_PAGE_ID). "
                "En attendant, utiliser la préparation semi-manuelle."
            )
        raise RuntimeError(
            "Publication meta_api : branchement prêt mais non vérifié sur une vraie application Meta. "
            "Vérification requise sur le Mac avant activation (voir DECISIONS.md)."
        )
    raise ValueError(f"Mode de publication inconnu : {mode}")
