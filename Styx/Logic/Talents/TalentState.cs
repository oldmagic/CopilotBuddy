using System;
using System.Collections.Generic;
using System.Linq;
using Styx.WoWInternals;

namespace Styx.Logic.Talents
{
	public sealed record TalentInfo(int Tab, int Index, int Tier, int Column, int Rank, bool MeetsPrereq);

	/// <summary>The talents of the active talent group or of the hunter pet, as the client shows them.</summary>
	public sealed class TalentState
	{
		private const int PointsPerTier = 5;
		private const int PetPointsPerTier = 3;
		private const int EntryLength = 8;

		// One fixed width string per tree, strings longer than 512 bytes are cut off when they are read.
		private const string ReadScript =
			"local g = GetActiveTalentGroup() " +
			"local r = { tostring(GetUnspentTalentPoints(false, false, g) or 0) } " +
			"for t = 1, 3 do local s = '' " +
			"for i = 1, GetNumTalents(t) do " +
			"local _, _, tier, column, rank, _, _, prereq = GetTalentInfo(t, i, false, false, g) " +
			"if tier then s = s .. string.format('%d%02d%02d%d%d%d', t, i, tier, column, rank, prereq and 1 or 0) end " +
			"end r[t + 1] = s end return unpack(r)";

		private const string PetReadScript =
			"local s = '' " +
			"for i = 1, GetNumTalents(1, false, true) do " +
			"local name, _, tier, column, rank, _, _, prereq = GetTalentInfo(1, i, false, true, 1) " +
			"if name then s = s .. string.format('1%02d%02d%d%d%d', i, tier, column, rank, prereq and 1 or 0) end " +
			"end return tostring(GetUnspentTalentPoints(false, true, 1) or 0), s";

		private readonly int _pointsPerTier;

		public TalentState(int unspentPoints, IReadOnlyList<TalentInfo> talents, int pointsPerTier = PointsPerTier)
		{
			_pointsPerTier = pointsPerTier;
			UnspentPoints = unspentPoints;
			Talents = talents;
		}

		public int UnspentPoints { get; }

		public IReadOnlyList<TalentInfo> Talents { get; }

		public int PointsIn(int tab) => Talents.Where(t => t.Tab == tab).Sum(t => t.Rank);

		/// <summary>The tree (1-3) with the most points, 0 when no point is spent.</summary>
		public int MainTab
		{
			get
			{
				int best = Enumerable.Range(1, 3).OrderByDescending(PointsIn).First();
				return PointsIn(best) > 0 ? best : 0;
			}
		}

		/// <summary>The places of the talents, they differ between the three pet trees.</summary>
		public string Layout => string.Join(' ', Talents.OrderBy(t => t.Tier).ThenBy(t => t.Column).Select(t => $"{t.Tier}.{t.Column}").Distinct());

		public static TalentState? Read() => Parse(Lua.GetReturnValues(ReadScript), 3, PointsPerTier);

		public static TalentState? ReadPet() => Parse(Lua.GetReturnValues(PetReadScript), 1, PetPointsPerTier);

		internal static TalentState? Parse(IReadOnlyList<string> values, int trees, int pointsPerTier)
		{
			if (values.Count != trees + 1 || !int.TryParse(values[0], out int unspent))
				return null;

			var talents = new List<TalentInfo>();
			foreach (string tree in values.Skip(1))
			{
				if (string.IsNullOrEmpty(tree) || tree.Length % EntryLength != 0 || !tree.All(char.IsAsciiDigit))
					return null;

				for (int i = 0; i < tree.Length; i += EntryLength)
				{
					talents.Add(new TalentInfo(tree[i] - '0', int.Parse(tree.AsSpan(i + 1, 2)), int.Parse(tree.AsSpan(i + 3, 2)),
						tree[i + 5] - '0', tree[i + 6] - '0', tree[i + 7] == '1'));
				}
			}
			return new TalentState(unspent, talents, pointsPerTier);
		}

		/// <summary>True when points already spent make another tree than the one of the build the main tree.</summary>
		public bool ConflictsWith(TalentBuild build) =>
			Enumerable.Range(1, 3).Any(tab => tab != build.Tab && PointsIn(tab) > PointsIn(build.Tab));

		/// <summary>The talent that gets the next point, null when the build has nothing left to learn.</summary>
		public TalentInfo? NextTalent(TalentBuild build)
		{
			foreach (TalentStep step in build.Steps)
			{
				TalentInfo? talent = Talents.FirstOrDefault(t => t.Tab == step.Tab &&
					(step.Tier > 0 ? t.Tier == step.Tier && t.Column == step.Column : t.Index == step.Index));
				if (talent != null && talent.Rank < step.Rank && talent.MeetsPrereq &&
					PointsIn(talent.Tab) >= (talent.Tier - 1) * _pointsPerTier)
					return talent;
			}
			return null;
		}
	}
}
