import json
import os
import re
import subprocess
import tempfile
import time
from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path
from urllib.parse import urlsplit

import Utils

from . import CLIENT_NAME

APP_ID = "3017860"
STEAM_URI = f"steam://rungameid/{APP_ID}"
HISTORY_FILE = "doom_the_dark_ages.json"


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


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    pending = Path(temp.name)
    try:
        with temp:
            temp.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def recent_rooms() -> list[list[str]]:
    try:
        rooms = json.loads(Path(Utils.cache_path(HISTORY_FILE)).read_bytes())
        return [
            [server_url(server), slot] for server, slot in rooms
            if isinstance(server, str) and isinstance(slot, str) and slot
        ]
    except (OSError, ValueError, TypeError):
        return []


def start_game(address: str, slot: str, password: str) -> None:
    server = server_url(address)
    slot = slot.strip()
    if not slot:
        raise ValueError("Enter your slot name.")
    path = connection_path()
    request = {"server": server, "slot": slot, "password": password, "expires_at": int(time.time()) + 300}
    write_json(path, request)
    try:
        if Utils.is_windows:
            os.startfile(STEAM_URI)
        else:
            subprocess.run(["xdg-open", STEAM_URI], env=Utils.env_cleared_lib_path(), check=True)
    except (OSError, subprocess.CalledProcessError):
        path.unlink(missing_ok=True)
        raise ValueError("Couldn't open Steam. Check that Steam handles steam:// links.") from None

    room = [server, slot]
    history = [room, *(other for other in recent_rooms() if other != room)]
    with suppress(OSError):
        write_json(Path(Utils.cache_path(HISTORY_FILE)), history[:8])


def main() -> None:
    os.environ["KIVY_NO_ARGS"] = "1"
    os.environ["KIVY_NO_FILELOG"] = "1"
    if Utils.is_frozen():
        os.environ["KIVY_DATA_DIR"] = Utils.local_path("data")

    from kivy.app import App
    from kivy.core.window import Window
    from kivy.metrics import dp
    from kivy.uix.boxlayout import BoxLayout
    from kivy.uix.button import Button
    from kivy.uix.label import Label
    from kivy.uix.spinner import Spinner
    from kivy.uix.textinput import TextInput

    class RoomApp(App):
        title = CLIENT_NAME

        def build(self) -> BoxLayout:
            Window.size = (512, 352)
            Window.clearcolor = (0.11, 0.12, 0.15, 1)
            form = BoxLayout(orientation="vertical", spacing=dp(10), padding=dp(20))
            rooms = {f"{slot} @ {server}": (server, slot) for server, slot in recent_rooms()}
            recent = Spinner(text="Recent rooms", values=list(rooms), disabled=not rooms)
            form.add_widget(recent)

            def field(label: str, hint: str, secret: bool = False) -> TextInput:
                row = BoxLayout()
                row.add_widget(Label(text=label, size_hint_x=None, width=dp(100)))
                entry = TextInput(
                    hint_text=hint, multiline=False, password=secret, write_tab=False,
                    padding=(dp(10), dp(11)), background_normal="", background_active="",
                    background_color=(0.18, 0.20, 0.24, 1), foreground_color=(1, 1, 1, 1),
                    hint_text_color=(0.72, 0.75, 0.81, 1), cursor_color=(0.46, 0.78, 1, 1),
                )
                row.add_widget(entry)
                form.add_widget(row)
                return entry

            server = field("Server", "archipelago.gg:38281")
            slot = field("Slot name", "Your name in the room")
            password = field("Password", "Optional", True)
            status = Label(
                text="WSS is the default. Use ws:// for unencrypted rooms.", halign="center", valign="middle",
            )
            status.bind(size=status.setter("text_size"))
            form.add_widget(status)

            def select_room(widget: Spinner, choice: str) -> None:
                if choice in rooms:
                    server.text, slot.text = rooms[choice]
                    password.text = ""
                    widget.text = "Recent rooms"

            def submit(*_args: object) -> None:
                try:
                    start_game(server.text, slot.text, password.text)
                except ValueError as error:
                    status.text = str(error)
                except OSError:
                    status.text = "Couldn't save the connection. Check your profile's folder permissions."
                else:
                    self.stop()

            recent.bind(text=select_room)
            password.bind(on_text_validate=submit)
            form.add_widget(
                Button(
                    text="Launch through Steam", on_release=submit,
                    background_normal="", background_color=(0.10, 0.39, 0.68, 1),
                )
            )
            return form

    RoomApp().run()
