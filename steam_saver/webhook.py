"""Optional, explicit channel webhook requests. Never persist or echo a webhook token."""

import http.client
import json
import os
import re
import secrets


def endpoint_for(url, service):
    match = re.fullmatch(
        r'https://([a-zA-Z0-9][a-zA-Z0-9.-]*(?::[0-9]{1,5})?)((?:/api)?(?:/v[0-9]+)?/webhooks/[0-9]+/[\w.-]{12,})',
        url,
        re.ASCII,
    )
    if not match:
        raise ValueError(f'Enter an HTTPS webhook URL copied from {service}.')
    host, path = match.groups()
    if service == 'Discord':
        if host != 'discord.com' or not path.startswith(('/api/webhooks/', '/api/v10/webhooks/')):
            raise ValueError('Enter an official Discord webhook URL.')
        path = path.replace('/api/webhooks/', '/api/v10/webhooks/')
    elif service != 'Fluxer':
        raise ValueError('Unknown service')
    return host, path


def request(url, file=None, identity=None, progress=lambda value: None, *, service='Discord'):
    host, endpoint = endpoint_for(url, service)
    connection = http.client.HTTPSConnection(host, timeout=40)
    try:
        headers = {'User-Agent': 'SteamRecordingStudio (desktop)'}
        if file is None:
            connection.request('GET', endpoint, headers=headers)
        else:
            boundary = secrets.token_hex(18)
            filename = re.sub(r'[^a-zA-Z0-9_. -]', '_', file.name)
            start = (
                f'--{boundary}\r\nContent-Disposition: form-data; name="files[0]"; filename="{filename}"\r\n'
                'Content-Type: video/mp4\r\n\r\n'
            ).encode()
            end = f'\r\n--{boundary}--\r\n'.encode()
            if service == 'Fluxer':
                payload = json.dumps({'attachments': [{'id': '0', 'filename': filename}]})
                start = (
                    f'--{boundary}\r\nContent-Disposition: form-data; name="payload_json"\r\n\r\n{payload}\r\n'
                ).encode() + start
            with file.open('rb') as stream:
                info = os.fstat(stream.fileno())
                if (info.st_size, info.st_mtime_ns, info.st_ino) != identity:
                    raise ValueError('The file has changed. Export again before posting.')
                headers.update(
                    {
                        'Content-Type': f'multipart/form-data; boundary={boundary}',
                        'Content-Length': str(len(start) + info.st_size + len(end)),
                    }
                )

                def body():
                    yield start
                    while chunk := stream.read(256 * 1024):
                        yield chunk
                        progress(stream.tell() / info.st_size)
                    yield end

                connection.request('POST', endpoint + '?wait=true', body=body(), headers=headers)
        response = connection.getresponse()
        if response.status == 204 and file:
            return 'Accepted'
        if response.status != 200:
            raise ValueError(
                f'{service} returned HTTP {response.status}. Check the webhook and channel upload limit.'
            )
        try:
            data = json.loads(response.read(65536))
            if not isinstance(data, dict) or not str(data.get('channel_id', '')).isdigit():
                raise ValueError
        except ValueError:
            raise ValueError(
                f'Unexpected {service} response. Check the channel before retrying.'
            ) from None
        return f'{host}\n{data.get("name") or service} · Channel {data["channel_id"]} · Server {data.get("guild_id", "unknown")}'
    except (OSError, http.client.HTTPException):
        raise ValueError('Connection failed. Check the channel before retrying.') from None
    finally:
        connection.close()
