#!/usr/bin/env python3
"""Update lang/dart to a Dart version that has a release in this repository.

    port-update.py <version>

Run from the repository root. Changes, in place:
- lang/dart/Makefile: DISTVERSION, and BOOTSTRAP_VERSION when it has to
  move (see below); also turns the single MASTER_SITES into the :src and
  :bootstrap groups this needs, once.
- lang/dart/distinfo: from the releases' asset digests and sizes.
- lang/dart/pkg-plist: from the file list of <version>'s amd64 SDK.
- patches/<version>: a copy of the patch set the release was built with,
  when there is no patches/<version> yet.
lang/dart/files is not touched: regenerate it from patches/<version> with
tools/to-makepatch.sh on FreeBSD.

BOOTSTRAP_VERSION stays where it is as long as that SDK can build
<version>, i.e. is at least the version <version>'s DEPS pins. Its release
then already has bootstraps for every architecture. When the pin moves past
it, it becomes the oldest release with a bootstrap for every architecture in
ONLY_FOR_ARCHS that is at least the pin; if there is none, this stops.
"""
import importlib.util
import json
import os
import re
import sys
import tarfile
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = os.path.join(ROOT, 'lang', 'dart')
OWNER_REPO = 'bsd-dartboard/dart-sdk-freebsd'
DL = f'https://github.com/{OWNER_REPO}/releases/download'

_spec = importlib.util.spec_from_file_location(
    'release_plan', os.path.join(ROOT, 'tools', 'release-plan.py'))
plan = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(plan)

OLD_SITES = re.compile(
    r'^MASTER_SITES=\t[^\n]*\n'
    r'DISTFILES=\tdart-sdk-\$\{DISTVERSION\}-src\$\{EXTRACT_SUFX\} \\\n'
    r'\t\tdart-sdk-\$\{BOOTSTRAP_VERSION\}-bootstrap-freebsd15-\$\{ARCH\}\$\{EXTRACT_SUFX\}\n',
    re.M)
NEW_SITES = (
    'MASTER_SITES=\t' + DL + '/${DISTVERSION}/:src \\\n'
    '\t\t' + DL + '/${BOOTSTRAP_VERSION}/:bootstrap\n'
    'DISTFILES=\tdart-sdk-${DISTVERSION}-src${EXTRACT_SUFX}:src \\\n'
    '\t\tdart-sdk-${BOOTSTRAP_VERSION}-bootstrap-freebsd15-${ARCH}${EXTRACT_SUFX}:bootstrap\n')
OLD_MAKESUM = ('DISTFILES=\tdart-sdk-${DISTVERSION}-src${EXTRACT_SUFX} \\\n'
               '\t\t${ONLY_FOR_ARCHS:@a@dart-sdk-${BOOTSTRAP_VERSION}-bootstrap-freebsd15-'
               '${a}${EXTRACT_SUFX}@}')
NEW_MAKESUM = ('DISTFILES=\tdart-sdk-${DISTVERSION}-src${EXTRACT_SUFX}:src \\\n'
               '\t\t${ONLY_FOR_ARCHS:@a@dart-sdk-${BOOTSTRAP_VERSION}-bootstrap-freebsd15-'
               '${a}${EXTRACT_SUFX}:bootstrap@}')
OLD_BOOTSTRAP_COMMENT = '# the source, and docs/bootstrap.md describes the bootstraps.\n'
NEW_BOOTSTRAP_COMMENT = (
    '# the source, and docs/bootstrap.md describes the bootstraps.\n'
    '# BOOTSTRAP_VERSION is an earlier release whose SDK can build this one (it is\n'
    '# at least the version DEPS pins), so patch releases reuse its bootstraps.\n')


def write(path, text):
    """Write with LF line endings on every system (ports files are LF)."""
    with open(path, 'w', newline='') as f:
        f.write(text)


def var(makefile, name):
    m = re.search(rf'^{name}=\t+(\S+)$', makefile, re.M)
    return m.group(1) if m else None


def set_var(makefile, name, value):
    return re.sub(rf'^({name}=\t+)\S+$', lambda m: m.group(1) + value, makefile,
                  count=1, flags=re.M)


