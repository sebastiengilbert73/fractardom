"""World lore, starting classes, NPC companions, locations, and bestiary for Fractardom."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

FRACTARDOM_INTRO_EN = (
    "Once, the paved roads of Fractardom linked a thousand cities beneath the banner of an "
    "invincible crown, whose legions in gleaming armor enforced peace to the very edges of "
    "the known world. Yet the empire shattered from within: hollowed out by fratricidal wars "
    "of succession and an arcane cataclysm that cleaved the very bedrock of its capital, the "
    "giant collapsed beneath its own weight. Seizing upon this chaos, ancient evils clawed "
    "their way up from the bowels of the earth—hordes of marauding orcs and dragons that had "
    "slumbered in the deep for millennia swept across the borderlands and reclaimed vast "
    "stretches of the realm. Today, the iron of the old garrisons rusts under relentless rains, "
    "gutted aqueducts spill into nameless marshes, and marble palaces stand as little more than "
    "bleached skeletons where scavengers nest.\n\n"
    "Still, upon the ashes of this lost grandeur, life clings on with fierce stubbornness. "
    "Opportunistic warlords fight over the remnants of imperial fortresses spared from "
    "dragonfire, while guilds of plunderers delve into the depths of sunken cities to unearth "
    "relics of a bygone age. In treading the fractured lands of Fractardom, you do not merely "
    "walk across a graveyard of forgotten kings—you step into a lawless frontier, where every "
    "ruin holds the promise of glory, or a curse merely waiting to be awakened."
)

FRACTARDOM_INTRO_FR = (
    "Jadis, les routes pavées de Fractardom reliaient mille cités sous la bannière d'une "
    "couronne invincible, dont les légions aux armures étincelantes imposaient la paix "
    "jusqu'aux confins du monde connu. Pourtant, l'empire s'est brisé de l'intérieur : vidé "
    "par des guerres de succession fratricides et un cataclysme arcanique qui fendit jusqu'au "
    "socle rocheux de sa capitale, le géant s'effondra sous son propre poids. Profitant de ce "
    "chaos, d'anciens maux s'arrachèrent des entrailles de la terre — des hordes d'orcs "
    "maraudeurs et des dragons assoupis dans les profondeurs depuis des millénaires déferlèrent "
    "sur les marches et reprirent de vastes étendues du royaume. Aujourd'hui, le fer des vieilles "
    "garnisons rouille sous des pluies incessantes, les aqueducs éventrés se déversent dans des "
    "marais sans nom, et les palais de marbre ne sont plus que des squelettes blanchis où nichent "
    "les charognards.\n\n"
    "Pourtant, sur les cendres de cette grandeur perdue, la vie s'accroche avec une obstination "
    "farouche. Des seigneurs de guerre opportunistes se disputent les vestiges des forteresses "
    "impériales épargnées par le feu des dragons, tandis que des guildes de pillards s'enfoncent "
    "dans les profondeurs de cités englouties pour en exhumer les reliques d'un âge révolu. En "
    "foulant les terres fracturées de Fractardom, vous ne traversez pas seulement un cimetière de "
    "rois oubliés — vous pénétrez une frontière sans loi, où chaque ruine recèle la promesse "
    "d'une gloire éternelle, ou d'une malédiction qui n'attend qu'à être éveillée."
)


PLAYER_CLASSES: dict[str, dict[str, Any]] = {
    "legionnaire": {
        "key": "legionnaire",
        "name": "Légionnaire Déchu",
        "name_en": "Fallen Legionnaire",
        "archetype": "Guerrier",
        "portrait_icon": "🛡️",
        "description": "Survivant d'une garnison impériale brisée. Maître du fer, du bouclier et de la ligne de front.",
        "max_hp": 22,
        "str_stat": 16,
        "dex_stat": 12,
        "con_stat": 15,
        "int_stat": 10,
        "wis_stat": 11,
        "cha_stat": 11,
        "gold": 25,
        "ability_key": "power_strike",
        "ability_name": "Frappe Impériale",
        "ability_description": "Attaque lourde (-2 au jet d'attaque, +1d6 dégâts supplémentaires si touché).",
        "starting_items": [
            {
                "name": "Épée longue impériale",
                "item_type": "weapon",
                "description": "Une lame gravée de l'aigle fendu de Fractardom.",
                "equipped": True,
                "damage_dice": "1d8",
                "damage_type": "tranchant",
                "attack_stat": "str",
                "attack_bonus": 0,
                "value_gold": 20,
            },
            {
                "name": "Cotte de mailles rouillée",
                "item_type": "armor",
                "description": "Mailles impériales ternies par la pluie, mais encore solides.",
                "equipped": True,
                "armor_base_ac": 14,
                "armor_dex_cap": 2,
                "value_gold": 45,
            },
            {
                "name": "Bouclier de légion cabossé",
                "item_type": "shield",
                "description": "Un pavois marqué par d'anciennes griffes d'orc.",
                "equipped": True,
                "ac_bonus": 2,
                "value_gold": 15,
            },
            {
                "name": "Potion de soins",
                "item_type": "consumable",
                "description": "Fiole d'élixir carmin qui referme les plaies (2d4+2 PV).",
                "quantity": 2,
                "heal_dice": "2d4+2",
                "value_gold": 25,
            },
        ],
    },
    "eclaireur": {
        "key": "eclaireur",
        "name": "Éclaireur des Marches",
        "name_en": "Borderlands Ranger",
        "archetype": "Rôdeur",
        "portrait_icon": "🏹",
        "description": "Pisteur aguerri des marais sans nom et des aqueducs effondrés. Rapide et mortel à distance.",
        "max_hp": 18,
        "str_stat": 12,
        "dex_stat": 16,
        "con_stat": 13,
        "int_stat": 11,
        "wis_stat": 14,
        "cha_stat": 10,
        "gold": 30,
        "ability_key": "precision_shot",
        "ability_name": "Tir Précis",
        "ability_description": "Vise un défaut d'armure (+2 au jet d'attaque, +1d4 dégâts perforants).",
        "starting_items": [
            {
                "name": "Arc long d'if noir",
                "item_type": "weapon",
                "description": "Taillé dans les bois pétrifiés des marches du Nord.",
                "equipped": True,
                "damage_dice": "1d8",
                "damage_type": "perforant",
                "attack_stat": "dex",
                "attack_bonus": 0,
                "value_gold": 30,
            },
            {
                "name": "Dague de chasse",
                "item_type": "weapon",
                "description": "Lame courte de secours pour le corps-à-corps.",
                "equipped": False,
                "damage_dice": "1d4",
                "damage_type": "perforant",
                "attack_stat": "dex",
                "value_gold": 8,
            },
            {
                "name": "Armure de cuir clouté",
                "item_type": "armor",
                "description": "Souple et silencieuse dans les marécages.",
                "equipped": True,
                "armor_base_ac": 12,
                "armor_dex_cap": 99,
                "value_gold": 35,
            },
            {
                "name": "Potion de soins",
                "item_type": "consumable",
                "description": "Fiole d'élixir carmin qui referme les plaies (2d4+2 PV).",
                "quantity": 2,
                "heal_dice": "2d4+2",
                "value_gold": 25,
            },
        ],
    },
    "erudit": {
        "key": "erudit",
        "name": "Érudit du Cataclysme",
        "name_en": "Cataclysm Arcanist",
        "archetype": "Mage",
        "portrait_icon": "🔮",
        "description": "Ancien apprenti des tours fracturées, manipulant les braises arcaniques issues de la Faille.",
        "max_hp": 15,
        "str_stat": 8,
        "dex_stat": 14,
        "con_stat": 12,
        "int_stat": 16,
        "wis_stat": 14,
        "cha_stat": 12,
        "gold": 35,
        "ability_key": "fire_bolt",
        "ability_name": "Trait de Braise",
        "ability_description": "Attaque de sort arcanique (INT) infligeant 1d10 + mod. INT dégâts de feu.",
        "starting_items": [
            {
                "name": "Bâton runique fêlé",
                "item_type": "weapon",
                "description": "Un bâton de chêne serti d'un éclat de cristal de la capitale.",
                "equipped": True,
                "damage_dice": "1d6",
                "damage_type": "arcanique",
                "attack_stat": "int",
                "attack_bonus": 1,
                "value_gold": 25,
            },
            {
                "name": "Robe tissée de runes",
                "item_type": "armor",
                "description": "Étoffe légère renforcée de sceaux protecteurs.",
                "equipped": True,
                "armor_base_ac": 11,
                "armor_dex_cap": 99,
                "ac_bonus": 1,
                "value_gold": 30,
            },
            {
                "name": "Potion de soins",
                "item_type": "consumable",
                "description": "Fiole d'élixir carmin qui referme les plaies (2d4+2 PV).",
                "quantity": 2,
                "heal_dice": "2d4+2",
                "value_gold": 25,
            },
            {
                "name": "Fragment d'obsidienne arcanique",
                "item_type": "relic",
                "description": "Vibre faiblement près des ruines pré-cataclysme.",
                "equipped": False,
                "value_gold": 40,
            },
        ],
    },
    "pillard": {
        "key": "pillard",
        "name": "Pillard de Reliques",
        "name_en": "Relic Delver",
        "archetype": "Roublard",
        "portrait_icon": "🗡️",
        "description": "Membre débrouillard d'une guilde d'explorateurs de cités englouties. Rusé, agile et opportuniste.",
        "max_hp": 17,
        "str_stat": 10,
        "dex_stat": 16,
        "con_stat": 12,
        "int_stat": 13,
        "wis_stat": 11,
        "cha_stat": 14,
        "gold": 40,
        "ability_key": "sneak_strike",
        "ability_name": "Estocade Sournoise",
        "ability_description": "Avantage si un compagnon est debout ; ajoute +1d6 dégâts perforants.",
        "starting_items": [
            {
                "name": "Rapière des guildes",
                "item_type": "weapon",
                "description": "Fine lame équilibrée idéale pour percer les jointures d'armure.",
                "equipped": True,
                "damage_dice": "1d8",
                "damage_type": "perforant",
                "attack_stat": "dex",
                "attack_bonus": 0,
                "value_gold": 25,
            },
            {
                "name": "Armure de cuir sombre",
                "item_type": "armor",
                "description": "Cuir huilé qui ne reflète ni la lune ni les torches.",
                "equipped": True,
                "armor_base_ac": 12,
                "armor_dex_cap": 99,
                "value_gold": 30,
            },
            {
                "name": "Potion de soins",
                "item_type": "consumable",
                "description": "Fiole d'élixir carmin qui referme les plaies (2d4+2 PV).",
                "quantity": 2,
                "heal_dice": "2d4+2",
                "value_gold": 25,
            },
            {
                "name": "Trousse de crochetage impériale",
                "item_type": "misc",
                "description": "Outils en acier fin pour coffres et herses oubliées.",
                "quantity": 1,
                "value_gold": 20,
            },
        ],
    },
}


STARTING_COMPANIONS: dict[str, dict[str, Any]] = {
    "aldric": {
        "key": "aldric",
        "name": "Ser Aldric de Vaelen",
        "race": "Humain",
        "char_class": "Paladin Brisé",
        "portrait_icon": "⚜️",
        "max_hp": 22,
        "str_stat": 15,
        "dex_stat": 10,
        "con_stat": 14,
        "int_stat": 10,
        "wis_stat": 12,
        "cha_stat": 14,
        "gold": 12,
        "loyalty": 80,
        "personality": "Stoïque, loyal, hanté par le serment qu'il n'a pu tenir lors de la chute de la capitale.",
        "backstory": "Ancien capitaine de la Septième Légion, il porte encore son tabard déchiré et protège ceux qui refusent la tyrannie des seigneurs de guerre.",
        "ability_key": "lay_on_hands",
        "ability_name": "Imposition des Mains",
        "ability_description": "Soigne un allié blessé de 1d8 + mod. CHA PV.",
        "starting_items": [
            {
                "name": "Hallebarde de la Septième",
                "item_type": "weapon",
                "description": "Arme d'hast lourde gravée de runes de garde.",
                "equipped": True,
                "damage_dice": "1d8",
                "damage_type": "tranchant",
                "attack_stat": "str",
                "value_gold": 22,
            },
            {
                "name": "Cuirasse ébréchée",
                "item_type": "armor",
                "description": "Plastron d'acier impérial encore robuste.",
                "equipped": True,
                "armor_base_ac": 14,
                "armor_dex_cap": 2,
                "value_gold": 40,
            },
            {
                "name": "Bouclier de Vaelen",
                "item_type": "shield",
                "description": "Bouclier blasonné d'un lys brisé.",
                "equipped": True,
                "ac_bonus": 2,
                "value_gold": 15,
            },
            {
                "name": "Potion de soins",
                "item_type": "consumable",
                "description": "Élixir curatif d'urgence (2d4+2 PV).",
                "quantity": 1,
                "heal_dice": "2d4+2",
                "value_gold": 25,
            },
        ],
    },
    "lyra": {
        "key": "lyra",
        "name": "Lyra « Main-d'Ombre »",
        "race": "Demi-Elfe",
        "char_class": "Chasseuse de Reliques",
        "portrait_icon": "🦊",
        "max_hp": 16,
        "str_stat": 10,
        "dex_stat": 16,
        "con_stat": 12,
        "int_stat": 13,
        "wis_stat": 12,
        "cha_stat": 14,
        "gold": 28,
        "loyalty": 68,
        "personality": "Sarcastique, pragmatique, fascinée par les trésors engloutis mais farouchement fidèle en combat.",
        "backstory": "Ancienne éclaireuse d'une guilde de pillards qui l'a trahie dans les caves d'un palais de marbre.",
        "ability_key": "precision_shot",
        "ability_name": "Carreau Vicieux",
        "ability_description": "Tir ciblé d'arbalète (+2 touche, +1d4 dégâts perforants).",
        "starting_items": [
            {
                "name": "Arbalète légère de guilde",
                "item_type": "weapon",
                "description": "Mécanisme silencieux entretenu avec soin.",
                "equipped": True,
                "damage_dice": "1d8",
                "damage_type": "perforant",
                "attack_stat": "dex",
                "value_gold": 28,
            },
            {
                "name": "Gilet de cuir renforcé",
                "item_type": "armor",
                "description": "Souple et muni de multiples poches à reliques.",
                "equipped": True,
                "armor_base_ac": 12,
                "armor_dex_cap": 99,
                "value_gold": 30,
            },
            {
                "name": "Potion de soins",
                "item_type": "consumable",
                "description": "Élixir curatif volé à un apothicaire (2d4+2 PV).",
                "quantity": 1,
                "heal_dice": "2d4+2",
                "value_gold": 25,
            },
        ],
    },
    "orin": {
        "key": "orin",
        "name": "Frère Orin des Cendres",
        "race": "Nain",
        "char_class": "Clerc Archiviste",
        "portrait_icon": "🕯️",
        "max_hp": 19,
        "str_stat": 13,
        "dex_stat": 10,
        "con_stat": 14,
        "int_stat": 13,
        "wis_stat": 16,
        "cha_stat": 11,
        "gold": 15,
        "loyalty": 78,
        "personality": "Calme, érudit, prompt à réciter l'histoire impériale tout en pansant les blessures de ses compagnons.",
        "backstory": "Gardien des chroniques oubliées, il sillonne Fractardom pour consigner les ruines avant que les flammes draconiques n'effacent tout.",
        "ability_key": "healing_word",
        "ability_name": "Mot de Guérison",
        "ability_description": "Prière restauratrice soignant un allié de 1d8 + mod. SAG PV.",
        "starting_items": [
            {
                "name": "Masse de fer consacrée",
                "item_type": "weapon",
                "description": "Lourde masse gravée de versets de l'Ancienne Couronne.",
                "equipped": True,
                "damage_dice": "1d6",
                "damage_type": "contondant",
                "attack_stat": "str",
                "value_gold": 15,
            },
            {
                "name": "Chemise de mailles",
                "item_type": "armor",
                "description": "Armure discrète portée sous sa bure grise.",
                "equipped": True,
                "armor_base_ac": 13,
                "armor_dex_cap": 2,
                "value_gold": 35,
            },
            {
                "name": "Potion de soins",
                "item_type": "consumable",
                "description": "Décoction monastique (2d4+2 PV).",
                "quantity": 2,
                "heal_dice": "2d4+2",
                "value_gold": 25,
            },
        ],
    },
}


STARTING_LOCATIONS: dict[str, dict[str, Any]] = {
    "val_rouille": {
        "key": "val_rouille",
        "region": "Marches Noyées de Fractardom",
        "location_name": "Les Aqueducs Eventrés de Val-Rouille",
        "location_description": (
            "Sous une pluie fine et obstinée, les arches brisées d'un aqueduc impérial déversent "
            "des torrents d'eau boueuse dans un marais sans nom. Non loin, les grilles rouillées "
            "d'une vieille garnison grincent dans le vent, tandis que des feux de camp suspects "
            "vacillent derrière les piliers de pierre."
        ),
        "weather": "Pluie battante et brume basse",
        "time_of_day": "Crépuscule",
        "day_number": 1,
        "danger_level": 2,
        "active_quests": [
            "Explorer la garnison rouillée de Val-Rouille pour retrouver le sceau du gouverneur disparu.",
            "Survivre aux maraudeurs qui rôdent le long des anciennes routes pavées.",
        ],
        "nearby_exits": [
            "Porte nord de la Garnison Rouillée",
            "Chaussée pavée vers le Bastion de Fer-Brisé",
            "Sentier submergé vers les Marais sans Nom",
        ],
        "notable_features": [
            "Arches brisées de l'aqueduc impérial",
            "Tour de guet effondrée aux bannières déchirées",
            "Traces récentes de bottes ferrées et de pas d'orcs dans la boue",
        ],
    },
    "fer_brise": {
        "key": "fer_brise",
        "region": "Frontière des Seigneurs de Guerre",
        "location_name": "Avant-poste du Bastion de Fer-Brisé",
        "location_description": (
            "Des remparts noircis par un ancien feu draconique dominent une vallée éventrée. "
            "Deux bandes de mercenaires se disputent le contrôle de cette forteresse impériale, "
            "tandis que des marchands de reliques tiennent un campement précaire au pied des murs."
        ),
        "weather": "Ciel de cendre et vent froid",
        "time_of_day": "Matin gris",
        "day_number": 1,
        "danger_level": 2,
        "active_quests": [
            "Négocier ou infiltrer le Bastion de Fer-Brisé pour accéder à son armurerie scellée.",
            "Découvrir quelle guilde de pillards a cartographié les cryptes sous la forteresse.",
        ],
        "nearby_exits": [
            "Campement des marchands et pillards",
            "Brèche ouest des remparts",
            "Route impériale vers les Sépulcres de Marbre",
        ],
        "notable_features": [
            "Herse impériale à demi fondue par le feu d'un dragon",
            "Bannières rivales clouées sur des piques",
            "Auberge de fortune bâtie dans une ancienne caserne",
        ],
    },
    "marbre_blanc": {
        "key": "marbre_blanc",
        "region": "Cœur Fracturé de l'Ancien Empire",
        "location_name": "Les Sépulcres de Marbre Blanc",
        "location_description": (
            "Les colonnades d'un palais impérial se dressent tels des ossements blanchis au-dessus "
            "d'une faille arcanique d'où monte une lueur bleutée. Des charognards et des pillards "
            "s'aventurent dans les galeries effondrées à la recherche de reliques d'avant le Cataclysme."
        ),
        "weather": "Brouillard sec chargé d'étincelles statiques",
        "time_of_day": "Fin d'après-midi",
        "day_number": 1,
        "danger_level": 3,
        "active_quests": [
            "Descendre dans les galeries englouties du palais pour exhumer un artefact pré-cataclysme.",
            "Percer le mystère des murmures arcaniques qui résonnent sous les dalles de marbre.",
        ],
        "nearby_exits": [
            "Grand escalier brisé vers les caves englouties",
            "Cour des statues décapitées",
            "Campement d'une guilde de pillards",
        ],
        "notable_features": [
            "Colonnes de marbre fendues par l'énergie du Cataclysme",
            "Nids de charognards perchés sur les frontons",
            "Entrée scellée d'une bibliothèque souterraine",
        ],
    },
}


BESTIARY: dict[str, dict[str, Any]] = {
    "orc_marauder": {
        "key": "orc_marauder",
        "name": "Maraudeur Orc",
        "race": "Orc",
        "char_class": "Pillard des Marches",
        "portrait_icon": "👹",
        "level": 1,
        "xp_reward": 100,
        "gold_min": 4,
        "gold_max": 12,
        "max_hp": 14,
        "str_stat": 15,
        "dex_stat": 11,
        "con_stat": 14,
        "int_stat": 8,
        "wis_stat": 10,
        "cha_stat": 8,
        "base_ac": 12,
        "proficiency_bonus": 2,
        "weapon": {
            "name": "Hache d'armes dentelée",
            "item_type": "weapon",
            "equipped": True,
            "damage_dice": "1d8",
            "damage_type": "tranchant",
            "attack_stat": "str",
            "value_gold": 10,
        },
        "loot_table": [
            {
                "name": "Potion de soins brute",
                "item_type": "consumable",
                "description": "Breuvage amer mais efficace (2d4+2 PV).",
                "heal_dice": "2d4+2",
                "value_gold": 20,
                "drop_chance": 0.35,
            }
        ],
    },
    "ruin_scavenger": {
        "key": "ruin_scavenger",
        "name": "Charognard des Ruines",
        "race": "Humain",
        "char_class": "Brigand",
        "portrait_icon": "🥷",
        "level": 1,
        "xp_reward": 75,
        "gold_min": 6,
        "gold_max": 16,
        "max_hp": 11,
        "str_stat": 11,
        "dex_stat": 14,
        "con_stat": 11,
        "int_stat": 10,
        "wis_stat": 10,
        "cha_stat": 9,
        "base_ac": 11,
        "proficiency_bonus": 2,
        "weapon": {
            "name": "Cimeterre rouillé",
            "item_type": "weapon",
            "equipped": True,
            "damage_dice": "1d6",
            "damage_type": "tranchant",
            "attack_stat": "dex",
            "value_gold": 9,
        },
        "loot_table": [
            {
                "name": "Médaille impériale ternie",
                "item_type": "relic",
                "description": "Relique recherchée par les collectionneurs des marches.",
                "value_gold": 30,
                "drop_chance": 0.4,
            }
        ],
    },
    "warlord_mercenary": {
        "key": "warlord_mercenary",
        "name": "Mercenaire de Seigneur de Guerre",
        "race": "Humain",
        "char_class": "Soldat",
        "portrait_icon": "⚔️",
        "level": 2,
        "xp_reward": 120,
        "gold_min": 10,
        "gold_max": 22,
        "max_hp": 16,
        "str_stat": 14,
        "dex_stat": 12,
        "con_stat": 13,
        "int_stat": 10,
        "wis_stat": 10,
        "cha_stat": 10,
        "base_ac": 13,
        "proficiency_bonus": 2,
        "weapon": {
            "name": "Lance de garnison",
            "item_type": "weapon",
            "equipped": True,
            "damage_dice": "1d8",
            "damage_type": "perforant",
            "attack_stat": "str",
            "value_gold": 14,
        },
        "loot_table": [
            {
                "name": "Potion de soins",
                "item_type": "consumable",
                "description": "Fiole d'élixir carmin (2d4+2 PV).",
                "heal_dice": "2d4+2",
                "value_gold": 25,
                "drop_chance": 0.4,
            }
        ],
    },
    "skeletal_legionnaire": {
        "key": "skeletal_legionnaire",
        "name": "Légionnaire Squelette",
        "race": "Mort-vivant",
        "char_class": "Garde Maudit",
        "portrait_icon": "💀",
        "level": 2,
        "xp_reward": 110,
        "gold_min": 5,
        "gold_max": 15,
        "max_hp": 13,
        "str_stat": 13,
        "dex_stat": 14,
        "con_stat": 12,
        "int_stat": 6,
        "wis_stat": 8,
        "cha_stat": 5,
        "base_ac": 12,
        "proficiency_bonus": 2,
        "weapon": {
            "name": "Glaive sépulcral",
            "item_type": "weapon",
            "equipped": True,
            "damage_dice": "1d6",
            "damage_type": "perforant",
            "attack_stat": "dex",
            "value_gold": 12,
        },
        "loot_table": [
            {
                "name": "Sceau de la Vieille Légion",
                "item_type": "relic",
                "description": "Bague de bronze portant le numéro d'une cohorte oubliée.",
                "ac_bonus": 1,
                "value_gold": 45,
                "drop_chance": 0.25,
            }
        ],
    },
    "marsh_stalker": {
        "key": "marsh_stalker",
        "name": "Traqueur des Marais",
        "race": "Créature",
        "char_class": "Prédateur",
        "portrait_icon": "🐊",
        "level": 2,
        "xp_reward": 125,
        "gold_min": 0,
        "gold_max": 5,
        "max_hp": 17,
        "str_stat": 15,
        "dex_stat": 14,
        "con_stat": 14,
        "int_stat": 4,
        "wis_stat": 12,
        "cha_stat": 5,
        "base_ac": 11,
        "proficiency_bonus": 2,
        "weapon": {
            "name": "Mâchoires venimeuses",
            "item_type": "weapon",
            "equipped": True,
            "damage_dice": "1d8",
            "damage_type": "perforant",
            "attack_stat": "str",
            "value_gold": 0,
        },
        "loot_table": [],
    },
    "orc_shaman": {
        "key": "orc_shaman",
        "name": "Chaman Orc des Cendres",
        "race": "Orc",
        "char_class": "Lanceur de Sorts",
        "portrait_icon": "🔥",
        "level": 3,
        "xp_reward": 160,
        "gold_min": 12,
        "gold_max": 28,
        "max_hp": 18,
        "str_stat": 12,
        "dex_stat": 12,
        "con_stat": 13,
        "int_stat": 12,
        "wis_stat": 15,
        "cha_stat": 11,
        "base_ac": 12,
        "proficiency_bonus": 2,
        "weapon": {
            "name": "Sceptre de braise",
            "item_type": "weapon",
            "equipped": True,
            "damage_dice": "1d8",
            "damage_type": "feu",
            "attack_stat": "wis",
            "value_gold": 25,
        },
        "loot_table": [
            {
                "name": "Talisman des Cendres",
                "item_type": "relic",
                "description": "Amulette chaude au toucher (+1 CA une fois équipée).",
                "ac_bonus": 1,
                "value_gold": 55,
                "drop_chance": 0.45,
            }
        ],
    },
    "drake_whelp": {
        "key": "drake_whelp",
        "name": "Jeune Wyverne Draconique",
        "race": "Draconique",
        "char_class": "Bête Ancienne",
        "portrait_icon": "🐉",
        "level": 3,
        "xp_reward": 220,
        "gold_min": 18,
        "gold_max": 40,
        "max_hp": 26,
        "str_stat": 16,
        "dex_stat": 13,
        "con_stat": 15,
        "int_stat": 6,
        "wis_stat": 11,
        "cha_stat": 10,
        "base_ac": 14,
        "proficiency_bonus": 2,
        "weapon": {
            "name": "Crocs embrasés",
            "item_type": "weapon",
            "equipped": True,
            "damage_dice": "1d10",
            "damage_type": "feu",
            "attack_stat": "str",
            "value_gold": 0,
        },
        "loot_table": [
            {
                "name": "Écaille de wyverne",
                "item_type": "relic",
                "description": "Écaille irisée très prisée par les forgerons de Fractardom.",
                "value_gold": 75,
                "drop_chance": 0.8,
            }
        ],
    },
    "elder_wyrmling": {
        "key": "elder_wyrmling",
        "name": "Dragonnet des Profondeurs",
        "race": "Dragon",
        "char_class": "Fléau Ancien",
        "portrait_icon": "🐲",
        "level": 4,
        "xp_reward": 350,
        "gold_min": 45,
        "gold_max": 90,
        "max_hp": 36,
        "str_stat": 17,
        "dex_stat": 12,
        "con_stat": 16,
        "int_stat": 12,
        "wis_stat": 12,
        "cha_stat": 14,
        "base_ac": 15,
        "proficiency_bonus": 3,
        "weapon": {
            "name": "Souffle et griffes draconiques",
            "item_type": "weapon",
            "equipped": True,
            "damage_dice": "1d12",
            "damage_type": "feu",
            "attack_stat": "str",
            "value_gold": 0,
        },
        "loot_table": [
            {
                "name": "Cœur de braise draconique",
                "item_type": "relic",
                "description": "Relique légendaire conférant une aura protectrice (+1 CA).",
                "ac_bonus": 1,
                "value_gold": 150,
                "drop_chance": 1.0,
            }
        ],
    },
}


def get_class_template(class_key: str) -> dict[str, Any]:
    return deepcopy(PLAYER_CLASSES.get(class_key, PLAYER_CLASSES["legionnaire"]))


def get_companion_template(comp_key: str) -> dict[str, Any]:
    return deepcopy(STARTING_COMPANIONS[comp_key])


def get_location_template(loc_key: str) -> dict[str, Any]:
    return deepcopy(STARTING_LOCATIONS.get(loc_key, STARTING_LOCATIONS["val_rouille"]))


def get_enemy_template(enemy_key: str) -> dict[str, Any]:
    return deepcopy(BESTIARY.get(enemy_key, BESTIARY["orc_marauder"]))


# ----------------------------------------------------------------------
# D&D Level Progression (Levels 2–5) keyed by base ability_key
# ----------------------------------------------------------------------
CLASS_PROGRESSION: dict[str, list[dict[str, Any]]] = {
    "power_strike": [
        {
            "level": 2,
            "key": "second_wind",
            "name": "Second Souffle",
            "kind": "active",
            "description": "Puiser dans votre endurance de légionnaire en combat pour récupérer 1d10 + niveau PV sans potion.",
        },
        {
            "level": 3,
            "key": "improved_crit",
            "name": "Surpassement Impérial",
            "kind": "passive",
            "description": "Vos attaques à l'arme infligent un coup critique sur un 19 ou un 20 naturel au d20.",
        },
        {
            "level": 4,
            "key": "veteran_might",
            "name": "Force du Vétéran",
            "kind": "passive",
            "description": "+2 Force (+1 aux jets d'attaque et de dégâts de mêlée) et +2 Initiative.",
            "stat_bonuses": {"str_stat": 2, "initiative_bonus": 2},
        },
        {
            "level": 5,
            "key": "extra_attack",
            "name": "Attaque Supplémentaire",
            "kind": "passive",
            "description": "Lorsque vous choisissez l'action Attaquer, vous portez 2 attaques d'affilée (et maîtrise +3).",
        },
    ],
    "precision_shot": [
        {
            "level": 2,
            "key": "hunters_mark",
            "name": "Marque du Traqueur",
            "kind": "active",
            "description": "Attaque ciblée (+2 au toucher, +1d6 dégâts perforants) qui ignore la posture défensive de la cible.",
        },
        {
            "level": 3,
            "key": "marsh_reflexes",
            "name": "Réflexes des Marais",
            "kind": "passive",
            "description": "+2 Initiative et coups critiques déclenchés sur 19 ou 20 naturel.",
            "stat_bonuses": {"initiative_bonus": 2},
        },
        {
            "level": 4,
            "key": "hawkeye",
            "name": "Œil de Faucon",
            "kind": "passive",
            "description": "+2 Dextérité (+1 CA, +1 Initiative, +1 attaque et dégâts à distance).",
            "stat_bonuses": {"dex_stat": 2},
        },
        {
            "level": 5,
            "key": "extra_attack",
            "name": "Volée Mortelle",
            "kind": "passive",
            "description": "Lorsque vous choisissez l'action Attaquer, vous portez 2 attaques d'affilée (et maîtrise +3).",
        },
    ],
    "fire_bolt": [
        {
            "level": 2,
            "key": "arcane_surge",
            "name": "Éclair Arcanique",
            "kind": "active",
            "description": "Décharge de la Faille (+3 au jet d'attaque de sort INT) infligeant 2d6 + mod. INT dégâts arcaniques.",
        },
        {
            "level": 3,
            "key": "arcane_aegis",
            "name": "Égide Runique",
            "kind": "passive",
            "description": "Au début de chaque combat, un bouclier runique vous confère +5 PV temporaires.",
        },
        {
            "level": 4,
            "key": "rift_mastery",
            "name": "Maîtrise de la Faille",
            "kind": "passive",
            "description": "+2 Intelligence (+1 aux jets d'attaque et de dégâts de sorts).",
            "stat_bonuses": {"int_stat": 2},
        },
        {
            "level": 5,
            "key": "cataclysm_blaze",
            "name": "Embrasement du Cataclysme",
            "kind": "passive",
            "description": "Trait de Braise passe à 2d10 + mod. INT dégâts de feu (et maîtrise +3).",
        },
    ],
    "sneak_strike": [
        {
            "level": 2,
            "key": "evasive_strike",
            "name": "Esquive Furtive",
            "kind": "active",
            "description": "Frappe rapide (1d6 + mod. DEX) tout en adoptant immédiatement la posture En Garde (+2 CA, désavantage ennemi).",
        },
        {
            "level": 3,
            "key": "vicious_blade",
            "name": "Lame Vicieuse",
            "kind": "passive",
            "description": "Estocade Sournoise ajoute +2d6 dégâts (au lieu de +1d6) et critique sur 19 ou 20 naturel.",
        },
        {
            "level": 4,
            "key": "ruin_agility",
            "name": "Agilité des Ruines",
            "kind": "passive",
            "description": "+2 Dextérité (+1 CA, +1 attaque/dégâts DEX) et +2 Initiative.",
            "stat_bonuses": {"dex_stat": 2, "initiative_bonus": 2},
        },
        {
            "level": 5,
            "key": "extra_attack",
            "name": "Déluge de Lames",
            "kind": "passive",
            "description": "Lorsque vous choisissez l'action Attaquer, vous portez 2 attaques d'affilée (et maîtrise +3).",
        },
    ],
    "lay_on_hands": [
        {
            "level": 2,
            "key": "radiant_smite",
            "name": "Châtiment de la Septième",
            "kind": "passive",
            "description": "Ajoute +1d4 dégâts radiants aux attaques de mêlée ; Imposition des Mains soigne +niveau PV bonus.",
        },
        {
            "level": 3,
            "key": "improved_crit",
            "name": "Fureur du Serment",
            "kind": "passive",
            "description": "Coups critiques sur 19 ou 20 naturel au d20.",
        },
        {
            "level": 4,
            "key": "oath_renewed",
            "name": "Serment Renouvelé",
            "kind": "passive",
            "description": "+2 Force (+1 attaque et dégâts de mêlée).",
            "stat_bonuses": {"str_stat": 2},
        },
        {
            "level": 5,
            "key": "extra_attack",
            "name": "Attaque Supplémentaire",
            "kind": "passive",
            "description": "Porte 2 attaques par tour (et maîtrise +3).",
        },
    ],
    "healing_word": [
        {
            "level": 2,
            "key": "sacred_flame",
            "name": "Flamme des Cendres",
            "kind": "passive",
            "description": "Ajoute +1d4 dégâts radiants aux attaques ; Mot de Guérison soigne +niveau PV bonus.",
        },
        {
            "level": 3,
            "key": "arcane_aegis",
            "name": "Bénédiction Protectrice",
            "kind": "passive",
            "description": "Confère +5 PV temporaires au début de chaque combat.",
        },
        {
            "level": 4,
            "key": "ancient_wisdom",
            "name": "Sagesse Ancienne",
            "kind": "passive",
            "description": "+2 Sagesse (+1 aux soins et jets de Sagesse).",
            "stat_bonuses": {"wis_stat": 2},
        },
        {
            "level": 5,
            "key": "greater_prayer",
            "name": "Prière Majeure",
            "kind": "passive",
            "description": "Mot de Guérison passe à 2d8 + niveau + mod. SAG PV (et maîtrise +3).",
        },
    ],
}


# Daily usage limits per active ability/spell (restored on Long Rest; +1 charge at Level 4+)
ABILITY_BASE_DAILY_USES: dict[str, int] = {
    "power_strike": 3,
    "second_wind": 2,
    "precision_shot": 3,
    "hunters_mark": 2,
    "fire_bolt": 4,
    "arcane_surge": 2,
    "sneak_strike": 3,
    "evasive_strike": 2,
    "lay_on_hands": 2,
    "healing_word": 3,
}


def get_ability_max_uses(ability_key: str, level: int = 1) -> int:
    """Return max daily uses for an active ability/spell (restored on Long Rest)."""
    base = ABILITY_BASE_DAILY_USES.get((ability_key or "").strip(), 2)
    level_bonus = 1 if int(level) >= 4 else 0
    return base + level_bonus


def get_character_progression(char: dict[str, Any]) -> dict[str, Any]:
    """Return unlocked abilities (with daily charge tracking) and next upcoming level feature."""
    level = int(char.get("level", 1))
    base_key = str(char.get("ability_key") or "")
    raw_uses = char.get("ability_uses")
    used_map: dict[str, int] = raw_uses if isinstance(raw_uses, dict) else {}
    abilities: list[dict[str, Any]] = []

    if base_key and char.get("ability_name"):
        abilities.append(
            {
                "level": 1,
                "key": base_key,
                "name": char["ability_name"],
                "kind": "active",
                "description": char.get("ability_description", ""),
            }
        )

    prog = CLASS_PROGRESSION.get(base_key, [])
    next_feature: dict[str, Any] | None = None
    for feat in prog:
        if feat["level"] <= level:
            abilities.append(deepcopy(feat))
        elif next_feature is None:
            next_feature = deepcopy(feat)

    for ab in abilities:
        if ab.get("kind") == "active":
            max_uses = get_ability_max_uses(ab["key"], level)
            used = max(0, int(used_map.get(ab["key"], 0)))
            ab["max_uses"] = max_uses
            ab["uses_used"] = min(max_uses, used)
            ab["uses_remaining"] = max(0, max_uses - used)
        else:
            ab["max_uses"] = None
            ab["uses_used"] = 0
            ab["uses_remaining"] = None

    if next_feature is not None and next_feature.get("kind") == "active":
        next_feature["max_uses"] = get_ability_max_uses(next_feature["key"], max(level, int(next_feature["level"])))

    return {
        "abilities": abilities,
        "next_feature": next_feature,
        "feature_keys": [a["key"] for a in abilities],
    }
