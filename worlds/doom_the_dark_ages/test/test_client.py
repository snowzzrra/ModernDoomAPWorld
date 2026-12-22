import asyncio
import hmac
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from CommonClient import process_server_cmd
from NetUtils import NetworkSlot, SlotType

from .. import client


class TestConnectionFile(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "client.json"
        self.enterContext(patch.object(client, "connection_path", return_value=self.path))
        self.enterContext(patch.object(client.Utils, "persistent_store"))
        self.ctx = client.DarkAgesContext("ws://localhost:38281", "room password")
        self.addAsyncCleanup(self.ctx.shutdown)
        self.ctx.server = Mock()
        self.ctx.server.socket.closed = False
        self.ctx.server.socket.close = AsyncMock()
        self.ctx.send_msgs = AsyncMock()
        self.ctx.auth = "Atlan"
        self.ctx.server_seed_name = "seed"

    async def connect(self) -> None:
        await process_server_cmd(self.ctx, {
            "cmd": "Connected", "team": 0, "slot": 1, "slot_data": {"deaths_before_sending": 1},
            "slot_info": {"1": NetworkSlot("Atlan", client.GAME, SlotType.player)},
            "players": [], "missing_locations": [], "checked_locations": [],
        })

    async def test_only_authenticated_launches_prepare_credentials(self) -> None:
        commands = self.ctx.command_processor(self.ctx)
        with patch.object(client.Utils, "is_windows", True), patch.object(client.os, "startfile", create=True) as steam:
            commands("/launch")
            self.assertFalse(self.path.exists())
            steam.assert_not_called()
            await self.connect()
            address = json.loads(self.path.read_bytes())
            self.assertEqual(set(address), {"port", "key"})
            key = address["key"].encode("ascii")
            reader, writer = await asyncio.open_connection("127.0.0.1", address["port"])
            nonce = await reader.readexactly(32)
            proof = hmac.digest(key, nonce + address["port"].to_bytes(2, "big"), "sha256")
            writer.write(proof)
            signature, payload = await reader.readexactly(32), await reader.read()
            writer.close()
            await writer.wait_closed()
            self.assertEqual(signature, hmac.digest(key, proof + payload, "sha256"))
            request = json.loads(payload)
            self.assertEqual(request["password"], "room password")
            self.assertEqual(request["slot"], "Atlan")
            self.assertEqual(request["server"], self.ctx.server_address)
            steam.assert_not_called()
            commands("/launch")
            steam.assert_called_once()
            self.assertFalse(self.ctx.exit_event.is_set())
            await self.connect()
            self.assertEqual(json.loads(self.path.read_bytes()), address)
            steam.assert_called_once()

    async def test_disconnect_preserves_another_clients_request(self) -> None:
        await self.connect()
        client.write_json(self.path, {"slot": "Hebeth"})
        await self.ctx.disconnect()
        self.assertEqual(json.loads(self.path.read_bytes()), {"slot": "Hebeth"})
