using System.Linq;
using Bots.Quest;
using Styx.Helpers;
using Styx.Logic.Inventory;
using Styx.Logic.Profiles;
using Styx.Plugins;

namespace Styx.Logic.Talents
{
	/// <summary>The specialization chosen for the quest bot: its talents, glyphs, class training and gear.</summary>
	public static class SpecializationManager
	{
		private const string GearPlugin = "AutoEquip2";
		private const float TrainerDistancePerLevel = 500f;

		private static readonly TalentLearner Learner = new TalentLearner();
		private static readonly PetTalentLearner PetLearner = new PetTalentLearner();
		private static readonly GlyphLearner GlyphLearner = new GlyphLearner();
		private static readonly WaitTimer TrainerTimer = WaitTimer.ThirtySeconds;
		private static bool _trainerInReach;

		public static TalentBuild? Selected
		{
			get
			{
				int tab = CharacterSettings.Instance?.Specialization ?? 0;
				return tab == 0 || StyxWoW.Me == null ? null : TalentBuilds.Get(StyxWoW.Me.Class, tab);
			}
		}

		/// <summary>True when the quest bot spends the talent points, a talent plugin has to leave them alone then.</summary>
		public static bool IsActive => BotManager.Current is QuestBot && Selected != null;

		public static void Select(int tab)
		{
			CharacterSettings.Instance.Specialization = tab;
			CharacterSettings.Instance.SpecializationTrainedLevel = 0;
			CharacterSettings.Instance.SpellsLearnedOnLevelUp = false;
			WeightSetEx.ClearCurrentWeightSet();
			Logging.Write("[Talents] Specialization: {0}", Selected?.Name ?? "none, talents are not touched");
			if (Selected != null)
				EnableGearPlugin();
			CharacterSettings.Instance.Save();
		}

		private static void EnableGearPlugin()
		{
			PluginContainer? plugin = PluginManager.Plugins?.FirstOrDefault(p => p.Name == GearPlugin);
			if (plugin == null)
			{
				Logging.Write("[Talents] The plugin {0} is missing, gear is not equipped for the specialization.", GearPlugin);
			}
			else if (!plugin.Enabled)
			{
				plugin.Enabled = true;
				Logging.Write("[Talents] Enabled the plugin {0}, it equips gear for the specialization.", GearPlugin);
			}
		}

		/// <summary>
		/// True when new spells wait at a class trainer: after a specialization is chosen and on every second level.
		/// The longer the last visit is ago, the farther the trainer may be.
		/// </summary>
		public static bool NeedsTraining()
		{
			if (!IsActive || CharacterSettings.Instance.SpellsLearnedOnLevelUp)
				return false;

			int trained = CharacterSettings.Instance.SpecializationTrainedLevel;
			int level = StyxWoW.Me.Level;
			if (level / 2 <= trained / 2)
				return false;

			if (TrainerTimer.IsFinished)
			{
				TrainerTimer.Reset();
				Vendor? trainer = ProfileManager.CurrentProfile?.VendorManager?.GetClosestVendor(Vendor.VendorType.Train);
				_trainerInReach = trainer != null &&
					StyxWoW.Me.Location.Distance(trainer.Location) <= (level - trained) * TrainerDistancePerLevel;
			}
			return _trainerInReach;
		}

		internal static void OnTrained(bool nothingToLearn)
		{
			if (Selected == null)
				return;
			_trainerInReach = false;
			int level = StyxWoW.Me.Level;
			int trained = CharacterSettings.Instance.SpecializationTrainedLevel;
			if (nothingToLearn && trained > 0 && level / 2 > trained / 2)
			{
				CharacterSettings.Instance.SpellsLearnedOnLevelUp = true;
				Logging.Write("[Talents] The trainer has nothing new since level {0}, this server teaches spells on level up. The bot does not visit trainers anymore.", trained);
			}
			CharacterSettings.Instance.SpecializationTrainedLevel = level;
			CharacterSettings.Instance.Save();
		}

		internal static void Start()
		{
			Learner.Reset();
			PetLearner.Reset();
			GlyphLearner.Reset();
			_trainerInReach = false;
		}

		internal static void Pulse()
		{
			TalentBuild? build = Selected;
			if (build == null)
				return;
			Learner.Pulse(build);
			PetLearner.Pulse();
			GlyphLearner.Pulse(build);
		}
	}
}
