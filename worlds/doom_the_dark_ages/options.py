from dataclasses import dataclass

from Options import (Choice, DeathLink, DefaultOnToggle, OptionDict, OptionError, OptionGroup, OptionSet,
                     PerGameCommonOptions, Range, Toggle)

from . import catalog


class ChapterOrder(Choice):
    """The last published chapter is the goal.

    - **Linear** follows the story. Finish each chapter to open the next.
    - **Chapter Access** unlocks individual chapters with items.
    - **Random Order** shuffles the route. Finish each chapter to open the next.
    """
    display_name = "Chapter Order"
    option_linear = 0
    option_chapter_access = 1
    option_random_order = 2
    default = option_random_order


class ChapterCount(Range):
    """Total chapters including the goal and a chapter with a Sentinel Shrine.
    The count adjusts to fit your pool, required chapters and the Shrine."""
    display_name = "Chapter Count"
    range_start = 2
    range_end = len(catalog.campaign["chapters"])
    default = range_end


class ChapterPool(OptionSet):
    """List eligible chapters by name or number. Leave a chapter out to exclude it.
    Include Hebeth for the Shrine. The goal, Barrier Core, is always included."""
    display_name = "Chapter Pool"
    valid_keys = tuple(ch["name"] for ch in catalog.chapters)
    default = valid_keys

    def __init__(self, value, random_str=None):
        names = {str(ch["number"]): ch["name"] for ch in catalog.chapters}
        super().__init__({names.get(str(key), str(key)) for key in value}, random_str)


class RequiredChapters(ChapterPool):
    """Always play these chapters from Chapter Pool, even if that raises Chapter Count."""
    display_name = "Required Chapters"
    default = ()


class RouteBalance(Toggle):
    """In Random Order, space out vehicle and long chapters when the route allows it."""
    display_name = "Route Balance"


class StartingChapters(Range):
    """In Chapter Access, open up to this many chapters at the start. The goal stays locked."""
    display_name = "Starting Chapters"
    range_start = 1
    range_end = 3
    default = 1


class GoalChapterAsItem(Toggle):
    """In Chapter Access, find the goal's Access item to enter it.
    If disabled, finish all other included chapters to open the goal."""
    display_name = "Goal Chapter as Item"


class _StartingChoice(Choice):
    option_random_start = 0
    default = option_random_start

    @classmethod
    def from_text(cls, text: str):
        if text.lower() == "random":
            return cls(cls.default)
        return super().from_text(text)

    @classmethod
    def get_option_name(cls, value: int) -> str:
        return "Random" if value == cls.default else super().get_option_name(value)


class StartingWeaponClass(_StartingChoice):
    """Start with the first weapon of this class. Random chooses a class from the seed.
    The BFC is never a starting class."""
    display_name = "Starting Weapon Class"
    option_shotgun = 1
    option_railspike = 2
    option_plasma_rifle = 3
    alias_plasma = option_plasma_rifle
    option_skullcrusher = 4
    option_launcher = 5
    option_reanimator = 6
    alias_chainshot = option_reanimator


class StartingMelee(_StartingChoice):
    """Choose your melee weapon or let the seed pick one."""
    display_name = "Starting Melee"
    option_power_gauntlet = 1
    option_flail = 2
    option_dreadmace = 3


class FirstBuild(Toggle):
    """Favor an upgrade for your starting weapon or melee in the first reachable checks across the room."""
    display_name = "First Build"


class EarlyShieldBlock(Toggle):
    """With split shield abilities, favor Shield Block in the first reachable checks across the room."""
    display_name = "Early Shield Block"


class SplitShieldSawCapabilities(Toggle):
    """Shuffle Shield Block, Shield Parry and Shield Throw Damage as separate items.
    When disabled, you start with all three. Environmental uses are always available."""
    display_name = "Split Shield Saw Capabilities"


class AddSecretKeysToPool(Toggle):
    """Shuffle Secret Keys and turn their pickups into checks.
    When disabled, pick up each key in its usual spot to open the local secret door."""
    display_name = "Add Secret Keys to Pool"


