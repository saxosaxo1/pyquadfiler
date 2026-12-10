#!/usr/bin/env python3
"""
PyQuadFiler - gestionnaire de fichiers multi-volets pour Linux

Code original, écrit à partir de la description publique des fonctionnalités.
Dépendance : pip install PySide6

- Panneau d'arborescence à gauche, synchronisé avec le volet actif
- 1 à 4 volets (grille, colonnes, lignes), onglets par volet (clic droit sur les onglets)
- Copier (Ctrl+C) / Coller (Ctrl+V) ; souris : glisser = déplacer, Ctrl+glisser = copier
- Annuler (Ctrl+Z) : copie, déplacement, suppression (corbeille), renommage, nouveau dossier/fichier
- Apparence (Édition > Préférences) : thèmes, taille du texte (Ctrl++ / Ctrl+- / Ctrl+0), thèmes
  adaptés à la vue (myopie, presbytie, basse vision, daltonisme…) avec aperçu et mesure du contraste
- Clic droit > Nouveau fichier : texte, Writer, Calc, Impress, Draw, Word, Excel, images, modèles…
- Profils de configuration (menu Fichier > Profils) ; le dernier profil utilisé est rouvert
  Option en ligne de commande : PyQuadFiler.py --profile NOM
"""
import argparse
import errno
import fnmatch
import grp
import json
import os
import pwd
import re
import shlex
import shutil
import stat
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, unquote

from PySide6.QtCore import (
    QDir, QFile, QItemSelectionModel, QLocale, QMimeData, QMimeDatabase, QSize, QThread,
    QTimer, QUrl, Qt, Signal,
)
from PySide6.QtGui import (
    QAction, QColor, QCursor, QDesktopServices, QDrag, QFont, QFontDatabase, QIcon, QImage,
    QKeySequence, QPainter, QPalette, QPen, QPixmap, QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QColorDialog, QComboBox, QDialog,
    QDialogButtonBox, QFileDialog, QFontDialog, QFormLayout, QFrame, QGridLayout,
    QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
    QPushButton, QSpinBox, QSplitter, QStyle, QTableWidget, QTableWidgetItem,
    QTabWidget, QToolButton, QTreeView, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
    QWidget,
)

try:
    from PySide6.QtGui import QFileSystemModel
except ImportError:  # anciennes versions
    from PySide6.QtWidgets import QFileSystemModel

CONFIG_DIR = Path.home() / ".config" / "pyquadfiler"
OLD_CONFIG_DIR = Path.home() / ".config" / "pyquad"   # ancien nom du programme (PyQuad)
PROFILES_DIR = CONFIG_DIR / "profiles"
STATE_FILE = CONFIG_DIR / "state.json"          # mémorise le dernier profil utilisé
LEGACY_CONFIG = CONFIG_DIR / "config.json"      # ancien fichier unique (migré automatiquement)
UNDO_DIR = Path.home() / ".cache" / "pyquadfiler" / "undo"   # sauvegarde des éléments remplacés
DEFAULT_PROFILE = "défaut"
GNOME_MIME = "x-special/gnome-copied-files"
UNDO_LIMIT = 30

LAYOUTS = {
    "1 volet": [[0]],
    "2 volets côte à côte": [[0, 1]],
    "2 volets empilés": [[0], [1]],
    "4 volets (grille 2×2)": [[0, 1], [2, 3]],
    "4 colonnes": [[0, 1, 2, 3]],
    "4 lignes": [[0], [1], [2], [3]],
}
DEFAULT_LAYOUT = "4 volets (grille 2×2)"

# Taille du texte : pourcentage de la taille normale (police système ou police choisie)
TEXT_SIZES = [(85, "Petit"), (100, "Normal"), (125, "Moyen"), (150, "Grand"),
              (180, "Très grand"), (220, "Maximum")]

COLOR_FIELDS = [
    ("window_bg", "Fond de la fenêtre"),
    ("window_fg", "Texte de l'interface"),
    ("view_bg", "Fond des listes et de l'arborescence"),
    ("view_alt_bg", "Fond des lignes alternées"),
    ("view_fg", "Texte des listes et de l'arborescence"),
    ("selection_bg", "Fond de la sélection"),
    ("selection_fg", "Texte de la sélection"),
    ("active_pane_border", "Bordure du volet actif"),
]


def _pick_mono_font_str(point_size=10):
    fixed = QFontDatabase.systemFont(QFontDatabase.FixedFont)
    family = fixed.family() if fixed.family() else "Monospace"
    f = QFont(family, point_size)
    f.setStyleHint(QFont.Monospace)
    return f.toString()


def default_appearance():
    return {
        "font_ui": "",
        "font_views": "",
        "colors": {key: "" for key, _label in COLOR_FIELDS},
        "text_scale": 100,
    }


def _colors(window_bg, window_fg, view_bg, view_alt_bg, view_fg, selection_bg, selection_fg, border):
    return {"window_bg": window_bg, "window_fg": window_fg, "view_bg": view_bg, "view_alt_bg": view_alt_bg,
            "view_fg": view_fg, "selection_bg": selection_bg, "selection_fg": selection_fg,
            "active_pane_border": border}


def accessibility_themes():
    """Thèmes pensés pour différents besoins visuels. Toutes les paires de couleurs importantes
    (texte/fond, texte/sélection, bordure/fenêtre) ont un contraste d'au moins 7:1 (niveau AAA
    des normes WCAG) pour le texte, et restent lisibles après simulation des trois types de
    daltonisme. `text_scale` : taille du texte conseillée (modifiable ensuite dans Préférences).
    Un thème sans `text_scale` conserve la taille de texte déjà choisie."""
    def theme(label, colors, text_scale=None):
        ap = {"font_ui": "", "font_views": "", "colors": colors}
        if text_scale is not None:
            ap["text_scale"] = text_scale
        return {"label": label, "appearance": ap, "group": "access"}
    return {
        "a11y_myopia": theme("Myopie — texte moyen, très contrasté", _colors(
            "#f2f4f7", "#000000", "#ffffff", "#e9eef4", "#000000", "#0a3a8a", "#ffffff", "#0a3a8a"), 125),
        "a11y_presbyopia": theme("Presbytie / hypermétropie — texte grand, fond crème", _colors(
            "#ece4d2", "#000000", "#fffbef", "#f1e9d4", "#000000", "#00357a", "#ffffff", "#00357a"), 150),
        "a11y_lowvision_white": theme("Basse vision — blanc sur noir, texte très grand", _colors(
            "#000000", "#ffffff", "#000000", "#1c1c1c", "#ffffff", "#ffd400", "#000000", "#ffd400"), 180),
        "a11y_lowvision_yellow": theme("Basse vision — jaune sur noir, texte très grand", _colors(
            "#000000", "#ffe600", "#000000", "#1f1f00", "#ffe600", "#ffe600", "#000000", "#ffffff"), 180),
        "a11y_photophobia": theme("Sensibilité à la lumière — sombre doux, texte moyen", _colors(
            "#1c1b19", "#eadfc8", "#161513", "#211f1c", "#eadfc8", "#c9a24a", "#161513", "#d9b25a"), 125),
        "a11y_redgreen": theme("Daltonisme rouge-vert (protanopie, deutéranopie)", _colors(
            "#f2f2f2", "#111111", "#ffffff", "#e8f0f8", "#111111", "#005494", "#ffffff", "#c24e00")),
        "a11y_blueyellow": theme("Daltonisme bleu-jaune (tritanopie)", _colors(
            "#f2f2f2", "#111111", "#ffffff", "#efefef", "#111111", "#a31f34", "#ffffff", "#00747f")),
        "a11y_grayscale": theme("Achromatopsie — niveaux de gris, contraste maximal", _colors(
            "#f0f0f0", "#000000", "#ffffff", "#e4e4e4", "#000000", "#000000", "#ffffff", "#000000")),
    }


def preset_themes():
    """Catalogue de thèmes standards prêts à l'emploi."""
    mono_str = _pick_mono_font_str(10)
    system = default_appearance()
    del system["text_scale"]                      # « système » ne modifie pas la taille choisie
    presets = {
        "system": {
            "label": "Thème système (défaut)",
            "appearance": system,
        },
        "dark": {
            "label": "Sombre moderne",
            "appearance": {
                "font_ui": "",
                "font_views": "",
                "colors": {
                    "window_bg": "#1e1f22",
                    "window_fg": "#e6e8eb",
                    "view_bg": "#17181b",
                    "view_alt_bg": "#1e2024",
                    "view_fg": "#e2e5e9",
                    "selection_bg": "#2b5b9e",
                    "selection_fg": "#ffffff",
                    "active_pane_border": "#4c8bf5",
                },
            },
        },
        "light_high_contrast": {
            "label": "Clair contrasté",
            "appearance": {
                "font_ui": "",
                "font_views": "",
                "colors": {
                    "window_bg": "#f4f6f8",
                    "window_fg": "#14171a",
                    "view_bg": "#ffffff",
                    "view_alt_bg": "#eef2f6",
                    "view_fg": "#111315",
                    "selection_bg": "#1d4ed8",
                    "selection_fg": "#ffffff",
                    "active_pane_border": "#2563eb",
                },
            },
        },
        "sepia": {
            "label": "Sépia / Papier doux",
            "appearance": {
                "font_ui": "",
                "font_views": "",
                "colors": {
                    "window_bg": "#efe8da",
                    "window_fg": "#2b2118",
                    "view_bg": "#faf6ee",
                    "view_alt_bg": "#f2ece0",
                    "view_fg": "#261d15",
                    "selection_bg": "#8c5a2b",
                    "selection_fg": "#fffdf9",
                    "active_pane_border": "#a16207",
                },
            },
        },
        "technical_mono": {
            "label": "Technique (police monospace + sombre)",
            "appearance": {
                "font_ui": "",
                "font_views": mono_str,
                "colors": {
                    "window_bg": "#14181d",
                    "window_fg": "#d8dee9",
                    "view_bg": "#0f1317",
                    "view_alt_bg": "#171c22",
                    "view_fg": "#cfd8e3",
                    "selection_bg": "#1f6feb",
                    "selection_fg": "#ffffff",
                    "active_pane_border": "#38bdf8",
                },
            },
        },
    }
    presets.update(accessibility_themes())
    return presets


def normalize_appearance(raw):
    base = default_appearance()
    if not isinstance(raw, dict):
        return base
    if isinstance(raw.get("font_ui"), str):
        base["font_ui"] = raw["font_ui"]
    if isinstance(raw.get("font_views"), str):
        base["font_views"] = raw["font_views"]
    raw_colors = raw.get("colors")
    if isinstance(raw_colors, dict):
        for key, _label in COLOR_FIELDS:
            val = raw_colors.get(key)
            if isinstance(val, str) and QColor(val).isValid():
                base["colors"][key] = QColor(val).name()
    scale = raw.get("text_scale")
    if isinstance(scale, (int, float)) and not isinstance(scale, bool) and 50 <= scale <= 400:
        base["text_scale"] = int(round(scale))
    return base


def appearances_equal(a, b, ignore_scale=False):
    na = normalize_appearance(a)
    nb = normalize_appearance(b)
    return (
        na["font_ui"] == nb["font_ui"]
        and na["font_views"] == nb["font_views"]
        and na["colors"] == nb["colors"]
        and (ignore_scale or na["text_scale"] == nb["text_scale"])
    )


def scaled_font(font, factor):
    """Copie de `font` dont la taille est multipliée par `factor` (inchangée si factor ≈ 1)."""
    f = QFont(font)
    if abs(factor - 1.0) < 0.01:
        return f
    if f.pointSizeF() > 0:
        f.setPointSizeF(f.pointSizeF() * factor)
    elif f.pixelSize() > 0:
        f.setPixelSize(max(1, round(f.pixelSize() * factor)))
    return f


def _luminance(color):
    def lin(v):
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(color.redF()) + 0.7152 * lin(color.greenF()) + 0.0722 * lin(color.blueF())


def contrast_ratio(c1, c2):
    """Rapport de contraste WCAG entre deux couleurs (de 1:1 à 21:1)."""
    l1, l2 = _luminance(QColor(c1)), _luminance(QColor(c2))
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def contrast_verdict(ratio):
    if ratio >= 7:
        return "excellent"
    if ratio >= 4.5:
        return "correct"
    return "faible : texte difficile à lire"


def blend_color(c1, c2, t):
    """Mélange c1 (poids t) et c2 (poids 1-t)."""
    a, b = QColor(c1), QColor(c2)
    return QColor(round(a.red() * t + b.red() * (1 - t)), round(a.green() * t + b.green() * (1 - t)),
                  round(a.blue() * t + b.blue() * (1 - t)))


# Couleurs propres à chaque volet (facultatives : un champ vide = couleur du thème général)
PANE_COLOR_FIELDS = [
    ("view_bg", "Fond de la liste"),
    ("view_fg", "Texte de la liste"),
    ("view_alt_bg", "Fond des lignes alternées"),
    ("selection_bg", "Fond de la sélection"),
    ("selection_fg", "Texte de la sélection"),
    ("window_bg", "Fond du cadre (onglets, barre d'adresse)"),
    ("window_fg", "Texte du cadre"),
    ("border", "Entourage du volet"),
]


# Palette de couleurs nommées (8 colonnes) : le nom s'affiche au survol
NAMED_COLORS = [
    ("Blanc", "#ffffff"), ("Gris très clair", "#f0f0f0"), ("Gris clair", "#d0d0d0"), ("Gris moyen", "#a0a0a0"),
    ("Gris", "#707070"), ("Gris foncé", "#404040"), ("Anthracite", "#222222"), ("Noir", "#000000"),
    ("Rose pâle", "#ffd6e0"), ("Rose", "#ff8fb1"), ("Framboise", "#c2185b"), ("Rouge clair", "#ff6b6b"),
    ("Rouge", "#d32f2f"), ("Bordeaux", "#7b1e2b"), ("Corail", "#ff7f50"), ("Saumon", "#fa8072"),
    ("Crème", "#fff8e1"), ("Jaune pâle", "#fff3a0"), ("Jaune", "#ffd600"), ("Or", "#f0b429"),
    ("Ambre", "#ff8f00"), ("Orange", "#f57c00"), ("Terre cuite", "#bf5b2c"), ("Brun", "#5d4037"),
    ("Menthe", "#d8f3e4"), ("Vert clair", "#8fe3a6"), ("Vert pomme", "#8bc34a"), ("Vert", "#388e3c"),
    ("Vert forêt", "#1b5e20"), ("Olive", "#6b7a2a"), ("Turquoise", "#26a69a"), ("Vert sapin", "#0b3d2e"),
    ("Bleu glacier", "#e3f2fd"), ("Bleu ciel", "#87ceeb"), ("Bleu clair", "#64b5f6"), ("Bleu", "#1e88e5"),
    ("Bleu roi", "#1a44b8"), ("Bleu marine", "#0d1b4c"), ("Cyan", "#00bcd4"), ("Bleu ardoise", "#455a78"),
    ("Lavande", "#e6dcf5"), ("Lilas", "#b39ddb"), ("Violet", "#7e57c2"), ("Pourpre", "#5e2a84"),
    ("Prune", "#4a1942"), ("Mauve", "#9c6ade"), ("Magenta", "#d81b9b"), ("Indigo", "#3949ab"),
]


def color_name(value):
    """Nom de la couleur nommée la plus proche : (nom, correspondance_exacte)."""
    c = QColor(value)
    best, best_d = NAMED_COLORS[0], None
    for name, hexv in NAMED_COLORS:
        o = QColor(hexv)
        rm = (c.red() + o.red()) / 2
        dr, dg, db = c.red() - o.red(), c.green() - o.green(), c.blue() - o.blue()
        d = (2 + rm / 256) * dr * dr + 4 * dg * dg + (2 + (255 - rm) / 256) * db * db
        if best_d is None or d < best_d:
            best, best_d = (name, hexv), d
    return best[0], best[1] == c.name()


def color_label(value):
    """Texte d'infobulle : « Bleu ciel (#87ceeb) » ou « proche de : Bleu ciel (#80cdea) »."""
    name, exact = color_name(value)
    hexv = QColor(value).name()
    return f"{name} ({hexv})" if exact else f"proche de : {name} ({hexv})"


