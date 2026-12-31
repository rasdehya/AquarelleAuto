# Décisions techniques — options envisagées et refusées

## État actuel (vérifié le 2026-12-31, fait foi sur les sections datées ci-dessous)
- Pipeline : scan (ImageCaptureCore/pagescan, ou modes simulation/test) → découpe
  `contours` → retouche **locale Pillow** (resize, bords, Niveaux par image,
  anti-poussière `claude_8_nettoyage`) → pause Preview → export → publication → mail.
  Adobe Photoshop n'est utilisé que pour la reprise manuelle depuis la Preview.
  Voir `AGENTS.md` du projet pour la procédure de déploiement Mac et les pièges.
- Déploiement Mac : **git uniquement** (`git clone`/`git pull`), jamais rsync ;
  dossier actif `/Users/bruno/opt/AquarelleAuto` (`ScanAUto/` = ancien dossier,
  ne pas y toucher). Scanner EPSON débranché : tests en mode test
  (`test_page.png` sur le Mac) ; retour en `auto` seulement quand il est détecté.
- Aucune validation/publication/envoi sans clic explicite « Valider ».

## Cadrage confirmé avec l'utilisateur
- Toutes les valeurs réglables dans l'écran Paramètres ont des **valeurs par défaut
  dans `config.json`** (coordonnées de découpe, redimensionnement 1600 px,
  nettoyage des bords 12 px, Niveaux par image 80/1,00/240 et 80/1,00/230,
  anti-poussière, JPEG 90, etc.) ; le code ne contient aucune valeur métier en
  dur, il ne lit que `config.json` (restauration des défauts via
  `config.defaults.json`, copie d'origine jamais modifiée par l'interface).
- Priorité donnée à la structure, à la logique et au fonctionnement testable ici.

## Choix retenus
- **Python + Flask + Pillow**, front-end JavaScript vanilla (aucun build).
  Serveur sur `0.0.0.0:5000` sur demande explicite (voir tableau ci-dessous).
- **JSON** pour la configuration (bibliothèque standard, pas de dépendance YAML).
- **Étapes en modules indépendants** (`aquarelle/steps/`) orchestrées par un
  contrôleur d'état (`pipeline.py`) persistant dans `state.json`
  (la pause de validation et la session manuelle survivent à un redémarrage).
- Journalisation complète dans `logs/pipeline.log` (début, fin, erreur de chaque étape).

## Options refusées
| Option envisagée | Raison du refus |
|---|---|
| Swift / code natif macOS | Exclu par le cahier des charges : Python + web portable. |
| FastAPI | Une seule page locale mono-utilisateur : Flask suffit, moins de surface. |
| HTMX / framework front | JavaScript vanilla + `fetch` couvre le polling d'état ; rien à builder. |
| Publication Facebook/Instagram automatique par défaut | L'API Meta officielle exige un compte professionnel et une application validée par Meta. Aucun bricolage fragile (automatisation du navigateur, identifiants en clair) : le mode par défaut est la **préparation semi-manuelle** (JPEG + légende prêts à poster). Le mode `meta_api` lève une erreur claire tant qu'il n'a pas été configuré/vérifié sur le Mac. |
| Envoi de mail réel par défaut | Mode par défaut `preparation` : un brouillon `.eml` est écrit dans le dossier de session, les pièces jointes vérifiables, rien n'est envoyé. |
| Secrets (mots de passe/tokens) dans `config.json` | Interdit : variables d'environnement uniquement (`MAIL_PASSWORD`, `MAIL_USER`, `META_ACCESS_TOKEN`, `META_PAGE_ID`). |
| Commande Image Capture inventée dans le code | Écarté : le scan réel passe par ImageCaptureCore (`pneuma-pagescan`), validé sur EPSON V37/V370. Une commande personnalisée (`scan.command`, `{output}`) reste possible dans Paramètres et prioritaire si renseignée. |
| Réutiliser les fichiers retouchés en mémoire après correction manuelle | Refusé explicitement : après « J'ai corrigé dans Photoshop… », les fichiers sont **relus depuis le disque** (dimensions, taille, empreinte) — vérifié par test automatisé. |
| Écoute limitée à 127.0.0.1 | **Écarté sur demande explicite de l'utilisateur (2026-12-30)** : `app.host = 0.0.0.0` dans `config.json`, pour accéder à l'app depuis le réseau local. Conséquence assumée : l'application n'a pas d'authentification, tout poste du LAN peut ouvrir les écrans, lancer les étapes et modifier les paramètres — à réserver à un réseau de confiance. `run.py` refuse toujours tout autre hôte que `127.0.0.1`/`0.0.0.0` et affiche un avertissement explicite. |

