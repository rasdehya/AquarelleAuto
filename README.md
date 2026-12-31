# AquarelleAuto

Application web locale (Python, écoute `0.0.0.0:5000` sur demande explicite — sans
authentification, réseau de confiance uniquement) qui automatise, sur macOS :

1. **Numérisation** d'une page portant deux cartons empilés (positions variables)
   via le scanner EPSON (framework ImageCaptureCore) ;
2. **Découpe** par détection des contours des cartons (tailles variables ; coordonnées
   fixes mesurées en repli) ;
3. **Retouche Photoshop** par ExtendScript (redimensionnement, nettoyage des bords, filtre Niveau) ;
4. **Pause de validation** sur l'écran Preview ;
5. **Export** : archive non compressée (PNG par défaut) + JPEG pour les réseaux sociaux ;
6. **Publication** Facebook / Instagram ;
7. **Mail** des deux images à la liste de diffusion.

## Flux utilisateur (deux écrans décisionnels)

- **Lancement** → bouton « Démarrer le scan » : les étapes 1→3 s'enchaînent, pause sur Preview.
- **Preview** → bouton « Valider » : les étapes 5→7 s'enchaînent, sans autre intervention.
  Reprise manuelle possible : « Prendre la main dans Photoshop » (état « Session manuelle
  en cours », sans timeout), puis « J'ai corrigé dans Photoshop, valider et continuer » —
  l'application **relit alors les fichiers depuis le disque** (jamais la mémoire d'avant
  correction). « Abandonner cette session » arrête tout, sans publier ni envoyer.