class GoldPileChecks(Choice):
    """Grouped sends one check after you collect every small Gold pile in an area.
    Individual sends one per pile. Medium piles and chests always count separately."""
    display_name = "Gold Pile Checks"
    option_grouped = 0
    option_individual = 1
    default = option_grouped


class LogicDifficulty(Choice):
    """This only sets how much gear the randomizer expects for each Slayer chapter and the Hebeth Commander.
    Easier settings expect more gear. Nightmare requires only the essentials.
    Choose your actual difficulty in the game and customize it at any time.
    """
    display_name = "Intended Logic Difficulty"
    # keep numeric YAML values tied to the same equipment requirements
    option_aspiring_slayer = 2
    option_hurt_me_plenty = 3
    option_ultra_violence = 1
    option_nightmare = 0
    default = option_ultra_violence

    @classmethod
    def get_option_name(cls, value: int) -> str:
        return "Ultra-Violence" if value == cls.option_ultra_violence else super().get_option_name(value)

    @classmethod
    def from_text(cls, text: str):
        return super().from_text(text.strip().replace(" ", "_").replace("-", "_"))


class MaxLifeSigils(Range):
    """Maximum number of Life Sigils you can carry. Set to 3 for the vanilla limit."""
    display_name = "Max Life Sigils"
    range_start = 3
    range_end = 99
    default = 99


class ResourceProfile(Choice):
    """Lean favors small refills and Adaptive Ammo Cache. Generous favors large refills,
    power-ups and extra lives. Filler Weights override individual weights."""
    display_name = "Resource Profile"
    option_lean = 0
    option_balanced = 1
    option_generous = 2
    default = option_balanced


class CurrencyDistribution(Choice):
    """Split packs of 15 Rubies into three of 5, then one 2500 Gold into five of 500
    when space allows. Balanced and Scattered split more packs than Concentrated."""
    display_name = "Currency Distribution"
    option_concentrated = 0
    option_balanced = 1
    option_scattered = 2
    default = option_concentrated


class ExtraResources(Range):
    """Extra Gold, Rubies and Wraithstones as a percentage of all Shrine costs.
    Zero funds every purchase once. 100 doubles the budget. Each currency rounds up
    to a full pack (25 Gold, 1 Ruby or 1 Wraithstone). Starting funds count toward the total.
    Extra packs replace filler. Tight pools use larger packs and start with any overflow.
    Random Gold fillers are separate and only appear between 1% and 99%."""
    display_name = "Extra Resources"
    range_start = 0
    range_end = 100
    default = 20


class UsefulShrineRewards(Range):
    """Percentage of Shrine purchases reserved for useful or progression items, rounded up."""
    display_name = "Useful Shrine Rewards"
    range_start = 0
    range_end = 100
    default = 75


class UsefulMasteryRewards(UsefulShrineRewards):
    """Percentage of Mastery Challenges reserved for useful or progression items, rounded up."""
    display_name = "Useful Mastery Rewards"
    default = 50


class MasteryRequirements(Choice):
    """Choose how many repetitions a Weapon Mastery Challenge needs. Fractions round up."""
    display_name = "Mastery Requirements"
    option_original = 0
    option_half = 1
    option_quarter = 2
    default = option_original


class MasteryProgression(DefaultOnToggle):
    """Allow progression items on Weapon Mastery Challenges. Turning this off keeps the checks."""
    display_name = "Mastery Progression"


class MissionChallengeProgression(DefaultOnToggle):
    """Allow progression items on Mission Challenges. These start in chapter 4."""
    display_name = "Mission Challenge Progression"


class TrapPercentage(Range):
    """Percentage of spare checks reserved for traps before Extra Resources, rounded down."""
    display_name = "Trap Percentage"
    range_start = 0
    range_end = 100
    default = 10


class TrapSafety(DefaultOnToggle):
    """Hold traps for combat on stable ground outside boss fights."""
    display_name = "Trap Safety"


class EnabledTraps(OptionSet):
    """Choose which traps can appear. An empty list gives only consumables."""
    display_name = "Enabled Traps"
    valid_keys = catalog.traps
    default = catalog.traps


