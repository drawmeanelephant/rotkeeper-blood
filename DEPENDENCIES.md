# Dependencies and licenses

Audit of the runtime, build and test dependencies of Rotkeeper Blood, and of the
licenses that apply to the compiled executable and its vendored sources. Observed
on macOS arm64 with Blood 0.0.19 (`#54f5e63e`, std store `#c0ae8ad1`) and the
pinned Blood sources at `65f0680bede8952f5e9ae001df9446efc284dfcc`. The compiler
image hash and store vintage printed by `blood --version` are platform-specific
(the v0.0.19 archives are built per target); `make prepare` checks `blood 0.0.19`
with a store vintage and accepts each target's own build.

## Runtime

`rotkeeper-blood` is a single executable with no external commands, no network
access and no child processes. It runs with `PATH=/nonexistent`; `make benchmark`
verifies this and checks for `fork`, `vfork`, `posix_spawn`, `posix_spawnp`,
`exec*`, `system` and `popen` calls with a compiled interposer.

| Target | Dynamic dependencies | Notes |
|---|---|---|
| macOS 15+ arm64 | `/usr/lib/libSystem.B.dylib` | Verified with `otool -L`. |
| Linux x86-64-v3 | glibc 2.27+ (`libc`, `libm`, dynamic loader) | Blood-supported target; CI job `ubuntu-latest`. |
| Linux arm64 (optional) | glibc 2.27+ | Blood-supported target; optional CI job. |
| Windows x86-64-v3 | Experimental upstream | Not a release target; no CI job. |

No third-party shared libraries are linked. `pkg/diff` declares optional C ABI
symbols (`blood_diff_*`, `blood_differ_*`, `blood_edit_*`) for building a separate
`libblood_diff` cdylib; `rotkeeper-blood` does not link them (`nm -u` has no such
symbols). `pkg/walk` uses Darwin's `getattrlistbulk(2)` syscall through libSystem
and a portable path on Linux.

## Build and test

| Tool | Use |
|---|---|
| Blood 0.0.19 toolchain (`blood` + `std-store`) | Compiler and compiled standard library. Pinned by `make prepare`. |
| Clang 16+ | Native code generation; also compiles the benchmark interposer. |
| Make, Git, tar | `make prepare` exports pinned package sources from a Blood checkout; no network fetch. |
| Python 3 | Integration, benchmark and reproducibility scripts only. |
| Reference Rotkeeper checkout, Bash tools, Oliver 1.3.1 | `make differential` only; not needed to build or run the binary. |

## Vendored packages

`make prepare` exports these packages from Blood at `65f0680b` into `vendor/pkg/`
together with `vendor/LICENSE`, `vendor/THIRD-PARTY-NOTICES.md` and
`vendor/UNICODE-LICENSE.txt`. All are Blood packages under the MIT License unless
noted.

| Package | Purpose | Caps / FFI | License and notices |
|---|---|---|---|
| `pkg/ansi` | Terminal control sequence scanner used by `pkg/md`. | `caps: []`, no FFI | MIT (Blood). |
| `pkg/md` | Markdown and GFM reader. | `caps: []`, no FFI | MIT (Blood). `flank.blood` uses Unicode `DerivedGeneralCategory.txt` data (Unicode License V3). |
| `pkg/yaml` | YAML 1.2.2 parser and emitter. | No caps, no FFI | MIT (Blood). |
| `pkg/xml` | XML 1.0 scanner, attribute reader, entity decoder and escaper. | `caps: []`, no FFI | MIT (Blood). |
| `pkg/tar` | POSIX USTAR / PAX / GNU tar codec. | `caps: []`, no FFI | MIT (Blood). |
| `pkg/zip` | ZIP container codec. | `caps: []`, no FFI | MIT (Blood). |
| `pkg/git` | Read-only local Git library (refs, objects, index, diff, status). | `caps: [.Env, .Fs]`, no own FFI; depends on `diff` and `walk` | MIT (Blood). |
| `pkg/diff` | Line diff, unified patch and fuzzy edit matcher. | `caps: []`; optional cdylib FFI not linked into the binary | MIT (Blood). `jsdiff.blood` follows jsdiff 8.0.4 (BSD 3-Clause); `edit_match.blood` follows OpenCode `edit.ts` (MIT). |
| `pkg/walk` | Sorted directory walk with ignore and glob support. | `caps: [.Env, .Fs]`; Darwin `getattrlistbulk` FFI | MIT (Blood). |

## Compiled standard library

The executable links Blood's compiled standard library from the pinned toolchain.
The modules used by Rotkeeper Blood include `std.sys` (Fs, Stdio, Env, Clock),
`std.os`, `std.fs_ops`, `std.text`, `std.bytes`, `std.json`, `std.crypto.Sha256`,
`std.enc`, `std.compress.gzip` and `std.compress.deflate`, `std.path`, `std.time`,
`std.unicode`, `std.num`, `std.cli`, `std.mem`, `std.slice`, and `std.test` /
`std.r#test` for tests. `std.crypto` is unaudited pre-alpha upstream and is used
only for SHA-256 checksums, not for security.

Third-party components covered by `vendor/THIRD-PARTY-NOTICES.md` that may be
linked through the standard library or vendored packages:

- Unicode character data and property tables — Unicode License V3.
- Deflate encoder (`std/compress/deflate/encode/dp.blood`, `dispatch.blood`,
  `mid.blood`) — Zstandard BSD License and libdeflate MIT License.
- Float formatting (`std/text/f32.blood`, `f64.blood`) — Żmij MIT License and
  Dragonbox Apache License 2.0 with LLVM Exceptions.
- `pkg/diff` — jsdiff BSD 3-Clause License and OpenCode MIT License.
- `std/math/special.blood` (if linked) — FDLIBM permissive notice.

The full notices and license texts are in `vendor/THIRD-PARTY-NOTICES.md`,
`vendor/LICENSE` and `vendor/UNICODE-LICENSE.txt`.

## License files

| File | Applies to |
|---|---|
| `LICENSE` | Rotkeeper Blood, MIT (Rotkeeper contributors and Rotkeeper Blood contributors). |
| `vendor/LICENSE` | Blood, MIT (Copyright 2026 Anomaly). |
| `vendor/THIRD-PARTY-NOTICES.md` | Third-party works incorporated in or derived from Blood, with full license texts. |
| `vendor/UNICODE-LICENSE.txt` | Unicode License V3. |

Rotkeeper by drawmeanelephant is MIT per its README; its checkout contains no
standalone license file. Site content and assets retain their individual rights
and are excluded from this repository. Redistributing the binary should include
the root `LICENSE` and the three `vendor/` license and notice files.

## Audit method

1. `make prepare` exports only the listed packages and license files from the
   pinned Blood revision; `make build` uses the pinned toolchain and performs no
   network fetch.
2. `otool -L rotkeeper-blood` (macOS) or `ldd rotkeeper-blood` (Linux) lists only
   system libraries; `nm -u rotkeeper-blood` shows no `blood_diff_*` symbols.
3. `make benchmark` verifies offline operation (`PATH=/nonexistent`), zero child
   processes, and on macOS a sandboxed render with `process-fork` and network
   denied.
4. `make reproduce` builds the binary twice in independent copies and compares
   SHA-256 and size.
