"""Dynamic Cartographer for Fractardom: world map landmarks, fog of war, and local dungeon graph."""

from __future__ import annotations

import difflib
import math
import re
import unicodedata
from typing import Any

# Iconic Fractardom Kingdom landmarks aligned with static/assets/fractardom_world_map.jpg
KINGDOM_LANDMARKS: list[dict[str, Any]] = [
    {
        "id": "landmark_val_rouille",
        "key": "val_rouille",
        "name": "Aqueducs de Val-Rouille",
        "region": "Marches Noyées de Fractardom",
        "description": "Arches impériales éventrées et vieille garnison rouillée sous des pluies incessantes.",
        "biome": "marshes",
        "icon": "🌉",
        "world_x": 34.0,
        "world_y": 24.0,
        "danger_level": 2,
        "keywords": ("val-rouille", "val rouille", "aqueduc", "garnison", "caserne", "muraille"),
    },
    {
        "id": "landmark_marais",
        "key": "marais_sans_nom",
        "name": "Marais sans Nom",
        "region": "Marches Noyées de Fractardom",
        "description": "Tourbières noyées où se déversent les anciens aqueducs et où rôdent les traqueurs.",
        "biome": "marshes",
        "icon": "🌿",
        "world_x": 19.0,
        "world_y": 32.0,
        "danger_level": 3,
        "keywords": ("marais", "marécage", "fange", "tourbière", "submergé"),
    },
    {
        "id": "landmark_carrefour",
        "key": "chaussee_imperiale",
        "name": "Ancienne Chaussée Impériale",
        "region": "Cœur des Marches",
        "description": "Vestiges des routes pavées qui reliaient jadis mille cités sous la couronne invincible.",
        "biome": "road",
        "icon": "🛤️",
        "world_x": 54.0,
        "world_y": 44.0,
        "danger_level": 2,
        "keywords": ("chaussée", "route", "pont", "carrefour"),
    },
    {
        "id": "landmark_fer_brise",
        "key": "fer_brise",
        "name": "Bastion de Fer-Brisé",
        "region": "Frontière des Seigneurs de Guerre",
        "description": "Forteresse impériale noircie par le feu draconique, disputée par des seigneurs de guerre.",
        "biome": "fortress",
        "icon": "🏰",
        "world_x": 88.0,
        "world_y": 34.0,
        "danger_level": 3,
        "keywords": ("fer-brisé", "fer brisé", "bastion", "forteresse", "seigneur", "rempart"),
    },
    {
        "id": "landmark_dragons",
        "key": "pics_dragons",
        "name": "Pics des Dragons Endormis",
        "region": "Hautes Marches Calcinées",
        "description": "Sommets calcinés d'où s'éveillèrent les dragons anciens après l'effondrement de l'empire.",
        "biome": "dragons",
        "icon": "🐉",
        "world_x": 76.0,
        "world_y": 17.0,
        "danger_level": 5,
        "keywords": ("dragon", "wyverne", "pic", "mont", "volcan", "calciné"),
    },
    {
        "id": "landmark_marbre_blanc",
        "key": "marbre_blanc",
        "name": "Sépulcres de Marbre Blanc",
        "region": "Cœur Fracturé de l'Ancien Empire",
        "description": "Palais de marbre blanchis tels des squelettes où nichent charognards et guildes de pillards.",
        "biome": "marble",
        "icon": "🏛️",
        "world_x": 51.0,
        "world_y": 71.0,
        "danger_level": 3,
        "keywords": ("marbre", "sépulcre", "palais", "statue", "bibliothèque", "englouti"),
    },
    {
        "id": "landmark_faille",
        "key": "faille_cataclysme",
        "name": "La Faille du Cataclysme",
        "region": "Cœur Fracturé de l'Ancien Empire",
        "description": "Crevasse arcanique qui fendit jusqu'au socle rocheux de l'ancienne capitale impériale.",
        "biome": "rift",
        "icon": "🌀",
        "world_x": 58.0,
        "world_y": 86.0,
        "danger_level": 5,
        "keywords": ("faille", "cataclysme", "capitale", "abîme", "arcanique", "gouffre"),
    },
]

