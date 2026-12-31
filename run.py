"""Lancement : python run.py — hôte lu dans config.json (app.host)."""
from pathlib import Path

from aquarelle.config_store import ConfigStore
from aquarelle.web import create_app

ROOT = Path(__file__).resolve().parent

if __name__ == "__main__":
    cfg = ConfigStore(ROOT).data["app"]
    host = cfg.get("host", "127.0.0.1")
    if host not in ("127.0.0.1", "::1", "localhost", "0.0.0.0"):
        raise SystemExit(f"Hôte non autorisé : {host!r} (127.0.0.1 ou 0.0.0.0 uniquement).")
    app = create_app(ROOT)
    shown = "127.0.0.1" if host in ("127.0.0.1", "::1", "localhost") else "0.0.0.0"
    print(f"AquarelleAuto sur http://{shown}:{cfg['port']} (Ctrl+C pour arrêter)")
    if host == "0.0.0.0":
        print("Attention : accessible depuis le réseau local, sans authentification.")
    app.run(host=host, port=int(cfg["port"]), debug=False, threaded=True)
