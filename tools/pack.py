#!/usr/bin/env python3
"""Turn a release zip (one top folder) into what the installer and XPD expect.
usage: pack.py OWNER/REPO BASE_URL   packs the latest release into site/dl/data.zip and
site/dl/kirklava.xpd, and points the zip link in site/get.htm at it"""
import io, json, os, re, sys, zipfile, urllib.request
repo, base = sys.argv[1], sys.argv[2].rstrip('/') + '/'
api = urllib.request.Request(f'https://api.github.com/repos/{repo}/releases/latest')
if os.environ.get('GITHUB_TOKEN'):
    api.add_header('Authorization', 'Bearer ' + os.environ['GITHUB_TOKEN'])
assets = json.load(urllib.request.urlopen(api))['assets']
zips = [a['browser_download_url'] for a in assets if a['name'].endswith('.zip')]
if len(zips) != 1:
    sys.exit(f'latest release must have exactly one .zip asset, found {len(zips)}')
url = zips[0]
print('packing', url)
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
page = os.path.join(dl, '..', 'get.htm')
html, n = re.subn(r'https://github\.com/[^"]+/releases/[^"]+', lambda m: url, open(page, encoding='latin-1').read())
if n != 1:
    sys.exit('release link not found in get.htm')
open(page, 'w', encoding='latin-1').write(html)
