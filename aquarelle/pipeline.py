"""Contrôleur du pipeline : orchestre les étapes indépendantes, persiste l'état,
journalise chaque étape (début, fin, erreur) dans logs/pipeline.log.

Flux : Démarrer (scan→découpe→retouche→PAUSE) puis Valider (export→publication→mail),
ou reprise manuelle Photoshop avec relecture obligatoire des fichiers depuis le disque.
"""
import logging
import threading
from datetime import datetime
from pathlib import Path

from .config_store import ConfigStore, STEP_OF_CATEGORY
from .imaging import make_sample_page, metadata
from .state import ECHEC, EN_ATTENTE, EN_COURS, EN_PAUSE, STEP_NAMES, TERMINE, StateStore
from .steps import crop, export, mail, photoshop, publication, scan


def setup_logger(project_root, cfg):
    log_path = Path(project_root) / cfg["app"].get("log_file", "logs/pipeline.log")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("aquarelle")
    logger.setLevel(logging.INFO)
    for old in logger.handlers[:]:
        old.close()
    logger.handlers.clear()
    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.propagate = False
    return logger


class Controller:
    def __init__(self, project_root):
        self.root = Path(project_root)
        self.cfg_store = ConfigStore(self.root)
        self.cfg = self.cfg_store.reload()
        self.state = StateStore(self.root, self.cfg["app"].get("state_file", "state.json"))
        self.logger = setup_logger(self.root, self.cfg)
        self._run_lock = threading.Lock()

    # -- utilitaires -----------------------------------------------------
    def _reload_cfg(self):
        self.cfg = self.cfg_store.reload()
        return self.cfg

    def _dated_dir(self, base):
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        return self.root / base / stamp, stamp[:10], stamp

    def _fail(self, step, exc):
        self.logger.exception("Échec étape %s : %s", step, exc)
        self.state.set_step(step, ECHEC, str(exc))
        self.state.set_status("error")
        return {"ok": False, "step": step, "error": str(exc)}

    def _artifacts_with_metadata(self, artifacts):
        out = {"page": artifacts.get("page"), "contours": artifacts.get("contours"),
               "contours_preview": artifacts.get("contours_preview"), "images": []}
        for img in artifacts.get("images", []):
            entry = dict(img)
            for key in ("decoupe", "niveaux", "retouchee", "archive", "social"):
                p = img.get(key)
                entry[key + "_meta"] = metadata(p) if p and Path(p).exists() else None
            out["images"].append(entry)
        return out

    # -- chaîne 1 : scan → découpe → retouche → pause --------------------
    def start_chain(self):
        if not self._run_lock.acquire(blocking=False):
            return {"ok": False, "error": "Un pipeline est déjà en cours."}
        try:
            self._reload_cfg()
            work_dir, date, session_id = self._dated_dir(self.cfg["app"]["work_root"])
            work_dir.mkdir(parents=True, exist_ok=True)
            self.state.start_session(session_id, work_dir, date)
            self.logger.info("=== Démarrage session %s (%s) ===", session_id, work_dir)
            artifacts = {"page": None, "images": []}
            try:
                self.state.set_step("scan", EN_COURS)
                page = scan.run_scan(self.cfg, work_dir, date, self.logger)
                artifacts["page"] = str(page)
                self.logger.info("Étape scan terminée : %s", page)
                self.state.set_step("scan", TERMINE)

                self.state.set_step("decoupe", EN_COURS)
                decoupes, crop_info = crop.run_crop_with_info(page, self.cfg, work_dir, date, self.logger)
                artifacts["contours"] = crop_info.get("contours")
                artifacts["contours_preview"] = crop_info.get("contours_preview")
                artifacts["images"] = [
                    {"index": i + 1, "decoupe": str(p),
                     "corners": crop_info.get("corners", [])[i] if i < len(crop_info.get("corners", [])) else None}
                    for i, p in enumerate(decoupes)
                ]
                self.logger.info("Étape découpe terminée : %s", decoupes)
                self.state.set_step("decoupe", TERMINE)

                self.state.set_step("photoshop", EN_COURS)
                retouchees = photoshop.run_photoshop(decoupes, self.cfg, work_dir, date, self.logger)
                niveaux = photoshop.niveaux_paths(self.cfg, work_dir, date, len(decoupes))
                for img, p, npath in zip(artifacts["images"], retouchees, niveaux):
                    img["retouchee"] = str(p)
                    img["niveaux"] = str(npath)
                self.logger.info("Étape retouche terminée : %s", retouchees)
                self.state.set_step("photoshop", TERMINE)
            except Exception as e:
                self.state.set_artifacts(self._artifacts_with_metadata(artifacts))
                step = next(s for s in STEP_NAMES if self.state.snapshot()["steps"][s]["status"] == EN_COURS)
                return self._fail(step, e)
            self.state.set_artifacts(self._artifacts_with_metadata(artifacts))
            self.state.set_step("export", EN_PAUSE, "En attente de validation (écran Preview).")
            self.state.set_status("paused_validation")
            self.logger.info("Pipeline en PAUSE : en attente de validation sur l'écran Preview.")
            return {"ok": True, "status": "paused_validation"}
        finally:
            self._run_lock.release()

    # -- chaîne 2 : (relecture disque si manuel) → export → publication → mail
    def validate_chain(self, from_manual=False):
        if not self._run_lock.acquire(blocking=False):
            return {"ok": False, "error": "Une étape est déjà en cours."}
        try:
            snap = self.state.snapshot()
            if snap["pipeline_status"] not in ("paused_validation", "manual", "error"):
                return {"ok": False, "error": "Aucune session en pause de validation à valider."}
            if from_manual and snap["pipeline_status"] != "manual":
                return {"ok": False, "error": "« J'ai corrigé… » n'est disponible qu'en session manuelle."}
            self._reload_cfg()
            artifacts = snap["artifacts"]
            work_dir = Path(snap["work_dir"])
            date = snap["date"]
            manual_mode = from_manual or snap["pipeline_status"] == "manual"
            if manual_mode:
                try:
                    decisions = self._changed_files(artifacts)
                    if decisions and all(d is False for d in decisions):
                        msg = ("Aucune modification détectée dans les images retouchées : "
                               "enregistrez la correction dans Photoshop avant de valider.")
                        self.logger.warning("%s", msg)
                        return {"ok": False, "error": msg}
                    if any(d is None for d in decisions):
                        self.logger.warning("Empreinte de référence manquante pour une image — validation non bloquée.")
                    self._reload_from_disk(artifacts)  # consigne critique, voir plus bas
                except Exception as e:
                    self.logger.error("Relecture disque après correction manuelle impossible : %s", e)
                    return {"ok": False, "error": str(e)}
            exports = []
            try:
                self.state.set_step("export", EN_COURS)
                archive_root = self.root / self.cfg["app"]["archive_root"] / date
                retouchees = [Path(i["retouchee"]) for i in artifacts["images"]]
                exports = export.run_export(retouchees, self.cfg, archive_root, date, self.logger)
                for img, exp in zip(artifacts["images"], exports):
                    img.update(exp)
                self.state.set_step("export", TERMINE)

                self.state.set_step("publication", EN_COURS)
                publication.run_publication(exports, self.cfg, work_dir, date, self.logger)
                self.state.set_step("publication", TERMINE)

                self.state.set_step("mail", EN_COURS)
                mail.run_mail(exports, self.cfg, work_dir, date, self.root, self.logger)
                self.state.set_step("mail", TERMINE)
            except Exception as e:
                self.state.set_artifacts(self._artifacts_with_metadata(artifacts))
                step = next(s for s in ("export", "publication", "mail")
                            if self.state.snapshot()["steps"][s]["status"] == EN_COURS)
                return self._fail(step, e)
            self.state.set_artifacts(self._artifacts_with_metadata(artifacts))
            self.state.set_status("done", manual=False)
            self.logger.info("Pipeline terminé pour la session %s.", snap["session_id"])
            return {"ok": True, "status": "done"}
        finally:
            self._run_lock.release()

    def _changed_files(self, artifacts):
        """True/False par image retouchée : fichier modifié depuis les métadonnées
        stockées (sha256 relu du disque comparé à celui d'avant correction) ;
        None si pas d'empreinte de référence (impossible de comparer).
        Un fichier manquant compte comme modifié."""
        results = []
        for img in artifacts["images"]:
            p = Path(img["retouchee"])
            if not p.exists():
                results.append(True)
                continue
            old = img.get("retouchee_meta") or {}
            if not old.get("sha256"):
                results.append(None)
                continue
            results.append(metadata(p)["sha256"] != old["sha256"])
        return results

    def manual_changed(self):
        """En session manuelle : True si au moins une image a été enregistrée depuis
        le disque (sinon False) ; None hors session manuelle."""
        snap = self.state.snapshot()
        if snap["pipeline_status"] != "manual":
            return None
        decisions = self._changed_files(snap["artifacts"])
        return any(d is not False for d in decisions)

    def _reload_from_disk(self, artifacts):
        """Recharge les fichiers retouchés DEPUIS LE DISQUE après correction manuelle.

        Ne réutilise jamais les métadonnées en mémoire d'avant la retouche :
        dimensions, taille et empreinte sont relues, et tout écart est journalisé.
        """
        self.logger.info("Relecture des fichiers retouchés depuis le disque (session manuelle)…")
        for img in artifacts["images"]:
            p = Path(img["retouchee"])
            if not p.exists():
                raise FileNotFoundError(f"Fichier retouché introuvable après correction manuelle : {p}")
            old = img.get("retouchee_meta") or {}
            new = metadata(p)
            img["retouchee_meta"] = new
            self.logger.info(
                "Rechargé %s : %dx%d, %d octets, sha256 %s… (avant : %s octets, sha256 %s…)",
                p.name, new["width"], new["height"], new["size_bytes"], new["sha256"][:12],
                old.get("size_bytes"), str(old.get("sha256"))[:12],
            )
            if old.get("sha256") and old["sha256"] == new["sha256"]:
                self.logger.warning("Le fichier %s est inchangé depuis la retouche automatique.", p.name)

    def start_manual(self):
        snap = self.state.snapshot()
        if snap["pipeline_status"] != "paused_validation":
            return {"ok": False, "error": "La session manuelle démarre depuis l'écran Preview, en pause de validation."}
        files = [i["retouchee"] for i in snap["artifacts"]["images"]]
        opened = photoshop.open_manual(files, self._reload_cfg(), self.logger)
        self.state.set_status("manual", manual=True)
        self.state.set_step("photoshop", EN_PAUSE, "Session manuelle en cours dans Photoshop.")
        self.logger.info("Session manuelle en cours (ouverture Photoshop : %s). Aucun timeout.", opened)
        return {"ok": True, "status": "manual"}

    def abandon(self):
        self.state.set_status("abandoned", manual=False)
        for name in STEP_NAMES:
            st = self.state.snapshot()["steps"][name]
            if st["status"] == EN_COURS:
                self.state.set_step(name, EN_ATTENTE)
        self.logger.info("Session abandonnée : rien publié ni envoyé, fichiers conservés dans %s.",
                         self.state.snapshot().get("work_dir"))
        return {"ok": True, "status": "abandoned"}

    # -- reprise d'une étape seule (après échec) --------------------------
    def retry_step(self, step):
        snap = self.state.snapshot()
        if snap["pipeline_status"] == "running":
            return {"ok": False, "error": "Pipeline en cours."}
        if step in ("scan", "decoupe", "photoshop"):
            self.logger.info("Relance de l'étape seule : %s", step)
            result = self.start_chain()
            return result
        if snap["pipeline_status"] not in ("paused_validation", "manual", "error"):
            return {"ok": False, "error": "Aucune session à reprendre de l'étape export."}
        # export/publication/mail : ne rater que les étapes à partir de celle en échec
        if step == "export" or snap["steps"]["export"]["status"] == ECHEC:
            return self.validate_chain()
        exports = [{"archive": i["archive"], "social": i["social"]} for i in snap["artifacts"]["images"]]
        if not all(e["archive"] and e["social"] for e in exports):
            return {"ok": False, "error": "Exports absents : relancer l'étape export."}
        work_dir, date = Path(snap["work_dir"]), snap["date"]
        try:
            if step in ("publication", "mail") and snap["steps"]["publication"]["status"] == ECHEC:
                self.state.set_step("publication", EN_COURS)
                publication.run_publication(exports, self._reload_cfg(), work_dir, date, self.logger)
                self.state.set_step("publication", TERMINE)
            if step == "mail" or snap["steps"]["mail"]["status"] == ECHEC:
                self.state.set_step("mail", EN_COURS)
                mail.run_mail(exports, self._reload_cfg(), work_dir, date, self.root, self.logger)
                self.state.set_step("mail", TERMINE)
            self.state.set_status("done")
            return {"ok": True, "status": "done"}
        except Exception as e:
            return self._fail(step, e)

    # -- « Tester cette étape » sur fichier d'exemple ---------------------
    def test_step(self, step):
        if step not in STEP_NAMES:
            return {"ok": False, "error": f"Étape inconnue : {step}"}
        self._reload_cfg()
        ex_dir = self.root / "exemples"
        ex_dir.mkdir(parents=True, exist_ok=True)
        date = datetime.now().strftime("%Y-%m-%d")
        self.logger.info("Test de l'étape seule : %s (fichier d'exemple)", step)
        try:
            page = ex_dir / "exemple_page.png"
            if step == "scan":
                make_sample_page(page, self.cfg)
                msg = f"Page d'exemple générée : {page}"
            elif step == "decoupe":
                if not page.exists():
                    make_sample_page(page, self.cfg)
                outs = crop.run_crop(page, self.cfg, ex_dir, date, self.logger)
                msg = "Découpes d'exemple : " + ", ".join(str(o) for o in outs)
            elif step == "photoshop":
                if not page.exists():
                    make_sample_page(page, self.cfg)
                dec = crop.run_crop(page, self.cfg, ex_dir, date, self.logger)
                outs = photoshop.run_photoshop(dec, self.cfg, ex_dir, date, self.logger)
                msg = "Retouches d'exemple : " + ", ".join(str(o) for o in outs)
            elif step == "export":
                ret = self._exemple_retouchees(ex_dir, date)
                outs = export.run_export(ret, self.cfg, self.root / "archives" / date, date, self.logger)
                msg = "Exports d'exemple : " + ", ".join(o["social"] for o in outs)
            elif step == "publication":
                ret = self._exemple_retouchees(ex_dir, date)
                outs = [e["social"] for e in export.run_export(ret, self.cfg, self.root / "archives" / date, date, self.logger)]
                exports = [{"social": s, "archive": s} for s in outs]
                written = publication.run_publication(exports, self.cfg, ex_dir, date, self.logger, for_test=True)
                msg = "Publications préparées (test, aucun envoi) : " + ", ".join(written)
            else:  # mail
                ret = self._exemple_retouchees(ex_dir, date)
                exports = export.run_export(ret, self.cfg, self.root / "archives" / date, date, self.logger)
                eml = mail.run_mail(exports, self.cfg, ex_dir, date, self.root, self.logger, for_test=True)
                msg = f"Brouillon mail de test créé (aucun envoi) : {eml}"
            self.logger.info("Test étape %s OK : %s", step, msg)
            self.state.set_last_test(step, TERMINE, msg)
            return {"ok": True, "message": msg}
        except Exception as e:
            self.logger.exception("Échec du test de l'étape %s", step)
            self.state.set_last_test(step, ECHEC, str(e))
            return {"ok": False, "error": str(e)}

    def _exemple_retouchees(self, ex_dir, date):
        page = ex_dir / "exemple_page.png"
        if not page.exists():
            make_sample_page(page, self.cfg)
        dec = crop.run_crop(page, self.cfg, ex_dir, date, self.logger)
        return photoshop.run_photoshop(dec, self.cfg, ex_dir, date, self.logger)

    def test_category(self, category):
        return self.test_step(STEP_OF_CATEGORY[category])
