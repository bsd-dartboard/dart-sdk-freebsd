#!/usr/bin/env python3
"""Decide what the release workflow builds, and with what.

    release-plan.py next              the next tag to build, if any
    release-plan.py resolve <tag>     everything needed to build <tag>

"next" looks for the oldest stable Dart release (X.Y.Z) newer than the newest
stable release in this repository. If none of the FreeBSD SDKs we have is new
enough to host its build (DEPS pins one, sdk_tag), it walks the chain back to
the pinned version, and builds that first. Prints target= (what to build
now) and final= (the stable release it leads to), or nothing.

"resolve" prints, for one tag: commit, version, prerelease (true/false),
pin (the version DEPS pins), host_url and host_sha256 (the FreeBSD SDK to
build with: the oldest one at least as new as the pin), and patches (the
directory under patches/ whose series applies: patches/<tag> if it exists,
otherwise the newest one for the same X.Y that isn't newer than the tag).

Outputs go to $GITHUB_OUTPUT when set, and to stdout. Reads the
repository's releases through the GitHub API ($GITHUB_REPOSITORY, with
$GH_TOKEN if set), and dart-lang/sdk's tags with git ls-remote.
"""
import json
import os
import re
import subprocess
import sys
import urllib.request

UPSTREAM = 'https://github.com/dart-lang/sdk.git'
RAW = 'https://raw.githubusercontent.com/dart-lang/sdk'
# Stable releases older than this aren't built (the patch sets start here).
MIN_STABLE = '3.14.1'
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXTRA_HOSTS = os.path.join(ROOT, '.github', 'release', 'extra-hosts.txt')
VERSION_RE = re.compile(r'^(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.]+))?$')


def vkey(v):
    """Sort key for a Dart version: X.Y.Z-pre < X.Y.Z, pre parts compared
    numerically where they are numbers (semver)."""
    m = VERSION_RE.match(v)
    if not m:
        raise ValueError(f'not a Dart version: {v}')
    pre = m.group(4)
    pre_key = ()
    if pre:
        pre_key = tuple((0, int(p), '') if p.isdigit() else (1, 0, p)
                        for p in pre.split('.'))
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)),
            0 if pre else 1, pre_key)


def is_stable(v):
    m = VERSION_RE.match(v)
    return bool(m) and m.group(4) is None


_tags = None


def upstream_tags():
    """{tag: commit} for dart-lang/sdk's version tags (peeled)."""
    global _tags
    if _tags is None:
        out = subprocess.run(['git', 'ls-remote', '--tags', UPSTREAM],
                             check=True, capture_output=True, text=True).stdout
        tags = {}
        for line in out.splitlines():
            sha, ref = line.split('\t')
            name = ref[len('refs/tags/'):]
            if name.endswith('^{}'):
                tags[name[:-3]] = sha          # the commit an annotated tag points at
            elif name not in tags:
                tags[name] = sha
        _tags = {t: c for t, c in tags.items() if VERSION_RE.match(t)}
    return _tags


def http_get(url, token=None):
    req = urllib.request.Request(url, headers={'User-Agent': 'release-plan'})
    if token:
        req.add_header('Authorization', f'Bearer {token}')
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def pin(tag):
    """The version DEPS pins as the host SDK (sdk_tag) at <tag>."""
    deps = http_get(f'{RAW}/{tag}/DEPS').decode()
    m = re.search(r'"sdk_tag":\s*"([^"]+)"', deps)
    if not m:
        raise SystemExit(f'{tag}: no sdk_tag in DEPS')
    value = m.group(1)
    if value.startswith('version:'):
        return value[len('version:'):]
    if value.startswith('git_revision:'):
        sha = value[len('git_revision:'):]
        named = [t for t, c in upstream_tags().items() if c == sha]
        if named:
            return max(named, key=vkey)
        raise SystemExit(f'{tag}: sdk_tag {value} is not a tagged version')
    raise SystemExit(f'{tag}: unknown sdk_tag form {value}')


