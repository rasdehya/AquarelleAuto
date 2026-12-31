"""Lecture/écriture de l'unique configuration runtime (config.json).

Le back-end ne lit que config.json. config.defaults.json (jamais modifié par
l'UI) sert uniquement à « Restaurer les valeurs par défaut » par catégorie.
Aucune valeur métier n'est en dur dans le code des étapes : elles lisent cfg.
"""
import copy
import json
from pathlib import Path

CATEGORIES = ["scan", "decoupe", "photoshop", "export", "publication", "mail"]
STEP_OF_CATEGORY = {
    "scan": "scan", "decoupe": "decoupe", "photoshop": "photoshop",
    "export": "export", "publication": "publication", "mail": "mail",
}

# Schéma de l'écran Paramètres : (catégorie, chemin pointé, type, libellé, description, min, max, options)
SETTINGS_SCHEMA = [
    ("scan", "mode", "select", "Mode de scan", "auto = scan via ImageCaptureCore (pagescan) sur macOS ; simulation = page d'exemple générée ; test = copie d'une image brute existante (champ « Image brute de test ») — aucun scanner requis.", None, None, ["auto", "simulation", "test"]),
    ("scan", "command", "text", "Commande de scan (macOS)", "Commande shell du Mac, avec {output} remplacé par le chemin de sortie. Vide = scan via ImageCaptureCore (pagescan).", None, None, None),
    ("scan", "device", "text", "Scanner (filtre de nom)", "Sous-chaîne du nom du scanner, ex. « V37 ». Vide = premier scanner à plat détecté.", None, None, None),
    ("scan", "dpi", "int", "Résolution (DPI)", "Résolution de la page scannée.", 72, 1200, None),
    ("scan", "page_width_px", "int", "Largeur de page (px)", "Largeur de la page scannée, utilisée par la découpe et la simulation.", 100, 20000, None),
    ("scan", "page_height_px", "int", "Hauteur de page (px)", "Hauteur de la page scannée.", 100, 20000, None),
    ("scan", "page_filename", "text", "Nom du fichier brut", "Modèle : {date} accepté.", None, None, None),
    ("scan", "test_image", "text", "Image brute de test (mode test)", "Chemin vers une image brute existante à utiliser au lieu de scanner (mode test).", None, None, None),
    ("decoupe", "mode", "select", "Mode de découpe", "contours = détecte les bords des deux cartons (tailles variables) ; fixed = coordonnées fixes ci-dessous.", None, None, ["contours", "fixed"]),
    ("decoupe", "fallback", "select", "Repli si contours introuvables", "fixed = coordonnées fixes ; error = échec explicite de l'étape.", None, None, ["fixed", "error"]),
    ("decoupe", "margin_px", "int", "Marge intérieure (px)", "Pixels retirés sur chaque bord du carton détecté, en plus du nettoyage Photoshop.", 0, 500, None),
    ("decoupe", "min_size_px", "int", "Taille minimale d'un carton (px)", "En dessous, une détection est ignorée.", 100, 3000, None),
    ("decoupe", "line_coverage", "float", "Seuil de couverture des bords", "Fraction minimale d'une ligne de bord pour être retenue (0.35 = bords des cartons mesurés).", 0.05, 0.95, None),
    ("decoupe", "contour_gradient", "int", "Seuil de gradient des bords", "Différence de luminosité au-delà de laquelle un pixel compte comme bord.", 5, 100, None),
    ("decoupe", "edge_min_contrast", "float", "Contraste minimal carton/fond", "Distance RVB minimale entre le fond du scanner et le papier pour qu'un profil vote pour le bord (mesuré : ~6-10 sur les pages réelles).", 1, 30, None),
    ("decoupe", "format", "select", "Format découpé", "Format des deux images découpées.", None, None, ["png", "tiff", "jpg"]),
    ("decoupe", "filename", "text", "Nom des images découpées", "Modèles : {date} et {index} (1 ou 2) acceptés.", None, None, None),
    ("decoupe", "images.0.x", "int", "Image 1 — x", "Abscisse du coin haut-gauche, en pixels.", 0, 20000, None),
    ("decoupe", "images.0.y", "int", "Image 1 — y", "Ordonnée du coin haut-gauche, en pixels.", 0, 20000, None),
    ("decoupe", "images.0.width", "int", "Image 1 — largeur", "Largeur en pixels.", 1, 20000, None),
    ("decoupe", "images.0.height", "int", "Image 1 — hauteur", "Hauteur en pixels.", 1, 20000, None),
    ("decoupe", "images.1.x", "int", "Image 2 — x", "Abscisse du coin haut-gauche, en pixels.", 0, 20000, None),
    ("decoupe", "images.1.y", "int", "Image 2 — y", "Ordonnée du coin haut-gauche, en pixels.", 0, 20000, None),
    ("decoupe", "images.1.width", "int", "Image 2 — largeur", "Largeur en pixels.", 1, 20000, None),
    ("decoupe", "images.1.height", "int", "Image 2 — hauteur", "Hauteur en pixels.", 1, 20000, None),
    ("photoshop", "mode", "select", "Mode de retouche", "local = retouche Python (Pillow) : redimensionnement, nettoyage des bords, niveaux. Photoshop n'est utilisé que pour la reprise manuelle depuis la Preview.", None, None, ["local"]),
    ("photoshop", "app_name", "text", "Nom de l'application Photoshop", "Utilisé uniquement pour la reprise manuelle (ouvrir les images dans Photoshop). Nom macOS, ex. « Adobe Photoshop 2025 » selon la version installée.", None, None, None),
    ("photoshop", "target_width_px", "int", "Redimensionnement — largeur (px)", "0 = largeur inchangée.", 0, 20000, None),
    ("photoshop", "target_height_px", "int", "Redimensionnement — hauteur (px)", "0 = hauteur proportionnelle.", 0, 20000, None),
    ("photoshop", "border_crop_px", "int", "Nettoyage des bords (px)", "Pixels retirés sur chaque bord. 0 = aucun.", 0, 2000, None),
    ("photoshop", "levels_1_input_black", "range", "Niveaux image 1 — entrée noir", "Point noir d'entrée (image 1).", 0, 255, None),
    ("photoshop", "levels_1_gamma", "float", "Niveaux image 1 — gamma", "Balance des gris (1,00 = neutre).", 0.2, 5.0, None),
    ("photoshop", "levels_1_input_white", "range", "Niveaux image 1 — entrée blanc", "Point blanc d'entrée (image 1).", 0, 255, None),
    ("photoshop", "levels_2_input_black", "range", "Niveaux image 2 — entrée noir", "Point noir d'entrée (image 2).", 0, 255, None),
    ("photoshop", "levels_2_gamma", "float", "Niveaux image 2 — gamma", "Balance des gris (1,00 = neutre).", 0.2, 5.0, None),
    ("photoshop", "levels_2_input_white", "range", "Niveaux image 2 — entrée blanc", "Point blanc d'entrée (image 2).", 0, 255, None),
    ("photoshop", "levels_output_black", "range", "Niveau — sortie noir", "Point noir de sortie du filtre Niveau.", 0, 255, None),
    ("photoshop", "levels_output_white", "range", "Niveau — sortie blanc", "Point blanc de sortie du filtre Niveau.", 0, 255, None),
    ("photoshop", "filtre_poussiere", "select", "Filtre anti-poussière par défaut", "Méthode appliquée après les Niveaux, sur l'image redimensionnée. Voir DECISIONS.md (comparaison numérotée). claude_8_nettoyage = multi-échelle blackhat + protection des traits (n°8) ; claude_7_auto = détection adaptative au grain (n°7) ; pillow_* / cv_* / inpaint_* = essais n°2-6.", None, None, ["aucun", "claude_8_nettoyage", "claude_8a_seuils_haut", "claude_8b_seuils_bas", "claude_8c_aires_elargies", "claude_8d_protection21", "claude_7_auto", "claude_7a_k3", "claude_7b_k8", "claude_7c_noyau13", "pillow_med3_s25", "pillow_med5_s40", "cv_median5_s25", "cv_nlm_h10", "inpaint_compact_s60"]),
    ("photoshop", "niveaux_filename", "text", "Nom des images après niveaux", "Intermédiaire montré dans la Preview. Modèles : {date} {index}.", None, None, None),
    ("photoshop", "filename", "text", "Nom des images retouchées", "Finales (après anti-poussière), utilisées par l'export. Modèles : {date} {index}.", None, None, None),
    ("export", "archive_format", "select", "Format d'archive (non compressé)", "PNG ou TIFF, sans perte.", None, None, ["png", "tiff"]),
    ("export", "jpeg_quality", "range", "JPEG réseaux sociaux — qualité", "Qualité JPEG de 1 à 100.", 1, 100, None),
    ("export", "social_max_width_px", "int", "JPEG social — largeur max (px)", "0 = pas de limite.", 0, 20000, None),
    ("export", "archive_filename", "text", "Nom d'archive", "Modèles : {date}, {index}, {ext} acceptés.", None, None, None),
    ("export", "social_filename", "text", "Nom JPEG social", "Modèles : {date} et {index} acceptés.", None, None, None),
    ("publication", "mode", "select", "Mode de publication", "preparation = fichiers + légende prêts, aucun envoi ; meta_api = API Meta (compte pro requis).", None, None, ["preparation", "meta_api"]),
    ("publication", "caption_template", "text", "Légende", "Modèles : {date} et {index} acceptés.", None, None, None),
    ("publication", "hashtags", "text", "Hashtags", "Ajoutés à la légende.", None, None, None),
    ("mail", "mode", "select", "Mode d'envoi mail", "preparation = brouillon .eml, aucun envoi ; applescript = Mail.app ; smtp = serveur SMTP.", None, None, ["preparation", "applescript", "smtp"]),
    ("mail", "recipients_file", "text", "Fichier liste de diffusion", "Chemin (relatif au projet), 1 adresse par ligne.", None, None, None),
    ("mail", "subject_template", "text", "Sujet", "Modèle : {date} accepté.", None, None, None),
    ("mail", "body_template", "textarea", "Corps du message", "Modèle : {date} accepté.", None, None, None),
    ("mail", "smtp_host", "text", "Serveur SMTP", "Uniquement pour le mode smtp. Le mot de passe ne va jamais dans ce fichier : variable d'environnement MAIL_PASSWORD.", None, None, None),
    ("mail", "smtp_port", "int", "Port SMTP", "Uniquement pour le mode smtp.", 1, 65535, None),
    ("mail", "attachment", "select", "Pièces jointes", "Version jointe au mail.", None, None, ["social", "archive"]),
]


