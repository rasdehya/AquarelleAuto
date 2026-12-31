"""Contrôleur d'état persistant du pipeline (state.json).

Survit à un redémarrage de l'app, y compris « pause en attente de validation »
et « session manuelle en cours ».
"""
import json
import threading
from datetime import datetime, timezone
from pathlib import Path

STEP_NAMES = ["scan", "decoupe", "photoshop", "export", "publication", "mail"]
STEP_LABELS = {
    "scan": "Numérisation", "decoupe": "Découpe", "photoshop": "Retouche Photoshop",
    "export": "Export", "publication": "Publication", "mail": "Mail",
}
EN_ATTENTE, EN_COURS, TERMINE, EN_PAUSE, ECHEC = "en_attente", "en_cours", "termine", "en_pause", "echec"


def now_iso():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def fresh_state():
    return {
        "session_id": None,
        "work_dir": None,
        "date": None,
        "pipeline_status": "idle",  # idle | running | paused_validation | manual | done | abandoned | error
        "manual": False,
        "steps": {n: {"status": EN_ATTENTE, "message": "", "started_at": None, "ended_at": None} for n in STEP_NAMES},
        "artifacts": {"page": None, "images": []},
        "last_test": None,
        "created_at": None,
        "updated_at": None,
    }


class StateStore:
    def __init__(self, project_root, state_file="state.json"):
        self.path = Path(project_root) / state_file
        self.lock = threading.RLock()
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
            # Valider que le work_dir persistant est encore valide (existe et est dans le projet)
            work_dir = self.data.get("work_dir")
            if work_dir:
                work_path = Path(work_dir)
                project_root_path = Path(project_root).resolve()
                try:
                    # Vérifier que le work_dir existe et est dans le projet courant
                    if not work_path.exists() or not work_path.resolve().is_relative_to(project_root_path):
                        # work_dir invalide -> reset complet
                        self.data = fresh_state()
                        self.save()
                    else:
                        merged = fresh_state()
                        merged.update(self.data)
                        self.data = merged
                except (ValueError, OSError):
                    # Erreur de résolution de chemin -> reset
                    self.data = fresh_state()
                    self.save()
            else:
                merged = fresh_state()
                merged.update(self.data)
                self.data = merged
        else:
            self.data = fresh_state()
            self.save()

    def save(self):
        with self.lock:
            self.data["updated_at"] = now_iso()
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            tmp.replace(self.path)

    def snapshot(self):
        with self.lock:
            return json.loads(json.dumps(self.data))

    def start_session(self, session_id, work_dir, date):
        with self.lock:
            self.data = fresh_state()
            self.data.update(session_id=session_id, work_dir=str(work_dir), date=date,
                             pipeline_status="running", created_at=now_iso())
            self.save()

    def set_step(self, name, status, message=""):
        with self.lock:
            st = self.data["steps"][name]
            st["status"] = status
            if message:
                st["message"] = message
            if status == EN_COURS:
                st["started_at"] = now_iso()
            if status in (TERMINE, ECHEC):
                st["ended_at"] = now_iso()
            self.save()

    def set_status(self, status, manual=None):
        with self.lock:
            self.data["pipeline_status"] = status
            if manual is not None:
                self.data["manual"] = manual
            self.save()

    def set_artifacts(self, artifacts):
        with self.lock:
            self.data["artifacts"] = artifacts
            self.save()

    def set_last_test(self, step, status, message):
        with self.lock:
            self.data["last_test"] = {"step": step, "status": status, "message": message, "at": now_iso()}
            self.save()