class _Weights(OptionDict):
    def __init__(self, value: dict[str, int]):
        for name, weight in value.items():
            if name not in self.valid_keys or type(weight) is not int or not 0 <= weight <= 10000:
                raise OptionError(f"Invalid {self.display_name} entry {name!r} = {weight!r}. "
                                  "Use a listed item and an integer from 0 to 10000.")
        super().__init__(value)


class FillerWeights(_Weights):
    """Override consumable weights by item name, e.g. Adaptive Ammo Cache.
    Use 0 to exclude an item or 1 to 10000 to adjust its frequency."""
    display_name = "Filler Weights"
    valid_keys = frozenset(catalog.fillers)


class TrapWeights(_Weights):
    """Set relative weights for enabled traps. Unspecified traps weigh 1. Zero excludes a trap."""
    display_name = "Trap Weights"
    valid_keys = catalog.traps


class DarkAgesDeathLink(DeathLink):
    """Share deaths with other DeathLink players while controlling the Slayer on a standard difficulty."""
    display_name = "DeathLink"


class DeathLinkMode(Choice):
    """Soft lets a Life Sigil save you from an incoming death. Hardcore bypasses Life Sigils."""
    display_name = "DeathLink Mode"
    option_soft = 0
    option_hardcore = 1
    default = option_soft


class DeathsBeforeSending(Range):
    """How many times you must die to send a DeathLink.
    Change this during play with /deaths_before_sending N in the client."""
    display_name = "Deaths Before Sending"
    range_start = 1
    range_end = 99
    default = 1


@dataclass
class DarkAgesOptions(PerGameCommonOptions):
    logic_difficulty: LogicDifficulty
    chapter_order: ChapterOrder
    chapter_count: ChapterCount
    chapter_pool: ChapterPool
    required_chapters: RequiredChapters
    route_balance: RouteBalance
    starting_chapters: StartingChapters
    goal_chapter_as_item: GoalChapterAsItem
    starting_weapon_class: StartingWeaponClass
    starting_melee: StartingMelee
    first_build: FirstBuild
    split_shield_saw_capabilities: SplitShieldSawCapabilities
    early_shield_block: EarlyShieldBlock
    add_secret_keys_to_pool: AddSecretKeysToPool
    gold_pile_checks: GoldPileChecks
    currency_distribution: CurrencyDistribution
    extra_resources: ExtraResources
    useful_shrine_rewards: UsefulShrineRewards
    useful_mastery_rewards: UsefulMasteryRewards
    mastery_requirements: MasteryRequirements
    mastery_progression: MasteryProgression
    mission_challenge_progression: MissionChallengeProgression
    max_life_sigils: MaxLifeSigils
    resource_profile: ResourceProfile
    filler_weights: FillerWeights
    trap_percentage: TrapPercentage
    trap_safety: TrapSafety
    enabled_traps: EnabledTraps
    trap_weights: TrapWeights
    death_link: DarkAgesDeathLink
    death_link_mode: DeathLinkMode
    deaths_before_sending: DeathsBeforeSending


option_groups = [
    OptionGroup("Campaign", [LogicDifficulty, ChapterOrder, ChapterCount, ChapterPool, RequiredChapters,
                             RouteBalance, StartingChapters, GoalChapterAsItem]),
    OptionGroup("Equipment", [StartingWeaponClass, StartingMelee, FirstBuild, SplitShieldSawCapabilities,
                              EarlyShieldBlock, AddSecretKeysToPool]),
    OptionGroup("Shrine and Challenges", [GoldPileChecks, CurrencyDistribution, ExtraResources, UsefulShrineRewards,
                                          UsefulMasteryRewards, MasteryRequirements, MasteryProgression,
                                          MissionChallengeProgression]),
    OptionGroup("Items and Traps", [MaxLifeSigils, ResourceProfile, FillerWeights, TrapPercentage, TrapSafety,
                                    EnabledTraps, TrapWeights]),
    OptionGroup("Multiworld", [DarkAgesDeathLink, DeathLinkMode, DeathsBeforeSending]),
]
option_presets = {
    "Story Order": {"chapter_order": "linear"},
    "Shuffled Route": {"chapter_order": "random_order"},
    "Open Campaign": {"chapter_order": "chapter_access", "starting_chapters": 2, "goal_chapter_as_item": True},
}
