"""Site exploration mission lifecycle, quest templates, and randomized pacing for Fractardom."""

from __future__ import annotations

import random
from copy import deepcopy
from typing import Any

from .cartographer import KINGDOM_LANDMARKS
from .world import STARTING_LOCATIONS

# Randomized turn windows (inclusive)
PROPOSAL_TURN_RANGE: tuple[int, int] = (2, 4)
OPPORTUNITY_TURN_RANGE: tuple[int, int] = (2, 5)
RETRY_OPPORTUNITY_TURN_RANGE: tuple[int, int] = (1, 3)


def roll_proposal_delay(rng: random.Random | None = None) -> int:
    r = rng or random
    return r.randint(PROPOSAL_TURN_RANGE[0], PROPOSAL_TURN_RANGE[1])


def roll_opportunity_delay(rng: random.Random | None = None) -> int:
    r = rng or random
    return r.randint(OPPORTUNITY_TURN_RANGE[0], OPPORTUNITY_TURN_RANGE[1])


def roll_retry_opportunity_delay(rng: random.Random | None = None) -> int:
    r = rng or random
    return r.randint(RETRY_OPPORTUNITY_TURN_RANGE[0], RETRY_OPPORTUNITY_TURN_RANGE[1])


# Full catalog of explorable Fractardom sites (starting locations + kingdom landmarks)
SITE_CATALOG: dict[str, dict[str, Any]] = {
    "val_rouille": {
        **deepcopy(STARTING_LOCATIONS["val_rouille"]),
        "icon": "🌉",
        "active_quests": [],
    },
    "fer_brise": {
        **deepcopy(STARTING_LOCATIONS["fer_brise"]),
        "icon": "🏰",
        "active_quests": [],
    },
    "marbre_blanc": {
        **deepcopy(STARTING_LOCATIONS["marbre_blanc"]),
        "icon": "🏛️",
        "active_quests": [],
    },
    "marais_sans_nom": {
        "key": "marais_sans_nom",
        "icon": "🌿",
        "region": "Marches Noyées de Fractardom",
        "location_name": "Les Tourbières des Marais sans Nom",
        "location_description": (
            "Un brouillard livide rampe au-dessus d'eaux noires où affleurent les statues englouties "
            "d'une cité oubliée. Les passerelles de bois pourri craquent sous les pas tandis que des "
            "lumières pâles dansent entre les roseaux."
        ),
        "weather": "Brouillard épais et bruine froide",
        "time_of_day": "Crépuscule",
        "day_number": 1,
        "danger_level": 3,
        "active_quests": [],
        "nearby_exits": [
            "Passerelle engloutie du Sanctuaire",
            "Îlot des Statues Noyées",
            "Campement abandonné des braconniers",
        ],
        "notable_features": [
            "Colonnes immergées gravées de runes anciennes",
            "Feux follets dérivant sur la tourbe",
            "Épave d'une barge impériale envasée",
        ],
    },
    "chaussee_imperiale": {
        "key": "chaussee_imperiale",
        "icon": "🛤️",
        "region": "Cœur des Marches",
        "location_name": "Carrefour de l'Ancienne Chaussée Impériale",
        "location_description": (
            "Là où se croisaient jadis les grandes voies pavées de l'Empire, un vieux relais fortifié "
            "tombe en ruine. Des bornes milliaires brisées jalonnent la route, surveillées par des "
            "bandes de pillards et des éclaireurs sans maître."
        ),
        "weather": "Vent d'orage et nuages bas",
        "time_of_day": "Après-midi",
        "day_number": 1,
        "danger_level": 2,
        "active_quests": [],
        "nearby_exits": [
            "Relais fortifié en ruine",
            "Arche du Pont Brisé",
            "Bosquet des Bornes Milliaires",
        ],
        "notable_features": [
            "Bornes impériales marquées d'un aigle fendu",
            "Chariot renversé aux coffres fracturés",
            "Tour de guet incendiée au bord de la chaussée",
        ],
    },
    "pics_dragons": {
        "key": "pics_dragons",
        "icon": "🐉",
        "region": "Hautes Marches Calcinées",
        "location_name": "Contreforts des Pics des Dragons Endormis",
        "location_description": (
            "Une roche vitrifiée par le feu ancien s'élève vers des crêtes fumantes. Des cavernes "
            "béantes s'ouvrent dans la falaise, jonchées d'armures fondues et de trésors pillés par "
            "les bêtes draconiques."
        ),
        "weather": "Cendres portées par un vent brûlant",
        "time_of_day": "Midi voilé",
        "day_number": 1,
        "danger_level": 4,
        "active_quests": [],
        "nearby_exits": [
            "Gorge de Pierre Vitrifiée",
            "Antre Calciné des Wyvernes",
            "Autel d'Obsidienne des Crêtes",
        ],
        "notable_features": [
            "Squelettes de chevaliers soudés dans la roche fondue",
            "Crevasses exhalant une chaleur soufrée",
            "Nids géants accrochés aux pitons rocheux",
        ],
    },
    "faille_cataclysme": {
        "key": "faille_cataclysme",
        "icon": "🌀",
        "region": "Cœur Fracturé de l'Ancien Empire",
        "location_name": "Bordure de la Faille du Cataclysme",
        "location_description": (
            "Le sol s'ouvre sur un gouffre palpitant d'éclairs arcaniques où flottent des fragments "
            "de tours impériales. Les vestiges de la vieille capitale penchent au-dessus du vide, "
            "gorgés de reliques instables et de gardiens maudits."
        ),
        "weather": "Éclairs silencieux et poussière cristalline",
        "time_of_day": "Nuit crépusculaire",
        "day_number": 1,
        "danger_level": 5,
        "active_quests": [],
        "nearby_exits": [
            "Promontoire des Tours Brisées",
            "Passerelle de Cristal Instable",
            "Vaulte Souterraine de la Couronne",
        ],
        "notable_features": [
            "Monolithes lévitant au-dessus de l'abîme",
            "Fissures pulsant d'une lumière bleue",
            "Sceaux impériaux gravés dans le socle rocheux",
        ],
    },
}


