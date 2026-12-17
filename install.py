#!/usr/bin/env python3
"""Yandex MCP Alice — Andrew Kopylev <andrewkopylev@gmail.com>."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys
from urllib.request import urlopen

VERSION = '0.9.7'
ROOT = Path(__file__).resolve().parent
ENV = ROOT / '.venv'
PY = ENV / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
REV = 'dbbef12c83f56654fd66d30a9eacab526b01d1c4'
FILES = {
    'LICENSE.md': '5262cf579bd93f2b949409a818bd61b6548b7b1002eb62f218884be545a776ae',
    'custom_components/yandex_station/core/yandex_session.py': '6fca94784f47ccc6007f6dcb7bd4d7b64c202f6ca9a77b7f02b68a3d7f8fb4af',
}


def run(*args):
    subprocess.run([str(PY), *args], cwd=ROOT, check=True)


def prepare_env():
    version = f'{sys.version_info.major}.{sys.version_info.minor}'
    hint = 'Установите компоненты venv и ensurepip для Python ' + version + '.'
    if sys.platform.startswith('linux'):
        hint += f' На Ubuntu/Debian: sudo apt install python{version}-venv'
    hint += ' Затем повторите установку.'
    if not PY.is_file() or not (ENV / 'pyvenv.cfg').is_file():
        try:
            import venv
        except ImportError:
            raise RuntimeError(hint) from None
        venv.create(ENV, with_pip=False)
    check = 'import sys,os; sys.exit(not (sys.prefix != sys.base_prefix and os.path.samefile(sys.prefix,sys.argv[1]) and sys.version_info >= (3,11)))'
    if subprocess.run([PY, '-I', '-c', check, ENV]).returncode:
        raise RuntimeError('Неверное окружение .venv. Переименуйте его и запустите установщик снова.')
    def pip_ok():
        return subprocess.run([PY, '-I', '-m', 'pip', '--version'], capture_output=True).returncode == 0
    if not pip_ok():
        print('В .venv нет рабочего pip. Устанавливаю через ensurepip…', flush=True)
        result = subprocess.run([PY, '-I', '-m', 'ensurepip', '--upgrade'], capture_output=True)
        if result.returncode or not pip_ok():
            raise RuntimeError(hint)
        print('pip в .venv готов.')


def dependencies():
    run('-m', 'pip', 'install', '-q', '-r', 'requirements.txt')
    run('-m', 'pip', 'check')
    for name, expected in FILES.items():
        target = ENV / 'YandexStation' / name
        if target.exists():
            data = target.read_bytes().replace(b'\r\n', b'\n')
        else:
            with urlopen(f'https://raw.githubusercontent.com/AlexxIT/YandexStation/{REV}/{name}', timeout=30) as response:
                data = response.read(1024 * 1024)
        if hashlib.sha256(data).hexdigest() != expected:
            raise RuntimeError('Не совпал SHA-256: ' + name)
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('xb') as f:
                f.write(data)
    run('-c', 'import auth, server')


def step(label, func, retry=True):
    print(label, flush=True)
    while True:
        try:
            func()
            return
        except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
            print('Ошибка:', exc, file=sys.stderr)
            if not retry or not sys.stdin.isatty() or input('Повторить этап? [Y/n, Enter — да] ').strip().lower() not in ('', 'y', 'yes', 'д', 'да'):
                sys.exit(1)


def main():
    print(f'Yandex MCP Alice {VERSION} | Andrew Kopylev <andrewkopylev@gmail.com>')
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    for flag in ('install-only', 'configure', 'doctor', 'clients'):
        group.add_argument('--' + flag, action='store_true')
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    if sys.version_info < (3, 11) or not sys.platform.startswith(('linux', 'win32')):
        sys.exit('Нужен Python 3.11+ под Linux или Windows.')
    if args.doctor or args.clients or args.configure:
        if not PY.is_file():
            sys.exit('Не найден Python в .venv. Выполните установку без параметров.')
        if args.clients or args.doctor:
            step('Проверка окружения', lambda: run('wizard.py', 'clients' if args.clients else 'doctor'), False)
            return
    else:
        step('Подготовка .venv', prepare_env, not args.install_only)
        step('Установка зависимостей', dependencies, not args.install_only)
        if args.install_only:
            return
    step('Проверка хранилища', lambda: run('wizard.py', 'vault'))
    config = Path.home() / '.yandex-mcp-alice' / 'station.json'
    if args.configure or not config.exists():
        step('Настройка Станций', lambda: run('pair.py'))
    if not config.exists():
        sys.exit('Настройка отменена. Для повторного поиска запустите установщик снова.')
    step('Авторизация', lambda: run('auth.py', *(['--no-browser'] if args.no_browser else [])))
    step('Проверка подключения', lambda: run('wizard.py', 'doctor'))
    print('Установка завершена.')
    run('wizard.py', 'clients')


if __name__ == '__main__':
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit('Установка прервана.')
