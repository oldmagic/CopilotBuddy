#!/usr/bin/env python3
"""Builds "Quest Index.xml" and the "Missing Quests_*.xml" profiles used by the QuestScheduler behavior.

usage: build_quest_index.py <azerothcore db_world sql dir> <"Questbot leveling" dir> [report.csv]

SQL source: https://github.com/azerothcore/azerothcore-wotlk/tree/master/data/sql/base/db_world
"""
import collections
import csv
import math
import os
import re
import sqlite3
import sys
import xml.etree.ElementTree as ET

WORLD = (0, 1, 530, 571)
ALLIANCE, HORDE = 1101, 690
FACTIONS = (("A", "Alliance", ALLIANCE), ("H", "Horde", HORDE))
REGION_NAMES = {"0": "Eastern Kingdoms", "1": "Kalimdor", "1T": "Teldrassil", "1R": "Teldrassil", "530": "Outland", "530A": "Azuremyst",
                "530Q": "Quel'Thalas", "530S": "Isle of Quel'Danas", "571": "Northrend"}
SEASONAL_SORTS = {-22, -364, -366, -369, -370, -374, -375, -376, -284, -1001, -1002, -1003, -1005}
KIND_BY_INFO = {41: "pvp", 62: "raid", 81: "dungeon", 85: "dungeon", 88: "raid", 89: "raid"}
TOKEN = re.compile(r"'((?:[^'\\]|\\.|'')*)'|([^,()'\s]+)|(\()|(\))")
CONDITION_ID = re.compile(r"(?:HasQuest|IsQuestCompleted|IsObjectiveComplete)\s*\(\s*(?:\d+\s*,\s*)?(\d+)")
ESCAPE = re.compile(r"\\(.)")
TABLES = ("quest_template quest_template_addon creature_queststarter creature_questender gameobject_queststarter "
          "gameobject_questender creature gameobject game_event_creature_quest game_event_gameobject_quest "
          "game_event_creature game_event_gameobject areatrigger_involvedrelation disables gameobject_template "
          "creature_template item_template creature_loot_template gameobject_loot_template reference_loot_template "
          "npc_vendor areatrigger quest_poi quest_poi_points").split()
# Quests the database offers too early: {quest: quest that comes first}
PREVIOUS = {3903: 18}
# Quests whose item is made by using something: {quest: ({part: count}, item to use)}
RECIPES = {5051: ({12722: 1}, 12722), 6022: ({15447: 7}, 15454), 11144: ({33050: 4}, 33050),
           11986: ({35737: 8}, 35739), 12026: ({35737: 8}, 35739)}
# Quests that hand out a closed container with the items: {quest: (container, items inside)}
CONTAINERS = {3845: (11107, (11104, 11105, 11106)), 9467: (24336, (23682,))}
# Quests whose enemy appears when an object is used: {quest: (object, item the enemy drops)}
SUMMONS = {9467: (181672, 23688)}
# Quests that only need an item used on something: {quest: (kind, target, item to get, count, distance)}
ITEM_ON = {2944: ("n", 7977, 9330, 1, 15), 11465: ("n", 24746, 34112, 5, 20), 11468: ("n", 24747, 34120, 10, 20),
           12279: ("o", 189290, 37501, 6, 4), 12532: ("n", 28161, 38483, 12, 8)}
# Invisible Rift Spawns: {quest: (point next to them, chest of coffers, cantation)}
RIFT_SPAWNS = {1920: (0, -9098.44, 832.942, 97.73), 1960: (0, 1406.46, 355.153, -65.926)}
# Trial of the Sea Lion: {quest: ((object, shore, pendant half), (object, shore, pendant half))}
SEA_LION = {272: ((177792, (1, 7456.5, -261.5, -1.1), 15883), (177844, (0, -10185.8, 2046.6, 0.7), 15882)),
            30: ((177794, (1, 1045.8, -3097.7, 83.3), 15883), (177790, (0, 907.1, 1840.7, 5.8), 15882))}
DRUID_FLIGHT = {272: (11800, (7795.36, -2400.29, 489.52)), 30: (11798, (7785.46, -2403.46, 489.626))}
SHIPWRECKS = ((-2563.15, -4305, -18.8), (-2503.76, -4335.51, -10.1), (-2597.8, -4356.95, -15.2), (-2705.81, -4468.4, -9.3),
              (-2761.82, -4496.42, -21.1), (-2738.74, -4420.66, -11.2), (-2738.53, -4376.88, -20))
