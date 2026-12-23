# Dispatcher matrix

Reference mapping is rc-<command>.sh under bones/scripts. All commands share Bash, rc-utils, rc-env, version and configuration handling. Help and version bypass site operations. No separate config, environment or archive dispatcher exists.

| Command | Reference work and distinctive dependencies | Native |
|---|---|---|
| init | yq path cache, layout, sample, assets/render/scan chain | pending |
| new | yq, scaffold source and optional soul | pending |
| render | find, Oliver plan/meta/render/wrap/manifest, yq, jq, awk, assets | pending |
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

The supplied bmd baseline (44 identical bodies, 89 different, 18 link differences) is historical. A fresh isolated Bash render produced 137 pages. The harness dry-run passed.

## Shell dependency inventory

In addition to the command-specific tools above, shared bootstrap, scripts, adapter, fallback and fixture paths use bash, env, uname, dirname, basename, realpath/readlink (-m), find/gfind, stat (GNU/BSD), mktemp, mkdir, touch, chmod, cp, mv, ln, rm, rmdir, cat, tee, date, sleep, du, ls, awk/gawk, grep, sed, tr, cut, head, tail, wc, sort, uniq, cmp, diff, sha256sum/shasum, unzip and the optional bawk/bjq switch. jq and yq are separate dependencies. Python 3 is embedded in both audits and site assertions. The auxiliary installer can use sudo, apt-get, timeout, brew, curl/wget, install, Git and Zig. This is a static inventory of command paths, including conditional tools, not a runtime requirement list for the binary.
