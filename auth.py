"""Вход для Станции через QR Яндекс ID."""
import argparse
import asyncio
import logging
import secrets
import webbrowser
from aiohttp import web
from qrcode.image.svg import SvgPathFillImage
from pathlib import Path
import sys

import aiohttp
import keyring
import qrcode

sys.path.insert(0, str(Path(sys.prefix) / 'YandexStation/custom_components/yandex_station/core'))
from yandex_session import YandexSession


def prepare_keyring():
    if sys.platform == 'linux':
        from keyring.backends.SecretService import Keyring
    elif sys.platform == 'win32':
        from keyring.backends.Windows import WinVaultKeyring as Keyring
    else:
        raise SystemExit('Поддерживаются только Linux SecretService и Windows WinVault.')
    keyring.set_keyring(Keyring())
    if keyring.get_password('yandex-mcp-alice', 'music') is not None:
        print('Токен уже сохранён. Запись не изменена.')
        return False
    return True


SUCCESS = 'Вход выполнен. Music Token сохранён в системном хранилище.'
EXPIRED = 'Истекло время ожидания. Запусти снова.'


class Page:
    def __init__(self):
        self.path = '/' + secrets.token_urlsafe(32) + '/'
        self.result = ''
        app = web.Application()
        app.router.add_route('*', '/{tail:.*}', self.handle)
        self.runner = web.AppRunner(app, access_log=None, shutdown_timeout=1)

    async def start(self, qr, deadline):
        self.deadline = deadline
        self.svg = qr.make_image(image_factory=SvgPathFillImage).to_string().decode()
        await self.runner.setup()
        await web.TCPSite(self.runner, '127.0.0.1', 0).start()
        self.host = '127.0.0.1:' + str(self.runner.addresses[0][1])
        return 'http://' + self.host + self.path

    async def handle(self, request):
        nonce = secrets.token_urlsafe(24)
        headers = {'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer',
                   'Content-Security-Policy': "default-src 'none'; connect-src 'self'; "
                   f"script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                   "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}
        if (request.method != 'GET' or request.headers.getall('Host', []) != [self.host]
                or request.raw_path not in (self.path, self.path + 'status')):
            return web.Response(status=404, headers=headers)
        left = max(0, self.deadline - asyncio.get_running_loop().time())
        result = self.result or ('' if left else EXPIRED)
        if request.raw_path.endswith('status'):
            return web.Response(text=result, headers=headers)
        if result:
            return web.Response(text=result, headers=headers)
        text = f'''<!doctype html><html lang="ru"><meta charset="utf-8">
<title>Вход через Яндекс ID</title><style nonce="{nonce}">
body{{font:20px system-ui;text-align:center}}svg{{width:min(90vw,55vh);height:auto}}
</style><h1>Вход через Яндекс ID</h1><main>Отсканируй QR и подтверди вход.<br>
{self.svg}<p id="timer"></p></main><script nonce="{nonce}">
const end = Date.now() + {int(left * 1000)};
function finish(message) {{
 const main = document.querySelector('main');
 main.textContent = message;
 if (message === '{SUCCESS}') main.append(document.createElement('br'), 'Теперь можно закрыть эту страницу.');
}}
async function tick() {{
 const seconds = Math.ceil((end-Date.now())/1000);
 if (seconds <= 0) return finish('{EXPIRED}');
 document.querySelector('#timer').textContent = `Осталось: ${{seconds}} с`;
 try {{
   const r = await fetch('status', {{cache:'no-store'}});
   if (!r.ok) throw Error();
   const message = await r.text();
   if (message) return finish(message);
 }} catch {{ return finish('Сеанс завершён. Проверь результат в терминале.'); }}
 setTimeout(tick, 400);
}}
tick();</script></html>'''
        return web.Response(text=text, content_type='text/html', headers=headers)


async def login(client, browser=True):
    qr = qrcode.QRCode(border=4)
    qr.add_data(await client.get_qr())
    deadline = asyncio.get_running_loop().time() + 120
    page = Page() if browser else None
    opened = False
    message = 'Вход не выполнен. Проверь терминал.'
    try:
        async with asyncio.timeout_at(deadline):
            if page:
                try:
                    url = await page.start(qr, deadline)
                    opened = await asyncio.to_thread(webbrowser.open, url)
                except Exception:
                    opened = False
            if opened:
                print('Подтверди вход по QR в браузере. Если окно не открылось, используй --no-browser.')
            else:
                if page:
                    await page.runner.cleanup()
                    page = None
                if not sys.stdout.isatty():
                    raise SystemExit('Для QR запусти auth.py --no-browser в интерактивном терминале.')
                print('Отсканируй QR и подтверди вход в Яндекс ID. Ожидание до 2 минут.')
                qr.print_ascii(invert=True)
            while True:
                await asyncio.sleep(2)
                result = await client.login_qr()
                if result.ok:
                    break
                if result.errors:
                    raise SystemExit('Яндекс не подтвердил вход.')
            token = await client.get_music_token(result.x_token)
            if not isinstance(token, str) or not token.strip():
                raise SystemExit('Яндекс не вернул Music Token.')
            keyring.set_password('yandex-mcp-alice', 'music', token)
            message = SUCCESS
            print(message)
    except TimeoutError:
        message = EXPIRED
        raise
    except SystemExit as exc:
        message = str(exc)
        raise
    finally:
        if page:
            page.result = message
            try:
                if opened:
                    await asyncio.sleep(1)
            finally:
                await page.runner.cleanup()


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--no-browser', action='store_true', help='показать QR в терминале')
    args = parser.parse_args()
    if not prepare_keyring():
        return
    async with aiohttp.ClientSession() as http:
        client = YandexSession(http)
        client.ssl = True
        await login(client, not args.no_browser)


if __name__ == '__main__':
    logging.disable(logging.CRITICAL)
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except TimeoutError:
        sys.exit(EXPIRED)
    except Exception as exc:
        sys.exit('Ошибка авторизации или системного хранилища: ' + type(exc).__name__)
