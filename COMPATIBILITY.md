# Dispatcher matrix

Reference mapping is `rc-<command>.sh` under bones/scripts. All commands share Bash, rc-utils, rc-env, version and configuration handling. Help and version bypass site operations. No separate config, environment or archive dispatcher exists.

| Command | Reference work and distinctive dependencies | Native |
|---|---|---|
| init | yq path cache, layout, sample, assets/render/scan chain | pending |
| new | yq, scaffold source and optional soul | pending |
| render | find, Oliver plan/meta/render/wrap/manifest, yq, jq, awk, assets | native HTML preview, repeatable --page, dry-run |
| preflight | Oliver discovery and live extension probe | native Markdown smoke, dry-run |
| status | Git, stat, find, jq, yq, content and freshness | native counts, freshness and config, short and JSON. No Git, script, binder or archive sections |
| assets | rsync, sort, SHA-256 and YAML ledger | pending |
| scan | find, jq, manifest and orphan reports | pending |
| pack | tar, gzip, jq, SHA-256, content/self/site tomb | pending |
| release | rsync, zip, zipinfo, allowlist verification | pending |
| bump | git, semver markers and changelog | pending |
| glue | find, awk, yq, directory indexes and marked navigation | pending |
| links | Python HTML and anchor audit | pending |
| a11y | Python theme and CSS audit | pending |
| showcase | template enumeration and generated sources | pending |
| autopsy | shell help and write inventory | pending |
| dip | fsbook, yq, awk, ownership, stitching and matrix | pending |
| book | find, sort, awk, bounded filesystem/docs/script/config/content bindings | pending |
| test / smoke | isolated layouts, release, removed commands and site gates, Python, jq, gawk, rsync, git, xmllint | pending |

Retired cleanup, ingest, sync-inbox and reseed must fail. Unknown commands exit 1. The Bash harness dry run checks these regressions only.

## Differential protocol

Export the pinned Git tree twice into new temporary directories. Use the dispatcher in one, the local binary in the other. Keep per-command stdout, stderr, status and before/after tree snapshots for dry runs. Compare sorted file inventories and manifest membership separately from order. Compare body and wrapper bytes, metadata, decoded href/src sequences including query and fragment, headings and anchor targets. Review whitespace and void-tag differences separately from changed markup, missing pages, leaked comments or broken targets. Compare asset bytes and unpacked archive members, modes and contents. Exercise crypt, busy, sterile and adversarial path/cache fixtures. Never relax the upstream assertions.

The supplied bmd baseline (44 identical bodies, 89 different, 18 link differences) is historical. A fresh isolated Bash render produced 137 pages. The harness dry-run passed. The differential suite also renders an equivalent 132-page reference inventory (excluding the two Textile files, two Cooklang files and docs/xhtml-profile.md) so navigation inventory differences do not mask renderer parity.

## Shell dependency inventory

In addition to the command-specific tools above, shared bootstrap, scripts, adapter, fallback and fixture paths use bash, env, uname, dirname, basename, realpath/readlink (-m), find/gfind, stat (GNU/BSD), mktemp, mkdir, touch, chmod, cp, mv, ln, rm, rmdir, cat, tee, date, sleep, du, ls, awk/gawk, grep, sed, tr, cut, head, tail, wc, sort, uniq, cmp, diff, sha256sum/shasum, unzip and the optional bawk/bjq switch. jq and yq are separate dependencies. Python 3 is embedded in both audits and site assertions. The auxiliary installer can use sudo, apt-get, timeout, brew, curl/wget, install, Git and Zig. This is a static inventory of command paths, including conditional tools, not a runtime requirement list for the binary.

The separate rotatui.sh front end uses gum and optionally glow, skate and jq. It is outside the dispatcher. The Bats glue tests are separate from rc-test.

## Verified slice

On macOS arm64, make differential exports pinned reference trees. The native process runs with PATH set to /nonexistent. The body test strips leading YAML from each source and compares HTML through a body-only template with direct Oliver rendering using comments, callouts and highlights. Sources are copied under a neutral `bodies/` prefix so the docs/help adapter navigation does not enter the conversion comparison. This isolates Markdown conversion from profile selection and adapter logic.

