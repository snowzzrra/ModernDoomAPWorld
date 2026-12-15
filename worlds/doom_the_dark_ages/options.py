from dataclasses import dataclass

from Options import Choice, DeathLink, OptionGroup, PerGameCommonOptions, Range, Toggle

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


class LogicDifficulty(Choice):
    """Combat Rating required for Slayer chapter clears and the Hebeth commander.

    Starting gear scores 15. Standard expects 15 for Khalim and 19 for Hebeth.
    Add 4 for non-starting chapters. Relaxed adds 8. Expert skips the rating check.
    This changes item placement. Choose your gameplay difficulty in the game.
    """
    display_name = "Logic Difficulty"
    option_expert = 0
    option_standard = 1
    option_relaxed = 2
    default = option_standard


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
    death_link: DarkAgesDeathLink
    death_link_mode: DeathLinkMode


option_groups = [
    OptionGroup("Campaign", [LogicDifficulty, ChapterOrder, ChapterCount, StartingChapters, GoalChapterAsItem]),
    OptionGroup("Multiworld", [DarkAgesDeathLink, DeathLinkMode]),
]
option_presets = {
    "Story Order": {"chapter_order": "linear"},
    "Shuffled Route": {"chapter_order": "random_order"},
    "Open Campaign": {"chapter_order": "chapter_access", "starting_chapters": 2, "goal_chapter_as_item": True},
}