# Jeux de couleurs prêts à l'emploi pour un volet (tous les textes ont un contraste >= 4,5:1)
PANE_PRESETS = [
    ("Papier crème", {"view_bg": "#fff8e1", "view_fg": "#3e2723", "view_alt_bg": "#ffecb3",
                      "selection_bg": "#8a4b00", "selection_fg": "#ffffff", "window_bg": "#f3e5c0",
                      "window_fg": "#3e2723", "border": "#ff8f00"}),
    ("Menthe fraîche", {"view_bg": "#e8f5e9", "view_fg": "#1b5e20", "view_alt_bg": "#d3ecd6",
                        "selection_bg": "#2e7d32", "selection_fg": "#ffffff", "window_bg": "#cfe8d3",
                        "window_fg": "#1b5e20", "border": "#2e7d32"}),
    ("Ciel d'été", {"view_bg": "#e3f2fd", "view_fg": "#0d2b4f", "view_alt_bg": "#d0e7fa",
                    "selection_bg": "#1565c0", "selection_fg": "#ffffff", "window_bg": "#c5dff5",
                    "window_fg": "#0d2b4f", "border": "#1e88e5"}),
    ("Rose poudré", {"view_bg": "#fff0f4", "view_fg": "#4a1730", "view_alt_bg": "#ffe0e9",
                     "selection_bg": "#ad1457", "selection_fg": "#ffffff", "window_bg": "#f9d0dc",
                     "window_fg": "#4a1730", "border": "#c2185b"}),
    ("Lavande", {"view_bg": "#f3eefb", "view_fg": "#2f1b4d", "view_alt_bg": "#e6dcf5",
                 "selection_bg": "#5e2a84", "selection_fg": "#ffffff", "window_bg": "#dccdf0",
                 "window_fg": "#2f1b4d", "border": "#7e57c2"}),
    ("Solarized clair", {"view_bg": "#fdf6e3", "view_fg": "#475b62", "view_alt_bg": "#eee8d5",
                         "selection_bg": "#1f6fa8", "selection_fg": "#ffffff", "window_bg": "#eee8d5",
                         "window_fg": "#3d4f55", "border": "#268bd2"}),
    ("Sombre doux", {"view_bg": "#1e1e2e", "view_fg": "#cdd6f4", "view_alt_bg": "#262637",
                     "selection_bg": "#89b4fa", "selection_fg": "#11111b", "window_bg": "#181825",
                     "window_fg": "#cdd6f4", "border": "#89b4fa"}),
    ("Nord", {"view_bg": "#2e3440", "view_fg": "#eceff4", "view_alt_bg": "#343b49",
              "selection_bg": "#88c0d0", "selection_fg": "#2e3440", "window_bg": "#272c36",
              "window_fg": "#eceff4", "border": "#88c0d0"}),
    ("Solarized sombre", {"view_bg": "#002b36", "view_fg": "#a3b1b1", "view_alt_bg": "#073642",
                          "selection_bg": "#2aa198", "selection_fg": "#00212b", "window_bg": "#00212b",
                          "window_fg": "#a3b1b1", "border": "#2aa198"}),
    ("Café", {"view_bg": "#2b1d16", "view_fg": "#f1e0d0", "view_alt_bg": "#34241c",
              "selection_bg": "#d9a066", "selection_fg": "#2b1d16", "window_bg": "#22160f",
              "window_fg": "#f1e0d0", "border": "#d9a066"}),
    ("Terminal vert", {"view_bg": "#0a0f0a", "view_fg": "#66ff88", "view_alt_bg": "#101a10",
                       "selection_bg": "#66ff88", "selection_fg": "#0a0f0a", "window_bg": "#050805",
                       "window_fg": "#66ff88", "border": "#66ff88"}),
    ("Contraste élevé : noir et jaune", {"view_bg": "#000000", "view_fg": "#ffff00", "view_alt_bg": "#1a1a1a",
                                         "selection_bg": "#ffff00", "selection_fg": "#000000",
                                         "window_bg": "#000000", "window_fg": "#ffffff", "border": "#ffff00"}),
    ("Contraste élevé : clair", {"view_bg": "#ffffff", "view_fg": "#000000", "view_alt_bg": "#eeeeee",
                                 "selection_bg": "#000000", "selection_fg": "#ffffff",
                                 "window_bg": "#ffffff", "window_fg": "#000000", "border": "#000000"}),
]


def preset_icon(colors):
    """Petite vignette d'un jeu de couleurs : fond, « Aa » et pastille de sélection."""
    pm = QPixmap(60, 22)
    pm.fill(QColor(colors["view_bg"]))
    p = QPainter(pm)
    f = p.font()
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor(colors["view_fg"]))
    p.drawText(6, 16, "Aa")
    p.fillRect(36, 4, 20, 14, QColor(colors["selection_bg"]))
    p.setPen(QColor(colors["border"]))
    p.drawRect(0, 0, 59, 21)
    p.end()
    return QIcon(pm)


def clean_pane_colors(raw):
    """Ne garde que les couleurs valides d'un volet (lecture d'un profil)."""
    out = {}
    if isinstance(raw, dict):
        for key, _label in PANE_COLOR_FIELDS:
            val = raw.get(key)
            if isinstance(val, str) and val and QColor(val).isValid():
                out[key] = QColor(val).name()
    return out


def pane_palette(colors):
    """Palette ne définissant QUE les rôles personnalisés : le reste vient du thème général."""
    pal = QPalette()
    role_map = [
        ("window_bg", (QPalette.Window, QPalette.Button)),
        ("window_fg", (QPalette.WindowText, QPalette.ButtonText)),
        ("view_bg", (QPalette.Base,)),
        ("view_alt_bg", (QPalette.AlternateBase,)),
        ("view_fg", (QPalette.Text,)),
        ("selection_bg", (QPalette.Highlight,)),
        ("selection_fg", (QPalette.HighlightedText,)),
    ]
    for key, roles in role_map:
        val = colors.get(key)
        if val and QColor(val).isValid():
            for role in roles:
                pal.setColor(role, QColor(val))
    # texte « grisé » des éléments désactivés, resté lisible
    base = QApplication.palette()
    for fg_key, fg_role, bg_key, bg_role in (
            ("window_fg", QPalette.WindowText, "window_bg", QPalette.Window),
            ("window_fg", QPalette.ButtonText, "window_bg", QPalette.Button),
            ("view_fg", QPalette.Text, "view_bg", QPalette.Base)):
        if colors.get(fg_key) or colors.get(bg_key):
            fg = QColor(colors.get(fg_key) or base.color(QPalette.Active, fg_role))
            bg = QColor(colors.get(bg_key) or base.color(QPalette.Active, bg_role))
            pal.setColor(QPalette.Disabled, fg_role, blend_color(fg, bg, 0.6))
    return pal


# ---------------------------------------------------------------- profils
def safe_name(name):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", (name or "").strip()).strip(".")
    return name[:60] or DEFAULT_PROFILE


def profile_path(name):
    return PROFILES_DIR / f"{safe_name(name)}.json"


def list_profiles():
    try:
        return sorted(p.stem for p in PROFILES_DIR.glob("*.json"))
    except OSError:
        return []


def load_profile(name):
    try:
        data = json.loads(profile_path(name).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_profile(name, cfg):
    try:
        PROFILES_DIR.mkdir(parents=True, exist_ok=True)
        profile_path(name).write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def delete_profile(name):
    try:
        profile_path(name).unlink()
    except OSError:
        pass


def load_state():
    """Réglages globaux (hors profils) : dernier profil, console choisie…"""
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(**values):
    data = load_state()
    data.update(values)
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def get_last_profile():
    return load_state().get("last_profile")


def set_last_profile(name):
    save_state(last_profile=name)


def migrate_old_config_dir():
    """Reprend (par copie) l'ancien dossier ~/.config/pyquad si le nouveau n'existe pas encore."""
    if OLD_CONFIG_DIR.is_dir() and not CONFIG_DIR.exists():
        try:
            shutil.copytree(OLD_CONFIG_DIR, CONFIG_DIR)
        except (OSError, shutil.Error):
            pass


def migrate_legacy_config():
    """Reprend l'ancien config.json comme profil « défaut »."""
    migrate_old_config_dir()
    if LEGACY_CONFIG.exists() and not list_profiles():
        try:
            PROFILES_DIR.mkdir(parents=True, exist_ok=True)
            shutil.copy2(LEGACY_CONFIG, profile_path(DEFAULT_PROFILE))
        except OSError:
            pass


# ---------------------------------------------------------------- consoles
# (exécutable, nom affiché, arguments ; {dir} = dossier à ouvrir)
TERMINALS = [
    ("x-terminal-emulator", "Console par défaut du système (Debian)", []),
    ("gnome-terminal", "GNOME Terminal", ["--working-directory={dir}"]),
    ("konsole", "Konsole (KDE)", ["--workdir", "{dir}"]),
    ("xfce4-terminal", "Xfce Terminal", ["--working-directory={dir}"]),
    ("mate-terminal", "MATE Terminal", ["--working-directory={dir}"]),
    ("lxterminal", "LXTerminal", ["--working-directory={dir}"]),
    ("qterminal", "QTerminal", ["--workdir", "{dir}"]),
    ("tilix", "Tilix", ["--working-directory={dir}"]),
    ("terminator", "Terminator", ["--working-directory={dir}"]),
    ("alacritty", "Alacritty", ["--working-directory", "{dir}"]),
    ("kitty", "kitty", ["--directory", "{dir}"]),
    ("foot", "foot", ["--working-directory={dir}"]),
    ("wezterm", "WezTerm", ["start", "--cwd", "{dir}"]),
    ("sakura", "Sakura", ["--working-directory={dir}"]),
    ("terminology", "Terminology", ["-d", "{dir}"]),
    ("urxvt", "rxvt-unicode", []),
    ("xterm", "XTerm", []),
    ("st", "st", []),
]


def installed_terminals():
    return [t for t in TERMINALS if shutil.which(t[0])]


def terminal_command(settings, directory):
    """Construit la commande qui ouvre la console choisie dans `directory` (None si impossible).
    En plus des options propres à chaque console, le programme est lancé avec `directory`
    comme dossier de travail."""
    choice = settings.get("terminal")
    if choice == "custom":
        parts = shlex.split(settings.get("terminal_custom", "") or "")
        return [a.replace("{dir}", directory) for a in parts] or None
    available = installed_terminals()
    spec = next((t for t in available if t[0] == choice), None) or (available[0] if available else None)
    if spec is None:
        return None
    exe, _label, args = spec
    return [exe] + [a.replace("{dir}", directory) for a in args]


# ---------------------------------------------------------------- applications (« Ouvrir avec »)
_APPS = None                      # index des applications installées, construit une seule fois
_APPS_LOCK = threading.Lock()


def _desktop_dirs():
    data_home = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    data_dirs = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    return [Path(d) / "applications" for d in [data_home] + [d for d in data_dirs.split(":") if d]]


def parse_desktop_file(path):
    """Lit la section [Desktop Entry] d'un fichier .desktop (None si inutilisable)."""
    entry, inside = {}, False
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line.startswith("["):
                if inside:
                    break
                inside = line == "[Desktop Entry]"
            elif inside and "=" in line and not line.startswith("#"):
                key, value = line.split("=", 1)
                entry[key.strip()] = value.strip()
    except OSError:
        return None
    if entry.get("Type") != "Application" or not entry.get("Exec"):
        return None
    if any(entry.get(k, "").lower() == "true" for k in ("NoDisplay", "Hidden", "Terminal")):
        return None
    if entry.get("TryExec") and not shutil.which(entry["TryExec"]):
        return None
    lang = QLocale().name()
    name = (entry.get(f"Name[{lang}]") or entry.get(f"Name[{lang.split('_')[0]}]")
            or entry.get("Name") or path.stem)
    return {"id": path.name, "name": name, "exec": entry["Exec"],
            "mimes": {m for m in entry.get("MimeType", "").split(";") if m}}


def installed_apps():
    global _APPS
    with _APPS_LOCK:
        if _APPS is None:
            _APPS = {}
            for d in _desktop_dirs():
                try:
                    files = sorted(d.glob("*.desktop"))
                except OSError:
                    continue
                for f in files:
                    if f.name not in _APPS:          # le premier dossier gagne (utilisateur avant système)
                        _APPS[f.name] = parse_desktop_file(f)
        return [a for a in _APPS.values() if a]


def mime_name(path):
    return QMimeDatabase().mimeTypeForFile(path).name()


def mime_comment(mime):
    t = QMimeDatabase().mimeTypeForName(mime)
    return t.comment() if t.isValid() and t.comment() else mime


def default_app_id(mime):
    try:
        out = subprocess.run(["xdg-mime", "query", "default", mime], capture_output=True,
                             text=True, timeout=2).stdout.strip()
        return out or None
    except (OSError, subprocess.SubprocessError):
        return None


def candidate_apps(mime):
    """Applications installées pouvant ouvrir ce type (type exact d'abord, puis types parents)."""
    t = QMimeDatabase().mimeTypeForName(mime)
    names = [mime] + [a for a in (t.allAncestors() if t.isValid() else []) if a != "application/octet-stream"]
    seen, result = set(), []
    for n in names:
        for app in sorted((a for a in installed_apps() if n in a["mimes"]), key=lambda a: a["name"].lower()):
            if app["id"] not in seen:
                seen.add(app["id"])
                result.append(app)
    default = default_app_id(mime)
    result.sort(key=lambda a: a["id"] != default)       # l'application par défaut du système en premier
    return [dict(a, default=(a["id"] == default)) for a in result]


def build_exec(exec_str, path):
    """Transforme la ligne Exec d'un .desktop (codes %f, %u…) en commande pour `path`."""
    try:
        parts = shlex.split(exec_str)
    except ValueError:
        return None
    url = QUrl.fromLocalFile(path).toString()
    used = False

    def repl(m):
        nonlocal used
        c = m.group(1)
        if c == "%":
            return "%"
        if c in "ick":
            return ""
        used = True
        return path if c in "fF" else url

    out = [re.sub(r"%([fFuUick%])", repl, a) for a in parts if a not in ("%i", "%c", "%k")]
    if not used:
        out.append(path)
    return out or None


def browse_application(parent):
    path, _ = QFileDialog.getOpenFileName(parent, "Choisir une application", "/usr/bin")
    if not path:
        return None
    return {"name": os.path.basename(path), "exec": shlex.quote(path) + " %f"}


def pick_application(parent, mime):
    """Fenêtre de choix d'une application pour un type de fichier (None si annulé)."""
    apps = candidate_apps(mime)
    names = [a["name"] for a in apps]
    labels = [a["name"] if names.count(a["name"]) == 1 else f'{a["name"]} ({a["id"]})' for a in apps]
    label, ok = QInputDialog.getItem(parent, "Application",
                                     f"Application à utiliser pour « {mime_comment(mime)} » :",
                                     labels + ["Parcourir…"], 0, False)
    if not ok:
        return None
    if label == "Parcourir…":
        return browse_application(parent)
    app = apps[labels.index(label)]
    return {"name": app["name"], "exec": app["exec"]}


# ---------------------------------------------------------------- nouveaux fichiers (clic droit > Nouveau fichier)
def _w_bytes(data, mode=None):
    """Écrivain de fichier simple (création exclusive : n'écrase jamais rien)."""
    def write(path):
        with open(path, "xb") as f:
            f.write(data)
        if mode is not None:
            os.chmod(path, mode)
    return write


def _w_zip(entries, mimetype=None):
    """Écrivain d'archive zip (ODF / OOXML). Pour l'ODF, `mimetype` doit être le premier
    élément, non compressé."""
    def write(path):
        with zipfile.ZipFile(path, "x") as z:
            if mimetype:
                z.writestr(zipfile.ZipInfo("mimetype"), mimetype, compress_type=zipfile.ZIP_STORED)
            for name, data in entries:
                z.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)
    return write


_XML = '<?xml version="1.0" encoding="UTF-8"?>\n'
_ODF_NS = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
           'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
           'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
           'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"')


def _w_odf(mimetype, body):
    content = (f'{_XML}<office:document-content {_ODF_NS} office:version="1.2">'
               f'<office:body>{body}</office:body></office:document-content>')
    manifest = (f'{_XML}<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" '
                f'manifest:version="1.2">'
                f'<manifest:file-entry manifest:full-path="/" manifest:version="1.2" manifest:media-type="{mimetype}"/>'
                f'<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
                f'</manifest:manifest>')
    return _w_zip([("content.xml", content), ("META-INF/manifest.xml", manifest)], mimetype)


