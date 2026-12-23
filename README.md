# Rotkeeper Blood · 0.1.0-dev

A native tending of the necropolis. Bones hold system state, Home belongs to the author, and Output holds generated pages.

Development on Apple Silicon uses Blood 0.0.19 and Clang. Run `make prepare` with a sibling Blood checkout (override BLOOD_SRC as needed). This exports pinned package sources locally without a network fetch. See ARCHITECTURE.md for revisions, COMPATIBILITY.md for current coverage and ROADMAP.md for milestones.

Rotkeeper by drawmeanelephant is MIT per its README. Its checkout contains no standalone license file. Site content and assets retain their individual rights and are excluded from this repository. Blood by Anomaly is MIT. Its license and third-party notices are exported into vendor for redistribution review.

## Build and try it

```sh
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