* 133 of 133 Markdown HTML fragments match byte for byte. Ordered href/src sequences match on every fragment.
* 132 of 132 complete pages match byte for byte when the reference and native builds use the same source inventory (the 132 Markdown sources excluding docs/xhtml-profile.md; the reference export omits the two Textile files, two Cooklang files and docs/xhtml-profile.md). This includes all 86 pages that previously differed only by docs/help navigation and heading processing.
* Against the original full 137-page reference build, 47 of 132 selected pages match byte for byte (the 46 non-docs/help pages plus help/index.html). The remaining 85 docs pages differ only because the reference navigation inventory includes the three excluded docs pages (docs/textile-guide.html, docs/textile-showcase.html and docs/xhtml-profile.html) in breadcrumbs, section lists and previous/next links. The full-site comparison is kept as a coverage measurement; the equivalent-inventory comparison is the renderer gate.
* Documentation navigation reproduces rk_render_doc_navigation and rk_prepare_doc_body: breadcrumbs (Home, section, intermediate ancestors, current page), collapsible section page lists sorted with the section index first, previous/next links with wrap-around and disabled singleton controls, HTML-escaped labels, URL-encoded path segments, relative prefixes, and body H1 normalization (matching titles removed, attributes retained on an empty span, other H1s demoted to H2, unclosed H1s preserved). Custom body-only templates receive an inserted page H1; templates with an H1 (including uppercase or attributed H1) do not. Sidecar titles override non-empty source titles; empty or `null` sidecar titles do not.
* All 30 asset files match byte for byte. The native ledger contains exactly the selected page paths on a clean build. The reference has five additional pages from two Textile files, two Cooklang files and docs/xhtml-profile.md.
* Three synthetic layouts exercise nested discovery, dry-run isolation, repeated publication, binary assets, sidecars, JSON status, template traversal, dangling file links, redirected output directories and failed comment stripping. The original harness was run in removed-command mode only.
* Two synthetic navigation fixtures compare native output with the reference dispatcher: 14/14 pages cover Unicode titles and paths, duplicate and attributed headings, missing intermediate ancestors, escaped labels and targets, custom wrappers (body-only, uppercase H1, tab after H1) and sidecar title precedence (non-empty, empty and `null`); 1/1 orphan page covers missing root and section index ancestors.
* Fifteen golden Markdown fixtures under `tests/fixtures/markdown/golden` cover mixed inline and fenced code, tilde fences, nested callouts, literal footnotes, tables (alignment, escaped pipes, ragged rows, containers, setext follow-ups), raw HTML, highlight boundaries, private comments, callout tables and canary comments. All 15 match Oliver byte for byte when rendered with comments, highlights and callouts; the committed golden outputs are checked in `make integration` and re-compared with Oliver in `make differential`.
* Sixteen adversarial Markdown fixtures under `tests/fixtures/markdown/adversarial` place canaries in unclosed inline comments, unclosed block comments, malformed percent runs, escaped openers, table cells, headings, link text, image alt text and callout titles/bodies. None of the canary tokens appear in rendered output, stdout or stderr. Thirteen fail closed with exit 1 and no output file; three unclosed block comments inside blockquotes, list items and callout bodies are swallowed by their container (matching Oliver) with no canary in output.
* Template and metadata fixtures cover typed field precedence, custom scalar and collection fields, nulls, unknown tokens, conditionals, escaping, site navigation, theme fallback, version normalization, render profile fallback and sidecar precedence. `make integration` runs a native fixture that asserts theme registry warnings and fallback to the first sorted template, metadata escaping and collection JSON, reserved tokens, nested and missing conditionals, navigation depth and placeholder replacement, sidecar precedence, invalid profile fallback, version normalization and sidecar traversal rejection. `make differential` compares native output with the reference dispatcher byte for byte: 18/18 shipped wrapper pages (every shipped template except the XHTML wrapper), 7/7 custom-template pages, 4/4 sidecar-precedence pages, 12/12 theme-fallback cases (registry default, dangling registry entries, missing default, false/empty defaults, non-map/list registries, missing and existing per-page templates), 9/9 navigation cases (raw HTML escaping, default and empty labels, map items, all-invalid items, missing trailing newline, absent placeholder, placeholder inside a false conditional and a body placeholder), 3/3 page-profile pages, 2/2 site-profile cases and 3/3 version cases (leading `v`, empty and missing version files).

