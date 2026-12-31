# AquarelleAuto

Application web locale (Python, écoute `0.0.0.0:5000` sur demande explicite — sans
authentification, réseau de confiance uniquement) qui automatise, sur macOS :

1. **Numérisation** d'une page portant deux cartons empilés (positions variables)
   via le scanner EPSON (framework ImageCaptureCore) ;
2. **Découpe** par détection des cartons (tailles variables ; coordonnées
   fixes mesurées en repli) ;
3. **Retouche** locale (Python/Pillow) : redimensionnement, nettoyage des bords,
   Niveaux par image, anti-poussière ;
4. **Pause de validation** sur l'écran Preview ;
5. **Export** : archive non compressée (PNG par défaut) + JPEG pour les réseaux sociaux ;
6. **Publication** Facebook / Instagram ;
7. **Mail** des deux images à la liste de diffusion.

## Flux utilisateur (deux écrans décisionnels)

- **Lancement** → bouton « Démarrer le scan » : les étapes 1→3 s'enchaînent, pause sur Preview.
- **Preview** → affiche chaque étape en image : scan brut avec lignes de démarcation
  (réduit pour l'écran), images découpées, après Niveaux, après anti-poussière.
  Bouton « Valider » : les étapes 5→7 s'enchaînent.
- Reprise manuelle : « Prendre la main dans Photoshop » ouvre les images retouchées
  dans Photoshop. La Preview surveille les fichiers : dès qu'une image est enregistrée
  (sauvegarde détectée), le bouton « J'ai corrigé dans Photoshop, valider et
  continuer » s'active ; au clic, les fichiers sont **relus depuis le disque**
  (jamais la mémoire d'avant correction). Sans sauvegarde détectée, la validation
  est refusée (bouton et serveur).
- « Abandonner cette session » arrête tout, sans publier ni envoyer.
- **Paramètres** : une catégorie par étape (Scan, Découpe, Photoshop, Export,
  Publication, Mail), boutons « Enregistrer » / « Restaurer les valeurs par défaut »
  / « Tester cette étape » (rejeu sur fichier d'exemple, aucun envoi réel pendant un test).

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

Valeurs par défaut : page 2550×3510 px @300 dpi (mesuré sur la V37), découpe par
contours des cartons, largeur retouchée 1600 px, bords nettoyés de 12 px,
Niveaux par image (image 1 : 80-1,00-240, image 2 : 80-1,00-230, sorties 0/255),
anti-poussière `claude_8_nettoyage`,
archive PNG, JPEG qualité 90 (largeur max 1080 px),
publication et mail en mode « préparation » (voir ci-dessous).

Secrets : jamais dans `config.json` — variables d'environnement (`MAIL_PASSWORD`,
`META_ACCESS_TOKEN`, `META_PAGE_ID`).

## Modes de fonctionnement

- **Test** (`scan.mode = test` dans Paramètres) : pas de scanner — copie d'une image
  brute existante (champ « Image brute de test », `scan.test_image`). Reste
  utilisable dans Paramètres sans toucher `config.json` à la main.
- **Simulation** (`scan.mode = simulation`) : page d'exemple générée, publication
  préparée, mail en brouillon `.eml`. Mode utilisé pour développer et tester.
- **Mac réel** (`scan.mode = auto` sur macOS) :
  - Scan : via le framework **ImageCaptureCore** (celui d'Image Capture) grâce au
    paquet `pneuma-pagescan` (installé seulement sur macOS), exécuté en sous-processus
    dédié ; réglages dans Paramètres > Scan (DPI, filtre de nom du scanner). Une
    « Commande de scan » personnalisée (`{output}` = chemin de sortie), si elle est
    renseignée, reste prioritaire. Validé sur EPSON Perfection V37/V370.
  - Retouche : **Python local (Pillow)** — redimensionnement, nettoyage des bords,
    Niveaux, anti-poussière. Photoshop (l'application) n'est PAS utilisé en
    automatique ; il n'intervient que via le bouton « Prendre la main dans
    Photoshop » de la Preview (le nom de l'application, `photoshop.app_name`, ne
    sert qu'à cela).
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
- Sessions de travail : `work/<date-heure>/` (images découpées, après Niveaux,
  retouchées, overlay des démarcations plein format et réduit) ; archives :
  `archives/<date>/` ; fichiers d'exemple des tests d'étapes : `exemples/`.

## Tests

```bash
.venv/bin/python -m unittest tests.test_pipeline -v
```

Couvre, en mode simulation : chaîne 1 jusqu'à la pause, validation jusqu'aux exports,
reprise manuelle avec relecture disque, blocage de la validation manuelle sans
sauvegarde détectée, persistance de l'état après redémarrage simulé,
sauvegarde/restauration des paramètres, rejeu d'étapes seules, et les écrans web.
Aucun envoi réel pendant les tests.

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
                           dust.py (anti-poussière), export.py, publication.py,
                           mail.py (chacune rejouable seule)
  templates/, static/      écrans (JavaScript vanilla, aucun build)
tests/test_pipeline.py     tests étape par étape (simulation)
DECISIONS.md               décisions prises et alternatives écartées (historique)
```

Déploiement et accès distant : voir `DECISIONS.md`.