## Points vérifiés sur le Mac cible (192.168.1.20, utilisateur `bruno`)
Relevé en lecture seule par SSH le 2026-12-30 :
- **macOS 13.7.8** (build 22H730), Intel (`x86_64`), iMac « iMac-de-Bruno ».
- **Photoshop 2022 (version 23.5.1)** → `photoshop.app_name` réglé sur
  « Adobe Photoshop 2022 » dans `config.json`.
- **Python** : seul `/usr/bin/python3` 3.9.6 (outils CLT, pip 3 21.2.4) ; ni autre
  Python, ni Homebrew. Le code évite toute syntaxe ≥ 3.10 ; les versions pip
  compatibles Python 3.9 sont installées dans le `.venv` du Mac (Flask, Pillow,
  numpy, opencv-contrib 4.12 vérifié avec `xphoto`).
- **Scan** : aucun binaire `imagcapture` dans le PATH ni `/usr/bin`/`/usr/sbin`
  (seul `screencapture` est présent) ; Image Capture.app est bien installée
  (`/System/Applications`). Pilotes ICA présents : Canon IJScanner2/4/6, EPSON Scanner.
- **Scanners configurés** : la liste des imprimantes/scanners de macOS était **vide**
  au relevé du 2026-12-30 ; l'EPSON V37/V370 a ensuite été détectée via
  ImageCaptureCore et un scan réel validé. Depuis le 2026-12-31, le scanner est
  **débranché/non détecté** : chaîne vérifiée en mode test (voir en-tête).

Points résolus sur place :
1. ~~Niveaux du ExtendScript~~ **Supprimé le 2026-12-31** : le script
   `scripts/photoshop_retouche.jsx` et tout pilotage automatique d'Adobe
   Photoshop ont été retirés ; les Niveaux sont en Pillow local
   (`apply_levels`, par image). Ne plus chercher de fichier `.jsx` dans le dépôt.
2. ~~Moyen réel de déclencher le scan~~ **Résolu le 2026-12-30** : pas de
   binaire `imagcapture` sur la machine et GUI scripting d'Image Capture bloqué
   (`osascript` sans accès assistive, -1728 ; voie aussi fragile). Le scan passe
   par **ImageCaptureCore via `pneuma-pagescan`** (même framework qu'Image
   Capture), en sous-processus (thread principal requis sous macOS) :
   EPSON Perfection V37/V370 détectée en flatbed, scan physique validé
   (2550×3510 px à 300 DPI, contenu réel), puis chaîne complète
   scan→découpe→retouche exécutée de bout en bout jusqu'à la pause Preview.
   Écart assumé : résolution issue de la configuration, pas des défauts GUI
   d'Image Capture. `scan.command` reste prioritaire si renseignée.
3. Coordonnées de découpe par défaut et dimensions de page (2550×3510 px @300 dpi)
   réglées dans Paramètres ; la détection `contours` reste le mode par défaut.

## Connexion à distance — passerelle SSH (travail hors du réseau local)

Le laptop de développement est **hors du réseau local** du Mac : accès direct
(`ssh bruno@192.168.1.20`, HTTP LAN) → `No route to host`. Le chemin validé le
2026-12-30 passe par la passerelle (`serverfontenay.duckdns.org`), en deux sauts :

1. Laptop → passerelle :
   `ssh -p 7722 remi@serverfontenay.duckdns.org`
   (clé du laptop : `~/.ssh/id_ed25519`, `IdentitiesOnly=yes`).
