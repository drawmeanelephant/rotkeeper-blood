# Rotkeeper Blood · 0.1.0-dev

[![Native checks](https://github.com/drawmeanelephant/rotkeeper-blood/actions/workflows/native.yml/badge.svg)](https://github.com/drawmeanelephant/rotkeeper-blood/actions/workflows/native.yml)

**Rotkeeper Blood** is a native reimplementation of [Rotkeeper](https://github.com/drawmeanelephant/rotkeeper) in [Blood](https://blood-lang.org/). It renders Markdown and Textile sites offline through existing Rotkeeper themes. The binary implements `preflight`, `status`, `render`, `assets`, `pack`, `release`, `bump`, `links`, `a11y`, `book`, `dip`, `autopsy`, `showcase` and `test`/`smoke`. `init`/`new` and `scan`/`glue` are deferred upstream pending a comment-preserving `pkg/yaml` edit API; Cooklang is out of scope; `bump --commit` waits on a `pkg/git` write API.

[Roadmap](ROADMAP.md) · [Compatibility](COMPATIBILITY.md) · [Milestones](https://github.com/drawmeanelephant/rotkeeper-blood/milestones) · [Contributing](CONTRIBUTING.md)

> What lives in the bones may yet render again.

Bones hold system state, Home belongs to the author, and Output holds generated pages.

## When can Blood replace Bash?

**For Markdown and Textile previews, it already can.** Rotkeeper stays the publishing system. Blood replaces the Bash dispatcher and its pipelines one workflow at a time. The goal is one offline executable that uses Blood libraries directly. We leave general-purpose Unix utilities to upstream Blood. We don’t build shims, invoke Blood CLI tools or fall back to Bash.

### Rotkeeper workflows

Check a workflow off when it passes isolated tests with no external commands available. See the [compatibility matrix](COMPATIBILITY.md) for exact coverage.

- [x] Discover crypt, busy and sterile layouts, parse YAML configuration and frontmatter, run a Markdown/Textile smoke test and report basic status.
- [x] Preview Markdown and Textile through existing themes, rewrite links, copy assets and record selected pages. All 135 HTML body comparisons pass (133 Markdown and 2 Textile). All 135 complete pages match the reference on an equivalent source inventory, and all 135 selected pages match the full 137-page reference build (the two excluded Cooklang recipes are the only remaining pages).
- [x] Restore [navigation and heading anchors](https://github.com/drawmeanelephant/rotkeeper-blood/issues/1) on the 86 differing docs and help pages.
- [x] Verify [private comments and Markdown boundaries](https://github.com/drawmeanelephant/rotkeeper-blood/issues/4) and [template and metadata behavior](https://github.com/drawmeanelephant/rotkeeper-blood/issues/5).
- [x] Mirror assets and maintain the [checksum ledger](https://github.com/drawmeanelephant/rotkeeper-blood/issues/2).
- [x] Protect [output ownership and prune stale files](https://github.com/drawmeanelephant/rotkeeper-blood/issues/3).
- [ ] Support [init and new](https://github.com/drawmeanelephant/rotkeeper-blood/issues/6) — deferred upstream pending a comment-preserving `pkg/yaml` edit API.
- [x] Complete [configuration, preflight and status reports](https://github.com/drawmeanelephant/rotkeeper-blood/issues/7).
- [ ] Port [scan and glue](https://github.com/drawmeanelephant/rotkeeper-blood/issues/8) — deferred upstream for the same reason.
- [x] Port [links and accessibility audits](https://github.com/drawmeanelephant/rotkeeper-blood/issues/9) and [book, DIP, autopsy and showcase](https://github.com/drawmeanelephant/rotkeeper-blood/issues/11).
- [x] Verify [pack, release and bump](https://github.com/drawmeanelephant/rotkeeper-blood/issues/10), [test and smoke](https://github.com/drawmeanelephant/rotkeeper-blood/issues/12), and [standalone installation](https://github.com/drawmeanelephant/rotkeeper-blood/issues/16) across supported layouts. (`bump --commit` remains unsupported pending a `pkg/git` write API.)

### Which Unix tools are missing in Blood?

These are gaps in the [pinned Blood app inventory](https://github.com/anomalyco/blood/tree/65f0680bede8952f5e9ae001df9446efc284dfcc/apps). An empty box means there’s no dedicated equivalent in that checkout. **None of these CLI tools is required to ship Rotkeeper Blood.** Check a box only after verifying an upstream app against the relevant behavior.

- [ ] **YAML queries and edits** — `yq`. Rotkeeper already reads YAML through `pkg/yaml`. Config edits still need testing.
- [ ] **Directory synchronization** — `rsync`. Native file copies, checksums, the ownership marker and bounded stale pruning work; remaining deletion and ownership checks belong to other workflows.
- [ ] **Archive tools** — `tar`, `gzip`, `zip`, `unzip`, `zipinfo`. Blood provides `pkg/tar`, `std/compress/gzip` and `pkg/zip`.
- [ ] **XML validation** — `xmllint`. Evaluate `pkg/xml` for the validation XHTML needs.
- [ ] **Text and byte operations** — `cut`, `tr`, `uniq`, `head`, `tail`, `tee`, `cmp`.
- [ ] **File operations** — `ls`, `stat`, `cp`, `mv`, `rm`, `mkdir`, `rmdir`, `touch`, `ln`, `chmod`, `mktemp`.
- [ ] **Paths** — `dirname`, `basename`, `realpath`, `readlink`. Rotkeeper already checks path components and rejects symlinks.
- [ ] **Environment and time** — `env`, `uname`, `date`, `sleep`.
- [ ] **Git operations** — `git`. Blood’s `pkg/git` supports local inspection only.

Blood already ships related apps for search, filtering, sorting, checksums and comparisons, including `bfd`, `bgrep`, `bawk2`, `bsed`, `bjq`, `bsort`, `bwc`, `bdu`, `bhash`, `bbat` and `bdiff`. Their flag compatibility varies.

### What if an Oliver feature never comes over?

A Markdown or Textile site can switch once its own workflows pass. **Cooklang is out of scope** ([decision](COMPATIBILITY.md#cooklang-decision-issue-14)); recipe sites stay on the original pipeline. Oliver-specific extensions are evaluated individually. [Textile](https://github.com/drawmeanelephant/rotkeeper-blood/issues/13) and [XHTML](https://github.com/drawmeanelephant/rotkeeper-blood/issues/15) are supported natively. The 137-page reference build measures coverage. It does not define release readiness.

For now, keep using the original pipeline for sites that require unsupported formats. An unfiltered native build rejects those inputs before publishing. Use `--page` for an explicit preview. See [how we decide what to support](ROADMAP.md#renderer-scope).

## Development requirements

Development uses [Blood 0.0.19](https://github.com/anomalyco/blood/releases/tag/v0.0.19) and Clang 16+. Supported Blood targets are macOS 15+ arm64, Linux x86-64-v3 and (optional) Linux arm64; Windows is experimental upstream and not a release target. The compiler image hash and store vintage printed by `blood --version` are platform-specific; `make prepare` checks `blood 0.0.19` with a store vintage. Place the extracted toolchain directory on PATH so the compiler can find its adjacent standard library. Run `make prepare` with a sibling Blood checkout (override BLOOD_SRC as needed). This exports pinned package sources locally without a network fetch. See ARCHITECTURE.md for revisions, COMPATIBILITY.md for current coverage and release verification, DEPENDENCIES.md for the dependency and license audit, and ROADMAP.md for milestones.

Rotkeeper by drawmeanelephant is MIT per its README. Its checkout contains no standalone license file. Site content and assets retain their individual rights and are excluded from this repository. Blood by Anomaly is MIT. Its license and third-party notices are exported into vendor for redistribution review; see DEPENDENCIES.md for the audited package and license inventory.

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

The build uses Make, Git and tar. The executable uses Blood's compiled standard library and the vendored packages listed in DEPENDENCIES.md (yaml, md with ansi, xml, tar, zip, git, diff, walk). On macOS arm64 its sole dynamic dependency is libSystem; on Linux it links only system libc/libm. Python 3 runs the integration, benchmark and reproducibility scripts only. Use `make differential` with the reference Bash dependencies and pinned Oliver installed to compare temporary exports. Set ROTKEEPER_SRC to override ../rotkeeper. `make benchmark` and `make reproduce` verify release readiness; `make install` installs the binary.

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

Run from anywhere inside a configured site. Repeat `--page` for content-relative Markdown or Textile files or omit it to build a Markdown/Textile HTML site. A selected preview links to other pages by their usual names. Unselected pages may be missing, and a selected preview does not prune stale output or remove manifest entries. The original mixed-format site still requires the reference implementation for a complete build because of its Cooklang recipes.

Use trusted content and templates in an isolated copy. Raw HTML is enabled. Rendering replaces selected output files, copies all assets and updates bones/manifest.txt. Real `render` and `assets` runs write an empty `.rotkeeper-generated` marker in the output root; stale `.html` pages and stale files under `output/assets/` are pruned only from a marked tree, and author source files and non-HTML output files survive. A full marked build reconciles page entries in `bones/manifest.txt`; a `--page` preview does not prune or remove entries. `assets` mirrors the source asset tree, writes `bones/asset-manifest.yaml` and a timestamped report, and rotates the previous ledger into `bones/archive/`. A dry run validates the plan in memory and writes nothing. Status reports environment and version provenance, content counts, freshness and configuration in human, `--short` and `--json` forms; Git, script, binder and archive probes are explicitly marked unsupported. Preflight validates configuration, readiness, extensions, format and profile and smoke-renders in memory. The commands accept `--verbose` and `--dry-run`. Help and version work outside a site.

## Installation

The binary replaces `bash rotkeeper.sh <command>` for the workflows it implements. Keep the site's `rotkeeper.sh` and `bones/scripts/` in place: `pack --self` and `release` archive the framework files, and sites that still need `init`, `new`, `scan`, `glue`, `bump --commit` or Cooklang recipes continue to use the original dispatcher.

1. Build or obtain `rotkeeper-blood` for a supported target (macOS 15+ arm64, Linux x86-64-v3, or Linux arm64). From a checkout with Blood 0.0.19 and a sibling Blood source tree:

   ```sh
   make build BLOOD_SRC=../blood
   make reproduce BLOOD_SRC=../blood   # optional: two independent builds must match
   ```

2. Install it on `PATH` (or into the site root):

   ```sh
   make install PREFIX="$HOME/.local" BLOOD_SRC=../blood
   # or: install -m 0755 rotkeeper-blood "$HOME/.local/bin/rotkeeper-blood"
   ```

3. Verify the installation outside a site and check its dynamic dependencies:

   ```sh
   rotkeeper-blood --version
   rotkeeper-blood --help
   otool -L rotkeeper-blood   # macOS: only libSystem
   ldd rotkeeper-blood        # Linux: only system libc/libm
   ```

4. From anywhere inside a configured site, run `rotkeeper-blood <command>` instead of `bash rotkeeper.sh <command>`:

   ```sh
   cd /path/to/site
   rotkeeper-blood preflight
   rotkeeper-blood status --short
   rotkeeper-blood render
   rotkeeper-blood assets
   rotkeeper-blood pack
   rotkeeper-blood release 0.10.0
   rotkeeper-blood links
   rotkeeper-blood a11y
   ```

   `rotkeeper-blood` discovers the site root from the working directory, not from the executable location. It needs no external commands and no network: `env -i PATH=/nonexistent rotkeeper-blood render --dry-run` works. A full render on a site with `.cook` sources fails before publishing; keep using `bash rotkeeper.sh render` for recipe sites or unsupported formats.

5. To roll back, remove the installed binary and continue using `bash rotkeeper.sh <command>`. No site files are modified by installation.

## Release verification

`make benchmark` exports the pinned reference site into a disposable directory (excluding the two Cooklang sources so the 135-page supported inventory builds), measures startup, config, discovery, page, clean site, incremental (unchanged and one-page-changed), pack and release times with peak RSS and child-process counts, and verifies offline operation, sandboxed rendering (macOS), site reproducibility and the clean/incremental comparisons. `make reproduce` builds the binary twice in independent copies and compares SHA-256 and size. Observed results on macOS arm64 are recorded in [COMPATIBILITY.md](COMPATIBILITY.md#release-readiness-issue-16); CI runs `make test`, `make check`, `make integration`, `make reproduce` and `make benchmark` on macOS 15 arm64 and Linux x86-64-v3, with an optional Linux arm64 job. The dependency and license audit is in [DEPENDENCIES.md](DEPENDENCIES.md).