# Site-specific & universal quest templates
SITE_QUEST_TEMPLATES: list[dict[str, Any]] = [
    # --- Val-Rouille ---
    {
        "key": "val_rouille_governor_seal",
        "site_keys": ["val_rouille"],
        "quest_type": "artifact",
        "icon": "📜",
        "title": "Le Sceau du Gouverneur Disparu",
        "giver": "Un vétéran éclaireur blessé",
        "proposal_hook": (
            "Un éclaireur réfugié sous une arche vous confie que le sceau de bronze du dernier "
            "gouverneur de Val-Rouille gît encore dans la salle forte de la garnison."
        ),
        "objective": "Retrouver le Sceau du Gouverneur dans les ruines de Val-Rouille.",
        "opportunity_hook": (
            "Derrière une grille tordue de la vieille garnison, vous apercevez enfin le coffret "
            "impérial renfermant le Sceau du Gouverneur — à portée de main, mais surveillé."
        ),
        "complete_action_label": "📜 Récupérer le Sceau du Gouverneur",
        "check_stat": "wis",
        "check_dc": 11,
        "guardian_enemies": ["orc_marauder", "ruin_scavenger"],
        "reward_xp": 180,
        "reward_gold": 45,
        "reward_item": {
            "name": "Sceau du Gouverneur de Val-Rouille",
            "item_type": "relic",
            "description": "Sceau impérial gravé conférant prestige et protection (+1 CA équipé).",
            "ac_bonus": 1,
            "value_gold": 80,
        },
    },
    {
        "key": "val_rouille_aqueduct_relic",
        "site_keys": ["val_rouille"],
        "quest_type": "artifact",
        "icon": "🏺",
        "title": "L'Aiguière Runique des Aqueducs",
        "giver": "Une inscription impériale gravée dans la pierre",
        "proposal_hook": (
            "Des glyphes à demi effacés sur un pilier mentionnent une relique hydraulique scellée "
            "dans le bassin supérieur de l'aqueduc avant la chute de l'Empire."
        ),
        "objective": "Exhumer l'Aiguière Runique enfouie dans les aqueducs de Val-Rouille.",
        "opportunity_hook": (
            "Un effondrement récent révèle la chambre du bassin supérieur : posée sur un piédestal "
            "moussu, l'Aiguière Runique luit faiblement sous la pluie."
        ),
        "complete_action_label": "🏺 Saisir l'Aiguière Runique",
        "check_stat": "dex",
        "check_dc": 11,
        "guardian_enemies": ["marsh_stalker"],
        "reward_xp": 170,
        "reward_gold": 40,
        "reward_item": {
            "name": "Aiguière Runique des Aqueducs",
            "item_type": "relic",
            "description": "Relique pré-cataclysme prisée des érudits de Fractardom.",
            "value_gold": 95,
        },
    },
    {
        "key": "val_rouille_orc_totem",
        "site_keys": ["val_rouille"],
        "quest_type": "purge",
        "icon": "🔥",
        "title": "Briser l'Autel des Maraudeurs",
        "giver": "Une sentinelle survivante des Marches",
        "proposal_hook": (
            "Une sentinelle cachée dans les décombres vous supplie de détruire le totem de guerre "
            "qu'une bande d'orcs vient d'ériger au cœur de la garnison."
        ),
        "objective": "Détruire l'autel de guerre orc qui rallie les maraudeurs à Val-Rouille.",
        "opportunity_hook": (
            "La fumée grasse d'un brasero vous mène droit au totem d'ossements dressé dans la cour "
            "intérieure : c'est le moment idéal pour le renverser."
        ),
        "complete_action_label": "🔥 Renverser l'autel orc",
        "check_stat": "str",
        "check_dc": 11,
        "guardian_enemies": ["orc_marauder", "orc_shaman"],
        "reward_xp": 200,
        "reward_gold": 50,
        "reward_item": {
            "name": "Potion de soins supérieure",
            "item_type": "consumable",
            "description": "Élixir alchimique puissant (3d4+3 PV).",
            "heal_dice": "3d4+3",
            "value_gold": 45,
        },
    },
    # --- Fer-Brisé ---
    {
        "key": "fer_brise_sealed_armory",
        "site_keys": ["fer_brise"],
        "quest_type": "infiltrate",
        "icon": "🗝️",
        "title": "L'Armurerie Scellée du Bastion",
        "giver": "Un vieux forgeron de garnison",
        "proposal_hook": (
            "Un forgeron réfugié près du campement vous révèle l'existence d'une armurerie impériale "
            "intacte sous les remparts noircis de Fer-Brisé."
        ),
        "objective": "Forcer l'accès à l'armurerie scellée et en récupérer la lame de commandement.",
        "opportunity_hook": (
            "Vous débouchez enfin devant la lourde porte de bronze de l'armurerie scellée : son "
            "mécanisme est fissuré et la salle semble accessible."
        ),
        "complete_action_label": "🗝️ Ouvrir l'armurerie scellée",
        "check_stat": "dex",
        "check_dc": 12,
        "guardian_enemies": ["warlord_mercenary", "ruin_scavenger"],
        "reward_xp": 200,
        "reward_gold": 55,
        "reward_item": {
            "name": "Lame Trempée de Fer-Brisé",
            "item_type": "weapon",
            "description": "Épée d'officier forgée avant la chute (+1 au toucher).",
            "damage_dice": "1d8",
            "damage_type": "tranchant",
            "attack_stat": "str",
            "attack_bonus": 1,
            "value_gold": 85,
        },
    },
    {
        "key": "fer_brise_captive_scouts",
        "site_keys": ["fer_brise"],
        "quest_type": "rescue",
        "icon": "🧭",
        "title": "Libérer les Éclaireurs Captifs",
        "giver": "Un messager de la guilde libre",
        "proposal_hook": (
            "Des mercenaires d'un seigneur de guerre retiennent deux éclaireurs dans les casemates "
            "de Fer-Brisé pour leur soutirer des cartes des cryptes."
        ),
        "objective": "Délivrer les éclaireurs prisonniers dans les casemates de Fer-Brisé.",
        "opportunity_hook": (
            "La relève des gardes laisse le couloir des casemates brièvement dégagé : les barreaux "
            "de la cellule où attendent les éclaireurs sont juste devant vous."
        ),
        "complete_action_label": "🧭 Libérer les captifs",
        "check_stat": "cha",
        "check_dc": 11,
        "guardian_enemies": ["warlord_mercenary", "warlord_mercenary"],
        "reward_xp": 210,
        "reward_gold": 60,
        "reward_item": {
            "name": "Carte Annotée des Marches",
            "item_type": "relic",
            "description": "Parchemin précieux détaillant les caches de la frontière.",
            "value_gold": 75,
        },
    },
    {
        "key": "fer_brise_dragon_ledger",
        "site_keys": ["fer_brise"],
        "quest_type": "artifact",
        "icon": "🐉",
        "title": "L'Écaille Noircie de la Tour",
        "giver": "Un marchand de reliques opportuniste",
        "proposal_hook": (
            "Un collectionneur offre une forte récompense pour l'écaille draconique incrustée dans "
            "le donjon depuis l'assaut qui noircit jadis Fer-Brisé."
        ),
        "objective": "Extraire l'Écaille Noircie fichée au sommet de la tour éventrée.",
        "opportunity_hook": (
            "En atteignant la galerie haute, vous distinguez l'éclat sombre de l'écaille draconique "
            "enfoncée dans la pierre vitrifiée."
        ),
        "complete_action_label": "🐉 Extraire l'écaille draconique",
        "check_stat": "str",
        "check_dc": 12,
        "guardian_enemies": ["drake_whelp"],
        "reward_xp": 230,
        "reward_gold": 65,
        "reward_item": {
            "name": "Écaille Noircie de Fer-Brisé",
            "item_type": "relic",
            "description": "Écaille draconique durcie par le feu (+1 CA équipée).",
            "ac_bonus": 1,
            "value_gold": 110,
        },
    },
    # --- Marbre Blanc ---
    {
        "key": "marbre_blanc_astrolabe",
        "site_keys": ["marbre_blanc"],
        "quest_type": "artifact",
        "icon": "🔮",
        "title": "L'Astrolabe Pré-Cataclysme",
        "giver": "Une archiviste en exil",
        "proposal_hook": (
            "Une érudite vous assure qu'un astrolabe arcanique intact repose encore dans la "
            "bibliothèque engloutie sous les Sépulcres de Marbre Blanc."
        ),
        "objective": "Exhumer l'Astrolabe Pré-Cataclysme dans les caves de Marbre Blanc.",
        "opportunity_hook": (
            "Au centre d'une rotonde de marbre fendu, l'Astrolabe tourne encore lentement dans une "
            "aura bleutée : l'instant est venu de vous en emparer."
        ),
        "complete_action_label": "🔮 Récupérer l'Astrolabe",
        "check_stat": "int",
        "check_dc": 12,
        "guardian_enemies": ["skeletal_legionnaire", "skeletal_legionnaire"],
        "reward_xp": 240,
        "reward_gold": 70,
        "reward_item": {
            "name": "Astrolabe Pré-Cataclysme",
            "item_type": "relic",
            "description": "Sphère arcanique vibrante d'avant la chute de la capitale (+1 CA).",
            "ac_bonus": 1,
            "value_gold": 125,
        },
    },
    {
        "key": "marbre_blanc_whispering_crown",
        "site_keys": ["marbre_blanc"],
        "quest_type": "purge",
        "icon": "👑",
        "title": "Apaiser le Chœur des Sépulcres",
        "giver": "Un pèlerin terrifié",
        "proposal_hook": (
            "Les murmures arcaniques qui montent sous les dalles réveillent les anciens légionnaires "
            "squelettes ; seul le bris du reliquaire corrompu fera taire la malédiction."
        ),
        "objective": "Purifier ou briser le reliquaire maudit sous le palais de Marbre Blanc.",
        "opportunity_hook": (
            "Les murmures atteignent leur paroxysme devant un sarcophage ouvert d'où jaillit une "
            "flamme pâle : le reliquaire corrompu est exposé devant vous."
        ),
        "complete_action_label": "👑 Purifier le reliquaire maudit",
        "check_stat": "wis",
        "check_dc": 12,
        "guardian_enemies": ["skeletal_legionnaire", "orc_shaman"],
        "reward_xp": 240,
        "reward_gold": 65,
        "reward_item": {
            "name": "Diadème de Marbre Purifié",
            "item_type": "relic",
            "description": "Relique royale débarrassée de sa malédiction.",
            "value_gold": 120,
        },
    },
    # --- Marais sans Nom ---
    {
        "key": "marais_sunken_idol",
        "site_keys": ["marais_sans_nom"],
        "quest_type": "artifact",
        "icon": "🗿",
        "title": "L'Idole de la Barge Envasée",
        "giver": "Un survivant couvert de boue",
        "proposal_hook": (
            "Une barge impériale chargée d'offrandes a sombré dans les tourbières ; son coffre "
            "principal contiendrait une idole d'or pâle intacte."
        ),
        "objective": "Récupérer l'Idole Impériale dans l'épave envasée des Marais sans Nom.",
        "opportunity_hook": (
            "La brume s'écarte brusquement autour de la coque brisée de la barge : le coffre scellé "
            "émerge à demi de la vase."
        ),
        "complete_action_label": "🗿 Extraire l'Idole de la barge",
        "check_stat": "wis",
        "check_dc": 12,
        "guardian_enemies": ["marsh_stalker", "ruin_scavenger"],
        "reward_xp": 220,
        "reward_gold": 65,
        "reward_item": {
            "name": "Idole de la Barge Impériale",
            "item_type": "relic",
            "description": "Statuette d'or terni couverte de symboles anciens.",
            "value_gold": 115,
        },
    },
    # --- Chaussée Impériale ---
    {
        "key": "chaussee_imperial_dispatch",
        "site_keys": ["chaussee_imperiale"],
        "quest_type": "infiltrate",
        "icon": "✉️",
        "title": "La Dépêche de la Couronne",
        "giver": "Un coursier mourant",
        "proposal_hook": (
            "Des pillards ont dérobé un cylindre scellé renfermant d'anciennes cartes de garnisons "
            "le long de la Chaussée Impériale."
        ),
        "objective": "Reprendre la Dépêche Scellée aux pillards du Carrefour.",
        "opportunity_hook": (
            "Au détour du relais en ruine, vous repérez le campement de fortune où le cylindre "
            "impérial est posé près d'un feu mourant."
        ),
        "complete_action_label": "✉️ Reprendre la Dépêche Scellée",
        "check_stat": "dex",
        "check_dc": 11,
        "guardian_enemies": ["ruin_scavenger", "warlord_mercenary"],
        "reward_xp": 190,
        "reward_gold": 55,
        "reward_item": {
            "name": "Cylindre de la Couronne",
            "item_type": "relic",
            "description": "Étui impérial contenant des plans de forteresses oubliées.",
            "value_gold": 90,
        },
    },
    # --- Pics des Dragons ---
    {
        "key": "pics_dragons_ember_heart",
        "site_keys": ["pics_dragons"],
        "quest_type": "artifact",
        "icon": "💎",
        "title": "La Gemme des Cendres Draconiques",
        "giver": "Un chasseur de dragons balafré",
        "proposal_hook": (
            "Au cœur des crêtes calcinées repose une gemme née du souffle des dragons anciens, "
            "capable de forger des armes légendaires."
        ),
        "objective": "S'emparer de la Gemme des Cendres dans les Pics des Dragons.",
        "opportunity_hook": (
            "Dans une alcôve de pierre vitrifiée, la Gemme des Cendres irradie une lueur rubis — "
            "mais le bruissement d'ailes résonne tout près."
        ),
        "complete_action_label": "💎 Saisir la Gemme des Cendres",
        "check_stat": "dex",
        "check_dc": 13,
        "guardian_enemies": ["drake_whelp", "orc_shaman"],
        "reward_xp": 280,
        "reward_gold": 90,
        "reward_item": {
            "name": "Gemme des Cendres Draconiques",
            "item_type": "relic",
            "description": "Cristal incandescent conférant une aura ardente (+1 CA).",
            "ac_bonus": 1,
            "value_gold": 150,
        },
    },
    # --- Faille du Cataclysme ---
    {
        "key": "faille_shard_of_crown",
        "site_keys": ["faille_cataclysme"],
        "quest_type": "artifact",
        "icon": "🌀",
        "title": "L'Éclat du Trône Fendu",
        "giver": "Un écho arcanique de l'Ancienne Capitale",
        "proposal_hook": (
            "Une résonance cristalline vous guide vers un fragment intact du sceau royal qui "
            "maintenait jadis l'équilibre de la capitale avant le Cataclysme."
        ),
        "objective": "Stabiliser et récupérer l'Éclat du Trône au bord de la Faille.",
        "opportunity_hook": (
            "Sur un promontoire suspendu au-dessus du gouffre, l'Éclat du Trône lévite au cœur "
            "d'un cercle de runes déclinant : vous pouvez enfin le saisir."
        ),
        "complete_action_label": "🌀 Saisir l'Éclat du Trône",
        "check_stat": "int",
        "check_dc": 13,
        "guardian_enemies": ["elder_wyrmling"],
        "reward_xp": 340,
        "reward_gold": 110,
        "reward_item": {
            "name": "Éclat du Trône de Fractardom",
            "item_type": "relic",
            "description": "Fragment légendaire de la couronne impériale (+2 CA équipé).",
            "ac_bonus": 2,
            "value_gold": 200,
        },
    },
    # --- Universal Quests (available on ANY site if site quests are refused or revisited) ---
    {
        "key": "univ_lost_artifact",
        "site_keys": ["*"],
        "quest_type": "artifact",
        "icon": "🏺",
        "title": "L'Artefact Oublié des Ruines",
        "giver": "Un parchemin codé trouvé dans les décombres",
        "proposal_hook": (
            "Vous mettez la main sur les notes d'un pillard disparu indiquant la cache d'un "
            "artefact impérial dissimulé quelque part sur ce site."
        ),
        "objective": "Localiser et récupérer l'Artefact Oublié caché dans ce site.",
        "opportunity_hook": (
            "Les repères du parchemin convergent enfin vers une niche dissimulée derrière une "
            "dalle fendue : l'artefact scintille à l'intérieur !"
        ),
        "complete_action_label": "🏺 Saisir l'Artefact Oublié",
        "check_stat": "wis",
        "check_dc": 11,
        "guardian_enemies": ["ruin_scavenger", "skeletal_legionnaire"],
        "reward_xp": 180,
        "reward_gold": 50,
        "reward_item": {
            "name": "Reliquaire de l'Ancien Empire",
            "item_type": "relic",
            "description": "Artefact finement ciselé portant les armes de Fractardom.",
            "value_gold": 90,
        },
    },
    {
        "key": "univ_stranded_survivor",
        "site_keys": ["*"],
        "quest_type": "rescue",
        "icon": "🛟",
        "title": "Secourir l'Expédition Piégée",
        "giver": "Un signal de détresse lointain",
        "proposal_hook": (
            "Un appel à l'aide et la lueur d'une torche vacillante trahissent la présence d'un "
            "groupe d'explorateurs encerclés dans les profondeurs du site."
        ),
        "objective": "Rejoindre et extraire les survivants piégés sur ce site.",
        "opportunity_hook": (
            "Vous parvenez enfin devant la barricade de fortune derrière laquelle les survivants "
            "tiennent bon : vous avez une ouverture pour les mettre à l'abri !"
        ),
        "complete_action_label": "🛟 Extraire les survivants",
        "check_stat": "cha",
        "check_dc": 11,
        "guardian_enemies": ["orc_marauder", "ruin_scavenger"],
        "reward_xp": 190,
        "reward_gold": 55,
        "reward_item": {
            "name": "Potion de soins",
            "item_type": "consumable",
            "description": "Fiole offerte par les survivants reconnaissants (2d4+2 PV).",
            "heal_dice": "2d4+2",
            "value_gold": 25,
        },
    },
    {
        "key": "univ_cursed_banner",
        "site_keys": ["*"],
        "quest_type": "artifact",
        "icon": "🚩",
        "title": "L'Étendard de la Cohorte Perdue",
        "giver": "Un soldat fantôme ou vieux vétéran",
        "proposal_hook": (
            "Les vestiges d'une cohorte impériale portent encore l'emplacement de son étendard "
            "de bataille, trophée d'une immense valeur symbolique."
        ),
        "objective": "Retrouver l'Étendard de la Cohorte Perdue avant les pillards.",
        "opportunity_hook": (
            "Au fond d'une salle effondrée, planté entre des boucliers brisés, l'Étendard de "
            "la Cohorte se dresse encore fièrement devant vous."
        ),
        "complete_action_label": "🚩 S'emparer de l'Étendard",
        "check_stat": "str",
        "check_dc": 11,
        "guardian_enemies": ["skeletal_legionnaire", "warlord_mercenary"],
        "reward_xp": 195,
        "reward_gold": 50,
        "reward_item": {
            "name": "Étendard de la Cohorte Perdue",
            "item_type": "relic",
            "description": "Drapeau impérial en lambeaux inspirant courage au groupe.",
            "value_gold": 95,
        },
    },
    {
        "key": "univ_arcane_cache",
        "site_keys": ["*"],
        "quest_type": "infiltrate",
        "icon": "✨",
        "title": "La Cache Runique des Érudits",
        "giver": "Un grimoire déchiré",
        "proposal_hook": (
            "Des pages arrachées d'un carnet arcanique décrivent une cache scellée par des runes "
            "renfermant un cristal énergétique intact."
        ),
        "objective": "Déverrouiller la Cache Runique dissimulée sur ce site.",
        "opportunity_hook": (
            "Les runes tracées sur un mur de pierre s'illuminent à votre approche : le mécanisme "
            "de la Cache Runique attend d'être déverrouillé !"
        ),
        "complete_action_label": "✨ Déverrouiller la Cache Runique",
        "check_stat": "int",
        "check_dc": 11,
        "guardian_enemies": ["orc_shaman"],
        "reward_xp": 185,
        "reward_gold": 60,
        "reward_item": {
            "name": "Cristal de Résonance",
            "item_type": "relic",
            "description": "Cristal arcanique purifié (+1 CA équipé).",
            "ac_bonus": 1,
            "value_gold": 100,
        },
    },
]


