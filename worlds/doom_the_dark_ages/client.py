import asyncio
import hmac
import json
import os
import re
import secrets
import socket
import subprocess
import tempfile
from argparse import Namespace
from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path
from typing import BinaryIO
from urllib.parse import unquote, urlsplit

import colorama

import Utils
from CommonClient import ClientCommandProcessor, CommonContext, get_base_parser, gui_enabled, handle_url_arg, logger

from . import CLIENT_NAME
from .catalog import GAME

APP_ID = "3017860"
STEAM_URI = f"steam://rungameid/{APP_ID}"


def steam_roots() -> Iterator[Path]:
    if Utils.is_linux:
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
    if Utils.is_windows:
        if not os.environ.get("LOCALAPPDATA"):
            raise ValueError("Couldn't find your Windows Local AppData folder.")
        return Path(os.environ["LOCALAPPDATA"]) / "TheDarkArchipelago" / "client.json"
    for library in steam_libraries():
        manifest = library / f"appmanifest_{APP_ID}.acf"
        try:
            data = manifest.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        folder = re.search(r'"installdir"\s+"([^"/\\]+)"', data, re.IGNORECASE)
        if not folder or not (library / "common" / folder[1] / "DOOMTheDarkAges.exe").is_file():
            continue
        local = library / "compatdata" / APP_ID / "pfx/drive_c/users/steamuser/AppData/Local"
        if not local.is_dir():
            raise ValueError("Start the game once in Steam to create its Proton profile, then try again.")
        return local / "TheDarkArchipelago" / "client.json"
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


def restrict_to_owner(path: Path) -> None:
    if not Utils.is_windows:
        return
    import ctypes

    security = ctypes.windll.advapi32
    descriptor = ctypes.c_void_p()
    if not security.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            "D:P(A;;FA;;;OW)", 1, ctypes.byref(descriptor), None):
        raise ctypes.WinError()
    try:
        if not security.SetFileSecurityW(str(path), 0x80000004, descriptor):
            raise ctypes.WinError()
    finally:
        ctypes.windll.kernel32.LocalFree(descriptor)


def write_json(path: Path, data: object) -> os.stat_result:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    pending = Path(temp.name)
    try:
        with temp:
            restrict_to_owner(pending)
            temp.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))
        identity = pending.stat()
        pending.replace(path)
        return identity
    finally:
        pending.unlink(missing_ok=True)


def lock_profile(path: Path) -> BinaryIO:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = path.with_suffix(".lock").open("a+b")
    try:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        lock.close()
        raise ValueError("Can't lock the Maykr profile. Close the other client and reconnect.") from error
    return lock


def visible_command(text: str) -> str:
    if re.match(r"(?i)^\s*/connect\s", text) and "@" in text:
        return "/connect"
    return text


class DarkAgesCommandProcessor(ClientCommandProcessor):
    ctx: "DarkAgesContext"

    def _cmd_deaths_before_sending(self, deaths: str = "") -> bool:
        """Show or set deaths per outgoing DeathLink for this slot (1 to 99). Changing it resets the count."""
        if not self.ctx.listening() or not self.ctx.discovery or not self.ctx.server_seed_name:
            self.output("Connect this client to your slot first.")
            return False
        root = self.ctx.discovery[0].parent
        seed = self.ctx.server_seed_name.encode("utf-8").hex()
        path = root / "deathlink" / seed / f"{self.ctx.team}-{self.ctx.slot}.json"
        try:
            if deaths:
                if not re.fullmatch(r"[1-9][0-9]?", deaths):
                    self.output("Use /deaths_before_sending 1 to 99.")
                    return False
                interval = int(deaths)
                write_json(path, interval)
            elif path.exists():
                interval = json.loads(path.read_text("utf-8"))
            elif self.ctx.room_death_interval is not None:
                interval = self.ctx.room_death_interval
            else:
                legacy = root / "deathlink.json"
                interval = json.loads(legacy.read_text("utf-8")) if legacy.exists() else 1
            if type(interval) is not int or not 1 <= interval <= 99:
                raise ValueError
        except (OSError, ValueError):
            self.output("Check the game profile or set /deaths_before_sending 1.")
            return False
        self.output(f"Deaths Before Sending: {interval}. Applies to this slot when DeathLink is enabled.")
        return True

    def _cmd_launch(self) -> bool:
        """Launch DOOM: The Dark Ages through Steam for the connected slot."""
        if not self.ctx.listening():
            self.output("Maykr isn't linked to this client. Close any other client and reconnect to your slot.")
            return False
        try:
            if Utils.is_windows:
                os.startfile(STEAM_URI)
            else:
                subprocess.run(["xdg-open", STEAM_URI], env=Utils.env_cleared_lib_path(), check=True)
        except (OSError, subprocess.CalledProcessError):
            self.output("Couldn't open Steam. Check that Steam handles steam:// links.")
            return False
        self.output("Launch requested. Leave this client open for chat and hints.")
        return True


