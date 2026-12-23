# Milestones

0. Trace dispatcher, environment, adapter and harness. Pin both references and record differences.
1. Compile a standalone command, discover roots, validate YAML and layouts, smoke-test Markdown and report site health.
2. Render real Markdown through existing themes, mirror assets and track page paths. Compare with an isolated oracle before extending the supported surface.
3. Close Markdown, navigation, sidecar, extension and template gaps. Classify body, link and whole-page diffs independently across the 133 Markdown sources.
4. Port init and new, then assets, scan, glue, links and accessibility. Add pack, framework release and bump. Finish reports, DIP, binder and the smoke matrix.
5. Complete Textile, Cooklang and XML-validated XHTML, with format precedence and cross-format collisions.
6. Rebuild unchanged sites in all layouts on supported targets. Verify clean and incremental reproducibility and audit licenses and dependencies. Measure startup, config, discovery, page, site, incremental and packaging times, peak memory, size and child process count before releasing.

## Current checkpoint

Phases 0 and 1 have a working baseline. Phase 2 reaches real pages, asset copies and the page manifest. The next acceptance gate is complete docs/help navigation and heading parity on the isolated site, followed by asset ledger and ownership behavior. Keep the HTML body and non-documentation page assertions green. The site-wide mixed-format command remains blocked until phase 5.