DIRECTION_VECTORS: dict[str, tuple[float, float]] = {
    "n": (0.0, -1.0),
    "nord": (0.0, -1.0),
    "north": (0.0, -1.0),
    "s": (0.0, 1.0),
    "sud": (0.0, 1.0),
    "south": (0.0, 1.0),
    "e": (1.0, 0.0),
    "est": (1.0, 0.0),
    "east": (1.0, 0.0),
    "o": (-1.0, 0.0),
    "w": (-1.0, 0.0),
    "ouest": (-1.0, 0.0),
    "west": (-1.0, 0.0),
    "ne": (0.8, -0.8),
    "nord-est": (0.8, -0.8),
    "no": (-0.8, -0.8),
    "nw": (-0.8, -0.8),
    "nord-ouest": (-0.8, -0.8),
    "se": (0.8, 0.8),
    "sud-est": (0.8, 0.8),
    "so": (-0.8, 0.8),
    "sw": (-0.8, 0.8),
    "sud-ouest": (-0.8, 0.8),
    "bas": (0.5, 1.0),
    "down": (0.5, 1.0),
    "haut": (-0.5, -1.0),
    "up": (-0.5, -1.0),
}

# Candidate spiral offsets (in local grid units) for collision-free placement
LOCAL_CANDIDATE_OFFSETS: list[tuple[float, float]] = [
    (1.0, 0.0),
    (0.0, -1.0),
    (0.85, -0.75),
    (0.85, 0.75),
    (0.0, 1.0),
    (-1.0, 0.0),
    (-0.85, -0.75),
    (-0.85, 0.75),
    (1.8, -0.4),
    (1.8, 0.4),
    (-1.8, -0.4),
    (-1.8, 0.4),
    (0.4, -1.8),
    (0.4, 1.8),
    (-0.4, -1.8),
    (-0.4, 1.8),
]


def slugify_location(name: str) -> str:
    norm = unicodedata.normalize("NFKD", (name or "").strip().lower())
    ascii_only = "".join(ch for ch in norm if not unicodedata.combining(ch))
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_only).strip("_")
    return slug[:64] or "lieu_inconnu"


_LEADING_TRAVEL_PREFIX_RE = re.compile(
    r"^(?:"
    r"retour\s+(?:vers|à|a|au|aux|dans|en)\s+(?:(?:le|la|les)\s+|l['’])?"
    r"|en\s+direction\s+(?:de\s+la\s+|de\s+l['’]|du\s+|des\s+|de\s+|d['’])"
    r"|direction\s+(?:de\s+la\s+|de\s+l['’]|du\s+|des\s+|de\s+|d['’]|(?:le|la|les)\s+|l['’])?"
    r"|acc[eè]s\s+(?:vers|à|a|au|aux)\s+(?:(?:le|la|les)\s+|l['’])?"
    r"|vers\s+(?:(?:le|la|les)\s+|l['’])?"
    r"|back\s+to\s+(?:the\s+)?"
    r"|towards?\s+(?:the\s+)?"
    r"|to\s+(?:the\s+)?"
    r")",
    re.IGNORECASE,
)

_STATUS_PAREN_WORDS: frozenset[str] = frozenset(
    {
        "bloque",
        "bloquee",
        "bloques",
        "ferme",
        "fermee",
        "scelle",
        "scellee",
        "condamne",
        "condamnee",
        "verrouille",
        "verrouillee",
        "inexplore",
        "inexploree",
        "effondre",
        "effondree",
        "detruit",
        "detruite",
        "inonde",
        "inondee",
        "barricade",
        "barricadee",
        "ouvert",
        "ouverte",
        "securise",
        "securisee",
        "nettoye",
        "nettoyee",
        "actuel",
        "actuelle",
        "blocked",
        "locked",
        "closed",
        "sealed",
        "unexplored",
        "cleared",
        "open",
    }
)

_LOCATION_STOPWORDS: frozenset[str] = frozenset(
    {
        "le",
        "la",
        "les",
        "l",
        "un",
        "une",
        "des",
        "de",
        "du",
        "d",
        "a",
        "au",
        "aux",
        "en",
        "et",
        "ou",
        "sur",
        "sous",
        "dans",
        "par",
        "pour",
        "chez",
        "the",
        "an",
        "of",
        "in",
        "at",
        "on",
        "to",
        "and",
    }
)

_DIRECTIONAL_OR_ORDINAL_WORDS: frozenset[str] = frozenset(
    {
        "nord",
        "sud",
        "est",
        "ouest",
        "north",
        "south",
        "east",
        "west",
        "haut",
        "haute",
        "bas",
        "basse",
        "superieur",
        "superieure",
        "inferieur",
        "inferieure",
        "interieur",
        "interieure",
        "exterieur",
        "exterieure",
        "gauche",
        "droite",
        "droit",
        "upper",
        "lower",
        "inner",
        "outer",
        "left",
        "right",
        "premier",
        "premiere",
        "second",
        "seconde",
        "deuxieme",
        "troisieme",
        "principal",
        "principale",
        "secondaire",
    }
)

