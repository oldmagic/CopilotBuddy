using System;
using System.Drawing;
using Styx.Helpers;
using Styx.WoWInternals;
using Styx.WoWInternals.WoWObjects;

namespace Styx.Logic.Talents
{
	/// <summary>Spends the free talent points on a build, one point a second while out of combat.</summary>
	public sealed class TalentLearner
	{
		private const int FirstTalentLevel = 10;
		private const int MaxAttempts = 5;

		private readonly WaitTimer _timer = WaitTimer.OneSecond;
		private TalentBuild? _build;
		private uint _idleAtPoints;
		private uint _lastPoints;
		private int _attempts;

		public void Reset()
		{
			_build = null;
		}

		public void Pulse(TalentBuild build)
		{
			LocalPlayer? me = StyxWoW.Me;
			if (!_timer.IsFinished || me == null || me.Level < FirstTalentLevel || me.Combat || me.Dead || me.IsGhost)
				return;
			_timer.Reset();

			if (_build != build)
			{
				_build = build;
				_idleAtPoints = 0;
				_lastPoints = 0;
			}

			uint points = me.CharacterPoints;
			if (points == 0)
				_idleAtPoints = 0;
			if (points == _idleAtPoints)
				return;

			TalentState? state = TalentState.Read();
			if (state == null || state.UnspentPoints == 0)
				return;

			if (state.ConflictsWith(build))
			{
				_idleAtPoints = points;
				Logging.Write(Color.Red, "[Talents] Most of your talent points are in another tree than {0}. Reset your talents at a class trainer, the bot then learns {0}.", build.Name);
				return;
			}

			TalentInfo? talent = state.NextTalent(build);
			if (talent == null)
			{
				_idleAtPoints = points;
				Logging.Write("[Talents] The {0} build has nothing to learn with the {1} free points.", build.Name, points);
				return;
			}

			_attempts = points == _lastPoints ? _attempts + 1 : 1;
			_lastPoints = points;
			if (_attempts > MaxAttempts)
			{
				_idleAtPoints = points;
				Logging.Write(Color.Red, "[Talents] The server did not accept the talent in tree {0}, tier {1}, column {2}.", talent.Tab, talent.Tier, talent.Column);
				return;
			}

			string name = Lua.GetReturnVal<string>(
				$"LearnTalent({talent.Tab}, {talent.Index}) return (GetTalentInfo({talent.Tab}, {talent.Index}))", 0);
			if (_attempts == 1)
				Logging.Write("[Talents] {0}: learning {1} ({2})", build.Name, name, talent.Rank + 1);
		}
	}
}
