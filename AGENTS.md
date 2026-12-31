# AGENTS.md — AquarelleAuto (état vérifié le 2026-12-31)

Complète `README.md` (fonctionnement) et `DECISIONS.md` (historique des choix).
En cas de conflit, ce fichier et le code font foi sur les sections datées de
`DECISIONS.md`.

## État actuel du pipeline
- Scan → découpe `contours` → retouche **locale Pillow** (resize, bords, Niveaux
  par image : image 1 = 80/1,00/240, image 2 = 80/1,00/230, sorties 0/255 ;
  anti-poussière après les Niveaux, défaut `claude_8_nettoyage`, 15 méthodes
  implémentées dans `aquarelle/steps/dust.py`) → **pause Preview** → export →
  publication → mail.
- Adobe Photoshop (l'application) n'est jamais piloté automatiquement : seul
  usage = bouton « Prendre la main dans Photoshop » (`open_manual`). Après
  correction manuelle, validation **bloquée** tant qu'aucune sauvegarde n'est
  détectée sur le disque (`manual_changed`), puis relecture disque obligatoire.
- Aucune publication ni aucun envoi sans clic explicite « Valider ».
  Publication et mail par défaut en mode `preparation` (rien n'est envoyé).

## Mac cible — déploiement (git uniquement)
- Dossier actif : `/Users/bruno/opt/AquarelleAuto` (utilisateur `bruno`,
  `192.168.1.20`, Python 3.9.6, `.venv` avec cv2 4.12 + xphoto vérifiés).
- **Jamais rsync.** `/Users/bruno/opt/ScanAUto/` est un ancien dossier :
  ne pas y déployer, ne pas le supprimer sans accord explicite de l'utilisateur.
- Procédure : `cp config.json /tmp/config.mac.bak-<date>` →
  `git checkout -- config.json` → `git pull` → réappliquer les réglages runtime
  (`scan.mode=test`, `scan.test_image=/Users/bruno/opt/AquarelleAuto/test_page.png`;
  le scanner est débranché — repasser en `auto` seulement quand il est détecté).
- Redémarrage serveur : tuer l'ancien processus d'abord, puis vérifier le vrai
  écoutant avec `lsof -nP -iTCP:5000 -sTCP:LISTEN` (un ancien serveur non tué
  sert l'ancien code indéfiniment). Lancement fiable :
  `cd /Users/bruno/opt/AquarelleAuto && (nohup .venv/bin/python run.py > logs/server.log 2>&1 &)`
  puis écrire le PID dans `logs/server.pid` séparément.
- Après chaque modification de code : lancer un run de test sur le Mac
  (`POST /api/start` via le tunnel), attendre `paused_validation`, vérifier
  `logs/pipeline.log`, et **laisser la Preview en pause** — ne jamais cliquer
  Valider, publier ou envoyer à la place de l'utilisateur.
- Accès depuis le laptop (hors LAN) : tunnel SSH `ProxyJump` via
  `serverfontenay.duckdns.org:7722` vers `127.0.0.1:5000` sur le Mac
  (commande complète et pièges dans `DECISIONS.md`, section connexion à distance).
  URL locale : `http://127.0.0.1:5000`. Le tunnel meurt régulièrement : le vérifier.

## Pièges connus
- `/api/start` sur une session en pause remplace le pointeur `state.json` :
  l'ancienne session reste sur disque (ne rien supprimer sans accord).
- Les prototypes de délimitation validés sur page7 vivent dans `/tmp/opencode/`
  (`step1_carton_ombre.py`, `step2_tranches.py`, `step3_redressement.py`,
  `page7.png`) — **hors git**, perdus si `/tmp` est nettoyé ; ils ne sont pas
  intégrés au `crop.py` livré.
- `state.json` du laptop (dev) est indépendant de celui du Mac : ne pas conclure
  sur l'état du Mac depuis le fichier local.

## Vérification
- Tests : `.venv/bin/python -m unittest tests.test_pipeline -v` → 9/9 OK.
- Lire `README.md` avant toute commande de build/test (règle globale).
