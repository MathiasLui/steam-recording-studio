"""Optional, explicit Discord webhook requests. Never persist or echo a webhook token."""

import http.client
import json
import os
import re
import secrets


def request(url, file=None, identity=None, progress=lambda value: None):
    match = re.fullmatch(
        r'https://discord\.com/api(?:/v10)?/webhooks/([0-9]+)/([\w.-]{12,})', url, re.ASCII
    )
    if not match:
        raise ValueError('Enter an HTTPS webhook URL copied from Discord.')
    endpoint = f'/api/v10/webhooks/{match[1]}/{match[2]}'
    connection = http.client.HTTPSConnection('discord.com', timeout=40)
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
        if response.status != 200:
            raise ValueError(
                f'Discord returned HTTP {response.status}. Check the webhook and channel upload limit.'
            )
        try:
            data = json.loads(response.read(65536))
            if not isinstance(data, dict) or not str(data.get('channel_id', '')).isdigit():
                raise ValueError
        except ValueError:
            raise ValueError('Unexpected Discord response. Check the channel before retrying.') from None
        return f'{data.get("name") or "Discord"} · Channel {data["channel_id"]} · Server {data.get("guild_id", "unknown")}'
    except (OSError, http.client.HTTPException):
        raise ValueError('Connection failed. Check the channel before retrying.') from None
    finally:
        connection.close()
