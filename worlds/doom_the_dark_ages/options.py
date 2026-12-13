import inspect
import json
from dataclasses import dataclass
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from Options import (Choice, DeathLink, Option, OptionGroup, PerGameCommonOptions, Range, Toggle,
                     get_option_groups)
from worlds.Files import APWorldContainer

from . import catalog


class ChapterOrder(Choice):
    """Linear follows the story. Random Order shuffles the route. In either mode, finish a chapter to open the next.
    Chapter Access opens individual chapters with items. The goal is always the last published chapter."""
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
    """In Chapter Access, start with this many non-goal chapters, up to the number included."""
    display_name = "Starting Chapters"
    range_start = 1
    range_end = 3
    default = 1


class GoalChapterAsItem(Toggle):
    """In Chapter Access, find the goal's Access item to enter it.
    If disabled, finish all other included chapters to open the goal."""
    display_name = "Goal Chapter as Item"


class DarkAgesDeathLink(DeathLink):
    """Share deaths with other DeathLink players on normal campaign difficulties.
    Unavailable on Pandemonium and Ultra-Nightmare."""
    display_name = "DeathLink"


class DeathLinkMode(Choice):
    """Soft lets a Life Sigil save you from an incoming death. Hardcore bypasses Life Sigils."""
    display_name = "DeathLink Mode"
    option_soft = 0
    option_hardcore = 1
    default = option_soft


@dataclass
class DarkAgesOptions(PerGameCommonOptions):
    chapter_order: ChapterOrder
    chapter_count: ChapterCount
    starting_chapters: StartingChapters
    goal_chapter_as_item: GoalChapterAsItem
    death_link: DarkAgesDeathLink
    death_link_mode: DeathLinkMode


option_groups = [
    OptionGroup("Campaign", [ChapterOrder, ChapterCount, StartingChapters, GoalChapterAsItem]),
    OptionGroup("Multiworld", [DarkAgesDeathLink, DeathLinkMode]),
]
presets = {
    "Story Order": {"chapter_order": "linear"},
    "Shuffled Route": {"chapter_order": "random_order"},
    "Open Campaign": {"chapter_order": "chapter_access", "starting_chapters": 2, "goal_chapter_as_item": True},
}


def describe(option: type[Option]) -> dict:
    data = {"name": option.display_name, "description": inspect.getdoc(option), "default": option.default}
    if issubclass(option, Toggle):
        data.update(type="toggle", default=bool(option.default))
    elif issubclass(option, Choice):
        data.update(type="choice", choices=list(option.name_lookup.values()), default=option.name_lookup[option.default])
    elif issubclass(option, Range):
        data.update(type="range", min=option.range_start, max=option.range_end)
        if names := getattr(option, "special_range_names", None):
            data["aliases"] = names
    elif isinstance(option.default, dict):
        data.update(type="mapping")
    else:
        data.update(type="list", default=list(option.default))
    return data


def launcher_options() -> dict:
    from . import DoomTheDarkAgesWorld

    groups: dict[str, dict] = {"Campaign": {}, "Multiworld": {}, "Advanced": {}}
    for group, options in get_option_groups(DoomTheDarkAgesWorld).items():
        target = groups.get(group, groups["Advanced"])
        target.update((key, describe(option)) for key, option in options.items())
    return {"game": DoomTheDarkAgesWorld.game, "groups": groups, "presets": presets}


def build_apworld(output: str = "build/apworlds") -> Path:
    from . import DoomTheDarkAgesWorld

    folder = Path(__file__).parent
    path = Path(output) / (folder.name + ".apworld")
    path.parent.mkdir(parents=True, exist_ok=True)
    container = APWorldContainer(str(path))
    container.game = DoomTheDarkAgesWorld.game
    manifest = {**DoomTheDarkAgesWorld.manifest, **container.get_manifest()}
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for source in [*folder.glob("*.py"), folder / "catalog.json", *folder.glob("docs/*.md")]:
            archive.write(source, source.relative_to(folder.parent))
        archive.writestr(f"{folder.name}/archipelago.json", json.dumps(manifest))
        archive.writestr(f"{folder.name}/options.json", json.dumps(launcher_options(), ensure_ascii=False))
    return path