def assets(version):
    """{name: (size, sha256)} for the release <version>."""
    token = os.environ.get('GH_TOKEN')
    data = json.loads(plan.http_get(
        f'https://api.github.com/repos/{OWNER_REPO}/releases/tags/{version}', token))
    out = {}
    for a in data['assets']:
        digest = a.get('digest') or ''
        out[a['name']] = (a['size'], digest.split(':', 1)[1] if digest.startswith('sha256:') else '')
    return out


def bootstrap_name(version, arch):
    return f'dart-sdk-{version}-bootstrap-freebsd15-{arch}.tar.xz'


def choose_bootstrap(version, current, archs):
    pin = plan.vkey(plan.pin(version))
    if current and plan.vkey(current) >= pin:
        return current
    candidates = []
    for v in plan.releases():
        if plan.vkey(v) >= pin and plan.vkey(v) <= plan.vkey(version):
            have = assets(v)
            if all(bootstrap_name(v, a) in have for a in archs):
                candidates.append(v)
    if not candidates:
        raise SystemExit(f'{version} pins {plan.pin(version)}: no release has a bootstrap '
                         f'for all of {" ".join(archs)} at least that new. Build the missing '
                         f'ones (docs/bootstrap.md) and add them to a release first.')
    return min(candidates, key=plan.vkey)


def write_distinfo(version, boot, archs):
    lines = [f'TIMESTAMP = {int(time.time())}']
    src_assets, boot_assets = assets(version), assets(boot)
    files = [(f'dart-sdk-{version}-src.tar.xz', src_assets)]
    files += [(bootstrap_name(boot, a), boot_assets) for a in archs]
    for name, have in files:
        if name not in have or not have[name][1]:
            raise SystemExit(f'{name}: not in its release, or no digest')
        size, sha = have[name]
        lines += [f'SHA256 (dart/{name}) = {sha}', f'SIZE (dart/{name}) = {size}']
    write(os.path.join(PORT, 'distinfo'), '\n'.join(lines) + '\n')


def write_plist(version):
    url = f'{DL}/{version}/{bootstrap_name(version, "amd64")}'
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'sdk.tar.xz')
        req = urllib.request.Request(url, headers={'User-Agent': 'port-update'})
        with urllib.request.urlopen(req, timeout=600) as r, open(path, 'wb') as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        with tarfile.open(path) as t:
            names = [m.name for m in t.getmembers() if not m.isdir()]
    files = sorted('lib/dart/' + n[len('dart-sdk/'):] for n in names
                   if n.startswith('dart-sdk/') and not n.endswith('.sym'))
    write(os.path.join(PORT, 'pkg-plist'),
          '\n'.join(['bin/dart', 'bin/dartaotruntime'] + files) + '\n')


def main(version):
    mk_path = os.path.join(PORT, 'Makefile')
    mk = open(mk_path, newline='').read()
    old_version, current_boot = var(mk, 'DISTVERSION'), var(mk, 'BOOTSTRAP_VERSION')
    archs = re.search(r'^ONLY_FOR_ARCHS=\t+(.+)$', mk, re.M).group(1).split()
    boot = choose_bootstrap(version, current_boot, archs)
    if OLD_SITES.search(mk):
        mk = OLD_SITES.sub(lambda m: NEW_SITES, mk, count=1)
        mk = mk.replace(OLD_MAKESUM, NEW_MAKESUM)
        mk = mk.replace(OLD_BOOTSTRAP_COMMENT, NEW_BOOTSTRAP_COMMENT)
    mk = mk.replace('https://github.com/pattems/dart-sdk-freebsd', f'https://github.com/{OWNER_REPO}')
    mk = set_var(mk, 'DISTVERSION', version)
    mk = set_var(mk, 'BOOTSTRAP_VERSION', boot)
    mk = re.sub(r'^PORTREVISION=\t+\S+\n', '', mk, flags=re.M)
    write(mk_path, mk)
    write_distinfo(version, boot, archs)
    write_plist(version)
    patches = plan.patches_for(version)
    if not patches:
        raise SystemExit(f'no patch set for {version}')
    target = os.path.join(ROOT, 'patches', version)
    if patches != f'patches/{version}':
        os.makedirs(target)
        src = os.path.join(ROOT, patches)
        for n in sorted(os.listdir(src)):
            if n.endswith('.patch'):
                open(os.path.join(target, n), 'wb').write(open(os.path.join(src, n), 'rb').read())
    plan.emit({'old_version': old_version, 'version': version, 'bootstrap_version': boot,
               'patches_from': patches})


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