def get_site_template(site_key: str) -> dict[str, Any]:
    return deepcopy(SITE_CATALOG.get(site_key, SITE_CATALOG["val_rouille"]))


def list_site_catalog() -> list[dict[str, Any]]:
    return [
        {
            "key": s["key"],
            "icon": s.get("icon", "🏚️"),
            "location_name": s["location_name"],
            "region": s["region"],
            "description": s["location_description"],
            "danger_level": int(s.get("danger_level", 2)),
        }
        for s in SITE_CATALOG.values()
    ]


def infer_site_key(location_name: str, region: str = "") -> str:
    """Infer a canonical site key from a location name or region (for legacy saves)."""
    haystack = f"{location_name or ''} {region or ''}".lower()
    for lm in KINGDOM_LANDMARKS:
        for kw in lm.get("keywords", ()):
            if kw in haystack:
                return str(lm["key"])
    for key, site in SITE_CATALOG.items():
        if key in haystack or site["location_name"].lower() in haystack:
            return key
    return "val_rouille"


def pick_quest_for_site(
    site_key: str,
    refused_keys: list[str] | None = None,
    site_name: str = "",
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Select a quest for the site, strictly excluding already-refused quests whenever possible."""
    r = rng or random
    refused = set(refused_keys or [])

    site_specific = [
        q for q in SITE_QUEST_TEMPLATES
        if site_key in q.get("site_keys", []) and q["key"] not in refused
    ]
    universal = [
        q for q in SITE_QUEST_TEMPLATES
        if "*" in q.get("site_keys", []) and q["key"] not in refused
    ]

    if site_specific:
        chosen = deepcopy(r.choice(site_specific))
    elif universal:
        chosen = deepcopy(r.choice(universal))
    else:
        # All quests in the entire catalog were refused; recycle excluding the most recently refused
        last_refused = refused_keys[-1] if refused_keys else ""
        fallback_pool = [q for q in SITE_QUEST_TEMPLATES if q["key"] != last_refused] or SITE_QUEST_TEMPLATES
        chosen = deepcopy(r.choice(fallback_pool))

    if site_name and "*" in chosen.get("site_keys", []):
        chosen["objective"] = chosen["objective"].replace("ce site", site_name)
    return chosen
