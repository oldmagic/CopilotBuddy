#!/usr/bin/env python3
"""Builds the talent orders of Styx/Logic/Talents/TalentBuilds.cs and of the Talented plugin.

usage: build_talent_builds.py <source dir> <TalentBuilds.cs> <Talent Builds dir>

The source dir holds:
  Talent.csv, TalentTab.csv, SpellName.csv  https://wago.tools/db2/<table>/csv?build=3.4.3.54261
  wowsims/ui_<spec>_presets.ts              https://github.com/wowsims/wotlk, ui/<spec>/presets.ts
  wowsims/<class>.proto                     https://github.com/wowsims/wotlk, proto/<class>.proto
  playerbots.conf.dist                      https://github.com/mod-playerbots/mod-playerbots (3.3.5a)

The presets of the wowsims raid simulators give the points, in all three trees, and the glyphs. This
script gives the order: the chosen tree first, in it the single point talents (the new spells) as soon
as they open, then the deepest open talent. Every point is checked against the tier and prerequisite
rules of the client. The hunter pet talents, and the glyphs the presets leave open, come from the
playerbots.
"""
import csv
import os
import re
import sys
from xml.sax.saxutils import quoteattr

MAX_POINTS = 71
POINTS_PER_TIER = 5
CLASSES = {1: 'Warrior', 2: 'Paladin', 3: 'Hunter', 4: 'Rogue', 5: 'Priest', 6: 'DeathKnight',
           7: 'Shaman', 8: 'Mage', 9: 'Warlock', 11: 'Druid'}
PET_POINTS_PER_TIER = 3
LAST_ITEM = 56806  # of 3.3.5a, the glyphs above it came with the Classic client
PLAYERBOTS_SPECS = {(11, 2): 3, (11, 3): 2}
PET_TREES = {1: 'Ferocity', 2: 'Tenacity', 4: 'Cunning'}
PET_LINKS = {'Ferocity': 0, 'Tenacity': 1, 'Cunning': 2}
PRESETS = {
    (1, 1): ('warrior', 'Arms'), (1, 2): ('warrior', 'Fury'), (1, 3): ('protection_warrior', 'Standard'),
    (2, 1): ('holy_paladin', 'Standard'), (2, 2): ('protection_paladin', 'Baseline Example'),
    (2, 3): ('retribution_paladin', 'Aura Mastery'),
    (3, 1): ('hunter', 'Beast Mastery'), (3, 2): ('hunter', 'Marksman'), (3, 3): ('hunter', 'Survival'),
    (4, 1): ('rogue', 'Assassination 13/7'), (4, 2): ('rogue', 'Combat Axes/Swords'), (4, 3): ('rogue', 'Subtlety'),
    (5, 1): ('healing_priest', 'Disc'), (5, 2): ('healing_priest', 'Holy'), (5, 3): ('shadow_priest', 'Standard'),
    (6, 1): ('deathknight', 'Blood DPS'), (6, 2): ('deathknight', 'Frost UH'), (6, 3): ('deathknight', 'Unholy 2H'),
    (7, 1): ('elemental_shaman', 'Standard'), (7, 2): ('enhancement_shaman', 'Phase 3'),
    (7, 3): ('restoration_shaman', 'Raid Healing'),
    (8, 1): ('mage', 'Arcane'), (8, 2): ('mage', 'Fire'), (8, 3): ('mage', 'Frost'),
    (9, 1): ('warlock', 'Affliction'), (9, 2): ('warlock', 'Demonology'), (9, 3): ('warlock', 'Destruction'),
    (11, 1): ('balance_druid', 'Phase 1'), (11, 2): ('feral_druid', 'Standard'), (11, 3): ('restoration_druid', 'Thicc Resto'),
}


