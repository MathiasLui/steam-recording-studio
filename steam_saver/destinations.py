"""Named destinations. Only labels, services and opaque IDs go in the local index."""

import json
import os
import re
import subprocess
from pathlib import Path
from uuid import uuid4

from .runtime import tool_environment
from .webhook import endpoint_for


def windows_secret(action, uid, value):
    import ctypes as c
    from ctypes import wintypes as w

    class Credential(c.Structure):
        _fields_ = [
            ('flags', w.DWORD),
            ('kind', w.DWORD),
            ('target', w.LPWSTR),
            ('comment', w.LPWSTR),
            ('last_written', w.FILETIME),
            ('size', w.DWORD),
            ('blob', c.c_void_p),
            ('persist', w.DWORD),
            ('count', w.DWORD),
            ('attributes', c.c_void_p),
            ('alias', w.LPWSTR),
            ('user', w.LPWSTR),
        ]

    api = c.WinDLL('advapi32', use_last_error=True)
    name = 'SteamRecordingStudio/webhook/' + uid
    generic = 1
    if action == 'store':
        data = c.create_string_buffer(value.encode())
        entry = Credential(
            kind=generic,
            target=name,
            user='Steam Recording Studio',
            size=len(data.raw) - 1,
            blob=c.addressof(data),
            persist=2,
        )
        ok = api.CredWriteW(c.byref(entry), 0)
    elif action == 'clear':
        ok = api.CredDeleteW(name, generic, 0)
        if not ok and c.get_last_error() == 1168:
            return None
    else:
        entry = c.POINTER(Credential)()
        ok = api.CredReadW(name, generic, 0, c.byref(entry))
        if ok:
            try:
                return c.string_at(entry.contents.blob, entry.contents.size).decode()
            finally:
                api.CredFree(entry)
    if not ok:
        raise ValueError('Windows Credential Manager could not access the webhook.')
    return None


def secret(action, uid, value=''):
    if not re.fullmatch('[a-f0-9]{32}', uid):
        raise ValueError('Invalid destination ID.')
    if os.name == 'nt':
        return windows_secret(action, uid, value)
    args = ['secret-tool', action]
    if action == 'store':
        args += ['--label=Steam Recording Studio webhook']
    args += ['application', 'steam-recording-studio', 'webhook', uid]
    try:
        result = subprocess.run(
            args,
            input=value.encode(),
            capture_output=True,
            env=tool_environment(),
            timeout=45,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError(
            'Saving requires secret-tool and an unlocked desktop keyring. You can paste a session URL instead.'
        ) from None
    if result.returncode and not (action == 'clear' and not result.stderr):
        raise ValueError(
            'Could not access the webhook. Check your desktop keyring or paste a session URL.'
        )
    if action == 'lookup':
        return result.stdout.decode().strip()
    return None


class Destinations:
    def __init__(self, state_dir):
        self.path = Path(state_dir) / 'destinations.json'
        try:
            self.items = json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(self.items, dict) or not all(
                re.fullmatch('[a-f0-9]{32}', uid)
                and isinstance(row, dict)
                and row.get('service') in ('Discord', 'Fluxer')
                and isinstance(row.get('name'), str)
                for uid, row in self.items.items()
            ):
                raise ValueError
        except FileNotFoundError:
            self.items = {}
        except (ValueError, OSError):
            raise ValueError(
                'Could not read the saved destinations. You can still paste a session URL.'
            ) from None

    def write(self, items):
        temp = self.path.with_suffix('.tmp')
        temp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding='utf-8')
        temp.replace(self.path)
        self.items = items

    def named(self, service, name, uid=None):
        name = name.strip()
        if (
            not name
            or len(name) > 60
            or '/' in name
            or '://' in name
            or re.search(r'[a-zA-Z0-9_-]{45,}', name)
        ):
            raise ValueError('Use a short name without a URL or token.')
        if any(
            key != uid and row['service'] == service and row['name'].casefold() == name.casefold()
            for key, row in self.items.items()
        ):
            raise ValueError('Choose a different name for this service.')
        return {'name': name, 'service': service}

    def add(self, service, name, url):
        endpoint_for(url, service)
        row = self.named(service, name)
        uid = uuid4().hex
        secret('store', uid, url)
        try:
            self.write({**self.items, uid: row})
        except OSError:
            secret('clear', uid)
            raise
        return uid

    def get(self, uid):
        url = secret('lookup', uid)
        endpoint_for(url, self.items[uid]['service'])
        return url

    def rename(self, uid, name):
        self.write({**self.items, uid: self.named(self.items[uid]['service'], name, uid)})

    def remove(self, uid):
        secret('clear', uid)
        self.write({k: v for k, v in self.items.items() if k != uid})
