#!/usr/bin/env python3
"""Plan and assemble the GaggiMate flasher site.

usage: flasher.py plan                 print the branches to build, and whether the live site is out of date
       flasher.py site PREVIEWS OUT    assemble the site in OUT; PREVIEWS holds a folder of .bin files for each built commit
"""
import hashlib
import json
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import time
import urllib.parse
import urllib.request

OFFICIAL = 'jniebuhr/gaggimate'
FORK = os.environ.get('GITHUB_REPOSITORY', 'xaviergmail/gaggimate')
OWNER, REPO = FORK.split('/')
ROOT = pathlib.Path(__file__).resolve().parent
TARGETS = {  # device: prefix of its files in a release, name shown by the installer
    'display': ('display', 'GaggiMate Display'),
    'headless': ('display-headless', 'GaggiMate Headless'),
    'controller': ('board', 'GaggiMate Controller'),
}


def api(path, missing_ok=False):
    result = subprocess.run(['gh', 'api', path], capture_output=True, text=True)
    if missing_ok and 'HTTP 404' in result.stderr:
        return None
    if result.returncode:
        raise RuntimeError(f'gh api {path}: {result.stderr.strip()}')
    return json.loads(result.stdout)


def official_releases():
    releases = {}
    for name, path in (('Stable', 'latest'), ('Nightly', 'tags/nightly')):
        release = api(f'repos/{OFFICIAL}/releases/{path}')
        releases[name] = {
            'tag': release['tag_name'],
            'date': release['published_at'],
            'url': release['html_url'],
            'digests': {asset['name']: asset['digest'] for asset in release['assets']},
        }
    return releases


def preview_branches():
    """Branches of the fork with commits the official master doesn't have."""
    branches = []
    for branch in api(f'repos/{FORK}/branches?per_page=100'):
        name, sha = branch['name'], branch['commit']['sha']
        # 404: no shared history, like the branch this file is on.
        diff = api(f'repos/{FORK}/compare/{OFFICIAL.split("/")[0]}:master...{sha}', missing_ok=True)
        if not diff or not diff['ahead_by']:
            continue
        head = urllib.parse.quote(f'{OWNER}:{name}')
        pulls = api(f'repos/{OFFICIAL}/pulls?state=open&head={head}')
        branches.append({
            'id': f'{re.sub("[^A-Za-z0-9]+", "-", name)}-{sha[:8]}',
            'name': name,
            'sha': sha,
            'date': api(f'repos/{FORK}/commits/{sha}')['commit']['committer']['date'],
            'commits': diff['ahead_by'],
            'url': diff['html_url'],
            'pull': {'number': pulls[0]['number'], 'title': pulls[0]['title'], 'url': pulls[0]['html_url']} if pulls else None,
        })
    return branches


def fingerprint(releases, branches):
    """Changes whenever anything on the site would."""
    source = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    state = json.dumps([releases, branches, source], sort_keys=True)
    return hashlib.sha256(state.encode()).hexdigest()


def live_fingerprint():
    try:
        with urllib.request.urlopen(f'https://{OWNER}.github.io/{REPO}/builds.json?{time.time_ns()}', timeout=30) as reply:
            return json.load(reply)['fingerprint']
    except (OSError, ValueError, KeyError):  # not published yet, or not readable: publish
        return None


def plan():
    branches = preview_branches()
    forced = os.environ.get('GITHUB_EVENT_NAME') == 'workflow_dispatch'
    changed = forced or fingerprint(official_releases(), branches) != live_fingerprint()
    print(f'previews={json.dumps(branches)}')
    print(f'changed={str(changed).lower()}')
    print(f'{"Out of date" if changed else "Up to date"}; previews: {[b["name"] for b in branches]}', file=sys.stderr)


def download(release, folder):
    """Copy a release's firmware and check every file against the digest GitHub lists for it."""
    shutil.rmtree(folder, ignore_errors=True)
    subprocess.run(['gh', 'release', 'download', release['tag'], '--repo', OFFICIAL, '--dir', str(folder),
                    '--pattern', '*.bin', '--pattern', 'version.txt'], check=True)
    for file in folder.iterdir():
        if release['digests'].get(file.name) != f'sha256:{hashlib.sha256(file.read_bytes()).hexdigest()}':
            raise ValueError(f'{release["tag"]}: {file.name} does not match its digest')


def partition_table(data):
    """Offset and size of each partition by name."""
    table = {}
    for i in range(0, len(data) - 27, 32):
        magic, _, _, offset, size, label = struct.unpack_from('<2sBBII16s', data, i)
        if magic != b'\xaa\x50':
            break
        table[label.rstrip(b'\0').decode()] = (offset, size)
    return table


