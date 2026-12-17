import tempfile
from pathlib import Path
import pair
import sys
import unittest
from unittest.mock import patch
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import server


class TestStation(unittest.IsolatedAsyncioTestCase):
    async def test_stdio(self):
        for args in ([], ['--allow-command']):
            params = StdioServerParameters(command=sys.executable, args=[server.__file__, *args])
            async with stdio_client(params) as io, ClientSession(*io) as client:
                await client.initialize()
                names = {t.name for t in (await client.list_tools()).tools}
                expected = {'station_status', 'station_player', 'station_say', 'station_volume'}
                expected.update(('station_command', 'station_list'))
                self.assertEqual(names, expected)
                self.assertTrue((await client.call_tool('station_volume', {'percent': 101})).isError)

    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(pair, 'CONFIG', Path(tmp) / 'station.json'))
        self.a = dict(name='a.local', pin='123')
        self.b = dict(name='b.local', pin='456')
        pair.save_config(dict(default='A', stations={'A': self.a, 'B': self.b}))

    def test_legacy(self):
        pair.save_config(self.a)
        data = pair.load_config()
        self.assertEqual(data['stations'][data['default']], self.a)

    async def test_list(self):
        with patch.object(server, 'locate', side_effect=lambda name: (name, 1)), patch.object(server, 'fingerprint', return_value='123'):
            result = await server.station_list()
            self.assertEqual(result, dict(default='A', stations=[dict(name='A', available=True), dict(name='B', available=False)]))

    async def test_commands(self):
        with patch.object(server, 'exchange', return_value={'volume': .25}) as exchange:
            self.assertEqual((await server.station_status())['volume_percent'], 25)
            exchange.assert_awaited_with({'command': 'softwareVersion'}, self.a)
            for name in ('', 'missing'):
                with self.assertRaises(ValueError):
                    await server.station_status(name)
            exchange.assert_awaited_once()
            await server.station_volume(30, 'B')
            exchange.assert_awaited_with({'command': 'setVolume', 'volume': .3}, self.b)
            await server.station_player('pause')
            exchange.assert_awaited_with({'command': 'stop'}, self.a)
            await server.station_say('test', True)
            self.assertIn('is_whisper', str(exchange.await_args))
            await server.station_command('test')
            exchange.assert_awaited_with({'command': 'sendText', 'text': 'test'}, self.a)
