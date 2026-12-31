"""Étape 7 — Envoi des deux images à la liste de diffusion.

Défaut sûr : « preparation » — un fichier .eml (Mail.app / tout client) est
écrit dans le dossier de session, rien n'est envoyé. L'envoi réel Mail.app
(AppleScript) ou SMTP n'a lieu qu'après le clic « Valider » et seulement si
le mode correspondant est configuré. Le mot de passe SMTP ne vit jamais
dans config.json : variable d'environnement MAIL_PASSWORD.
"""
import platform
import smtplib
import subprocess
from email.message import EmailMessage
from pathlib import Path


def read_recipients(cfg, project_root, logger):
    p = Path(cfg["mail"]["recipients_file"])
    if not p.is_absolute():
        p = Path(project_root) / p
    if not p.exists():
        logger.warning("Liste de diffusion introuvable : %s (le brouillon sera créé sans destinataires)", p)
        return []
    return [l.strip() for l in p.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]


def build_message(cfg, exports, date, recipients):
    msg = EmailMessage()
    msg["To"] = ", ".join(recipients)
    msg["Subject"] = cfg["mail"]["subject_template"].replace("{date}", date)
    msg.set_content(cfg["mail"]["body_template"].replace("{date}", date))
    key = cfg["mail"].get("attachment", "social")
    for exp in exports:
        att = Path(exp[key])
        data = att.read_bytes()
        subtype = "png" if att.suffix.lower() == ".png" else "jpeg" if att.suffix.lower() in (".jpg", ".jpeg") else "tiff"
        msg.add_attachment(data, maintype="image", subtype=subtype, filename=att.name)
    return msg


def run_mail(exports, cfg, work_dir, date, project_root, logger, for_test=False):
    mail_cfg = cfg["mail"]
    mode = mail_cfg.get("mode", "preparation")
    recipients = read_recipients(cfg, project_root, logger)
    msg = build_message(cfg, exports, date, recipients)
    out_dir = Path(work_dir) / "mail"
    out_dir.mkdir(parents=True, exist_ok=True)
    eml_path = out_dir / f"{date}_mail.eml"
    eml_path.write_bytes(msg.as_bytes())
    logger.info("Mail %s écrit : %s (%d destinataire(s))", "de test" if for_test else "", eml_path, len(recipients))
    if for_test or mode == "preparation":
        logger.info("Mail en mode préparation : aucun envoi effectué.")
        return str(eml_path)
    if mode == "applescript":
        if platform.system() != "Darwin":
            raise RuntimeError("Mode mail applescript : Mail.app est requis (macOS uniquement).")
        to_list = ", ".join(f'"{r}"' for r in recipients)
        atts = ", ".join(f'(POSIX file "{Path(e[mail_cfg.get("attachment", "social")]).resolve()}")' for e in exports)
        subj = msg["Subject"].replace('"', '\\"')
        body = mail_cfg["body_template"].replace("{date}", date).replace('"', '\\"').replace("\n", "\\n")
        script = (
            'tell application "Mail"\nactivate\n'
            f'set m to make new outgoing message with properties {{subject:"{subj}", content:"{body}", visible:true}}\n'
            f'tell m\nmake new to recipient at end with properties {{address:{to_list}}}\n'
            f'repeat with f in {{{atts}}}\nmake new attachment with properties {{file name:f}}\nend repeat\nend tell\n'
            "send m\nend tell"
        )
        subprocess.run(["osascript", "-e", script], check=True, timeout=180, capture_output=True, text=True)
        logger.info("Mail envoyé via Mail.app à %d destinataire(s).", len(recipients))
        return str(eml_path)
    if mode == "smtp":
        import os
        host, port = mail_cfg.get("smtp_host", ""), int(mail_cfg.get("smtp_port", 587))
        if not host:
            raise RuntimeError("Mail SMTP : serveur non renseigné dans Paramètres > Mail.")
        password = os.environ.get("MAIL_PASSWORD", "")
        if not recipients:
            raise RuntimeError("Mail SMTP : aucun destinataire (liste de diffusion vide ou introuvable).")
        with smtplib.SMTP(host, port, timeout=60) as s:
            s.starttls()
            user = os.environ.get("MAIL_USER", "")
            if user:
                s.login(user, password)
            s.send_message(msg)
        logger.info("Mail envoyé via SMTP %s:%d à %d destinataire(s).", host, port, len(recipients))
        return str(eml_path)
    raise ValueError(f"Mode mail inconnu : {mode}")
