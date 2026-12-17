import asyncio
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

PY = sys.executable
APP = str(Path(__file__).resolve().with_name('server.py'))


def clients():
    def quote(s):
        if os.name == 'nt':
            return "'" + s.replace("'", "''") + "'"
        return shlex.quote(s)
    args = f'{quote(PY)} {quote(APP)}'
    conf = {'command': PY, 'args': [APP]}
    snippets = {
        'OpenCode': 'opencode mcp add alice -- ' + args,
        'Claude Code': 'claude mcp add --transport stdio --scope user alice -- ' + args,
        'Codex CLI': 'codex mcp add alice -- ' + args,
        'Claude Desktop / Cursor / JSON': json.dumps({'mcpServers': {'alice': conf}}, indent=2, ensure_ascii=False),
        'Snar': f'stdio | command: {PY}\nargs: {json.dumps([APP], ensure_ascii=False)}',
    }
    print('Команды для Bash (Linux) или PowerShell (Windows). 0 — все.')
    for i, name in enumerate(snippets, 1):
        print(i, name)
    choice = input('Номер [0]: ').strip() if sys.stdin.isatty() else ''
    for i, (name, value) in enumerate(snippets.items(), 1):
        if choice in ('', '0', str(i)):
            print(name, value, sep='\n')


def vault():
    try:
        from server import credential
        present = bool(credential())
    except Exception as e:
        sys.exit('Проверьте Secret Service или Windows Credential Manager: ' + type(e).__name__)
    print('Хранилище доступно. Токен:', 'найден' if present else 'нет')
    return present


def session_env():
    return {k: os.environ[k] for k in ('DBUS_SESSION_BUS_ADDRESS', 'XDG_RUNTIME_DIR') if k in os.environ}


async def doctor():
    print('Python', sys.version.split()[0], PY, flush=True)
    ok = subprocess.call([PY, '-m', 'pip', 'check']) == 0
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from pair import load_config
    present = vault()
    try:
        stations = load_config()['stations']
    except (ValueError, OSError, KeyError):
        stations = {}
    if not stations:
        print('Нет настроенных Станций. Запустите установку.')
    async with stdio_client(StdioServerParameters(command=PY, args=[APP], env=session_env())) as io, ClientSession(*io) as client:
        await client.initialize()
        tools = {t.name for t in (await client.list_tools()).tools}
        print('MCP:', ', '.join(sorted(tools)))
        ok &= tools == {'station_' + s for s in ('status','player','list','say','volume','command')}
        if present:
            for name in stations:
                reply = await client.call_tool('station_status', {'station': name})
                detail = 'Ошибка MCP'
                for part in reply.content if reply.isError else ():
                    text = getattr(part, 'text', '')
                    if 'StationError: ' in text:
                        detail = text.split('StationError: ', 1)[1].split('\n')[0]
                print(repr(name), detail if reply.isError else 'OK')
                ok &= not reply.isError
    return bool(ok and present and stations)


if __name__ == '__main__':
    if sys.argv[1] == 'clients':
        clients()
    elif sys.argv[1] == 'vault':
        vault()
    elif not asyncio.run(doctor()):
        sys.exit(1)
