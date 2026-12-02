#!/usr/bin/env python3
"""Compare FreeBSD test results with Dart's own Linux test bots.

    compare-results.py find-build <commit>
        Finds the build of Dart's vm-linux-release-x64 bots (stable, beta,
        dev or main) that tested <commit>, and prints "<builder> <build>",
        or nothing. The bots publish every build's results in the public
        gs://dart-test-results bucket.

    compare-results.py summary <test.log> <builder> <build> <version> <out.md>
        Writes the test summary: totals, and the tests that fail on FreeBSD
        but pass on the bots, with the reason when it is a known platform
        difference (.github/release/known-differences.txt). <builder> and
        <build> may be "-" when no bot build tested the commit.

<test.log> is the output of tools/test.py -p line: "Done <config> <arch>
<test>: pass|fail" per test, where "fail" means the result didn't match
the status files. The bots record the same as "matches".
"""
import json
import os
import re
import sys
import urllib.request

BUCKET = 'https://storage.googleapis.com/dart-test-results/builders'
BUILDERS = ['vm-linux-release-x64-stable', 'vm-linux-release-x64-beta',
            'vm-linux-release-x64-dev', 'vm-linux-release-x64']
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KNOWN = os.path.join(ROOT, '.github', 'release', 'known-differences.txt')
DONE_RE = re.compile(r'^Done \S+ \S+ (\S+): (\w+)$')


def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'compare-results'})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read().decode()


def find_build(commit, depth=80):
    for builder in BUILDERS:
        try:
            latest = int(get(f'{BUCKET}/{builder}/latest').strip())
        except Exception:
            continue
        for n in range(latest, max(latest - depth, 0), -1):
            try:
                if get(f'{BUCKET}/{builder}/{n}/revision').strip() == commit:
                    return builder, n
            except Exception:
                continue
    return None


def freebsd_results(path):
    out = {}
    for line in open(path, errors='replace'):
        m = DONE_RE.match(line.strip())
        if m:
            out[m.group(1)] = m.group(2) == 'pass'
    return out


def bot_results(builder, build):
    results, flaky = {}, set()
    for line in get(f'{BUCKET}/{builder}/{build}/results.json').splitlines():
        if line.strip():
            r = json.loads(line)
            results[r['name']] = r['matches']
    try:
        for line in get(f'{BUCKET}/{builder}/{build}/flaky.json').splitlines():
            if line.strip():
                r = json.loads(line)
                if r.get('active', True):
                    flaky.add(r['name'])
    except Exception:
        pass
    return results, flaky


def known_reasons():
    out = []
    if os.path.exists(KNOWN):
        for line in open(KNOWN):
            line = line.rstrip('\n')
            if line.strip() and not line.startswith('#'):
                name, _, reason = line.partition(' ')
                out.append((name, reason.strip()))
    return out


def reason_for(test, known):
    for name, reason in known:
        if test == name or test.startswith(name + '/'):
            return reason
    return ''


def summary(log, builder, build, version, out_path):
    fb = freebsd_results(log)
    passed = sum(fb.values())
    failed = sorted(t for t, ok in fb.items() if not ok)
    lines = [f'## Tests: Dart {version} on FreeBSD 15.1 (amd64)', '',
             'Suites `vm`, `standalone`, `ffi`, `lib`, `corelib` and `language`, '
             'release build, `vm/dartk`, with the port\'s patches.', '',
             f'**{passed:,} of {len(fb):,} pass, {len(failed):,} fail.**', '']
    if builder == '-':
        lines += ['No Dart bot build tested this commit, so the failures '
                  'below are not compared with Linux.', '']
        lines += ['```'] + failed + ['```']
    else:
        bot, flaky = bot_results(builder, build)
        url = f'{BUCKET}/{builder}/{build}/results.json'
        common = [t for t in fb if t in bot]
        bot_fail = [t for t in common if not bot[t]]
        only_bsd = [t for t in failed if bot.get(t) is True]
        shared = [t for t in failed if bot.get(t) is False]
        no_bot = [t for t in failed if t not in bot]
        known = known_reasons()
        lines += [f'Compared with Dart\'s Linux bot `{builder}`, build {build} '
                  f'([results]({url})), which ran {len(common):,} of these tests '
                  f'on the same commit and failed {len(bot_fail):,}.', '',
                  f'- Fail on both: {len(shared):,}',
                  f'- Fail only on FreeBSD: {len(only_bsd):,}',
                  f'- Fail on FreeBSD, not run by the bot: {len(no_bot):,}', '']
        if only_bsd or no_bot:
            lines += ['| Test | On the bot | Known reason |', '|---|---|---|']
            for t in only_bsd + no_bot:
                where = 'not run' if t in no_bot else ('passes (flaky there)' if t in flaky else 'passes')
                lines.append(f'| `{t}` | {where} | {reason_for(t, known) or "**unexplained**"} |')
            lines.append('')
        if shared:
            lines += ['<details><summary>Failing on both</summary>', '', '```'] + shared + ['```', '', '</details>', '']
    open(out_path, 'w').write('\n'.join(lines))
    print('\n'.join(lines))


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['find-build'] and len(a) == 2:
        found = find_build(a[1])
        if found:
            print(f'{found[0]} {found[1]}')
    elif a[:1] == ['summary'] and len(a) == 6:
        summary(*a[1:])
    else:
        raise SystemExit(__doc__)