_GENERIC_PLACE_WORDS: frozenset[str] = frozenset(
    {
        "couloir",
        "salle",
        "piece",
        "chambre",
        "porte",
        "tour",
        "muraille",
        "mur",
        "ruine",
        "quartier",
        "poste",
        "garde",
        "entree",
        "sortie",
        "passage",
        "chemin",
        "sentier",
        "route",
        "escalier",
        "galerie",
        "cave",
        "cour",
        "place",
        "camp",
        "zone",
        "lieu",
        "niveau",
        "etage",
        "aile",
        "garnison",
        "fort",
        "chateau",
        "ville",
        "cite",
        "empire",
        "royaume",
        "ancien",
        "ancienne",
        "vieux",
        "vieille",
        "grand",
        "grande",
        "petit",
        "petite",
        "profond",
        "profonde",
        "abord",
        "peripherique",
        "corridor",
        "hall",
        "room",
        "gate",
        "wall",
        "tower",
        "road",
        "path",
    }
)


def _strip_accents_lower(text: str) -> str:
    norm = unicodedata.normalize("NFKD", (text or "").strip().lower())
    return "".join(ch for ch in norm if not unicodedata.combining(ch))


def has_travel_prefix(name: str) -> bool:
    return bool(_LEADING_TRAVEL_PREFIX_RE.match((name or "").strip()))


def clean_location_display_name(name: str) -> str:
    """Strip leading directional/travel phrasing like 'Vers le ...' while keeping clean capitalization."""
    cleaned = re.sub(r"\s+", " ", (name or "").strip())
    if not cleaned:
        return ""
    stripped = _LEADING_TRAVEL_PREFIX_RE.sub("", cleaned).strip(" ,:-")
    if len(stripped) >= 3:
        if stripped[0].islower():
            stripped = stripped[0].upper() + stripped[1:]
        return stripped
    return cleaned


def _strip_status_parentheticals(text: str) -> str:
    """Remove trailing status annotations like '(Bloqué)' while keeping directional tags like '(Nord)'."""

    def _repl(match: re.Match[str]) -> str:
        inner_tokens = re.findall(r"[a-z0-9]+", _strip_accents_lower(match.group(1)))
        if not inner_tokens:
            return ""
        if any(t in _DIRECTIONAL_OR_ORDINAL_WORDS or any(c.isdigit() for c in t) for t in inner_tokens):
            return match.group(0)
        if any(t in _STATUS_PAREN_WORDS for t in inner_tokens):
            return ""
        return match.group(0)

    return re.sub(r"\s*\(([^)]*)\)", _repl, text).strip()


def _singularize_token(token: str) -> str:
    if len(token) >= 5 and token.endswith("ux"):
        return token[:-1]
    if len(token) >= 4 and token.endswith("s") and not token.endswith(("is", "us", "os", "ss")):
        return token[:-1]
    return token


def canonical_location_tokens(name: str) -> list[str]:
    """Produce accent-free, article-free, singularized content tokens for deduplicating map locations."""
    base = clean_location_display_name(name)
    base = _strip_status_parentheticals(base)
    ascii_lower = _strip_accents_lower(base)
    raw_tokens = re.findall(r"[a-z0-9]+", ascii_lower)
    tokens = [_singularize_token(t) for t in raw_tokens if t not in _LOCATION_STOPWORDS]
    return tokens or raw_tokens


def _is_minor_token_typo(t1: str, t2: str) -> bool:
    if t1 == t2:
        return True
    if len(t1) < 5 or len(t2) < 5:
        return False
    if any(c.isdigit() for c in t1) or any(c.isdigit() for c in t2):
        return False
    if t1 in _DIRECTIONAL_OR_ORDINAL_WORDS or t2 in _DIRECTIONAL_OR_ORDINAL_WORDS:
        return False
    if t1[:2] != t2[:2]:
        return False
    return difflib.SequenceMatcher(None, t1, t2).ratio() >= 0.70


