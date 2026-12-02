# dart-sdk-freebsd

A FreeBSD port of the [Dart SDK](https://dart.dev/), `lang/dart`. It builds the full SDK natively on FreeBSD: the VM, the `dart` tool (`create`, `pub`, `analyze`, `format`, `test`, `run`) and the compilers (`dart compile exe`, `js` and `wasm`).

**Status:** `lang/dart` is in the FreeBSD ports tree (see [FreshPorts](https://www.freshports.org/lang/dart/) for its current version); this repository holds the port's next version (`DISTVERSION` in [`lang/dart/Makefile`](lang/dart/Makefile)). It needs FreeBSD 14.5 or later. Every release is built and tested on amd64 by CI (see [Tests](#tests)). On aarch64, FreeBSD's package builders build the port natively; reports from aarch64 hardware are welcome.

## Installing

Use `lang/dart` from this repository as a ports overlay. With poudriere:

```sh
git clone https://github.com/bsd-dartboard/dart-sdk-freebsd.git /usr/local/dart-sdk-freebsd
poudriere ports -c -p dart -m null -M /usr/local/dart-sdk-freebsd
poudriere bulk -j <jail> -O dart lang/dart
```

Or copy `lang/dart` into a ports tree and run `make install` there.

The SDK installs to `/usr/local/lib/dart`, with `dart` and `dartaotruntime` linked into `/usr/local/bin`.

## What the port downloads

The port needs two files: the Dart SDK's source, and an already-built Dart SDK to run the Dart parts of the build (like the bootstrap compiler `lang/go` and `lang/rust` use). Dart publishes neither a source tarball nor FreeBSD binaries, so both come from this repository's [releases](https://github.com/bsd-dartboard/dart-sdk-freebsd/releases). CI publishes one for every stable Dart release, usually within a day:

- **`dart-sdk-<version>-src.tar.xz`, the source:** the Dart SDK at the release tag, with the dependencies from its `DEPS` file, made by [`tools/make-dist.sh`](tools/make-dist.sh). The prebuilt Linux and macOS toolchains are left out; the port uses FreeBSD's clang, gn and ninja. The script pins its tools, so with the same GNU tar and xz versions it reproduces the published file byte for byte.
- **`dart-sdk-<version>-bootstrap-freebsd15-<arch>.tar.xz`, the bootstrap:** a compiled Dart SDK for FreeBSD. The build runs it but doesn't install it. CI builds the amd64 one with an earlier FreeBSD SDK; the aarch64 one is built as [`docs/bootstrap.md`](docs/bootstrap.md) describes. The port doesn't need a new bootstrap for every version: `BOOTSTRAP_VERSION` names an earlier release whose SDK can still build this one, so patch releases reuse its bootstraps for every architecture.

The very first bootstrap came from Linux, and so did the first source distfile, before it was replaced by a FreeBSD-made one; [`initial-bootstrap/`](initial-bootstrap/) records how.

## The patches

The port applies its changes from [`lang/dart/files/`](lang/dart/files/): ordinary `make makepatch` patches, one per patched source file.

The same changes are also in [`patches/`](patches/), for the port's current version, as a `git format-patch` series: one change per commit, with a commit message explaining each one (older versions are in the git history). That series is easier to read and review; the port doesn't use it. [`tools/to-makepatch.sh`](tools/to-makepatch.sh) regenerates `lang/dart/files/` from it.

The port builds FreeBSD as a variant of Linux, which the Dart VM already does (`__FreeBSD__` maps to `DART_HOST_OS_LINUX`). The FreeBSD-specific changes are guarded so they don't affect other platforms. A reworked version that makes FreeBSD a platform of its own, proposed to the Dart project, is on the branches of [bsd-dartboard/dart-sdk](https://github.com/bsd-dartboard/dart-sdk/branches).

## Updates

When Dart publishes a stable release, CI here builds and publishes its distfiles (above), then opens a pull request that updates `lang/dart` to it: `distinfo`, `pkg-plist` and the regenerated patches, tested with `poudriere testport` on FreeBSD 15.1 and 14.5 (amd64), with a `git format-patch` against the ports tree's `main` attached to the release for submitting.

## Tests

CI in this repository ([`.github/workflows/release.yml`](.github/workflows/release.yml)) builds every release of the port and runs Dart's VM test suites (`vm`, `standalone`, `ffi`, `lib`, `corelib` and `language`) on FreeBSD 15.1 (amd64) with the port's patches, then compares the results with those of Dart's own Linux test bots for the same commit. Each release has them attached as `test-summary.md`: the totals, and every test that fails only on FreeBSD, with the reason where it's a known platform difference ([`.github/release/known-differences.txt`](.github/release/known-differences.txt)).

## Notes for Dart programs

Dart programs see FreeBSD as Linux: `Platform.operatingSystem` returns `"linux"` and `Platform.isLinux` is `true`. That's how the Dart VM's source already classifies FreeBSD, and the port keeps it so, because most code that checks for Linux only needs a POSIX system and works on FreeBSD too. To tell the two apart, check `Platform.operatingSystemVersion`, which starts with `FreeBSD`.

Code that assumes more than POSIX can trip over the real differences:

- Packages that load `libc.so.6` by name through `dart:ffi` fail, because FreeBSD's C library is `libc.so.7`. `DynamicLibrary.process()` works on both.
- UDP datagrams are limited to 9,216 bytes by default, while Linux allows about 64 KB. To send and receive larger ones, raise `net.inet.udp.maxdgram` and `net.inet.udp.recvspace` (the package's install message has the details).

## License

The port files and tools in this repository are under the BSD 2-Clause license (see [LICENSE](LICENSE)). The patches modify the Dart SDK and are under its [BSD 3-Clause license](https://github.com/dart-lang/sdk/blob/main/LICENSE).