class DarkAgesContext(CommonContext):
    game = GAME
    tags = CommonContext.tags | {"TextOnly"}
    items_handling = 0b111
    room_death_interval: int | None = None
    playtest_token: str | None = None
    command_processor = DarkAgesCommandProcessor
    listener: asyncio.Task[None] | None = None
    discovery: tuple[Path, os.stat_result, int, str] | None = None
    profile_lock: BinaryIO | None = None

    def on_ui_command(self, text: str) -> None:
        super().on_ui_command(visible_command(text))

    def make_gui(self):
        class DarkAgesManager(super().make_gui()):
            def on_message(self, textinput):
                text = textinput.text.strip()
                if self.ctx.input_requests > 0:
                    textinput.text = ""
                    self.ctx.input_requests -= 1
                    self.ctx.input_queue.put_nowait(text)
                elif visible_command(text) != text:
                    textinput.text = ""
                    textinput.update_history(visible_command(text))
                    self.ctx.on_ui_command(text)
                    self.commandprocessor(text)
                else:
                    super().on_message(textinput)

        return DarkAgesManager

    async def connect(self, address: str | None = None) -> None:
        if address and "@" in address:
            try:
                url = urlsplit(address if "://" in address else f"wss://{address}")
                address = url.netloc.rsplit("@", 1)[-1]
                if url.scheme in ("ws", "wss"):
                    address = f"{url.scheme}://{address}"
                if url.username:
                    self.username = unquote(url.username)
                if url.password:
                    self.password = unquote(url.password)
            except ValueError:
                logger.error("Invalid server address.")
                return
        await super().connect(address)

    async def server_auth(self, password_requested: bool = False) -> None:
        await super().server_auth(password_requested)
        await self.get_username()
        await self.send_connect()

    def on_package(self, cmd: str, args: dict) -> None:
        if cmd != "Connected":
            return
        self.room_death_interval = args.get("slot_data", {}).get("deaths_before_sending")
        if self.listening():
            return
        self.stop_listener()
        try:
            path = connection_path()
            self.profile_lock = lock_profile(path)
            key = secrets.token_hex(32)
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                sock.bind(("127.0.0.1", 0))
                sock.setblocking(False)
                sock.listen()
                port = sock.getsockname()[1]
                identity = write_json(path, {"port": port, "key": key})
                self.discovery = path, identity, port, key
                self.listener = asyncio.create_task(self.listen(sock, key.encode("ascii"), port))
            except Exception:
                sock.close()
                raise
        except ValueError as error:
            logger.error("%s", error)
        except OSError:
            logger.error("Couldn't start the local Maykr connection. Check your profile permissions and reconnect.")
        finally:
            if not self.listener:
                self.stop_listener()

    def owns_address(self) -> bool:
        if not self.discovery or not self.profile_lock:
            return False
        path, identity, port, key = self.discovery
        try:
            return (os.path.samestat(identity, path.stat())
                    and json.loads(path.read_bytes()) == {"port": port, "key": key})
        except (OSError, ValueError):
            return False

    def listening(self) -> bool:
        return bool(self.listener and not self.listener.done() and self.server
                    and not self.server.socket.closed and self.slot is not None and self.owns_address())

    async def listen(self, sock: socket.socket, key: bytes, port: int) -> None:
        owner = asyncio.current_task()

        async def respond(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            try:
                nonce = secrets.token_bytes(32)
                writer.write(nonce)
                proof = await asyncio.wait_for(reader.readexactly(32), 2)
                expected = hmac.digest(key, nonce + port.to_bytes(2, "big"), "sha256")
                if not hmac.compare_digest(proof, expected) or self.listener is not owner or not self.listening():
                    return
                payload = json.dumps({
                    "server": server_url(self.server_address or ""),
                    "slot": self.auth,
                    "password": self.password or "",
                    "seed": self.server_seed_name,
                    "team": self.team,
                    "player": self.slot,
                    **({"playtest": self.playtest_token} if self.playtest_token else {}),
                }).encode()
                writer.write(hmac.digest(key, proof + payload, "sha256") + payload)
                await writer.drain()
            except (OSError, ValueError, asyncio.IncompleteReadError, asyncio.TimeoutError):
                pass
            finally:
                writer.close()

        try:
            async with await asyncio.start_server(respond, sock=sock) as server:
                logger.info("Start DOOM: The Dark Ages in Steam or type /launch. Leave this client open for chat and hints.")
                await server.serve_forever()
        except OSError:
            logger.error("Couldn't start the local Maykr connection. Reconnect to try again.")
        finally:
            sock.close()
            if self.listener is owner:
                self.listener = None
                self.stop_listener()

    def stop_listener(self) -> None:
        if self.listener:
            self.listener.cancel()
            self.listener = None
        if self.discovery and self.owns_address():
            try:
                self.discovery[0].unlink(missing_ok=True)
            except OSError:
                logger.warning("Couldn't remove the local Maykr address.")
        self.discovery = None
        if self.profile_lock:
            self.profile_lock.close()
            self.profile_lock = None

    async def connection_closed(self) -> None:
        self.stop_listener()
        await super().connection_closed()

    async def disconnect(self, allow_autoreconnect: bool = False) -> None:
        self.stop_listener()
        await super().disconnect(allow_autoreconnect)

    async def shutdown(self) -> None:
        self.stop_listener()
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