2. Passerelle → Mac (depuis une session sur la passerelle) :
   `ssh -o IdentitiesOnly=yes -i ~/.ssh/laptop/id_ed25519 bruno@192.168.1.20`
   (la clé `laptop` vit **sur la passerelle**, chez `remi`).

Accès navigateur par redirection de port (tunnel SSH détaché, lancé depuis le
laptop, port local **5000**). La forme qui tient est le saut complet
`ProxyJump` — le HTTP est alors servi en **localhost sur le Mac**, pas en TCP
direct passerelle→Mac:5000 :

```bash
nohup ssh -N -o IdentitiesOnly=yes -i ~/.ssh/id_ed25519 \
  -o ServerAliveInterval=10 -o ServerAliveCountMax=6 -o TCPKeepAlive=yes \
  -o ExitOnForwardFailure=yes -o ConnectTimeout=20 \
  -o ProxyJump="remi@serverfontenay.duckdns.org:7722" \
  -L 5000:127.0.0.1:5000 bruno@192.168.1.20 \
  > /tmp/opencode/tunnel5000.log 2>&1 &
echo $! > /tmp/opencode/tunnel5000.pid
```

Puis ouvrir `http://127.0.0.1:5000` dans le navigateur du laptop
(chaîne : `laptop:5000 ← tunnel SSH → passerelle:7722 → SSH Mac:22 →
127.0.0.1:5000 sur le Mac` ; le tunnel n’écoute qu’en `127.0.0.1` sur le laptop).
La forme directe (`-L 5000:192.168.1.20:5000` jusqu’à la passerelle) a paru
rapide puis est devenue intermittente le 2026-12-30 : ping passerelle→Mac
~208 ms, `curl passerelle→Mac:5000` tantôt timeout (10 s) tantôt OK, tunnels
directs perdant leurs canaux après 1-3 min, alors que le SSH passerelle→Mac
et le `/health` en localhost sur le Mac répondaient à chaque essai frais.
Contrepartie du `ProxyJump` : lent sur les grosses images (page brute de
13,4 Mo mesurée en 41 s le 2026-12-30, mais complète ; `/health` et
`/preview` en ~0,3-3,5 s). Le navigateur peut donc sembler mouliner pendant
le chargement des images de la Preview : attendre la fin avant de retenter.
Ne pas lancer le tunnel avec l’outil d’arrière-plan à délai court : il l’a
coupé après 30 s ; `nohup … &` ci-dessus est la forme qui persiste.
Le PID et le journal sont éphémères (`/tmp/opencode/tunnel5000.pid|.log`) :
vérifier, ne pas présumer.

Déploiement sur le Mac : **git uniquement** (`git clone`/`git pull` dans
`/Users/bruno/opt/AquarelleAuto`), **jamais rsync** (l'ancien
`/Users/bruno/opt/ScanAUto/` est un dossier périmé : ne pas y déployer, ne pas
le supprimer sans accord explicite). Le `config.json` du Mac porte des réglages
runtime (mode test) : avant pull, sauvegarder (`cp config.json
/tmp/config.mac.bak-<date>`), `git checkout -- config.json`, `git pull`,
réappliquer les réglages runtime. Après redémarrage du serveur, **vérifier le
vrai processus** (`lsof -nP -iTCP:5000 -sTCP:LISTEN`) : un ancien serveur non
tué continue de servir l'ancien code. SSH depuis le laptop en un saut logique
via `ProxyJump` (clé du laptop acceptée par le Mac, validé le 2026-12-30) :

```bash
ssh -o IdentitiesOnly=yes -i ~/.ssh/id_ed25519 \
  -o ProxyJump="remi@serverfontenay.duckdns.org:7722" bruno@192.168.1.20
```

Vérification après (re)lancement du tunnel — toujours la tester complète, pas
un seul `/health` (un premier tunnel a paru bon puis perdu ses canaux :
`channel … open failed: connect failed: Connection timed out` dans
`tunnel5000.log`, navigateur qui mouline) :

