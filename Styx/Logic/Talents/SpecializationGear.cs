using System.Collections.Generic;
using System.Linq;
using Styx.Combat.CombatRoutine;
using Styx.Logic.Combat;
using Styx.Logic.Inventory;
using Styx.WoWInternals.WoWObjects;

namespace Styx.Logic.Talents
{
	public enum SpecWeaponStyle
	{
		OneHanderAndShield,
		DualWield,
		TwoHander,
		/// <summary>A staff, or a one-hander with an off-hand item.</summary>
		Caster
	}

	/// <summary>The weapons the chosen specialization fights with.</summary>
	public static class SpecializationGear
	{
		private const int DualWieldSpell = 674;

		public static bool CanDualWield => SpellManager.HasSpell(DualWieldSpell);

		public static bool HasTitansGrip => StyxWoW.Me.Class == WoWClass.Warrior &&
			TalentState.Read()?.Talents.Any(t => t.Tab == 2 && t.Tier == 11 && t.Column == 2 && t.Rank > 0) == true;

		/// <summary>Mutilate and Backstab only work with daggers.</summary>
		public static bool DaggersOnly => StyxWoW.Me.Class == WoWClass.Rogue && SpecializationManager.Selected?.Tab == 1;

		public static SpecWeaponStyle WeaponStyle => GetWeaponStyle(StyxWoW.Me.Class, SpecializationManager.Selected?.Tab ?? 1, CanDualWield);

		internal static SpecWeaponStyle GetWeaponStyle(WoWClass wowClass, int tab, bool canDualWield)
		{
			switch (wowClass)
			{
				case WoWClass.Rogue:
					return SpecWeaponStyle.DualWield;
				case WoWClass.DeathKnight when tab == 2 && canDualWield:
				case WoWClass.Shaman when tab == 2 && canDualWield:
					return SpecWeaponStyle.DualWield;
				case WoWClass.Warrior when tab == 3:
				case WoWClass.Paladin when tab != 3:
				case WoWClass.Shaman when tab != 2:
					return SpecWeaponStyle.OneHanderAndShield;
				case WoWClass.Priest:
				case WoWClass.Mage:
				case WoWClass.Warlock:
				case WoWClass.Druid when tab != 2:
					return SpecWeaponStyle.Caster;
				default:
					return SpecWeaponStyle.TwoHander;
			}
		}

		public static bool Suits(ItemInfo item)
		{
			if (item.ItemClass == WoWItemClass.Weapon && DaggersOnly && IsMeleeWeapon(item.InventoryType) &&
				item.WeaponClass != WoWItemWeaponClass.Dagger)
				return false;
			return Suits(WeaponStyle, CanDualWield, item.InventoryType);
		}

		internal static bool Suits(SpecWeaponStyle style, bool canDualWield, InventoryType type)
		{
			switch (type)
			{
				case InventoryType.TwoHandWeapon:
					return style == SpecWeaponStyle.TwoHander || style == SpecWeaponStyle.Caster;
				case InventoryType.Weapon:
				case InventoryType.WeaponMainHand:
					return style != SpecWeaponStyle.TwoHander;
				case InventoryType.WeaponOffHand:
					return style == SpecWeaponStyle.DualWield && canDualWield;
				case InventoryType.Shield:
					return style == SpecWeaponStyle.OneHanderAndShield;
				case InventoryType.Holdable:
					return style == SpecWeaponStyle.Caster;
				default:
					return true;
			}
		}

		/// <summary>How much better the item is than what it would replace, 0 or less when it is no upgrade.</summary>
		public static float GetUpgrade(WeightSetEx weights, ItemInfo item, float score)
		{
			if (!Suits(item))
				return 0f;

			List<InventorySlot> slots = InventoryManager.GetInventorySlotsByEquipSlot(item.InventoryType);
			if (item.InventoryType == InventoryType.Weapon && (WeaponStyle != SpecWeaponStyle.DualWield || !CanDualWield))
				slots.Remove(InventorySlot.SecondaryHandSlot);
			if (slots.Count == 0)
				return 0f;

			WoWItem[] equipped = StyxWoW.Me.Inventory.Equipped.Items;
			float Worn(InventorySlot slot)
			{
				WoWItem worn = equipped[(int)slot - 1];
				return worn?.ItemInfo == null || !Suits(worn.ItemInfo) ? 0f : weights.EvaluateItem(worn);
			}

			if (item.InventoryType == InventoryType.TwoHandWeapon && slots.Count == 1)
				return score - Worn(InventorySlot.MainHandSlot) - Worn(InventorySlot.SecondaryHandSlot);
			if (item.InventoryType == InventoryType.Holdable &&
				equipped[(int)InventorySlot.MainHandSlot - 1]?.ItemInfo?.InventoryType == InventoryType.TwoHandWeapon)
				return 0f;
			return score - slots.Min(Worn);
		}

		private static bool IsMeleeWeapon(InventoryType type) =>
			type == InventoryType.Weapon || type == InventoryType.WeaponMainHand ||
			type == InventoryType.WeaponOffHand || type == InventoryType.TwoHandWeapon;
	}
}
