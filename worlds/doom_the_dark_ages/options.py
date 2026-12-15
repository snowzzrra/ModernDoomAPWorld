from dataclasses import dataclass

from Options import Choice, DeathLink, OptionDict, OptionError, OptionGroup, OptionSet, PerGameCommonOptions, Range, Toggle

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
    Values above the number of published chapters include everything available."""
    display_name = "Chapter Count"
    range_start = 2
    range_end = len(catalog.campaign["chapters"])
    default = range_end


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


class SplitShieldSawCapabilities(Toggle):
    """Shuffle Shield Block, Shield Parry and Shield Throw Damage as separate items.
    When disabled, you start with all three. Environmental uses are always available."""
    display_name = "Split Shield Saw Capabilities"


class AddSecretKeysToPool(Toggle):
    """Shuffle Secret Keys and turn their pickups into checks.
    When disabled, pick up each key in its usual spot to open the local secret door."""
    display_name = "Add Secret Keys to Pool"


class LogicDifficulty(Choice):
    """Combat Rating required for Slayer chapter clears and the Hebeth commander.

    Starting gear scores 23, or 15 with Split Shield Saw Capabilities.
    Standard expects 15 for Khalim and 19 for Hebeth.
    Add 4 for non-starting chapters. Relaxed adds 8. Expert skips the rating check.
    This changes item placement. Choose your gameplay difficulty in the game.
    """
    display_name = "Logic Difficulty"
    option_expert = 0
    option_standard = 1
    option_relaxed = 2
    default = option_standard


class TrapPercentage(Range):
    """Percentage of extra rewards replaced by traps, rounded down. Zero gives only consumables."""
    display_name = "Trap Percentage"
    range_start = 0
    range_end = 100
    default = 10


class EnabledTraps(OptionSet):
    """Choose enemies and ammo drains. An empty list gives only consumables."""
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
    """Override individual consumable weights. Higher values are more common. Zero excludes an item."""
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


@dataclass
class DarkAgesOptions(PerGameCommonOptions):
    logic_difficulty: LogicDifficulty
    chapter_order: ChapterOrder
    chapter_count: ChapterCount
    starting_chapters: StartingChapters
    goal_chapter_as_item: GoalChapterAsItem
    split_shield_saw_capabilities: SplitShieldSawCapabilities
    add_secret_keys_to_pool: AddSecretKeysToPool
    filler_weights: FillerWeights
    trap_percentage: TrapPercentage
    enabled_traps: EnabledTraps
    trap_weights: TrapWeights
    death_link: DarkAgesDeathLink
    death_link_mode: DeathLinkMode


option_groups = [
    OptionGroup("Campaign", [LogicDifficulty, ChapterOrder, ChapterCount, StartingChapters, GoalChapterAsItem]),
    OptionGroup("Equipment", [SplitShieldSawCapabilities, AddSecretKeysToPool]),
    OptionGroup("Items and Traps", [FillerWeights, TrapPercentage, EnabledTraps, TrapWeights]),
    OptionGroup("Multiworld", [DarkAgesDeathLink, DeathLinkMode]),
]
option_presets = {
    "Story Order": {"chapter_order": "linear"},
    "Shuffled Route": {"chapter_order": "random_order"},
    "Open Campaign": {"chapter_order": "chapter_access", "starting_chapters": 2, "goal_chapter_as_item": True},
}
