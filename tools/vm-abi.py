#!/usr/bin/env python3
"""The Dart VM's snapshot hash and kernel format version, for dependents
that ship Dart snapshots (an app-jit snapshot, like the flutter tool's,
only loads in a VM with the same snapshot hash; kernel files need the same
kernel format version).

    vm-abi.py source <sdk-source-root>
        Prints "snapshot_hash=<md5>" and "kernel_format=<n>" for a (patched)
        Dart source tree. The hash is computed like the Dart build does
        (tools/make_version.py, MakeSnapshotHashString): the MD5 of the files
        listed in VM_SNAPSHOT_FILES, which is read from the tree's own
        make_version.py.

    vm-abi.py binary <dart-executable>
        Prints "snapshot_hash=<md5>" as compiled into a dart binary: the one
        NUL-delimited 32-digit hex string in it. Fails if there isn't exactly
        one.

    vm-abi.py compare <old> <new> <old-version> <new-version>
        Prints Markdown lines comparing two vm-abi.txt files (the output of
        "source"; <old> may lack kernel_format).
"""
import ast
import hashlib
import os
import re
import sys

KERNEL_RE = re.compile(rb'kSupportedKernelFormatVersion\s*=\s*(\d+)\s*;')
HASH_RE = re.compile(rb'\x00([0-9a-f]{32})\x00')


def snapshot_files(root):
    """VM_SNAPSHOT_FILES from the tree's tools/make_version.py."""
    with open(os.path.join(root, 'tools', 'make_version.py')) as f:
        tree = ast.parse(f.read())
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and getattr(node.targets[0], 'id', None) == 'VM_SNAPSHOT_FILES'):
            return ast.literal_eval(node.value)
    raise SystemExit('VM_SNAPSHOT_FILES not found in tools/make_version.py')


def source(root):
    h = hashlib.md5()
    for name in snapshot_files(root):
        with open(os.path.join(root, 'runtime', 'vm', name), 'rb') as f:
            h.update(f.read())
    with open(os.path.join(root, 'runtime', 'vm', 'kernel_binary.h'), 'rb') as f:
        m = KERNEL_RE.search(f.read())
    if not m:
        raise SystemExit('kSupportedKernelFormatVersion not found in runtime/vm/kernel_binary.h')
    print(f'snapshot_hash={h.hexdigest()}')
    print(f'kernel_format={m.group(1).decode()}')


def binary(path):
    with open(path, 'rb') as f:
        found = sorted({m.group(1).decode() for m in HASH_RE.finditer(f.read())})
    if len(found) != 1:
        raise SystemExit(f'{path}: expected one snapshot hash, found {len(found)}: {found}')
    print(f'snapshot_hash={found[0]}')


def read(path):
    values = {}
    with open(path) as f:
        for line in f:
            key, sep, value = line.strip().partition('=')
            if sep:
                values[key] = value
    return values


def compare(old_path, new_path, old_version, new_version):
    old, new = read(old_path), read(new_path)
    oh, nh = old.get('snapshot_hash'), new['snapshot_hash']
    if oh == nh:
        print(f'- VM snapshot hash: unchanged from {old_version} (`{nh}`). '
              'App-jit snapshots built with Dart '
              f'{old_version} (such as the flutter tool\'s) still load.')
    else:
        print(f'- VM snapshot hash: **changed** from {old_version} '
              f'(`{oh}` -> `{nh}`). Ports that ship app-jit snapshots built '
              'with lang/dart (such as Flutter) need a PORTREVISION bump in '
              'the same commit.')
    ok, nk = old.get('kernel_format'), new['kernel_format']
    if ok is None:
        print(f'- Kernel format: {nk} (the {old_version} release has no '
              'vm-abi.txt to compare with).')
    elif ok == nk:
        print(f'- Kernel format: unchanged from {old_version} ({nk}).')
    else:
        print(f'- Kernel format: **changed** from {old_version} ({ok} -> '
              f'{nk}). Kernel snapshots built with lang/dart {old_version} no '
              'longer load.')


def main():
    args = sys.argv[1:]
    if args[:1] == ['source'] and len(args) == 2:
        source(args[1])
    elif args[:1] == ['binary'] and len(args) == 2:
        binary(args[1])
    elif args[:1] == ['compare'] and len(args) == 5:
        compare(*args[1:])
    else:
        raise SystemExit(__doc__)


if __name__ == '__main__':
    main()
