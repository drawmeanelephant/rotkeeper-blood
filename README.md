# Rotkeeper Blood · 0.1.0-dev

[![Native checks](https://github.com/drawmeanelephant/rotkeeper-blood/actions/workflows/native.yml/badge.svg)](https://github.com/drawmeanelephant/rotkeeper-blood/actions/workflows/native.yml)

**Rotkeeper Blood** is a native reimplementation of [Rotkeeper](https://github.com/drawmeanelephant/rotkeeper) in [Blood](https://blood-lang.org/). It renders Markdown sites offline through existing Rotkeeper themes. The development binary supports `preflight`, `status` and `render`. Mixed-format builds and most operational commands are still in development.

[Roadmap](ROADMAP.md) · [Compatibility](COMPATIBILITY.md) · [Milestones](https://github.com/drawmeanelephant/rotkeeper-blood/milestones) · [Contributing](CONTRIBUTING.md)

> What lives in the bones may yet render again.

Bones hold system state, Home belongs to the author, and Output holds generated pages.

## When can Blood replace Rotkeeper?

**Today you can preview Markdown sites without external tools.** The binary runs with an empty executable search path. Keep the original dispatcher for full publishing and operations. Blood never falls back to a shell command.

### Verified in Blood

- [x] **Bash, find, sort and stat** — Dispatch `preflight`, `status` and `render`, discover the site and walk files in deterministic order across all three layouts.
- [x] **yq and jq** — Read configuration and frontmatter with `pkg/yaml` and emit status JSON with `std.json`.
- [x] **Oliver and awk** — Render with `pkg/md` and native link rewriting. All 133 reference Markdown bodies match byte for byte in HTML mode, including link order.
- [x] **Oliver wrap and rsync** — Apply existing themes to 132 selected pages and copy all 30 assets byte for byte using Blood filesystem operations.

**Next up · [Docs and help navigation](https://github.com/drawmeanelephant/rotkeeper-blood/issues/1).** Only 46 of those 132 complete pages match. The other 86 need the navigation and heading processing that the original adapter adds around the Markdown body.

<details>
<summary><strong>Remaining cutover checklist by tool and workflow</strong></summary>

### Publishing

- [ ] Replace the remaining awk and jq page processing with [breadcrumbs, indexes and heading anchors](https://github.com/drawmeanelephant/rotkeeper-blood/issues/1). Compare all 132 complete HTML pages.
- [ ] Finish Oliver compatibility for [Markdown extensions and private comments](https://github.com/drawmeanelephant/rotkeeper-blood/issues/4) and [metadata, templates and sidecars](https://github.com/drawmeanelephant/rotkeeper-blood/issues/5).
- [ ] Replace rsync and sha256sum/shasum with [native asset mirroring and checksums](https://github.com/drawmeanelephant/rotkeeper-blood/issues/2). Reconcile [manifests and stale pages](https://github.com/drawmeanelephant/rotkeeper-blood/issues/3) without deleting unowned files.
- [ ] Replace Oliver’s [Textile](https://github.com/drawmeanelephant/rotkeeper-blood/issues/13) and [Cooklang](https://github.com/drawmeanelephant/rotkeeper-blood/issues/14) readers and validate [XHTML output](https://github.com/drawmeanelephant/rotkeeper-blood/issues/15). Build all 137 pages without `--page`.

### Authoring and operations

- [ ] Replace Bash and yq setup scripts with [non-destructive init and new](https://github.com/drawmeanelephant/rotkeeper-blood/issues/6). Complete [configuration, preflight and status reports](https://github.com/drawmeanelephant/rotkeeper-blood/issues/7).
- [ ] Replace find, grep, sed and awk pipelines with [manifest scans and index generation](https://github.com/drawmeanelephant/rotkeeper-blood/issues/8) and [book, DIP, autopsy and showcase](https://github.com/drawmeanelephant/rotkeeper-blood/issues/11).
- [ ] Replace embedded Python with [native link and accessibility audits](https://github.com/drawmeanelephant/rotkeeper-blood/issues/9). Compare broken links, anchors, CSS findings and exit codes.
- [ ] Replace tar, gzip, zip and zipinfo in [pack, release and bump](https://github.com/drawmeanelephant/rotkeeper-blood/issues/10). Evaluate Blood’s archive and compression libraries and verify archive contents and version changes.

### Switch the default executable

- [ ] Replace the Bash [test and smoke harness](https://github.com/drawmeanelephant/rotkeeper-blood/issues/12) for end users. Verify dry runs, failure behavior and author-file preservation in crypt, busy and sterile.
- [ ] [Verify standalone releases](https://github.com/drawmeanelephant/rotkeeper-blood/issues/16) on supported platforms. Install as `rotkeeper`, run offline against unchanged sites and check for child processes.

Check off a task when the native path passes its fixtures without spawning external tools. Update this list and the [compatibility matrix](COMPATIBILITY.md) together. Blood CLI tools such as `bmd`, `bawk` and `bjq` are implementation references. The binary uses libraries directly.

</details>

## Development requirements

Development on Apple Silicon uses [Blood 0.0.19](https://github.com/anomalyco/blood/releases/tag/v0.0.19) and Clang. Place the extracted toolchain directory on PATH so the compiler can find its adjacent standard library. Run `make prepare` with a sibling Blood checkout (override BLOOD_SRC as needed). This exports pinned package sources locally without a network fetch. See ARCHITECTURE.md for revisions, COMPATIBILITY.md for current coverage and ROADMAP.md for milestones.

Rotkeeper by drawmeanelephant is MIT per its README. Its checkout contains no standalone license file. Site content and assets retain their individual rights and are excluded from this repository. Blood by Anomaly is MIT. Its license and third-party notices are exported into vendor for redistribution review.

## Build and try it

From a parent directory, clone the source repositories once. The original Rotkeeper checkout is needed only for the real-site preview and differential suite.

```sh
git clone https://github.com/anomalyco/blood.git
git clone https://github.com/drawmeanelephant/rotkeeper.git
git clone https://github.com/drawmeanelephant/rotkeeper-blood.git
cd rotkeeper-blood
make build
make test
make check
make integration
```

The build uses Make, Git and tar. The executable uses Blood's compiled standard library, yaml and md (with ansi). On macOS arm64 its sole dynamic dependency is libSystem. Python 3 runs integration tests only. Use `make differential` with the reference Bash dependencies and pinned Oliver installed to compare temporary exports. Set ROTKEEPER_SRC to override ../rotkeeper.

Try an isolated preview from the project root. This example reads only committed Git objects from the original site.

```sh
bin="$PWD/rotkeeper-blood"
site=$(mktemp -d)
git -C ../rotkeeper archive df9918a323832e0c63de133557b874d31d1fe4c6 bones/config bones/templates bones/meta home | tar xf - -C "$site"
cd "$site"
"$bin" preflight
"$bin" status --short
"$bin" render --dry-run --page index.md
"$bin" render --page index.md --page my-first-page.md --page 404.md
printf '%s\n' "$site/output/index.html"
```

Run from anywhere inside a configured site. Repeat `--page` for content-relative Markdown files or omit it to build a Markdown-only HTML site. A selected preview links to other pages by their usual names. Unselected pages may be missing. The original mixed-format site still requires the reference implementation for a complete build.

Use trusted content and templates in an isolated copy. Raw HTML is enabled. Rendering replaces selected output files, copies all assets and updates bones/manifest.txt. It never deletes stale files. A dry run validates the plan in memory. Status accepts `--json` or `--short`. All three commands accept `--verbose` and `--dry-run`. Help and version work outside a site.
