# Reference and boundaries

* Rotkeeper df9918a323832e0c63de133557b874d31d1fe4c6, site version 0.10.0.
* Oliver 1.3.1 c7499cc50c33fb379c7292619075f431b88201f2, test oracle only.
* Blood sources 65f0680bede8952f5e9ae001df9446efc284dfcc. Compiler 0.0.19 #54f5e63e, std store #c0ae8ad1, installed arm64 macOS binary SHA-256 32d3a8daea9302f9bef714a485a422583c6639af40398ab4aebd96c79e736ca8. The installed toolchain and source checkout have distinct revisions.

## Reference lifecycle

rotkeeper.sh routes to rc-render. rc-utils boots rc-env, checks the path cache against physical root and layout, resolves theme_registry.default ahead of default_template, and probes Oliver with configured extensions. Discovery uses NUL-delimited names, rejects tabs/newlines and duplicate output stems. Oliver plan assigns relative HTML names, depth prefixes and sidecars. Only marked trees allow stale pruning. Assets mirror separately and receive a checksum ledger.

The batch adapter reads metadata from source and soul, overlays nonempty sidecar fields, chooses page template before site default and confines it to templates. Extension determines Textile/Cooklang before the site input default. Page profile precedes site profile. The adapter removes YAML, renders the body, collects warnings, adds docs/help heading anchors and navigation from the current plan, joins tags and ordered asset metadata and injects the site version. Oliver wrap evaluates conditionals, escapes metadata and inserts body and assets_root literally. Site navigation fills a separate HTML slot. Successful pages enter bones/manifest.txt via Oliver. Errors propagate through batch diagnostics and logs.

## Blood candidates inspected

pkg/md (apps/bmd) provides CommonMark, GFM and plain HTML. CommonMark allows literal tasks but lacks pipe tables. pkg/yaml provides a node tape with strict duplicate checking available. std/json and apps/bjq cover JSON. std/text, Vec.sort and std/sys filesystem primitives cover routine filters, ordering and traversal. apps/bawk2, bsed, bsort, bfd and bgrep demonstrate larger tools. pkg/walk includes ignore rules and platform FFI. pkg/regex and pkg/diff (apps/bdiff) are candidates for audits and comparison. apps/bhash uses unaudited std hash/crypto. pkg/tar and pkg/zip provide codecs, std/compress includes deflate. pkg/watch uses OS backends. pkg/xml scans XML tokens. std/cli, std/test and compiler test seeds cover arguments, temporary fixtures and randomized tests. Presence was checked in source. Only linked packages are build-verified.

## Native implementation

The dispatcher obtains arguments through std.os.args in a Host layer. Application helpers request Fs and Stdio only where used. Problem carries domain errors. The CLI translates these and filesystem errors into stderr diagnostics and exit 1. Help, version and successful commands exit 0. Verbose logs go to stderr. There are no subprocess calls.

Site discovery starts at the physical working directory and ascends to bones/config/rotkeeper.yaml. The typed Layout derives these roots independently of serialized paths.

| Style | Content | Themes | Assets | Output |
|---|---|---|---|---|
| crypt | home/content | bones/templates | home/assets | output |
| busy | home/content | templates | assets | output |
| sterile | src/content | config/templates | src/assets | dist |

All layouts retain bones/config, bones/meta, bones/logs, bones/reports and bones/archive. The names meta and archive follow rc-env. The native program checks relative components and inspects each existing entry without following links. Cache values never supply write paths. Symlinks and special files are rejected. The checks assume a stable local tree, without concurrent directory swaps.

A sorted filesystem walk drives both the status counters and the render plan. Each page reads YAML, applies soul overrides and validates its template. Markdown uses CommonMark by default and GFM for detected pipe tables. The renderer removes private spans before Markdown and verifies surviving literal delimiters against escaped HTML code regions. It rewrites anchor destinations and applies opt-in callouts and highlights. Documentation pages under docs/ and help/ receive breadcrumbs, section lists, previous/next links and body H1 normalization from the current render plan. Template values enter a single interpolation pass. The site navigation slot is handled separately.

The renderer and `assets` command share one asset plan: a sorted regular-file walk excluding `.DS_Store`, SHA-256 hashes, fail-closed path and link validation, and ledger, report and archive rotation. Real runs write an empty `.rotkeeper-generated` marker in the output root; only marked trees are pruned. Full marked renders prune stale `.html` pages outside `output/assets/` and stale files under `output/assets/`, remove leftover `.blood-tmp-` files from interrupted atomic writes, and reconcile page entries in `bones/manifest.txt` while preserving non-page entries. Partial `--page` renders publish selected pages and assets and append manifest entries without pruning or removing entries. The renderer holds all planned pages in memory, validates asset and page destinations, then publishes assets, the ledger/report/archive, pages, pruned stale output, the reconciled manifest and finally the marker. Writes replace individual files atomically. A disk error during publication can leave a partially updated site; rerunning converges by republishing pages, pruning stale output and reconciling the manifest. No transaction spans the whole build. Source trees must be trusted. Raw HTML and URL schemes are permitted for compatibility.