LOOT_ALL = "for i = GetNumLootItems(), 1, -1 do LootSlot(i) end"
# Steps repeated until the quest has what it needs: {quest: [(kind, main values, options)]}
#   get    collect items that something in the world drops
#   use    use the items at a place; the enemy that appears is fought and looted
#   fight  use an item on an enemy, "dead" on its corpse, "aura" while the player has that aura
#   click  use objects or creatures, with a gossip option or something to buy
#   hunt   kill the enemies and open the objects until the item is there
#   kill   kill the enemies until the quest is complete
#   wait   stand still while an event runs, "retry" abandons the quest when it is over and nothing came of it
#   special  let the SpecialQuest behavior do it, "elite" when it needs a strong character, "minutes" when it takes long
#   trade  collect samples on one continent and exchange them on the other, (sample, amount to carry, map, container)
STEPS = {
    2242: [("special", None, {})],
    2478: [("special", None, {"elite": 1})],
    4293: [("trade", (12230, 15, 1, 15103), {})],
    5386: [("special", None, {})],
    10111: [("special", None, {"elite": 1})],
    10629: [("special", None, {})],
    10712: [("special", None, {})],
    11329: [("special", None, {})],
    11723: [("use", (34981,), {"at": (571, 3514.68, 4532.1, -12.99), "mob": 25629, "wait": 60})],
    11956: [("click", ("o", 188141), {"mob": 26225, "wait": 15})],
    12050: [("special", None, {})],
    12137: [("special", None, {})],
    12467: [("click", ("n", 27843), {"gossip": "1", "mob": 26287, "wait": 120, "loot": 190127})],
    12527: [("special", None, {})],
    12569: [("use", (38564,), {"at": (571, 5403.35, 4893.72, -198.03), "mob": 28317, "wait": 60})],
    12644: [("special", None, {})],
    12648: [("special", None, {})],
    12649: [("special", None, {})],
    12661: [("special", None, {"minutes": 60})],
    12669: [("special", None, {"minutes": 45})],
    12676: [("special", None, {"elite": 1, "minutes": 90})],
    12677: [("special", None, {"elite": 1, "minutes": 45})],
    12713: [("special", None, {"elite": 1, "minutes": 30})],
    375: [("get", (2876, 5), {}), ("buy", 2320, {})],
    384: [("get", (2886, 6), {}), ("buy", 2894, {})],
    1471: [("use", (6284,), {"at": ("o", 37097), "mob": 5676, "wait": 30})],
    1504: [("use", (7464,), {"at": ("o", 105576), "mob": 5676, "wait": 30})],
    1513: [("use", (6626,), {"at": ("o", 105576), "mob": 5677, "wait": 30})],
    1689: [("use", (6928,), {"at": ("o", 92015), "mob": 5676, "wait": 30})],
    1739: [("use", (6913,), {"at": ("o", 92015), "mob": 5677, "wait": 30})],
    4971: [("click", ("o", 175795), {"item": 12627, "range": 20, "mob": 10717, "wait": 30})],
    5211: [("special", None, {"minutes": 45})],
    5621: [("special", None, {})],
    5624: [("special", None, {})],
    5625: [("special", None, {})],
    5648: [("special", None, {})],
    5650: [("special", None, {})],
    6124: [("apply", (15826, 12298), {"range": 5, "minutes": 40})],
    6129: [("apply", (15826, 12296), {"range": 5, "minutes": 40})],
    7640: [("use", (18752,), {"at": (0, 2975, -2780, 112), "mob": 14564, "wait": 45})],
    9067: [("buy", 22775, {}), ("buy", 22776, {}), ("buy", 22777, {})],
    9563: [("buy", 23848, {})],
    9586: [("special", None, {})],
    9619: [("use", (23732,), {"at": ("o", 181670), "mob": 5676, "wait": 30})],
    9629: [("apply", (23995, 17326), {"range": 20})],
    9923: [("get", (25490, 1), {}), ("click", ("o", 182349), {"key": 25490, "wait": 5})],
    9924: [("get", (25509, 1), {}), ("click", ("o", 182350), {"key": 25509, "wait": 5})],
    9948: [("get", (25604, 1), {}), ("click", ("o",) + tuple(range(182484, 182505)), {"key": 25604, "limit": 12})],
    9955: [("get", (25648, 1), {}), ("click", ("o", 182521), {"key": 25648, "wait": 5})],
    10256: [("get", (28786, 1), {}), ("use", (28786,), {"at": ("o", 183507), "wait": 30})],
    10274: [("use", (29101,), {"at": ("o", 184108), "mob": 18544, "wait": 60})],
    10323: [("get", (29411, 1), {}), ("click", ("o", 184312), {"gossip": "1", "wait": 150})],
    10365: [("get", (29411, 1), {}), ("click", ("o", 184312), {"gossip": "1", "wait": 150})],
    10422: [("get", (29742, 1), {}), ("click", ("o", 184588), {"key": 29742, "wait": 5})],
    10446: [("get", (29912, 1), {}), ("click", ("o", 184725), {"key": 29912, "wait": 10})],
    10506: [("apply", (30251, 20058), {"pause": 4000, "skip": 120})],
    10512: [("apply", (30353, 19995), {"range": 28, "pause": 15000, "skip": 60, "minutes": 25})],
    10544: [("use", (30479,), {"at": ("mark", 0, i), "mob": 21446, "wait": 15, "obj": 1}) for i in range(8)] +
           [("use", (30479,), {"at": ("mark", 1, i), "mob": 21452, "wait": 15, "obj": 2}) for i in range(4)],
    10545: [("apply", (30353, 19995), {"range": 28, "pause": 15000, "skip": 60, "minutes": 25})],
    10584: [("click", ("o", 184906), {"then": (30656, 21729), "reach": 9, "mob": 21729, "wait": 15})],
    10585: [("get", (30672, 1), {}), ("use", (30672,), {"at": ("o", 184907), "mob": 21735, "wait": 60})],
    10607: [("special", None, {"minutes": 30})],
    10657: [("get", (30849, 5), {}), ("fight", (30818, 20749), {})],
    10672: [("control", (21462,), {"enter": "object", "unit": (185008, 21909), "spells": 37851, "range": 27, "skip": 300, "minutes": 25})],
    10714: [("apply", (31128, 22384), {"range": 23, "pause": 20000, "minutes": 25})],
    10720: [("control", (), {"enter": "spot", "item": 31141, "from": ("o", 185207), "unit": 22189, "near": ("n", 22356, 22367, 22368),
                             "spells": (42347, 38629), "range": 5, "each": 1})],
    10723: [("get", (31754, 3), {}), ("click", ("o", 185234), {"key": 31752, "wait": 45}),
            ("use", (31754,), {"at": ("o", 185295), "times": 3, "wait": 3})],
    10724: [("get", (31755, 1), {}), ("use", (31144,), {"at": ("o", 185307), "wait": 25})],
    10742: [("use", (31146,), {"at": ("o", 185309), "mob": 20555, "wait": 240})],
    10747: [("apply", (31129, 21387), {"range": 13, "skip": 20})],
    10802: [("get", (31754, 3), {}), ("click", ("o", 185234), {"key": 31827, "wait": 45}),
            ("use", (31754,), {"at": ("o", 185295), "times": 3, "wait": 3})],
    10806: [("use", (31808,), {"at": ("o", 185309), "mob": 20555, "wait": 240})],
    10821: [("get", (31536, 5), {})] + [("click", ("o", e), {"key": 31536}) for e in (185197, 185198, 185196, 185195)] +
           [("click", ("o", 185193), {"key": 31536, "mob": 19963, "wait": 90})],
    10857: [("control", (), {"enter": "item", "item": 31678, "reach": 18, "unit": 16943, "near": ("n", 22348, 22350, 22351),
                             "from": ("n", 16943), "spells": 38920, "range": 12, "each": 1, "minutes": 25})],
    11126: [("click", ("n", 23602), {"gossip": "1", "wait": 6})],
    11133: [("click", ("n", 4979), {"gossip": "1", "wait": 3})],
    11145: [("get", (33061, 1), {}), ("click", ("o", 186287), {"key": 33061, "wait": 3})],
    11146: [("apply", (33069, 4351, 4352), {"hp": 20, "range": 13, "pause": 2000, "skip": 30, "minutes": 30})],
    11147: [("use", (33070,), {"at": ("n", 23727), "wait": 10})],
    11152: [("use", (33082,), {"at": ("o", 186324), "wait": 25})],
    11162: [("use", (33095,), {"at": ("o", 186336), "mob": 23789, "wait": 90})],
    11170: [("bomb", (24120,), {"unit": 23816, "item": 33349, "near": ("n", 23816), "gossip": 99, "range": 75, "pause": 500, "minutes": 30})],
    11180: [("kill", (23554, 23555), {})],
    11183: [("use", (33113,), {"at": ("o", 186424), "mob": 23864, "wait": 60})],
    11209: [("use", (33166,), {"at": (1, -4255, -3915, -2), "mob": 23928, "wait": 60, "dive": "giver"})],
    11227: [("get", (33238, 5), {}), ("use", (33221,), {"at": ("o", 186613), "wait": 3}), ("use", (33238,), {"times": 5, "wait": 5})],
    11232: [("use", (33335,), {"at": ("n", 23957), "wait": 4, "obj": 1}), ("use", (33335,), {"at": ("n", 23972), "wait": 4, "obj": 2})],
    11249: [("use", (33339,), {"at": ("o", 186586), "mob": 23671, "wait": 60})],
    11255: [("get", (33308, 1), {}), ("click", ("o",) + tuple(range(186568, 186576)), {"key": 33308})],
    11282: [("apply", (33563, 24161), {"near": ("mark", 0), "range": 4, "dead": 1, "obj": 1}),
            ("apply", (33563, 24016), {"near": ("mark", 1), "range": 4, "dead": 1, "obj": 2}),
            ("apply", (33563, 24162), {"near": ("mark", 2), "range": 4, "dead": 1, "obj": 3})],
    11283: [("kill", (23653, 23655, 23657), {})],
    11285: [("use", (33472,), {"at": ("n", e), "wait": 4, "obj": i}) for i, e in enumerate((24182, 24183, 24185, 24184), 1)],
    11307: [("apply", (33621, 23564, 24198, 24199), {"range": 13, "pause": 3000, "skip": 300, "minutes": 25})],
    11309: [("get", (33611, 6), {}), ("buy", 33612, {})],
    11310: [("control", (23564, 24198, 24199), {"enter": "spot", "item": 33613, "from": ("n", 23564), "unit": 23575, "spells": 42166,
                                                "range": 5, "pause": 2000, "minutes": 30})],
    11332: [("bomb", (24290,), {"unit": 23859, "item": 33634, "near": ("n", 23859), "gossip": 99, "range": 100, "pause": 700, "ground": 1,
                                "minutes": 30})],
    11410: [("use", (34013,), {"at": ("o", 186770), "mob": 24500, "wait": 45})],
    11429: [("use", (34051,), {"at": ("mark", 0, 0), "wait": 75})],
    11489: [("control", (), {"enter": "object", "unit": (186958, 24806, 24821, 24823, 24825), "gossip": 99, "from": ("o", 186958),
                             "near": ("n", 24820), "spells": (44550, 44610), "range": 4, "pause": 6000, "minutes": 10})],
    11587: [("get", (34688, 1), {}), ("click", ("o", 187561), {"key": 34688, "wait": 5})],
    11652: [("control", (25332, 25333, 25352, 25463, 25469, 25619, 25622, 27874, 28144),
             {"enter": "npc", "unit": 25334, "spells": (50672, 50677), "range": 55, "min": 11, "ground": 1, "pause": 1500, "skip": 10,
              "obj": 1, "minutes": 40}),
            ("control", (27106, 27107, 27108, 27110), {"enter": "npc", "unit": 25334, "spells": 47962, "range": 4, "obj": 2, "minutes": 25})],
    11676: [("get", (34908, 1), {}), ("click", ("o",) + tuple(range(187854, 187875)), {"key": 34908, "limit": 12})],
    11690: [("control", (), {"enter": "item", "item": 34954, "unit": 25596, "near": ("n", 25596), "home": "giver", "spells": 45877,
                             "range": 12, "minutes": 45})],
    11959: [("get", (35688, 1), {}), ("use", (35688,), {"at": ("n", 26196), "wait": 4})],
    11982: [("get", (35734, 5), {}), ("apply", (35734, 26264), {"range": 80, "min": 32, "ground": 1, "pause": 4500, "minutes": 25})],
    11989: [("get", (38083, 1), {}), ("use", (38083,), {"at": ("n", 26423), "wait": 4}), ("click", ("n", 26423), {"gossip": "1", "wait": 5})],
    11990: [("get", (37085, 3), {}), ("get", (35795, 1), {}), ("buy", 18256, {})],
    12029: [("apply", (35908, 26570), {"range": 60, "min": 31, "ground": 1, "pause": 2500, "minutes": 30})],
    12083: [("get", (36779, 1), {}), ("use", (36779,), {"at": ("o", 188474, 2893, 1816), "wait": 8})],
    12084: [("get", (36779, 1), {}), ("use", (36779,), {"at": ("o", 188474, 2893, 1816), "wait": 8})],
    12111: [("apply", (36818, 26615), {"range": 15, "obj": 1}), ("apply", (36818, 26482), {"range": 15, "obj": 2})],
    12180: [step for i, e in enumerate((27113, 27114, 27115), 1) for step in
            (("get", (37013, 1), {"obj": i}), ("use", (37013,), {"at": ("n", e), "wait": 7, "obj": i}))],
    12214: [("control", (), {"enter": "item", "item": 37202, "unit": 27213, "guard": 27206, "near": ("n", 27213), "home": "giver",
                             "spells": 48297, "range": 12, "minutes": 45})],
    12247: [("click", ("n", 27274), {"gossip": "1", "obj": 1, "wait": 3}), ("click", ("n", 27275), {"gossip": "1", "obj": 2, "wait": 3})],
    12267: [("use", (37539,), {"at": ("n", 27355), "wait": 5, "obj": 1}), ("kill", (27355,), {})],
    12308: [("control", (27408,), {"enter": "npc", "unit": 27409, "near": ("mark", 0), "spells": (48677, 48768), "range": 1000,
                                   "pause": 5200, "skip": 6, "minutes": 20})],
    12326: [("control", (27607,), {"enter": "npc", "unit": 27587, "spells": 49109, "range": 9, "skip": 20, "pause": 12000, "obj": 1, "minutes": 40}),
            ("control", (), {"enter": "npc", "unit": 27587, "home": ("mark", 1, 0), "near": ("n", 27587), "spells": 49081, "range": 14,
                             "obj": 2, "minutes": 20})],
    12462: [("kill", (27805,), {"obj": 1}), ("kill", (27826,), {"obj": 2}),
            ("kill", (27800, 27824, 27823, 27799, 27835, 27836, 27797), {"obj": 3})],
    12481: [("apply", (33581, 24238), {"range": 35, "pause": 8000, "skip": 20})],
    12484: [("get", (38149, 1), {}), ("use", (38149,), {"at": ("o", 190224), "wait": 6})],
    12512: [step for i, e in enumerate((28133, 28141, 28143), 1) for step in
            (("click", ("n", e), {"item": 38330, "range": 4, "obj": i, "wait": 6}),
             ("use", (), {"at": ("mark", -1, 0), "wait": 5, "obj": i}))],
    12589: [("apply", (38573, 28053), {"near": ("n", 28054), "range": 14, "skip": 2})],
    12632: [("apply", (38676, 28404), {"dead": 1, "minutes": 25})],
    12652: [("apply", (38701, 28565), {"range": 12, "pause": 9000})],
    12659: [("apply", (38731, 28600, 28465), {"dead": 1, "minutes": 30})],
    12662: [("click", ("o", 190695), {"pause": 14, "then": (39041, 28639), "reach": 14, "mob": 28636, "wait": 90})],
    12668: [("kill", (28747, 28748), {})],
    12674: [("apply", (39158, e), {"range": 30, "pause": 4000, "skip": 45, "obj": i}) for i, e in enumerate((28752, 28754, 28756), 1)],
    12685: [("use", (39187,), {"at": ("o", 190739), "mob": 28795, "wait": 60})],
    12707: [("control", (28861,), {"enter": "item", "board": 1, "item": 39268, "reach": 14, "unit": 28851, "from": ("n", 28851),
                                   "spells": (52603, 52601), "range": 6, "pause": 1200, "skip": 8, "minutes": 25})],
    12810: [("apply", (40551, 29392), {"dead": 1, "range": 9, "minutes": 30})],
    12814: [("get", (40970, 1), {}), ("special", None, {})],
    12823: [("use", (41431,), {"at": ("mark", 0, 0), "wait": 10, "obj": 1}), ("wait", 45, {"at": ("mark", 1, 0), "mob": 29626})],
    12855: [("control", (29696,), {"enter": "spot", "item": 41430, "near": ("mark", 0), "from": ("mark", 0, 0), "unit": 29677, "spells": 54997,
                                   "range": 1000, "pause": 4000, "skip": 10, "obj": 1}), ("kill", (29695,), {})],
    12865: [("get", (41340, 8), {}), ("apply", (41340, 29854), {"range": 38, "pause": 1500})],
    12893: [("apply", (41366, e), {"hp": 2, "range": 9, "pause": 6000, "obj": i, "minutes": 10})
            for i, e in enumerate((29769, 29770, 29840), 1)],
    12910: [("control", (29696,), {"enter": "npc", "near": ("n", 29857), "unit": (29857, 29903, 29677), "spells": 54997, "range": 1000,
                                   "pause": 4000, "skip": 10, "obj": 1}), ("kill", (29695,), {})],
    12919: [("control", mobs, {"enter": "npc", "gossip": 3, "unit": (29647, 29884), "near": ("n",) + near, "spells": (55426, 55429, 55421),
                               "range": 9, "pause": 1100, "skip": 15, "obj": i, "minutes": 30})
            for i, mobs, near in ((2, (29872,), (29872,)), (4, (29821,), (29821,)), (3, (29895,), (28243,)),
                                  (1, (29887, 29889, 29890, 29891, 29892, 29893, 29894, 29897, 29934, 29935), (29889, 29890, 29891, 29892, 29893, 29897)))],
    12939: [("apply", (41372, 30037), {"range": 22, "pause": 2500, "minutes": 25})],
    12967: [("kill", (30120,), {})],
    12998: [("click", ("o", 192181), {"wait": 45})],
    13037: [("click", ("n", 30395), {"gossip": "1", "wait": 90})],
    13038: [("apply", (42781, 30446), {"range": 12, "pause": 4000})],
    13042: [("kill", (30409,), {})],
    13059: [("use", (42928,), {"at": ("o", 192560), "mob": 30475, "wait": 150})],
    13121: [("click", ("o", 192861), {"gossip": "1", "wait": 75})],
    13133: [("special", None, {"minutes": 25})],
    13143: [("apply", (43315, 30894), {"hp": 35, "range": 15, "pause": 3500, "skip": 30, "one": 1}),
            ("use", (), {"at": ("n", 31049), "wait": 6})],
    13145: [("control", (), {"enter": "object", "unit": (193424, 30895), "near": ("n", 31065, 31068, 31064, 31066), "from": ("o", 193424),
                             "range": 8, "each": 1, "minutes": 25})],
    13147: [("control", (30922, 31320), {"enter": "object", "unit": (193424, 30895), "from": ("o", 193424), "spells": 58283, "range": 22,
                                         "min": 9, "skip": 45, "minutes": 25})],
    13169: [("control", (30952,), {"enter": "object", "unit": (193058, 31110), "from": ("o", 193058), "spells": 58562, "range": 30,
                                   "pause": 4500, "skip": 45, "minutes": 25})],
    13220: [("get", (43568, 1), {}), ("get", (43567, 1), {}), ("use", (43564,), {"at": ("o", 193090), "wait": 35})],
    13236: [("control", (31254, 32414), {"enter": "npc", "unit": (32404, 31268), "gossip": 1, "near": ("n", 32404), "from": ("n", 32404), "ground": 1,
                                          "spells": (58912, 58916, 58913, 58916, 58917), "range": 5, "pause": 1500, "minutes": 60})],
    13361: [("control", (32588, 31395), {"enter": "object", "unit": (194023, 32326), "near": ("mark", 0), "from": ("o", 194023),
                                          "spells": (60642, 60644, 60617, 60672), "range": 5, "pause": 1100})],
    13395: [("control", (31254, 32414), {"enter": "npc", "unit": (32404, 31268), "gossip": 1, "near": ("n", 32404), "from": ("n", 32404), "ground": 1,
                                          "spells": (58912, 58916, 58913, 58916, 58917), "range": 5, "pause": 1500, "minutes": 60})],
    13400: [("control", (32588, 31395), {"enter": "object", "unit": (194023, 32326), "near": ("mark", 0), "from": ("o", 194023),
                                          "spells": (60642, 60644, 60617, 60672), "range": 5, "pause": 1100})],
    13364: [("get", (44784, 1), {}), ("use", (44784,), {"at": ("n", 32239), "wait": 2}), ("click", ("n", 32239), {"gossip": "1", "wait": 240})],
    13403: [("get", (44784, 1), {}), ("use", (44784,), {"at": ("n", 32239), "wait": 2}), ("click", ("n", 32239), {"gossip": "1", "wait": 240})],
    13549: [("special", None, {"minutes": 25})],
    8536: [("get", (20406, 1), {}), ("get", (20407, 1), {}), ("get", (20408, 1), {}), ("special", None, {"minutes": 40})],
    8606: [("open", 21042, {}), ("use", (21041,), {"at": ("o", 180659), "mob": 15554, "wait": 120})],
    10566: [("open", 30650, {})] + [step for i in range(1, 5) for step in
            (("get", (30655, 1), {"obj": i}), ("apply", (30650 + i, 21254), {"range": 14, "pause": 4000, "skip": 20, "obj": i, "minutes": 10}))],
    10838: [("use", (31606,), {"at": (530, -266, 3162, -69), "mob": 22259, "wait": 285}),
            ("click", ("n", 22258), {"near": ("at", (530, -266, 3162, -69)), "gossip": "1", "wait": 5})],
    11421: [("control", (), {"enter": "item", "item": 34032, "unit": (27992, 27993), "from": ("n", 27992), "near": ("n", e), "spells": 43986,
                             "range": 1000, "ground": 1, "pause": 10500, "obj": i, "minutes": 10})
            for i, e in ((2, 24538), (3, 24646), (4, 24647))] +
           [("control", (24533,), {"enter": "item", "item": 34032, "unit": (27992, 27993), "from": ("n", 27992), "near": ("n", 27992),
                                   "spells": 43997, "range": 1000, "pause": 2200, "obj": 1, "minutes": 20})],
    11494: [("control", (24824,), {"enter": "object", "unit": (186958, 24825), "gossip": 99, "from": ("o", 186958), "spells": 44610,
                                   "range": 4, "pause": 6000, "skip": 50, "minutes": 45})],
    11984: [("special", None, {"minutes": 25})],
    12457: [("control", (27712, 27370), {"enter": "npc", "unit": 27714, "near": ("n", 27714), "spells": (49550, 49190), "range": 100,
                                         "pause": 700, "minutes": 25})],
    12887: [],
    12892: [],
    13091: [("control", (29880, 30243, 30250, 30632, 30725), {"enter": "object", "unit": (192774, 30645), "from": ("o", 192774),
                                                              "spells": (57665, 57668), "range": 30, "pause": 1500, "minutes": 40})],
    13144: [("special", None, {"minutes": 40})],
    13232: [("click", ("n", 31304), {"gossip": "1", "wait": 3})],
    13373: [("kill", (32770,), {"obj": 1}), ("kill", (32771,), {"obj": 2}),
            ("control", (32769,), {"enter": "npc", "unit": (31839, 31856, 31840, 31838), "near": ("n", 31839), "spells": (59196, 59622, 59622, 59622),
                                   "range": 1000, "pause": 900, "obj": 3})],
    12896: [("click", ("o", 191778), {"mob": 29851, "wait": 60})],
    12897: [("click", ("o", 191779), {"mob": 29851, "wait": 60})],
    611: [("use", (4027,), {"at": ("o", 2576), "mob": 2624, "dive": (0, -12130, 954, 4.9)})],
    746: [("get", (4702, 5), {}), ("use", (4702,), {"at": "forge", "times": 5, "wait": 4})],
    778: [("wait", 90, {"mob": 2919, "retry": 1})],
    881: [("use", (10327,), {"at": ("o", 164651), "mob": 3475})],
    882: [("get", (10338, 1), {}), ("use", (10338,), {"at": ("o", 164644), "mob": 3257})],
    1126: [("click", ("o", 178553), {"mob": 13301, "wait": 15})],
    1136: [("get", (5810, 1), {}), ("use", (5810,), {"at": (0, 234, -239, 147.6), "mob": 4504})],
    1195: [("get", (5867, 1), {}), ("use", (5867,), {"at": ("o", 177278), "wait": 5})],
    1435: [("fight", (6436, 4663, 4664, 4665, 4666, 4667), {"hp": 40})],
    1713: [("wait", 120, {"mob": 6239, "retry": 1})],
    1719: [("use", (), {"at": (1, -1679.3, -4328.96, 2.59), "wait": 5}),
           ("use", (), {"at": (1, -1725, -4342, 6.2), "mob": 6238, "wait": 60})],
    1955: [("wait", 90, {"mob": 6549, "retry": 1})],
    1957: [("wait", 120, {"mob": 6550, "retry": 1})],
    2987: [("click", ("o", 144050), {"item": 9466, "loot": 144064, "range": 4})],
    3062: [("get", (9530, 1), {}), ("use", (9530,), {"at": ("o", 144569), "mob": 8075})],
    3883: [("use", (11132,), {"at": (1, -7954, -1317, -312.5), "wait": 5})],
    4022: [("click", ("n", 9459), {"gossip": "1,1", "mob": 9461, "wait": 10}),
           ("click", ("n", 9459), {"gossip": "2,1", "mob": 9461, "wait": 10})],
    4291: [("visit", (1726, 1727, 1728, 1729, 1730, 1731, 1732, 1733, 1734, 1735, 1736, 1737, 1738, 1739, 1740), {"mob": 9683})],
    4292: [("open", 11568, {}), ("use", (11569, 11570), {"at": ("o", 169217), "mob": 9684})],
    4296: [("click", ("o", 169294), {"gossip": "1"})],
    4512: [("open", 11912, {}), ("fight", (11914, 7086), {"dead": 1, "goal": 11947}),
           ("fight", (11948, 7092), {"dead": 1, "goal": 11949})],
    4642: [("fight", (12288, 6557), {"mob": 9621, "wait": 5})],
    4726: [("fight", (12284, 7047, 7048, 7049), {"hp": 90, "loot": 175264})],
    4763: [("use", (12346,), {"at": (1, 6363, 369, 22.2), "wait": 5, "unless": 12347}), ("get", (12342, 1), {}),
           ("get", (12343, 1), {}), ("get", (12341, 1), {}),
           ("use", (12347,), {"at": ("o", 1930, 6869, -519), "mob": 10373, "loot": 177624})],
    5088: [("use", (12785,), {"at": ("o", 175944), "mob": 10882})],
    5381: [("click", ("o", 176581), {"item": 14523, "mob": 11876, "wait": 5}), ("click", ("o", 176581), {"mob": 11876, "wait": 5})],
    5781: [("click", ("o", 177675), {"mob": 11886, "wait": 30})],
    6027: [("click", ("o", 177673), {"item": 15766, "mob": 12369, "wait": 5}), ("click", ("o", 177673), {"mob": 12369, "wait": 10})],
    7003: [("fight", (18904, 5357, 5358, 5359, 5360, 5361), {})],
    7840: [("click", ("o", 179910), {"mob": 14748, "wait": 10})],
    9174: [("use", (22675,), {"at": ("o", 181157), "mob": 16292, "dive": "giver"})],
    9361: [("get", (23270, 8), {}), ("use", (23268,), {"times": 8, "with": 23270, "wait": 4})],
    9383: [("fight", (23417, 16975), {"hp": 30, "loot": 181574})],
    9457: [("use", (23680,), {"at": ("o", 181636), "mob": 17207})],
    9508: [("use", (23751,), {"at": ("o", 181699), "mob": 17359})],
    9670: [("kill", (17680,), {})],
    9678: [("click", ("o", 181956), {"mob": 17716, "wait": 10})],
    9853: [("get", (24502, 7), {}), ("use", (24502,), {"at": ("o", 182182), "mob": 18182})],
    10173: [("use", (29207,), {"at": ("o", 184143), "mob": 19493})],
    10226: [("fight", (28547, 18865, 18881), {"loot": 183933})],
    10278: [("use", (29027,), {"at": (530, -1459, 3078, -19.4), "mob": 20145})],
    10518: [("get", (30416, 1), {}), ("use", (30416,), {"at": ("o", 184704), "mob": 20116})],
    10526: [("click", ("o", 184729), {"mob": 21319, "wait": 10})],
    10538: [("get", (30425, 12), {}), ("click", ("o", 184722), {"item": 30425, "times": 12, "range": 6})],
    10565: [("get", (30561, 1), {}), ("use", (30561,), {"at": ("o", 184829), "wait": 8})],
    10567: [("get", (30704, 6), {}), ("use", (30704,), {"at": (530, 3176, 5349, 146.1), "mob": 21767})],
    10583: [("click", ("n", 21727), {"gossip": "1"})],
    10601: [("click", ("n", 21725), {"gossip": "1"})],
    10609: [("click", ("o", 184867), {"wait": 2, "then": (30742, 20021, 21817, 21820, 21821), "range": 5})],
    10675: [("hunt", (30890, 20609, 20601, 20614, 21057), {"objects": (185033,)})],
    10782: [("wear", 31360, {"at": ("n", 17008), "wait": 15})],
    10867: [("hunt", (30890, 20609, 20601, 20614, 21057), {"objects": (185033,)})],
    10896: [("kill", (22095, 22307, 22419), {})],
    10915: [("click", ("o", 184999), {"mob": 22452, "wait": 10})],
    10924: [("fight", (31815, 18884), {})],
    10930: [("click", ("n", 22105), {"item": 31825, "mob": 22038, "wait": 20})],
    11159: [("click", ("o", 186332), {"item": 33091, "mob": 23786, "wait": 5})],
    11161: [("fight", (33088, 4328, 4329, 4331), {"dead": 1})],
    11244: [("click", ("o", 186565), {"near": ("n", 24077), "wait": 1})],
    11279: [("click", ("n", 23777), {"item": 33418, "mob": 24160, "wait": 3})],
    11296: [("kill", (24210,), {})],
    11300: [("hunt", (33545, 24213, 24215, 24214, 23931), {"objects": (186640,), "near": ("n", 24151)})],
    11301: [("fight", (33554, 23967), {"dead": 1})],
    11306: [("use", (34023, 33614, 33616), {"at": ("o", 186656), "wait": 4, "any": 1}),
            ("use", (33615, 33616), {"at": ("o", 186657), "wait": 4, "any": 1})],
    11464: [("click", ("n", 24539), {"gossip": "1", "wait": 5, "mob": 24539}), ("click", ("n", 24539), {"gossip": "1", "wait": 3})],
    11470: [("click", ("o", 186946), {"item": 34124, "range": 20, "wait": 8})],
    11476: [("click", ("n", 26503), {"goal": 35803}), ("click", ("n", 24539), {"gossip": "1", "buy": 35813}),
            ("click", ("n", 24539), {"gossip": "2", "buy": 35813})],
    11483: [("get", (34133, 1), {}), ("get", (34134, 1), {}), ("click", ("n", 24040), {"text": "ingot", "goal": 34135})],
    11571: [("fight", (34598, 25226), {"dead": 1})],
    11795: [("click", ("n", 25841), {"gossip": "1"}), ("click", ("n", 25841), {"gossip": "2"})],
    11879: [("hunt", (35234, 25881, 25802), {"objects": (188066,)})],
    11894: [("get", (35288, 5), {}), ("use", (35288,), {"at": ("n", 32544, 4034, 4502), "times": 5, "wait": 4})],
    11961: [("click", ("n", 26219), {"gossip": "1", "dive": "giver"})],
    11999: [("click", ("n", 26477), {})],
    12000: [("click", ("n", 26477), {})],
    12007: [("click", ("o", 188458), {"gossip": "1"})],
    12017: [("use", (35838,), {"at": ("o", 188370), "mob": 26510, "dive": "giver"})],
    12069: [("use", (36760,), {"at": ("n", 26777), "wait": 30}), ("hunt", (36759, 26608), {"objects": (188462,)})],
    12075: [("click", ("n", 26809), {})],
    12076: [("fight", (36775, 26358), {"aura": 47447})],
    12078: [("click", ("n", 26359), {"item": 36771, "range": 10, "loot": 190510, "wait": 3})],
    12125: [("fight", (36827, 26411), {"hp": 50})],
    12126: [("fight", (36835, 26926), {"hp": 50})],
    12127: [("fight", (36847, 26283), {"hp": 50})],
    12227: [("click", ("o", 188666), {"gossip": "1", "wait": 10})],
    12510: [("get", (38323, 3), {"unless": 38324}), ("use", (38323,), {"wait": 5, "unless": 38324}),
            ("use", (38324,), {"at": ("n", 16570, 4982, -2914), "mob": 28118})],
    12575: [("click", ("o", 190578), {"goal": 38601, "wait": 5}), ("wait", 45, {"mob": 28105, "at": ("o", 190578)})],
    12605: [("click", ("n", 28389), {})],
    12606: [("kill", (28413,), {})],
    12629: [("get", (38686, 5), {}), ("click", ("n", 29856), {"goal": 38687})],
    12634: [("click", ("o", 190622), {"wait": 2, "loot": (190624, 190625, 190623)})],
    12643: [("get", (38686, 5), {}), ("click", ("n", 29856), {"goal": 38687})],
    12872: [("use", (44704,), {"at": ("n", 29806, 7992, -828), "mob": 29775})],
    12928: [("use", (44704,), {"at": ("n", 29806, 7992, -828), "mob": 29775})],
    13138: [("click", ("o", 193004), {"item": 43289, "range": 8, "wait": 8})],
}
GOSSIP_TEXT = ("local o = {GetGossipOptions()} for i = 1, #o, 2 do if strfind(strlower(o[i]), '%s') then "
               "SelectGossipOption((i + 1) / 2) end end")