def write_manifests(folder, version, stable):
    """Check one build and write the manifests the installer reads. Returns their paths per device."""
    targets = {}
    for target, (prefix, name) in TARGETS.items():
        partitions = (folder / f'{prefix}-partitions.bin').read_bytes()
        table = partition_table(partitions)
        parts = [  # file, offset, room
            (f'{prefix}-bootloader.bin', 0, 0x8000),
            (f'{prefix}-partitions.bin', 0x8000, 0x1000),
            ('../boot_app0.bin', *table['otadata']),  # start the firmware below, not an earlier over-the-air update
            (f'{prefix}-firmware.bin', *table['app0']),
        ]
        kinds = {'install': parts}
        # An update leaves the settings and files alone, which only works if they stay where they are.
        if not stable or partitions == (stable / f'{prefix}-partitions.bin').read_bytes():
            kinds['update'] = parts[:]
        if (folder / f'{prefix}-filesystem.bin').exists():
            parts.append((f'{prefix}-filesystem.bin', *table['spiffs']))
        for file, _, room in parts:
            data = (folder / file).read_bytes()
            if len(data) > room:
                raise ValueError(f'{folder.name}: {file} does not fit its partition')
            if file.endswith(('bootloader.bin', 'firmware.bin')) and not data.startswith(b'\xe9'):
                raise ValueError(f'{folder.name}: {file} is not an ESP32 image')
            if file.endswith('firmware.bin') and version.encode() not in data:
                raise ValueError(f'{folder.name}: {file} is not version {version}')
        targets[target] = {}
        for kind, files in kinds.items():
            manifest = folder / f'{target}-{kind}.json'
            manifest.write_text(json.dumps({
                'name': name,
                'version': version,
                'funding_url': 'https://ko-fi.com/jniebuhr',
                # Without this the installer erases every device it doesn't recognise.
                'new_install_prompt_erase': kind == 'update',
                'builds': [{'chipFamily': 'ESP32-S3', 'parts': [{'path': f, 'offset': offset} for f, offset, _ in files]}],
            }, indent=2))
            targets[target][kind] = f'firmware/{folder.name}/{manifest.name}'
    return targets


def official_builds(firmware):
    releases = official_releases()
    builds, stable = [], None
    for name, release in releases.items():
        folder = firmware / name.lower()
        download(release, folder)
        version_file = folder / 'version.txt'
        version = version_file.read_text().strip() if version_file.exists() else release['tag']
        # The version in the path keeps browsers from mixing cached files of two builds.
        final = firmware / f'{name.lower()}-{version}'
        shutil.rmtree(final, ignore_errors=True)  # left by an earlier attempt
        folder = folder.rename(final)
        builds.append({'id': name.lower(), 'name': name, 'version': version, 'date': release['date'], 'url': release['url'],
                       'targets': write_manifests(folder, version, stable)})
        stable = stable or folder
    return releases, builds, stable


def preview_build(branch, built, firmware, stable):
    build = {**branch, 'preview': True}
    folder = firmware / branch['id']
    try:
        shutil.copytree(built / branch['sha'], folder)
        version = (folder / 'version.txt').read_text().strip()
        return {**build, 'version': version, 'targets': write_manifests(folder, version, stable)}
    except (OSError, KeyError, ValueError) as error:  # one broken branch must not hold back the others
        print(f'::error title=Preview left out::{branch["name"]}: {error}')  # shown on the page of the workflow run
        shutil.rmtree(folder, ignore_errors=True)
        return {**build, 'failed': f'https://github.com/{FORK}/actions/runs/{os.environ.get("GITHUB_RUN_ID")}'}


def site(built, out):
    branches = json.loads(os.environ['PREVIEWS'])
    shutil.copytree(ROOT / 'site', out)
    library = ROOT / 'node_modules/esp-web-tools'
    shutil.copytree(library / 'dist/web', out / 'esp-web-tools')
    shutil.copy(library / 'LICENSE', out / 'esp-web-tools')
    for attempt in range(1, 6):
        try:
            releases, builds, stable = official_builds(out / 'firmware')
            break
        except (RuntimeError, ValueError, OSError, subprocess.CalledProcessError) as error:
            # The nightly release is replaced file by file, so a copy can catch it halfway.
            print(f'Attempt {attempt}: {error}', file=sys.stderr)
            if attempt == 5:
                raise
            time.sleep(60)
    builds += [preview_build(branch, built, out / 'firmware', stable) for branch in branches]
    (out / 'builds.json').write_text(json.dumps({
        'fingerprint': fingerprint(releases, branches),
        'refreshed': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'builds': builds,
    }, indent=2))


if __name__ == '__main__':
    if sys.argv[1:] == ['plan']:
        plan()
    elif len(sys.argv) == 4 and sys.argv[1] == 'site':
        site(pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3]))
    else:
        sys.exit(__doc__)