def location_names_match(name_a: str, name_b: str) -> str | None:
    """Compare two location names and return match kind ('exact', 'typo', 'prefix') or None."""
    if not name_a or not name_b:
        return None
    if slugify_location(name_a) == slugify_location(name_b):
        return "exact"

    toks_a = canonical_location_tokens(name_a)
    toks_b = canonical_location_tokens(name_b)
    if not toks_a or not toks_b:
        return None

    if toks_a == toks_b:
        return "exact"

    # Typo match: same token count (>= 2), at most 1 differing long non-directional token
    if len(toks_a) == len(toks_b) and len(toks_a) >= 2:
        diffs = [(a, b) for a, b in zip(toks_a, toks_b) if a != b]
        if len(diffs) == 1 and _is_minor_token_typo(diffs[0][0], diffs[0][1]):
            return "typo"

    # Unambiguous prefix / short-alias match (e.g. 'Vers les Casernes' <-> 'Les Casernes de la Garnison')
    short, long = (toks_a, toks_b) if len(toks_a) < len(toks_b) else (toks_b, toks_a)
    if len(short) < len(long) and long[: len(short)] == short:
        extra = long[len(short) :]
        has_dir_in_extra = any(
            t in _DIRECTIONAL_OR_ORDINAL_WORDS or any(c.isdigit() for c in t) for t in extra
        )
        if not has_dir_in_extra:
            is_specific = len(short) >= 2 or (
                len(short) == 1
                and short[0] not in _GENERIC_PLACE_WORDS
                and short[0] not in _DIRECTIONAL_OR_ORDINAL_WORDS
                and not any(c.isdigit() for c in short[0])
            )
            if is_specific:
                return "prefix"

    return None


def _node_rank(node: dict[str, Any]) -> tuple[int, int, int, int]:
    return (
        1 if node.get("discovered") else 0,
        int(node.get("visited_count", 0)),
        -int(node.get("first_turn", 0)),
        len(canonical_location_tokens(str(node.get("name", "")))),
    )