# Quests that end at someone who only appears during the quest
APPEARING = {12872: ("n", 29579, (571, 7989, -821, 968.3)), 12928: ("n", 29579, (571, 7989, -821, 968.3)),
             12855: ("n", 29579, (571, 7314, -1612, 944.6)), 12910: ("n", 29579, (571, 7314, -1612, 944.6)),
             12896: ("n", 29799, (571, 7681, 1523, 850)), 12897: ("n", 29795, (571, 7585, 1483, 850)),
             12887: ("n", 29804, (571, 8395.01, 2675.19, 657.913)), 12892: ("n", 29804, (571, 8395.01, 2675.19, 657.913)),
             13232: ("n", 30344, (571, 7681, 1523, 850))}
GUNSHIP = (12896, 12897, 13232)
# Quests that SpecialQuest takes aboard a gunship and does from the air: {quest: giver}
FLOWN = {12887: ("n", 29799, (571, 7681, 1523, 850)), 12892: ("n", 29795, (571, 7585, 1483, 850))}
# Quests that end inside Voltarus, the bot has to leave it before it can turn them in
VOLTARUS = (12661, 12669, 12676, 12677, 12713)
# Quests that SpecialQuest takes and turns in while it does another one: {quest: that other quest}
WITHIN = {12663: 12661, 12664: 12661, 12673: 12669, 12686: 12677, 12690: 12676, 12710: 12676}
# Quests whose giver only players on the quest line see: {quest: giver}
PHASED_GIVERS = {12137: 26924, 12668: 28030, 12674: 28030, 12823: 29432, 12893: 29804, 12896: 29804, 12897: 29804, 12967: 30099}
# Quests that end at their phased giver too
PHASED_ENDERS = (12668, 12674, 12823, 12893, 12967)
# Quests turned in to someone called with an item: {quest: item}
CALLED = {12855: 40971, 12910: 40971}
# Givers both factions use although most of their quests are for one of them
NEUTRAL = {("n", 21782), ("n", 26260)}
# Vendors standing in an instance entrance or another place full of elites
UNREACHABLE_VENDORS = {2682, 2683}
# Quests that need a player at the controls, taking them only ends in abandoning them
BY_HAND = {7631}
DATADB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "datadb")


def number(v):
    if v == "NULL":
        return None
    for t in (int, float):
        try:
            return t(v)
        except ValueError:
            pass
    return v