def _w_docx():
    ct = (f'{_XML}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          '</Types>')
    rels = (f'{_XML}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '</Relationships>')
    doc = (f'{_XML}<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           '<w:body><w:p/></w:body></w:document>')
    return _w_zip([("[Content_Types].xml", ct), ("_rels/.rels", rels), ("word/document.xml", doc)])


def _w_xlsx():
    ct = (f'{_XML}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
          '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
          '</Types>')
    rels = (f'{_XML}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>')
    wb = (f'{_XML}<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
          '<sheets><sheet name="Feuille1" sheetId="1" r:id="rId1"/></sheets></workbook>')
    wb_rels = (f'{_XML}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
               '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
               '</Relationships>')
    sheet = (f'{_XML}<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             '<sheetData/></worksheet>')
    return _w_zip([("[Content_Types].xml", ct), ("_rels/.rels", rels), ("xl/workbook.xml", wb),
                   ("xl/_rels/workbook.xml.rels", wb_rels), ("xl/worksheets/sheet1.xml", sheet)])


def _w_image(fmt):
    """Image blanche 800×600 (PNG/JPEG), à ouvrir ensuite dans votre éditeur d'images."""
    def write(path):
        open(path, "xb").close()                     # réserve le nom sans rien écraser
        img = QImage(800, 600, QImage.Format_RGB32)
        img.fill(QColor("white"))
        if not img.save(path, fmt):
            raise OSError("impossible d'enregistrer l'image")
    return write


_SVG = (b'<?xml version="1.0" encoding="UTF-8"?>\n'
        b'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="600" viewBox="0 0 800 600">\n'
        b'  <rect width="100%" height="100%" fill="#ffffff"/>\n</svg>\n')
_HTML = (b'<!DOCTYPE html>\n<html lang="fr">\n<head>\n  <meta charset="utf-8">\n'
         b'  <title>Nouvelle page</title>\n</head>\n<body>\n\n</body>\n</html>\n')

# Types proposés dans « Nouveau fichier » ; None = séparateur. `ext` vide : le nom est pris tel quel.
NEW_FILE_TYPES = [
    {"label": "Fichier texte (.txt)", "name": "Nouveau fichier texte", "ext": ".txt", "write": _w_bytes(b"")},
    {"label": "Document Markdown (.md)", "name": "Nouveau document", "ext": ".md", "write": _w_bytes(b"")},
    {"label": "Page web (.html)", "name": "Nouvelle page", "ext": ".html", "write": _w_bytes(_HTML)},
    {"label": "Script shell (.sh)", "name": "nouveau-script", "ext": ".sh",
     "write": _w_bytes(b"#!/bin/sh\n\n", 0o755)},
    {"label": "Script Python (.py)", "name": "nouveau-script", "ext": ".py",
     "write": _w_bytes(b"#!/usr/bin/env python3\n\n")},
    None,
    {"label": "Document LibreOffice Writer (.odt)", "name": "Nouveau document", "ext": ".odt",
     "write": _w_odf("application/vnd.oasis.opendocument.text", "<office:text><text:p/></office:text>")},
    {"label": "Classeur LibreOffice Calc (.ods)", "name": "Nouveau classeur", "ext": ".ods",
     "write": _w_odf("application/vnd.oasis.opendocument.spreadsheet",
                     '<office:spreadsheet><table:table table:name="Feuille1"><table:table-column/>'
                     '<table:table-row><table:table-cell/></table:table-row></table:table></office:spreadsheet>')},
    {"label": "Présentation LibreOffice Impress (.odp)", "name": "Nouvelle présentation", "ext": ".odp",
     "write": _w_odf("application/vnd.oasis.opendocument.presentation",
                     '<office:presentation><draw:page draw:name="Diapositive 1"/></office:presentation>')},
    {"label": "Dessin LibreOffice Draw (.odg)", "name": "Nouveau dessin", "ext": ".odg",
     "write": _w_odf("application/vnd.oasis.opendocument.graphics",
                     '<office:drawing><draw:page draw:name="Page 1"/></office:drawing>')},
    None,
    {"label": "Document Word (.docx)", "name": "Nouveau document", "ext": ".docx", "write": _w_docx()},
    {"label": "Classeur Excel (.xlsx)", "name": "Nouveau classeur", "ext": ".xlsx", "write": _w_xlsx()},
    None,
    {"label": "Image PNG (.png)", "name": "Nouvelle image", "ext": ".png", "write": _w_image("PNG")},
    {"label": "Image JPEG (.jpg)", "name": "Nouvelle image", "ext": ".jpg", "write": _w_image("JPG")},
    {"label": "Image vectorielle SVG (.svg)", "name": "Nouveau dessin", "ext": ".svg", "write": _w_bytes(_SVG)},
    None,
    {"label": "Fichier vide (nom libre)…", "name": "Nouveau fichier", "ext": "", "write": _w_bytes(b"")},
]


def templates_dir():
    """Dossier « Modèles » de l'utilisateur (XDG), ou None s'il n'existe pas / est désactivé."""
    candidates = []
    try:
        for line in (Path.home() / ".config" / "user-dirs.dirs").read_text(encoding="utf-8").splitlines():
            m = re.match(r'\s*XDG_TEMPLATES_DIR\s*=\s*"(.*)"\s*$', line)
            if m:
                candidates.append(Path(m.group(1).replace("$HOME", str(Path.home()))))
    except OSError:
        pass
    candidates.append(Path.home() / "Templates")
    for d in candidates:
        if d != Path.home() and d.is_dir():
            return d
    return None


def user_templates(limit=60):
    """Fichiers du dossier Modèles (non cachés), triés par nom."""
    d = templates_dir()
    if d is None:
        return []
    try:
        files = [f for f in sorted(d.iterdir(), key=lambda f: f.name.lower())
                 if f.is_file() and not f.name.startswith(".")]
    except OSError:
        return []
    return files[:limit]


def free_name(directory, name):
    """Premier nom libre dans `directory` : « Nom.ext », « Nom 2.ext », « Nom 3.ext »…"""
    stem, ext = os.path.splitext(name)
    candidate, n = name, 1
    while os.path.lexists(os.path.join(directory, candidate)):
        n += 1
        candidate = f"{stem} {n}{ext}"
    return candidate


# ---------------------------------------------------------------- utilitaires fichiers & droits
def add_action(menu, text, slot, enabled=True):
    a = QAction(text, menu)
    a.setEnabled(enabled)
    a.triggered.connect(lambda _=False: slot())
    menu.addAction(a)
    return a


def chmod_with_elevation(parent, path, mode_bits):
    """Applique `mode_bits` sur `path` ; demande les droits root si nécessaire.
    Renvoie (ok: bool, message: str)."""
    octal_str = f"{stat.S_IMODE(mode_bits):04o}"
    try:
        os.chmod(path, stat.S_IMODE(mode_bits))
        return True, f"Droits mis à jour ({octal_str})."
    except OSError as e:
        if e.errno not in (errno.EACCES, errno.EPERM):
            return False, f"Erreur lors de la modification des droits :\n{e}"

    ask = QMessageBox.question(
        parent,
        "Droits root requis",
        f"L'accès est refusé pour modifier les droits de « {path} ».\n"
        f"Voulez-vous appliquer le mode {octal_str} en tant que root ?",
        QMessageBox.Yes | QMessageBox.No,
        QMessageBox.Yes,
    )
    if ask != QMessageBox.Yes:
        return False, "Modification annulée."

    if shutil.which("pkexec"):
        cmd = ["pkexec", "chmod", octal_str, path]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if proc.returncode == 0:
                return True, f"Droits mis à jour ({octal_str}) via root."
            err = (proc.stderr or proc.stdout or "").strip() or f"Code de retour {proc.returncode}"
            return False, f"Échec de l'élévation root :\n{err}"
        except (OSError, subprocess.SubprocessError) as e:
            return False, f"Impossible d'exécuter pkexec :\n{e}"

    # Secours : sudo dans un terminal si pkexec n'est pas installé
    term_cmd = terminal_command(load_state(), os.path.dirname(path) or "/")
    if term_cmd:
        shell_cmd = (
            f"sudo chmod {shlex.quote(octal_str)} {shlex.quote(path)}; "
            "echo; read -p 'Appuyez sur Entrée pour fermer...'"
        )
        try:
            subprocess.run(term_cmd + ["-e", "sh", "-c", shell_cmd], check=False)
            try:
                st_after = os.stat(path)
                if stat.S_IMODE(st_after.st_mode) == stat.S_IMODE(mode_bits):
                    return True, f"Droits mis à jour ({octal_str}) via sudo."
            except OSError:
                pass
            return False, "Vérifiez si la commande sudo s'est terminée sans erreur."
        except (OSError, subprocess.SubprocessError) as e:
            return False, f"Impossible de lancer le terminal pour sudo :\n{e}"

    return False, "Aucun outil d'élévation de privilèges (pkexec ou terminal avec sudo) n'est disponible."


class PermissionsDialog(QDialog):
    """Affiche et permet de modifier les droits d'accès d'un fichier ou dossier (avec root si besoin)."""

    PERM_BITS = [
        ("owner", "r", stat.S_IRUSR),
        ("owner", "w", stat.S_IWUSR),
        ("owner", "x", stat.S_IXUSR),
        ("group", "r", stat.S_IRGRP),
        ("group", "w", stat.S_IWGRP),
        ("group", "x", stat.S_IXGRP),
        ("other", "r", stat.S_IROTH),
        ("other", "w", stat.S_IWOTH),
        ("other", "x", stat.S_IXOTH),
    ]

    SPECIAL_BITS = [
        ("setuid", "SetUID (u+s)", stat.S_ISUID),
        ("setgid", "SetGID (g+s)", stat.S_ISGID),
        ("sticky", "Sticky (+t)", stat.S_ISVTX),
    ]

    def __init__(self, parent, path):
        super().__init__(parent)
        self.path = path
        self._syncing = False
        self.setWindowTitle(f"Droits d'accès — {os.path.basename(path) or path}")
        self.setMinimumWidth(460)

        self.info_label = QLabel()
        self.info_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.info_label.setWordWrap(True)

        grid = QGridLayout()
        grid.addWidget(QLabel("Catégorie"), 0, 0)
        grid.addWidget(QLabel("Lecture (r)"), 0, 1, Qt.AlignCenter)
        grid.addWidget(QLabel("Écriture (w)"), 0, 2, Qt.AlignCenter)
        grid.addWidget(QLabel("Exécution (x)"), 0, 3, Qt.AlignCenter)

        self._boxes = {}
        rows_meta = [("owner", "Propriétaire"), ("group", "Groupe"), ("other", "Autres")]
        for r_idx, (scope, label_txt) in enumerate(rows_meta, start=1):
            grid.addWidget(QLabel(label_txt), r_idx, 0)
            for col_name, c_idx in (("r", 1), ("w", 2), ("x", 3)):
                cb = QCheckBox()
                cb.toggled.connect(self._on_checkboxes_changed)
                self._boxes[(scope, col_name)] = cb
                grid.addWidget(cb, r_idx, c_idx, Qt.AlignCenter)

        special_row = QHBoxLayout()
        self._special_boxes = {}
        for key, txt, _bit in self.SPECIAL_BITS:
            cb = QCheckBox(txt)
            cb.toggled.connect(self._on_checkboxes_changed)
            self._special_boxes[key] = cb
            special_row.addWidget(cb)

        octal_row = QHBoxLayout()
        self.octal_edit = QLineEdit()
        self.octal_edit.setMaxLength(4)
        self.octal_edit.setMaximumWidth(90)
        self.octal_edit.setPlaceholderText("0755")
        self.octal_edit.textEdited.connect(self._on_octal_edited)
        self.symbolic_preview = QLabel()
        octal_row.addWidget(QLabel("Mode octal :"))
        octal_row.addWidget(self.octal_edit)
        octal_row.addWidget(self.symbolic_preview, 1)

        self.status_label = QLabel()
        self.status_label.setWordWrap(True)

        self.apply_btn = QPushButton("Appliquer")
        self.apply_btn.setDefault(True)
        self.apply_btn.clicked.connect(self._apply)
        close_btn = QPushButton("Fermer")
        close_btn.clicked.connect(self.close)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_row.addWidget(self.apply_btn)
        btn_row.addWidget(close_btn)

        lay = QVBoxLayout(self)
        lay.addWidget(self.info_label)
        lay.addLayout(grid)
        lay.addLayout(special_row)
        lay.addLayout(octal_row)
        lay.addWidget(self.status_label)
        lay.addLayout(btn_row)

        self._reload_from_disk()

    def _reload_from_disk(self):
        try:
            lst = os.lstat(self.path)
            is_link = stat.S_ISLNK(lst.st_mode)
            st = os.stat(self.path)
        except OSError as e:
            self.info_label.setText(f"Impossible de lire « {self.path} » :\n{e}")
            self.apply_btn.setEnabled(False)
            return

        mode = st.st_mode
        perm_bits = stat.S_IMODE(mode)
        try:
            owner = pwd.getpwuid(st.st_uid).pw_name
        except KeyError:
            owner = str(st.st_uid)
        try:
            group = grp.getgrgid(st.st_gid).gr_name
        except KeyError:
            group = str(st.st_gid)

        kind = "Dossier" if stat.S_ISDIR(mode) else ("Lien symbolique" if is_link else "Fichier")
        link_info = ""
        if is_link:
            try:
                link_info = f"\nCible du lien : {os.readlink(self.path)}"
            except OSError:
                link_info = "\nCible du lien : illisible"

        access_info = (
            f"Lecture : {'oui' if os.access(self.path, os.R_OK) else 'non'} | "
            f"Écriture : {'oui' if os.access(self.path, os.W_OK) else 'non'} | "
            f"Exécution : {'oui' if os.access(self.path, os.X_OK) else 'non'}"
        )

        self.info_label.setText(
            f"Chemin : {self.path}\n"
            f"Type : {kind}{link_info}\n"
            f"Propriétaire : {owner} ({st.st_uid})   |   Groupe : {group} ({st.st_gid})\n"
            f"Droits actuels : {stat.filemode(mode)} ({perm_bits:04o})\n"
            f"Accès utilisateur courant : {access_info}"
        )
        self._set_mode_ui(perm_bits)
        self.apply_btn.setEnabled(not is_link or os.path.exists(self.path))

    def _set_mode_ui(self, bits):
        bits = stat.S_IMODE(bits)
        self._syncing = True
        try:
            for scope, kind, mask in self.PERM_BITS:
                self._boxes[(scope, kind)].setChecked(bool(bits & mask))
            for key, _txt, mask in self.SPECIAL_BITS:
                self._special_boxes[key].setChecked(bool(bits & mask))
            self.octal_edit.setText(f"{bits:04o}")
            self.symbolic_preview.setText(f"Aperçu : {stat.filemode(stat.S_IFREG | bits)[1:]}")
            self.status_label.setText("")
        finally:
            self._syncing = False

    def _collect_bits(self):
        bits = 0
        for scope, kind, mask in self.PERM_BITS:
            if self._boxes[(scope, kind)].isChecked():
                bits |= mask
        for key, _txt, mask in self.SPECIAL_BITS:
            if self._special_boxes[key].isChecked():
                bits |= mask
        return bits

    def _on_checkboxes_changed(self):
        if self._syncing:
            return
        bits = self._collect_bits()
        self._syncing = True
        try:
            self.octal_edit.setText(f"{bits:04o}")
            self.symbolic_preview.setText(f"Aperçu : {stat.filemode(stat.S_IFREG | bits)[1:]}")
            self.status_label.setText("")
        finally:
            self._syncing = False

    def _on_octal_edited(self, text):
        if self._syncing:
            return
        cleaned = text.strip()
        if not cleaned:
            return
        if not re.fullmatch(r"[0-7]{1,4}", cleaned):
            self.status_label.setText("Mode octal invalide (chiffres de 0 à 7 uniquement).")
            return
        bits = int(cleaned, 8)
        self._syncing = True
        try:
            for scope, kind, mask in self.PERM_BITS:
                self._boxes[(scope, kind)].setChecked(bool(bits & mask))
            for key, _txt, mask in self.SPECIAL_BITS:
                self._special_boxes[key].setChecked(bool(bits & mask))
            self.symbolic_preview.setText(f"Aperçu : {stat.filemode(stat.S_IFREG | bits)[1:]}")
            self.status_label.setText("")
        finally:
            self._syncing = False

    def _apply(self):
        cleaned = self.octal_edit.text().strip()
        if cleaned and not re.fullmatch(r"[0-7]{1,4}", cleaned):
            QMessageBox.warning(self, "Mode invalide", "Saisissez un mode octal valide (ex. 0755 ou 0644).")
            return
        bits = int(cleaned, 8) if cleaned else self._collect_bits()
        ok, msg = chmod_with_elevation(self, self.path, bits)
        self._reload_from_disk()
        self.status_label.setText(msg)
        if not ok and "annulée" not in msg.lower():
            QMessageBox.warning(self, "Modification des droits", msg)


def remove_path(p):
    if os.path.isdir(p) and not os.path.islink(p):
        shutil.rmtree(p)
    else:
        os.remove(p)


def trash_base():
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "Trash"


def find_in_trash(orig):
    """Retrouve dans la corbeille personnelle l'élément le plus récent venant de `orig`."""
    base = trash_base()
    best, best_t = None, -1.0
    try:
        for info in (base / "info").glob("*.trashinfo"):
            try:
                m = re.search(r"^Path=(.*)$", info.read_text(encoding="utf-8"), re.M)
                if m and unquote(m.group(1)) == orig and info.stat().st_mtime >= best_t:
                    best, best_t = info.name[: -len(".trashinfo")], info.stat().st_mtime
            except OSError:
                continue
    except OSError:
        return None
    if best and (base / "files" / best).exists():
        return str(base / "files" / best)
    return None


def trash_item(path):
    """Met `path` à la corbeille.
    Renvoie None (échec), "" (fait, mais non annulable) ou le chemin dans la corbeille."""
    if QFile.moveToTrash(path):                  # corbeille gérée par Qt (y compris autres disques)
        return find_in_trash(path) or ""
    base = trash_base()                          # secours : corbeille FreeDesktop personnelle
    files, infos = base / "files", base / "info"
    info = None
    try:
        files.mkdir(parents=True, exist_ok=True)
        infos.mkdir(parents=True, exist_ok=True)
        stem, ext = os.path.splitext(os.path.basename(path))
        name, n = stem + ext, 1
        while (files / name).exists() or (infos / f"{name}.trashinfo").exists():
            n += 1
            name = f"{stem}.{n}{ext}"
        info = infos / f"{name}.trashinfo"
        info.write_text("[Trash Info]\nPath=%s\nDeletionDate=%s\n" % (
            quote(os.path.abspath(path), safe="/"), datetime.now().strftime("%Y-%m-%dT%H:%M:%S")),
            encoding="utf-8")
        shutil.move(path, str(files / name))
        return str(files / name)
    except (OSError, shutil.Error):
        if info is not None:
            try:
                info.unlink()
            except OSError:
                pass
        return None


def human_size(n):
    if n < 1024:
        return f"{n} o"
    for unit in ("Ko", "Mo", "Go", "To"):
        n /= 1024
        if n < 1024 or unit == "To":
            return f"{n:.1f} {unit}"


def unique_copy_path(dst_dir, name):
    """Nom libre du type « fichier (copie).txt » quand on copie dans le même dossier."""
    full = os.path.join(dst_dir, name)
    stem, ext = (name, "") if os.path.isdir(full) else os.path.splitext(name)
    n = 1
    while True:
        tag = "(copie)" if n == 1 else f"(copie {n})"
        cand = os.path.join(dst_dir, f"{stem} {tag}{ext}")
        if not os.path.lexists(cand):
            return cand
        n += 1


def backup_item(path):
    """Met de côté un élément qui va être remplacé (pour pouvoir annuler)."""
    d = UNDO_DIR / uuid.uuid4().hex
    d.mkdir(parents=True, exist_ok=True)
    target = d / os.path.basename(path)
    shutil.move(path, str(target))
    return str(target)


def restore_backup(backup, dst):
    shutil.move(backup, dst)
    shutil.rmtree(Path(backup).parent, ignore_errors=True)


def drop_backup(backup):
    if backup:
        shutil.rmtree(Path(backup).parent, ignore_errors=True)


# ---------------------------------------------------------------- widgets
class DropMixin:
    """Accepte le dépôt de fichiers (venant d'un volet, de l'arborescence ou d'une autre appli).
    Le déplacement/la copie est réalisé par la fenêtre principale via filesDropped."""

    def drop_target(self, pos):  # à surcharger : dossier cible ou None
        return None

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if not e.mimeData().hasUrls():
            return super().dragMoveEvent(e)
        super().dragMoveEvent(e)  # indicateur visuel + défilement automatique
        if self.drop_target(e.position().toPoint()):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dropEvent(self, e):
        md = e.mimeData()
        if not md.hasUrls():
            return super().dropEvent(e)
        target = self.drop_target(e.position().toPoint())
        paths = [u.toLocalFile() for u in md.urls() if u.isLocalFile()]
        internal = e.source() is not None
        move = internal and e.dropAction() == Qt.MoveAction
        self.setState(QAbstractItemView.NoState)
        self.viewport().update()
        e.setDropAction(Qt.MoveAction if move else Qt.CopyAction)
        e.accept()
        if target and paths:
            self.filesDropped.emit(paths, target, move)


class FileView(DropMixin, QTreeView):
    """Une vue détaillée d'un dossier (un onglet)."""
    pathChanged = Signal(str)
    filesDropped = Signal(list, str, bool)
    renamed = Signal(str, str)   # ancien chemin complet, nouveau chemin complet
    fileActivated = Signal(str)  # un fichier (pas un dossier) doit être ouvert

    def __init__(self, path, show_hidden=False):
        super().__init__()
        self.path = str(Path.home())
        self.fs = QFileSystemModel(self)
        self.fs.setReadOnly(False)
        self.fs.setNameFilterDisables(False)
        self.fs.fileRenamed.connect(
            lambda d, old, new: self.renamed.emit(os.path.join(d, old), os.path.join(d, new)))
        self.setModel(self.fs)
        self.set_show_hidden(show_hidden)

        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSortingEnabled(True)
        self.sortByColumn(0, Qt.AscendingOrder)
        self.setUniformRowHeights(True)
        self.setRootIsDecorated(False)
        self.setAlternatingRowColors(True)
        self.setColumnWidth(0, 260)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setContextMenuPolicy(Qt.CustomContextMenu)

        self.doubleClicked.connect(self.open_index)
        self.navigate(path)
        self._zoom = 1.0
        self._base_widths = {c: self.columnWidth(c) for c in range(4)}

    def set_zoom(self, factor):
        """Adapte la taille des icônes et des colonnes à la taille du texte (1.0 = normale)."""
        if abs(factor - self._zoom) < 0.01:
            return
        self._zoom = factor
        if abs(factor - 1.0) < 0.01:
            self.setIconSize(QSize())                 # taille d'icône par défaut du style
        else:
            side = round(16 * factor)
            self.setIconSize(QSize(side, side))
        gentle = 1 + (factor - 1) * 0.6                # les colonnes ont déjà de la marge : croissance plus douce
        for col, width in self._base_widths.items():
            self.setColumnWidth(col, round(width * gentle))

    # -- navigation ---------------------------------------------------
    def navigate(self, path):
        path = os.path.abspath(os.path.expanduser(path))
        if not os.path.isdir(path):
            path = str(Path.home())
        self.path = path
        self.setRootIndex(self.fs.setRootPath(path))
        self.pathChanged.emit(path)

    def go_up(self):
        self.navigate(os.path.dirname(self.path))

    def open_index(self, idx):
        p = self.fs.filePath(idx)
        if os.path.isdir(p):
            self.navigate(p)
        else:
            self.fileActivated.emit(p)

    def selected_paths(self):
        return [self.fs.filePath(i) for i in self.selectionModel().selectedRows(0)]

    def select_path(self, path):
        """Sélectionne et fait défiler jusqu'à `path` (s'il est affiché dans ce dossier)."""
        idx = self.fs.index(path)
        if idx.isValid():
            self.selectionModel().select(
                idx, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)
            self.setCurrentIndex(idx)
            self.scrollTo(idx, QAbstractItemView.PositionAtCenter)
            self.setFocus()

    # -- glisser-déposer ----------------------------------------------
    def startDrag(self, supportedActions):
        paths = self.selected_paths()
        if not paths:
            return
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(p) for p in paths])
        drag = QDrag(self)
        drag.setMimeData(mime)
        # Par défaut : déplacer. Ctrl enfoncé : copier. L'opération est faite par la fenêtre.
        drag.exec(Qt.CopyAction | Qt.MoveAction, Qt.MoveAction)

    def drop_target(self, pos):
        idx = self.indexAt(pos)
        if idx.isValid():
            p = self.fs.filePath(idx)
            if os.path.isdir(p):
                return p
        return self.path

    # -- options ------------------------------------------------------
    def set_show_hidden(self, show):
        flags = QDir.AllEntries | QDir.NoDotAndDotDot | QDir.AllDirs
        if show:
            flags |= QDir.Hidden
        self.fs.setFilter(flags)

    def set_filter_text(self, text):
        self.fs.setNameFilters([f"*{text}*"] if text else [])

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            idx = self.currentIndex()
            if idx.isValid():
                self.open_index(idx.siblingAtColumn(0))
                return
        if e.key() == Qt.Key_Backspace:
            self.go_up()
            return
        super().keyPressEvent(e)


class DirTree(DropMixin, QTreeView):
    """Panneau d'arborescence (dossiers uniquement) affiché à gauche."""
    filesDropped = Signal(list, str, bool)

    def __init__(self, show_hidden=False):
        super().__init__()
        self.fs = QFileSystemModel(self)
        self.fs.setReadOnly(False)
        self.set_show_hidden(show_hidden)
        self.fs.setRootPath("/")
        self.setModel(self.fs)
        for col in (1, 2, 3):
            self.hideColumn(col)
        self.setHeaderHidden(True)
        # La colonne s'adapte à la largeur du contenu (et non à celle du panneau) :
        # une barre de défilement horizontale apparaît quand l'arborescence est trop large.
        header = self.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setUniformRowHeights(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DropOnly)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setMinimumWidth(120)
        self._zoom = 1.0

    def set_zoom(self, factor):
        if abs(factor - self._zoom) < 0.01:
            return
        self._zoom = factor
        if abs(factor - 1.0) < 0.01:
            self.setIconSize(QSize())
        else:
            side = round(16 * factor)
            self.setIconSize(QSize(side, side))

    def set_show_hidden(self, show):
        flags = QDir.AllDirs | QDir.NoDotAndDotDot
        if show:
            flags |= QDir.Hidden
        self.fs.setFilter(flags)

    def reveal(self, path):
        """Déplie l'arborescence jusqu'à `path` et le sélectionne."""
        idx = self.fs.index(path)
        if not idx.isValid():
            return
        p = idx.parent()
        while p.isValid():
            self.expand(p)
            p = p.parent()
        self.setCurrentIndex(idx)
        QTimer.singleShot(60, lambda: self.scrollTo(idx, QAbstractItemView.PositionAtCenter))

    def drop_target(self, pos):
        idx = self.indexAt(pos)
        return self.fs.filePath(idx) if idx.isValid() else None


class Tabs(QTabWidget):
    def bar(self):
        return self.tabBar()


class Pane(QFrame):
    """Un volet : barre d'adresse, filtre et onglets."""
    currentPathChanged = Signal(str)
    contextRequested = Signal(object, object)
    filesDropped = Signal(list, str, bool)
    renamed = Signal(str, str)
    consoleRequested = Signal(str)
    openFileRequested = Signal(str)

    def __init__(self, index, paths, show_hidden):
        super().__init__()
        self.index = index
        self.show_hidden = show_hidden
        self._active = False
        self._active_color = "#3584e4"
        self._colors = {}             # couleurs propres à ce volet (voir PANE_COLOR_FIELDS)
        self._view_font = None
        self._zoom = 1.0
        self.setObjectName("pane")
        self.setFrameShape(QFrame.NoFrame)    # l'entourage est dessiné par paintEvent

        self.up_btn = QToolButton(text="⬆")
        self.up_btn.setToolTip("Dossier parent (Retour arrière)")
        self.path_edit = QLineEdit()
        self.filter_edit = QLineEdit(placeholderText="Filtrer…")
        self.filter_edit.setMaximumWidth(130)
        self.filter_edit.setClearButtonEnabled(True)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(self.up_btn)
        top.addWidget(self.path_edit, 1)
        top.addWidget(self.filter_edit)

        self.tabs = Tabs()
        self.tabs.setTabsClosable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.setMovable(True)
        plus = QToolButton(text="+")
        plus.setToolTip("Nouvel onglet (Ctrl+T)")
        plus.clicked.connect(lambda: self.add_tab(self.current().path))
        self.tabs.setCornerWidget(plus, Qt.TopRightCorner)
        bar = self.tabs.bar()
        bar.setContextMenuPolicy(Qt.CustomContextMenu)
        bar.customContextMenuRequested.connect(self._tab_menu)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(5, 5, 5, 5)    # 2 px d'entourage + 3 px de marge
        lay.addLayout(top)
        lay.addWidget(self.tabs)

        self.up_btn.clicked.connect(lambda: self.current().go_up())
        self.path_edit.returnPressed.connect(self._go_typed_path)
        self.filter_edit.textChanged.connect(lambda t: self._apply_filter())
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(lambda _: self._sync())

        for p in paths:
            self.add_tab(p)
        self.set_active(False)

    def current(self):
        return self.tabs.currentWidget()

    def add_tab(self, path):
        view = FileView(path, self.show_hidden)
        if self._view_font is not None:
            view.setFont(self._view_font)
        view.set_zoom(self._zoom)
        view.set_filter_text(self.filter_edit.text())
        view.pathChanged.connect(lambda p, v=view: self._on_path(v, p))
        view.customContextMenuRequested.connect(
            lambda pos, v=view: self.contextRequested.emit(v, pos))
        view.filesDropped.connect(self.filesDropped)
        view.renamed.connect(self.renamed)
        view.fileActivated.connect(self.openFileRequested)
        i = self.tabs.addTab(view, "")
        self._on_path(view, view.path)
        self.tabs.setCurrentIndex(i)
        return view

    def close_tab(self, i):
        if self.tabs.count() > 1:
            w = self.tabs.widget(i)
            self.tabs.removeTab(i)
            w.deleteLater()

    def _close_widgets(self, widgets):
        for w in widgets:
            if self.tabs.count() > 1:
                self.tabs.removeTab(self.tabs.indexOf(w))
                w.deleteLater()

    def set_paths(self, paths):
        """Remplace tous les onglets (changement de profil)."""
        old = [self.tabs.widget(i) for i in range(self.tabs.count())]
        self.filter_edit.clear()
        for p in (paths or [str(Path.home())]):
            self.add_tab(p)
        self._close_widgets(old)
        self.tabs.setCurrentIndex(0)

    def tab_paths(self):
        return [self.tabs.widget(i).path for i in range(self.tabs.count())]

    def set_hidden(self, show):
        self.show_hidden = show
        for i in range(self.tabs.count()):
            self.tabs.widget(i).set_show_hidden(show)

    def set_view_font(self, font, zoom=1.0):
        self._view_font = font
        self._zoom = zoom
        f = font if font is not None else QApplication.font()
        for i in range(self.tabs.count()):
            self.tabs.widget(i).setFont(f)
            self.tabs.widget(i).set_zoom(zoom)

    def set_active_border_color(self, color):
        self._active_color = color or "#3584e4"
        self.set_active(self._active)

    def set_active(self, active):
        self._active = active
        self.update()

    def _border_color(self):
        own = self._colors.get("border")
        if own:   # entourage personnalisé : pleine couleur si actif, atténué sinon
            if self._active:
                return QColor(own)
            bg = self._colors.get("view_bg") or QApplication.palette().color(QPalette.Base).name()
            return blend_color(own, bg, 0.45)
        return QColor(self._active_color) if self._active else self.palette().color(QPalette.Mid)

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setPen(QPen(self._border_color(), 2))
        p.drawRect(self.rect().adjusted(1, 1, -1, -1))

    # -- couleurs propres au volet ------------------------------------
    def colors(self):
        return dict(self._colors)

    def theme_colors(self):
        """Couleurs effectives du thème général (affichées quand un champ n'est pas personnalisé)."""
        pal = QApplication.palette()
        return {
            "view_bg": pal.color(QPalette.Base).name(),
            "view_fg": pal.color(QPalette.Text).name(),
            "view_alt_bg": pal.color(QPalette.AlternateBase).name(),
            "selection_bg": pal.color(QPalette.Highlight).name(),
            "selection_fg": pal.color(QPalette.HighlightedText).name(),
            "window_bg": pal.color(QPalette.Window).name(),
            "window_fg": pal.color(QPalette.WindowText).name(),
            "border": self._active_color,
        }

    def set_colors(self, colors):
        self._colors = clean_pane_colors(colors)
        self.setPalette(pane_palette(self._colors) if self._colors else QPalette())
        self.setAutoFillBackground(bool(self._colors.get("window_bg")))
        self.update()

    def edit_colors(self):
        PaneColorsDialog(self).exec()

    def _tab_menu(self, pos):
        """Clic droit sur la barre d'onglets : ajouter / retirer des onglets."""
        bar = self.tabs.bar()
        i = bar.tabAt(pos)
        n = self.tabs.count()
        path = self.tabs.widget(i).path if i >= 0 else self.current().path
        menu = QMenu(self)
        add_action(menu, "Nouvel onglet", lambda: self.add_tab(path))
        add_action(menu, "Ouvrir une console ici", lambda: self.consoleRequested.emit(path))
        add_action(menu, "Couleurs de ce volet…", self.edit_colors)
        if i >= 0:
            menu.addSeparator()
            keep = self.tabs.widget(i)
            right = [self.tabs.widget(j) for j in range(i + 1, n)]
            others = [self.tabs.widget(j) for j in range(n) if j != i]
            add_action(menu, "Fermer l'onglet", lambda: self.close_tab(self.tabs.indexOf(keep)), n > 1)
            add_action(menu, "Fermer les autres onglets", lambda: self._close_widgets(others), n > 1)
            add_action(menu, "Fermer les onglets à droite", lambda: self._close_widgets(right), bool(right))
        menu.exec(bar.mapToGlobal(pos))

    def _apply_filter(self):
        for i in range(self.tabs.count()):
            self.tabs.widget(i).set_filter_text(self.filter_edit.text())

    def _go_typed_path(self):
        self.current().navigate(self.path_edit.text())
        self.current().setFocus()

    def _on_path(self, view, path):
        i = self.tabs.indexOf(view)
        if i >= 0:
            self.tabs.setTabText(i, os.path.basename(path) or "/")
            self.tabs.setTabToolTip(i, path)
        if view is self.current():
            self.path_edit.setText(path)
            self.currentPathChanged.emit(path)

    def _sync(self):
        if self.current():
            self.path_edit.setText(self.current().path)
            self.currentPathChanged.emit(self.current().path)


class ColorPickerDialog(QDialog):
    """Palette de couleurs nommées : le nom de la couleur s'affiche en infobulle au survol."""

    def __init__(self, parent, current, title):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.chosen = None
        cur = self._current = QColor(current).name()
        lay = QVBoxLayout(self)
        grid = QGridLayout()
        grid.setSpacing(4)
        for i, (name, hexv) in enumerate(NAMED_COLORS):
            b = QPushButton()
            b.setFixedSize(34, 34)
            b.setToolTip(f"{name} ({hexv})")
            b.setStyleSheet(
                f"QPushButton {{ background-color: {hexv}; border-radius: 4px; "
                f"border: {'3px solid palette(highlight)' if hexv == cur else '1px solid palette(mid)'}; }}"
                f"QPushButton:hover {{ border: 3px solid palette(text); }}")
            b.clicked.connect(lambda _=False, h=hexv: self._choose(h))
            grid.addWidget(b, i // 8, i % 8)
        lay.addLayout(grid)
        self.current_lbl = QLabel(f"Couleur actuelle : {color_label(cur)}")
        lay.addWidget(self.current_lbl)
        row = QHBoxLayout()
        other = QPushButton("Autre couleur…")
        other.setToolTip("Ouvre le sélecteur complet (toutes les teintes, code hexadécimal)")
        other.clicked.connect(self._other)
        cancel = QPushButton("Annuler")
        cancel.clicked.connect(self.reject)
        row.addWidget(other)
        row.addStretch(1)
        row.addWidget(cancel)
        lay.addLayout(row)

    def _choose(self, hexv):
        self.chosen = hexv
        self.accept()

    def _other(self):
        c = QColorDialog.getColor(QColor(self._current), self, "Choisir une couleur")
        if c.isValid():
            self.chosen = c.name()
            self.accept()


class PaneColorsDialog(QDialog):
    """Couleurs d'un seul volet, avec aperçu en direct sur le volet lui-même."""

    def __init__(self, pane):
        super().__init__(pane)
        self.pane = pane
        self.setWindowTitle(f"Couleurs du volet {pane.index + 1}")
        self._orig = pane.colors()
        self._colors = pane.colors()
        self._theme = pane.theme_colors()
        self._buttons = {}
        self._others = []

        lay = QVBoxLayout(self)
        intro = QLabel("Ces couleurs ne concernent que ce volet. Un champ « thème » suit les couleurs "
                       "générales (Édition > Préférences).")
        intro.setWordWrap(True)
        lay.addWidget(intro)

        # Jeux de couleurs prêts à l'emploi
        self.preset_box = QComboBox()
        self.preset_box.setIconSize(QSize(60, 22))
        self.preset_box.addItem("Jeux de couleurs prêts à l'emploi…")
        for name, cols in PANE_PRESETS:
            self.preset_box.addItem(preset_icon(cols), name)
            worst = min(contrast_ratio(cols["view_fg"], cols["view_bg"]),
                        contrast_ratio(cols["selection_fg"], cols["selection_bg"]))
            self.preset_box.setItemData(self.preset_box.count() - 1,
                                        f"{name} — contraste du texte : {worst:.1f}:1", Qt.ToolTipRole)
        self.preset_box.activated.connect(self._preset_chosen)
        lay.addWidget(self.preset_box)

        grid = QGridLayout()
        for r, (key, label) in enumerate(PANE_COLOR_FIELDS):
            grid.addWidget(QLabel(label), r, 0)
            btn = QPushButton()
            btn.setMinimumWidth(110)
            btn.clicked.connect(lambda _=False, k=key: self._pick(k))
            clear = QToolButton(text="↺")
            clear.setToolTip("Revenir à la couleur du thème")
            clear.clicked.connect(lambda _=False, k=key: self._clear(k))
            grid.addWidget(btn, r, 1)
            grid.addWidget(clear, r, 2)
            self._buttons[key] = btn
        lay.addLayout(grid)

        self.contrast_lbl = QLabel()
        self.contrast_lbl.setWordWrap(True)
        lay.addWidget(self.contrast_lbl)

        # Copie vers les autres volets (appliquée seulement si on valide avec OK)
        others = [p for p in getattr(pane.window(), "panes", []) if p is not pane]
        if others:
            lay.addWidget(QLabel("Appliquer aussi ces couleurs à :"))
            row = QHBoxLayout()
            self.all_cb = QCheckBox("Tous les autres")
            self.all_cb.toggled.connect(self._toggle_all)
            row.addWidget(self.all_cb)
            for o in others:
                cb = QCheckBox(f"Volet {o.index + 1}")
                cb.setToolTip(f"Remplace les couleurs actuelles du volet {o.index + 1} à la validation")
                cb.toggled.connect(self._sync_all)
                row.addWidget(cb)
                self._others.append((o, cb))
            row.addStretch(1)
            lay.addLayout(row)

        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        reset = box.addButton("Tout remettre au thème", QDialogButtonBox.ResetRole)
        reset.clicked.connect(self._reset)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)
        self._refresh()

    def _effective(self, key):
        return self._colors.get(key) or self._theme[key]

    def _pick(self, key):
        label = dict(PANE_COLOR_FIELDS)[key]
        dlg = ColorPickerDialog(self, self._effective(key), label)
        if dlg.exec() == QDialog.Accepted and dlg.chosen:
            self._colors[key] = dlg.chosen
            self._refresh()

    def _clear(self, key):
        self._colors.pop(key, None)
        self._refresh()

    def _reset(self):
        self._colors = {}
        self._refresh()

    def _preset_chosen(self, index):
        if index > 0:
            self._colors = dict(PANE_PRESETS[index - 1][1])
        self.preset_box.setCurrentIndex(0)
        self._refresh()

    def _toggle_all(self, on):
        for _o, cb in self._others:
            cb.setChecked(on)

    def _sync_all(self, _checked=False):
        self.all_cb.blockSignals(True)
        self.all_cb.setChecked(all(cb.isChecked() for _o, cb in self._others))
        self.all_cb.blockSignals(False)

    def _refresh(self):
        for key, btn in self._buttons.items():
            col = self._effective(key)
            fg = "#000000" if contrast_ratio(col, "#000000") >= contrast_ratio(col, "#ffffff") else "#ffffff"
            btn.setText(self._colors[key] if key in self._colors else "thème")
            btn.setStyleSheet(f"background-color: {col}; color: {fg};")
            btn.setToolTip(color_label(col) if key in self._colors else f"Couleur du thème : {color_label(col)}")
        self.pane.set_colors(self._colors)            # aperçu en direct
        e = self._effective
        worst = min(contrast_ratio(e("view_fg"), e("view_bg")), contrast_ratio(e("view_fg"), e("view_alt_bg")),
                    contrast_ratio(e("selection_fg"), e("selection_bg")),
                    contrast_ratio(e("window_fg"), e("window_bg")))
        self.contrast_lbl.setText(f"Contraste du texte le plus faible de ce volet : {worst:.1f}:1 "
                                  f"— {contrast_verdict(worst)}.")

    def accept(self):
        for other, cb in self._others:
            if cb.isChecked():
                other.set_colors(self._colors)
        super().accept()

    def reject(self):
        self.pane.set_colors(self._orig)               # annule l'aperçu (rien n'est copié)
        super().reject()


class PreferencesDialog(QDialog):
    """Préférences : console, ouverture des fichiers et apparence du profil courant."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Préférences")
        self.setMinimumWidth(680)
        st = load_state()
        self.assoc = {k: dict(v) for k, v in (st.get("associations") or {}).items() if isinstance(v, dict)}
        self.appearance = normalize_appearance(win.appearance)
        self._presets = preset_themes()

        # -- onglet « Console »
        self.combo = QComboBox()
        for exe, label, _args in installed_terminals():
            self.combo.addItem(f"{label}  ({exe})", exe)
        self.combo.addItem("Commande personnalisée…", "custom")
        choice = st.get("terminal")
        idx = self.combo.findData(choice) if choice else 0
        self.combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.custom = QLineEdit(st.get("terminal_custom", "") or "")
        self.custom.setPlaceholderText("ma-console --working-directory {dir}")
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color: palette(mid);")
        test = QPushButton("Tester dans le dossier courant")
        test.clicked.connect(lambda: self.win.open_console(self.win.active.current().path, self._values()))
        page_console = QWidget()
        form = QFormLayout(page_console)
        form.addRow("Console :", self.combo)
        form.addRow("Commande :", self.custom)
        form.addRow(self.info)
        form.addRow(test)
        self.combo.currentIndexChanged.connect(self._toggle)
        self._toggle()

        # -- onglet « Ouverture des fichiers »
        intro = QLabel("Application mémorisée pour chaque type de fichier (elle est enregistrée quand vous "
                       "choisissez « Ouvrir avec » dans le menu contextuel). Les types absents de cette liste "
                       "s'ouvrent avec le programme par défaut du système.")
        intro.setWordWrap(True)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Type de fichier", "Application", "Commande"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 230)
        self.table.setColumnWidth(1, 150)
        self.table.cellDoubleClicked.connect(lambda *_: self._edit())
        edit_btn = QPushButton("Modifier…")
        edit_btn.clicked.connect(self._edit)
        del_btn = QPushButton("Supprimer")
        del_btn.clicked.connect(self._delete)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(edit_btn)
        row.addWidget(del_btn)
        page_files = QWidget()
        lay = QVBoxLayout(page_files)
        lay.addWidget(intro)
        lay.addWidget(self.table, 1)
        lay.addLayout(row)
        self._refill()

        # -- onglet « Apparence » (sauvegardé dans le profil utilisateur courant)
        page_app = self._build_appearance_page()

        tabs = QTabWidget()
        tabs.addTab(page_console, "Console")
        tabs.addTab(page_files, "Ouverture des fichiers")
        tabs.addTab(page_app, "Apparence")
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        main = QVBoxLayout(self)
        main.addWidget(tabs)
        main.addWidget(buttons)

    def _build_appearance_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)

        note = QLabel(
            f"Ces réglages de polices et de couleurs sont enregistrés dans le profil utilisateur "
            f"« {self.win.profile} »."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: palette(mid);")
        lay.addWidget(note)

        # Thèmes standards prêts à l'emploi
        preset_form = QFormLayout()
        self.theme_combo = QComboBox()
        first_access = True
        for key, item in self._presets.items():
            if item.get("group") == "access" and first_access:
                self.theme_combo.insertSeparator(self.theme_combo.count())
                first_access = False
            self.theme_combo.addItem(item["label"], key)
        self.theme_combo.insertSeparator(self.theme_combo.count())
        self.theme_combo.addItem("Personnalisé", "custom")
        self.theme_combo.currentIndexChanged.connect(self._on_theme_combo_changed)
        preset_form.addRow("Thème prédéfini :", self.theme_combo)
        self.size_combo = QComboBox()
        for pct, name in TEXT_SIZES:
            self.size_combo.addItem(f"{name} ({pct} %)", pct)
        self.size_combo.currentIndexChanged.connect(self._on_size_combo_changed)
        preset_form.addRow("Taille du texte :", self.size_combo)
        lay.addLayout(preset_form)
        tip = QLabel("Les thèmes « Myopie », « Presbytie », « Basse vision », « Daltonisme »… proposent une taille de "
                     "texte adaptée, que vous pouvez modifier ici. Dans la fenêtre principale : Ctrl++ (agrandir), "
                     "Ctrl+- (réduire), Ctrl+0 (taille normale).")
        tip.setWordWrap(True)
        tip.setStyleSheet("color: palette(mid);")
        lay.addWidget(tip)

        # Aperçu du thème (couleurs et taille) et contraste mesuré
        self.preview = QFrame()
        self.preview.setObjectName("preview")
        pv = QVBoxLayout(self.preview)
        pv.setContentsMargins(8, 6, 8, 6)
        pv.setSpacing(0)
        self.preview_rows = [QLabel("Dossier-exemple"), QLabel("Rapport annuel.odt   —   12 Ko"),
                             QLabel("Photo de vacances.png   (fichier sélectionné)")]
        for r in self.preview_rows:
            r.setMargin(3)
            pv.addWidget(r)
        lay.addWidget(self.preview)
        self.contrast_lbl = QLabel()
        self.contrast_lbl.setWordWrap(True)
        lay.addWidget(self.contrast_lbl)

        # Polices
        font_form = QFormLayout()
        self.ui_font_lbl = QLabel()
        btn_ui_font = QPushButton("Choisir…")
        btn_ui_font.clicked.connect(lambda: self._pick_font("font_ui"))
        btn_ui_reset = QPushButton("Défaut")
        btn_ui_reset.clicked.connect(lambda: self._reset_font("font_ui"))
        row_ui = QHBoxLayout()
        row_ui.addWidget(self.ui_font_lbl, 1)
        row_ui.addWidget(btn_ui_font)
        row_ui.addWidget(btn_ui_reset)
        font_form.addRow("Police de l'interface :", row_ui)

        self.views_font_lbl = QLabel()
        btn_views_font = QPushButton("Choisir…")
        btn_views_font.clicked.connect(lambda: self._pick_font("font_views"))
        btn_views_reset = QPushButton("Défaut")
        btn_views_reset.clicked.connect(lambda: self._reset_font("font_views"))
        row_views = QHBoxLayout()
        row_views.addWidget(self.views_font_lbl, 1)
        row_views.addWidget(btn_views_font)
        row_views.addWidget(btn_views_reset)
        font_form.addRow("Police des listes / arborescence :", row_views)
        lay.addLayout(font_form)

        # Couleurs
        color_grid = QGridLayout()
        self._color_widgets = {}
        for r_idx, (key, label_txt) in enumerate(COLOR_FIELDS):
            lbl = QLabel(label_txt + " :")
            swatch = QLabel()
            swatch.setFixedSize(28, 20)
            swatch.setFrameShape(QFrame.Box)
            hex_lbl = QLabel()
            hex_lbl.setMinimumWidth(90)
            pick_btn = QPushButton("Couleur…")
            pick_btn.clicked.connect(lambda _=False, k=key: self._pick_color(k))
            clear_btn = QPushButton("Défaut")
            clear_btn.clicked.connect(lambda _=False, k=key: self._reset_color(k))
            color_grid.addWidget(lbl, r_idx, 0)
            color_grid.addWidget(swatch, r_idx, 1)
            color_grid.addWidget(hex_lbl, r_idx, 2)
            color_grid.addWidget(pick_btn, r_idx, 3)
            color_grid.addWidget(clear_btn, r_idx, 4)
            self._color_widgets[key] = (swatch, hex_lbl)
        color_grid.setColumnStretch(0, 1)
        lay.addLayout(color_grid)

        bottom = QHBoxLayout()
        reset_all = QPushButton("Réinitialiser au thème système")
        reset_all.clicked.connect(self._reset_all_appearance)
        bottom.addWidget(reset_all)
        bottom.addStretch(1)
        lay.addLayout(bottom)
        lay.addStretch(1)

        self._refresh_appearance_ui()
        return page

    def _font_display(self, font_str):
        if not font_str:
            f = QApplication.font()
            return f"Défaut système ({f.family()}, {f.pointSize()} pt)"
        f = QFont()
        if f.fromString(font_str):
            return f"{f.family()}, {f.pointSize()} pt"
        return font_str

    def _sync_theme_combo_selection(self):
        matched_key = None
        for key, item in self._presets.items():       # 1) thème dont la taille conseillée correspond aussi
            if "text_scale" in item["appearance"] and appearances_equal(self.appearance, item["appearance"]):
                matched_key = key
                break
        if matched_key is None:                       # 2) mêmes polices et couleurs, quelle que soit la taille
            for key, item in self._presets.items():
                if appearances_equal(self.appearance, item["appearance"], ignore_scale=True):
                    matched_key = key
                    break
        target_data = matched_key if matched_key is not None else "custom"
        idx = self.theme_combo.findData(target_data)
        if idx >= 0 and self.theme_combo.currentIndex() != idx:
            self.theme_combo.blockSignals(True)
            self.theme_combo.setCurrentIndex(idx)
            self.theme_combo.blockSignals(False)

    def _on_theme_combo_changed(self, _index):
        key = self.theme_combo.currentData()
        if key in self._presets:
            preset = self._presets[key]["appearance"]
            keep_scale = self.appearance.get("text_scale", 100)
            self.appearance = normalize_appearance(preset)
            if "text_scale" not in preset:            # ce thème ne fixe pas la taille : on garde la vôtre
                self.appearance["text_scale"] = keep_scale
            self._refresh_appearance_ui()

    def _on_size_combo_changed(self, _index):
        pct = self.size_combo.currentData()
        if pct is not None:
            self.appearance["text_scale"] = pct
            self._refresh_appearance_ui()

    def _effective_colors(self):
        """Couleurs réellement affichées (celles du thème, sinon celles du thème système)."""
        pal = self.win._default_palette
        fallback = {
            "window_bg": pal.color(QPalette.Window).name(), "window_fg": pal.color(QPalette.WindowText).name(),
            "view_bg": pal.color(QPalette.Base).name(), "view_alt_bg": pal.color(QPalette.AlternateBase).name(),
            "view_fg": pal.color(QPalette.Text).name(), "selection_bg": pal.color(QPalette.Highlight).name(),
            "selection_fg": pal.color(QPalette.HighlightedText).name(), "active_pane_border": "#3584e4",
        }
        cols = self.appearance.get("colors", {})
        return {k: (cols.get(k) or fallback[k]) for k in fallback}

    def _refresh_preview(self):
        c = self._effective_colors()
        factor = self.appearance.get("text_scale", 100) / 100.0
        base = QFont()
        if not (self.appearance.get("font_views") and base.fromString(self.appearance["font_views"])):
            base = QFont(self.win._default_app_font)
        font = scaled_font(base, factor)
        self.preview.setStyleSheet(
            f"QFrame#preview {{ background: {c['view_bg']}; border: 2px solid {c['active_pane_border']}; }}")
        styles = [(c["view_bg"], c["view_fg"]), (c["view_alt_bg"], c["view_fg"]),
                  (c["selection_bg"], c["selection_fg"])]
        for lbl, (bg, fg) in zip(self.preview_rows, styles):
            lbl.setFont(font)
            lbl.setStyleSheet(f"background: {bg}; color: {fg};")
        worst = min(contrast_ratio(c["view_fg"], c["view_bg"]), contrast_ratio(c["view_fg"], c["view_alt_bg"]),
                    contrast_ratio(c["selection_fg"], c["selection_bg"]),
                    contrast_ratio(c["window_fg"], c["window_bg"]))
        self.contrast_lbl.setText(f"Contraste du texte le plus faible de ce thème : {worst:.1f}:1 "
                                  f"— {contrast_verdict(worst)}.")

    def _refresh_appearance_ui(self):
        pct = self.appearance.get("text_scale", 100)
        self.size_combo.blockSignals(True)
        for i in reversed(range(self.size_combo.count())):      # retire un éventuel niveau « hors liste »
            if self.size_combo.itemData(i) not in [p for p, _n in TEXT_SIZES]:
                self.size_combo.removeItem(i)
        idx = self.size_combo.findData(pct)
        if idx < 0:
            self.size_combo.addItem(f"Personnalisé ({pct} %)", pct)
            idx = self.size_combo.count() - 1
        self.size_combo.setCurrentIndex(idx)
        self.size_combo.blockSignals(False)
        self._refresh_preview()
        self.ui_font_lbl.setText(self._font_display(self.appearance.get("font_ui", "")))
        self.views_font_lbl.setText(self._font_display(self.appearance.get("font_views", "")))
        colors = self.appearance.get("colors", {})
        for key, (swatch, hex_lbl) in self._color_widgets.items():
            val = colors.get(key, "")
            if val and QColor(val).isValid():
                swatch.setStyleSheet(f"background-color: {val}; border: 1px solid palette(mid);")
                hex_lbl.setText(val)
            else:
                swatch.setStyleSheet("background-color: transparent; border: 1px dashed palette(mid);")
                hex_lbl.setText("Thème système")
        self._sync_theme_combo_selection()

    def _pick_font(self, key):
        initial = QFont()
        cur_str = self.appearance.get(key, "")
        if cur_str:
            initial.fromString(cur_str)
        ok, font = QFontDialog.getFont(initial, self, "Choisir une police")
        if ok:
            self.appearance[key] = font.toString()
            self._refresh_appearance_ui()

    def _reset_font(self, key):
        self.appearance[key] = ""
        self._refresh_appearance_ui()

    def _pick_color(self, key):
        cur = self.appearance["colors"].get(key, "")
        initial = QColor(cur) if (cur and QColor(cur).isValid()) else QColor("#3584e4")
        color = QColorDialog.getColor(initial, self, "Choisir une couleur")
        if color.isValid():
            self.appearance["colors"][key] = color.name()
            self._refresh_appearance_ui()

    def _reset_color(self, key):
        self.appearance["colors"][key] = ""
        self._refresh_appearance_ui()

    def _reset_all_appearance(self):
        self.appearance = default_appearance()
        self._refresh_appearance_ui()

    def _toggle(self):
        custom = self.combo.currentData() == "custom"
        self.custom.setEnabled(custom)
        if custom:
            self.info.setText("« {dir} » est remplacé par le dossier choisi. Sans « {dir} », la console "
                              "est simplement lancée avec ce dossier comme dossier de travail.")
        elif not installed_terminals():
            self.info.setText("Aucune console connue n'a été détectée : utilisez une commande personnalisée.")
        else:
            self.info.setText("Seules les consoles installées sur cet ordinateur sont proposées.")

    def _values(self):
        return {"terminal": self.combo.currentData(), "terminal_custom": self.custom.text().strip()}

    # -- associations de fichiers
    def _refill(self, select=None):
        self.table.setRowCount(0)
        for mime in sorted(self.assoc):
            a = self.assoc[mime]
            r = self.table.rowCount()
            self.table.insertRow(r)
            first = QTableWidgetItem(f"{mime_comment(mime)}  ({mime})")
            first.setData(Qt.UserRole, mime)
            self.table.setItem(r, 0, first)
            self.table.setItem(r, 1, QTableWidgetItem(a.get("name", "")))
            self.table.setItem(r, 2, QTableWidgetItem(a.get("exec", "")))
            if mime == select:
                self.table.selectRow(r)

    def _current_mime(self):
        r = self.table.currentRow()
        return self.table.item(r, 0).data(Qt.UserRole) if r >= 0 and self.table.item(r, 0) else None

    def _edit(self):
        mime = self._current_mime()
        if mime:
            choice = pick_application(self, mime)
            if choice:
                self.assoc[mime] = choice
                self._refill(select=mime)

    def _delete(self):
        mime = self._current_mime()
        if mime:
            self.assoc.pop(mime, None)
            self._refill()

    def accept(self):
        save_state(associations=self.assoc, **self._values())
        self.win.apply_appearance(self.appearance)
        self.win.save_current_profile()
        super().accept()


# ---------------------------------------------------------------- recherche de fichiers
SEARCH_LIMIT = 5000      # nombre maximal de résultats affichés


class SearchThread(QThread):
    """Parcourt un dossier en arrière-plan (nom avec jokers, contenu facultatif)."""
    found = Signal(list)                       # lots de (chemin, dossier?, taille, date, ligne, extrait)
    progress = Signal(int, str)                # éléments examinés, dossier en cours
    finished_search = Signal(bool, bool, int)  # interrompue, tronquée, éléments examinés

    def __init__(self, root, patterns, content, recursive, case, hidden, max_mb, parent=None):
        super().__init__(parent)
        self.root, self.content = os.path.abspath(root), content
        self.recursive, self.case, self.hidden, self.max_mb = recursive, case, hidden, max_mb
        flags = 0 if case else re.IGNORECASE
        # sans joker, le texte est cherché n'importe où dans le nom
        self.regexes = [re.compile(fnmatch.translate(q if any(c in q for c in "*?[") else f"*{q}*"), flags)
                        for q in patterns]

    def _search_file(self, path, size, needle, max_bytes):
        """(numéro de ligne, extrait) de la première occurrence, ou None."""
        # isfile : ignore tubes et périphériques ; taille 0 : rien à chercher (et fichiers « virtuels »)
        if size == 0 or size > max_bytes or not os.path.isfile(path):
            return None
        try:
            with open(path, "rb") as f:
                if b"\0" in f.read(8192):                     # fichier binaire : ignoré
                    return None
                f.seek(0)
                line_no, reads = 1, 0
                while True:
                    chunk = f.readline(1 << 16)                # blocs bornés : la lecture reste interruptible
                    if not chunk:
                        return None
                    text = chunk.decode("utf-8", errors="replace")
                    if needle in (text if self.case else text.casefold()):
                        return line_no, text.strip()[:200]
                    if chunk.endswith(b"\n"):
                        line_no += 1
                    reads += 1
                    if reads % 256 == 0 and self.isInterruptionRequested():
                        return None
        except OSError:
            return None

    def run(self):
        needle = self.content if (self.case or not self.content) else self.content.casefold()
        max_bytes = self.max_mb * 1024 * 1024
        batch, scanned, total = [], 0, 0
        stopped = truncated = False
        # systèmes de fichiers virtuels : sans intérêt (et parfois sans fin), sauf si on les vise
        skip = {q for q in ("/proc", "/sys", "/dev")
                if not (self.root == q or self.root.startswith(q + os.sep))}
        last_flush = last_prog = time.monotonic()
        for dirpath, dirnames, filenames in os.walk(self.root, onerror=lambda e: None):
            if self.isInterruptionRequested():
                stopped = True
                break
            dirnames[:] = [d for d in dirnames if os.path.join(dirpath, d) not in skip]
            if not self.hidden:
                dirnames[:] = [d for d in dirnames if not d.startswith(".")]
                filenames = [f for f in filenames if not f.startswith(".")]
            # avec une recherche de contenu, seuls les fichiers sont examinés
            entries = ([] if self.content else [(d, True) for d in dirnames]) + [(f, False) for f in filenames]
            if not self.recursive:
                dirnames[:] = []
            for name, is_dir in entries:
                if self.isInterruptionRequested():
                    stopped = True
                    break
                scanned += 1
                if self.regexes and not any(r.match(name) for r in self.regexes):
                    continue
                full = os.path.join(dirpath, name)
                try:
                    st = os.stat(full)
                except OSError:
                    try:
                        st = os.lstat(full)
                    except OSError:
                        continue
                line, snippet = 0, ""
                if self.content:
                    hit = self._search_file(full, st.st_size, needle, max_bytes)
                    if hit is None:
                        continue
                    line, snippet = hit
                batch.append((full, is_dir, 0 if is_dir else st.st_size, st.st_mtime, line, snippet))
                total += 1
                if total >= SEARCH_LIMIT:
                    truncated = True
                    break
                if len(batch) >= 100 or time.monotonic() - last_flush > 0.15:
                    self.found.emit(batch)
                    batch, last_flush = [], time.monotonic()
            if stopped or truncated:
                break
            if time.monotonic() - last_prog > 0.15:
                self.progress.emit(scanned, dirpath)
                last_prog = time.monotonic()
        if batch:
            self.found.emit(batch)
        self.finished_search.emit(stopped, truncated, scanned)


class ResultItem(QTreeWidgetItem):
    """Ligne de résultat : tri numérique pour la taille et la date."""

    def __lt__(self, other):
        col = self.treeWidget().sortColumn() if self.treeWidget() else 0
        a, b = self.data(col, Qt.UserRole), other.data(col, Qt.UserRole)
        if a is not None and b is not None:
            return a < b
        return self.text(col).casefold() < other.text(col).casefold()


class SearchDialog(QDialog):
    """Recherche de fichiers par nom (jokers * ? [ ]) et, en option, par contenu."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.thread = None
        self._running = False
        self.setWindowTitle("Rechercher des fichiers")
        self.resize(1000, 620)
        st = load_state().get("search") or {}

        self.folder_edit = QLineEdit()
        browse = QPushButton("Parcourir…")
        browse.clicked.connect(self._browse)
        self.name_edit = QLineEdit(st.get("pattern", ""))
        self.name_edit.setPlaceholderText("*.txt ; rapport* ; photo_??.jpg")
        self.content_edit = QLineEdit(st.get("content", ""))
        self.content_edit.setPlaceholderText("(facultatif) texte à trouver à l'intérieur des fichiers")
        self.chk_sub = QCheckBox("Inclure les sous-dossiers")
        self.chk_sub.setChecked(st.get("recursive", True))
        self.chk_case = QCheckBox("Respecter la casse")
        self.chk_case.setChecked(st.get("case", False))
        self.chk_hidden = QCheckBox("Inclure les éléments cachés")
        self.chk_hidden.setChecked(st.get("hidden", win.show_hidden))
        self.size_spin = QSpinBox()
        self.size_spin.setRange(1, 2000)
        self.size_spin.setSuffix(" Mo")
        self.size_spin.setValue(st.get("max_mb", 10))
        self.size_spin.setToolTip("Les fichiers plus gros ne sont pas fouillés (recherche de contenu)")

        help_label = QLabel("Jokers : « * » = plusieurs caractères, « ? » = un caractère, « [abc] » = l'un de ces "
                            "caractères. Plusieurs motifs : séparez-les par « ; ». Sans joker, le texte est "
                            "cherché n'importe où dans le nom. Les fichiers binaires sont ignorés pour la "
                            "recherche de contenu.")
        help_label.setWordWrap(True)
        help_label.setStyleSheet("color: palette(mid);")

        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder_edit, 1)
        folder_row.addWidget(browse)
        opts = QHBoxLayout()
        for w in (self.chk_sub, self.chk_case, self.chk_hidden):
            opts.addWidget(w)
        opts.addStretch(1)
        opts.addWidget(QLabel("Taille max. du contenu :"))
        opts.addWidget(self.size_spin)
        form = QFormLayout()
        form.addRow("Rechercher dans :", folder_row)
        form.addRow("Nom :", self.name_edit)
        form.addRow("", help_label)
        form.addRow("Contenu :", self.content_edit)
        form.addRow("", opts)

        self.search_btn = QPushButton("Rechercher")
        self.search_btn.setDefault(True)
        self.search_btn.clicked.connect(self.start)
        self.stop_btn = QPushButton("Arrêter")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop)
        close_btn = QPushButton("Fermer")
        close_btn.clicked.connect(self.close)
        buttons = QHBoxLayout()
        buttons.addWidget(self.search_btn)
        buttons.addWidget(self.stop_btn)
        buttons.addStretch(1)
        buttons.addWidget(close_btn)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(5)
        self.tree.setHeaderLabels(["Nom", "Dossier", "Taille", "Modifié", "Correspondance"])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.header().setStretchLastSection(True)
        for col, width in enumerate((230, 330, 80, 130)):
            self.tree.setColumnWidth(col, width)
        self.tree.itemActivated.connect(lambda item, _c: self._open(item))
        self.tree.customContextMenuRequested.connect(self._context_menu)
        sc = QShortcut(QKeySequence("Ctrl+C"), self.tree)
        sc.setContext(Qt.WidgetShortcut)
        sc.activated.connect(lambda: self.win._copy_paths(self.selected_paths()))
        self.status = QLabel("Prêt.")

        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addLayout(buttons)
        lay.addWidget(self.tree, 1)
        lay.addWidget(self.status)
        for e in (self.folder_edit, self.name_edit, self.content_edit):
            e.returnPressed.connect(self.start)
        style = self.style()
        self._dir_icon = style.standardIcon(QStyle.SP_DirIcon)
        self._file_icon = style.standardIcon(QStyle.SP_FileIcon)

    # -- état
    def set_folder(self, path):
        self.folder_edit.setText(path)

    def focus_name(self):
        self.name_edit.setFocus()
        self.name_edit.selectAll()

    def is_running(self):
        return self._running

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier où chercher", self.folder_edit.text() or str(Path.home()))
        if d:
            self.folder_edit.setText(d)

    def _set_running(self, running):
        self._running = running
        self.search_btn.setEnabled(not running)
        self.stop_btn.setEnabled(running)

    # -- lancement / arrêt
    def start(self):
        if self._running:
            return
        folder = os.path.expanduser(self.folder_edit.text().strip())
        if not os.path.isdir(folder):
            self.status.setText("Dossier introuvable.")
            return
        patterns = [q.strip() for q in self.name_edit.text().split(";") if q.strip()]
        text = self.content_edit.text()
        content = text if text.strip() else ""
        if not patterns and not content:
            self.status.setText("Saisissez un nom et/ou un contenu à rechercher.")
            return
        save_state(search={"pattern": self.name_edit.text(), "content": text,
                           "recursive": self.chk_sub.isChecked(), "case": self.chk_case.isChecked(),
                           "hidden": self.chk_hidden.isChecked(), "max_mb": self.size_spin.value()})
        if self.thread is not None:
            self.thread.wait(3000)               # l'ancienne recherche doit être totalement terminée
        self.tree.clear()
        self.tree.setSortingEnabled(False)       # insertion rapide ; tri activé à la fin
        self.thread = SearchThread(folder, patterns, content, self.chk_sub.isChecked(),
                                   self.chk_case.isChecked(), self.chk_hidden.isChecked(),
                                   self.size_spin.value())
        self.thread.found.connect(self._on_found)
        self.thread.progress.connect(lambda n, d: self.status.setText(
            f"Recherche… {self.tree.topLevelItemCount()} résultat(s), {n} éléments examinés — {d}"))
        self.thread.finished_search.connect(self._on_done)
        self._set_running(True)
        self.status.setText("Recherche…")
        self.thread.start()

    def stop(self):
        if self._running and self.thread is not None:
            self.thread.requestInterruption()

    def shutdown(self):
        """Arrête proprement la recherche (fermeture du programme)."""
        if self.thread is not None:
            self.thread.requestInterruption()
            if not self.thread.wait(3000):          # dernier recours (lecture bloquée sur un fichier spécial)
                self.thread.terminate()
                self.thread.wait(1000)

    def closeEvent(self, e):
        self.stop()
        super().closeEvent(e)

    # -- résultats
    def _on_found(self, rows):
        for path, is_dir, size, mtime, line, snippet in rows:
            item = ResultItem([
                os.path.basename(path), os.path.dirname(path), "" if is_dir else human_size(size),
                time.strftime("%Y-%m-%d %H:%M", time.localtime(mtime)),
                f"l.{line} : {snippet}" if line else ""])
            item.setIcon(0, self._dir_icon if is_dir else self._file_icon)
            item.setData(0, Qt.UserRole + 1, path)
            item.setData(0, Qt.UserRole + 2, is_dir)
            item.setData(2, Qt.UserRole, -1 if is_dir else size)
            item.setData(3, Qt.UserRole, mtime)
            item.setToolTip(0, path)
            self.tree.addTopLevelItem(item)

    def _on_done(self, stopped, truncated, scanned):
        self._set_running(False)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(0, Qt.AscendingOrder)
        n = self.tree.topLevelItemCount()
        msg = f"{n} résultat(s) — {scanned} éléments examinés"
        if stopped:
            msg += " — recherche interrompue"
        if truncated:
            msg += f" — limité aux {SEARCH_LIMIT} premiers résultats : affinez la recherche"
        self.status.setText(msg)

    def results(self):
        return [self.tree.topLevelItem(i).data(0, Qt.UserRole + 1) for i in range(self.tree.topLevelItemCount())]

    def selected_paths(self):
        return [i.data(0, Qt.UserRole + 1) for i in self.tree.selectedItems()]

    # -- actions sur un résultat
    def _open(self, item):
        path, is_dir = item.data(0, Qt.UserRole + 1), item.data(0, Qt.UserRole + 2)
        if is_dir:
            self.win.open_folder(path)
        else:
            self.win.open_file(path)

    def _context_menu(self, pos):
        item = self.tree.itemAt(pos)
        if item is None:
            return
        path, is_dir = item.data(0, Qt.UserRole + 1), item.data(0, Qt.UserRole + 2)
        is_exec = (not is_dir) and os.path.isfile(path) and os.access(path, os.X_OK)
        paths = self.selected_paths() or [path]
        folder = path if is_dir else os.path.dirname(path)
        menu = QMenu(self)
        add_action(menu, "Ouvrir", lambda: self._open(item))
        if is_exec:
            add_action(menu, "Exécuter", lambda p=path: self.win.execute_file(p))
        if not is_dir:
            self.win._open_with_menu(menu, path)
        add_action(menu, "Afficher dans le volet actif", lambda: self.win.reveal_in_active_pane(path))
        add_action(menu, "Ouvrir le dossier dans un nouvel onglet", lambda: self.win.open_folder(folder, new_tab=True))
        add_action(menu, "Ouvrir une console ici", lambda: self.win.open_console(folder))
        add_action(menu, "Droits…", lambda: self.win.show_permissions(path))
        menu.addSeparator()
        add_action(menu, "Copier (pour coller dans un volet)", lambda: self.win._copy_paths(paths))
        add_action(menu, "Copier le chemin", lambda: QApplication.clipboard().setText("\n".join(paths)))
        menu.exec(self.tree.viewport().mapToGlobal(pos))


