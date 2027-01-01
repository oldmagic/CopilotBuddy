using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using Styx.Helpers;
using Styx.WoWInternals;
using Styx.WoWInternals.WoWObjects;

namespace Styx.Logic.Talents
{
	/// <summary>Puts the glyphs of a build that are in the bags into the free sockets. Used sockets are left alone.</summary>
	internal sealed class GlyphLearner
	{
		private const int FirstGlyphLevel = 15;
		private const int MaxAttempts = 3;

		private readonly WaitTimer _timer = WaitTimer.TenSeconds;
		private readonly Dictionary<uint, int> _attempts = new Dictionary<uint, int>();

		public void Reset()
		{
			_attempts.Clear();
		}

		public void Pulse(TalentBuild build)
		{
			LocalPlayer? me = StyxWoW.Me;
			if (!_timer.IsFinished || me == null || me.Level < FirstGlyphLevel || me.Combat || me.Dead || me.IsGhost ||
				me.IsMoving || me.IsCasting || me.Mounted)
				return;
			_timer.Reset();

			HashSet<uint> carried = me.BagItems.Select(i => i.Entry).ToHashSet();
			TalentGlyph? glyph = build.Glyphs.FirstOrDefault(g => carried.Contains(g.Item) && _attempts.GetValueOrDefault(g.Item) < MaxAttempts);
			if (glyph == null)
				return;

			_attempts[glyph.Item] = _attempts.GetValueOrDefault(glyph.Item) + 1;
			string name = Lua.GetReturnVal<string>(GetScript(glyph), 0);
			if (!string.IsNullOrEmpty(name))
				Logging.Write("[Talents] {0}: using {1}", build.Name, name);
		}

		internal static string GetScript(TalentGlyph glyph) => string.Format(CultureInfo.InvariantCulture,
			"for s = 1, 6 do local enabled, kind, spell = GetGlyphSocketInfo(s) " +
			"if enabled and kind == {1} and not spell then " +
			"local name = GetItemInfo({0}) if not name then return '' end " +
			"UseItemByName(name) " +
			"if SpellIsTargeting() then " +
			"if GlyphMatchesSocket(s) then PlaceGlyphInSocket(s) return name end " +
			"SpellStopTargeting() end return '' end end return ''", glyph.Item, glyph.IsMinor ? 2 : 1);
	}
}
