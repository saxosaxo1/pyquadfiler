# PyQuadFiler

Gestionnaire de fichiers multi-volets pour Linux, dans l'esprit de Q-Dir (Windows).
Écrit en Python avec PySide6 (Qt 6), développé et utilisé sous Debian.

> **Aucune garantie.** Ce logiciel est fourni « en l'état », sans garantie d'aucune sorte, y compris de bon fonctionnement. Il manipule vos fichiers (copie, déplacement, suppression, droits d'accès) : utilisez-le à vos propres risques et gardez des sauvegardes de vos données importantes. Voir [Avertissement](#avertissement).

![Capture d'écran de PyQuad](screenshot.png)

![Capture d'écran de PyQuad](screenshot2.png)

![Capture d'écran de PyQuad](screenshot3.png)

## Points forts

- 1 à 4 volets indépendants, avec onglets dans chaque volet
- Panneau d'arborescence synchronisé avec le volet actif
- **Apparence très personnalisable** : thèmes, thèmes d'accessibilité (myopie, presbytie, basse vision, daltonisme…), taille du texte, polices, couleurs de chaque élément, et couleurs propres à chaque volet
- **Profils de configuration** : enregistrez plusieurs espaces de travail (disposition, onglets, couleurs…) et passez de l'un à l'autre, comme des bureaux
- Annulation (Ctrl+Z) des copies, déplacements, suppressions, renommages et créations
- Recherche de fichiers par nom et par contenu, gestion des droits d'accès, création de fichiers à partir de modèles

## Volets, onglets et navigation

### Dispositions

Six dispositions sont disponibles dans le menu **Affichage** :

| Disposition | Description |
|---|---|
| 1 volet | un seul volet |
| 2 volets côte à côte | deux colonnes |
| 2 volets empilés | deux lignes |
| 4 volets (grille 2×2) | disposition par défaut |
| 4 colonnes | quatre volets côte à côte |
| 4 lignes | quatre volets empilés |

Les séparateurs se déplacent à la souris. Changer de disposition ne perd rien : un volet masqué garde ses onglets et les retrouve quand il réapparaît. Le volet actif est repéré par une bordure colorée ; on change de volet en cliquant dedans ou avec Alt+1 à Alt+4.

### Panneau d'arborescence

Un panneau à gauche (F9 pour l'afficher ou le masquer) montre l'arborescence des dossiers et suit le volet actif. Un clic droit permet d'ouvrir un dossier dans le volet actif ou dans un nouvel onglet, de le copier, d'y coller, d'y créer un dossier, d'y ouvrir une console ou d'en modifier les droits.

### Dans chaque volet

- Barre d'adresse (Ctrl+L), bouton « dossier parent » et filtre par nom
- Onglets : nouvel onglet (Ctrl+T), fermeture (Ctrl+W), réorganisation à la souris. Un clic droit sur un onglet propose aussi d'ouvrir une console, de fermer les autres onglets ou ceux de droite, et de régler les couleurs du volet
- Liste détaillée, triable par colonne, avec sélection multiple
- Entrée ou double-clic pour ouvrir ; Retour arrière pour remonter

### Favoris

Le menu **Favoris** permet d'ajouter le dossier courant, de s'y rendre en un clic ou de supprimer un favori.

## Opérations sur les fichiers

- **Copier / coller** (Ctrl+C / Ctrl+V), compatible avec le presse-papiers d'autres applications de bureau
- **Glisser-déposer** entre volets, depuis l'arborescence ou depuis une autre application : un menu propose « Copier ici » ou « Déplacer ici ». Par défaut, glisser déplace et Ctrl+glisser copie
- **Nouveau dossier** (F7), **renommer** (F2)
- **Corbeille** (Suppr ou F8), avec confirmation. Si la corbeille n'est pas disponible, une suppression définitive est proposée, avec confirmation
- **Annuler** (Ctrl+Z) : copie, déplacement, suppression (retour depuis la corbeille), renommage, création. Les 30 dernières opérations sont annulables ; l'historique est vidé à la fermeture de PyQuadFiler
- **Nouveau fichier** (clic droit) : texte, Markdown, page web, scripts shell et Python, documents LibreOffice (Writer, Calc, Impress, Draw), Word, Excel, images PNG/JPEG/SVG, fichier vide au nom libre, ainsi que vos propres modèles
- **Ouvrir avec** : choix de l'application pour un fichier. PyQuadFiler peut mémoriser l'application choisie pour chaque type de fichier (modifiable dans les préférences)
- **Exécuter** un fichier exécutable depuis le menu contextuel
- **Droits…** : fenêtre de modification des droits (lecture, écriture, exécution, mode octal). Si l'accès est refusé, PyQuadFiler peut demander les droits root (pkexec, ou sudo dans une console), après confirmation
- **Console** (F4) : ouvre une console dans le dossier courant. Elle est détectée automatiquement parmi les consoles courantes (GNOME Terminal, Konsole, Xfce Terminal, Tilix, Kitty, Alacritty, xterm…) et se choisit dans les préférences

## Recherche de fichiers (Ctrl+F)

- Recherche par **nom**, avec jokers `*`, `?` et `[abc]`, et plusieurs motifs séparés par `;`
- Recherche facultative par **contenu** (les fichiers binaires sont ignorés, taille maximale réglable)
- Options : sous-dossiers, respect de la casse, éléments cachés
- Depuis un résultat : ouvrir, afficher dans le volet actif, ouvrir le dossier dans un nouvel onglet, copier le chemin

## Apparence (Édition > Préférences, onglet Apparence)

### Thèmes

Par défaut, PyQuadFiler suit le style et la palette Qt de votre système. Des thèmes prêts à l'emploi sont proposés :

- **Standards** : système (défaut), sombre moderne, clair contrasté, sépia / papier doux, technique (police à chasse fixe sur fond sombre)
- **Accessibilité** : myopie, presbytie / hypermétropie, basse vision (blanc sur noir ou jaune sur noir), sensibilité à la lumière (sombre doux), daltonisme rouge-vert, daltonisme bleu-jaune, achromatopsie (niveaux de gris). Ces thèmes visent un contraste d'au moins 7:1 (niveau AAA des règles WCAG) et proposent une taille de texte adaptée

Un aperçu s'affiche dans la fenêtre, avec une **mesure du contraste** entre texte et fond.

### Taille du texte et polices

- Taille du texte en six niveaux (Petit à Maximum), modifiable à tout moment avec **Ctrl++**, **Ctrl+-** et **Ctrl+0**
- Police de l'interface et police des listes réglables séparément

### Couleurs

Vous pouvez personnaliser chaque couleur : fond et texte de la fenêtre, fond et texte des listes, lignes alternées, sélection, bordure du volet actif.

### Couleurs par volet

Chaque volet peut avoir ses propres couleurs (clic droit sur un onglet > « Couleurs de ce volet… », ou menu Édition). Une couleur laissée vide suit le thème général. Treize jeux de couleurs sont proposés (papier crème, menthe, ciel d'été, rose poudré, lavande, Solarized clair et sombre, Nord, café, terminal vert, contrastes élevés…), avec des couleurs nommées au survol. On peut appliquer les mêmes couleurs aux autres volets en une fois, ce qui aide à repérer chaque volet d'un coup d'œil.

## Profils de configuration

Un **profil** est un espace de travail complet que l'on peut enregistrer et retrouver, comme un bureau virtuel. Il mémorise :

- la disposition choisie
- les onglets ouverts de chacun des 4 volets, y compris ceux des volets masqués
- l'affichage du panneau d'arborescence et des fichiers cachés
- les favoris
- l'apparence (thème, polices, taille du texte, couleurs)
- les couleurs propres à chaque volet

Dans le menu **Fichier > Profils de configuration** :

- passer d'un profil à l'autre : l'état du profil quitté est enregistré automatiquement ;
- **Enregistrer le profil courant** (Ctrl+S) ;
- **Enregistrer sous un nouveau nom…** (Ctrl+Maj+S) pour créer un profil à partir de la situation actuelle ;
- supprimer un profil.

Le profil courant est enregistré à la fermeture de la fenêtre, et **le dernier profil utilisé est rouvert au lancement**. Son nom s'affiche dans le titre de la fenêtre. Pour ouvrir un profil précis depuis la ligne de commande :

```bash
python3 PyQuadFiler.py --profile NOM
```

Exemple d'usage : un profil « travail » avec 4 volets sur vos dossiers de projet et un thème clair, un profil « photos » avec 2 volets et un thème sombre, un profil « lecture » avec un thème d'accessibilité et un texte plus grand.

Fichiers utilisés (JSON lisibles, que vous pouvez copier pour les sauvegarder ou les partager) :

```
~/.config/pyquadfiler/profiles/NOM.json     un fichier par profil
~/.config/pyquadfiler/state.json            dernier profil, console choisie, recherche
~/.cache/pyquadfiler/undo/                  copies de sécurité pour l'annulation (vidé à la fermeture)
```

Si vous aviez une ancienne version de PyQuadFiler avec un fichier `config.json`, il est repris automatiquement comme profil « défaut ».

Limite : la sauvegarde a lieu à la fermeture normale ou avec Ctrl+S. Si le programme est tué ou plante, les changements faits depuis le dernier enregistrement sont perdus.

## Raccourcis

| Touche | Action |
|---|---|
| Ctrl+C / Ctrl+V | Copier / coller |
| Ctrl+Z | Annuler la dernière opération |
| F7 | Nouveau dossier |
| F2 | Renommer |
| Suppr ou F8 | Mettre à la corbeille |
| F4 | Ouvrir une console dans le dossier courant |
| Ctrl+F | Rechercher des fichiers |
| F9 | Panneau d'arborescence |
| Ctrl+T / Ctrl+W | Nouvel onglet / fermer l'onglet |
| Ctrl+L | Barre d'adresse |
| Ctrl+H | Afficher les fichiers cachés |
| Ctrl++ / Ctrl+- / Ctrl+0 | Agrandir / réduire / taille normale du texte |
| Alt+1 à Alt+4 | Aller au volet 1 à 4 |
| Ctrl+S / Ctrl+Maj+S | Enregistrer le profil / sous un nouveau nom |
| Ctrl+, | Préférences |
| Entrée | Ouvrir le dossier ou le fichier sélectionné |
| Retour arrière | Dossier parent |
| Ctrl+Q | Quitter |

## Téléchargement

Un exécutable Linux (x86_64, compilé avec Nuitka sous Debian) est disponible dans la section [Releases](../../releases). Rendez-le exécutable puis lancez-le :

```bash
chmod +x PyQuadFiler
./PyQuadFiler
```

## Installation depuis les sources

Prérequis : Python 3 récent et un système Linux (le programme utilise des modules propres à Linux).

```bash
git clone https://github.com/saxosaxo1/PyQuadFiler.git
cd PyQuadFiler
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python3 PyQuadFiler.py
```

## Avertissement

PyQuadFiler est un projet personnel, fourni **sans aucune garantie**, expresse ou implicite, notamment quant à son bon fonctionnement, son adéquation à un usage particulier ou l'absence de bogues. Les auteurs ne sauraient être tenus responsables de toute perte de données, de tout dommage ou de toute conséquence liés à son utilisation (copie, déplacement, suppression de fichiers, modification de droits d'accès compris). Faites des sauvegardes avant de manipuler des données importantes. Cet avertissement complète les termes de la licence MIT ci-dessous.

## Licence

MIT, voir le fichier [LICENSE](LICENSE).

L'exécutable inclut PySide6 / Qt, distribués sous licence LGPL.