# ---------------------------------------------------------------- fenêtre principale
class MainWindow(QMainWindow):
    def __init__(self, profile=None):
        super().__init__()
        migrate_legacy_config()
        self.profile = safe_name(profile or get_last_profile() or DEFAULT_PROFILE)
        self.favorites = []
        self.show_hidden = False
        self.appearance = default_appearance()
        self._default_app_font = QFont(QApplication.font())
        self._default_palette = QPalette(QApplication.palette())
        self.undo_stack = []          # liste de (libellé, [opérations])
        self.search_dialog = None
        shutil.rmtree(UNDO_DIR, ignore_errors=True)
        self.resize(1400, 800)

        self.panes = [Pane(i, [str(Path.home())], False) for i in range(4)]
        self.active = self.panes[0]
        self.layout_name = DEFAULT_LAYOUT

        # Panneau d'arborescence à gauche + zone des volets
        self.tree = DirTree(False)
        self.tree.clicked.connect(self._tree_clicked)
        self.tree.activated.connect(self._tree_clicked)
        self.tree.filesDropped.connect(self._queue_transfer)
        self.tree.customContextMenuRequested.connect(self._tree_context)
        self.main_split = QSplitter(Qt.Horizontal)
        self.main_split.addWidget(self.tree)
        self.setCentralWidget(self.main_split)

        for p in self.panes:
            p.currentPathChanged.connect(lambda path, p=p: self._pane_path(p, path))
            p.contextRequested.connect(self._context_menu)
            p.filesDropped.connect(self._queue_transfer)
            p.renamed.connect(self._record_rename)
            p.consoleRequested.connect(self.open_console)
            p.openFileRequested.connect(self.open_file)

        self._build_menus()
        self._apply_state(load_profile(self.profile))
        self.main_split.setStretchFactor(0, 0)
        self.main_split.setStretchFactor(1, 1)
        self.main_split.setSizes([260, 1140])
        set_last_profile(self.profile)
        QApplication.instance().focusChanged.connect(self._focus_changed)
        threading.Thread(target=installed_apps, daemon=True).start()   # prépare la liste « Ouvrir avec »

    # -- apparence (polices & couleurs) -------------------------------
    def apply_appearance(self, raw_appearance):
        self.appearance = normalize_appearance(raw_appearance)
        app = QApplication.instance()

        # 1. Police générale de l'interface (multipliée par la taille de texte choisie)
        factor = self.appearance.get("text_scale", 100) / 100.0
        ui_font_str = self.appearance.get("font_ui", "")
        ui_font = QFont(self._default_app_font)
        if ui_font_str:
            parsed = QFont()
            if parsed.fromString(ui_font_str):
                ui_font = parsed
        ui_font = scaled_font(ui_font, factor)
        app.setFont(ui_font)

        # 2. Police spécifique des vues (listes de fichiers & arborescence)
        views_font_str = self.appearance.get("font_views", "")
        views_font = None
        if views_font_str:
            parsed_v = QFont()
            if parsed_v.fromString(views_font_str):
                views_font = scaled_font(parsed_v, factor)
        self.tree.setFont(views_font if views_font is not None else ui_font)
        self.tree.set_zoom(factor)
        for p in self.panes:
            p.set_view_font(views_font, factor)

        # 3. Palette de couleurs
        colors = self.appearance.get("colors", {})
        pal = QPalette(self._default_palette)
        role_map = [
            ("window_bg", QPalette.Window),
            ("window_fg", QPalette.WindowText),
            ("window_fg", QPalette.ButtonText),
            ("window_bg", QPalette.Button),
            ("view_bg", QPalette.Base),
            ("view_alt_bg", QPalette.AlternateBase),
            ("view_fg", QPalette.Text),
            ("selection_bg", QPalette.Highlight),
            ("selection_fg", QPalette.HighlightedText),
        ]
        for key, role in role_map:
            hex_val = colors.get(key, "")
            if hex_val and QColor(hex_val).isValid():
                pal.setColor(role, QColor(hex_val))
        # setColor() s'applique à tous les états : on rétablit un texte « grisé » pour les éléments
        # désactivés (sinon ils ressemblent aux éléments actifs), tout en restant lisible.
        for fg_role, bg_role in ((QPalette.WindowText, QPalette.Window), (QPalette.ButtonText, QPalette.Button),
                                 (QPalette.Text, QPalette.Base)):
            if any(colors.get(k) for k in ("window_bg", "window_fg", "view_bg", "view_fg")):
                pal.setColor(QPalette.Disabled, fg_role,
                             blend_color(pal.color(QPalette.Active, fg_role), pal.color(QPalette.Active, bg_role), 0.6))
        app.setPalette(pal)

        # 4. Bordure du volet actif
        active_border = colors.get("active_pane_border") or "#3584e4"
        for p in self.panes:
            p.set_active_border_color(active_border)

    def change_text_size(self, step):
        """+1 : taille supérieure, -1 : inférieure, 0 : taille normale (Ctrl++ / Ctrl+- / Ctrl+0)."""
        levels = [pct for pct, _name in TEXT_SIZES]
        cur = self.appearance.get("text_scale", 100)
        if step > 0:
            new = next((p for p in levels if p > cur), levels[-1])
        elif step < 0:
            new = next((p for p in reversed(levels) if p < cur), levels[0])
        else:
            new = 100
        if new != cur:
            self.apply_appearance(dict(self.appearance, text_scale=new))
        name = next((n for p, n in TEXT_SIZES if p == new), f"{new} %")
        self.statusBar().showMessage(f"Taille du texte : {name} ({new} %)", 3000)

    # -- menus --------------------------------------------------------
    def _act(self, menu, text, slot, shortcut=None):
        a = QAction(text, self)
        if shortcut:
            keys = [shortcut] if isinstance(shortcut, str) else list(shortcut)
            a.setShortcuts([QKeySequence(k) for k in keys])
        a.triggered.connect(lambda _=False: slot())
        menu.addAction(a)
        self.addAction(a)
        return a

    def _build_menus(self):
        bar = self.menuBar()
        m = bar.addMenu("&Fichier")
        self._act(m, "Copier", self.copy_selection, "Ctrl+C")
        self._act(m, "Coller", self.paste, "Ctrl+V")
        m.addSeparator()
        self._act(m, "Nouveau dossier", self.make_dir, "F7")
        self._act(m, "Renommer", self.rename, "F2")
        self._act(m, "Mettre à la corbeille", self.delete, ("Del", "F8"))
        m.addSeparator()
        self._act(m, "Ouvrir une console dans le dossier courant", self.open_console, "F4")
        m.addSeparator()
        self.profile_menu = m.addMenu("Profils de configuration")
        self.profile_menu.aboutToShow.connect(self._fill_profiles)
        self._act(m, "Enregistrer le profil courant", self.save_current_profile, "Ctrl+S")
        self._act(m, "Enregistrer sous un nouveau nom…", self.save_profile_as, "Ctrl+Shift+S")
        m.addSeparator()
        self._act(m, "Quitter", self.close, "Ctrl+Q")

        e = bar.addMenu("&Édition")
        self.undo_action = self._act(e, "Annuler", self.undo, "Ctrl+Z")
        self.undo_action.setEnabled(False)
        e.addSeparator()
        self._act(e, "Rechercher des fichiers…", self.open_search, "Ctrl+F")
        e.addSeparator()
        self._act(e, "Couleurs du volet actif…", lambda: self.active.edit_colors())
        self._act(e, "Préférences…", self.show_preferences, "Ctrl+,")

        v = bar.addMenu("&Affichage")
        for name in LAYOUTS:
            self._act(v, name, lambda n=name: self.set_layout(n))
        v.addSeparator()
        self.act_tree = self._act(v, "Panneau d'arborescence", self.toggle_tree, "F9")
        self.act_tree.setCheckable(True)
        self._act(v, "Nouvel onglet", lambda: self.active.add_tab(self.active.current().path), "Ctrl+T")
        self._act(v, "Fermer l'onglet", lambda: self.active.close_tab(self.active.tabs.currentIndex()), "Ctrl+W")
        self._act(v, "Barre d'adresse", lambda: self.active.path_edit.setFocus(), "Ctrl+L")
        self.act_hidden = self._act(v, "Afficher les fichiers cachés", self.toggle_hidden, "Ctrl+H")
        self.act_hidden.setCheckable(True)
        v.addSeparator()
        self._act(v, "Agrandir le texte", lambda: self.change_text_size(+1), ("Ctrl++", "Ctrl+=", "Ctrl+Shift+="))
        self._act(v, "Réduire le texte", lambda: self.change_text_size(-1), "Ctrl+-")
        self._act(v, "Taille normale du texte", lambda: self.change_text_size(0), "Ctrl+0")
        v.addSeparator()
        for i in range(4):
            self._act(v, f"Aller au volet {i + 1}", lambda i=i: self.focus_pane(i), f"Alt+{i + 1}")

        self.fav_menu = bar.addMenu("Fa&voris")
        self.fav_menu.aboutToShow.connect(self._fill_favorites)

    def _fill_favorites(self):
        self.fav_menu.clear()
        add_action(self.fav_menu, "Ajouter le dossier courant", self.add_favorite)
        self.fav_menu.addSeparator()
        for p in self.favorites:
            add_action(self.fav_menu, p, lambda p=p: self.active.current().navigate(p))
        if self.favorites:
            rm = self.fav_menu.addMenu("Supprimer un favori")
            for p in self.favorites:
                add_action(rm, p, lambda p=p: self.favorites.remove(p))

    def _context_menu(self, view, pos):
        menu = QMenu(self)
        idx = view.indexAt(pos)
        can_paste = bool(self._clipboard_paths()[0])
        new_dir, new_title = view.path, "Nouveau fichier"   # sur un fichier ou dans le vide : dossier affiché
        if idx.isValid():
            p = view.fs.filePath(idx)
            is_dir = os.path.isdir(p)
            if is_dir:                                       # sur un dossier : à l'intérieur de ce dossier
                new_dir, new_title = p, "Nouveau fichier dans ce dossier"
            is_exec = (not is_dir) and os.path.isfile(p) and os.access(p, os.X_OK)
            # sur un dossier : console dans ce dossier ; sur un fichier : dans son dossier
            console_dir = p if is_dir else view.path
            add_action(menu, "Ouvrir", lambda: view.open_index(idx.siblingAtColumn(0)))
            if is_exec:
                add_action(menu, "Exécuter", lambda p=p: self.execute_file(p))
            if not is_dir:
                self._open_with_menu(menu, p)
            add_action(menu, "Ouvrir une console ici", lambda: self.open_console(console_dir))
            add_action(menu, "Copier", self.copy_selection)
            if is_dir:
                add_action(menu, "Coller dans ce dossier", lambda: self.paste(p), can_paste)
            add_action(menu, "Renommer", self.rename)
            add_action(menu, "Mettre à la corbeille", self.delete)
            add_action(menu, "Droits…", lambda: self.show_permissions(p))
            menu.addSeparator()
        else:
            add_action(menu, "Ouvrir une console ici", lambda: self.open_console(view.path))
            menu.addSeparator()
        add_action(menu, "Coller ici", self.paste, can_paste)
        add_action(menu, "Nouveau dossier", self.make_dir)
        self._new_file_menu(menu, new_dir, new_title, view)
        add_action(menu, "Nouvel onglet ici", lambda: self.active.add_tab(view.path))
        pane = self._pane_of(view)
        if pane is not None:
            add_action(menu, "Couleurs de ce volet…", pane.edit_colors)
        menu.exec(view.viewport().mapToGlobal(pos))

    @staticmethod
    def _pane_of(widget):
        while widget is not None:
            if isinstance(widget, Pane):
                return widget
            widget = widget.parentWidget()
        return None

    def show_permissions(self, path):
        PermissionsDialog(self, path).exec()

    def _tree_context(self, pos):
        idx = self.tree.indexAt(pos)
        if not idx.isValid():
            return
        p = self.tree.fs.filePath(idx)
        menu = QMenu(self)
        add_action(menu, "Ouvrir dans le volet actif", lambda: self.active.current().navigate(p))
        add_action(menu, "Ouvrir dans un nouvel onglet", lambda: self.active.add_tab(p))
        menu.addSeparator()
        add_action(menu, "Copier ce dossier", lambda: self._copy_paths([p]))
        add_action(menu, "Coller ici", lambda: self.paste(p), bool(self._clipboard_paths()[0]))
        add_action(menu, "Nouveau dossier ici", lambda: self.make_dir(p))
        self._new_file_menu(menu, p, "Nouveau fichier ici")
        add_action(menu, "Ouvrir une console ici", lambda: self.open_console(p))
        add_action(menu, "Droits…", lambda: self.show_permissions(p))
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    # -- profils de configuration -------------------------------------
    def _collect_state(self):
        return {
            "layout": self.layout_name,
            "show_hidden": self.show_hidden,
            "tree_visible": not self.tree.isHidden(),
            "favorites": self.favorites,
            "appearance": self.appearance,
            "panes": {str(p.index): p.tab_paths() for p in self.panes},
            "pane_colors": {str(p.index): p.colors() for p in self.panes if p.colors()},
        }

    def _apply_state(self, cfg):
        self.favorites = list(cfg.get("favorites", []))
        self.show_hidden = bool(cfg.get("show_hidden", False))
        self.act_hidden.setChecked(self.show_hidden)
        self.tree.set_show_hidden(self.show_hidden)
        self.apply_appearance(cfg.get("appearance"))
        saved = cfg.get("panes", {})
        saved_colors = cfg.get("pane_colors", {})
        for p in self.panes:
            p.set_colors(saved_colors.get(str(p.index)))
            p.set_hidden(self.show_hidden)
            p.set_paths(saved.get(str(p.index)) or [str(Path.home())])
        tree_visible = bool(cfg.get("tree_visible", True))
        self.tree.setVisible(tree_visible)
        self.act_tree.setChecked(tree_visible)
        name = cfg.get("layout", DEFAULT_LAYOUT)
        self.set_layout(name if name in LAYOUTS else DEFAULT_LAYOUT)
        self.set_active(self.visible_panes()[0])
        self.setWindowTitle(f"PyQuadFiler — profil « {self.profile} »")

    def _fill_profiles(self):
        self.profile_menu.clear()
        names = list_profiles()
        if self.profile not in names:
            names = sorted(names + [self.profile])
        for n in names:
            a = add_action(self.profile_menu, n, lambda n=n: self.switch_profile(n))
            a.setCheckable(True)
            a.setChecked(n == self.profile)
        others = [n for n in names if n != self.profile]
        if others:
            self.profile_menu.addSeparator()
            rm = self.profile_menu.addMenu("Supprimer un profil")
            for n in others:
                add_action(rm, n, lambda n=n: self.remove_profile(n))

    def save_current_profile(self):
        save_profile(self.profile, self._collect_state())
        set_last_profile(self.profile)
        self.statusBar().showMessage(f"Profil « {self.profile} » enregistré", 3000)

    def save_profile_as(self):
        name, ok = QInputDialog.getText(self, "Nouveau profil", "Nom du profil :")
        if not ok or not name.strip():
            return
        name = safe_name(name)
        if name in list_profiles() and name != self.profile:
            r = QMessageBox.question(self, "Profil existant", f"Remplacer le profil « {name} » ?")
            if r != QMessageBox.Yes:
                return
        self.save_current_profile()          # le profil précédent garde son état
        self.profile = name
        self.save_current_profile()
        self.setWindowTitle(f"PyQuadFiler — profil « {self.profile} »")

    def switch_profile(self, name):
        if name == self.profile:
            return
        self.save_current_profile()          # on sauvegarde l'état du profil quitté
        self.profile = name
        set_last_profile(name)
        self._apply_state(load_profile(name))

    def remove_profile(self, name):
        r = QMessageBox.question(self, "Supprimer le profil", f"Supprimer définitivement le profil « {name} » ?")
        if r == QMessageBox.Yes:
            delete_profile(name)

    # -- disposition --------------------------------------------------
    def set_layout(self, name):
        self.layout_name = name
        rows = LAYOUTS[name]
        used = {i for r in rows for i in r}
        for i, p in enumerate(self.panes):
            if i not in used:
                p.setParent(None)
                p.hide()
        outer = QSplitter(Qt.Vertical)
        for r in rows:
            if len(r) == 1:
                outer.addWidget(self.panes[r[0]])
            else:
                inner = QSplitter(Qt.Horizontal)
                for i in r:
                    inner.addWidget(self.panes[i])
                for k in range(len(r)):
                    inner.setStretchFactor(k, 1)
                outer.addWidget(inner)
        for k in range(len(rows)):
            outer.setStretchFactor(k, 1)
        old = self.main_split.widget(1) if self.main_split.count() > 1 else None
        self.main_split.insertWidget(1, outer)  # transfère la propriété du widget au splitter
        if old is not None:
            old.hide()
            old.setParent(None)
            old.deleteLater()
        for i in used:
            self.panes[i].show()
        if self.active.index not in used:
            self.set_active(self.panes[min(used)])

    def visible_panes(self):
        used = sorted({i for r in LAYOUTS[self.layout_name] for i in r})
        return [self.panes[i] for i in used]

    def set_active(self, pane):
        self.active = pane
        for p in self.panes:
            p.set_active(p is pane)
        self._pane_path(pane, pane.current().path)

    def _pane_path(self, pane, path):
        """Le dossier d'un volet a changé : si c'est le volet actif, l'arbre suit."""
        if pane is self.active:
            self.tree.reveal(path)
            self.statusBar().showMessage(path)

    def focus_pane(self, i):
        if self.panes[i] in self.visible_panes():
            self.set_active(self.panes[i])
            self.panes[i].current().setFocus()

    def _focus_changed(self, old, new):
        w = new
        while w is not None:
            if isinstance(w, Pane):
                if w is not self.active:
                    self.set_active(w)
                return
            w = w.parentWidget()

    def _tree_clicked(self, idx):
        self.active.current().navigate(self.tree.fs.filePath(idx))

    def toggle_tree(self):
        self.tree.setVisible(self.tree.isHidden())

    # -- annulation ---------------------------------------------------
    def _push_undo(self, label, ops):
        if not ops:
            return
        self.undo_stack.append((label, ops))
        while len(self.undo_stack) > UNDO_LIMIT:
            _, old_ops = self.undo_stack.pop(0)
            for op in old_ops:
                if op[0] in ("copy", "move"):
                    drop_backup(op[-1])
        self._refresh_undo()

    def _refresh_undo(self):
        if self.undo_stack:
            self.undo_action.setText(f"Annuler : {self.undo_stack[-1][0]}")
            self.undo_action.setEnabled(True)
        else:
            self.undo_action.setText("Annuler")
            self.undo_action.setEnabled(False)

    def _record_rename(self, old, new):
        self._push_undo("renommage", [("rename", old, new)])

    def undo(self):
        if not self.undo_stack:
            return
        label, ops = self.undo_stack.pop()
        errors = []
        for op in reversed(ops):
            kind = op[0]
            try:
                if kind == "copy":
                    _, dst, backup = op
                    if os.path.lexists(dst):
                        if trash_item(dst) is None:      # la copie part à la corbeille (plus prudent)
                            remove_path(dst)
                    if backup:
                        restore_backup(backup, dst)
                elif kind == "move":
                    _, src, dst, backup = op
                    if os.path.lexists(src):
                        errors.append(f"« {src} » existe déjà : déplacement non annulé.")
                        continue
                    shutil.move(dst, src)
                    if backup:
                        restore_backup(backup, dst)
                elif kind == "trash":
                    _, orig, trashed = op
                    if os.path.lexists(orig):
                        errors.append(f"« {orig} » existe déjà : restauration impossible.")
                        continue
                    shutil.move(trashed, orig)
                    info = os.path.join(os.path.dirname(os.path.dirname(trashed)), "info",
                                        os.path.basename(trashed) + ".trashinfo")
                    try:
                        os.remove(info)
                    except OSError:
                        pass
                elif kind == "rename":
                    _, old, new = op
                    if os.path.lexists(old):
                        errors.append(f"« {old} » existe déjà : renommage non annulé.")
                        continue
                    os.rename(new, old)
                elif kind == "mkdir":
                    os.rmdir(op[1])
                elif kind == "mkfile":
                    if os.path.lexists(op[1]) and trash_item(op[1]) is None:   # corbeille : rien n'est perdu
                        errors.append(f"« {op[1]} » n'a pas pu être mis à la corbeille : création non annulée.")
            except (OSError, shutil.Error) as e:
                errors.append(str(e))
        self._refresh_undo()
        if errors:
            QMessageBox.warning(self, "Annulation incomplète", "\n".join(errors))
        else:
            self.statusBar().showMessage(f"Annulé : {label}", 4000)

    # -- presse-papiers : copier / coller -----------------------------
    def _copy_paths(self, paths):
        if not paths:
            return
        urls = [QUrl.fromLocalFile(p) for p in paths]
        mime = QMimeData()
        mime.setUrls(urls)
        # compatibilité avec les autres gestionnaires de fichiers (Nautilus, Dolphin…)
        mime.setData(GNOME_MIME, b"copy\n" + b"\n".join(bytes(u.toEncoded().data()) for u in urls))
        QApplication.clipboard().setMimeData(mime)
        self.statusBar().showMessage(f"{len(paths)} élément(s) copié(s)", 3000)

    def copy_selection(self):
        self._copy_paths(self.active.current().selected_paths())

    def _clipboard_paths(self):
        md = QApplication.clipboard().mimeData()
        if md is None or not md.hasUrls():
            return [], False
        paths = [u.toLocalFile() for u in md.urls() if u.isLocalFile()]
        move = bytes(md.data(GNOME_MIME)).startswith(b"cut")  # « couper » venu d'une autre appli
        return paths, move

    def paste(self, dst_dir=None):
        paths, move = self._clipboard_paths()
        if not paths:
            return
        self.transfer(paths, dst_dir or self.active.current().path, move)
        if move:
            QApplication.clipboard().clear()

    # -- opérations sur les fichiers ----------------------------------
    def _queue_transfer(self, paths, dst_dir, move):
        # Menu « Copier / Déplacer » au moment du dépôt. Différé pour ne pas ouvrir
        # de menu ou de boîte de dialogue au milieu du glisser-déposer.
        pos = QCursor.pos()
        QTimer.singleShot(0, lambda: self._ask_drop_action(paths, dst_dir, move, pos))

    def _ask_drop_action(self, paths, dst_dir, default_move, pos):
        menu = QMenu(self)
        n = len(paths)
        what = f"{n} éléments" if n > 1 else "1 élément"
        title = menu.addAction(f"{what} → {os.path.basename(os.path.normpath(dst_dir)) or dst_dir}")
        title.setEnabled(False)
        menu.addSeparator()
        act_copy = menu.addAction(self.style().standardIcon(QStyle.SP_FileDialogContentsView), "Copier ici")
        act_move = menu.addAction(self.style().standardIcon(QStyle.SP_ArrowRight), "Déplacer ici")
        menu.addSeparator()
        menu.addAction(self.style().standardIcon(QStyle.SP_DialogCancelButton), "Annuler")
        # l'action « habituelle » (Ctrl = copie, sinon déplacement en interne) est présélectionnée
        menu.setActiveAction(act_move if default_move else act_copy)
        chosen = menu.exec(pos)
        if chosen is act_copy:
            self.transfer(paths, dst_dir, False)
        elif chosen is act_move:
            self.transfer(paths, dst_dir, True)

    def transfer(self, paths, dst_dir, move):
        dst_dir = os.path.normpath(dst_dir)
        if not os.path.isdir(dst_dir):
            return
        ops = []
        for src in paths:
            src = os.path.normpath(src)
            if not os.path.lexists(src):
                continue
            name = os.path.basename(src)
            if os.path.isdir(src) and not os.path.islink(src) and (
                    dst_dir == src or dst_dir.startswith(src + os.sep)):
                QMessageBox.warning(self, "PyQuadFiler", f"« {name} » ne peut pas être placé dans lui-même.")
                continue
            if os.path.dirname(src) == dst_dir:
                if move:
                    continue  # déjà là
                dst = unique_copy_path(dst_dir, name)
            else:
                dst = os.path.join(dst_dir, name)
                if os.path.lexists(dst):
                    r = QMessageBox.question(
                        self, "Conflit", f"« {name} » existe déjà dans la destination. Remplacer ?",
                        QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
                    if r == QMessageBox.Cancel:
                        break
                    if r == QMessageBox.No:
                        continue
            backup = None
            try:
                if os.path.lexists(dst):
                    backup = backup_item(dst)    # l'élément remplacé reste récupérable via « Annuler »
                if move:
                    shutil.move(src, dst)
                elif os.path.isdir(src) and not os.path.islink(src):
                    shutil.copytree(src, dst, symlinks=True)
                else:
                    shutil.copy2(src, dst, follow_symlinks=False)
                ops.append(("move", src, dst, backup) if move else ("copy", dst, backup))
            except (OSError, shutil.Error) as e:
                self._rollback_partial(src, dst, backup)
                QMessageBox.warning(self, "Erreur", str(e))
                break
        if ops:
            verb = "déplacement" if move else "copie"
            self._push_undo(f"{verb} de {len(ops)} élément(s)", ops)
            self.statusBar().showMessage(
                f"{len(ops)} élément(s) {'déplacé(s)' if move else 'copié(s)'} vers {dst_dir}", 4000)

    @staticmethod
    def _rollback_partial(src, dst, backup):
        try:
            if os.path.lexists(src) and os.path.lexists(dst):
                remove_path(dst)               # reste d'une copie interrompue
            if backup and not os.path.lexists(dst):
                restore_backup(backup, dst)
        except (OSError, shutil.Error):
            pass

    def make_dir(self, base=None):
        base = base or self.active.current().path
        name, ok = QInputDialog.getText(self, "Nouveau dossier", "Nom :")
        if ok and name.strip():
            path = os.path.join(base, name.strip())
            try:
                os.makedirs(path, exist_ok=False)
                self._push_undo("création de dossier", [("mkdir", path)])
            except OSError as e:
                QMessageBox.warning(self, "Erreur", str(e))

    def _new_file_menu(self, menu, directory, title, view=None):
        """Ajoute au menu le sous-menu « Nouveau fichier » (types intégrés + dossier Modèles)."""
        sub = menu.addMenu(title)
        for spec in NEW_FILE_TYPES:
            if spec is None:
                sub.addSeparator()
            else:
                add_action(sub, spec["label"], lambda s=spec: self.make_file(s, directory, view))
        templates = user_templates()
        if templates:
            sub.addSeparator()
            tsub = sub.addMenu("Mes modèles")
            for f in templates:
                add_action(tsub, f.name, lambda f=f: self.make_file_from_template(f, directory, view))

    def _ask_new_file_name(self, base, default):
        """Demande le nom du nouveau fichier (la partie avant l'extension est présélectionnée)."""
        dlg = QInputDialog(self)
        dlg.setWindowTitle("Nouveau fichier")
        dlg.setLabelText(f"Nom du fichier à créer dans :\n{base}")
        dlg.setTextValue(default)
        dlg.setMinimumWidth(460)
        edit = dlg.findChild(QLineEdit)
        if edit is not None:
            stem_len = len(os.path.splitext(default)[0])
            QTimer.singleShot(0, lambda: edit.setSelection(0, stem_len))
        if dlg.exec() != QDialog.Accepted:
            return None
        return dlg.textValue().strip()

    def _create_new_file(self, base, default, ext, writer, label, view=None):
        """Cœur commun : demande le nom, crée le fichier sans jamais rien écraser, mémorise l'annulation."""
        base = base or self.active.current().path
        if not os.path.isdir(base):
            QMessageBox.warning(self, "Nouveau fichier", f"Le dossier « {base} » n'existe plus.")
            return
        name = self._ask_new_file_name(base, free_name(base, default))
        if not name:
            return
        if name in (".", "..") or "/" in name or "\x00" in name:
            QMessageBox.warning(self, "Nouveau fichier", "Ce nom n'est pas valide.")
            return
        if ext and not name.lower().endswith(ext.lower()):
            name += ext
        path = os.path.join(base, name)
        if os.path.lexists(path):
            QMessageBox.warning(self, "Nouveau fichier", f"« {name} » existe déjà : rien n'a été écrasé.")
            return
        try:
            writer(path)
        except (OSError, shutil.Error, zipfile.BadZipFile) as e:
            if os.path.isfile(path):                 # reste d'une création interrompue
                try:
                    os.remove(path)
                except OSError:
                    pass
            QMessageBox.warning(self, "Erreur", str(e))
            return
        self._push_undo(label, [("mkfile", path)])
        self.statusBar().showMessage(f"« {name} » créé dans {base}", 4000)
        if view is not None and os.path.normpath(view.path) == os.path.normpath(base):
            QTimer.singleShot(400, lambda: view.select_path(path))   # le modèle se met à jour en différé

    def make_file(self, spec, base=None, view=None):
        self._create_new_file(base, spec["name"] + spec["ext"], spec["ext"], spec["write"],
                              "création de fichier", view)

    def make_file_from_template(self, template, base=None, view=None):
        def writer(dst):
            with open(template, "rb") as fin, open(dst, "xb") as fout:
                shutil.copyfileobj(fin, fout)
            shutil.copymode(template, dst)
        self._create_new_file(base, template.name, "", writer, "création de fichier", view)

    def rename(self):
        v = self.active.current()
        sel = v.selectionModel().selectedRows(0)
        if sel:
            v.edit(sel[0])

    def delete(self):
        paths = self.active.current().selected_paths()
        if not paths:
            return
        r = QMessageBox.question(
            self, "Corbeille", f"Mettre {len(paths)} élément(s) à la corbeille ?")
        if r != QMessageBox.Yes:
            return
        ops = []
        for p in paths:
            trashed = trash_item(p)
            if trashed is not None:
                if trashed:
                    ops.append(("trash", p, trashed))
                continue
            r = QMessageBox.question(
                self, "Corbeille indisponible",
                f"Impossible de mettre « {os.path.basename(p)} » à la corbeille.\n"
                "Le supprimer DÉFINITIVEMENT (non annulable) ?")
            if r == QMessageBox.Yes:
                try:
                    remove_path(p)
                except OSError as e:
                    QMessageBox.warning(self, "Erreur", str(e))
        self._push_undo(f"suppression de {len(ops)} élément(s)", ops)

    # -- lancement de programmes --------------------------------------
    def _spawn(self, cmd, cwd, title, hint):
        try:
            proc = subprocess.Popen(cmd, cwd=cwd, start_new_session=True, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            QMessageBox.warning(self, title, f"Impossible de lancer « {cmd[0]} » : {e}")
            return False
        threading.Thread(target=proc.wait, daemon=True).start()      # évite les processus zombies
        QTimer.singleShot(1500, lambda: self._check_proc(proc, cmd[0], title, hint))
        return True

    def _check_proc(self, proc, name, title, hint):
        code = proc.poll()
        if code not in (None, 0):
            QMessageBox.warning(self, title, f"« {name} » s'est arrêtée avec le code {code}.\n{hint}")

    def execute_file(self, path):
        if not (os.path.isfile(path) and os.access(path, os.X_OK)):
            QMessageBox.warning(self, "Exécution", f"« {os.path.basename(path)} » n'est pas exécutable.")
            return
        self._spawn([path], os.path.dirname(path), "Exécution",
                    "Vérifiez les droits d'exécution ou les dépendances du programme.")

    # -- console ------------------------------------------------------
    def open_console(self, directory=None, settings=None):
        directory = directory or self.active.current().path
        try:
            cmd = terminal_command(settings if settings is not None else load_state(), directory)
        except ValueError as e:
            QMessageBox.warning(self, "Console", f"Commande personnalisée invalide : {e}")
            return
        if not cmd:
            QMessageBox.warning(self, "Console", "Aucune console n'est configurée ou détectée.\n"
                                "Choisissez-en une dans Édition > Préférences.")
            return
        self._spawn(cmd, directory, "Console", "Vérifiez la console choisie dans Édition > Préférences.")

    # -- ouverture des fichiers ---------------------------------------
    def open_file(self, path):
        """Ouvre un fichier avec l'application mémorisée pour son type, sinon celle du système."""
        assoc = (load_state().get("associations") or {}).get(mime_name(path))
        if assoc:
            cmd = build_exec(assoc.get("exec", ""), path)
            if cmd and shutil.which(cmd[0]):
                self._spawn(cmd, os.path.dirname(path), "Ouverture",
                            "Vérifiez l'application dans Édition > Préférences > Ouverture des fichiers.")
                return
            self.statusBar().showMessage(
                f"« {assoc.get('name', '?')} » est introuvable : ouverture avec le programme par défaut.", 6000)
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _open_with_menu(self, menu, path):
        mime = mime_name(path)
        assoc = (load_state().get("associations") or {}).get(mime)
        sub = menu.addMenu("Ouvrir avec")
        for app in candidate_apps(mime):
            label = app["name"] + (" (défaut du système)" if app["default"] else "")
            act = add_action(sub, label, lambda app=app: self.open_with(path, app))
            act.setCheckable(True)
            act.setChecked(bool(assoc) and assoc.get("exec") == app["exec"])
        if not sub.isEmpty():
            sub.addSeparator()
        add_action(sub, "Autre application…", lambda: self._open_with_other(path))
        if assoc:
            sub.addSeparator()
            add_action(sub, f"Oublier mon choix pour ce type ({assoc.get('name', '?')})",
                       lambda: self.forget_association(mime))

    def _open_with_other(self, path):
        app = browse_application(self)
        if app:
            self.open_with(path, app)

    def open_with(self, path, app):
        """Ouvre `path` avec `app` et mémorise ce choix pour tous les fichiers de ce type."""
        mime = mime_name(path)
        assocs = dict(load_state().get("associations") or {})
        assocs[mime] = {"name": app["name"], "exec": app["exec"]}
        save_state(associations=assocs)
        self.statusBar().showMessage(
            f"« {app['name']} » sera utilisée pour les fichiers « {mime_comment(mime)} » "
            "(modifiable dans Édition > Préférences)", 6000)
        self.open_file(path)

    def forget_association(self, mime):
        assocs = dict(load_state().get("associations") or {})
        if assocs.pop(mime, None) is not None:
            save_state(associations=assocs)
            self.statusBar().showMessage(
                f"Choix oublié pour « {mime_comment(mime)} » : programme par défaut du système.", 5000)

    def show_preferences(self):
        PreferencesDialog(self).exec()

    # -- recherche de fichiers ----------------------------------------
    def open_search(self):
        if self.search_dialog is None:
            self.search_dialog = SearchDialog(self)
        dlg = self.search_dialog
        if not dlg.is_running():
            dlg.set_folder(self.active.current().path)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        dlg.focus_name()

    def _bring_to_front(self):
        self.raise_()
        self.activateWindow()

    def open_folder(self, folder, new_tab=False):
        if new_tab:
            self.active.add_tab(folder)
        else:
            self.active.current().navigate(folder)
        self._bring_to_front()

    def reveal_in_active_pane(self, path):
        """Affiche le dossier contenant `path` dans le volet actif et sélectionne l'élément."""
        view = self.active.current()
        view.navigate(os.path.dirname(path))
        QTimer.singleShot(300, lambda: view.select_path(path))
        self._bring_to_front()

    # -- divers -------------------------------------------------------
    def toggle_hidden(self):
        self.show_hidden = not self.show_hidden
        for p in self.panes:
            p.set_hidden(self.show_hidden)
        self.tree.set_show_hidden(self.show_hidden)

    def add_favorite(self):
        p = self.active.current().path
        if p not in self.favorites:
            self.favorites.append(p)

    def closeEvent(self, e):
        if self.search_dialog is not None:
            self.search_dialog.shutdown()
        self.save_current_profile()
        shutil.rmtree(UNDO_DIR, ignore_errors=True)
        super().closeEvent(e)


def app_icon():
    """Icône de l'application : pyquadfiler.svg (ou pyquadfiler-*.png) placé à côté du script,
    sinon l'icône « pyquadfiler » du thème d'icônes si elle est installée."""
    here = Path(__file__).resolve().parent
    for name in ("pyquadfiler.svg", "pyquadfiler-256.png", "pyquadfiler.png"):
        f = here / name
        if f.is_file():
            icon = QIcon(str(f))
            if not icon.isNull():
                return icon
    return QIcon.fromTheme("pyquadfiler")


def main():
    parser = argparse.ArgumentParser(description="PyQuadFiler - gestionnaire de fichiers multi-volets")
    parser.add_argument("-p", "--profile", help="nom du profil de configuration à ouvrir")
    args, qt_args = parser.parse_known_args()
    app = QApplication([sys.argv[0]] + qt_args)
    app.setApplicationName("PyQuadFiler")
    app.setDesktopFileName("pyquadfiler")
    icon = app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)
    win = MainWindow(args.profile)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