```bash
curl -s http://127.0.0.1:5000/health   # {"ok":true}
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:5000/preview  # 200
# + charger les images /media/... de la Preview jusqu'au bout (en ProxyJump,
# la page brute de 13,4 Mo a pris 41 s le 2026-12-30 : lent ne veut pas dire bloqué)
```

Le keepalive à 10 s compte : avec 30 s, un tunnel a perdu ses canaux après
~2 min malgré un processus vivant (observé le 2026-12-30 ; à 10 s, stable
après 45 s d’attente vérifiées). Si le navigateur mouline : regarder `tunnel5000.log` ; en cas de
`Connection timed out` sur les canaux, tuer le tunnel
(`kill "$(cat /tmp/opencode/tunnel5000.pid)"`), le relancer comme ci-dessus,
puis Ctrl+F5 dans le navigateur. Un SSH frais passerelle→Mac qui répond
(`hostname` + `/health` sur le Mac) avec un tunnel local muet désigne le
tunnel, pas le Mac. Aucun secret ne figure ici : uniquement adresses, ports
et chemins de clés.

## État au 31 décembre 2026 — délimitation refaite sur page7, filtres gardés

Reprise complète de la délimitation sur le seul scan réel `page7`
(session Mac `2026-12-30_135539`), par étapes validées au visuel avec
l’utilisateur. **Ces prototypes ne sont pas encore intégrés** dans
`aquarelle/steps/crop.py` (qui contient la logique contour précédente,
avec overlay) ; ils sont conservés dans `/tmp/opencode/` :

- **Étape 1 — carton + ombre** : fond = plateau récent du balayage (moyenne
  des derniers segments encore “fond”, ré-ancrée à chaque segment de fond),
  balayage continu bas→haut par colonne. La moyenne globale unique de la
  tranche droite de 1 cm a été mesurée insuffisante (teinte du fond variable
  selon la position : faux déclenchements ~100 px sous le carton 2).
  Médianes retenues : bas carton 2 y=3110, haut carton 2 y=1800, bas carton 1 y=1740.
- **Étape 2 — ombre franche retirée** : tranches parallèles de 5 px depuis le
  bord extérieur, ombre = tranche à >15 % de pixels sombres (<170), arrêt à la
  première tranche propre (≤10 %), entrée dans l’ombre exigée dans les
  40 premiers px (sinon bord inchangé — sinon le dessin lui-même, sombre,
  serait pris pour de l’ombre). Bas carton 1 : 1740→1700 ; bas carton 2 : 3110→3080.
- **Étape 3 — premier papier franc + redressement** : arrêts par tranches de
  5 px (plateau clair stable), droites ajustées par bord, quadrilatère
  redressé par carton (`step3_redressement.py`, **version gardée telle
  quelle**, réajustement ultérieur possible : pente du haut du carton 2
  encore imparfaite, dessin non coupé). Haut/gauche du carton 1 toujours au
  cadre du scan (nettoyage du cadre : étape ultérieure).

**Anti-poussière — variantes toutes conservées, défaut réglable** :
comparatif numéroté sur le dessin 1 après Niveaux (original encadré noir n°1 ;
mes variantes Pillow/OpenCV/inpainting n°2-6 ; Claude n°7 `1_auto` et n°8
`scipt_nettoyage` du dossier `claude/` ; variantes **7a/7b/7c** et **8a/8b/8c**,
plus **8d** protection élargie). Mesures : la détection morphologique de
Claude (blackhat multi-échelle + exclusion des traits) protège le texte
4-5× mieux que mes méthodes par pixel (n°8 : texte modifié 0,08 %).
`claude/3_grosses.py` (ShiftMap par composante) est inutilisable sur un
masque automatique (bloqué >9 min sur des milliers de composantes : tué) —
conçu pour un petit masque peint à la main. `claude/2_double_scan.py`
(exige un second scan tourné à 180°) non lancé : pas de second scan.
Le réglage **« Filtre anti-poussière par défaut »** existe dans Paramètres
(`photoshop.filtre_poussiere`, défaut `claude_8_nettoyage`) — **le moteur
depuis intégré au pipeline** (voir « Mise à jour 2026-12-31 (3) » ci-dessous). `requirements.txt` ajoute
`numpy` + `opencv-contrib-python-headless` (variantes Claude) : compatibilité
Python 3.9 du Mac vérifiée (cv2 4.12.0 + `xphoto`), moteur intégré depuis.

