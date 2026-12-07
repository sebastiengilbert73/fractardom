# Fractardom — Chroniques d'un Empire Brisé

Jeu d'aventure de type **Donjons et Dragons** dans le royaume brisé de **Fractardom**, animé par un LLM (**Ollama** local ou fournisseur externe **OpenAI / compatible, Anthropic, Google Gemini**), avec :

- **Une base de données SQLite dédiée par partie** (`saves/<campagne>.db`) enregistrant l'historique complet, l'état de l'environnement, le joueur, les compagnons non-joueurs, leurs points de vie, leurs statistiques, leurs effets de statut, leurs inventaires et les sessions de combat.
- **Un moteur de règles fixes D&D pour les combats** (`fractardom/rules.py`) : jets d'initiative, jets d'attaque (`1d20 + mod + maîtrise` vs Classe d'Armure), coups critiques (20 naturel = dés de dégâts doublés), échecs critiques (1 naturel), posture défensive (**Défense / Garde** : `+2 CA` et désavantage aux attaques ennemies), capacités de classe, potions, fuite (`DEX`), récompenses d'XP/butin et montée de niveau.
- **Narration improvisée par le LLM** : une fois les résultats mécaniques calculés et persistés par les règles fixes, le LLM reçoit ces faits immuables (ex. : *touché, 3 PV perdus*) et improvise une scène vivante et cohérente sans jamais modifier les chiffres.
- **Mode Hors-Ligne intégré** : un chroniqueur de secours permet de tester et jouer immédiatement même sans Ollama ni clé API.

## Lancement rapide

Aucune dépendance externe n'est requise (Python 3.11+ uniquement).

```powershell
# Avec Python
python -m fractardom --open

# Ou avec uv
uv run python -m fractardom --open
```

Ouvrez ensuite `http://127.0.0.1:8000` dans votre navigateur.

### Options CLI

- `--host 127.0.0.1` : adresse d'écoute
- `--port 8000` : port HTTP
- `--saves-dir ./saves` : dossier des bases SQLite par partie
- `--open` : ouvre automatiquement le navigateur

## Configuration du LLM

Directement depuis l'interface (**Nouvelle Partie** ou bouton **🤖 LLM**) :

| Fournisseur | URL par défaut | Clé API (optionnelle via env.) |
|---|---|---|
| **Ollama (Local)** | `http://localhost:11434` | Aucune (détection automatique des modèles via `/api/tags`) |
| **OpenAI / Compatible** (OpenRouter, Groq, Mistral, LM Studio...) | `https://api.openai.com/v1` | `OPENAI_API_KEY` ou champ UI |
| **Anthropic (Claude)** | `https://api.anthropic.com/v1` | `ANTHROPIC_API_KEY` ou champ UI |
| **Google Gemini** | `https://generativelanguage.googleapis.com/v1beta` | `GEMINI_API_KEY` ou champ UI |
| **Hors-ligne** | — | Aucune (chroniqueur intégré) |

> Les clés API saisies dans l'interface restent uniquement en mémoire pour la session et ne sont jamais écrites dans les fichiers `.db`.

## Structure des bases SQLite par partie

Chaque partie crée un fichier autonome dans `saves/<id>.db` contenant 6 tables (consultables directement depuis l'interface via **🗄️ Base SQLite**) :

- `game_meta` : métadonnées de campagne, tour courant, mode (`exploration` / `combat` / `gameover`), fournisseur LLM
- `environment_state` : région, lieu, description, météo, moment de la journée, jour, dangerosité, quêtes actives, issues proches
- `characters` : joueur, compagnons PNJ (avec loyauté, personnalité, PV, CA, caractéristiques D&D) et ennemis rencontrés
- `inventory_items` : inventaire individuel de chaque personnage (armes, armures, boucliers, consommables, reliques)
- `combat_sessions` : ordre d'initiative, round, journal des événements mécaniques de chaque bataille
- `history_log` : chronique complète (intro, actions, narration, dialogues de compagnons, jets de combat)

## Lancer les tests

```powershell
uv run python -m unittest discover -s tests -v
```