- **Paramètres** : une catégorie par étape (Scan, Découpe, Photoshop, Export, Publication,
  Mail), boutons « Enregistrer » / « Restaurer les valeurs par défaut » / « Tester cette
  étape » (rejeu sur fichier d'exemple, aucun envoi réel pendant un test).

Aucune publication ni aucun mail ne peut partir sans le clic explicite « Valider ».

## Installation et lancement

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python run.py          # http://0.0.0.0:5000 (voir config.json : app.host/app.port)
```

## Configuration

Un seul fichier runtime : `config.json` (lu et écrit par l'écran Paramètres ;
`config.defaults.json` est la copie d'origine utilisée par « Restaurer les valeurs
par défaut »). Aucune valeur en dur dans le code des étapes.

Valeurs par défaut **provisoires**, à régler dans Paramètres avant le premier usage réel :
page 2550×3510 px @300 dpi (mesuré sur la V37), découpe par contours des
cartons (mode par défaut — les cartons n'ont pas toujours la même taille ;
coordonnées fixes mesurées en repli),
largeur retouchée 1600 px, bords nettoyés de 12 px, Niveaux neutres (0/255 → 0/255),
archive PNG, JPEG qualité 90 (largeur max 1080 px), publication et mail en mode
« préparation » (voir ci-dessous).

Secrets : jamais dans `config.json` — variables d'environnement (`MAIL_PASSWORD`,
`META_ACCESS_TOKEN`, `META_PAGE_ID`).

## Modes de fonctionnement

- **Simulation** (défaut hors macOS, ou `scan.mode = simulation` dans Paramètres) : page
  d'exemple générée, publication préparée, mail en
  brouillon `.eml`. C'est le mode utilisé pour développer et tester ici.
- **Test** (`scan.mode = test` dans Paramètres) : pas de scanner — copie d'une image
  brute existante (champ « Image brute de test », `scan.test_image`). Reste
  utilisable dans Paramètres sans toucher `config.json` à la main.
- **Mac réel** (`scan.mode = auto` sur macOS) :
  - Scan : par défaut, scan via le framework **ImageCaptureCore** (celui
    d'Image Capture) grâce au paquet `pneuma-pagescan` (installé seulement sur
    macOS), exécuté en sous-processus dédié ; réglages dans Paramètres > Scan
    (DPI, filtre de nom du scanner). Une « Commande de scan » personnalisée
    (`{output}` = chemin de sortie), si elle est renseignée, reste prioritaire.
    Validé sur EPSON Perfection V37/V370 : page 2550×3510 px à 300 DPI.
  - Retouche : **Python local (Pillow)** — redimensionnement, nettoyage des
    bords, niveaux. Photoshop (l'application) n'est PAS utilisé en automatique ;
    il n'intervient que via le bouton « Prendre la main dans Photoshop » de la
    Preview (le nom de l'application, `photoshop.app_name`, ne sert qu'à cela).
  - Publication : API Meta officielle = compte professionnel + application validée
    requis. Par défaut, préparation semi-manuelle (JPEG + fichier texte de légende
    dans `<session>/publication/`), plutôt qu'un envoi automatique fragile.
  - Mail : `preparation` (brouillon `.eml` avec pièces jointes), `applescript`
    (Mail.app) ou `smtp` (serveur/port dans Paramètres, mot de passe par variable
    d'environnement). Liste de diffusion : fichier texte, 1 adresse par ligne
    (voir `diffusion.txt.example`), chemin réglable dans Paramètres > Mail.

## État persistant et journaux

- État du pipeline : `state.json` (survit aux redémarrages, y compris pause de
  validation et session manuelle).
- Journal complet (début/fin/erreur de chaque étape) : `logs/pipeline.log`.
- Sessions de travail : `work/<date-heure>/` ; archives : `archives/<date>/` ;
  fichiers d'exemple des tests d'étapes : `exemples/`.

## Tests

```bash
.venv/bin/python -m unittest tests.test_pipeline -v
```

Couvre, en mode simulation : chaîne 1 jusqu'à la pause, validation jusqu'aux exports,
reprise manuelle avec relecture disque (empreinte modifiée détectée), persistance de
l'état après redémarrage simulé, sauvegarde/restauration des paramètres, rejeu d'étapes
seules, et les trois écrans web. Aucun envoi réel pendant les tests.

## Arborescence

```
run.py                     point d'entrée (hôte/port lus dans config.json, défaut 0.0.0.0:5000)
config.json                configuration runtime (écran Paramètres)
config.defaults.json       valeurs d'origine restaurables
aquarelle/
  web.py                   routes Flask : Lancement, Preview, Paramètres, API
  pipeline.py              contrôleur d'état + orchestration + relecture disque
  state.py                 état persistant (state.json)
  config_store.py          lecture/écriture config + schéma de l'écran Paramètres
  imaging.py               opérations image, métadonnées, page d'exemple
  steps/                   scan.py, crop.py, photoshop.py (retouche locale Pillow),
                           export.py, publication.py, mail.py (chacune rejouable seule)
  templates/, static/      écrans (JavaScript vanilla, aucun build)
tests/test_pipeline.py     tests étape par étape (simulation)
DECISIONS.md               options envisagées et refusées, points à vérifier sur le Mac
```

## État sur le Mac cible (relevé SSH du 2026-12-30)

La machine `192.168.1.20` (utilisateur `bruno`) est joignable (ping et SSH par clé).
Relevé en lecture seule : macOS 13.7.8 Intel, Photoshop 2022 (23.5.1) présent (utilisé
uniquement pour la reprise manuelle depuis la Preview), seul
Python 3.9.6 système est disponible, aucun binaire `imagcapture` n'est installé
(Image Capture.app est présente dans `/System/Applications`), pilotes Canon/Epson
présents mais aucun scanner dans la liste des imprimantes macOS. Les points restant
à vérifier sur place (déclenchement réel du scan,
coordonnées de découpe) sont listés dans `DECISIONS.md`, via les écrans
Paramètres et « Tester cette étape ».

Déploiement effectué le 2026-12-30 dans **`/Users/bruno/opt/ScanAUto`** :
venv Python 3.9.6 avec Flask 3.1.3 et Pillow 11.3.0, les 6 tests du pipeline
y passent en mode simulation, et le serveur démarre sur `127.0.0.1:5000`.
Lancement sur le Mac : `cd ~/opt/ScanAUto && .venv/bin/python run.py`.
Écoute sur `0.0.0.0:5000` sur demande explicite (accès depuis le réseau local,
sans authentification — voir `DECISIONS.md`). Depuis le laptop hors LAN :
tunnel SSH `ProxyJump` via la passerelle `serverfontenay.duckdns.org:7722`
(port local 5000) — voir la section « Connexion à distance » de `DECISIONS.md`.

## Travaux en cours (31 décembre 2026)

La délimitation a été entièrement refaite et validée au visuel sur le scan
réel `page7` (logique plateau récent → tranches d’ombre 5 px → premier papier
franc + quadrilatère redressé ; prototypes conservés, intégration au pipeline
à venir — voir `DECISIONS.md`). Les filtres anti-poussière testés (Pillow,
OpenCV et variantes des scripts du dossier `claude/`) sont tous conservés dans
le comparatif numéroté ; le choix par défaut se règle dans Paramètres >
Photoshop (« Filtre anti-poussière par défaut », défaut `claude_8_nettoyage`),
moteur pas encore branché. Prochaines étapes décidées, dans l’ordre :
Niveaux par dessin (80/1/240 et 80/1/230), anti-poussière, aperçu du
redimensionnement 21×14 cm à 360 dpi avec pause « main dans Photoshop » avant
resize, puis nettoyage des bords. Accès à distance via passerelle SSH et
redirection du port 5000 : voir `DECISIONS.md`.