def load(directory, table):
    text = open(os.path.join(directory, table + ".sql"), encoding="utf8", errors="replace").read()
    head = text[text.index("CREATE TABLE"):]
    cols = re.findall(r"^\s+`(\w+)`", head[:head.index("ENGINE=")], re.M)
    out = []
    for part in re.split(r"INSERT INTO `\w+`[^;]*? VALUES", text)[1:]:
        row = None
        for m in TOKEN.finditer(part):
            if m.group(3):
                row = []
            elif m.group(4):
                if row is not None and len(row) == len(cols):
                    out.append(dict(zip(cols, row)))
                row = None
            elif row is not None:
                if m.group(2) is not None:
                    row.append(number(m.group(2)))
                else:
                    row.append(ESCAPE.sub(lambda k: {"n": "\n", "r": ""}.get(k.group(1), k.group(1)),
                                          m.group(1)).replace("''", "'"))
    return out


def region(m, x, y):
    if m == 1 and y > 300 and x > 8300:
        return "1T" if x > 9000 else "1R"
    if m != 530:
        return str(m)
    if y < -10000:
        return "530A"
    if y < -4500 and x > 11000:
        return "530S"
    if y < -4500 and x > 5500:
        return "530Q"
    return "530"


def dist(a, b):
    return math.hypot(a[1] - b[1], a[2] - b[2]) if a[0] == b[0] else 1e9


def fmt(v):
    return "%g" % round(v, 3)