def rows(source, name):
    with open(os.path.join(source, name), encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def read_trees(source):
    names = {r['ID']: r['Name_lang'] for r in rows(source, 'SpellName.csv')}
    tabs = {r['ID']: r for r in rows(source, 'TalentTab.csv')}
    trees = {}
    for r in rows(source, 'Talent.csv'):
        tab = tabs[r['TabID']]
        mask = int(tab['ClassMask'])
        key = (mask.bit_length(), int(tab['OrderIndex']) + 1) if mask else ('pet', PET_TREES[int(tab['PetTalentMask'])])
        tree = trees.setdefault(key, {'name': tab['Name_lang'], 'talents': []})
        tree['talents'].append({
            'id': r['ID'], 'tab': key[1] if mask else 1, 'tier': int(r['TierID']) + 1, 'column': int(r['ColumnIndex']) + 1,
            'max': sum(r['SpellRank_%d' % i] != '0' for i in range(9)), 'name': names[r['SpellRank_0']],
            'prereq': r['PrereqTalent_0'], 'prereq_rank': int(r['PrereqRank_0']) + 1})
    for tree in trees.values():
        tree['talents'].sort(key=lambda t: (t['tier'], t['column']))
        ids = {t['id'] for t in tree['talents']}
        for t in tree['talents']:
            if t['prereq'] not in ids:  # two talents still name a prerequisite that was removed from the game
                t['prereq'] = '0'
    return trees


def read_playerbots(source):
    with open(os.path.join(source, 'playerbots.conf.dist'), encoding='utf-8') as f:
        conf = f.read()
    pets = {(int(t), int(n)): link for t, n, link in
            re.findall(r'^Playerbots\.PremadeHunterPetLink\.(\d+)\.(\d+) = (\d+)', conf, re.M)}
    glyphs = {}
    for cls, spec, items in re.findall(r'^Playerbots\.PremadeSpecGlyph\.(\d+)\.(\d+) = ([\d,]+)', conf, re.M):
        major1, minor1, major2, minor2, minor3, major3 = items.split(',')
        glyphs[int(cls), int(spec)] = {1: [major1, major2, major3], 2: [minor1, minor2, minor3]}
    return pets, glyphs


def read_presets(source, more_glyphs):
    links, glyphs = {}, {}
    for (cls, tab), (sim, name) in PRESETS.items():
        with open(os.path.join(source, 'wowsims', 'ui_%s_presets.ts' % sim), encoding='utf-8') as f:
            preset = re.search(r"name: '%s',\s*data: SavedTalents\.create\(\{(.*?)\n\t?\}\)" % re.escape(name), f.read(), re.S).group(1)
        with open(os.path.join(source, 'wowsims', CLASSES[cls].lower() + '.proto'), encoding='utf-8') as f:
            items = dict(re.findall(r'(GlyphOf\w+) = (\d+);', f.read()))
        links[cls, tab] = re.search(r"talentsString: '([\d-]+)'", preset).group(1)
        glyphs[cls, tab] = []
        for kind, size in ((1, 'major'), (2, 'minor')):
            own = [items[g] for g in re.findall(size + r'\d: \w+\.(GlyphOf\w+)', preset)]
            own = [i for i in own if int(i) <= LAST_ITEM]
            own += [i for i in more_glyphs[cls, PLAYERBOTS_SPECS.get((cls, tab), tab - 1)][kind] if i not in own]
            glyphs[cls, tab] += ['%s:%d' % (i, kind) for i in own[:3]]
    return links, glyphs


def order_tree(talents, wanted, per_tier=POINTS_PER_TIER, ranks=None):
    ranks = ranks if ranks is not None else dict.fromkeys(wanted, 0)
    steps = []
    while ranks != wanted:
        spent = sum(ranks.values())
        open_talents = [t for t in talents
                        if ranks[t['id']] < wanted[t['id']]
                        and spent >= (t['tier'] - 1) * per_tier
                        and (t['prereq'] == '0' or ranks[t['prereq']] >= t['prereq_rank'])]
        if not open_talents:
            raise ValueError('no legal point left: %s' % [t['name'] for t in talents if ranks[t['id']] < wanted[t['id']]])
        last = steps[-1]['id'] if steps else None
        pick = max(open_talents, key=lambda t: (t['max'] == 1, t['id'] == last, t['tier'], wanted[t['id']], -t['column']))
        ranks[pick['id']] += 1
        steps.append(pick)
    return steps


def build(trees, links, cls, tab):
    parts = (links[cls, tab].split('-') + ['', ''])[:3]
    order = sorted((1, 2, 3), key=lambda t: (t != tab, -sum(map(int, parts[t - 1]))))
    steps = []
    for t in order:
        talents = trees[cls, t]['talents']
        digits = parts[t - 1].ljust(len(talents), '0')
        if len(digits) != len(talents):
            raise ValueError('%s: %d talents, link has %d' % (trees[cls, t]['name'], len(talents), len(digits)))
        wanted = {x['id']: int(d) for x, d in zip(talents, digits)}
        for x in talents:
            if wanted[x['id']] > x['max']:
                raise ValueError('%s takes %d points at most' % (x['name'], x['max']))
        steps += order_tree(talents, wanted)
    if len(steps) != MAX_POINTS:
        raise ValueError('%d points instead of %d' % (len(steps), MAX_POINTS))
    return to_runs(steps)


def to_runs(steps):
    runs = []
    for s in steps:
        if runs and runs[-1][0] is s:
            runs[-1][1] += 1
        else:
            runs.append([s, 1])
    return runs


def format_order(runs):
    return ' '.join('%d.%d.%d%s' % (t['tab'], t['tier'], t['column'], 'x%d' % n if n > 1 else '') for t, n in runs)


def build_pet(trees, links, name):
    """The first 16 points, then the 4 that come with Beast Mastery."""
    talents = trees['pet', name]['talents']
    # Some places hold two talents, the client shows the one that fits the pet.
    places = list({(t['tier'], t['column']): t for t in talents}.values())
    steps, ranks = [], dict.fromkeys((t['id'] for t in places), 0)
    for points in (16, 20):
        wanted = {t['id']: int(d) for t, d in zip(places, links[PET_LINKS[name], points].ljust(len(places), '0'), strict=True)}
        if any(wanted[t['id']] > t['max'] or wanted[t['id']] < ranks[t['id']] for t in places):
            raise ValueError('bad pet build')
        steps += order_tree(places, wanted, PET_POINTS_PER_TIER, ranks)
        if len(steps) != points:
            raise ValueError('%d points instead of %d' % (len(steps), points))
    return ' '.join('%d.%d' % (t['tier'], t['column']) for t in places), format_order(to_runs(steps))


def main(source, cs_path, xml_dir):
    trees, (pet_links, more_glyphs) = read_trees(source), read_playerbots(source)
    links, glyphs = read_presets(source, more_glyphs)
    lines = []
    for cls, cls_name in CLASSES.items():
        for tab in (1, 2, 3):
            try:
                runs = build(trees, links, cls, tab)
            except ValueError as e:
                sys.exit('%s %s: %s' % (cls_name, trees[cls, tab]['name'], e))
            spec = trees[cls, tab]['name'].replace('Feral Combat', 'Feral')
            lines.append('\t\t\tnew TalentBuild(WoWClass.%s, %d, "%s",\n\t\t\t\t"%s",\n\t\t\t\t"%s"),' % (
                cls_name, tab, spec, format_order(runs), ' '.join(glyphs[cls, tab])))
            total, xml = {}, ['<?xml version="1.0" encoding="utf-8"?>',
                              '<TalentTree Specialization="%d" Name="%s - %s" Class="%s">' % (tab, cls_name.replace('hK', 'h K'), spec, cls_name)]
            for t, n in runs:
                total[t['id']] = total.get(t['id'], 0) + n
                xml.append('  <Talent Tab="%d" Tier="%d" Column="%d" Count="%d" Name=%s/>' % (
                    t['tab'], t['tier'], t['column'], total[t['id']], quoteattr(t['name'])))
            xml.append('</TalentTree>')
            with open(os.path.join(xml_dir, '%s - %s.xml' % (cls_name, spec)), 'w', encoding='utf-8', newline='\r\n') as f:
                f.write('\n'.join(xml) + '\n')
    pets = ['\t\t\t("%s", new TalentBuild(WoWClass.Hunter, 1, "%s",\n\t\t\t\t"%s", "")),' % (layout, name, order)
            for name in PET_LINKS for layout, order in [build_pet(trees, pet_links, name)]]
    with open(cs_path, 'w', encoding='utf-8') as f:
        f.write('''using System.Collections.Generic;
using System.Linq;
using Styx.Combat.CombatRoutine;

namespace Styx.Logic.Talents
{
	// Generated by Tools/TalentBuilds/build_talent_builds.py: tab.tier.column, x points, in the order they are learned.
	// Then the glyph items, :1 for major and :2 for minor.
	public static class TalentBuilds
	{
		private static readonly TalentBuild[] Builds =
		{
%s
		};

		// The talents a pet tree has, by tier.column, tell which tree it is.
		private static readonly (string Layout, TalentBuild Build)[] PetBuilds =
		{
%s
		};

		public static TalentBuild? ForPet(string layout)
		{
			return PetBuilds.FirstOrDefault(b => b.Layout == layout).Build;
		}

		public static IReadOnlyList<TalentBuild> ForClass(WoWClass wowClass)
		{
			return Builds.Where(b => b.Class == wowClass).OrderBy(b => b.Tab).ToList();
		}

		public static TalentBuild? Get(WoWClass wowClass, int tab)
		{
			return Builds.FirstOrDefault(b => b.Class == wowClass && b.Tab == tab);
		}
	}
}
''' % ('\n'.join(lines), '\n'.join(pets)))


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
