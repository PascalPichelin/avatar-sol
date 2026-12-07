# avatar-sol-v2

Détection des cellules biodégradables disparues sur les avatars de feuille.

## Installation

```bash
uv sync
```

Sans uv, avec pip (Python 3.13 ou plus récent) :

```bash
pip install -r requirements.txt
```

## Utilisation

```bash
uv run python main.py exemples/photos --csv  # ligne de commande
uv run python gui.py                         # interface graphique
```

Voir [docs/ligne-de-commande.md](docs/ligne-de-commande.md) pour les
paramètres et le format de sortie, et
[docs/guide-utilisateur.md](docs/guide-utilisateur.md) pour les détails
du pipeline et les options de calibration.