def find_matching_map_node(
    name: str,
    existing_nodes: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Find an existing map node that represents the same location, avoiding duplicate rooms."""
    if not name or not existing_nodes:
        return None

    exact_matches: list[dict[str, Any]] = []
    typo_matches: list[dict[str, Any]] = []
    prefix_matches: list[dict[str, Any]] = []

    for node in existing_nodes:
        node_name = str(node.get("name", ""))
        kind = location_names_match(name, node_name)
        if kind == "exact":
            exact_matches.append(node)
        elif kind == "typo":
            typo_matches.append(node)
        elif kind == "prefix":
            prefix_matches.append(node)

    if exact_matches:
        return max(exact_matches, key=_node_rank)
    if typo_matches:
        return max(typo_matches, key=_node_rank)
    if len(prefix_matches) == 1:
        return prefix_matches[0]
    if len(prefix_matches) > 1:
        # Allow if all prefix matches are already canonical equivalents of each other
        first_toks = canonical_location_tokens(str(prefix_matches[0].get("name", "")))
        if all(canonical_location_tokens(str(n.get("name", ""))) == first_toks for n in prefix_matches[1:]):
            return max(prefix_matches, key=_node_rank)
    return None


def choose_preferred_location_name(
    existing_name: str,
    new_name: str,
    *,
    existing_discovered: bool,
    new_discovered: bool,
) -> str:
    """Choose the cleanest display name when merging or revisiting a canonical map location."""
    ex_clean = clean_location_display_name(existing_name) or existing_name.strip()
    new_clean = clean_location_display_name(new_name) or new_name.strip()
    if not ex_clean:
        return new_clean
    if not new_clean:
        return ex_clean

    # Never let an unexplored rumor overwrite an already visited room's established name
    if existing_discovered and not new_discovered:
        return ex_clean

    ex_has_status = _strip_status_parentheticals(ex_clean) != ex_clean
    new_has_status = _strip_status_parentheticals(new_clean) != new_clean

    # Upgrading a rumored node upon visiting it: drop status tags and travel prefixes, prefer descriptive name
    if new_discovered and not existing_discovered:
        if ex_has_status and not new_has_status:
            return new_clean
        if has_travel_prefix(existing_name) and not has_travel_prefix(new_name):
            return new_clean
        if len(canonical_location_tokens(new_clean)) >= len(canonical_location_tokens(ex_clean)):
            return new_clean
        return ex_clean

    # Both same discovery state: prefer no travel prefix, no status parenthetical, more descriptive tokens
    def _quality(raw: str, clean: str) -> tuple[int, int, int, int]:
        return (
            0 if has_travel_prefix(raw) else 1,
            0 if _strip_status_parentheticals(clean) != clean else 1,
            len(canonical_location_tokens(clean)),
            len(clean),
        )

    if _quality(new_name, new_clean) > _quality(existing_name, ex_clean):
        return new_clean
    return ex_clean


def infer_biome_and_icon(name: str, region: str = "", description: str = "") -> tuple[str, str]:
    blob = f"{name} {region} {description}".lower()
    rules = [
        (("faille", "cataclysme", "arcanique", "gouffre"), "rift", "🌀"),
        (("dragon", "wyverne", "pic", "mont", "calciné"), "dragons", "🐉"),
        (("aqueduc", "pont"), "marshes", "🌉"),
        (("marais", "marécage", "fange", "tourbière", "submergé"), "marshes", "🌿"),
        (("bastion", "forteresse", "rempart", "muraille", "garnison", "tour", "porte"), "fortress", "🏰"),
        (("caserne", "barracks", "armurerie", "poste de garde", "salle d'armes"), "fortress", "🛡️"),
        (("marbre", "palais", "sépulcre", "statue", "colonnade", "bibliothèque"), "marble", "🏛️"),
        (("crypte", "couloir", "salle", "cave", "galerie", "souterrain", "escalier", "passage"), "dungeon", "🕯️"),
        (("camp", "auberge", "marchand", "taverne"), "camp", "⛺"),
        (("route", "chaussée", "sentier", "carrefour"), "road", "🛤️"),
    ]
    for keywords, biome, icon in rules:
        if any(k in blob for k in keywords):
            return biome, icon
    return "ruins", "🏚️"


def match_landmark(name: str, region: str = "", description: str = "") -> dict[str, Any]:
    blob = f"{name} {region} {description}".lower()
    best = KINGDOM_LANDMARKS[0]
    best_score = 0
    for lm in KINGDOM_LANDMARKS:
        score = 0
        if lm["region"].lower() in blob:
            score += 2
        for kw in lm["keywords"]:
            if kw in blob:
                score += 3 if kw in name.lower() else 1
        if score > best_score:
            best_score = score
            best = lm
    return best if best_score > 0 else KINGDOM_LANDMARKS[2]  # default center imperial road


def compute_world_coords(
    name: str,
    region: str,
    description: str,
    existing_nodes: list[dict[str, Any]],
) -> tuple[float, float, str]:
    """Place a location near its matching Fractardom Kingdom landmark with slight anti-overlap jitter."""
    lm = match_landmark(name, region, description)
    base_x, base_y = float(lm["world_x"]), float(lm["world_y"])

    # Exact landmark match stays right on the landmark
    if slugify_location(name) == slugify_location(lm["name"]) or any(
        k in name.lower() for k in ("val-rouille", "fer-brisé", "marbre blanc")
    ) and not existing_nodes:
        return base_x, base_y, lm["id"]

    # Small deterministic spiral around landmark anchor so sub-rooms stay clustered in their region
    same_cluster = [
        n for n in existing_nodes if math.hypot(n["world_x"] - base_x, n["world_y"] - base_y) < 12.0
    ]
    idx = len(same_cluster)
    if idx == 0:
        return base_x, base_y, lm["id"]

    angle = idx * 2.3999632  # golden angle radians
    radius = min(8.5, 2.6 + 1.15 * math.sqrt(idx))
    wx = max(8.0, min(92.0, base_x + math.cos(angle) * radius))
    wy = max(10.0, min(90.0, base_y + math.sin(angle) * radius * 0.85))
    return round(wx, 2), round(wy, 2), lm["id"]


def compute_local_coords(
    parent_node: dict[str, Any] | None,
    existing_nodes: list[dict[str, Any]],
    direction_hint: str = "",
) -> tuple[float, float]:
    """Place a newly discovered location in the local dungeon/region SVG graph without overlapping."""
    if not existing_nodes or parent_node is None:
        return 0.0, 0.0

    px, py = float(parent_node["local_x"]), float(parent_node["local_y"])

    def _is_free(cx: float, cy: float) -> bool:
        for n in existing_nodes:
            if math.hypot(float(n["local_x"]) - cx, float(n["local_y"]) - cy) < 0.72:
                return False
        return True

    # Try direction hint first if provided (e.g. 'nord', 'est', 'bas')
    hint = (direction_hint or "").strip().lower()
    if hint in DIRECTION_VECTORS:
        dx, dy = DIRECTION_VECTORS[hint]
        for mult in (1.0, 1.7, 2.4):
            cx, cy = round(px + dx * mult, 2), round(py + dy * mult, 2)
            if _is_free(cx, cy):
                return cx, cy

    for dx, dy in LOCAL_CANDIDATE_OFFSETS:
        cx, cy = round(px + dx, 2), round(py + dy, 2)
        if _is_free(cx, cy):
            return cx, cy

    # Fallback expanding ring
    ring = 2.6
    for i in range(24):
        ang = (2 * math.pi * i) / 24
        cx, cy = round(px + math.cos(ang) * ring, 2), round(py + math.sin(ang) * ring, 2)
        if _is_free(cx, cy):
            return cx, cy
    return round(px + 1.5, 2), round(py + 1.5, 2)
