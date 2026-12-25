# Milestones

0. Trace dispatcher, environment, adapter and harness. Pin both references and record differences.
1. Compile a standalone command, discover roots, validate YAML and layouts, smoke-test Markdown and report site health.
2. Render real Markdown through existing themes, mirror assets and track page paths. Compare with an isolated oracle before extending the supported surface.
3. Close Markdown, navigation, sidecar, extension and template gaps. Classify body, link and whole-page diffs independently across the 133 Markdown and 2 Textile sources.
4. Port init and new, then assets, scan, glue, links and accessibility. Add pack, framework release and bump. Finish reports, DIP, binder and the smoke matrix.
5. Evaluate additional formats independently. Test format precedence and output collisions for supported formats.
6. Rebuild unchanged sites that use supported features in all layouts on supported targets. Verify clean and incremental reproducibility and audit licenses and dependencies. Measure startup, config, discovery, page, site, incremental and packaging times, peak memory, size and child process count before releasing.

## Current checkpoint

Phases 0 and 1 have a working baseline. Phase 2 reaches real pages, asset copies and the page manifest. The next acceptance gate is complete docs/help navigation and heading parity on the isolated site, followed by asset ledger and ownership behavior. Keep the HTML body and non-documentation page assertions green. Measure release readiness against the workflows we support in all three layouts.

## Renderer scope

Oliver is a comparison tool during development. A new Oliver feature does not automatically enter the Blood roadmap.

1. Identify sites, files and configuration keys that depend on the feature. Record what a reader would lose if it were omitted.
2. Check for a maintained Blood library. Decide whether the publishing benefit warrants ongoing implementation and testing. Record the decision as supported, deferred or out of scope in [COMPATIBILITY.md](COMPATIBILITY.md).
3. For supported behavior, add fixtures and compare against the reference. For excluded behavior, test an actionable diagnostic before publication and document a safe way to keep publishing. Never silently skip a source or expose private comments.

[Textile](https://github.com/drawmeanelephant/rotkeeper-blood/issues/13) is supported natively. [Cooklang](https://github.com/drawmeanelephant/rotkeeper-blood/issues/14) is the next format decision; the two recipes may remain on the original pipeline indefinitely. Evaluate Oliver-specific extensions such as math and embeds separately. Keep testing the existing Markdown and Textile corpus even if the mixed-format site never builds in full.

## GitHub work queue

Start with [#1 · Documentation navigation and headings](https://github.com/drawmeanelephant/rotkeeper-blood/issues/1). Each issue includes an acceptance check. GitHub tracks current status.

### [Phase 2 · Site builds](https://github.com/drawmeanelephant/rotkeeper-blood/milestone/1)

- [#2 · Mirror assets and maintain the checksum ledger](https://github.com/drawmeanelephant/rotkeeper-blood/issues/2)
- [#3 · Protect output ownership and reconcile the page manifest](https://github.com/drawmeanelephant/rotkeeper-blood/issues/3)

### [Phase 3 · Renderer compatibility](https://github.com/drawmeanelephant/rotkeeper-blood/milestone/2)

- [#1 · Match docs and help navigation across the reference site](https://github.com/drawmeanelephant/rotkeeper-blood/issues/1)
- [#4 · Harden Markdown extensions and private comment handling](https://github.com/drawmeanelephant/rotkeeper-blood/issues/4)
- [#5 · Complete metadata and template compatibility](https://github.com/drawmeanelephant/rotkeeper-blood/issues/5)

### [Phase 4 · Operational parity](https://github.com/drawmeanelephant/rotkeeper-blood/milestone/3)

- [#6 · Implement non-destructive init and new](https://github.com/drawmeanelephant/rotkeeper-blood/issues/6)
- [#7 · Close status, preflight and configuration gaps](https://github.com/drawmeanelephant/rotkeeper-blood/issues/7)
- [#8 · Implement scan and glue](https://github.com/drawmeanelephant/rotkeeper-blood/issues/8)
- [#9 · Port links and a11y audits](https://github.com/drawmeanelephant/rotkeeper-blood/issues/9)
- [#10 · Build pack, release and bump workflows](https://github.com/drawmeanelephant/rotkeeper-blood/issues/10)
- [#11 · Port book, DIP, autopsy and showcase](https://github.com/drawmeanelephant/rotkeeper-blood/issues/11)
- [#12 · Implement test and smoke with isolated layout fixtures](https://github.com/drawmeanelephant/rotkeeper-blood/issues/12)

### [Phase 5 · Additional formats](https://github.com/drawmeanelephant/rotkeeper-blood/milestone/4)

- [#13 · Render Textile sources natively](https://github.com/drawmeanelephant/rotkeeper-blood/issues/13)
- [#14 · Decide whether to support Cooklang recipes](https://github.com/drawmeanelephant/rotkeeper-blood/issues/14)
- [#15 · Validate XHTML independently of other input formats](https://github.com/drawmeanelephant/rotkeeper-blood/issues/15)

### [Phase 6 · Release readiness](https://github.com/drawmeanelephant/rotkeeper-blood/milestone/5)

- [#16 · Verify release targets, reproducibility and performance](https://github.com/drawmeanelephant/rotkeeper-blood/issues/16)
