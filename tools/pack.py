#!/usr/bin/env python3
"""Turn a release zip (one top folder) into what the installer and XPD expect.
usage: pack.py RELEASE_URL BASE_URL   writes site/dl/data.zip and site/dl/kirklava.xpd"""
import io, os, sys, zipfile, urllib.request
url, base = sys.argv[1], sys.argv[2].rstrip('/') + '/'
dl = os.path.join(os.path.dirname(__file__), '..', 'site', 'dl') + '/'
src = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(url).read()))
with zipfile.ZipFile(dl + 'data.zip', 'w', zipfile.ZIP_DEFLATED) as out:
    for i in src.infolist():
        rest = i.filename.split('/', 1)[-1]
        if rest:
            out.writestr('PSP/GAME/KIRKLAVA/' + rest, b'' if i.is_dir() else src.read(i))
kb = sum((os.path.getsize(dl + f) + 1023) // 1024 for f in ('EBOOT.PBP', 'data.zip'))
open(dl + 'kirklava.xpd', 'w', newline='\r\n').write(
    f'[Info]\nEID=gdp#\nDesc=KIRK Lava Lamp\nSize={kb}\nCode=KIRKLAVAINST\n'
    f'AName=EBOOT.PBP\nFName=data.zip\nNPage={base}done.htm\n\n'
    f'[File]\nA={base}dl/EBOOT.PBP\nC={base}dl/data.zip\n')
