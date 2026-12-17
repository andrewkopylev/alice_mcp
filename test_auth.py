import asyncio
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import auth


class TestAuth(unittest.IsolatedAsyncioTestCase):
    async def test_page(self):
        page = auth.Page()
        qr = auth.qrcode.QRCode()
        qr.add_data('private-qr-data')
        url = await page.start(qr, asyncio.get_running_loop().time() + 60)
        self.addAsyncCleanup(page.runner.cleanup)
        self.assertTrue(url.startswith('http://127.0.0.1:'))
        async with auth.aiohttp.ClientSession() as http:
            for path, headers in [('/', {}), (page.path, {'Host': 'bad.example'})]:
                async with http.get('http://' + page.host + path, headers=headers) as r:
                    self.assertEqual(r.status, 404)
            async with http.get(url) as r:
                self.assertEqual(r.headers['Cache-Control'], 'no-store')
                self.assertIn("default-src 'none'", r.headers['Content-Security-Policy'])
                html = await r.text()
                self.assertIn('<svg', html)
                self.assertNotIn('private-qr-data', html)
            page.deadline = 0
            self.assertEqual(await (await http.get(url)).text(), auth.EXPIRED)
            page.result = auth.SUCCESS
            for suffix in ('', 'status'):
                self.assertEqual(await (await http.get(url + suffix)).text(), auth.SUCCESS)
        await page.runner.cleanup()
        self.assertFalse(page.runner.addresses)

    async def test_existing(self):
        with patch.object(sys, 'argv', ['auth.py']), patch.object(auth, 'keyring') as store, patch.object(auth, 'YandexSession') as client:
            store.get_password.return_value = 'existing'
            await auth.main()
            client.assert_not_called()
            store.set_password.assert_not_called()

    async def test_modes(self):
        for browser, opened in [(False, False), (True, False), (True, True)]:
            client = AsyncMock()
            client.get_qr.return_value = 'fake'
            client.login_qr.return_value = SimpleNamespace(ok=True, x_token='x')
            client.get_music_token.return_value = 'music-test'
            with (patch.object(auth.webbrowser, 'open', return_value=opened) as launch,
                  patch.object(sys.stdout, 'isatty', return_value=True),
                  patch.object(auth.qrcode.QRCode, 'print_ascii') as terminal,
                  patch.object(auth.keyring, 'set_password') as save,
                  patch.object(asyncio, 'sleep', new_callable=AsyncMock)):
                await auth.login(client, browser)
                self.assertEqual(launch.called, browser)
                self.assertEqual(terminal.called, not opened)
                save.assert_called_once_with('yandex-mcp-alice', 'music', 'music-test')
