using System;
using System.Collections.Generic;
using System.Globalization;
using Styx.Combat.CombatRoutine;

namespace Styx.Logic.Talents
{
	/// <summary>
	/// One entry of a build: bring the talent up to the rank. The talent is found by its tier and column,
	/// or by its index when the build only has that.
	/// </summary>
	public sealed record TalentStep(int Tab, int Tier, int Column, int Index, int Rank);

	public sealed record TalentGlyph(uint Item, bool IsMinor);

	public sealed class TalentBuild
	{
		public TalentBuild(WoWClass wowClass, int tab, string name, IReadOnlyList<TalentStep> steps)
		{
			Class = wowClass;
			Tab = tab;
			Name = name;
			Steps = steps;
		}

		internal TalentBuild(WoWClass wowClass, int tab, string name, string order, string glyphs)
			: this(wowClass, tab, name, ParseOrder(order))
		{
			Glyphs = Array.ConvertAll(glyphs.Split(' ', StringSplitOptions.RemoveEmptyEntries), ParseGlyph);
		}

		public WoWClass Class { get; }

		public int Tab { get; }

		public string Name { get; }

		public IReadOnlyList<TalentStep> Steps { get; }

		public IReadOnlyList<TalentGlyph> Glyphs { get; } = Array.Empty<TalentGlyph>();

		public override string ToString() => Name;

		private static TalentGlyph ParseGlyph(string entry)
		{
			string[] parts = entry.Split(':');
			return new TalentGlyph(uint.Parse(parts[0], CultureInfo.InvariantCulture), parts[1] == "2");
		}

		private static IReadOnlyList<TalentStep> ParseOrder(string order)
		{
			var steps = new List<TalentStep>();
			var ranks = new Dictionary<(int, int, int), int>();
			foreach (string entry in order.Split(' '))
			{
				string[] parts = entry.Split('.', 'x');
				int[] n = Array.ConvertAll(parts, p => int.Parse(p, CultureInfo.InvariantCulture));
				var key = (n[0], n[1], n[2]);
				ranks.TryGetValue(key, out int rank);
				ranks[key] = rank += n.Length > 3 ? n[3] : 1;
				steps.Add(new TalentStep(n[0], n[1], n[2], 0, rank));
			}
			return steps;
		}
	}
}