def _get_path(data, dotted):
    cur = data
    for part in dotted.split("."):
        cur = cur[int(part)] if isinstance(cur, list) else cur[part]
    return cur


def _set_path(data, dotted, value):
    parts = dotted.split(".")
    cur = data
    for part in parts[:-1]:
        cur = cur[int(part)] if isinstance(cur, list) else cur[part]
    last = parts[-1]
    if isinstance(cur, list):
        cur[int(last)] = value
    else:
        cur[last] = value


class ConfigStore:
    def __init__(self, project_root):
        self.root = Path(project_root)
        self.path = self.root / "config.json"
        self.defaults_path = self.root / "config.defaults.json"
        if not self.path.exists() and self.defaults_path.exists():
            self.path.write_text(self.defaults_path.read_text(encoding="utf-8"), encoding="utf-8")
        self.data = self._load()

    def _load(self):
        if not self.path.exists():
            raise FileNotFoundError(f"Configuration introuvable : {self.path}")
        return json.loads(self.path.read_text(encoding="utf-8"))

    def reload(self):
        self.data = self._load()
        return self.data

    def save(self):
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.path)

    def update_category(self, category, flat_values):
        """flat_values : {'images.0.x': '120', ...} — valeurs brutes du formulaire."""
        if category not in CATEGORIES:
            raise ValueError(f"Catégorie inconnue : {category}")
        schema = {p: (t, lo, hi, opts) for c, p, t, _l, _d, lo, hi, opts in SETTINGS_SCHEMA if c == category}
        new = copy.deepcopy(self.data)
        for path, raw in flat_values.items():
            if path not in schema:
                continue  # ignore tout champ hors schéma (protection)
            typ, lo, hi, opts = schema[path]
            if typ in ("int", "range"):
                value = int(raw)
            elif typ == "float":
                value = float(raw)
            else:
                value = str(raw)
            if opts and value not in opts:
                raise ValueError(f"{path} : valeur {value!r} hors liste {opts}")
            if lo is not None and not (lo <= value <= hi):
                raise ValueError(f"{path} : {value} hors bornes [{lo}, {hi}]")
            _set_path(new[category], path, value)
        # cohérence métier minimale
        ps = new["photoshop"]
        for i in (1, 2):
            if new["photoshop"][f"levels_{i}_input_black"] >= new["photoshop"][f"levels_{i}_input_white"]:
                raise ValueError(f"Niveau image {i} : l'entrée noir doit être < l'entrée blanc.")
        if ps["levels_output_black"] >= ps["levels_output_white"]:
            raise ValueError("Niveau : la sortie noir doit être < la sortie blanc.")
        self.data = new
        self.save()
        return self.data

    def restore_category(self, category):
        if category not in CATEGORIES:
            raise ValueError(f"Catégorie inconnue : {category}")
        defaults = json.loads(self.defaults_path.read_text(encoding="utf-8"))
        self.reload()
        self.data[category] = copy.deepcopy(defaults[category])
        self.save()
        return self.data

    def get(self, dotted, default=None):
        try:
            return _get_path(self.data, dotted)
        except (KeyError, IndexError, TypeError):
            return default

    def schema_for(self, category):
        return [(p, t, label, desc, lo, hi, opts, _get_path(self.data[category], p))
                for c, p, t, label, desc, lo, hi, opts in SETTINGS_SCHEMA if c == category]


def format_name(template, date, index=None, ext=None, stem="page"):
    out = template.replace("{date}", date).replace("{stem}", stem)
    if index is not None:
        out = out.replace("{index}", str(index))
    if ext is not None:
        out = out.replace("{ext}", ext)
    return out