**Étapes suivantes décidées le 2026-12-31 — statut au 2026-12-31** :
1) Niveaux par dessin réglables en Paramètres (80/1,00/240 et 80/1,00/230) :
**fait**. 2) Anti-poussière branché après les Niveaux : **fait** (voir mise à
jour (3)). 3) Aperçu du redimensionnement puis pause « main dans Photoshop »
**avant** le resize (21×14 cm, 360 dpi) : **non retenu tel quel** — la reprise
manuelle existe après la retouche complète, avec détection de sauvegarde et
relecture disque (voir mise à jour (4)) ; pas d'aperçu 21×14 cm implémenté.
4) Resize et 5) nettoyage des bords : intégrés à la retouche locale Pillow.
Le code de délimitation gardé (prototype étape 3) reste **non intégré** au
`crop.py` livré (qui utilise la détection `contours`).

## Mise à jour 2026-12-31 — Photoshop n'est plus en automatique ; scan en standby
- **Retouche automatique = Python local (Pillow) uniquement** : redimensionnement,
  nettoyage des bords, niveaux. Le chemin ExtendScript/osascript vers Adobe
  Photoshop est **supprimé** (`scripts/photoshop_retouche.jsx` retiré, branche
  `mode=auto` macOS de `run_photoshop` supprimée). Photoshop (l'application)
  n'intervient que via le bouton « Prendre la main dans Photoshop » de la Preview
  (`open_manual`), la relecture des fichiers depuis le disque à la validation
  restant inchangée. `photoshop.mode` (alors `local`, sélection unique) a depuis
  été **supprimé entièrement** (voir mise à jour (4)) ; `photoshop.app_name` ne
  sert plus qu'à l'ouverture manuelle.
- **Scan en standby** : scanner EPSON non détecté par macOS depuis le
  2026-12-31 ; la chaîne est vérifiée en **mode test** (`scan.mode=test`,
  `scan.test_image` = copie de la page brute, conduite par Paramètres) — le
  mode est sélectionnable dans Paramètres (`auto | simulation | test`), plus
  besoin d'éditer `config.json` à la main. Retour en mode `auto` seulement
  lorsque le scanner est rebranché et détecté (ImageCaptureCore).

## Mise à jour 2026-12-31 (2) — Niveaux réglables par image (dessin 1 / dessin 2)
- Le jeu de niveaux global (`levels_input_black/white`, partagé par les deux cartes)
  est remplacé par **deux jeux par image** : `levels_1_input_black` / `levels_1_gamma` /
  `levels_1_input_white` et idem `_2_*`, exposés dans Paramètres (« Niveaux image 1/2 »).
  Gamma ajouté au filtre Niveaux (1,00 = neutre), réglable par image.
- Valeurs retenues (retouche locale Pillow, sans Photoshop) : **image 1 : 80 / 1,00 / 240 ;
  image 2 : 80 / 1,00 / 230**. Sortie partagée inchangée (`levels_output_black/white` = 0/255).
- Demande utilisateur (2026-12-31) ; correspond aux défauts « dessin 1 / dessin 2 »
  consignés le 2026-12-30. Anti-poussière toujours pas branché.

## Mise à jour 2026-12-31 (3) — Anti-poussière intégrée + Preview « toutes les étapes »
- Le **moteur anti-poussière est branché** dans la retouche : `aquarelle/steps/dust.py`
  (nouveau), appliqué **après les Niveaux, sur l'image redimensionnée**. Toutes les
  méthodes exposées dans Paramètres sont implémentées (aucune option muette) :
  claude_7_auto / 7a_k3 / 7b_k8 / 7c_noyau13 (port fidèle de `claude/1_auto.py`) ;
  claude_8_nettoyage / 8a_seuils_haut (28/24/21) / 8b_seuils_bas (15/13/11) /
  8c_aires_elargies (minuscules 2-15, petites 16-80, moyennes 81-220, protection >220) /
  8d_protection21 (dilatation de protection 21 px) — port de `scipt_nettoyage.py`
  (FSR `xphoto` pour les moyennes : pour `xphoto.inpaint`, 0 = pixel à reconstruire,
  ≠0 = valide — comportement vérifié dans la doc OpenCV) ; pillow_med3_s25 /
  pillow_med5_s40 / cv_median5_s25 / cv_nlm_h10 / inpaint_compact_s60 (prototypes n°2-6,
  définitions reprises de `run_comparaison.py`) ; aucun.
- Intermédiaires **conservés dans le dossier de session** : `{date}_{i}_niveaux.png`
  (après redimensionnement + bords + Niveaux, avant anti-poussière ; nom réglable via
  `photoshop.niveaux_filename`) et `{date}_{i}_retouchee.png` (finale). La Preview
  affiche désormais : **scan brut avec overlay (réduit pour l'écran), découpée, après
  niveaux, après anti-poussière** — plus d'aperçu retiré.
- Overlay : une version réduite JPEG (max 1400 px, q85) `{date}_contours_preview.jpg`
  est générée en plus de `{date}_contours.png` (pleine résolution conservée).
- Dépendance Mac (Python 3.9) : opencv-contrib-python-headless requis pour les
  variantes Claude/FSR — compatibilité 3.9 vérifiée sur le Mac (cv2 4.12.0).
- Tests 9/9 OK (dont blocage/déblocage de la validation manuelle).

## Mise à jour 2026-12-31 (4) — Reprise manuelle : détection de sauvegarde + blocage ; nettoyage
- Session manuelle : l'état « manual » expose `manual_changed` (via `/api/status` et
  l'écran Preview), calculé en direct (sha256 des images retouchées relus du disque
  vs métadonnées stockées ; fichier manquant = modifié, empreinte absente = pas de blocage).
  La Preview rafraîchit automatiquement à la sauvegarde, le bandeau indique
  « Sauvegarde détectée » et le bouton « J'ai corrigé… » ne s'active qu'à ce moment.
- Blocage côté serveur : sans modification détectée, `validate_chain` (manuel) et
  `/api/manual-done` / `/api/validate` refusent la validation et l'état reste en
  session manuelle (plus de simple avertissement journalisé puis export quand même).
  Une correction enregistrée dans Photoshop par-dessus les mêmes fichiers suffit
  pour débloquer. En session manuelle, « Valider » adopte le même comportement.
- Nettoyage du code mort lié à Photoshop : `photoshop.mode` supprimé (schéma
  Paramètres, config.json, config.defaults.json, tests — rien ne le lisait),
  description « nettoyage Photoshop » de la découpe clarifiée, import inutilisé
  retiré, README réduit au code et aux fonctionnalités actuels (historique retiré).

## Mise à jour 2026-12-31 (5) — Documentation vérifiée contre le code
- Audit complet README/code/DECISIONS : les blocs présentés comme actuels mais
  faux ont été corrigés ou annotés (ExtendScript supprimé, rsync/ScanAUto
  remplacé par la procédure git, anti-poussière et niveaux par image marqués
  faits, aperçu 21×14 cm avant resize marqué non retenu tel quel, `photoshop.mode`
  marqué supprimé, écoute 0.0.0.0, compatibilité py39/cv2 4.12 vérifiée).
- Libellé visible de l'étape 3 : « Retouche Photoshop » → « Retouche »
  (la retouche automatique est locale Pillow ; l'identifiant interne reste
  `photoshop`).
- Ajout d'un `AGENTS.md` projet : état actuel, procédure de déploiement Mac,
  pièges (serveur fantôme, prototypes /tmp hors git, ScanAUto intact).
