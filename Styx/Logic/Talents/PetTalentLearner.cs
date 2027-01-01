using Styx.Combat.CombatRoutine;
using Styx.Helpers;
using Styx.WoWInternals;
using Styx.WoWInternals.WoWObjects;

namespace Styx.Logic.Talents
{
	/// <summary>Spends the talent points of the hunter pet, on the build of its tree.</summary>
	internal sealed class PetTalentLearner
	{
		private const int FirstPetTalentLevel = 20;
		private const int MaxAttempts = 5;

		private readonly WaitTimer _timer = WaitTimer.FiveSeconds;
		private (ulong Pet, int Points) _last;
		private int _attempts;

		public void Reset()
		{
			_attempts = 0;
		}

		public void Pulse()
		{
			LocalPlayer? me = StyxWoW.Me;
			if (!_timer.IsFinished || me == null || me.Class != WoWClass.Hunter || me.Level < FirstPetTalentLevel ||
				me.Combat || me.Dead || me.IsGhost || !me.GotAlivePet)
				return;
			_timer.Reset();

			TalentState? state = TalentState.ReadPet();
			if (state == null || state.UnspentPoints == 0)
				return;

			TalentBuild? build = TalentBuilds.ForPet(state.Layout);
			TalentInfo? talent = build == null ? null : state.NextTalent(build);
			if (talent == null)
				return;

			var now = (me.Pet?.Guid ?? 0, state.UnspentPoints);
			_attempts = now == _last ? _attempts + 1 : 1;
			_last = now;
			if (_attempts > MaxAttempts)
				return;

			string name = Lua.GetReturnVal<string>(
				$"LearnTalent(1, {talent.Index}, true, 1) return (GetTalentInfo(1, {talent.Index}, false, true, 1))", 0);
			if (_attempts == 1)
				Logging.Write("[Talents] {0} pet: learning {1} ({2})", build!.Name, name, talent.Rank + 1);
		}
	}
}
