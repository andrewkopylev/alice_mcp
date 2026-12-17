import hashlib
import json
from pathlib import Path
import socket
import ssl
import tempfile
import time
from zeroconf import IPVersion, ServiceBrowser, ServiceStateChange, Zeroconf

CONFIG = Path.home() / '.yandex-mcp-alice' / 'station.json'
SERVICE = '_yandexio._tcp.local.'


def resolve(z, name):
    info = z.get_service_info(SERVICE, name, timeout=4000)
    if not info or not info.parsed_addresses():
        raise RuntimeError('Station unavailable')
    return info, info.parsed_addresses()[0]


def locate(name):
    with Zeroconf(ip_version=IPVersion.V4Only) as z:
        info, ip = resolve(z, name)
        return ip, info.port


def fingerprint(ip, port):
    # First contact only: inspect the certificate without sending credentials.
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with socket.create_connection((ip, port), timeout=5) as sock:
        with ctx.wrap_socket(sock) as tls:
            return hashlib.sha256(tls.getpeercert(binary_form=True)).hexdigest()


def load_config():
    data = json.loads(CONFIG.read_text(encoding='utf8'))
    if 'stations' not in data:
        return {'default': 'default', 'stations': {'default': data}}
    return data


def save_config(data):
    CONFIG.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=CONFIG.parent, delete=False) as f:
        tmp = Path(f.name)
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf8')
        tmp.replace(CONFIG)
    finally:
        tmp.unlink(missing_ok=True)


def confirm(prompt, default=True):
    hint = 'Y/n, Enter — да' if default else 'y/N, Enter — нет'
    while True:
        answer = input(f'{prompt} [{hint}]: ').strip().casefold()
        if not answer:
            return default
        if answer in ('y', 'yes', 'д', 'да'):
            return True
        if answer in ('', 'n', 'no', 'н', 'нет'):
            return False
        print('Не понял ответ. Введите y или n.')


def new_name(stations):
    while True:
        name = input('Как назвать Станцию (например, Кухня)? ').strip()
        if name and name.casefold() not in {n.casefold() for n in stations}:
            return name
        print('Имя пустое или уже занято. Укажите другое.')


def choose(stations, prompt):
    names = list(stations)
    for i, name in enumerate(names, 1):
        print(i, name)
    while True:
        n = input(prompt).strip()
        if n in map(str, range(1, len(names)+1)):
            return names[int(n)-1]
        print(f'Введите номер от 1 до {len(names)}.')


def add(stations):
    names = set()

    def changed(zeroconf, service_type, name, state_change):
        if state_change == ServiceStateChange.Removed:
            names.discard(name)
        else:
            names.add(name)

    print('Ищу Яндекс Станции в домашней сети (6 секунд)…')
    with Zeroconf(ip_version=IPVersion.V4Only) as z:
        browser = ServiceBrowser(z, SERVICE, handlers=[changed])
        try:
            time.sleep(6)
        finally:
            browser.cancel()
        choices = []
        for name in sorted(names):
            try:
                info, ip = resolve(z, name)
            except RuntimeError:
                continue
            props = {k.lower(): v for k, v in info.properties.items()}
            if not all(props.get(k) for k in (b'deviceid', b'platform')):
                continue
            platform = props[b'platform'].decode(errors='replace')
            model = {'yandexmini': 'Станция Мини', 'yandexstation': 'Яндекс Станция',
                     'yandexmax': 'Станция Макс'}.get(platform, f'Станция ({platform!r})')
            choices.append((model, ip, name, info.port, props[b'deviceid'].decode(), platform))
        if not choices:
            raise SystemExit('Станции не найдены. Проверьте Wi-Fi и доступность mDNS.')
        selected = choices
        if len(choices) > 1:
            for i, (model, ip, *_) in enumerate(choices, 1):
                print(f'{i}. {model} — {ip}')
            while True:
                answer = input('Какие Станции подключить? Номера через запятую, «все» или 0 для отмены: ').strip().casefold()
                if answer == '0':
                    return
                if answer in ('all', 'все', 'всё'):
                    break
                numbers = answer.replace(',', ' ').split()
                if numbers and set(numbers) <= set(map(str, range(1, len(choices)+1))):
                    selected = [choices[int(n)-1] for n in dict.fromkeys(numbers)]
                    break
                print('Нет такого номера. Пример: 1,2')
        for model, ip, name, port, device_id, platform in selected:
            print(f'Найдена {model} — {ip}')
            try:
                pin = fingerprint(ip, port)
            except OSError:
                raise SystemExit(f'Не удалось проверить сертификат Станции по адресу {ip}. Проверьте сеть.')
            existing = next((cfg for cfg in stations.values()
                             if cfg['device_id'] == device_id or cfg['name'] == name), None)
            if existing:
                if existing['pin'] != pin:
                    raise SystemExit('Сертификат изменился! Подключение остановлено. Проверьте устройство.')
                print('Эта Станция уже настроена.')
                continue
            print('Сверьте адрес с роутером. При подключении запомним сертификат устройства.')
            print('Отпечаток SHA-256:', pin)
            if confirm('Это ваша Станция? Доверять ей и подключить?'):
                alias = model if not stations and len(selected) == 1 else new_name(stations)
                stations[alias] = dict(name=name, device_id=device_id, platform=platform, pin=pin)
            else:
                print('Станция пропущена.')


def main():
    data = load_config() if CONFIG.exists() else {'default': '', 'stations': {}}
    stations = data['stations']
    action = 'add'
    if stations:
        print('Станции:', ', '.join(stations), 'Основная:', data['default'])
        menu = {'1':'add', '2':'remove', '3':'rename', '4':'default', '0':'quit'}
        while True:
            choice = input('1 — добавить, 2 — удалить, 3 — переименовать, 4 — выбрать основную, 0 — выход: ').strip().lower()
            action = menu.get(choice, choice)
            if action in menu.values():
                break
            print('Введите номер пункта от 0 до 4.')
    if action == 'add':
        before = len(stations)
        add(stations)
        if len(stations) == before:
            return
    elif action in ('remove', 'rename', 'default'):
        name = choose(stations, 'Номер Станции: ')
        if action == 'default':
            data['default'] = name
        elif action == 'rename':
            alias = new_name(stations)
            stations[alias] = stations.pop(name)
            if data['default'] == name:
                data['default'] = alias
        elif confirm(f'Удалить «{name}» из настроек?', default=False):
            del stations[name]
            if not stations:
                CONFIG.unlink()
                return
        else:
            return
    else:
        return
    if data['default'] not in stations:
        data['default'] = next(iter(stations)) if len(stations) == 1 else choose(stations, 'Номер основной Станции: ')
    save_config(data)
    print('Настройки сохранены. Основная Станция:', data['default'])


if __name__ == '__main__':
    main()