def releases():
    """{version: release} for this repository's releases."""
    repo = os.environ['GITHUB_REPOSITORY']
    token = os.environ.get('GH_TOKEN')
    out, page = {}, 1
    while True:
        data = json.loads(http_get(
            f'https://api.github.com/repos/{repo}/releases?per_page=100&page={page}',
            token))
        if not data:
            return out
        for r in data:
            if VERSION_RE.match(r['tag_name']):
                out[r['tag_name']] = r
        page += 1


def hosts():
    """{version: (url, sha256 or '')}: FreeBSD amd64 SDKs that can host a
    build. Releases here, plus the ones listed in extra-hosts.txt."""
    out = {}
    for v, r in releases().items():
        name = f'dart-sdk-{v}-bootstrap-freebsd15-amd64.tar.xz'
        for a in r['assets']:
            if a['name'] == name:
                out[v] = (a['browser_download_url'], '')
    if os.path.exists(EXTRA_HOSTS):
        for line in open(EXTRA_HOSTS):
            line = line.split('#')[0].split()
            if line:
                v, url, sha = line
                out.setdefault(v, (url, sha))
    return out


def host_for(tag, available):
    """The oldest available SDK at least as new as <tag>'s pin."""
    p = vkey(pin(tag))
    ok = [v for v in available if vkey(v) >= p]
    return min(ok, key=vkey) if ok else None


def patches_for(tag):
    base = os.path.join(ROOT, 'patches')
    if os.path.isdir(os.path.join(base, tag)):
        return f'patches/{tag}'
    m = VERSION_RE.match(tag)
    same_line = [d for d in os.listdir(base)
                 if VERSION_RE.match(d) and d.split('.')[:2] == [m.group(1), m.group(2)]
                 and vkey(d) <= vkey(tag)]
    return f'patches/{max(same_line, key=vkey)}' if same_line else ''


def emit(pairs):
    out = os.environ.get('GITHUB_OUTPUT')
    for k, v in pairs.items():
        print(f'{k}={v}')
        if out:
            with open(out, 'a') as f:
                f.write(f'{k}={v}\n')


def cmd_next():
    have = releases()
    stable_have = [v for v in have if is_stable(v)]
    newest = max(stable_have, key=vkey) if stable_have else MIN_STABLE
    todo = sorted((t for t in upstream_tags() if is_stable(t)
                   and vkey(t) > vkey(newest) and vkey(t) >= vkey(MIN_STABLE)),
                  key=vkey)
    if not todo:
        print(f'nothing to build (newest stable release here: {newest})')
        return
    final = todo[0]
    available = hosts()
    target, seen = final, set()
    while host_for(target, available) is None:
        seen.add(target)
        target = pin(target)
        if target in seen or target not in upstream_tags():
            raise SystemExit(f'no host SDK for the chain to {final} (stuck at {target})')
    emit({'target': target, 'final': final})


def cmd_resolve(tag):
    tags = upstream_tags()
    if tag not in tags:
        raise SystemExit(f'{tag} is not a dart-lang/sdk version tag')
    available = hosts()
    h = host_for(tag, available)
    if h is None:
        raise SystemExit(f'{tag}: no FreeBSD SDK at least as new as its pin {pin(tag)}')
    url, sha = available[h]
    emit({'tag': tag, 'commit': tags[tag], 'version': tag,
          'prerelease': 'false' if is_stable(tag) else 'true',
          'pin': pin(tag), 'host_version': h, 'host_url': url, 'host_sha256': sha,
          'patches': patches_for(tag)})


if __name__ == '__main__':
    if sys.argv[1:2] == ['next'] and len(sys.argv) == 2:
        cmd_next()
    elif sys.argv[1:2] == ['resolve'] and len(sys.argv) == 3:
        cmd_resolve(sys.argv[2])
    else:
        raise SystemExit(__doc__)