## Renderer scope decisions

| Capability | Status | Effect on existing sites |
|---|---|---|
| Markdown to HTML | Supported preview | See the verified slice above for page differences. |
| Cooklang | Undecided, potentially out of scope | The two reference recipes require the original pipeline. |
| Textile and XHTML | Separate follow-up work | Two Textile files and one XHTML page currently prevent a full build even without recipes. |
| Oliver-specific extensions beyond comments, callouts and highlights | Unsupported, evaluated individually | Unrecognized configured extensions fail during loading. No automatic Oliver fallback. |
| Private comments | Supported, fail-closed | Well-formed inline and block comments match Oliver; unclosed or malformed delimiters abort the page without leaking canaries. |
| Metadata and templates | Supported preview | Typed precedence, custom collections, conditionals, site navigation, theme fallback and sidecar precedence match the reference; see the verified slice above. |

The reference inventory remains the comparison baseline. A feature can stay unsupported indefinitely without blocking releases for sites that do not use it.

## Remaining differences

* The CLI uses the development version. Templates use the site's version file. Root discovery follows the working directory. There is no renderer override, shell environment emulation, disk log, script audit or Git probe. Native preflight checks the default format and smoke-renders in memory. It does not certify that every source can be published.
* YAML duplicate keys, malformed or unclosed frontmatter and noncanonical path caches fail strictly. The shell sometimes warns and falls back (Oliver meta and yq often return empty or last-wins metadata). Missing theme_registry entries now warn and are ignored, and a missing or dangling default template falls back to the first sorted template, matching the reference. Only comments, highlights and callouts are accepted as extensions. Mixed inline and fenced code, tilde fences, nested callouts, literal footnotes, tables, raw HTML and highlight boundaries are covered by the golden and adversarial fixtures above. GFM autolinks, task lists and strikethrough remain off because the renderer uses CommonMark flavor; tables use the native table path. Unclosed or malformed private comment delimiters fail publication instead of rendering literal `%%` or swallowing silently; raw HTML, code spans/fences, link destinations/titles and autolinks preserve `%%` literally as Oliver does. A matching corpus does not guarantee arbitrary Markdown equivalence.
* Themes and custom templates match the reference for typed metadata precedence, custom scalar and collection fields (compact JSON), nulls, unknown tokens, conditionals (including missing keys, nested and unclosed forms), escaping and control-character replacement, reserved `warnings`/`navigation` tokens, site navigation (raw HTML, default label, skipped invalid items, sequence/map items, first placeholder per line and trailing newline on replacement), theme registry fallback and sidecar precedence. Remaining template differences: unsafe template paths (parent traversal, absolute paths, links) fail closed with `unsafe` instead of silently falling back to the default template; malformed or unclosed frontmatter and duplicate YAML keys fail instead of rendering with empty or last-wins metadata; non-list/non-map navigation `items` scalars are treated as absent instead of emitting the reference's truncated `<nav><ul>` fragment; XHTML profiles and the XHTML wrapper remain unsupported (issue #15) and fail closed. Documentation landmarks, section indexes, title normalization and custom-wrapper H1 insertion are implemented and verified. Heading IDs are not generated by the reference either; author-written anchors are preserved, and a matching body H1 with attributes becomes an empty span retaining those attributes. The full-site comparison still reports 85 docs pages differing from the 137-page reference build because the reference inventory includes the three excluded docs pages; equivalent-inventory builds match 132/132.
* The native ledger appends unique new paths in sorted discovery order. No stale pruning, ownership marker, checksum archive, incremental cache or asset deletion is implemented. Reports, archives, all remaining dispatcher operations, benchmark results and cross-platform release verification are pending.
