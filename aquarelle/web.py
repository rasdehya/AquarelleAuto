"""Interface web locale (0.0.0.0:5000 (configurable)) — 2 écrans décisionnels + Paramètres."""
import threading
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_file, url_for

from .config_store import CATEGORIES
from .imaging import metadata
from .pipeline import Controller
from .state import STEP_LABELS, STEP_NAMES

HERE = Path(__file__).resolve().parent


def create_app(project_root):
    root = Path(project_root)
    app = Flask(__name__, template_folder=str(HERE / "templates"), static_folder=str(HERE / "static"))
    controller = Controller(root)
    app.config["CONTROLLER"] = controller

    def ctrl():
        return app.config["CONTROLLER"]

    def run_bg(fn, *args, **kwargs):
        threading.Thread(target=fn, args=args, kwargs=kwargs, daemon=True).start()

    def media_url(path):
        if not path:
            return None
        rel = Path(path).resolve().relative_to(root.resolve())
        return url_for("media", rel=str(rel))

    def with_manual_status(snap):
        changed = ctrl().manual_changed()
        if changed is not None:  # hors session manuelle : clé absente (rien à surveiller)
            snap["manual_changed"] = changed
        return snap

    @app.get("/media/<path:rel>")
    def media(rel):
        target = (root / rel).resolve()
        allowed_roots = [(root / ctrl().cfg["app"]["work_root"]).resolve(),
                         (root / ctrl().cfg["app"]["archive_root"]).resolve(),
                         (root / "exemples").resolve()]
        if not any(target == r or r in target.parents for r in allowed_roots):
            abort(403)
        if not target.exists():
            abort(404)
        resp = send_file(target)
        resp.headers["Cache-Control"] = "no-store"  # preview relue depuis le disque
        return resp

    @app.get("/")
    def index():
        snap = ctrl().state.snapshot()
        return render_template("index.html", steps=STEP_NAMES, labels=STEP_LABELS, snap=snap)

    @app.get("/preview")
    def preview():
        snap = with_manual_status(ctrl().state.snapshot())
        page_path = snap["artifacts"].get("page")
        # Scan brut : seules les métadonnées de la page sont affichées à côté de l'overlay.
        snap["artifacts"]["page_meta"] = metadata(page_path) if page_path and Path(page_path).exists() else None
        for key in ("contours", "contours_preview"):
            p = snap["artifacts"].get(key)
            snap["artifacts"][key + "_url"] = media_url(p) if p and Path(p).exists() else None
            snap["artifacts"][key + "_meta"] = metadata(p) if p and Path(p).exists() else None
        for img in snap["artifacts"]["images"]:
            img["decoupe_url"] = media_url(img.get("decoupe"))
            img["niveaux_url"] = media_url(img.get("niveaux"))
            img["retouchee_url"] = media_url(img.get("retouchee"))
        return render_template("preview.html", snap=snap)

    @app.get("/parametres")
    def settings():
        cfg = ctrl().cfg
        cats = []
        for cat in CATEGORIES:
            cats.append({"name": cat, "fields": ctrl().cfg_store.schema_for(cat)})
        return render_template("settings.html", categories=cats, last_test=ctrl().state.snapshot().get("last_test"))

    @app.get("/api/status")
    def api_status():
        return jsonify(with_manual_status(ctrl().state.snapshot()))

    @app.post("/api/start")
    def api_start():
        run_bg(ctrl().start_chain)
        return jsonify({"ok": True})

    def manual_block_response():
        snap = ctrl().state.snapshot()
        if snap["pipeline_status"] == "manual" and ctrl().manual_changed() is False:
            return {"ok": False, "error": "Aucune modification détectée dans les images retouchées : enregistrez la correction dans Photoshop avant de valider."}, 400
        return None

    @app.post("/api/validate")
    def api_validate():
        blocked = manual_block_response()
        if blocked:
            return jsonify(blocked[0]), blocked[1]
        run_bg(ctrl().validate_chain)
        return jsonify({"ok": True})

    @app.post("/api/manual")
    def api_manual():
        return jsonify(ctrl().start_manual())

    @app.post("/api/manual-done")
    def api_manual_done():
        snap = ctrl().state.snapshot()
        if snap["pipeline_status"] != "manual":
            return jsonify({"ok": False, "error": "« J'ai corrigé… » n'est disponible qu'en session manuelle."}), 400
        blocked = manual_block_response()
        if blocked:
            return jsonify(blocked[0]), blocked[1]
        run_bg(ctrl().validate_chain, True)
        return jsonify({"ok": True})

    @app.post("/api/abandon")
    def api_abandon():
        return jsonify(ctrl().abandon())

    @app.post("/api/retry/<step>")
    def api_retry(step):
        if step not in STEP_NAMES:
            abort(404)
        run_bg(ctrl().retry_step, step)
        return jsonify({"ok": True})

    @app.post("/api/test/<step>")
    def api_test(step):
        return jsonify(ctrl().test_step(step))

    @app.post("/api/settings/<category>/save")
    def api_settings_save(category):
        if category not in CATEGORIES:
            abort(404)
        try:
            ctrl().cfg_store.update_category(category, request.get_json(force=True) or {})
            ctrl()._reload_cfg()
            return jsonify({"ok": True})
        except ValueError as e:
            return jsonify({"ok": False, "error": str(e)}), 400

    @app.post("/api/settings/<category>/restore")
    def api_settings_restore(category):
        if category not in CATEGORIES:
            abort(404)
        try:
            ctrl().cfg_store.restore_category(category)
            ctrl()._reload_cfg()
            return jsonify({"ok": True})
        except (ValueError, FileNotFoundError) as e:
            return jsonify({"ok": False, "error": str(e)}), 400

    @app.get("/health")
    def health():
        return jsonify({"ok": True})

    return app
