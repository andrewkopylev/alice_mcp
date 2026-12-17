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


def new_name(stations):
    while True:
        name = input('Unique station name: ').strip()
        if name and name.casefold() not in {n.casefold() for n in stations}:
            return name
        print('Empty or duplicate name')


def choose(stations, prompt):
    names = list(stations)
    for i, name in enumerate(names, 1):
        print(i, name)
    while True:
        n = input(prompt).strip()
        if n in map(str, range(1, len(names)+1)):
            return names[int(n)-1]


def add(stations):
    names = set()

    def changed(zeroconf, service_type, name, state_change):
        if state_change == ServiceStateChange.Removed:
            names.discard(name)
        else:
            names.add(name)

    print('mDNS: 6 s...')
    with Zeroconf(ip_version=IPVersion.V4Only) as z:
        browser = ServiceBrowser(z, SERVICE, handlers=[changed])
        try:
            time.sleep(6)
        finally:
            browser.cancel()
        choices = sorted(names)
        if not choices:
            raise SystemExit('No stations found. Check Wi-Fi and mDNS.')
        for i, name in enumerate(choices, 1):
            print(i, ascii(name))
        answer = input('Station numbers (comma or space separated) or all: ').strip().lower()
        numbers = answer.replace(',', ' ').split()
        if answer == 'all':
            selected = choices
        elif numbers and set(numbers) <= set(map(str, range(1, len(choices)+1))):
            selected = [choices[int(n)-1] for n in dict.fromkeys(numbers)]
        else:
            raise SystemExit('Cancelled')
        for name in selected:
            info, ip = resolve(z, name)
            props = {k.lower(): v for k, v in info.properties.items()}
            if not all(props.get(k) for k in (b'deviceid', b'platform')):
                raise SystemExit('Missing deviceId or platform')
            device_id = props[b'deviceid'].decode()
            pin = fingerprint(ip, info.port)
            print(ascii(name), ip, info.port, ascii(props[b'platform']), 'SHA256:', pin)
            existing = next((cfg for cfg in stations.values()
                             if cfg['device_id'] == device_id or cfg['name'] == name), None)
            if existing:
                if existing['pin'] != pin:
                    raise SystemExit('Fingerprint changed!')
                print('Already configured')
                continue
            if input('Verified fingerprint and trust station? [yes/N] ') == 'yes':
                stations[new_name(stations)] = dict(name=name, device_id=device_id,
                    platform=props[b'platform'].decode(), pin=pin)


def main():
    data = load_config() if CONFIG.exists() else {'default': '', 'stations': {}}
    stations = data['stations']
    action = 'add'
    if stations:
        print('Stations:', ', '.join(stations), 'Default:', data['default'])
        action = input('add / remove / rename / default / quit: ').strip().lower()
    if action == 'add':
        before = len(stations)
        add(stations)
        if len(stations) == before:
            return
    elif action in ('remove', 'rename', 'default'):
        name = choose(stations, 'Station number: ')
        if action == 'default':
            data['default'] = name
        elif action == 'rename':
            alias = new_name(stations)
            stations[alias] = stations.pop(name)
            if data['default'] == name:
                data['default'] = alias
        elif input(f'Remove {name}? [yes/N] ') == 'yes':
            del stations[name]
            if not stations:
                CONFIG.unlink()
                return
        else:
            return
    else:
        return
    if data['default'] not in stations:
        data['default'] = next(iter(stations)) if len(stations) == 1 else choose(stations, 'Default number: ')
    save_config(data)
    print('Saved:', CONFIG)


if __name__ == '__main__':
    main()
