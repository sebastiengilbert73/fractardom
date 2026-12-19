"""Dynamic Cartographer for Fractardom: world map landmarks, fog of war, and local dungeon graph."""

from __future__ import annotations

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