class Builder:
    def __init__(self, sql, pack):
        self.pack = pack
        self.t = {n: load(sql, n) for n in TABLES}
        self.quests = {r["ID"]: r for r in self.t["quest_template"]}
        for r in self.t["quest_template_addon"]:
            if r["ID"] in self.quests:
                self.quests[r["ID"]].update(r)
        self.npc = {r["entry"]: r for r in self.t["creature_template"]}
        self.go = {r["entry"]: r for r in self.t["gameobject_template"]}
        self.item = {r["entry"]: r for r in self.t["item_template"]}
        self.spawn = {"n": self.spawns("creature"), "o": self.spawns("gameobject")}
        self.phased = {k: collections.defaultdict(list) for k in "no"}
        for k, n in (("n", "creature"), ("o", "gameobject")):
            for r in self.t[n]:
                if r["map"] in WORLD:
                    self.phased[k][r["id"]].append((r["map"], r["position_x"], r["position_y"], r["position_z"]))
        self.instanced = {k: {r["id"] for r in self.t[n] if r["map"] not in WORLD}
                          for k, n in (("n", "creature"), ("o", "gameobject"))}
        self.starters, self.enders = collections.defaultdict(list), collections.defaultdict(list)
        for n, k in (("creature", "n"), ("gameobject", "o")):
            for r in self.t[n + "_queststarter"]:
                self.starters[r["quest"]].append((k, r["id"]))
            for r in self.t[n + "_questender"]:
                self.enders[r["quest"]].append((k, r["id"]))
        for r in self.item.values():
            if r["startquest"]:
                self.starters[r["startquest"]].append(("i", r["entry"]))
        self.event_quests = {r["quest"] for n in ("creature", "gameobject")
                             for r in self.t["game_event_%s_quest" % n]}
        self.disabled = {r["entry"] for r in self.t["disables"] if r["sourceType"] == 1}
        self.credit = collections.defaultdict(list)
        for r in self.npc.values():
            for c in ("KillCredit1", "KillCredit2"):
                if r[c]:
                    self.credit[r[c]].append(r["entry"])
        self.triggers = {r["entry"]: r for r in self.t["areatrigger"]}
        self.quest_triggers = collections.defaultdict(list)
        for r in self.t["areatrigger_involvedrelation"]:
            if r["id"] in self.triggers:
                self.quest_triggers[r["quest"]].append(self.triggers[r["id"]])
        self.markers = collections.defaultdict(set)
        for r in self.t["quest_poi"]:
            if r["MapID"] in WORLD:
                self.markers[r["QuestID"]].add(r["ObjectiveIndex"])
        points = collections.defaultdict(list)
        for r in self.t["quest_poi_points"]:
            points[r["QuestID"], r["Idx1"]].append((r["X"], r["Y"]))
        self.marker_points = collections.defaultdict(list)
        for r in self.t["quest_poi"]:
            if r["MapID"] in WORLD:
                self.marker_points[r["QuestID"], r["ObjectiveIndex"]] += [
                    (r["MapID"], x, y, 0) for x, y in points[r["QuestID"], r["id"]]]
        self.load_loot()
        self.load_bot_loot()
        self.npc_side()

    def spawns(self, table):
        events = {r["guid"] for r in self.t["game_event_" + table] if r["eventEntry"] > 0}
        out = collections.defaultdict(list)
        for r in self.t[table]:
            if r["map"] in WORLD and r["guid"] not in events and (r["phaseMask"] or 0) & 1:
                out[r["id"]].append((r["map"], r["position_x"], r["position_y"], r["position_z"]))
        return out

    def load_loot(self):
        refs = collections.defaultdict(list)
        for r in self.t["reference_loot_template"]:
            if not r["Reference"]:
                refs[r["Entry"]].append((r["Item"], r["Chance"], r["QuestRequired"]))
        owner_npc = collections.defaultdict(list)
        for r in self.npc.values():
            if r["lootid"]:
                owner_npc[r["lootid"]].append(r["entry"])
        owner_go = collections.defaultdict(list)
        for r in self.go.values():
            if r["type"] == 3 and r["Data1"]:
                owner_go[r["Data1"]].append(r["entry"])
        self.sources = collections.defaultdict(dict)
        for table, owner, kind in (("creature_loot_template", owner_npc, "n"),
                                   ("gameobject_loot_template", owner_go, "o")):
            for r in self.t[table]:
                rows = refs.get(r["Reference"], ()) if r["Reference"] else [(r["Item"], r["Chance"], r["QuestRequired"])]
                for item, chance, quest in rows:
                    pct = (chance or 5) * ((r["Chance"] or 100) / 100.0 if r["Reference"] else 1)
                    for o in owner.get(r["Entry"], ()):
                        old = self.sources[item].get((kind, o), (0, 0))
                        self.sources[item][(kind, o)] = (max(pct, old[0]), quest or old[1])
        self.vendors = collections.defaultdict(list)
        self.stock = {(r["item"], r["entry"]): r["maxcount"] or 0 for r in self.t["npc_vendor"]}
        for r in self.t["npc_vendor"]:
            if not r["ExtendedCost"]:
                self.vendors[r["item"]].append(r["entry"])

    def load_bot_loot(self):
        def rows(name, sql):
            db = sqlite3.connect("file:%s?mode=ro" % os.path.join(DATADB, name), uri=True)
            try:
                return db.execute(sql).fetchall()
            finally:
                db.close()
        self.bot_spawns = set(rows("CreatureSpawns.db", "SELECT DISTINCT entry, map_id FROM spawns"))
        self.bot_loot = set(rows("item_loot.db", "SELECT item_id, creature_entry FROM creature_loot"))

    def items_without_source(self, q, start):
        r, out = self.quests[q], []
        for i in range(1, 7):
            item, count = r["RequiredItemId%d" % i], r["RequiredItemCount%d" % i]
            if not item or not count or item == r["StartItem"] or 3 + i in self.markers[q]:
                continue
            sources = self.collect_sources(item, max(r["QuestLevel"], r["MinLevel"]), start)
            if any(k == "n" and (item, e) in self.bot_loot and (e, start[0]) in self.bot_spawns for k, e in sources):
                continue
            out.append("%d:%d:%s" % (item, count, self.name("i", item)))
        return ";".join(out)

    def npc_side(self):
        votes = collections.defaultdict(lambda: [0, 0])
        for rel in (self.starters, self.enders):
            for q, owners in rel.items():
                races = (self.quests.get(q) or {}).get("AllowableRaces") or 0
                a, h = bool(races & ALLIANCE), bool(races & HORDE)
                if a != h:
                    for o in owners:
                        votes[o][0 if a else 1] += 1
        self.side = {k: ("A" if a > h else "H") for k, (a, h) in votes.items() if a != h and k not in NEUTRAL}
        templates = collections.defaultdict(lambda: [0, 0])
        for (k, i), side in self.side.items():
            if k == "n" and i in self.npc:
                templates[self.npc[i]["faction"]]["AH".index(side)] += 1
        for i, r in self.npc.items():
            a, h = templates.get(r["faction"], (0, 0))
            if ("n", i) not in self.side and max(a, h) >= 3 and max(a, h) >= 9 * min(a, h):
                self.side[("n", i)] = "A" if a > h else "H"

    def pick_owner(self, owners, faction, near=None):
        best = None
        for k, i in owners:
            if self.side.get((k, i), faction) != faction:
                continue
            for p in self.spawn[k].get(i, ()) if k != "i" else ():
                score = (0 if (k, i) in self.side else 1, dist(near, p) if near else 0)
                if best is None or score < best[0]:
                    best = (score, k, i, p)
        return best[1:] if best else None

    def name(self, k, i):
        return ({"n": self.npc, "o": self.go, "i": self.item}[k].get(i) or {}).get("name") or str(i)

    def hotspots(self, kind, entries, anchor):
        points = [p for e in entries for p in self.spawn[kind].get(e, ())]
        if not points:
            return []
        maps = collections.Counter(region(*p[:3]) for p in points)
        here = region(*anchor[:3])
        want = here if here in maps else maps.most_common(1)[0][0]
        points = sorted((p for p in points if region(*p[:3]) == want), key=lambda p: dist(anchor, p))
        near = [p for p in points if dist(anchor, p) <= dist(anchor, points[0]) + 700]
        out = []
        for p in near:
            if all(dist(p, o) > 45 for o in out):
                out.append(p)
        return out[:14]

    def collect_sources(self, item, level, anchor):
        found = {}
        for (kind, entry), (chance, quest) in self.sources.get(item, {}).items():
            if not self.spawn[kind].get(entry):
                continue
            if kind == "n" and (not quest and chance < 5 or self.unattackable(entry)):
                continue
            if kind == "n" and level > 0 and self.npc[entry]["minlevel"] > level + 6:
                continue
            found[(kind, entry)] = (chance, quest)
        if any(q for _, q in found.values()):
            found = {k: v for k, v in found.items() if v[1]}
        ranked = sorted(found, key=lambda k: min(dist(anchor, p) for p in self.spawn[k[0]][k[1]]))
        return ranked[:10]

    def collect_things(self, condition, item, sources, anchor, count=1):
        kind = sources[0][0]
        entries = [e for k, e in sources if k == kind]
        points = self.hotspots(kind, entries, anchor)
        start = points[0]
        attrs = {"File": "CollectThings", "CollectItemId": str(item), "CollectItemCount": str(count),
                 "HuntingGroundRadius": "120"}
        for n, e in enumerate(entries[:8]):
            attrs[("MobId" if kind == "n" else "ObjectId") + (str(n + 1) if n else "")] = str(e)
        attrs.update(X=fmt(start[1]), Y=fmt(start[2]), Z=fmt(start[3]))
        guard = ET.Element("If", Condition=condition)
        collect = ET.SubElement(guard, "CustomBehavior", attrs)
        for p in points:
            ET.SubElement(collect, "Hotspot", X=fmt(p[1]), Y=fmt(p[2]), Z=fmt(p[3]))
        return guard, start

    def combined_parts(self, q, start):
        """Parts that are used to make the one item the quest wants, with their sources, or None."""
        r = self.quests[q]
        wanted = [r["RequiredItemId%d" % i] for i in range(1, 7) if r["RequiredItemId%d" % i]]
        parts = [r["ItemDrop%d" % i] for i in range(1, 5) if r["ItemDrop%d" % i]]
        if len(wanted) != 1 or len(set(parts)) < 2 or r["StartItem"] or not self.items_without_source(q, start):
            return None
        spells = {(self.item.get(p) or {}).get("spellid_1") or 0 for p in parts}
        if len(spells) != 1 or min(spells) <= 0:
            return None
        level = max(r["QuestLevel"], r["MinLevel"])
        found = [(p, self.collect_sources(p, level, start)) for p in parts]
        return (wanted[0], found) if all(s for _, s in found) else None

    def combine_steps(self, q, start):
        whole, parts = self.combined_parts(q, start)
        need = "HasQuest(%d) && !HasItem(%d)" % (q, whole)
        nodes, regions = [], set()
        for part, sources in parts:
            guard, point = self.collect_things("%s && !HasItem(%d)" % (need, part), part, sources, start)
            nodes.append(guard)
            regions.add(region(*point[:3]))
        if len(regions) > 1:
            raise Skip("objectives spread over several continents")
        loop = ET.Element("While", Condition=" && ".join([need] + ["HasItem(%d)" % p for p, _ in parts]))
        ET.SubElement(loop, "CustomBehavior", File="Misc\\RunLua", Lua="UseItemByName(%d)" % parts[0][0], WaitTime="4000")
        nodes.append(loop)
        return [], nodes, regions.pop(), False

    @staticmethod
    def lua(parent, code, wait):
        ET.SubElement(parent, "CustomBehavior", File="Misc\\RunLua", Lua=code, WaitTime=str(wait))

    def recipe_steps(self, q, start):
        r, (parts, use) = self.quests[q], RECIPES[q]
        whole = next(r["RequiredItemId%d" % i] for i in range(1, 7) if r["RequiredItemId%d" % i])
        need = "HasQuest(%d) && !HasItem(%d)" % (q, whole)
        loop, where = ET.Element("While", Condition=need), None
        for part, count in parts.items():
            sources = self.collect_sources(part, max(r["QuestLevel"], r["MinLevel"]), start)
            if not sources:
                raise Skip("item has no open-world source (crafted, scripted or container)")
            guard, where = self.collect_things("%s && GetItemCount(%d) < %d" % (need, part, count),
                                               part, sources, start, count)
            loop.append(guard)
        ready = " && ".join([need] + ["GetItemCount(%d) >= %d" % x for x in parts.items()])
        self.lua(ET.SubElement(loop, "If", Condition=ready), "UseItemByName(%d)" % use, 4000)
        return [loop], region(*where[:3])

    def container_steps(self, q, start):
        container, items = CONTAINERS[q]
        nodes, where = [], start
        for item in items:
            loop = ET.Element("While", Condition="HasQuest(%d) && !HasItem(%d) && HasItem(%d)" % (q, item, container))
            self.lua(loop, "UseItemByName(%d)" % container, 2000)
            self.lua(loop, "for i = GetNumLootItems(), 1, -1 do LootSlot(i) end", 2000)
            nodes.append(loop)
        if q in SUMMONS:
            entry, drop = SUMMONS[q]
            where = min(self.spawn["o"][entry], key=lambda p: dist(start, p))
            loop = ET.Element("While", Condition="HasQuest(%d) && !HasItem(%d)" % (q, drop))
            ET.SubElement(loop, "CustomBehavior", File="InteractWith", MobId=str(entry), ObjectType="GameObject",
                          Range="4", WaitTime="5000", X=fmt(where[1]), Y=fmt(where[2]), Z=fmt(where[3]))
            ET.SubElement(loop, "CustomBehavior", File="WaitTimer", WaitTime="15000")
            nodes.append(loop)
        return nodes, region(*where[:3])

    def filled_at(self, q):
        """(item, tool, spell focus, point, range) of a quest whose tool only works at one place, or None."""
        r = self.quests[q]
        tool = r["StartItem"]
        info = self.item.get(tool) or {}
        if not tool or (info.get("spellid_1") or 0) <= 0 or info.get("InventoryType"):
            return None
        wanted = [(i, r["RequiredItemId%d" % i]) for i in range(1, 7) if r["RequiredItemId%d" % i] not in (0, None, tool)]
        extra = [r["ItemDrop%d" % i] for i in range(1, 5) if r["ItemDrop%d" % i] not in (0, None, tool)]
        if len(wanted) != 1 or extra or any(r["RequiredNpcOrGo%d" % i] for i in range(1, 5)):
            return None
        slot, item = wanted[0]
        spots = self.marker_points.get((q, 3 + slot), [])
        if self.sources.get(item) or self.vendors.get(item) or len(spots) != 1:
            return None
        near = sorted((dist(spots[0], p), e, p) for e, r in self.go.items() if r["type"] == 8 and (r["Data0"] or 0) != 4
                      for p in self.spawn["o"].get(e, ()) if p[0] == spots[0][0] and dist(spots[0], p) < 50)
        if not near:
            return None
        exact = any(dist(spots[0], p) < 1 for k in "no" for ps in self.spawn[k].values() for p in ps if p[0] == spots[0][0])
        if exact and near[0][0] > 30:
            return None
        point = near[0][2]
        radius = min(self.go[e]["Data1"] or 5 for _, e, p in near if dist(point, p) < 5)
        return item, tool, near[0][1], point, min(10, max(2.5, 0.4 * radius))

    def fill_steps(self, q, start):
        item, tool, focus, p, reach = self.filled_at(q)
        need = "HasQuest(%d) && !HasItem(%d)" % (q, item)
        loop = ET.Element("While", Condition=need)
        ET.SubElement(loop, "CustomBehavior", File="UseItemOn", QuestId=str(q), ItemId=str(tool), MobId=str(focus),
                      ObjectType="GameObject", NumOfTimes="1", Range=fmt(reach), CollectionDistance="100",
                      WaitTime="5000", X=fmt(p[1]), Y=fmt(p[2]), Z=fmt(p[3]))
        again = ET.SubElement(loop, "If", Condition=need)
        ET.SubElement(again, "CustomBehavior", File="ForcedDismount")
        self.lua(again, "UseItemByName(%d)" % tool, 3000)
        ET.SubElement(again, "CustomBehavior", File="WaitTimer", WaitTime="5000")
        return [loop], region(*p[:3])

    def bought(self, q, start, faction):
        """The vendors of a quest that only wants goods a vendor has enough of, or None."""
        r, out = self.quests[q], []
        if any(r["RequiredNpcOrGo%d" % i] for i in range(1, 5)) or not self.items_without_source(q, start):
            return None
        for i in range(1, 7):
            item, count = r["RequiredItemId%d" % i], r["RequiredItemCount%d" % i]
            if not item:
                continue
            found = [(dist(start, p), v, p) for v in self.vendors.get(item, ()) if v not in UNREACHABLE_VENDORS
                     and self.side.get(("n", v), faction) == faction
                     and (not self.stock[item, v] or self.stock[item, v] >= count)
                     for p in self.spawn["n"].get(v, ()) if region(*p[:3]) == region(*start[:3])]
            if not found:
                return None
            out.append((item, count) + min(found)[1:])
        return out or None

    def buy_steps(self, q, start, faction):
        over, nodes = [], []
        for item, count, v, p in self.bought(q, start, faction):
            o = ET.Element("Objective", Type="CollectItem", ItemId=str(item), CollectCount=str(count))
            ET.SubElement(ET.SubElement(o, "CollectFrom"), "Vendor", Name=self.name("n", v), Id=str(v))
            ET.SubElement(ET.SubElement(o, "Hotspots"), "Hotspot", X=fmt(p[1]), Y=fmt(p[2]), Z=fmt(p[3]))
            over.append(o)
            nodes.append(ET.Element("Objective", QuestName=self.quests[q]["LogTitle"], QuestId=str(q),
                                    Type="CollectItem", ItemId=str(item), CollectCount=str(count)))
        return over, nodes, region(*p[:3])

    @staticmethod
    def step(parent, name, **attrs):
        return ET.SubElement(parent, "CustomBehavior", {"File": name, **{k: str(v) for k, v in attrs.items()}})

    def swim(self, parent, a, b, end=0):
        """Swims in a straight line along the surface, in legs the client can click to."""
        legs = max(1, math.ceil(math.hypot(b[0] - a[0], b[1] - a[1]) / 80))
        for i in range(1, legs + 1):
            self.step(parent, "MyCTM", X=fmt(a[0] + (b[0] - a[0]) * i / legs), Y=fmt(a[1] + (b[1] - a[1]) * i / legs),
                      Z=fmt(end if i == legs else 0))

    def item_on_steps(self, q, start):
        kind, target, item, count, reach = ITEM_ON[q]
        need = "HasQuest(%d) && GetItemCount(%d) < %d" % (q, item, count)
        loop = ET.Element("While", Condition=need)
        points = self.hotspots(kind, [target], start)
        for p in points[:8]:
            attrs = {"MobState": "Alive"} if kind == "n" else {}
            self.step(ET.SubElement(loop, "If", Condition=need), "UseItemOn", QuestId=q, ItemId=self.quests[q]["StartItem"],
                      MobId=target, ObjectType="Npc" if kind == "n" else "GameObject", NumOfTimes=2 if count > 1 else 1,
                      Range=reach, CollectionDistance=60, WaitTime=5000, X=fmt(p[1]), Y=fmt(p[2]), Z=fmt(p[3]), **attrs)
        return [loop], region(*points[0][:3])

    def rift_steps(self, q, start):
        p = RIFT_SPAWNS[q]
        nodes = []
        for item in (7308, 7247):
            guard, _ = self.collect_things("HasQuest(%d) && !HasItem(%d)" % (q, item), item,
                                           self.collect_sources(item, self.quests[q]["QuestLevel"], start), start)
            nodes.append(guard)
        need = "HasQuest(%d) && GetItemCount(7292) < 3" % q
        loop = ET.Element("While", Condition=need + " && HasItem(7308) && HasItem(7247)")
        where = {"X": fmt(p[1]), "Y": fmt(p[2]), "Z": fmt(p[3])}
        ET.SubElement(loop, "RunTo", where)
        self.lua(loop, "UseItemByName(7308)", 1000)
        self.step(loop, "WaitTimer", WaitTime=20000)
        self.lua(loop, "UseItemByName(7247)", 1000)
        self.step(loop, "WaitTimer", WaitTime=5000)
        self.step(loop, "InteractWith", MobId=103574, ObjectType="GameObject", Range=4, CollectionDistance=40, NumOfTimes=1,
                  WaitForNpcs="False", Loot="True", WaitTime=2000, **where)
        self.lua(loop, LOOT_ALL, 1000)
        nodes.append(loop)
        return nodes, region(*p[:3])

    def snip(self, name, side):
        root = ET.parse(os.path.join(self.pack, "GoTo", name)).getroot()
        return [e for e in root.find("QuestOrder").findall("If") if "Me.MapId" in e.get("Condition")]

    def sea_lion_steps(self, q, faction):
        boxes, nodes = SEA_LION[q], []
        base = "HasQuest(%d) && !HasItem(15885)" % q
        (first, _, agility), (_, _, endurance) = boxes
        flight = ET.Element("If", Condition=base + " && Me.ZoneId == 493 && (!HasItem(%d) || !HasItem(%d))" % (agility, endurance))
        master, p = DRUID_FLIGHT[q]
        self.step(flight, "InteractWith", MobId=master, GossipOptions=1, NumOfTimes=1, WaitTime=3000,
                  X=fmt(p[0]), Y=fmt(p[1]), Z=fmt(p[2]))
        self.step(flight, "WaitTimer", WaitTime=5000)
        nodes.append(flight)
        if faction == "A":
            boat = ET.Element("If", Condition=base + " && Me.MapId == 1 && Me.Location.Y > 300 && Me.Location.X > 8300 "
                                                     "&& Me.Location.X <= 9000")
            travel = ET.parse(os.path.join(self.pack, "Quest Travel.xml")).getroot()
            boat.extend(next(e for e in travel.findall("Route") if e.get("Name") == "RuttheranToKalimdor"))
            nodes.append(boat)
        for entry, shore, half in boxes:
            box = min(self.spawn["o"][entry], key=lambda p: dist(shore, p))
            block = ET.Element("If", Condition="%s && !HasItem(%d)" % (base, half))
            if shore[0] == 0:
                away = ET.SubElement(block, "If", Condition="Me.MapId != 0")
                if faction == "A":
                    ET.SubElement(away, "RunTo", X="6422.6", Y="826.2", Z="6.2")
                    self.step(away, "UseTransport", TransportId=176310, DestName="The Bravery", WaitAtX=6422.6, WaitAtY=826.2,
                              WaitAtZ=6.2, TransportStartX=6406, TransportStartY=822.9, TransportStartZ=0,
                              TransportEndX=-8650.7, TransportEndY=1346.1, TransportEndZ=0,
                              GetOffX=-8642.001, GetOffY=1330.353, GetOffZ=5.233)
                    self.step(away, "WaitTimer", WaitTime=2000)
                else:
                    away.extend(self.snip("To Eastern Kingdoms.xml", faction))
            else:
                back = ET.SubElement(block, "If", Condition="Me.MapId != 1")
                back.extend(self.snip("To Kalimdor.xml", faction))
            ET.SubElement(block, "RunTo", X=fmt(shore[1]), Y=fmt(shore[2]), Z=fmt(shore[3]))
            self.step(block, "ForcedDismount")
            deep = box[3] < 0
            if deep:
                self.swim(block, shore[1:3], box[1:3])
            loop = ET.SubElement(block, "While", Condition="%s && !HasItem(%d)" % (base, half))
            if deep:
                self.step(loop, "MyCTM", X=fmt(box[1]), Y=fmt(box[2]), Z=fmt(box[3] + 5))
            self.step(loop, "InteractWith", MobId=entry, ObjectType="GameObject", Nav="CTM", Range=4, CollectionDistance=60,
                      NumOfTimes=1, Loot="True", WaitTime=4000, X=fmt(box[1]), Y=fmt(box[2]), Z=fmt(box[3]))
            self.lua(loop, LOOT_ALL, 1000)
            if deep:
                self.step(loop, "MyCTM", X=fmt(box[1]), Y=fmt(box[2]), Z=0)
                self.swim(block, box[1:3], shore[1:3], shore[3])
            else:
                self.step(loop, "WaitTimer", WaitTime=1000)
            nodes.append(block)
        both = "%s && HasItem(%d) && HasItem(%d)" % (base, agility, endurance)
        home = ET.Element("If", Condition=both + " && Me.ZoneId != 493")
        for _ in range(2):
            cast = ET.SubElement(home, "If", Condition="Me.ZoneId != 493")
            self.step(cast, "ForcedDismount")
            self.lua(cast, "local n = GetSpellInfo(18960) if n then CastSpellByName(n) end", 3000)
            self.step(cast, "WaitTimer", WaitTime=20000)
        walk = ET.SubElement(home, "If", Condition="Me.MapId != 1")
        walk.extend(self.snip("To Kalimdor.xml", faction))
        nodes.append(home)
        shrine = min(self.spawn["o"][15885], key=lambda p: p[1])
        loop = ET.Element("While", Condition=both)
        self.step(loop, "UseItemOn", QuestId=q, ItemId=agility, MobId=15885, ObjectType="GameObject", NumOfTimes=1, Range=10,
                  CollectionDistance=100, WaitTime=5000, X=fmt(shrine[1]), Y=fmt(shrine[2]), Z=fmt(shrine[3]))
        again = ET.SubElement(loop, "If", Condition=both)
        self.step(again, "ForcedDismount")
        self.lua(again, "UseItemByName(%d)" % agility, 3000)
        self.step(again, "WaitTimer", WaitTime=5000)
        nodes.append(loop)
        return nodes, None

    def salvage_steps(self, q, start):
        opened = ET.Element("While", Condition="HasQuest(%d) && !HasItem(33044) && HasItem(33045)" % q)
        self.lua(opened, "UseItemByName(33045)", 2000)
        self.lua(opened, LOOT_ALL, 2000)
        need = "HasQuest(%d) && HasItem(33044) && GetItemCount(33041) < 6" % q
        loop = ET.Element("While", Condition=need)
        ET.SubElement(loop, "RunTo", X=fmt(start[1]), Y=fmt(start[2]), Z=fmt(start[3]))
        self.step(loop, "ForcedDismount")
        here = start[1:3]
        for x, y, z in SHIPWRECKS:
            wreck = ET.SubElement(loop, "If", Condition=need)
            self.swim(wreck, here, (x, y))
            self.step(wreck, "MyCTM", X=fmt(x), Y=fmt(y), Z=fmt(z + 2))
            self.lua(wreck, "UseItemByName(33044)", 1000)
            self.step(wreck, "WaitTimer", WaitTime=5000)
            self.step(wreck, "MyCTM", X=fmt(x), Y=fmt(y), Z=0)
            here = (x, y)
        self.swim(loop, here, start[1:3])
        return [opened, loop], region(*start[:3])

    def needs(self, q):
        """Condition that is true while the quest still misses something."""
        r = self.quests[q]
        if any(r["RequiredNpcOrGo%d" % i] for i in range(1, 5)):
            return "HasQuest(%d) && !IsQuestCompleted(%d)" % (q, q)
        items = ["GetItemCount(%d) < %d" % (r["RequiredItemId%d" % i], r["RequiredItemCount%d" % i])
                 for i in range(1, 7) if r["RequiredItemId%d" % i] not in (0, None, r["StartItem"])]
        return "HasQuest(%d) && " % q + (items[0] if len(items) == 1 else "(%s)" % " || ".join(items))

    def places(self, kind, entries, start, limit=8):
        """Where the creatures or objects stand, also those only seen by players on the quest."""
        if any(self.spawn[kind].get(e) for e in entries):
            return self.hotspots(kind, [e for e in entries if self.spawn[kind].get(e)], start)[:limit]
        return sorted((p for e in entries for p in self.phased[kind].get(e, ())), key=lambda p: dist(start, p))[:limit]

    def marks(self, q, *objectives):
        """The map markers of a quest, at the height of what stands closest to them."""
        out = []
        for i in objectives:
            for m, x, y, _ in self.marker_points[q, i]:
                near = min((math.hypot(p[1] - x, p[2] - y), p[3]) for ps in list(self.phased["n"].values()) + list(self.phased["o"].values())
                           for p in ps if p[0] == m and abs(p[1] - x) < 60 and abs(p[2] - y) < 60)
                out.append((m, x, y, near[1]))
        return out

    def place(self, at, start):
        if at == "forge":
            return min((p for e, r in self.go.items() if r["type"] == 8 and r["Data0"] == 3
                        for p in self.spawn["o"].get(e, ())), key=lambda p: dist(start, p))
        if at == "giver":
            return start
        if at[0] == "mark":
            return self.marks(at[3], at[1])[at[2]]
        if at[0] not in ("n", "o"):
            return at
        near = (start[0],) + tuple(at[2:]) if len(at) > 2 else start
        return min(self.phased[at[0]][at[1]], key=lambda p: dist(near, p))

    def step_list(self, q, start, faction):
        """Builds the entry of STEPS for a quest."""
        need, r = self.needs(q), self.quests[q]
        amount = {r["RequiredItemId%d" % i]: r["RequiredItemCount%d" % i] for i in range(1, 7)}
        loop, seen, elite = ET.Element("While", Condition=need), [], False

        def numbered(name, ids):
            return {name + (str(n + 1) if n else ""): e for n, e in enumerate(ids)}

        def spot(p):
            return {"X": fmt(p[1]), "Y": fmt(p[2]), "Z": fmt(p[3])}

        def after(parent, o, default):
            mobs = o.get("mob") or ()
            for _ in range(max(1, o.get("wait", default) // 15)):
                self.step(parent, "WaitTimer", WaitTime=min(15, o.get("wait", default)) * 1000)
                if mobs:
                    self.step(parent, "InteractWith", MobId=mobs, MobState="Alive", Range=5, CollectionDistance=60, NumOfTimes=1,
                              WaitForNpcs="False", WaitTime=1000)
            loot = o.get("loot") or ()
            for e in loot if isinstance(loot, tuple) else (loot,):
                self.step(parent, "InteractWith", MobId=e, ObjectType="GameObject", Range=4, CollectionDistance=40, NumOfTimes=1,
                          WaitForNpcs="False", Loot="True", WaitTime=2000)
                self.lua(parent, LOOT_ALL, 1000)

        def dive(parent, o, p):
            shore = start if o["dive"] == "giver" else o["dive"]
            ET.SubElement(parent, "RunTo", spot(shore))
            self.step(parent, "ForcedDismount")
            if shore[3] < 10:
                self.swim(parent, shore[1:3], p[1:3])
            self.step(parent, "MyCTM", X=fmt(p[1]), Y=fmt(p[2]), Z=fmt(p[3] + 2))
            return shore

        for kind, main, o in STEPS[q]:
            goal = need
            if "goal" in o:
                goal = "HasQuest(%d) && GetItemCount(%d) < %d" % (q, o["goal"], amount[o["goal"]])
            if "obj" in o:
                goal = "HasQuest(%d) && !IsObjectiveComplete(%d, %d)" % (q, o["obj"], q)
            if "unless" in o:
                goal += " && !HasItem(%d)" % o["unless"]
            if "key" in o:
                goal += " && HasItem(%d)" % o["key"]
            elite |= any(((self.npc.get(e) or {}).get("rank") or 0) in (1, 2, 3) for e in [o.get("mob")] +
                         (list(main) if kind in ("fight", "hunt", "kill") else []))
            if kind == "special":
                self.step(ET.SubElement(loop, "If", Condition=goal), "SpecialQuest", QuestId=q,
                          **({"MaxMinutes": o["minutes"]} if "minutes" in o else {}))
                elite |= "elite" in o
                seen.append(start)
            elif kind in ("apply", "control", "bomb"):
                item, mobs = (main[0], main[1:]) if kind == "apply" else (o.get("item"), main)
                near = o.get("near", ("n",) + tuple(mobs))
                if near[0] == "at":
                    points = list(near[1:])
                elif near[0] == "mark":
                    points = self.marks(q, *near[1:])
                else:
                    points = self.places(near[0], near[1:], start, 12)
                if not points:
                    raise Skip("target is scripted or summoned")
                seen.append(points[0])
                numbers = {"range": "Range", "min": "MinRange", "hp": "MobHpPercentLeft", "pause": "WaitTime", "obj": "Objective",
                           "minutes": "MaxMinutes", "skip": "SkipSeconds", "gossip": "GossipOption", "spells": "Spells",
                           "unit": "Units", "enter": "Enter", "guard": "Guards", "reach": "EnterRange", "one": "NumOfTimes"}
                attrs = {name: o[k] for k, name in numbers.items() if k in o and k not in ("spells", "unit", "enter", "guard")}
                for k in ("spells", "unit", "enter", "guard"):
                    if k in o:
                        attrs[numbers[k]] = ",".join(map(str, o[k] if isinstance(o[k], tuple) else (o[k],)))
                for k, name in (("home", "Destination"), ("from", "Start")):
                    if k in o:
                        p = self.place(o[k] + (q,) if o[k][0] == "mark" else o[k], start)
                        attrs[name] = "%s,%s,%s" % tuple(fmt(v) for v in p[1:4])
                for flag in ("dead", "ground", "board", "each"):
                    if flag in o:
                        attrs[flag.capitalize()] = "True"
                if item:
                    attrs["ItemId"] = item
                if mobs:
                    attrs["Mobs"] = ",".join(map(str, mobs))
                have = " && HasItem(%d)" % item if item and "guard" not in o and kind != "bomb" else ""
                self.step(ET.SubElement(loop, "If", Condition=goal + have), "SpecialQuest", QuestId=q, Mode=kind.capitalize(),
                          Spots=";".join("%s,%s,%s" % tuple(fmt(v) for v in p[1:4]) for p in points), **attrs)
                elite |= any(((self.npc.get(e) or {}).get("rank") or 0) in (1, 2, 3) for e in mobs) and kind == "apply"
            elif kind == "trade":
                item, count, m, box = main
                anchor = min((p for k, e in self.sources[item] for p in self.spawn[k].get(e, ()) if p[0] == m), key=lambda p: p[1:])
                sources = self.collect_sources(item, max(r["QuestLevel"], r["MinLevel"]), anchor)
                trip = ET.SubElement(loop, "If", Condition="%s && !HasItem(%d) && (Me.MapId == %d ? GetItemCount(%d) < %d : !HasItem(%d))"
                                     % (goal, box, m, item, count, item))
                away = ET.SubElement(trip, "If", Condition="Me.MapId != %d" % m)
                away.extend(self.snip("To Kalimdor.xml", None))
                guard, p = self.collect_things("%s && GetItemCount(%d) < %d" % (goal, item, count), item, sources, anchor, count)
                trip.append(guard)
                back = ET.SubElement(loop, "If", Condition="%s && (HasItem(%d) || HasItem(%d))" % (goal, item, box))
                home = ET.SubElement(back, "If", Condition="Me.MapId != %d" % start[0])
                home.extend(self.snip("To Eastern Kingdoms.xml", None))
                self.step(back, "SpecialQuest", QuestId=q)
                seen.append(p)
            elif kind == "get":
                item, count = main
                sources = self.collect_sources(item, max(r["QuestLevel"], r["MinLevel"]), start)
                if not sources:
                    raise Skip("item has no open-world source (crafted, scripted or container)")
                guard, p = self.collect_things("%s && GetItemCount(%d) < %d" % (goal, item, count), item, sources, start, count)
                loop.append(guard)
                seen.append(p)
            elif kind == "buy":
                v, p = min(((v, p) for v in self.vendors[main] if v not in UNREACHABLE_VENDORS and
                            self.side.get(("n", v), faction) == faction for p in self.spawn["n"].get(v, ())), key=lambda x: dist(start, x[1]))
                count = amount.get(main, 1)
                part = ET.SubElement(loop, "If", Condition="%s && GetItemCount(%d) < %d" % (goal, main, count))
                self.step(part, "InteractWith", QuestId=q, MobId=v, ObjectType="Npc", BuyItemId=main, BuyItemCount=count, NumOfTimes=1,
                          Range=4, WaitTime=2000, **spot(p))
                seen.append(p)
            elif kind == "open":
                box = ET.SubElement(loop, "If", Condition="%s && HasItem(%d)" % (goal, main))
                self.lua(box, "UseItemByName(%d)" % main, 2000)
                self.lua(box, LOOT_ALL, 2000)
                self.lua(box, LOOT_ALL, 1000)
            elif kind == "use":
                own = [o["with"]] if "with" in o else list(main)
                have = (" || " if "any" in o else " && ").join("HasItem(%d)" % i for i in own)
                part = ET.SubElement(loop, "If", Condition=goal + (" && (%s)" % have if own else ""))
                back = None
                if "at" in o:
                    p = self.place(o["at"] + (q,) if o["at"][0] == "mark" else o["at"], start)
                    seen.append(p)
                    if "dive" in o:
                        back = dive(part, o, p)
                    else:
                        ET.SubElement(part, "RunTo", spot(p))
                self.step(part, "ForcedDismount")
                for _ in range(o.get("times", 1)):
                    for item in main:
                        one = part if o.get("times", 1) == 1 and "any" not in o else ET.SubElement(
                            part, "If", Condition="%s && HasItem(%d)" % (goal, o.get("with", item)))
                        self.lua(one, "UseItemByName(%d)" % item, 1000)
                        self.step(one, "WaitTimer", WaitTime=1000 * (o["wait"] if "mob" not in o and "wait" in o else 3))
                if "mob" in o or not main:
                    after(part, o, 10)
                if back:
                    self.step(part, "MyCTM", **spot(back))
            elif kind == "visit":
                for t in main:
                    t = self.triggers[t]
                    p = (t["map"], t["x"], t["y"], t["z"])
                    part = ET.SubElement(loop, "If", Condition=goal)
                    ET.SubElement(part, "RunTo", spot(p))
                    after(part, o, 5)
                    seen.append(p)
            elif kind == "fight":
                item, mobs = main[0], main[1:]
                points = self.places("n", mobs, start)
                seen.append(points[0])
                for p in points:
                    part = ET.SubElement(loop, "If", Condition="%s && HasItem(%d)" % (goal, item))
                    how = {"HasAuraId": o["aura"]} if "aura" in o else {"MobHpPercentLeft": o.get("hp", 100)}
                    self.step(part, "CombatUseItemOn", ItemId=item, NumOfTimes=1, MaxRange=20, WaitTime=1000,
                              **numbered("MobId", mobs), **how, **spot(p))
                    if "dead" in o:
                        self.step(part, "WaitTimer", WaitTime=2000)
                        self.step(part, "UseItemOn", QuestId=q, ItemId=item, ObjectType="Npc", MobState="Dead", NumOfTimes=1, Range=4,
                                  CollectionDistance=40, WaitTime=4000, **numbered("MobId", mobs))
                    after(part, o, 2)
            elif kind == "click":
                side, entries = main[0], main[1:]
                near = o.get("near", main)
                points = list(near[1:]) if near[0] == "at" else self.places(near[0], near[1:], start, o.get("limit", 8))
                if not points:
                    raise Skip("target is scripted or summoned")
                seen.append(points[0])
                for p in points:
                    part = ET.SubElement(loop, "If", Condition=goal + (" && HasItem(%d)" % o["item"] if "item" in o else ""))
                    where, back = spot(p), None
                    if "dive" in o:
                        back = dive(part, o, p)
                    attrs = dict(numbered("MobId", entries), ObjectType="Npc" if side == "n" else "GameObject", Range=o.get("range", 4),
                                 CollectionDistance=60, NumOfTimes=1, **where)
                    if "dive" in o:
                        attrs["Nav"] = "CTM"
                    if "item" in o:
                        for n in range(o.get("times", 1)):
                            one = part if not n else ET.SubElement(part, "If", Condition="%s && HasItem(%d)" % (goal, o["item"]))
                            self.step(one, "UseItemOn", QuestId=q, ItemId=o["item"], WaitTime=4000, **attrs)
                    else:
                        if "gossip" in o:
                            attrs["GossipOptions"] = o["gossip"]
                        if "buy" in o:
                            attrs.update(BuyItemId=o["buy"], BuyItemCount=1)
                        self.step(part, "InteractWith", WaitForNpcs="False", Loot="True", WaitTime=2000, **attrs)
                        if "text" in o:
                            self.lua(part, GOSSIP_TEXT % o["text"], 1000)
                        elif side == "o":
                            self.lua(part, LOOT_ALL, 1000)
                    if "then" in o:
                        if "pause" in o:
                            self.step(part, "WaitTimer", WaitTime=1000 * o["pause"])
                        self.step(part, "UseItemOn", QuestId=q, ItemId=o["then"][0], ObjectType="Npc", MobState="Alive", NumOfTimes=1,
                                  Range=o.get("reach", 20), CollectionDistance=40, IgnoreCombat="True", WaitTime=2000, **numbered("MobId", o["then"][1:]))
                    after(part, o, 2)
                    if back:
                        self.step(part, "MyCTM", **spot(back))
            elif kind == "hunt":
                item, mobs = main[0], main[1:]
                near = o.get("near", ("n",) + mobs)
                points = self.places(near[0], near[1:], start)
                seen.append(points[0])
                part = ET.SubElement(loop, "If", Condition=goal)
                collect = self.step(part, "CollectThings", CollectItemId=item, CollectItemCount=amount[item], HuntingGroundRadius=120,
                                    **numbered("MobId", mobs), **numbered("ObjectId", o.get("objects", ())), **spot(points[0]))
                for p in points:
                    ET.SubElement(collect, "Hotspot", spot(p))
            elif kind == "kill":
                points = self.places("n", main, start, 1)
                seen.append(points[0])
                if "obj" in o:
                    points = self.places("n", main, start)
                    self.step(ET.SubElement(loop, "If", Condition=goal), "SpecialQuest", QuestId=q, Mode="Hunt", Objective=o["obj"], MaxMinutes=25,
                              Mobs=",".join(map(str, main)), Spots=";".join("%s,%s,%s" % tuple(fmt(v) for v in p[1:4]) for p in points))
                else:
                    self.step(loop, "KillUntilComplete", QuestId=q, **numbered("MobId", main), **spot(points[0]))
            elif kind == "wear":
                p = self.place(o["at"], start)
                seen.append(p)
                part = ET.SubElement(loop, "If", Condition=goal)
                ET.SubElement(part, "RunTo", spot(p))
                self.step(part, "ForcedDismount")
                self.lua(part, "CopilotBuddyHead = GetInventoryItemLink('player', 1) EquipItemByName(%d)" % main, 1000)
                self.step(part, "WaitTimer", WaitTime=3000)
                self.lua(part, "UseInventoryItem(1)", 1000)
                self.step(part, "WaitTimer", WaitTime=o["wait"] * 1000)
                self.lua(part, "if CopilotBuddyHead then EquipItemByName(CopilotBuddyHead) end", 1000)
            elif kind == "wait":
                p = start if "at" not in o else self.place(o["at"] + (q,) if o["at"][0] == "mark" else o["at"], start)
                seen.append(p)
                ET.SubElement(loop, "RunTo", spot(p))
                for _ in range(main // 15):
                    after(ET.SubElement(loop, "If", Condition=goal), dict(o, wait=15), 15)
                if "retry" in o:
                    ET.SubElement(ET.SubElement(loop, "If", Condition=goal), "AbandonQuest", QuestId=str(q), QuestName=r["LogTitle"])
        regions = {region(*p[:3]) for p in seen}
        if len(regions) > 1:
            raise Skip("objectives spread over several continents")
        return [loop], regions.pop(), elite

    def special_steps(self, q, start, faction):
        """Steps for a quest that needs more than killing and looting, or None."""
        if q in STEPS:
            return ([],) + self.step_list(q, start, faction)
        if q in ITEM_ON:
            return ([],) + self.item_on_steps(q, start) + (False,)
        if q in RIFT_SPAWNS:
            return ([],) + self.rift_steps(q, start) + (False,)
        if q in SEA_LION:
            return ([],) + self.sea_lion_steps(q, faction) + (False,)
        if q == 11140:
            return ([],) + self.salvage_steps(q, start) + (False,)
        if q in RECIPES:
            return ([],) + self.recipe_steps(q, start) + (False,)
        if q in CONTAINERS:
            return ([],) + self.container_steps(q, start) + (False,)
        if self.combined_parts(q, start):
            return self.combine_steps(q, start)
        if self.filled_at(q):
            return ([],) + self.fill_steps(q, start) + (False,)
        if self.bought(q, start, faction):
            return self.buy_steps(q, start, faction) + (False,)
        return None

    def unattackable(self, entry):
        r = self.npc[entry]
        return bool(r["npcflag"]) or bool((r["unit_flags"] or 0) & 0x2000102)

    def objectives(self, q, anchor):
        """Returns (override elements, order nodes, region, elite) or raises Skip."""
        r, over, nodes, regions, elite = self.quests[q], [], [], [], False
        special, name = r.get("SpecialFlags") or 0, r["LogTitle"]
        level = max(r["QuestLevel"], r["MinLevel"])
        if r["RequiredPlayerKills"]:
            raise Skip("player kills")

        def spots(points):
            e = ET.Element("Hotspots")
            for p in points:
                ET.SubElement(e, "Hotspot", X=fmt(p[1]), Y=fmt(p[2]), Z=fmt(p[3]))
            regions.append(region(*points[0][:3]))
            return e

        def objective(kind, attr, ident, count_attr, count, points, sources=()):
            o = ET.Element("Objective", {"Type": kind, attr: str(ident), count_attr: str(count)})
            if sources:
                f = ET.SubElement(o, "CollectFrom")
                for k, i in sources:
                    tag = {"n": "Mob", "o": "GameObject", "v": "Vendor"}[k]
                    ET.SubElement(f, tag, Name=self.name("n" if k == "v" else k, i), Id=str(i))
            mobs = [self.npc[i] for k, i in sources if k == "n"] if sources else \
                ([self.npc[e] for e in targets] if kind == "KillMob" else [])
            if mobs:
                ET.SubElement(o, "TargetMinLevel").text = str(min(m["minlevel"] for m in mobs))
                ET.SubElement(o, "TargetMaxLevel").text = str(max(m["maxlevel"] for m in mobs))
            o.append(spots(points))
            over.append(o)
            nodes.append(ET.Element("Objective", {"QuestName": name, "QuestId": str(q), "Type": kind,
                                                  attr: str(ident), count_attr: str(count)}))
            return any((m["rank"] or 0) in (1, 2, 3) for m in mobs)

        for i in range(1, 7):
            item, count = r["RequiredItemId%d" % i], r["RequiredItemCount%d" % i]
            if not item or not count:
                continue
            if item == r["StartItem"] and count <= max(1, r.get("ProvidedItemCount") or 1):
                continue
            sources = self.collect_sources(item, level, anchor)
            if sources:
                pts = []
                for kind in "no":
                    entries = [e for k, e in sources if k == kind]
                    if entries:
                        pts += self.hotspots(kind, entries, anchor)
                first = region(*pts[0][:3])
                pts = [p for p in pts if region(*p[:3]) == first]
                elite |= objective("CollectItem", "ItemId", item, "CollectCount", count, pts, sources)
                continue
            vendors = [v for v in self.vendors.get(item, ()) if self.spawn["n"].get(v)]
            if vendors:
                vendors.sort(key=lambda v: min(dist(anchor, p) for p in self.spawn["n"][v]))
                v = vendors[0]
                p = min(self.spawn["n"][v], key=lambda p: dist(anchor, p))
                objective("CollectItem", "ItemId", item, "CollectCount", count, [p], [("v", v)])
                continue
            if any(e in self.instanced[k] for k, e in self.sources.get(item, {})):
                raise Skip("item only drops inside an instance")
            raise Skip("item has no open-world source (crafted, scripted or container)")

        use_item = next((x for x in [r["StartItem"]] if x and (self.item.get(x) or {}).get("spellid_1", 0) > 0), None)
        for i in range(1, 5):
            target, count = r["RequiredNpcOrGo%d" % i], r["RequiredNpcOrGoCount%d" % i]
            if not target or not count:
                continue
            kind, entry = ("n", target) if target > 0 else ("o", -target)
            targets = [e for e in ([entry] + (self.credit.get(entry, []) if kind == "n" else []))
                       if self.spawn[kind].get(e)]
            if not targets:
                if entry in self.instanced[kind]:
                    raise Skip("target only exists inside an instance")
                raise Skip("target is scripted or summoned")
            points = self.hotspots(kind, targets, anchor)
            if use_item and (special & 32 or kind == "o" and self.go[entry]["type"] != 10):
                attrs = {"File": "UseItemOn", "QuestId": str(q), "ItemId": str(use_item), "NumOfTimes": "1",
                         "Range": "15", "CollectionDistance": "300", "WaitTime": "3000",
                         "ObjectType": "Npc" if kind == "n" else "GameObject"}
                for n, e in enumerate(targets[:5]):
                    attrs["MobId" + (str(n + 1) if n else "")] = str(e)
                p = points[0]
                attrs.update(X=fmt(p[1]), Y=fmt(p[2]), Z=fmt(p[3]))
                loop = ET.Element("While", Condition="HasQuest(%d) && !IsObjectiveComplete(%d, %d)" % (q, i, q))
                for k, p in enumerate(points[:6]):
                    step = ET.SubElement(loop, "If", Condition="!IsObjectiveComplete(%d, %d)" % (i, q))
                    ET.SubElement(step, "CustomBehavior", dict(attrs, X=fmt(p[1]), Y=fmt(p[2]), Z=fmt(p[3])))
                nodes.append(loop)
                regions.append(region(*points[0][:3]))
            elif special & 32:
                raise Skip("needs a spell, gossip or script on the target")
            elif kind == "n":
                if all(self.unattackable(e) for e in targets):
                    raise Skip("needs a spell, gossip or script on the target")
                targets = [e for e in targets if not self.unattackable(e)]
                points = self.hotspots("n", targets, anchor)
                elite |= objective("KillMob", "MobId", entry, "KillCount", count, points)
            else:
                objective("UseObject", "ObjectId", entry, "UseCount", count, points)

        if special & 2:
            trig = [t for t in self.quest_triggers.get(q, ()) if t["map"] in WORLD]
            if not trig:
                raise Skip("escort or scripted event")
            for t in trig:
                nodes.append(ET.Element("RunTo", QuestId=str(q), X=fmt(t["x"]), Y=fmt(t["y"]), Z=fmt(t["z"])))
                regions.append(region(t["map"], t["x"], t["y"]))
        if len(set(regions)) > 1:
            raise Skip("objectives spread over several continents")
        return over, nodes, regions[0] if regions else None, elite

    def classify(self, q):
        r = self.quests[q]
        if q in self.disabled:
            return "disabled on 3.3.5a"
        if not self.starters[q]:
            return "no quest giver in 3.3.5a"
        if not self.enders[q]:
            return "no quest ender in 3.3.5a"
        if q in self.event_quests or (r["QuestSortID"] or 0) in SEASONAL_SORTS:
            return "seasonal event"
        if (r.get("SpecialFlags") or 0) & 17 or r["Flags"] & 0x9000:
            return "repeatable, daily or weekly"
        for rel in ([self.starters] if q not in PHASED_GIVERS and q not in FLOWN and not (q in STEPS and self.starters[q][0][0] == "i") else []) + ([self.enders] if q not in APPEARING and q not in PHASED_ENDERS else []):
            if not any(k == "i" or self.spawn[k].get(i) for k, i in rel[q]):
                if any(k != "i" and i in self.instanced[k] for k, i in rel[q]):
                    return "npc inside an instance"
                return "npc not spawned (or only in another phase)"
        return KIND_BY_INFO.get(r["QuestInfoID"])

    def generate(self, q, faction):
        """Returns (quest override, order nodes, start, end region, objective region, elite)."""
        r = self.quests[q]
        name, ident = r["LogTitle"], str(q)
        giver = self.pick_owner(self.starters[q], faction)
        if q in PHASED_GIVERS:
            giver = "n", PHASED_GIVERS[q], self.phased["n"][PHASED_GIVERS[q]][0]
        if q in FLOWN:
            giver = FLOWN[q]
        ender = giver if q in PHASED_ENDERS else APPEARING.get(q) or self.pick_owner(self.enders[q], faction, giver[2] if giver else None)
        if not ender:
            raise Skip("quest ender belongs to the other faction or is not spawned")
        if giver and q not in PHASED_GIVERS and q not in FLOWN and dist(giver[2], ender[2]) > 1:
            giver = self.pick_owner(self.starters[q], faction, ender[2])
        nodes = []
        if giver:
            k, i, start = giver
            attrs = {"QuestName": name, "QuestId": ident, "GiverName": self.name(k, i), "GiverId": str(i)}
            if k == "o":
                attrs["GiverType"] = "Object"
            attrs.update(X=fmt(start[1]), Y=fmt(start[2]), Z=fmt(start[3]))
            if q in FLOWN:
                nodes.append(ET.Element("CustomBehavior", File="SpecialQuest", QuestId=ident, MaxMinutes="30"))
                have = ET.Element("If", Condition="HasQuest(%d)" % q)
                ET.SubElement(have, "PickUp", attrs)
                nodes.append(have)
            else:
                nodes.append(ET.Element("PickUp", attrs))
        else:
            item = next((i for k, i in self.starters[q] if k == "i"), None)
            if item is None:
                raise Skip("quest giver belongs to the other faction or is not spawned")
            level = max(r["QuestLevel"], r["MinLevel"])
            sources = self.collect_sources(item, level, ender[2])
            if not sources and q not in STEPS:
                raise Skip("starting item has no open-world source")
            start = ender[2]
            if sources:
                guard, start = self.collect_things("!HasQuest(%d) && !HasItem(%d)" % (q, item), item, sources, ender[2])
                nodes.append(guard)
            have = ET.Element("If", Condition="!HasQuest(%d) && HasItem(%d)" % (q, item))
            ET.SubElement(have, "PickUp", QuestName=name, QuestId=ident, GiverName=self.name("i", item),
                          GiverId=str(item), GiverType="Item")
            nodes.append(have)
        over, steps, oregion, elite = q in FLOWN and ([], [], None, False) or (giver or q in STEPS) and self.special_steps(q, start, faction) or self.objectives(q, start)
        nodes += steps
        if q in GUNSHIP + VOLTARUS:
            aboard = ET.Element("If", Condition="HasQuest(%d) && IsQuestCompleted(%d)" % (q, q))
            self.step(aboard, "SpecialQuest", QuestId=q)
            nodes.append(aboard)
        k, i, end = ender
        if q in CALLED:
            call = ET.Element("If", Condition="HasQuest(%d) && IsQuestCompleted(%d) && HasItem(%d)" % (q, q, CALLED[q]))
            ET.SubElement(call, "RunTo", X=fmt(end[1]), Y=fmt(end[2]), Z=fmt(end[3]))
            self.lua(call, "UseItemByName(%d)" % CALLED[q], 4000)
            nodes.append(call)
        attrs = {"QuestName": name, "QuestId": ident, "TurnInName": self.name(k, i), "TurnInId": str(i)}
        if k == "o":
            attrs["TurnInType"] = "Object"
        attrs.update(X=fmt(end[1]), Y=fmt(end[2]), Z=fmt(end[3]))
        nodes.append(ET.Element("TurnIn", attrs))
        quest = None
        if over:
            quest = ET.Element("Quest", Id=ident, Name=name)
            quest.extend(over)
        return quest, nodes, start, region(*end[:3]), oregion, elite

    def is_scripted(self, q, start):
        """True when a curated step only says "collect" or "kill" for something that nothing in the world gives."""
        r = self.quests[q]
        if q in self.handled:
            return False
        for kind, ident in self.bare[q]:
            if kind == "CollectItem":
                if ident == r["StartItem"] or self.vendors.get(ident):
                    continue
                if not self.collect_sources(ident, max(r["QuestLevel"], r["MinLevel"]), start):
                    return True
            elif not self.spawn["n" if kind == "KillMob" else "o"].get(ident) and \
                    not (kind == "KillMob" and any(e == ident for e, _ in self.bot_spawns)):
                return True
        return False

    def covered(self, folder):
        pick, turn, steps = {}, {}, set()
        self.bare, self.handled, located = collections.defaultdict(set), set(), set()
        self.files_of = collections.defaultdict(set)
        path = os.path.join(self.pack, "Profile v3", folder)
        for f in sorted(os.listdir(path)):
            if not f.endswith(".xml") or f.startswith("Missing Quests_"):
                continue
            root = ET.parse(os.path.join(path, f)).getroot()
            for e in root.find("QuestOrder").iter():
                if e.tag not in ("PickUp", "TurnIn", "If") and (e.get("QuestId") or "").isdigit():
                    steps.add(int(e.get("QuestId")))
                steps.update(int(x) for x in CONDITION_ID.findall(e.get("Condition") or ""))
            for e in root.findall("Quest"):
                for o in e.iter("Objective"):
                    if o.find(".//Hotspot") is not None or o.find(".//Vendor") is not None:
                        located.add((int(e.get("Id")), self.target_of(o)))
            for e in root.find("QuestOrder").iter("Objective"):
                self.bare[int(e.get("QuestId"))].add(self.target_of(e))
            for e in root.find("QuestOrder").iter("CustomBehavior"):
                if (e.get("QuestId") or "").isdigit():
                    self.handled.add(int(e.get("QuestId")))
            for e in root.find("QuestOrder").iter():
                if e.tag in ("If", "While") and any(c.tag == "CustomBehavior" for c in e):
                    self.handled.update(int(x) for x in CONDITION_ID.findall(e.get("Condition") or ""))
            for e in root.iter("PickUp"):
                q = int(e.get("QuestId"))
                p = tuple(float(e.get(c)) for c in "XYZ") if e.get("X") else None
                self.files_of[q].add(f)
                if q not in pick or pick[q] is None:
                    pick[q] = p
            for e in root.iter("TurnIn"):
                turn.setdefault(int(e.get("QuestId")), (int(e.get("TurnInId") or 0),
                                tuple(float(e.get(c)) for c in "XYZ") if e.get("X") else None))
        for q, target in located:
            self.bare[q].discard(target)
        return pick, turn, steps

    @staticmethod
    def target_of(e):
        return e.get("Type"), int(e.get("ItemId") or e.get("MobId") or e.get("ObjectId") or 0)

    def file_maps(self, pick):
        votes = collections.defaultdict(collections.Counter)
        for q, files in self.files_of.items():
            p = self.map_of(self.starters[q], pick[q]) if q in self.quests else None
            for f in files:
                votes[f][p[0] if p else 0] += 1 if p else 0
        return {f: v.most_common(1)[0][0] for f, v in votes.items()}

    @staticmethod
    def has_objectives(r):
        items = [r["RequiredItemId%d" % i] for i in range(1, 7)]
        return any(i and i != r["StartItem"] for i in items) or any(r["RequiredNpcOrGo%d" % i] for i in range(1, 5))

    def map_of(self, owners, point):
        best = None
        for k, i in owners:
            for p in self.spawn[k].get(i, ()) if k != "i" else ():
                d = math.hypot(p[1] - point[0], p[2] - point[1]) if point else 0
                if best is None or d < best[0]:
                    best = (d, p)
        if best is None and point:
            near = [p for k, i in owners if k != "i" for p in self.phased[k].get(i, ())
                    if math.hypot(p[1] - point[0], p[2] - point[1]) < 150]
            best = (0, near[0]) if near else None
        return best[1] if best else None

    def dependents(self):
        out = collections.defaultdict(list)
        for q, r in self.quests.items():
            n = r.get("NextQuestID") or 0
            if n > 0 and n in self.quests and q not in self.disabled:
                out[n].append(q)
        return out

    def run(self):
        index, report = ET.Element("QuestIndex", Source="azerothcore-wotlk db_world, 3.3.5a (12340)"), []
        dependents = self.dependents()
        for faction, folder, mask in FACTIONS:
            pick, turn, steps = self.covered(folder)
            file_maps = self.file_maps(pick)
            files = collections.defaultdict(list)
            for q, r in sorted(self.quests.items()):
                races = r["AllowableRaces"] or 1791
                if not races & mask:
                    continue
                known = q in pick and q in turn
                if known and q not in steps and self.has_objectives(r):
                    known = False
                scripted = False
                if known and q in STEPS and not pick[q]:
                    known = False
                if known and pick[q]:
                    giver = self.map_of(self.starters[q], pick[q])
                    if giver and self.special_steps(q, giver, faction):
                        known = False
                    elif giver and not self.items_without_source(q, giver) and self.is_scripted(q, giver):
                        try:
                            self.generate(q, faction)
                            known = False
                        except Skip:
                            scripted = True
                why = self.classify(q)
                if why in KIND_BY_INFO.values() and known:
                    why = None
                elif why in ("npc not spawned (or only in another phase)", "npc inside an instance") and known:
                    why = None
                level = r["QuestLevel"] if r["QuestLevel"] > 0 else max(1, r["MinLevel"])
                group = r["QuestInfoID"] == 1 or (r["SuggestedGroupNum"] or 0) > 1
                info = KIND_BY_INFO.get(r["QuestInfoID"])
                obj = None
                if known and all("Death Knight Starter" in f for f in self.files_of[q]):
                    why = "death knight starting zone, run as one chain"
                if why is None and known:
                    s = self.map_of(self.starters[q], pick[q])
                    e = self.map_of(self.enders[q], turn[q][1])
                    if pick[q]:
                        start = ((s or e or (file_maps[min(self.files_of[q])],))[0],) + pick[q]
                    else:
                        start = s or e
                    point = pick[q] or turn[q][1]
                    if start is None and point:
                        start = (file_maps[min(self.files_of[q])],) + point
                    if start is None:
                        why = "location unknown"
                    else:
                        end = region(*(e or start)[:3])
                        try:
                            obj = self.objectives(q, start)[2]
                        except Skip as s:
                            obj = None
                            if info or "inside an instance" in str(s):
                                why = info or str(s)
                    source = "pack"
                elif why is None:
                    try:
                        quest, nodes, start, end, obj, elite = self.generate(q, faction)
                        group = group or elite
                        files[REGION_NAMES[region(*start[:3])]].append((level, q, quest, nodes))
                        source = "generated"
                    except Skip as s:
                        why = str(s)
                if why is None and region(*start[:3]) in {"A": ("530Q",), "H": ("530A", "1T", "1R")}[faction]:
                    why = "starts in the other faction's starting zone"
                    if source == "generated":
                        files[REGION_NAMES[region(*start[:3])]].pop()
                if why is not None:
                    report.append((faction, q, level, r["LogTitle"], "not automated", why))
                    continue
                report.append((faction, q, level, r["LogTitle"], source, ""))
                a = {"Id": q, "F": faction, "Name": r["LogTitle"], "Level": level, "Min": max(1, r["MinLevel"]),
                     "Start": region(*start[:3]), "X": fmt(start[1]), "Y": fmt(start[2]), "End": end}
                if obj and obj != a["Start"]:
                    a["Obj"] = obj
                if races & mask != mask:
                    a["Races"] = races & mask
                optional = {"Classes": r.get("AllowableClasses"), "Prev": PREVIOUS.get(q, r.get("PrevQuestID")),
                            "Exclusive": r.get("ExclusiveGroup"), "Breadcrumb": r.get("BreadcrumbForQuestId"),
                            "MaxLevel": r.get("MaxLevel"), "Skill": r.get("RequiredSkillID"),
                            "SkillValue": r.get("RequiredSkillPoints"), "MinRep": r.get("RequiredMinRepFaction"),
                            "MinRepValue": r.get("RequiredMinRepValue"), "MaxRep": r.get("RequiredMaxRepFaction"),
                            "MaxRepValue": r.get("RequiredMaxRepValue")}
                a.update({k: v for k, v in optional.items() if v})
                if source == "generated":
                    a["Generated"] = 1
                elif self.items_without_source(q, start):
                    a["NoSource"] = self.items_without_source(q, start)
                if scripted or q in BY_HAND:
                    a["Scripted"] = 1
                if q in WITHIN:
                    a["Within"] = WITHIN[q]
                if r["TimeAllowed"]:
                    a["Timed"] = 1
                if dependents.get(q):
                    a["After"] = ",".join(map(str, dependents[q]))
                if group or info:
                    a["Group"] = info or "group"
                ET.SubElement(index, "Quest", {k: str(v) for k, v in a.items()})
            for region_name in sorted(set(REGION_NAMES.values())):
                self.write_profile(folder, region_name, sorted(files.get(region_name, []), key=lambda x: x[:2]))
        ET.indent(index, "\t")
        ET.ElementTree(index).write(os.path.join(self.pack, "Quest Index.xml"), encoding="utf-8")
        return report

    def write_profile(self, folder, region_name, quests):
        path = os.path.join(self.pack, "Profile v3", folder, "Missing Quests_%s.xml" % region_name)
        if not quests:
            if os.path.exists(path):
                os.remove(path)
            return
        root = ET.Element("HBProfile")
        for k, v in (("Name", "Missing Quests\\" + region_name), ("MinLevel", "1"), ("MaxLevel", "81"),
                     ("MinDurability", "0.2"), ("MinFreeBagSlots", "2"), ("SellGrey", "True"),
                     ("SellWhite", "True"), ("SellGreen", "True"), ("SellBlue", "False"),
                     ("SellPurple", "False"), ("MailGrey", "False"), ("MailWhite", "False"),
                     ("MailGreen", "True"), ("MailBlue", "True"), ("MailPurple", "True"),
                     ("TargetElites", "True")):
            ET.SubElement(root, k).text = v
        for k in ("Vendors", "AvoidMobs", "Blackspots", "Mailboxes"):
            ET.SubElement(root, k)
        for _, _, quest, _ in quests:
            if quest is not None:
                root.append(quest)
        order = ET.SubElement(root, "QuestOrder")
        ET.SubElement(order, "CustomBehavior", File="UserSettings", LootMobs="True", TrainNewSkills="True",
                      LearnFlightPaths="True", UseFlightPaths="True", PullDistance="25")
        for _, _, _, nodes in quests:
            order.extend(nodes)
        ET.indent(root, "\t")
        ET.ElementTree(root).write(path, encoding="utf-8")


class Skip(Exception):
    pass


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    report = Builder(sys.argv[1], sys.argv[2]).run()
    if len(sys.argv) > 3:
        with open(sys.argv[3], "w", newline="", encoding="utf8") as f:
            w = csv.writer(f)
            w.writerow(("faction", "quest", "level", "name", "status", "reason"))
            w.writerows(report)
    for faction, folder, _ in FACTIONS:
        rows = [r for r in report if r[0] == faction]
        print(folder)
        for k, n in collections.Counter((r[4], r[5]) for r in rows).most_common():
            print("  %5d  %s%s" % (n, k[0], ": " + k[1] if k[1] else ""))


if __name__ == "__main__":
    main()
