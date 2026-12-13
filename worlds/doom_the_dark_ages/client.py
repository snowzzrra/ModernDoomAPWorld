import asyncio
import json
import os
import re
import subprocess
import tempfile
import time
from argparse import Namespace
from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path
from urllib.parse import urlsplit

import colorama

import Utils
from CommonClient import ClientCommandProcessor, CommonContext, get_base_parser, gui_enabled, handle_url_arg, logger

from . import CLIENT_NAME
from .catalog import GAME

APP_ID = "3017860"
STEAM_URI = f"steam://rungameid/{APP_ID}"
REQUEST_LIFETIME = 300


def steam_roots() -> Iterator[Path]:
    if Utils.is_windows:
        import winreg

        for hive, key, value in (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
        ):
            with suppress(OSError), winreg.OpenKey(hive, key) as handle:
                yield Path(winreg.QueryValueEx(handle, value)[0])
        for key in ("ProgramFiles(x86)", "ProgramFiles"):
            if key in os.environ:
                yield Path(os.environ[key]) / "Steam"
    elif Utils.is_linux:
        home = Path.home()
        yield home / ".steam/steam"
        yield home / ".steam/root"
        yield Path(os.environ.get("XDG_DATA_HOME", home / ".local/share")) / "Steam"
    else:
        raise ValueError("This client supports Steam on Windows and Linux.")


def steam_libraries() -> Iterator[Path]:
    for root in steam_roots():
        yield root / "steamapps"
        for folder in ("steamapps", "config"):
            try:
                libraries = (root / folder / "libraryfolders.vdf").read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                continue
            for path in re.findall(r'^\s*"(?:path|\d+)"\s+"([^"]+)"', libraries, re.MULTILINE | re.IGNORECASE):
                library = Path(path.replace("\\\\", "\\"))
                if library.is_absolute():
                    yield library / "steamapps"


def connection_path() -> Path:
    for library in steam_libraries():
        manifest = library / f"appmanifest_{APP_ID}.acf"
        try:
            data = manifest.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        folder = re.search(r'"installdir"\s+"([^"/\\]+)"', data, re.IGNORECASE)
        if not folder or not (library / "common" / folder[1] / "DOOMTheDarkAges.exe").is_file():
            continue
        if Utils.is_windows:
            if not os.environ.get("LOCALAPPDATA"):
                raise ValueError("Couldn't find your Windows Local AppData folder.")
            local = Path(os.environ["LOCALAPPDATA"])
        else:
            prefix = library / "compatdata" / APP_ID
            local = prefix / "pfx/drive_c/users/steamuser/AppData/Local"
            if not local.is_dir():
                raise ValueError("Start the game once in Steam to create its Proton profile, then try again.")
        return local / "TheDarkArchipelago" / "connection.json"
    raise ValueError("Couldn't find DOOM: The Dark Ages. Check the installation in Steam.")


def server_url(address: str) -> str:
    address = address.strip()
    error = "Enter a server as host:port, wss://host:port or ws://host:port."
    try:
        url = urlsplit(address if "://" in address else f"wss://{address}")
        port = url.port
    except ValueError:
        raise ValueError(error) from None
    if (
        url.scheme not in {"wss", "ws"} or not url.hostname or port == 0 or url.netloc.endswith(":")
        or url.path not in ("", "/") or re.search(r"[\s@\\?#%]", address)
    ):
        raise ValueError(error)
    host = f"[{url.hostname}]" if ":" in url.hostname else url.hostname
    return f"{url.scheme}://{host}:{port or 38281}"


def write_json(path: Path, data: object) -> os.stat_result:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    pending = Path(temp.name)
    try:
        with temp:
            temp.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))
        identity = pending.stat()
        pending.replace(path)
        return identity
    finally:
        pending.unlink(missing_ok=True)


class DarkAgesCommandProcessor(ClientCommandProcessor):
    ctx: "DarkAgesContext"

    def _cmd_launch(self) -> bool:
        """Launch DOOM: The Dark Ages through Steam for the connected slot."""
        if not self.ctx.prepare_request():
            return False
        try:
            if Utils.is_windows:
                os.startfile(STEAM_URI)
            else:
                subprocess.run(["xdg-open", STEAM_URI], env=Utils.env_cleared_lib_path(), check=True)
        except (OSError, subprocess.CalledProcessError):
            self.ctx.discard_request()
            self.output("Couldn't open Steam. Check that Steam handles steam:// links.")
            return False
        self.output("Launch requested. Leave this client open for chat and hints.")
        return True


class DarkAgesContext(CommonContext):
    game = GAME
    tags = CommonContext.tags | {"TextOnly"}
    items_handling = 0b111
    want_slot_data = False
    command_processor = DarkAgesCommandProcessor
    pending_request: tuple[Path, os.stat_result, asyncio.TimerHandle] | None = None
    prepared_for: tuple[str, int, int] | None = None

    async def server_auth(self, password_requested: bool = False) -> None:
        await super().server_auth(password_requested)
        await self.get_username()
        await self.send_connect()

    def on_package(self, cmd: str, args: dict) -> None:
        # Maykr reconnects on its own after consuming the request.
        if cmd != "Connected" or self.prepared_for == self.connected_identity:
            return
        if self.prepare_request():
            logger.info("Type /launch to start DOOM: The Dark Ages through Steam.")

    def prepare_request(self) -> bool:
        if (not self.server or self.server.socket.closed or self.slot is None
                or not self.server_address or not self.auth):
            logger.info("Connect to your Archipelago slot before using /launch.")
            return False
        self.discard_request()
        try:
            path = connection_path()
            identity = write_json(path, {
                "server": server_url(self.server_address),
                "slot": self.auth,
                "password": self.password or "",
                "expires_at": int(time.time()) + REQUEST_LIFETIME,
            })
        except ValueError as error:
            logger.error("%s", error)
            return False
        except OSError:
            logger.error("Couldn't save connection.json. Check your profile's folder permissions.")
            return False
        timer = asyncio.get_running_loop().call_later(REQUEST_LIFETIME, self.discard_request)
        self.pending_request = path, identity, timer
        self.prepared_for = self.connected_identity
        return True

    def discard_request(self) -> None:
        if self.pending_request is None:
            return
        path, identity, timer = self.pending_request
        self.pending_request = None
        timer.cancel()
        try:
            if os.path.samestat(identity, path.stat()):
                path.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            logger.warning("Couldn't remove the pending connection.json.")

    async def disconnect(self, allow_autoreconnect: bool = False) -> None:
        await super().disconnect(allow_autoreconnect)
        if not allow_autoreconnect:
            self.prepared_for = None
            self.discard_request()

    async def shutdown(self) -> None:
        self.discard_request()
        await super().shutdown()


async def run_client(args: Namespace) -> None:
    ctx = DarkAgesContext(password=args.password)
    ctx.username = args.name
    await ctx.connect(args.connect)
    if gui_enabled and not getattr(args, "nogui", False):
        ctx.run_gui()
    ctx.run_cli()
    await ctx.exit_event.wait()
    await ctx.shutdown()


def main(*args: str) -> None:
    Utils.init_logging("DarkAgesClient", exception_logger="Client")
    parser = get_base_parser(description=CLIENT_NAME)
    parser.add_argument("--name", help="Slot name to connect as.")
    parser.add_argument("url", nargs="?", help="Archipelago connection URL.")
    options = handle_url_arg(parser.parse_args(args), parser)
    if options.url:
        options.connect = options.url.netloc.rsplit("@", 1)[-1]
    colorama.just_fix_windows_console()
    try:
        asyncio.run(run_client(options))
    finally:
        colorama.deinit()
