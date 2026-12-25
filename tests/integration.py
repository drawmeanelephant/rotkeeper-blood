"""Offline test driver only. All site writes are under a fresh temporary root."""
from html.parser import HTMLParser
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile

PROJECT = Path(__file__).resolve().parents[1]
BINARY = PROJECT / "rotkeeper-blood"
REFERENCE = Path(os.environ.get("ROTKEEPER_SRC", PROJECT.parent / "rotkeeper")).resolve()
REV = "df9918a323832e0c63de133557b874d31d1fe4c6"


def invoke(site, *args, expected=0, env=None):
    run_env = {"PATH": "/nonexistent"}
    if env:
        run_env.update(env)
    result = subprocess.run([BINARY, *args], cwd=site, env=run_env,
                            text=True, capture_output=True)
    assert result.returncode == expected, (args, result.stderr, result.stdout)
    return result


def snapshot(root):
    return {str(p.relative_to(root)): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in root.rglob("*") if p.is_file()}


def expected_ledger(assets_dir):
    entries = []
    for path in sorted(assets_dir.rglob("*")):
        if not path.is_file() or path.is_symlink() or path.name == ".DS_Store":
            continue
        rel = path.relative_to(assets_dir).as_posix()
        entries.append((rel, hashlib.sha256(path.read_bytes()).hexdigest()))
    if not entries:
        return "# assets: []\n"
    return "".join(f'- path: "{rel}"\n  sha256: "{digest}"\n' for rel, digest in entries)


def layouts(root):
    for style, content, themes, assets, output in [
        ("crypt", "home/content", "bones/templates", "home/assets", "output"),
        ("busy", "home/content", "templates", "assets", "output"),
        ("sterile", "src/content", "config/templates", "src/assets", "dist"),
    ]:
        site = root / style
        for folder in ["bones/config", "bones/meta", content, themes, assets]:
            (site / folder).mkdir(parents=True)
        cfg = site / "bones/config/rotkeeper.yaml"
        cfg.write_text(f"layout_style: {style}\nmarkdown_extensions: [comments]\ndefault_template: test.html\n")
        (site / themes / "test.html").write_text("<title>$title$</title>$body$ $assets_root$")
        (site / assets / "raw").write_bytes(bytes(range(256)))
        source = site / content / "index.md"
        source.write_text("---\ntitle: Test\n---\n%%private%%[ok](index.md?q#x)")
        (site / "bones/meta/index.soul.md").write_text("---\ntitle: 'A & B'\n---\n")
        before = snapshot(site)
        invoke(source.parent, "preflight")
        invoke(site, "render", "--dry-run")
        assert snapshot(site) == before and not (site / output).exists()
        expected = expected_ledger(site / assets)
        invoke(site, "render")
        page = site / output / "index.html"
        assert page.read_text() == '<title>A &amp; B</title><p><a href="index.html?q#x">ok</a></p>\n ./assets/'
        assert (site / output / ".rotkeeper-generated").read_bytes() == b""
        assert (site / output / "assets/raw").read_bytes() == bytes(range(256))
        assert (site / "bones/asset-manifest.yaml").read_text() == expected
        invoke(site, "render")
        assert (site / "bones/manifest.txt").read_text() == f"{output}/index.html\n"
        assert (site / "bones/asset-manifest.yaml").read_text() == expected
        assert any(a.read_bytes() == expected.encode() for a in (site / "bones/archive").glob("asset-manifest-*.yaml"))
        assert json.loads(invoke(site, "status", "--json").stdout)["content_pulse"]["total_md"] == 1
        source.write_text("%%unclosed SECRET")
        before = snapshot(site)
        assert "SECRET" not in invoke(site, "render", expected=1).stderr
        assert snapshot(site) == before
        source.write_text("---\ntemplate: ../escape.html\n---\nattack")
        assert "unsafe" in invoke(site, "render", expected=1).stderr
        source.write_text("ok")
        page.unlink()
        page.symlink_to(root / "outside")
        assert "refusing" in invoke(site, "render", expected=1).stderr
        assert not (root / "outside").exists()
        page.unlink()
        (site / output / "assets").rename(site / output / "previous")
        (site / output / "assets").symlink_to(root)
        invoke(site, "render", expected=1)
        assert not (root / "raw").exists()
    for command in ["cleanup", "reseed", "sync-inbox", "ingest", "bogus"]:
        invoke(root, command, expected=1)


def assets_fixture(root):
    site = root / "assets-native"
    for rel in ["bones/config", "bones/templates", "home/content", "home/assets/nested"]:
        (site / rel).mkdir(parents=True)
    (site / "bones/config/rotkeeper.yaml").write_text(
        "layout_style: crypt\nmarkdown_extensions: [comments]\ndefault_template: test.html\n")
    (site / "bones/templates/test.html").write_text("<title>$title$</title>$body$ $assets_root$")
    (site / "home/content/index.md").write_text("---\ntitle: Test\n---\n# Test\n")
    files = {
        "a.txt": b"alpha",
        "empty.bin": b"",
        "nested/b.bin": bytes(range(256)),
        ".DS_Store": b"junk",
        "nested/.DS_Store": b"junk",
    }
    for rel, data in files.items():
        path = site / "home/assets" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    os.chmod(site / "home/assets/a.txt", 0o751)
    os.utime(site / "home/assets/a.txt", ns=(1_700_000_000_123_456_789,) * 2)
    expected = expected_ledger(site / "home/assets")

    before = snapshot(site)
    invoke(site, "assets", "--dry-run")
    assert snapshot(site) == before
    assert not (site / "output").exists()
    assert not (site / "bones/archive").exists()
    assert not (site / "bones/reports").exists()
    invoke(site, "render", "--dry-run")
    assert snapshot(site) == before and not (site / "output").exists()

    invoke(site, "assets")
    assert (site / "bones/asset-manifest.yaml").read_text() == expected
    reports = sorted((site / "bones/reports").glob("asset-report-*.yaml"))
    assert len(reports) == 1 and reports[0].read_text() == expected
    assert not list((site / "bones/archive").glob("asset-manifest-*.yaml"))
    out = site / "output/assets"
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()) == [
        "a.txt", "empty.bin", "nested/b.bin"]
    assert (out / "a.txt").read_bytes() == b"alpha"
    assert (out / "nested/b.bin").read_bytes() == bytes(range(256))
    assert (out / "a.txt").stat().st_mode & 0o777 == 0o751
    assert (out / "a.txt").stat().st_mtime_ns == (site / "home/assets/a.txt").stat().st_mtime_ns
    assert not (out / ".DS_Store").exists() and not (out / "nested/.DS_Store").exists()

    first = (site / "bones/asset-manifest.yaml").read_bytes()
    invoke(site, "assets")
    assert (site / "bones/asset-manifest.yaml").read_bytes() == first
    assert any(a.read_bytes() == first for a in (site / "bones/archive").glob("asset-manifest-*.yaml"))
    reports = sorted((site / "bones/reports").glob("asset-report-*.yaml"))
    assert reports and all(r.read_bytes() == first for r in reports)

    (site / "home/assets/a.txt").write_bytes(b"beta")
    invoke(site, "assets")
    second = expected_ledger(site / "home/assets").encode()
    assert (site / "bones/asset-manifest.yaml").read_bytes() == second
    assert any(a.read_bytes() == first for a in (site / "bones/archive").glob("asset-manifest-*.yaml"))

    (site / "home/assets/nested/b.bin").unlink()
    invoke(site, "assets")
    third = expected_ledger(site / "home/assets")
    assert (site / "bones/asset-manifest.yaml").read_text() == third
    assert "nested/b.bin" not in third
    assert any(a.read_bytes() == second for a in (site / "bones/archive").glob("asset-manifest-*.yaml"))

    shutil.rmtree(site / "output")
    invoke(site, "render")
    assert (site / "bones/asset-manifest.yaml").read_text() == third
    assert sorted(p.relative_to(site / "output/assets").as_posix()
                  for p in (site / "output/assets").rglob("*") if p.is_file()) == ["a.txt", "empty.bin"]
    assert (site / "output/assets/a.txt").read_bytes() == b"beta"

    (site / "home/assets/bad name.txt").write_bytes(b"x")
    before = snapshot(site)
    result = invoke(site, "assets", expected=1)
    assert "illegal" in result.stderr
    assert snapshot(site) == before
    (site / "home/assets/bad name.txt").unlink()

    outside = root / "outside-secret"
    outside.write_bytes(b"secret")
    (site / "home/assets/evil-link").symlink_to(outside)
    before = snapshot(site)
    result = invoke(site, "assets", expected=1)
    assert "refusing" in result.stderr
    assert snapshot(site) == before
    assert not (site / "output/assets/evil-link").exists()
    (site / "home/assets/evil-link").unlink()

    outside_dir = root / "outside-dir"
    outside_dir.mkdir()
    (outside_dir / "x").write_bytes(b"x")
    (site / "home/assets/linkdir").symlink_to(outside_dir)
    before = snapshot(site)
    result = invoke(site, "assets", expected=1)
    assert "refusing" in result.stderr and snapshot(site) == before
    (site / "home/assets/linkdir").unlink()

    shutil.rmtree(site / "output/assets")
    (site / "output/assets").symlink_to(outside_dir)
    before = snapshot(site)
    result = invoke(site, "assets", expected=1)
    assert "refusing" in result.stderr and snapshot(site) == before
    assert not (outside_dir / "a.txt").exists()
    (site / "output/assets").unlink()

    manifest = site / "bones/asset-manifest.yaml"
    manifest_bytes = manifest.read_bytes()
    manifest.unlink()
    manifest.symlink_to(outside)
    before = snapshot(site)
    result = invoke(site, "assets", expected=1)
    assert "refusing" in result.stderr and snapshot(site) == before
    assert outside.read_bytes() == b"secret"
    manifest.unlink()
    manifest.write_bytes(manifest_bytes)

    shutil.rmtree(site / "home/assets")
    before = snapshot(site)
    result = invoke(site, "assets", expected=1)
    assert "Runtime readiness failure: Directory for ASSETS_DIR not found" in result.stderr
    assert snapshot(site) == before

    (site / "home/assets").mkdir()
    invoke(site, "assets")
    assert (site / "bones/asset-manifest.yaml").read_text() == "# assets: []\n"
    reports = sorted((site / "bones/reports").glob("asset-report-*.yaml"))
    assert reports and reports[-1].read_text() == "# assets: []\n"
    assert (site / "output/assets").is_dir()
    print("assets fixture passed")


def assets_layouts(root):
    for style, assets_rel, output_rel in [
        ("crypt", "home/assets", "output"),
        ("busy", "assets", "output"),
        ("sterile", "src/assets", "dist"),
    ]:
        oracle, native = root / f"assets-{style}-oracle", root / f"assets-{style}-native"
        for site in (oracle, native):
            export(site)
            if style == "busy":
                (site / "home/assets").rename(site / "assets")
                (site / "bones/templates").rename(site / "templates")
                with open(site / "bones/config/rotkeeper.yaml", "a") as handle:
                    handle.write("\nlayout_style: busy\n")
            elif style == "sterile":
                (site / "src").mkdir()
                (site / "home/assets").rename(site / "src/assets")
                (site / "config").mkdir()
                (site / "bones/templates").rename(site / "config/templates")
                (site / "home/content").rename(site / "src/content")
                with open(site / "bones/config/rotkeeper.yaml", "a") as handle:
                    handle.write("\nlayout_style: sterile\n")
            assets_dir = site / assets_rel
            (assets_dir / "nested").mkdir(exist_ok=True)
            (assets_dir / "nested/blob.bin").write_bytes(bytes(range(256)) * 3)
            (assets_dir / ".DS_Store").write_bytes(b"junk")
            (assets_dir / "nested/.DS_Store").write_bytes(b"junk")
            os.chmod(assets_dir / "nested/blob.bin", 0o751)
            os.utime(assets_dir / "nested/blob.bin", ns=(1_700_000_000_123_456_789,) * 2)
        old_manifest = (oracle / "bones/asset-manifest.yaml").read_bytes()
        expected = expected_ledger(oracle / assets_rel).encode()
        subprocess.run(["bash", "rotkeeper.sh", "assets"], cwd=oracle, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        invoke(native, "assets")

        def tree(site):
            base = site / output_rel / "assets"
            return {p.relative_to(base).as_posix(): (p.read_bytes(), p.stat().st_mode & 0o777, p.stat().st_mtime_ns)
                    for p in base.rglob("*") if p.is_file()}

        assert tree(native) == tree(oracle), style
        assert (native / output_rel / ".rotkeeper-generated").read_bytes() == b""
        assert (oracle / output_rel / ".rotkeeper-generated").read_bytes() == b""
        assert (native / "bones/asset-manifest.yaml").read_bytes() == expected
        assert (oracle / "bones/asset-manifest.yaml").read_bytes() == expected
        for site in (oracle, native):
            reports = sorted((site / "bones/reports").glob("asset-report-*.yaml"))
            assert len(reports) == 1 and reports[0].read_bytes() == expected, style
            archives = sorted((site / "bones/archive").glob("asset-manifest-*.yaml"))
            assert len(archives) == 1 and archives[0].read_bytes() == old_manifest, style
        print(f"assets fixture {style}: {len(tree(native))} assets and ledger match the reference")


def protected_snapshot(site):
    result = {}
    for rel in ["output", "bones/manifest.txt", "bones/asset-manifest.yaml", "bones/archive", "bones/reports"]:
        path = site / rel
        if path.is_dir():
            for key, value in snapshot(path).items():
                result[f"{rel}/{key}"] = value
        elif path.is_file():
            result[rel] = (path.stat().st_mtime_ns, hashlib.sha256(path.read_bytes()).hexdigest())
    return result


def ownership_site(root, name):
    site = root / name
    for rel in ["bones/config", "bones/templates", "bones/meta", "home/content", "home/assets"]:
        (site / rel).mkdir(parents=True)
    (site / "bones/config/rotkeeper.yaml").write_text(
        "layout_style: crypt\nmarkdown_extensions: [comments]\ndefault_template: test.html\n")
    (site / "bones/templates/test.html").write_text("<title>$title$</title>$body$ $assets_root$")
    (site / "bones/meta/index.soul.md").write_text("---\ntitle: Home Soul\n---\n")
    (site / "bones/author.txt").write_text("author bones\n")
    (site / "home/content/index.md").write_text("---\ntitle: Home\n---\n# Home\n")
    (site / "home/content/other.md").write_text("---\ntitle: Other\n---\n# Other\n")
    (site / "home/content/author-note.txt").write_text("author content\n")
    (site / "home/assets/a.txt").write_bytes(b"alpha")
    (site / "home/assets/nested").mkdir()
    (site / "home/assets/nested/b.bin").write_bytes(bytes(range(256)))
    (site / "home/assets/author.txt").write_text("author asset\n")
    return site


def ownership_marking_fixture(root):
    site = ownership_site(root, "ownership-native")
    out = site / "output"
    (out / "assets").mkdir(parents=True)
    (out / "stale.html").write_text("stale page")
    (out / "author.html").write_text("author html")
    (out / "CNAME").write_text("example.com\n")
    (out / "robots.txt").write_text("User-agent: *\n")
    (out / "author-notes.txt").write_text("keep me\n")
    (out / "assets/stale.txt").write_text("stale asset")
    (out / "assets/.DS_Store").write_text("junk")
    sources = ["bones/config/rotkeeper.yaml", "bones/templates/test.html", "bones/meta/index.soul.md",
               "bones/author.txt", "home/content/index.md", "home/content/other.md",
               "home/content/author-note.txt", "home/assets/a.txt", "home/assets/nested/b.bin",
               "home/assets/author.txt"]
    source_before = {rel: (site / rel).read_bytes() for rel in sources}
    before = snapshot(site)
    invoke(site, "render", "--dry-run")
    assert snapshot(site) == before and not (out / ".rotkeeper-generated").exists()
    invoke(site, "render")
    assert (out / ".rotkeeper-generated").read_bytes() == b""
    assert (out / "index.html").read_text().startswith("<title>Home Soul</title>")
    assert (out / "other.html").exists()
    assert (out / "stale.html").exists() and (out / "author.html").exists()
    assert (out / "assets/stale.txt").exists() and (out / "assets/.DS_Store").exists()
    assert (out / "CNAME").read_text() == "example.com\n"
    assert (out / "robots.txt").read_text() == "User-agent: *\n"
    assert (out / "author-notes.txt").read_text() == "keep me\n"
    assert (site / "bones/manifest.txt").read_text() == "output/index.html\noutput/other.html\n"
    for rel, data in source_before.items():
        assert (site / rel).read_bytes() == data, rel
    invoke(site, "render")
    assert not (out / "stale.html").exists() and not (out / "author.html").exists()
    assert not (out / "assets/stale.txt").exists() and not (out / "assets/.DS_Store").exists()
    assert (out / "CNAME").exists() and (out / "robots.txt").exists() and (out / "author-notes.txt").exists()
    assert (out / "index.html").exists() and (out / "other.html").exists()
    assert (site / "bones/manifest.txt").read_text() == "output/index.html\noutput/other.html\n"

    (site / "home/content/other.md").unlink()
    (site / "home/assets/nested/b.bin").unlink()
    invoke(site, "render")
    assert not (out / "other.html").exists()
    assert not (out / "assets/nested/b.bin").exists()
    assert (out / "index.html").exists()
    assert (site / "bones/manifest.txt").read_text() == "output/index.html\n"
    ledger = expected_ledger(site / "home/assets")
    assert (site / "bones/asset-manifest.yaml").read_text() == ledger
    assert "nested/b.bin" not in ledger
    assert (out / "CNAME").exists() and (out / "robots.txt").exists() and (out / "author-notes.txt").exists()

    digest = "0" * 64
    (site / "bones/manifest.txt").write_text(
        f"output/index.html\noutput/index.html\noutput/old.html\nbones/archive/tomb.tar.gz  {digest}\n# note\n")
    invoke(site, "render")
    assert (site / "bones/manifest.txt").read_text() == (
        f"output/index.html\nbones/archive/tomb.tar.gz  {digest}\n# note\n")

    (out / "assets/stale2.txt").write_text("stale2")
    (out / "assets/.DS_Store").write_text("junk")
    before = snapshot(site)
    invoke(site, "assets", "--dry-run")
    assert snapshot(site) == before and (out / "assets/stale2.txt").exists()
    invoke(site, "assets")
    assert not (out / "assets/stale2.txt").exists() and not (out / "assets/.DS_Store").exists()
    assert (out / ".rotkeeper-generated").read_bytes() == b""
    assert (out / "CNAME").exists()

    (out / ".rotkeeper-generated").unlink()
    (out / "assets/stale3.txt").write_text("stale3")
    invoke(site, "assets")
    assert (out / "assets/stale3.txt").exists() and (out / ".rotkeeper-generated").exists()
    invoke(site, "assets")
    assert not (out / "assets/stale3.txt").exists()
    print("ownership marking fixture passed")


def ownership_partial_fixture(root):
    site = ownership_site(root, "ownership-partial")
    (site / "home/content/third.md").write_text("---\ntitle: Third\n---\n# Third\n")
    out = site / "output"
    (out / "assets").mkdir(parents=True)
    (out / ".rotkeeper-generated").write_text("")
    (out / "old.html").write_text("old page")
    (out / "other.html").write_text("old other")
    (out / "third.html").write_text("old third")
    (out / "assets/old.txt").write_text("old asset")
    (site / "bones/manifest.txt").write_text(
        "output/index.html\noutput/other.html\noutput/third.html\noutput/old.html\n")
    (site / "home/content/index.md").write_text("---\ntitle: Home\n---\n# Updated Home\n")
    invoke(site, "render", "--page", "index.md")
    assert "Updated Home" in (out / "index.html").read_text()
    assert (out / "other.html").read_text() == "old other"
    assert (out / "third.html").read_text() == "old third"
    assert (out / "old.html").exists()
    assert (out / "assets/old.txt").exists()
    assert (site / "bones/manifest.txt").read_text() == (
        "output/index.html\noutput/other.html\noutput/third.html\noutput/old.html\n")
    before = snapshot(site)
    assert "expected an existing Markdown or Textile path" in invoke(
        site, "render", "--page", "missing.md", expected=1).stderr
    assert snapshot(site) == before
    (site / "home/content/bad.md").write_text("%%unclosed SECRET")
    before = snapshot(site)
    result = invoke(site, "render", "--page", "bad.md", expected=1)
    assert "SECRET" not in result.stderr and snapshot(site) == before
    before = snapshot(site)
    result = invoke(site, "render", expected=1)
    assert "SECRET" not in result.stderr and snapshot(site) == before
    (site / "home/content/bad.md").unlink()
    invoke(site, "render")
    assert not (out / "old.html").exists() and not (out / "assets/old.txt").exists()
    assert (out / "index.html").exists() and (out / "other.html").exists() and (out / "third.html").exists()
    assert (site / "bones/manifest.txt").read_text() == (
        "output/index.html\noutput/other.html\noutput/third.html\n")
    (out / ".rotkeeper-generated").unlink()
    (out / "stale-partial.html").write_text("stale partial")
    invoke(site, "render", "--page", "index.md")
    assert (out / "stale-partial.html").exists() and (out / ".rotkeeper-generated").exists()
    invoke(site, "render")
    assert not (out / "stale-partial.html").exists()
    print("ownership partial fixture passed")


def ownership_failure_fixture(root):
    site = ownership_site(root, "ownership-discovery")
    invoke(site, "render")
    out = site / "output"
    (out / "stale.html").write_text("stale")
    (site / "bones/manifest.txt").write_text("output/index.html\noutput/other.html\noutput/stale.html\n")
    outside = root / "outside-discovery.txt"
    outside.write_text("secret")
    (site / "home/content/link.md").symlink_to(outside)
    before = protected_snapshot(site)
    result = invoke(site, "render", expected=1)
    assert "refusing" in result.stderr and protected_snapshot(site) == before
    assert outside.read_text() == "secret"
    (site / "home/content/link.md").unlink()
    os.mkfifo(site / "home/content/pipe.md")
    before = protected_snapshot(site)
    result = invoke(site, "render", expected=1)
    assert "refusing" in result.stderr and protected_snapshot(site) == before
    (site / "home/content/pipe.md").unlink()
    (site / "home/content/secret").mkdir()
    (site / "home/content/secret/hidden.md").write_text("hidden")
    os.chmod(site / "home/content/secret", 0)
    before = protected_snapshot(site)
    try:
        result = invoke(site, "render", expected=1)
        assert result.stderr.strip() and protected_snapshot(site) == before
    finally:
        os.chmod(site / "home/content/secret", 0o755)
    (site / "home/content/secret/hidden.md").unlink()
    (site / "home/content/secret").rmdir()
    (site / "home/content/bad\tname.md").write_text("bad")
    before = protected_snapshot(site)
    result = invoke(site, "render", expected=1)
    assert "unsafe" in result.stderr and protected_snapshot(site) == before
    (site / "home/content/bad\tname.md").unlink()

    site = ownership_site(root, "ownership-duplicate")
    (site / "home/content/dup.md").write_text("---\ntitle: Dup\n---\n# Dup\n")
    (site / "home/content/dup.textile").write_text("h1. Dup\n")
    before = protected_snapshot(site)
    result = invoke(site, "render", expected=1)
    assert "output collision" in result.stderr and protected_snapshot(site) == before
    (site / "home/content/dup.textile").unlink()
    (site / "home/content/assets").mkdir()
    (site / "home/content/assets/page.md").write_text("---\ntitle: A\n---\n# A\n")
    before = protected_snapshot(site)
    result = invoke(site, "render", expected=1)
    assert "output collision" in result.stderr and protected_snapshot(site) == before

    site = ownership_site(root, "ownership-symlink")
    invoke(site, "render")
    out = site / "output"
    outside = root / "outside-symlink.txt"
    outside.write_text("secret")
    outside_dir = root / "outside-symlink-dir"
    outside_dir.mkdir()
    (outside_dir / "keep.txt").write_text("keep")
    for rel, target in [("evil.html", outside), ("evil-dir", outside_dir), ("assets/evil", outside_dir)]:
        link = out / rel
        link.symlink_to(target)
        before = protected_snapshot(site)
        result = invoke(site, "render", expected=1)
        assert "refusing" in result.stderr and protected_snapshot(site) == before, rel
        assert outside.read_text() == "secret" and (outside_dir / "keep.txt").read_text() == "keep"
        link.unlink()
    manifest = site / "bones/manifest.txt"
    manifest_bytes = manifest.read_bytes()
    manifest.unlink()
    manifest.symlink_to(outside)
    before = protected_snapshot(site)
    result = invoke(site, "render", expected=1)
    assert "refusing" in result.stderr and protected_snapshot(site) == before
    assert outside.read_text() == "secret"
    manifest.unlink()
    manifest.write_bytes(manifest_bytes)
    marker = out / ".rotkeeper-generated"
    marker.unlink()
    marker.symlink_to(outside)
    before = protected_snapshot(site)
    result = invoke(site, "render", expected=1)
    assert "refusing" in result.stderr and protected_snapshot(site) == before
    assert outside.read_text() == "secret"
    marker.unlink()
    marker.mkdir()
    before = protected_snapshot(site)
    result = invoke(site, "render", expected=1)
    assert "expected file, found directory" in result.stderr and protected_snapshot(site) == before
    marker.rmdir()
    marker.write_text("")
    backup = root / "ownership-symlink-output-backup"
    out.rename(backup)
    out.symlink_to(outside_dir)
    result = invoke(site, "render", expected=1)
    assert "refusing" in result.stderr
    assert sorted(p.name for p in outside_dir.iterdir()) == ["keep.txt"]
    out.unlink()
    backup.rename(out)
    print("ownership failure fixture passed")


def ownership_recovery_fixture(root):
    site = ownership_site(root, "ownership-recovery")
    (site / "home/content/sub").mkdir()
    (site / "home/content/sub/page.md").write_text("---\ntitle: Sub\n---\n# Sub\n")
    out = site / "output"
    (out / "assets").mkdir(parents=True)
    (out / ".rotkeeper-generated").write_text("")
    (out / "index.html").write_text("old index")
    (out / "old.html").write_text("stale")
    (out / "assets/old.txt").write_text("stale asset")
    (out / "assets/a.txt").write_text("old asset")
    (out / ".index.html.blood-tmp-999-0").write_text("leftover temp")
    (out / "CNAME").write_text("example.com\n")
    (site / "bones/manifest.txt").write_text(
        "output/index.html\noutput/index.html\noutput/old.html\n")
    invoke(site, "render")
    assert (out / "index.html").read_text().startswith("<title>Home Soul</title>")
    assert (out / "sub/page.html").read_text().startswith("<title>Sub</title>")
    assert not (out / "old.html").exists() and not (out / "assets/old.txt").exists()
    assert not (out / ".index.html.blood-tmp-999-0").exists()
    assert (out / "CNAME").read_text() == "example.com\n"
    assert (site / "bones/manifest.txt").read_text() == (
        "output/index.html\noutput/other.html\noutput/sub/page.html\n")
    assert (out / ".rotkeeper-generated").read_bytes() == b""

    site = ownership_site(root, "ownership-recovery-unmarked")
    out = site / "output"
    (out / "assets").mkdir(parents=True)
    (out / "index.html").write_text("old index")
    (out / "stale.html").write_text("stale")
    (out / "assets/stale.txt").write_text("stale asset")
    invoke(site, "render")
    assert (out / "stale.html").exists() and (out / "assets/stale.txt").exists()
    assert (out / ".rotkeeper-generated").exists()
    assert (site / "bones/manifest.txt").read_text() == "output/index.html\noutput/other.html\n"
    invoke(site, "render")
    assert not (out / "stale.html").exists() and not (out / "assets/stale.txt").exists()
    assert (site / "bones/manifest.txt").read_text() == "output/index.html\noutput/other.html\n"

    site = ownership_site(root, "ownership-recovery-fail")
    (site / "home/content/sub").mkdir()
    (site / "home/content/sub/b.md").write_text("---\ntitle: B\n---\n# B\n")
    (site / "output/sub").mkdir(parents=True)
    os.chmod(site / "output/sub", 0o555)
    try:
        invoke(site, "render", expected=1)
        assert (site / "output/index.html").exists()
        assert not (site / "output/sub/b.html").exists()
        assert (site / "output/.rotkeeper-generated").exists()
    finally:
        os.chmod(site / "output/sub", 0o755)
    invoke(site, "render")
    assert (site / "output/index.html").exists() and (site / "output/sub/b.html").exists()
    assert (site / "bones/manifest.txt").read_text() == (
        "output/index.html\noutput/other.html\noutput/sub/b.html\n")
    assert not list((site / "output").rglob("*.blood-tmp-*"))

    site = ownership_site(root, "ownership-recovery-assets")
    out = site / "output"
    (out / "assets").mkdir(parents=True)
    (out / ".rotkeeper-generated").write_text("")
    (out / "assets/stale.txt").write_text("stale")
    (out / "assets/.a.txt.blood-tmp-999-0").write_text("leftover temp")
    (site / "bones/archive").mkdir(parents=True)
    (site / "bones/archive/asset-manifest-2026-01-01_0000.yaml").write_text("# old archive\n")
    invoke(site, "assets")
    assert not (out / "assets/stale.txt").exists()
    assert not (out / "assets/.a.txt.blood-tmp-999-0").exists()
    assert (out / "assets/a.txt").read_bytes() == b"alpha"
    assert (site / "bones/asset-manifest.yaml").read_text() == expected_ledger(site / "home/assets")
    assert (site / "bones/archive/asset-manifest-2026-01-01_0000.yaml").read_text() == "# old archive\n"
    assert (out / ".rotkeeper-generated").read_bytes() == b""
    print("ownership recovery fixture passed")


def ownership_fixture(root):
    ownership_marking_fixture(root)
    ownership_partial_fixture(root)
    ownership_failure_fixture(root)
    ownership_recovery_fixture(root)


def ownership_differential_fixture(root):
    oracle, native = root / "ownership-diff-oracle", root / "ownership-diff-native"

    def prepare(site):
        export(site)
        for rel in ["home/content", "home/assets", "bones/meta", "bones/logs", "bones/tmp",
                    "bones/archive", "bones/reports", "output"]:
            path = site / rel
            if path.is_dir():
                shutil.rmtree(path)
            elif path.exists():
                path.unlink()
        for rel in ["home/content", "home/assets", "bones/meta"]:
            (site / rel).mkdir(parents=True)
        (site / "bones/config/rotkeeper.yaml").write_text(
            "project: Probe\nauthor: Probe\ntitle: Probe\nlayout_style: crypt\n"
            "input_format: markdown\nrender_profile: html\nmarkdown_extensions: [comments]\n"
            "default_template: test.html\n")
        (site / "bones/templates/test.html").write_text("<title>$title$</title>$body$ $assets_root$")
        (site / "home/content/index.md").write_text("---\ntitle: Home\n---\n# Home\n")
        (site / "home/content/other.md").write_text("---\ntitle: Other\n---\n# Other\n")
        (site / "home/assets/a.txt").write_bytes(b"alpha")
        (site / "home/assets/nested").mkdir()
        (site / "home/assets/nested/b.bin").write_bytes(bytes(range(256)))
        out = site / "output"
        (out / "assets").mkdir(parents=True)
        (out / "stale.html").write_text("stale")
        (out / "CNAME").write_text("example.com\n")
        (out / "robots.txt").write_text("User-agent: *\n")
        (out / "assets/stale.txt").write_text("stale asset")
        (out / "assets/.DS_Store").write_text("junk")

    for site in (oracle, native):
        prepare(site)

    def output_tree(site):
        base = site / "output"
        return {p.relative_to(base).as_posix(): p.read_bytes() for p in base.rglob("*") if p.is_file()}

    def reference_render(site, expected=0):
        result = subprocess.run(["bash", "rotkeeper.sh", "render"], cwd=site,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if expected == 0:
            assert result.returncode == 0, result.stderr
        else:
            assert result.returncode != 0, result.stdout
        return result

    reference_render(oracle)
    invoke(native, "render")
    assert output_tree(native) == output_tree(oracle)
    assert (oracle / "output/.rotkeeper-generated").read_bytes() == b""
    assert (native / "output/.rotkeeper-generated").read_bytes() == b""
    assert (native / "output/stale.html").exists() and (native / "output/assets/stale.txt").exists()
    assert (native / "output/CNAME").exists() and (native / "output/robots.txt").exists()
    assert (oracle / "bones/manifest.txt").read_text() == (native / "bones/manifest.txt").read_text()

    for site in (oracle, native):
        (site / "home/content/other.md").unlink()
        (site / "home/assets/nested/b.bin").unlink()
    reference_render(oracle)
    invoke(native, "render")
    assert output_tree(native) == output_tree(oracle)
    assert not (native / "output/other.html").exists()
    assert not (native / "output/stale.html").exists()
    assert not (native / "output/assets/stale.txt").exists()
    assert not (native / "output/assets/nested/b.bin").exists()
    assert (native / "output/CNAME").exists() and (native / "output/robots.txt").exists()
    assert (oracle / "bones/asset-manifest.yaml").read_bytes() == (native / "bones/asset-manifest.yaml").read_bytes()
    assert "output/other.html" in (oracle / "bones/manifest.txt").read_text().splitlines()
    assert (native / "bones/manifest.txt").read_text() == "output/index.html\n"

    for site in (oracle, native):
        (site / "home/content/dup.md").write_text("---\ntitle: Dup\n---\n# Dup\n")
        (site / "home/content/dup.textile").write_text("h1. Dup\n")
    before_o, before_n = output_tree(oracle), output_tree(native)
    reference_render(oracle, expected=1)
    invoke(native, "render", expected=1)
    assert output_tree(oracle) == before_o and output_tree(native) == before_n
    for site in (oracle, native):
        (site / "home/content/dup.md").unlink()
        (site / "home/content/dup.textile").unlink()

    for site in (oracle, native):
        (site / "home/content/secret").mkdir()
        (site / "home/content/secret/hidden.md").write_text("hidden")
        os.chmod(site / "home/content/secret", 0)
    before_o, before_n = output_tree(oracle), output_tree(native)
    try:
        reference_render(oracle, expected=1)
        invoke(native, "render", expected=1)
        assert output_tree(oracle) == before_o and output_tree(native) == before_n
    finally:
        for site in (oracle, native):
            os.chmod(site / "home/content/secret", 0o755)
    for site in (oracle, native):
        (site / "home/content/secret/hidden.md").unlink()
        (site / "home/content/secret").rmdir()

    for site in (oracle, native):
        (site / "home/content/sub").mkdir()
        (site / "home/content/sub/page.md").write_text("---\ntitle: Sub\n---\n# Sub\n")
        out = site / "output"
        (out / "index.html").write_text("old index")
        (out / "old.html").write_text("stale")
        (out / "assets/old.txt").write_text("stale asset")
        (out / "assets/a.txt").write_text("old asset")
        (site / "bones/manifest.txt").write_text("output/index.html\noutput/old.html\n")
    reference_render(oracle)
    invoke(native, "render")
    assert output_tree(native) == output_tree(oracle)
    assert not (native / "output/old.html").exists()
    assert not (native / "output/assets/old.txt").exists()
    assert (native / "output/sub/page.html").exists()
    assert (native / "output/CNAME").exists()
    assert (native / "bones/manifest.txt").read_text() == (
        "output/index.html\noutput/sub/page.html\n")
    print("ownership differential fixture: marker, stale pruning and recovery match the reference")


def export(site):
    site.mkdir()
    archive = subprocess.check_output(["git", "-C", REFERENCE, "archive", REV])
    subprocess.run(["tar", "xf", "-"], input=archive, cwd=site, check=True)



class Targets(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.links = []
        self.feed(text.decode())
        self.close()

    def handle_starttag(self, tag, attrs):
        self.links.extend((tag, k, v) for k, v in attrs if k in ("href", "src"))


def bodies(root, sources):
    site = root / "bodies"
    content = site / "home/content"
    (site / "bones/config").mkdir(parents=True)
    (site / "bones/templates").mkdir()
    (site / "home/assets").mkdir(parents=True)
    (site / "bones/templates/body.html").write_text("$body$")
    (site / "bones/config/rotkeeper.yaml").write_text(
        "default_template: body.html\nmarkdown_extensions: [comments, highlights, callouts]\n")
    reference = {}
    sources_list = sorted(list(sources.rglob("*.md")) + list(sources.rglob("*.textile")))
    for path in sources_list:
        name = path.relative_to(sources)
        raw = path.read_bytes()
        body = raw
        if raw.startswith(b"---\n"):
            _, sep, body = raw[4:].partition(b"\n---\n")
            assert sep, name
        target = content / "bodies" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        if path.suffix == ".textile":
            reference[name] = subprocess.check_output(
                ["oliver", "render", "--from", "textile"], input=body, cwd=site)
        else:
            reference[name] = subprocess.check_output(
                ["oliver", "render", "--from", "markdown", "--comments", "--highlights", "--callouts"],
                input=body, cwd=site)
    invoke(site, "render")
    different, links = [], []
    for name, expected in reference.items():
        actual = (site / "output" / "bodies" / name.with_suffix(".html")).read_bytes()
        if actual != expected:
            different.append(name)
        if Targets(actual).links != Targets(expected).links:
            links.append(name)
    print(f"{len(reference)-len(different)}/{len(reference)} identical bodies, {len(links)} link differences")
    print("Different body targets:", *map(str, links))
    print("Different bodies:", *map(str, different))
    assert not different and not links


def differential(root):
    oracle, native, equiv = root / "oracle", root / "native", root / "oracle-equiv"
    for site in (oracle, native, equiv):
        export(site)
    excluded = [
        Path("home/content/recipes/necromancers-stew.cook"),
        Path("home/content/recipes/gravediggers-pie.cook"),
    ]
    for rel in excluded:
        (equiv / rel).unlink()
    old_manifest = (oracle / "bones/asset-manifest.yaml").read_bytes()
    subprocess.run(["bash", "rotkeeper.sh", "render"], cwd=oracle, check=True)
    subprocess.run(["bash", "rotkeeper.sh", "render"], cwd=equiv, check=True)
    sources = native / "home/content"
    bodies(root, sources)
    pages = sorted(p.relative_to(sources) for p in sources.rglob("*.md"))
    textile_pages = sorted(p.relative_to(sources) for p in sources.rglob("*.textile"))
    assert len(pages) == 133 and len(textile_pages) == 2
    xhtml = Path("docs/xhtml-profile.md")
    assert xhtml in pages
    before = snapshot(native)
    full = invoke(native, "render", expected=1)
    assert "unsupported input (cooklang is not supported by the native renderer)" in full.stderr
    assert before == snapshot(native)
    selected = sorted(pages + textile_pages)
    invoke(native, "render", *[a for p in selected for a in ("--page", p)])
    targets = {Path("output") / p.with_suffix(".html") for p in selected}
    assert Path("output/docs/xhtml-profile.html") in targets
    assert set((native / "bones/manifest.txt").read_text().splitlines()) == set(map(str, targets))
    assert set(map(str, targets)) <= set((oracle / "bones/manifest.txt").read_text().splitlines())
    assert set((equiv / "bones/manifest.txt").read_text().splitlines()) == set(map(str, targets))
    assert {p.relative_to(native) for p in (native / "output").rglob("*.html")} == targets
    assert {p.relative_to(equiv) for p in (equiv / "output").rglob("*.html")} == targets
    oracle_pages = {p.relative_to(oracle) for p in (oracle / "output").rglob("*.html")}
    cook_pages = {Path("output/recipes/necromancers-stew.html"), Path("output/recipes/gravediggers-pie.html")}
    assert cook_pages <= oracle_pages and cook_pages.isdisjoint(targets)
    assert oracle_pages == targets | cook_pages

    def assets(site):
        return {name: digest for name, (_, digest) in snapshot(site / "output/assets").items()}
    assert assets(native) == assets(oracle)
    assert assets(native) == assets(equiv)
    ledgers = [(site / "bones/asset-manifest.yaml").read_bytes() for site in (native, oracle, equiv)]
    assert ledgers[0] == ledgers[1] == ledgers[2]
    for site in (native, oracle, equiv):
        reports = sorted((site / "bones/reports").glob("asset-report-*.yaml"))
        assert len(reports) == 1 and reports[0].read_bytes() == ledgers[0]
        archives = sorted((site / "bones/archive").glob("asset-manifest-*.yaml"))
        assert len(archives) == 1 and archives[0].read_bytes() == old_manifest

    equivalent = {p for p in targets if (native / p).read_bytes() == (equiv / p).read_bytes()}
    assert equivalent == targets, sorted(str(p) for p in targets - equivalent)
    for special in [Path("output/docs/xhtml-profile.html"), Path("output/docs/textile-guide.html"), Path("output/docs/textile-showcase.html")]:
        assert special in equivalent, special
    print(f"{len(equivalent)}/{len(targets)} identical full pages on equivalent source inventory, {len(assets(native))} identical assets")

    identical = {p for p in targets if (native / p).read_bytes() == (oracle / p).read_bytes()}
    different = targets - identical
    for name in ["index", "404", "my-first-page", "field-station/index", "docs/xhtml-profile"]:
        assert Path(f"output/{name}.html") in identical, name
    assert not different, sorted(str(p) for p in different)
    print(f"full-site coverage: {len(identical)}/{len(targets)} identical pages against the 137-page reference build; {len(cook_pages)} Cooklang recipe pages remain excluded")


def write_navigation_site(site, pages, templates, sidecars):
    for rel in ["home/content", "bones/meta", "bones/manifest.txt", "output"]:
        path = site / rel
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()
    for rel, text in pages.items():
        path = site / "home/content" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    for rel, text in templates.items():
        (site / "bones/templates" / rel).write_text(text)
    for rel, text in sidecars.items():
        path = site / "bones/meta" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def navigation_fixture(root):
    pages = {
        "index.md": "---\ntitle: Home\n---\n# Home\n",
        "docs/index.md": "---\ntitle: Docs Home\ntemplate: rotkeeper-doc.html\n---\n# Docs Home\n\nWelcome.\n",
        "docs/guide/page.md": """---
title: "Café & <Tea> \\"Quotes\\" 'Apos'"
template: rotkeeper-doc.html
---
# Café & <Tea> "Quotes" 'Apos'

## Section

# Second Heading

<h1 id="keep">Second Heading</h1>

<h1 class="anchor">Café &amp; &lt;Tea&gt; &quot;Quotes&quot; &apos;Apos&apos;</h1>

<H1>CAFÉ &amp; &lt;TEA&gt; &quot;QUOTES&quot; &apos;APOS&apos;</H1>

<h1>Unclosed heading
""",
        "docs/guide/unicode.md": '---\ntitle: "Café ☕"\ntemplate: rotkeeper-doc.html\n---\n# CAFÉ ☕\n\nBody.\n',
        "docs/café page.md": '---\ntitle: "A & \\"B\\""\ntemplate: rotkeeper-doc.html\n---\n# A & "B"\n\nBody.\n',
        "docs/missing/deep/page.md": "---\ntitle: Deep Page\ntemplate: rotkeeper-doc.html\n---\n# Deep Page\n\nBody.\n",
        "docs/guide/custom.md": "---\ntitle: Custom Wrapper\ntemplate: custom-body.html\n---\n# Custom Wrapper\n\nBody.\n",
        "docs/guide/wrapped.md": "---\ntitle: Wrapped\ntemplate: custom-h1.html\n---\n# Wrapped\n\nBody.\n",
        "docs/guide/tabbed.md": "---\ntitle: Tabbed\ntemplate: custom-tab.html\n---\n# Tabbed\n\nBody.\n",
        "docs/guide/sidecar.md": "---\ntitle: Source Title\ntemplate: rotkeeper-doc.html\n---\n# Sidecar Title\n\nBody.\n",
        "docs/guide/emptysoul.md": "---\ntitle: Kept Title\ntemplate: rotkeeper-doc.html\n---\n# Kept Title\n\nBody.\n",
        "docs/guide/nullsoul.md": "---\ntitle: Null Kept\ntemplate: rotkeeper-doc.html\n---\n# Null Kept\n\nBody.\n",
        "help/index.md": "---\ntitle: Help\ntemplate: rotkeeper-doc.html\n---\n# Help\n\nHelp body.\n",
        "help/extra.md": "---\ntitle: Extra Help\ntemplate: rotkeeper-doc.html\n---\n# Extra Help\n\nExtra body.\n",
    }
    templates = {
        "custom-body.html": "<main>$body$</main>\n",
        "custom-h1.html": '<header><H1 class="x">$title$</H1></header>\n<main>$body$</main>\n',
        "custom-tab.html": '<header><h1\tclass="x">$title$</h1></header>\n<main>$body$</main>\n',
    }
    sidecars = {
        "docs/guide/sidecar.soul.md": '---\ntitle: "Sidecar Title"\n---\n',
        "docs/guide/emptysoul.soul.md": '---\ntitle: ""\n---\n',
        "docs/guide/nullsoul.soul.md": '---\ntitle: "null"\n---\n',
    }
    orphan_pages = {
        "docs/orphan/page.md": "---\ntitle: Orphan Page\ntemplate: rotkeeper-doc.html\n---\n# Orphan Page\n\nBody.\n",
    }
    for label, content in [("navigation", pages), ("navigation-orphan", orphan_pages)]:
        oracle, native = root / f"{label}-oracle", root / f"{label}-native"
        for site in (oracle, native):
            export(site)
            write_navigation_site(site, content, templates, sidecars if label == "navigation" else {})
        subprocess.run(["bash", "rotkeeper.sh", "render"], cwd=oracle, check=True)
        invoke(native, "render")
        expected = sorted(p.relative_to(oracle / "output") for p in (oracle / "output").rglob("*.html"))
        actual = sorted(p.relative_to(native / "output") for p in (native / "output").rglob("*.html"))
        assert actual == expected, (label, actual, expected)
        for rel in expected:
            assert (native / "output" / rel).read_bytes() == (oracle / "output" / rel).read_bytes(), (label, rel)
        print(f"{label} fixture: {len(expected)}/{len(expected)} pages match the reference")


def write_template_site(site, config, templates, pages, sidecars, version="0.10.0\n"):
    for rel in ["home/content", "bones/meta", "bones/manifest.txt", "output"]:
        path = site / rel
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()
    for rel in ["bones/config", "bones/templates", "bones/meta", "home/content", "home/assets"]:
        (site / rel).mkdir(parents=True, exist_ok=True)
    (site / "bones/config/rotkeeper.yaml").write_text(config)
    version_path = site / "bones/config/version"
    if version is None:
        if version_path.exists():
            version_path.unlink()
    else:
        version_path.write_text(version)
    for rel, text in templates.items():
        path = site / "bones/templates" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    for rel, text in pages.items():
        path = site / "home/content" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    for rel, text in sidecars.items():
        path = site / "bones/meta" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def template_fixture(root):
    site = root / "template-native"
    config = """project: Probe
author: Probe
title: Probe
layout_style: crypt
input_format: markdown
render_profile: html
render_system_docs: true
markdown_extensions: [comments]
default_template: missing-default.html
theme_registry:
  default: missing-registry.html
  ghost: missing-ghost.html
navigation:
  label: "Nav & <Label>"
  items:
    - label: "Home & <x>"
      target: "index.html?a=1&b=2"
      class: "c&d"
    - label: "NoTarget"
    - target: "no-label.html"
    - label: "Sub"
      target: "sub/page.html"
"""
    templates = {
        "a-first.html": "A:TITLE=[$title$] DESC=[$description$] AUTHOR=[$author$] DATE=[$date$] PALETTE=[$palette$] VERSION=[$version$] SUBTITLE=[$subtitle$] TAGS=[$tags$] ASSET=[$asset_meta$] CUSTOM=[$custom$] LIST=[$list$] OBJ=[$obj$] NULLV=[$nullv$] EMPTY=[$empty$] UNKNOWN=[$unknown$] RP=[$render_profile$] IF_TITLE=[$if(title)$Y$endif$] IF_MISSING=[$if(missing)$M$endif$] IF_EMPTY=[$if(empty)$E$endif$] IF_NULL=[$if(nullv)$N$endif$] NESTED=[$if(title)$A$if(empty)$B$endif$C$endif$] BODY=[$body$] ASSETS=[$assets_root$] NAV=<site-nav></site-nav>\n",
        "z-last.html": "Z:$title$:$body$:<site-nav></site-nav>",
        "soul.html": "SOUL tpl=[$template$] rp=[$render_profile$] title=[$title$] desc=[$description$] author=[$author$] date=[$date$] palette=[$palette$] sub=[$subtitle$] tags=[$tags$] am=[$asset_meta$] custom=[$custom$] body=[$body$]\n",
        "multi.html": "A:<site-nav></site-nav>B:<site-nav></site-nav>\nC:<site-nav></site-nav>\n",
        "body-only.html": "$body$",
    }
    pages = {
        "index.md": "---\ntitle: \"A & B <c> \\\"d\\\" 'e'\"\ndescription: \"Desc & <x>\"\nauthor: \"null\"\ndate: 2026-07-21\npalette: dark\nsubtitle: \"Sub & <x>\"\ntags: [one, \"two & <three>\", null, \"\", 4, true]\nasset_meta: {name: n, version: 1.2, author: a, project: p, license: l, tracked: true}\ncustom: \"C & <x>\"\nlist: [a, \"b c\", 1, true, null]\nobj: {k: v, n: 1, nested: {x: [1, 2]}}\nnullv: null\nempty: \"\"\n---\n# Home\n",
        "sub/page.md": "---\ntitle: Sub Page\ntemplate: z-last.html\n---\n# Sub Page\n",
        "missing.md": "---\ntitle: Missing Template\ntemplate: nope.html\n---\n# Missing\n",
        "sidecar.md": "---\ntitle: Source Title\ndescription: Source Desc\nauthor: Source Author\ndate: 2026-01-01\npalette: light\nsubtitle: Source Sub\ntags: [src]\nasset_meta: {name: src}\ncustom: source-custom\ntemplate: a-first.html\nrender_profile: html\n---\n# Sidecar\n",
        "profile.md": "---\ntitle: Profile\ntemplate: a-first.html\nrender_profile: bogus\n---\n# Profile\n",
        "multi.md": "---\ntitle: Multi\ntemplate: multi.html\n---\n# Multi\n",
        "body-nav.md": "---\ntitle: Body Nav\ntemplate: body-only.html\n---\n<site-nav></site-nav>\n",
    }
    sidecars = {
        "sidecar.soul.md": "---\ntitle: Soul Title\ndescription: \"\"\nauthor: null\ndate: 2026-02-02\npalette: \"null\"\nsubtitle: Soul Sub\ntags: [soul]\nasset_meta: {name: soul}\ncustom: soul-custom\ntemplate: soul.html\nrender_profile: xhtml\n---\n",
    }
    write_template_site(site, config, templates, pages, sidecars, version="v1.2.3\n")
    result = invoke(site, "render")
    assert "theme_registry entry 'ghost' -> 'missing-ghost.html' missing" in result.stderr
    assert "Default template 'missing-registry.html' missing" in result.stderr
    assert "Unsupported render_profile 'bogus'" in result.stderr
    index = (site / "output/index.html").read_text()
    assert index.startswith("A:TITLE=[A &amp; B &lt;c&gt; &quot;d&quot; &#39;e&#39;]")
    assert "DESC=[Desc &amp; &lt;x&gt;]" in index
    assert "AUTHOR=[]" in index
    assert "DATE=[2026-07-21]" in index
    assert "PALETTE=[dark]" in index
    assert "VERSION=[1.2.3]" in index
    assert "SUBTITLE=[Sub &amp; &lt;x&gt;]" in index
    assert "TAGS=[one, two &amp; &lt;three&gt;, 4, true]" in index
    assert "ASSET=[n — 1.2 — a — p — l]" in index
    assert "CUSTOM=[C &amp; &lt;x&gt;]" in index
    assert "LIST=[[&quot;a&quot;,&quot;b c&quot;,1,true,null]]" in index
    assert "OBJ=[{&quot;k&quot;:&quot;v&quot;,&quot;n&quot;:1,&quot;nested&quot;:{&quot;x&quot;:[1,2]}}]" in index
    assert "NULLV=[]" in index and "EMPTY=[]" in index
    assert "UNKNOWN=[$unknown$]" in index
    assert "RP=[$render_profile$]" in index
    assert "IF_TITLE=[Y]" in index
    assert "IF_MISSING=[$if(missing)$M$endif$]" in index
    assert "IF_EMPTY=[]" in index and "IF_NULL=[]" in index
    assert "NESTED=[A$if(empty)$BC$endif$]" in index
    assert "BODY=[<h1>Home</h1>\n]" in index
    assert "ASSETS=[./assets/]" in index
    assert '<nav aria-label="Nav & <Label>">' in index
    assert '<li><a href="./index.html?a=1&b=2" class="c&d">Home & <x></a></li>' in index
    assert '<li><a href="./sub/page.html">Sub</a></li>' in index
    assert "NoTarget" not in index and "no-label.html" not in index
    sub = (site / "output/sub/page.html").read_text()
    assert sub.startswith("Z:Sub Page:<h1>Sub Page</h1>\n:<nav aria-label=\"Nav & <Label>\">")
    assert 'href="../index.html?a=1&b=2"' in sub
    assert sub.endswith("</nav>\n")
    assert (site / "output/missing.html").read_text().startswith("A:TITLE=[Missing Template]")
    side = (site / "output/sidecar.html").read_text()
    assert side.startswith("SOUL tpl=[a-first.html] rp=[html] title=[Soul Title] desc=[Source Desc] author=[Source Author] date=[2026-02-02] palette=[light] sub=[Soul Sub] tags=[src] am=[src] custom=[source-custom] body=[<h1>Sidecar</h1>\n]")
    profile = (site / "output/profile.html").read_text()
    assert profile.startswith("A:TITLE=[Profile]") and "RP=[bogus]" in profile
    multi = (site / "output/multi.html").read_text()
    assert multi.startswith("A:<nav aria-label=\"Nav & <Label>\">")
    assert "</nav>B:<site-nav></site-nav>\nC:<nav aria-label=\"Nav & <Label>\">" in multi
    body_nav = (site / "output/body-nav.html").read_text()
    assert body_nav.startswith("<p><nav aria-label=\"Nav & <Label>\">")
    (site / "bones/meta/index.soul.md").write_text("---\ntemplate: ../escape.html\n---\n")
    before = snapshot(site)
    assert "unsafe" in invoke(site, "render", expected=1).stderr
    assert snapshot(site) == before
    print("template fixture passed")


def template_differential_fixture(root):
    def compare(label, config, templates, pages, sidecars=None, keep_templates=False, version="0.10.0\n"):
        oracle, native = root / f"{label}-oracle", root / f"{label}-native"
        for site in (oracle, native):
            export(site)
            if not keep_templates:
                shutil.rmtree(site / "bones/templates")
                (site / "bones/templates").mkdir()
            write_template_site(site, config, templates, pages, sidecars or {}, version)
        subprocess.run(["bash", "rotkeeper.sh", "render"], cwd=oracle, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        invoke(native, "render")
        expected = sorted(p.relative_to(oracle / "output") for p in (oracle / "output").rglob("*.html"))
        actual = sorted(p.relative_to(native / "output") for p in (native / "output").rglob("*.html"))
        assert actual == expected, (label, actual, expected)
        for rel in expected:
            assert (native / "output" / rel).read_bytes() == (oracle / "output" / rel).read_bytes(), (label, rel)
        print(f"template fixture {label}: {len(expected)}/{len(expected)} pages match the reference")

    base = """project: Probe
author: Probe
title: Probe
layout_style: crypt
input_format: markdown
render_profile: html
render_system_docs: true
markdown_extensions: [comments]
"""
    nav = """navigation:
  label: "Primary Navigation"
  items:
    - label: "Home"
      target: "index.html"
      class: "txp-nav-link"
    - label: "Docs"
      target: "docs/index.html"
      class: "txp-nav-link"
"""
    shipped = sorted(p.name for p in (REFERENCE / "bones/templates").glob("*.html"))
    shipped_pages = {}
    for name in shipped:
        shipped_pages[f"shipped-{name[:-5]}.md"] = (
            "---\ntitle: \"A & B <c> \\\"d\\\" 'e'\"\ndescription: \"Desc & <x>\"\n"
            "author: \"Author & <a>\"\ndate: 2026-07-21\npalette: dark\n"
            "subtitle: \"Sub & <s>\"\ntags: [one, \"two & <three>\"]\n"
            "asset_meta: {name: n, version: 1.2, author: a, project: p, license: l, tracked: true}\n"
            f"page_type: 404\ntemplate: {name}\n---\n# A & B <c> \"d\" 'e'\n\nBody with [link](index.md) and `code`.\n")
    shipped_pages["nested/shipped.md"] = (
        "---\ntitle: Nested\ntemplate: theme-textpattern.html\n---\n# Nested\n\nBody.\n")
    compare("shipped-wrappers", base + "default_template: theme-spooky-dark.html\n"
            "theme_registry:\n  default: theme-spooky-dark.html\n  spooky-dark: theme-spooky-dark.html\n"
            "  spooky-light: theme-spooky-light.html\n  dark: theme-dark.html\n  light: theme-light.html\n"
            "  fieldnotes: theme-fieldnotes.html\n  kawaii: theme-kawaii.html\n  overgrown: theme-overgrown.html\n"
            "  phosphor: theme-phosphor.html\n  brutal: theme-brutal.html\n  textpattern: theme-textpattern.html\n"
            "  necropolis: theme-necropolis.html\n  daisy: theme-daisy.html\n  daisy-vanilla: theme-daisy-vanilla.html\n"
            "  flash: theme-flash.html\n  pride: theme-pride.html\n  blog: rotkeeper-blog.html\n  doc: rotkeeper-doc.html\n"
            + nav, {}, shipped_pages, keep_templates=True)

    main_tpl = """TITLE=[$title$]
DESC=[$description$]
AUTHOR=[$author$]
DATE=[$date$]
PALETTE=[$palette$]
VERSION=[$version$]
SUBTITLE=[$subtitle$]
TAGS=[$tags$]
ASSET=[$asset_meta$]
CUSTOM=[$custom$]
LIST=[$list$]
OBJ=[$obj$]
NULLV=[$nullv$]
EMPTY=[$empty$]
UNKNOWN=[$unknown$]
IF_TITLE=[$if(title)$Y$endif$]
IF_EMPTY=[$if(empty)$E$endif$]
IF_NULL=[$if(nullv)$N$endif$]
IF_MISSING=[$if(missing)$M$endif$]
IF_MISSING_INNER=[$if(missing)$X$title$Y$endif$]
IF_NESTED=[$if(title)$A$if(empty)$B$endif$C$endif$]
IF_UNCLOSED=[$if(title)$X]
IF_TOKEN=[$if(zz)$X$endif$]
ENDIF=[$endif$]
DOLLAR=[$$][$title$][$title$][a$b$c|$ $]
BODY=[$body$]
ASSETS=[$assets_root$]
WARN=[$warnings$][$if(warnings)$W$endif$]
NAV=[$navigation$][$if(navigation)$N$endif$]
RP=[$render_profile$]
TPL=[$template$]
NAVSLOT=<site-nav></site-nav>
"""
    custom_pages = {
        "index.md": "---\ntitle: \"A & B <c> \\\"d\\\" 'e'\"\ndescription: \"Desc & <x>\"\nauthor: \"null\"\ndate: 2026-07-21\npalette: dark\nsubtitle: \"Sub & <x>\"\ntags: [one, \"two & <three>\", null, \"\", 4, true]\nasset_meta: {name: n, version: 1.2, author: a, project: p, license: l, tracked: true}\ncustom: \"C & <x>\"\nlist: [a, \"b c\", 1, true, null, \"<&>\"]\nobj: {k: v, n: 1, nested: {x: [1, 2]}}\nnullv: null\nempty: \"\"\nif(zz): I\nendif: E\n---\n# Home\n",
        "plain.md": "---\ntitle: Plain\n---\n# Plain\n",
        "nested/page.md": "---\ntitle: Nested\ntemplate: nav.html\n---\n# Nested\n",
        "body-nav.md": "---\ntitle: Body Nav\ntemplate: body-only.html\n---\n<site-nav></site-nav>\n",
        "missing.md": "---\ntitle: Missing Template\ntemplate: nope.html\n---\n# Missing\n",
        "profile.md": "---\ntitle: Profile\ntemplate: main.html\nrender_profile: bogus\n---\n# Profile\n",
        "profile-upper.md": "---\ntitle: Profile Upper\ntemplate: main.html\nrender_profile: HTML\n---\n# Profile Upper\n",
    }
    custom_templates = {
        "main.html": main_tpl,
        "nav.html": "A:<site-nav></site-nav>B:<site-nav></site-nav>\nC:<site-nav></site-nav>\n",
        "body-only.html": "$body$",
    }
    compare("custom-templates", base + "default_template: main.html\n" + nav,
            custom_templates, custom_pages)

    sidecar_pages = {
        "full.md": "---\ntitle: Source Title\ndescription: Source Desc\nauthor: Source Author\ndate: 2026-01-01\npalette: light\nsubtitle: Source Sub\ntags: [src]\nasset_meta: {name: src}\ncustom: source-custom\ntemplate: main.html\nrender_profile: html\n---\n# Full\n",
        "nulls.md": "---\ntitle: Kept\ndescription: Kept Desc\nauthor: Kept Author\ndate: 2026-01-01\npalette: light\nsubtitle: Kept Sub\n---\n# Nulls\n",
        "subs.md": "---\ntitle: Subs\nsubtitle: Source Sub\n---\n# Subs\n",
        "tmplmissing.md": "---\ntitle: Tmpl Missing\ntemplate: main.html\n---\n# Tmpl Missing\n",
    }
    sidecar_files = {
        "full.soul.md": "---\ntitle: Soul Title\ndescription: \"\"\nauthor: null\ndate: 2026-02-02\npalette: \"null\"\nsubtitle: Soul Sub\ntags: [soul]\nasset_meta: {name: soul}\ncustom: soul-custom\ntemplate: soul.html\nrender_profile: xhtml\n---\n",
        "nulls.soul.md": "---\ntitle: \"null\"\ndescription: \"\"\nauthor: null\ndate: null\npalette: \"null\"\nsubtitle: \"null\"\n---\n",
        "subs.soul.md": "---\nsubtitle: [a, \"b c\", \"x: y\", null, true, 1, 1.50]\n---\n",
        "tmplmissing.soul.md": "---\ntitle: Soul Title\ntemplate: nope.html\n---\n",
    }
    sidecar_templates = {
        "main.html": main_tpl,
        "soul.html": "SOUL tpl=[$template$] rp=[$render_profile$] title=[$title$] desc=[$description$] author=[$author$] date=[$date$] palette=[$palette$] sub=[$subtitle$] tags=[$tags$] am=[$asset_meta$] custom=[$custom$] body=[$body$]\n",
    }
    compare("sidecar-precedence", base + "default_template: main.html\n", sidecar_templates,
            sidecar_pages, sidecar_files)

    fallback_templates = {
        "a-first.html": "A:$title$:$body$",
        "m-mid.html": "M:$title$:$body$",
        "z-last.html": "Z:$title$:$body$",
    }
    fallback_page = {"index.md": "---\ntitle: Home\n---\n# Home\n"}
    fallback_configs = [
        ("default-mid", "default_template: m-mid.html\n", fallback_page),
        ("default-missing", "default_template: nope.html\n", fallback_page),
        ("registry-default-z", "default_template: m-mid.html\ntheme_registry:\n  default: z-last.html\n", fallback_page),
        ("registry-ghost", "default_template: m-mid.html\ntheme_registry:\n  default: m-mid.html\n  ghost: nope.html\n", fallback_page),
        ("registry-default-missing", "default_template: m-mid.html\ntheme_registry:\n  default: nope.html\n", fallback_page),
        ("registry-default-false", "default_template: m-mid.html\ntheme_registry:\n  default: false\n", fallback_page),
        ("registry-default-empty", "default_template: m-mid.html\ntheme_registry:\n  default: \"\"\n", fallback_page),
        ("registry-nonmap", "default_template: m-mid.html\ntheme_registry: foo\n", fallback_page),
        ("registry-list", "default_template: m-mid.html\ntheme_registry: [a, b]\n", fallback_page),
        ("no-default", "", fallback_page),
        ("page-missing-template", "default_template: m-mid.html\n",
         {"index.md": "---\ntitle: Home\ntemplate: nope.html\n---\n# Home\n"}),
        ("page-existing-template", "default_template: m-mid.html\n",
         {"index.md": "---\ntitle: Home\ntemplate: z-last.html\n---\n# Home\n"}),
    ]
    for label, extra, pages in fallback_configs:
        compare(f"theme-{label}", base + extra, fallback_templates, pages)

    nav_templates = {"main.html": "A:<site-nav></site-nav>B:<site-nav></site-nav>\nC:<site-nav></site-nav>\n"}
    nav_page = {"index.md": "---\ntitle: Home\n---\n# Home\n"}
    nav_configs = [
        ("special", "navigation:\n  label: \"L \\\"q\\\" 's' & <x>\"\n  items:\n    - label: \"A \\\"q\\\" 's' & <x>\"\n      target: \"t?a=1&b=2#f\"\n      class: \"c \\\"q\\\" & <x>\"\n", nav_templates, nav_page),
        ("default-label", "navigation:\n  items:\n    - label: A\n      target: a.html\n", nav_templates, nav_page),
        ("empty-label", "navigation:\n  label: \"\"\n  items:\n    - label: A\n      target: a.html\n", nav_templates, nav_page),
        ("map-items", "navigation:\n  label: L\n  items:\n    k1:\n      label: A\n      target: a.html\n    k2:\n      label: B\n      target: b.html\n", nav_templates, nav_page),
        ("all-invalid", "navigation:\n  label: L\n  items:\n    - label: \"\"\n      target: \"\"\n    - label: A\n", nav_templates, nav_page),
        ("no-trailing", "navigation:\n  label: L\n  items:\n    - label: A\n      target: a.html\n", {"main.html": "X:<site-nav></site-nav>"}, nav_page),
        ("no-placeholder", "navigation:\n  label: L\n  items:\n    - label: A\n      target: a.html\n", {"main.html": "X:$title$"}, nav_page),
        ("false-conditional", "navigation:\n  label: L\n  items:\n    - label: A\n      target: a.html\n", {"main.html": "$if(missing)$<site-nav></site-nav>$endif$|$title$|$body$"}, nav_page),
        ("body-placeholder", "navigation:\n  label: L\n  items:\n    - label: A\n      target: a.html\n", {"main.html": "$body$"},
         {"index.md": "---\ntitle: Home\n---\n<site-nav></site-nav>\n"}),
    ]
    for label, extra, templates, pages in nav_configs:
        compare(f"nav-{label}", base + "default_template: main.html\n" + extra, templates, pages)

    profile_templates = {"main.html": "T:[$title$] R:[$render_profile$] B:[$body$]"}
    compare("profile-pages", base + "default_template: main.html\n", profile_templates,
            {"index.md": "---\ntitle: Home\nrender_profile: HTML\n---\n# Home\n",
             "bogus.md": "---\ntitle: Bogus\nrender_profile: bogus\n---\n# Bogus\n",
             "list.md": "---\ntitle: List\nrender_profile: [a, b]\n---\n# List\n"})
    compare("profile-site-bogus", base.replace("render_profile: html", "render_profile: bogus") + "default_template: main.html\n",
            profile_templates, {"index.md": "---\ntitle: Home\n---\n# Home\n"})
    compare("profile-site-upper", base.replace("render_profile: html", "render_profile: HTML") + "default_template: main.html\n",
            profile_templates, {"index.md": "---\ntitle: Home\n---\n# Home\n"})
    version_templates = {"main.html": "V:[$version$] B:[$body$]"}
    version_page = {"index.md": "---\ntitle: Home\n---\n# Home\n"}
    compare("version-v", base + "default_template: main.html\n", version_templates, version_page, version="v1.2.3\n")
    compare("version-empty", base + "default_template: main.html\n", version_templates, version_page, version="  \n")
    compare("version-missing", base + "default_template: main.html\n", version_templates, version_page, version=None)


def markdown_fixture(root, compare_oliver):
    fixtures = PROJECT / "tests/fixtures/markdown"
    golden = sorted((fixtures / "golden").glob("*.md"))
    adversarial = sorted((fixtures / "adversarial").glob("*.md"))
    assert golden and adversarial

    def canaries(path):
        return sorted(set(re.findall(r"CANARY_[A-Z0-9_]+", path.read_text())))

    site = root / "markdown-golden"
    (site / "bones/config").mkdir(parents=True)
    (site / "bones/templates").mkdir()
    (site / "home/assets").mkdir(parents=True)
    (site / "bones/templates/body.html").write_text("$body$")
    (site / "bones/config/rotkeeper.yaml").write_text(
        "default_template: body.html\nmarkdown_extensions: [comments, highlights, callouts]\n")
    content = site / "home/content/fixtures"
    content.mkdir(parents=True)
    for path in golden:
        shutil.copy(path, content / path.name)
    result = invoke(site, "render")
    for path in golden:
        expected = path.with_suffix(".html").read_bytes()
        actual = (site / "output/fixtures" / path.with_suffix(".html").name).read_bytes()
        assert actual == expected, path.name
        if compare_oliver:
            oliver = subprocess.check_output(
                ["oliver", "render", "--from", "markdown", "--comments", "--highlights", "--callouts"],
                input=path.read_bytes(), cwd=site)
            assert oliver == expected, path.name
        for token in canaries(path):
            assert token.encode() not in actual, (path.name, token)
            assert token not in result.stdout and token not in result.stderr, (path.name, token)

    adv_site = root / "markdown-adversarial"
    (adv_site / "bones/config").mkdir(parents=True)
    (adv_site / "bones/templates").mkdir()
    (adv_site / "home/assets").mkdir(parents=True)
    (adv_site / "bones/templates/body.html").write_text("$body$")
    (adv_site / "bones/config/rotkeeper.yaml").write_text(
        "default_template: body.html\nmarkdown_extensions: [comments, highlights, callouts]\n")
    adv_content = adv_site / "home/content/adversarial"
    adv_content.mkdir(parents=True)
    for path in adversarial:
        shutil.copy(path, adv_content / path.name)
    failed = 0
    swallowed = 0
    for path in adversarial:
        rel = f"adversarial/{path.name}"
        result = subprocess.run([BINARY, "render", "--page", rel], cwd=adv_site,
                                env={"PATH": "/nonexistent"}, text=True, capture_output=True)
        assert result.returncode in (0, 1), (path.name, result.returncode, result.stderr)
        output = adv_site / "output/adversarial" / path.with_suffix(".html").name
        if result.returncode == 1:
            failed += 1
            assert result.stderr.strip(), path.name
            assert not output.exists(), path.name
        else:
            swallowed += 1
            assert output.exists(), path.name
            data = output.read_bytes()
            for token in canaries(path):
                assert token.encode() not in data, (path.name, token)
        for token in canaries(path):
            assert token not in result.stdout and token not in result.stderr, (path.name, token)
    assert failed > 0
    label = "Oliver" if compare_oliver else "committed Oliver outputs"
    print(f"markdown fixtures: {len(golden)}/{len(golden)} golden match {label}, "
          f"{len(adversarial)}/{len(adversarial)} adversarial without canary leakage "
          f"({failed} failed closed, {swallowed} swallowed by container)")



SNAPSHOTS = PROJECT / "tests/fixtures"


def assert_snapshot(name, site, text):
    expected = (SNAPSHOTS / name).read_text()
    if site is not None:
        expected = expected.replace("<ROOT>", str(site.resolve()))
    assert text == expected, f"snapshot {name} mismatch\n--- expected ---\n{expected}\n--- actual ---\n{text}"


def write_status_site(site, style="crypt", config=None, version="0.10.0\n", content=None,
                      assets=None, output=None, templates=None, export_ref=False,
                      mtime=1_700_000_000, output_mtime=None):
    if export_ref:
        export(site)
        for rel in ["home/content", "home/assets", "bones/templates", "bones/meta", "output",
                    "templates", "assets", "src", "config", "dist"]:
            path = site / rel
            if path.is_dir():
                shutil.rmtree(path)
            elif path.exists():
                path.unlink()
    else:
        site.mkdir(parents=True, exist_ok=True)
    if style == "crypt":
        dirs = ["bones/config", "bones/templates", "bones/meta", "home/content", "home/assets"]
        content_rel, assets_rel, templates_rel, output_rel = "home/content", "home/assets", "bones/templates", "output"
    elif style == "busy":
        dirs = ["bones/config", "templates", "bones/meta", "home/content", "assets"]
        content_rel, assets_rel, templates_rel, output_rel = "home/content", "assets", "templates", "output"
    else:
        dirs = ["bones/config", "config/templates", "bones/meta", "src/content", "src/assets"]
        content_rel, assets_rel, templates_rel, output_rel = "src/content", "src/assets", "config/templates", "dist"
    for rel in dirs:
        (site / rel).mkdir(parents=True, exist_ok=True)
    if config is None:
        config = (f"project: Probe\nauthor: Probe\ntitle: Probe\nlayout_style: {style}\n"
                  "input_format: markdown\nrender_profile: html\n"
                  "markdown_extensions: [comments, highlights, callouts]\ndefault_template: test.html\n")
    (site / "bones/config/rotkeeper.yaml").write_text(config)
    version_path = site / "bones/config/version"
    if version is None:
        if version_path.exists():
            version_path.unlink()
    else:
        version_path.write_text(version)
    if templates is None:
        templates = {"test.html": "<title>$title$</title>$body$ $assets_root$"}
    for rel, text in templates.items():
        path = site / templates_rel / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    if content is None:
        content = {
            "index.md": "---\ntitle: Home\n---\n# Home\n",
            "docs/doc.md": "---\ntitle: Doc\nstatus: stub\n---\n# Doc\n",
            "draft.md": "---\ntitle: Draft\nstatus: draft\n---\n# Draft\n",
            "docs/note.textile": "h1. Note\nstatus: stub\n",
            "recipe.cook": ">> recipe: Test\n",
        }
    for rel, text in content.items():
        path = site / content_rel / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    if assets is None:
        assets = {"a.txt": "alpha"}
    for rel, text in assets.items():
        path = site / assets_rel / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    if output is None:
        output = {"index.html": "<html></html>\n"}
    for rel, text in output.items():
        path = site / output_rel / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    for path in (site / content_rel).rglob("*"):
        if path.is_file():
            os.utime(path, (mtime, mtime))
    out_time = output_mtime if output_mtime is not None else mtime + 100
    for path in (site / output_rel).rglob("*"):
        if path.is_file():
            os.utime(path, (out_time, out_time))
    return site


def write_paths_config(site, mode):
    root = str(site.resolve())
    paths = {
        "ROOT_DIR": root, "BONES_DIR": root + "/bones", "SCRIPT_DIR": root + "/bones/scripts",
        "CONFIG_DIR": root + "/bones/config", "LOG_DIR": root + "/bones/logs",
        "TMP_DIR": root + "/bones/tmp", "ARCHIVE_DIR": root + "/bones/archive",
        "RELEASE_DIR": root + "/bones/archive/releases", "REPORT_DIR": root + "/bones/reports",
        "BOOK_REPORT_DIR": root + "/bones/book-reports", "META_DIR": root + "/bones/meta",
        "TEMPLATE_DIR": root + "/bones/templates", "ASSETS_DIR": root + "/home/assets",
        "CONTENT_DIR": root + "/home/content", "OUTPUT_DIR": root + "/output",
        "DOCS_DIR": root + "/home/content/docs", "HELP_DIR": root + "/home/content/help",
        "WEB_DIR": root + "/output",
    }
    if mode == "stale":
        paths["ROOT_DIR"] = "/other/root"
    elif mode == "extra":
        paths["PATH"] = "/bin"
    elif mode == "relative":
        paths["CONTENT_DIR"] = "home/content"
    elif mode == "escape":
        paths["CONTENT_DIR"] = "/tmp"
    elif mode == "missing":
        del paths["HELP_DIR"]
    elif mode == "multiline":
        paths["CONTENT_DIR"] = root + "/home/content\nX=1"
    elif mode == "nonstring":
        paths["CONTENT_DIR"] = 42
    elif mode == "empty":
        paths["CONTENT_DIR"] = ""
    elif mode == "layout":
        paths["CONTENT_DIR"] = root + "/src/content"
    cfg = (site / "bones/config/rotkeeper.yaml").read_text()
    body = "".join(f"  {k}: {json.dumps(v)}\n" for k, v in paths.items())
    (site / "bones/config/rotkeeper.yaml").write_text(cfg + "\npaths:\n" + body)


def status_fixture(root):
    site = write_status_site(root / "status-crypt")
    assert_snapshot("status/crypt-status.txt", site, invoke(site, "status").stdout)
    assert_snapshot("status/crypt-status.json", site, invoke(site, "status", "--json").stdout)
    assert_snapshot("status/crypt-status-short.txt", site, invoke(site, "status", "--short").stdout)
    assert invoke(site, "status", "--short", "--json").stdout == invoke(site, "status", "--json").stdout
    assert invoke(site, "status", "--verbose").stdout == invoke(site, "status").stdout
    assert invoke(site, "status", "--dry-run").stdout == invoke(site, "status").stdout
    assert invoke(site, "status", "--bogus").returncode == 0

    stale = write_status_site(root / "status-stale", output_mtime=1_699_999_900)
    assert_snapshot("status/stale-status-short.txt", stale, invoke(stale, "status", "--short").stdout)
    assert json.loads(invoke(stale, "status", "--json").stdout)["render_freshness"]["status"] == "stale"

    empty_out = write_status_site(root / "status-empty-output", output={})
    assert_snapshot("status/empty-output-status-short.txt", empty_out, invoke(empty_out, "status", "--short").stdout)
    assert json.loads(invoke(empty_out, "status", "--json").stdout)["render_freshness"]["status"] == "empty"

    empty_content = write_status_site(root / "status-empty-content", content={})
    assert_snapshot("status/empty-content-status.txt", empty_content, invoke(empty_content, "status").stdout)
    assert_snapshot("status/empty-content-status.json", empty_content, invoke(empty_content, "status", "--json").stdout)

    no_config_dir = write_status_site(root / "status-no-config-dir")
    shutil.rmtree(no_config_dir / "bones/config")
    no_cfg_report = json.loads(invoke(no_config_dir, "status", "--json").stdout)
    assert no_cfg_report["config_summary"]["status"] == "skipped"
    assert no_cfg_report["environment"]["canonical_version"] == "unknown"
    assert no_cfg_report["environment"]["version_source"] == "[not found]"
    invoke(no_config_dir, "preflight")

    missing_cfg = write_status_site(root / "status-missing-config")
    (missing_cfg / "bones/config/rotkeeper.yaml").unlink()
    assert_snapshot("status/missing-config-status.txt", missing_cfg, invoke(missing_cfg, "status").stdout)
    assert_snapshot("status/missing-config-status.json", missing_cfg, invoke(missing_cfg, "status", "--json").stdout)
    invoke(missing_cfg, "preflight")
    assert_snapshot("preflight/missing-config-pass.txt", missing_cfg, invoke(missing_cfg, "preflight").stdout)

    fallback = write_status_site(root / "status-fallback-config")
    (fallback / "config").mkdir()
    shutil.move(fallback / "bones/config/rotkeeper.yaml", fallback / "config/rotkeeper.yaml")
    assert_snapshot("status/fallback-config-status.json", fallback, invoke(fallback, "status", "--json").stdout)
    invoke(fallback, "preflight")
    assert "Missing config:" in invoke(fallback, "render", "--dry-run", expected=1).stderr

    scalar = write_status_site(root / "status-scalar-config", config="just text\n")
    assert json.loads(invoke(scalar, "status", "--json").stdout)["config_summary"]["project"] == "[not set]"
    invoke(scalar, "preflight")

    edge = write_status_site(root / "status-edge-config", config=(
        'project: ""\nauthor: false\nversion: 42\nlicense: [a, "b c"]\ninput_format: ""\n'
        'default_template: ""\ntheme_registry:\n  default: ""\n'))
    assert_snapshot("status/edge-config-status.json", edge, invoke(edge, "status", "--json").stdout)

    unsupported = write_status_site(root / "status-unsupported-config", config=(
        "project: Probe\nlayout_style: bogus\ninput_format: bogus\nrender_profile: bogus\n"
        "markdown_extensions: [bogus, obsidian, math, comments, 4, true]\ndefault_template: test.html\n"))
    result = invoke(unsupported, "status", "--json")
    assert "Unsupported input_format 'bogus'" in result.stderr
    assert "Unsupported render_profile 'bogus'" in result.stderr
    assert_snapshot("status/unsupported-config-status.json", unsupported, result.stdout)
    fail = invoke(unsupported, "preflight", expected=1)
    assert "Native preflight: FAIL." in fail.stdout
    assert "unknown markdown_extensions name(s): bogus obsidian (preset rejected: list individual extension names)" in fail.stdout
    assert "unsupported markdown_extensions name(s): math" in fail.stdout
    assert_snapshot("preflight/fail-extensions.txt", unsupported, fail.stdout)
    dry = invoke(unsupported, "preflight", "--dry-run")
    assert "Native preflight: DRY-RUN" in dry.stdout

    for label, extra in [("scalar", "markdown_extensions: comments\n"),
                         ("nonstring", "markdown_extensions: [comments, 4, true]\n")]:
        s = write_status_site(root / f"status-ext-{label}", config=(
            "project: Probe\nlayout_style: crypt\ninput_format: markdown\nrender_profile: html\n"
            "default_template: test.html\n" + extra))
        invoke(s, "preflight")
        invoke(s, "status", "--json")

    fmt = write_status_site(root / "status-format-textile", config=(
        "project: Probe\nlayout_style: crypt\ninput_format: textile\nrender_profile: html\n"
        "markdown_extensions: [comments]\ndefault_template: test.html\n"))
    assert_snapshot("preflight/pass-textile.txt", fmt, invoke(fmt, "preflight").stdout)
    cook = write_status_site(root / "status-format-cooklang", config=(
        "project: Probe\nlayout_style: crypt\ninput_format: cooklang\nrender_profile: html\n"
        "markdown_extensions: [comments]\ndefault_template: test.html\n"))
    assert_snapshot("preflight/fail-format.txt", cook, invoke(cook, "preflight", expected=1).stdout)
    prof = write_status_site(root / "status-profile-xhtml", config=(
        "project: Probe\nlayout_style: crypt\ninput_format: markdown\nrender_profile: xhtml\n"
        "markdown_extensions: [comments]\ndefault_template: test.html\n"))
    assert_snapshot("preflight/pass-xhtml.txt", prof, invoke(prof, "preflight").stdout)
    upper = write_status_site(root / "status-upper-md", config=(
        "project: Probe\nlayout_style: crypt\ninput_format: MARKDOWN\nrender_profile: HTML\n"
        "markdown_extensions: [comments]\ndefault_template: test.html\n"))
    invoke(upper, "preflight")

    for label, version, env, expected in [
        ("missing", None, None, "unknown"),
        ("empty", "  \n", None, "unknown"),
        ("v", "v2.3.4\n", None, "2.3.4"),
        ("env", "0.10.0\n", {"ROTKEEPER_VERSION": "9.9.9"}, "9.9.9"),
    ]:
        s = write_status_site(root / f"status-version-{label}", version=version)
        report = json.loads(invoke(s, "status", "--json", env=env).stdout)
        assert report["environment"]["canonical_version"] == expected
        if label == "missing":
            assert report["environment"]["version_source"] == "[not found]"
            assert_snapshot("status/version-missing-status-short.txt", s, invoke(s, "status", "--short", env=env).stdout)
        if label == "env":
            assert report["environment"]["version_source"] == "ROTKEEPER_VERSION environment override"
            assert_snapshot("status/version-env-status-short.txt", s, invoke(s, "status", "--short", env=env).stdout)
        assert f"v{expected}" in invoke(s, "status", "--version", env=env).stdout
        assert f"v{expected}" in invoke(s, "--version", env=env).stdout

    malformed = write_status_site(root / "status-malformed", config="project: [unclosed\n")
    for args in [("status", "--short"), ("status", "--json"), ("preflight", "--dry-run"), ("preflight",)]:
        result = invoke(malformed, *args, expected=1)
        assert "YAML configuration is malformed at" in result.stderr and result.stdout == ""

    for missing in ["home/content", "home/assets", "bones/templates"]:
        s = write_status_site(root / f"status-missing-{missing.replace('/', '-')}")
        shutil.rmtree(s / missing)
        result = invoke(s, "status", "--short", expected=1)
        assert "Runtime readiness failure" in result.stderr
        invoke(s, "preflight", expected=1)
    for optional in ["home/content/docs", "home/content/help", "bones/meta", "output"]:
        s = write_status_site(root / f"status-optional-{optional.replace('/', '-')}")
        path = s / optional
        if not path.exists():
            path.mkdir(parents=True)
        shutil.rmtree(path)
        invoke(s, "status", "--short")
        invoke(s, "preflight")

    for mode, expected in [("valid", 0), ("stale", 1), ("extra", 1), ("relative", 1), ("escape", 1),
                           ("missing", 1), ("multiline", 1), ("nonstring", 1), ("empty", 1), ("layout", 1)]:
        s = write_status_site(root / f"status-paths-{mode}")
        write_paths_config(s, mode)
        result = invoke(s, "status", "--short", expected=expected)
        if mode == "stale":
            assert "relocation" in result.stderr
        elif mode == "extra":
            assert "Unexpected key or non-path value" in result.stderr
        elif mode == "relative":
            assert "not an absolute path" in result.stderr
        elif mode == "escape":
            assert "escapes Root Dir" in result.stderr
        elif mode in ("missing", "multiline", "nonstring", "empty"):
            assert "Required env var not set" in result.stderr
        elif mode == "layout":
            assert "layout mismatch" in result.stderr

    for style in ["busy", "sterile"]:
        s = write_status_site(root / f"status-{style}", style=style)
        assert_snapshot(f"status/{style}-status-short.txt", s, invoke(s, "status", "--short").stdout)
        invoke(s, "preflight")

    for label, text in [("null", "paths: null\n"), ("list", "paths: [a, b]\n"), ("scalar", "paths: foo\n")]:
        s = write_status_site(root / f"status-paths-{label}", config="project: Probe\n" + text)
        assert "Corrupted path cache" in invoke(s, "status", "--short", expected=1).stderr
        invoke(s, "preflight", expected=1)
    dup = write_status_site(root / "status-duplicate-keys", config="project: A\nproject: B\n")
    result = invoke(dup, "status", "--short", expected=1)
    assert "YAML configuration is malformed at" in result.stderr and "duplicate mapping key" in result.stderr
    invoke(dup, "preflight", expected=1)
    for label, config in [("list", "- a\n- b\n"), ("empty", "")]:
        s = write_status_site(root / f"status-root-{label}", config=config)
        summary = json.loads(invoke(s, "status", "--json").stdout)["config_summary"]
        assert summary == {"status": "ok", "project": "[not set]", "author": "[not set]",
                           "version": "[not set]", "default_template": "[not set]",
                           "input_format": "[not set]", "license": "[not set]"}, (label, summary)
        invoke(s, "preflight")

    git_site = write_status_site(root / "status-git")
    subprocess.run(["git", "init", "-q"], cwd=git_site, check=True)
    subprocess.run(["git", "add", "-A"], cwd=git_site, check=True)
    subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-qm", "x"],
                   cwd=git_site, check=True)
    git_report = json.loads(invoke(git_site, "status", "--json").stdout)
    assert git_report["environment"]["branch"] is None
    assert git_report["environment"]["commit"] is None
    assert git_report["environment"]["git_probe"]["status"] == "unsupported"
    assert invoke(git_site, "status", "--short").stdout.rstrip().endswith("| [git unsupported]")

    shell_site = write_status_site(root / "status-shell-probes")
    (shell_site / "bones/book-reports").mkdir()
    (shell_site / "bones/book-reports/report.md").write_text("# Report\n")
    (shell_site / "bones/archive/releases").mkdir(parents=True)
    (shell_site / "bones/archive/releases/site.zip").write_bytes(b"PK")
    (shell_site / "bones/archive/tomb.tar.gz").write_bytes(b"tomb")
    (shell_site / "bones/scripts").mkdir()
    (shell_site / "bones/scripts/rc-status.sh").write_text("#!/bin/sh\n")
    shell_report = json.loads(invoke(shell_site, "status", "--json").stdout)
    for section in ["script_health", "rag_exports", "releases", "recent_tombs"]:
        assert shell_report[section]["status"] == "unsupported", (section, shell_report[section])
    shell_human = invoke(shell_site, "status").stdout
    for heading in ["=== Script Health ===", "=== RAG Exports (book-reports) ===", "=== Releases ===", "=== Recent Tombs ==="]:
        assert heading in shell_human
    assert shell_human.count("[UNSUPPORTED]") == 4

    help_site = write_status_site(root / "status-help")
    assert_snapshot("help/top.txt", help_site, invoke(help_site, "--help").stdout)
    assert_snapshot("help/status.txt", help_site, invoke(help_site, "status", "--help").stdout)
    assert_snapshot("help/preflight.txt", help_site, invoke(help_site, "preflight", "--help").stdout)
    assert_snapshot("help/render.txt", help_site, invoke(help_site, "render", "--help").stdout)
    assert_snapshot("help/assets.txt", help_site, invoke(help_site, "assets", "--help").stdout)
    assert_snapshot("help/pack.txt", help_site, invoke(help_site, "pack", "--help").stdout)
    assert_snapshot("help/release.txt", help_site, invoke(help_site, "release", "--help").stdout)
    assert_snapshot("help/bump.txt", help_site, invoke(help_site, "bump", "--help").stdout)
    assert_snapshot("help/links.txt", help_site, invoke(help_site, "links", "--help").stdout)
    assert_snapshot("help/a11y.txt", help_site, invoke(help_site, "a11y", "--help").stdout)
    assert_snapshot("help/book.txt", help_site, invoke(help_site, "book", "--help").stdout)
    assert_snapshot("help/dip.txt", help_site, invoke(help_site, "dip", "--help").stdout)
    assert_snapshot("help/autopsy.txt", help_site, invoke(help_site, "autopsy", "--help").stdout)
    assert_snapshot("help/showcase.txt", help_site, invoke(help_site, "showcase", "--help").stdout)
    assert_snapshot("help/test.txt", help_site, invoke(help_site, "test", "--help").stdout)
    assert invoke(help_site, "smoke", "--help").stdout == invoke(help_site, "test", "--help").stdout
    assert invoke(help_site, "help").stdout == invoke(help_site, "--help").stdout
    assert invoke(help_site, "status", "--version").stdout == "rotkeeper-blood status v0.10.0\n"
    assert invoke(help_site, "pack", "--version").stdout == "rotkeeper-blood pack v0.10.0\n"
    assert invoke(help_site, "release", "--version").stdout == "rotkeeper-blood release v0.10.0\n"
    assert invoke(help_site, "bump", "--version").stdout == "rotkeeper-blood bump v0.10.0\n"
    assert invoke(help_site, "links", "--version").stdout == "rotkeeper-blood links v0.10.0\n"
    assert invoke(help_site, "a11y", "--version").stdout == "rotkeeper-blood a11y v0.10.0\n"
    assert invoke(help_site, "book", "--version").stdout == "rotkeeper-blood book v0.10.0\n"
    assert invoke(help_site, "dip", "--version").stdout == "rotkeeper-blood dip v0.10.0\n"
    assert invoke(help_site, "autopsy", "--version").stdout == "rotkeeper-blood autopsy v0.10.0\n"
    assert invoke(help_site, "showcase", "--version").stdout == "rotkeeper-blood showcase v0.10.0\n"
    assert invoke(help_site, "test", "--version").stdout == "rotkeeper-blood test v0.10.0\n"
    assert invoke(help_site, "smoke", "--version").stdout == "rotkeeper-blood smoke v0.10.0\n"
    assert invoke(help_site, "links", "-v").stdout == "rotkeeper-blood links v0.10.0\n"
    assert invoke(help_site, "a11y", "-v").stdout == "rotkeeper-blood a11y v0.10.0\n"
    assert invoke(help_site, "links", "-h").stdout == invoke(help_site, "links", "--help").stdout
    assert invoke(help_site, "a11y", "-h").stdout == invoke(help_site, "a11y", "--help").stdout
    assert invoke(help_site, "--version").stdout == "rotkeeper-blood v0.10.0\n"
    assert invoke(malformed, "status", "--help").returncode == 0
    assert invoke(malformed, "status", "--version").returncode == 0
    outside = root / "outside-site"
    outside.mkdir()
    assert invoke(outside, "--version").stdout == "rotkeeper-blood v0.1.0-dev\n"
    assert invoke(outside, "status", "--help").returncode == 0
    assert invoke(outside, "status", expected=1).returncode == 1

    assert_snapshot("preflight/pass.txt", site, invoke(site, "preflight").stdout)
    assert_snapshot("preflight/dry-run.txt", site, invoke(site, "preflight", "--dry-run").stdout)
    assert_snapshot("preflight/verbose.txt", site, invoke(site, "preflight", "--verbose").stdout)
    assert invoke(site, "preflight", "--verbose", "--quiet").stdout == invoke(site, "preflight").stdout
    assert invoke(site, "preflight", "--bogus").returncode == 0

    for command, expected_stdout in [
        ("cleanup", "ERROR: The 'cleanup' command has been permanently removed. Rotkeeper no longer owns aggressive deletion workflows.\n"),
        ("ingest", "ERROR: The 'ingest' command has been permanently removed. Rotkeeper no longer owns message ingestion workflows.\n"),
        ("sync-inbox", "ERROR: The 'sync-inbox' command has been permanently removed. Rotkeeper no longer owns message ingestion workflows.\n"),
        ("reseed", "ERROR: The 'reseed' command has been permanently removed. Rotkeeper initialization is now non-destructive and layout-driven.\n"),
    ]:
        result = invoke(site, command, expected=1)
        assert result.stdout == expected_stdout and result.stderr == ""
    unknown = invoke(site, "bogus", expected=1)
    assert "Unknown command: bogus" in unknown.stderr and unknown.stdout == ""
    assert "not implemented" in invoke(site, "init", expected=1).stderr
    assert "Pandoc renderer has been removed" in invoke(site, "render", "--renderer", "pandoc", "--dry-run", expected=1).stderr
    md_only = write_status_site(root / "status-md-only", content={"index.md": "---\ntitle: Home\n---\n# Home\n"})
    invoke(md_only, "render", "--renderer", "oliver", "--dry-run")
    invoke(md_only, "render", "--renderer", "OLIVER", "--dry-run")
    invoke(md_only, "render", "--renderer=oliver", "--dry-run")
    invoke(md_only, "render", "--bogus", "--dry-run")
    assert "--renderer requires an argument." in invoke(md_only, "render", "--renderer", expected=1).stderr
    assert "Invalid renderer 'bogus'" in invoke(md_only, "render", "--renderer", "bogus", "--dry-run", expected=1).stderr
    print("status and preflight fixture passed")


def cooklang_fixture(root):
    for style in ["crypt", "busy", "sterile"]:
        site = write_status_site(root / f"cooklang-{style}", style=style)
        out_rel = "dist" if style == "sterile" else "output"
        before = snapshot(site)
        result = invoke(site, "render", expected=1)
        assert "recipe.cook: unsupported input (cooklang is not supported by the native renderer)" in result.stderr
        assert snapshot(site) == before
        dry = invoke(site, "render", "--dry-run", expected=1)
        assert "recipe.cook: unsupported input (cooklang is not supported by the native renderer)" in dry.stderr
        assert snapshot(site) == before
        page = invoke(site, "render", "--page", "recipe.cook", expected=1)
        assert "recipe.cook: unsupported input (cooklang is not supported by the native renderer)" in page.stderr
        assert snapshot(site) == before
        preview = invoke(site, "render", "--page", "index.md")
        assert "Reanimated 1 tombs" in preview.stdout
        assert (site / out_rel / "index.html").exists()
        assert not list((site / out_rel).rglob("recipe.html"))

    site = root / "cooklang-site"
    for rel in ["bones/config", "bones/templates", "home/content/recipes", "home/assets"]:
        (site / rel).mkdir(parents=True)
    (site / "bones/config/rotkeeper.yaml").write_text(
        "project: Probe\nlayout_style: crypt\ninput_format: markdown\nrender_profile: html\n"
        "markdown_extensions: [comments]\ndefault_template: test.html\n")
    (site / "bones/templates/test.html").write_text("<title>$title$</title>$body$ $assets_root$")
    (site / "home/content/index.md").write_text("---\ntitle: Home\n---\n# Home\n")
    (site / "home/content/recipes/index.md").write_text(
        "---\ntitle: Recipes\n---\n# Recipes\n\n- [Stew](stew.html)\n- [Pie](pie.html)\n")
    (site / "home/content/recipes/stew.cook").write_text(
        "---\ntitle: Stew\ntemplate: test.html\n---\nAdd @beef stock#2 cups.\n")
    (site / "home/content/recipes/pie.cook").write_text(
        "---\ntitle: Pie\ntemplate: test.html\n---\n= Filling\n\nMash @potatoes#6.\n\n> A note.\n")
    (site / "home/assets/a.txt").write_text("alpha")
    before = snapshot(site)
    full = invoke(site, "render", expected=1)
    assert "recipes/pie.cook: unsupported input (cooklang is not supported by the native renderer)" in full.stderr
    assert snapshot(site) == before and not (site / "output").exists()
    dry = invoke(site, "render", "--dry-run", expected=1)
    assert "recipes/pie.cook: unsupported input (cooklang is not supported by the native renderer)" in dry.stderr
    assert snapshot(site) == before
    for args in [("--page", "recipes/stew.cook"), ("--page", "recipes/pie.cook"),
                 ("--page", "index.md", "--page", "recipes/stew.cook")]:
        result = invoke(site, "render", *args, expected=1)
        assert "unsupported input (cooklang is not supported by the native renderer)" in result.stderr
        assert snapshot(site) == before
    missing = invoke(site, "render", "--page", "recipes/missing.cook", expected=1)
    assert "expected an existing Markdown or Textile path" in missing.stderr
    assert snapshot(site) == before
    invoke(site, "render", "--page", "index.md")
    assert (site / "output/index.html").exists()
    assert (site / "output/assets/a.txt").read_text() == "alpha"
    assert (site / "output/.rotkeeper-generated").exists()
    assert not (site / "output/recipes/stew.html").exists() and not (site / "output/recipes/pie.html").exists()
    assert (site / "bones/manifest.txt").read_text() == "output/index.html\n"
    preview = snapshot(site)
    full = invoke(site, "render", expected=1)
    assert "recipes/pie.cook: unsupported input (cooklang is not supported by the native renderer)" in full.stderr
    assert snapshot(site) == preview
    invoke(site, "render", "--page", "recipes/index.md")
    assert (site / "output/recipes/index.html").exists()
    assert not (site / "output/recipes/stew.html").exists() and not (site / "output/recipes/pie.html").exists()
    assert (site / "bones/manifest.txt").read_text() == "output/index.html\noutput/recipes/index.html\n"

    only = root / "cooklang-only"
    for rel in ["bones/config", "bones/templates", "home/content/recipes", "home/assets"]:
        (only / rel).mkdir(parents=True)
    (only / "bones/config/rotkeeper.yaml").write_text(
        "project: Probe\nlayout_style: crypt\ninput_format: markdown\nrender_profile: html\n"
        "markdown_extensions: [comments]\ndefault_template: test.html\n")
    (only / "bones/templates/test.html").write_text("<title>$title$</title>$body$ $assets_root$")
    (only / "home/content/recipes/stew.cook").write_text("---\ntitle: Stew\n---\nAdd @beef stock#2 cups.\n")
    before = snapshot(only)
    result = invoke(only, "render", expected=1)
    assert "recipes/stew.cook: unsupported input (cooklang is not supported by the native renderer)" in result.stderr
    assert snapshot(only) == before and not (only / "output").exists()

    (site / "bones/config/rotkeeper.yaml").write_text(
        "project: Probe\nlayout_style: crypt\ninput_format: cooklang\nrender_profile: html\n"
        "markdown_extensions: [comments]\ndefault_template: test.html\n")
    before = snapshot(site)
    preflight = invoke(site, "preflight", expected=1)
    assert "input_format 'cooklang' is not supported by the native renderer (only markdown and textile)" in preflight.stdout
    assert "Native preflight: FAIL." in preflight.stdout
    render = invoke(site, "render", expected=1)
    assert "input_format 'cooklang' is not supported by the native renderer (only markdown and textile)" in render.stderr
    page = invoke(site, "render", "--page", "index.md", expected=1)
    assert "input_format 'cooklang' is not supported by the native renderer (only markdown and textile)" in page.stderr
    assert snapshot(site) == before
    assert "2 md/2 cook" in invoke(site, "status", "--short").stdout
    report = json.loads(invoke(site, "status", "--json").stdout)
    assert report["content_pulse"]["total_cook"] == 2
    assert report["config_summary"]["input_format"] == "cooklang"
    print("cooklang exclusion fixture passed")


def ref_run(site, *args, env=None):
    run_env = {"PATH": os.environ["PATH"]}
    if env:
        run_env.update(env)
    return subprocess.run(["bash", "rotkeeper.sh", *args], cwd=site, env=run_env,
                          text=True, capture_output=True)


def normalize_root(text, site):
    return text.replace(str(site.resolve()), "<ROOT>").replace(str(site), "<ROOT>")


def in_scope_json(report):
    env = report.get("environment", {})
    return {
        "environment": {k: env.get(k) for k in ["canonical_version", "version_source", "cwd", "branch", "commit"]},
        "content_pulse": report.get("content_pulse"),
        "render_freshness": report.get("render_freshness"),
        "config_summary": report.get("config_summary"),
    }


def human_sections(text):
    sections = {}
    current = None
    for line in text.splitlines():
        if line.startswith("=== ") and line.endswith(" ==="):
            current = line[4:-4]
            sections[current] = []
        elif current is not None:
            sections[current].append(line)
    return sections


def compare_status(label, oracle, native, env=None, human=True):
    ro = ref_run(oracle, "status", "--json", env=env)
    rn = invoke(native, "status", "--json", env=env, expected=ro.returncode)
    if ro.returncode == 0:
        jo = json.loads(normalize_root(ro.stdout, oracle))
        jn = json.loads(normalize_root(rn.stdout, native))
        assert in_scope_json(jo) == in_scope_json(jn), (label, in_scope_json(jo), in_scope_json(jn))
        for section in ["script_health", "rag_exports", "releases", "recent_tombs"]:
            assert jn[section]["status"] == "unsupported", (label, section, jn[section])
        assert jn["environment"]["git_probe"]["status"] == "unsupported"
    else:
        assert "YAML configuration is malformed at" in rn.stderr or "Runtime readiness failure" in rn.stderr \
            or "relocation" in rn.stderr or "Corrupted path cache" in rn.stderr \
            or "Structural coherence violation" in rn.stderr or "Required env var not set" in rn.stderr \
            or "layout mismatch" in rn.stderr, (label, rn.stderr)
    ro = ref_run(oracle, "status", "--short", env=env)
    rn = invoke(native, "status", "--short", env=env, expected=ro.returncode)
    if ro.returncode == 0:
        po = normalize_root(ro.stdout, oracle).strip().split(" | ")
        pn = normalize_root(rn.stdout, native).strip().split(" | ")
        assert po[:3] == pn[:3], (label, po, pn)
        assert pn[3] == "[git unsupported]", (label, pn)
    if human and ro.returncode == 0:
        ro = ref_run(oracle, "status", env=env)
        rn = invoke(native, "status", env=env)
        so = human_sections(normalize_root(ro.stdout, oracle))
        sn = human_sections(normalize_root(rn.stdout, native))
        for section in ["Environment", "Content Pulse", "Render Freshness", "Config Summary"]:
            a = so[section]
            b = sn[section]
            if section == "Environment":
                a = [line for line in a if not line.startswith(("Branch", "Commit"))]
                b = [line for line in b if not line.startswith(("Branch", "Commit"))]
            assert a == b, (label, section, a, b)
        for section in ["Script Health", "RAG Exports (book-reports)", "Releases", "Recent Tombs"]:
            assert any(line.startswith("[UNSUPPORTED]") for line in sn[section]), (label, section, sn[section])
    if ro.returncode == 0 and env is None:
        assert normalize_root(ro.stderr, oracle) == normalize_root(rn.stderr, native), (label, ro.stderr, rn.stderr)


def compare_preflight(label, oracle, native, args=(), env=None):
    ro = ref_run(oracle, "preflight", *args, env=env)
    rn = invoke(native, "preflight", *args, env=env, expected=ro.returncode)
    if ro.returncode == 0:
        assert "Oliver preflight: PASS" in ro.stdout or "Oliver preflight: DRY-RUN" in ro.stdout, (label, ro.stdout)
        assert "Native preflight: PASS" in rn.stdout or "Native preflight: DRY-RUN" in rn.stdout, (label, rn.stdout)
    else:
        assert "Oliver preflight: FAIL." in ro.stdout, (label, ro.stdout)
        assert "Native preflight: FAIL." in rn.stdout, (label, rn.stdout)
    if env is None:
        assert normalize_root(ro.stderr, oracle) == normalize_root(rn.stderr, native), (label, ro.stderr, rn.stderr)
    return ro, rn


def status_differential_fixture(root):
    base_oracle = root / "status-diff-base-oracle"
    base_native = root / "status-diff-base-native"
    write_status_site(base_oracle, export_ref=True)
    write_status_site(base_native, export_ref=True)
    compare_status("base", base_oracle, base_native)

    def pair(label, setup, style="crypt"):
        oracle = root / f"status-diff-{label}-oracle"
        native = root / f"status-diff-{label}-native"
        for site in (oracle, native):
            write_status_site(site, style=style, export_ref=True)
            setup(site)
        return oracle, native

    oracle, native = pair("stale", lambda s: os.utime(s / "output/index.html", (1_699_999_900,) * 2))
    compare_status("stale", oracle, native)
    oracle, native = pair("empty-output", lambda s: shutil.rmtree(s / "output"))
    compare_status("empty-output", oracle, native)
    oracle, native = pair("empty-content", lambda s: [p.unlink() for p in (s / "home/content").rglob("*") if p.is_file()])
    compare_status("empty-content", oracle, native)
    oracle, native = pair("missing-config", lambda s: (s / "bones/config/rotkeeper.yaml").unlink())
    compare_status("missing-config", oracle, native)
    def fallback(s):
        (s / "config").mkdir()
        shutil.move(s / "bones/config/rotkeeper.yaml", s / "config/rotkeeper.yaml")
    oracle, native = pair("fallback-config", fallback)
    compare_status("fallback-config", oracle, native)
    oracle, native = pair("scalar-config", lambda s: (s / "bones/config/rotkeeper.yaml").write_text("just text\n"))
    compare_status("scalar-config", oracle, native)
    edge_config = ('project: ""\nauthor: false\nversion: 42\nlicense: [a, "b c"]\ninput_format: ""\n'
                   'default_template: ""\ntheme_registry:\n  default: ""\n')
    oracle, native = pair("edge-config", lambda s: (s / "bones/config/rotkeeper.yaml").write_text(edge_config))
    compare_status("edge-config", oracle, native)
    unsupported_config = ("project: Probe\nlayout_style: bogus\ninput_format: bogus\nrender_profile: bogus\n"
                          "markdown_extensions: [bogus, obsidian, math, comments, 4, true]\ndefault_template: test.html\n")
    oracle, native = pair("unsupported-config", lambda s: (s / "bones/config/rotkeeper.yaml").write_text(unsupported_config))
    compare_status("unsupported-config", oracle, native)
    oracle, native = pair("version-missing", lambda s: (s / "bones/config/version").unlink())
    compare_status("version-missing", oracle, native)
    oracle, native = pair("version-empty", lambda s: (s / "bones/config/version").write_text("  \n"))
    compare_status("version-empty", oracle, native)
    oracle, native = pair("version-v", lambda s: (s / "bones/config/version").write_text("v2.3.4\n"))
    compare_status("version-v", oracle, native)
    oracle, native = pair("version-env", lambda s: None)
    compare_status("version-env", oracle, native, env={"ROTKEEPER_VERSION": "9.9.9"})
    oracle, native = pair("malformed", lambda s: (s / "bones/config/rotkeeper.yaml").write_text("project: [unclosed\n"))
    compare_status("malformed", oracle, native, human=False)
    for missing in ["home/content", "home/assets", "bones/templates"]:
        oracle, native = pair(f"missing-{missing.replace('/', '-')}", lambda s, m=missing: shutil.rmtree(s / m))
        compare_status(f"missing-{missing}", oracle, native, human=False)
    for mode in ["valid", "stale", "extra", "relative", "escape", "missing", "layout"]:
        oracle, native = pair(f"paths-{mode}", lambda s, m=mode: write_paths_config(s, m))
        compare_status(f"paths-{mode}", oracle, native, human=False)
    oracle, native = pair("duplicate-keys", lambda s: (s / "bones/config/rotkeeper.yaml").write_text("project: A\nproject: B\n"))
    ro = ref_run(oracle, "status", "--short")
    rn = invoke(native, "status", "--short", expected=1)
    assert ro.returncode == 0 and "duplicate mapping key" in rn.stderr
    oracle, native = pair("shell-probes", lambda s: (
        (s / "bones/book-reports").mkdir(exist_ok=True),
        (s / "bones/book-reports/report.md").write_text("# Report\n"),
        (s / "bones/archive/releases").mkdir(parents=True, exist_ok=True),
        (s / "bones/archive/releases/site.zip").write_bytes(b"PK"),
        (s / "bones/archive/tomb.tar.gz").write_bytes(b"tomb"),
    ))
    ro = json.loads(ref_run(oracle, "status", "--json").stdout)
    rn = json.loads(invoke(native, "status", "--json").stdout)
    assert ro["script_health"]["total"] >= 1 and ro["rag_exports"]["status"] == "ok"
    assert ro["releases"]["status"] == "ok" and ro["recent_tombs"]["status"] == "ok"
    for section in ["script_health", "rag_exports", "releases", "recent_tombs"]:
        assert rn[section]["status"] == "unsupported"
    for style in ["busy", "sterile"]:
        oracle, native = pair(f"layout-{style}", lambda s: None, style=style)
        compare_status(f"layout-{style}", oracle, native)

    # preflight differential
    oracle, native = pair("preflight-base", lambda s: None)
    compare_preflight("base", oracle, native)
    compare_preflight("base dry", oracle, native, ["--dry-run"])
    compare_preflight("base verbose", oracle, native, ["--verbose"])
    oracle, native = pair("preflight-missing-config", lambda s: (s / "bones/config/rotkeeper.yaml").unlink())
    compare_preflight("missing config", oracle, native)
    oracle, native = pair("preflight-malformed", lambda s: (s / "bones/config/rotkeeper.yaml").write_text("project: [unclosed\n"))
    ro = ref_run(oracle, "preflight")
    rn = invoke(native, "preflight", expected=1)
    assert "YAML configuration is malformed at" in ro.stderr and "YAML configuration is malformed at" in rn.stderr
    oracle, native = pair("preflight-missing-content", lambda s: shutil.rmtree(s / "home/content"))
    ro = ref_run(oracle, "preflight")
    rn = invoke(native, "preflight", expected=1)
    assert "Runtime readiness failure" in ro.stderr and "Runtime readiness failure" in rn.stderr
    oracle, native = pair("preflight-ext-unknown", lambda s: (s / "bones/config/rotkeeper.yaml").write_text(
        "project: Probe\nlayout_style: crypt\ninput_format: markdown\nrender_profile: html\n"
        "markdown_extensions: [comments, bogus, obsidian]\ndefault_template: test.html\n"))
    ro = ref_run(oracle, "preflight")
    rn = invoke(native, "preflight", expected=1)
    core = "invalid markdown_extensions in config: unknown markdown_extensions name(s): bogus obsidian (preset rejected: list individual extension names)"
    assert core in ro.stdout and core in rn.stdout, (ro.stdout, rn.stdout)
    compare_preflight("ext unknown dry", oracle, native, ["--dry-run"])
    oracle, native = pair("preflight-ext-scalar", lambda s: (s / "bones/config/rotkeeper.yaml").write_text(
        "project: Probe\nlayout_style: crypt\ninput_format: markdown\nrender_profile: html\n"
        "markdown_extensions: comments\ndefault_template: test.html\n"))
    compare_preflight("ext scalar", oracle, native)
    oracle, native = pair("preflight-ext-nonstring", lambda s: (s / "bones/config/rotkeeper.yaml").write_text(
        "project: Probe\nlayout_style: crypt\ninput_format: markdown\nrender_profile: html\n"
        "markdown_extensions: [comments, 4, true]\ndefault_template: test.html\n"))
    compare_preflight("ext nonstring", oracle, native)
    oracle, native = pair("preflight-textile", lambda s: (s / "bones/config/rotkeeper.yaml").write_text(
        "project: Probe\nlayout_style: crypt\ndefault_template: test.html\nmarkdown_extensions: [comments]\ninput_format: textile\n"))
    ro = ref_run(oracle, "preflight")
    rn = invoke(native, "preflight")
    assert ro.returncode == 0 and "Oliver preflight: PASS" in ro.stdout
    assert rn.returncode == 0 and "Native preflight: PASS (textile → html)." in rn.stdout
    oracle, native = pair("preflight-cooklang", lambda s: (s / "bones/config/rotkeeper.yaml").write_text(
        "project: Probe\nlayout_style: crypt\ndefault_template: test.html\nmarkdown_extensions: [comments]\ninput_format: cooklang\n"))
    ro = ref_run(oracle, "preflight")
    rn = invoke(native, "preflight", expected=1)
    assert ro.returncode == 0 and "Oliver preflight: PASS" in ro.stdout
    assert "Native preflight: FAIL." in rn.stdout and "not supported by the native renderer" in rn.stdout
    oracle, native = pair("preflight-xhtml", lambda s: (s / "bones/config/rotkeeper.yaml").write_text(
        "project: Probe\nlayout_style: crypt\ndefault_template: test.html\nmarkdown_extensions: [comments]\nrender_profile: xhtml\n"))
    ro = ref_run(oracle, "preflight")
    rn = invoke(native, "preflight")
    assert ro.returncode == 0 and "Oliver preflight: PASS" in ro.stdout
    assert rn.returncode == 0 and "Native preflight: PASS (markdown → xhtml)." in rn.stdout
    oracle, native = pair("preflight-upper-md", lambda s: (s / "bones/config/rotkeeper.yaml").write_text(
        "project: Probe\nlayout_style: crypt\ninput_format: MARKDOWN\nrender_profile: html\n"
        "markdown_extensions: [comments]\ndefault_template: test.html\n"))
    ro = ref_run(oracle, "preflight")
    rn = invoke(native, "preflight")
    assert ro.returncode == 1 and rn.returncode == 0
    oracle, native = pair("preflight-upper-xhtml", lambda s: (s / "bones/config/rotkeeper.yaml").write_text(
        "project: Probe\nlayout_style: crypt\ninput_format: markdown\nrender_profile: XHTML\n"
        "markdown_extensions: [comments]\ndefault_template: test.html\n"))
    ro = ref_run(oracle, "preflight")
    rn = invoke(native, "preflight")
    assert ro.returncode == 0 and rn.returncode == 0 and "Native preflight: PASS (markdown → xhtml)." in rn.stdout

    # help and version provenance
    for args in [("status", "--help"), ("preflight", "--help")]:
        ro = ref_run(base_oracle, *args)
        rn = invoke(base_native, *args)
        assert ro.returncode == rn.returncode == 0
        opts_o = sorted(flag for line in ro.stdout.splitlines() if line.startswith("  --")
                        for flag in re.findall(r"--[a-z-]+", line))
        opts_n = sorted(flag for line in rn.stdout.splitlines() if line.startswith("  --")
                        for flag in re.findall(r"--[a-z-]+", line))
        assert opts_o == opts_n, (args, opts_o, opts_n)
        assert "Exit codes:" in ro.stdout and "Exit codes:" in rn.stdout
    for args in [("status", "--version"), ("preflight", "--version"), ("--version",)]:
        ro = ref_run(base_oracle, *args)
        rn = invoke(base_native, *args)
        assert ro.returncode == rn.returncode == 0
        assert ro.stdout.strip().endswith("v0.10.0") and rn.stdout.strip().endswith("v0.10.0")
    for command in ["cleanup", "ingest", "sync-inbox", "reseed"]:
        ro = ref_run(base_oracle, command)
        rn = invoke(base_native, command, expected=1)
        assert ro.returncode == rn.returncode == 1
        assert ro.stdout == rn.stdout
    ro = ref_run(base_oracle, "bogus")
    rn = invoke(base_native, "bogus", expected=1)
    assert ro.returncode == rn.returncode == 1
    assert "Unknown command: bogus" in ro.stderr and "Unknown command: bogus" in rn.stderr
    for args in [("status", "--bogus"), ("status", "--short", "--json"), ("preflight", "--bogus")]:
        ro = ref_run(base_oracle, *args)
        rn = invoke(base_native, *args)
        assert ro.returncode == rn.returncode == 0, args
    print("status and preflight differential fixture passed")


def write_audit_site(site, broken=True, export_ref=False):
    config = ("project: Probe\nauthor: Probe\ntitle: Probe\nlayout_style: crypt\n"
              "input_format: markdown\nrender_profile: html\n"
              "markdown_extensions: [comments]\ndefault_template: theme-a.html\n")
    templates = {
        "theme-a.html": '<link rel="stylesheet" href="css/theme-a.css"><title>$title$</title>$body$',
        "theme-b.html": '<link rel="stylesheet" href="css/theme-b.css">$body$',
        "theme-c.html": '<link rel="stylesheet" href="css/theme-c.css">$body$',
        "no-css.html": '<title>$title$</title>$body$',
    }
    css_a = '''@import url("partial.css");
:root { --bg: #ffffff; --text: #000000; --muted: #000000; --accent: #000000; --code-bg: #000000; --code-text: #ffffff; }
@media (prefers-color-scheme: dark) { :root { --bg: #000000; --text: #ffffff; --muted: #ffffff; --accent: #ffffff; --code-bg: #111111; --code-text: #ffffff; --surface: #111111; } }
.palette-amber { --bg: #ffffff; --text: #000000; --muted: #000000; --accent: #000000; --code-bg: #000000; --code-text: #ffffff; --surface: #111111; }
.btn:focus { outline: 2px solid #000; }
table { overflow-x: auto; } pre { overflow-x: auto; }
.bad-inline { color: #777777; background: #888888; }
.warn-inline { color: #777777; background: #ffffff; }
'''
    css_partial = ":root { --surface: #f0f0f0; }\n"
    css_b = """:root { --bg: #ffffff; --text: #000000; --muted: #000000; --accent: #000000; --code-bg: #000000; --code-text: #ffffff; }
.btn:focus { outline: 2px solid #000; }
table { overflow-x: auto; } pre { overflow-x: auto; }
"""
    css_c = """:root { --bg: #ffffff; --text: #777777; --muted: #888888; --accent: #999999; --code-bg: #aaaaaa; --code-text: #bbbbbb; }
"""
    assets = {
        "css/theme-a.css": css_a,
        "css/partial.css": css_partial,
        "css/theme-b.css": css_b,
        "css/theme-c.css": css_c,
    }
    if broken:
        index_lines = [
            "<!doctype html>",
            "<html>",
            "<head>",
            '<link rel="stylesheet" href="missing.css">',
            '<script src="missing.js"></script>',
            "</head>",
            '<body id="top">',
            '<a href="sub/page.html#there">ok anchor</a>',
            '<a href="sub/page.html#there%20x">encoded ok</a>',
            '<a href="sub/page.html?x=1#there">query ok</a>',
            '<a href="sub/page.html#nope">bad anchor</a>',
            '<a href="#absent">bad local</a>',
            '<a href="missing.html">bad file</a>',
            '<a href="../outside.html">outside</a>',
            '<a href="dir/">dir ok</a>',
            '<a href="/sub/page.html">root ok</a>',
            '<a href="mailto:a@b">mail</a>',
            '<a href="tel:123">tel</a>',
            '<a href="javascript:void(0)">js</a>',
            '<a href="https://example.com">ext</a>',
            '<a href="#top">top ok</a>',
            '<img src="missing.png">',
            '<a href="sub/page.html#there#more">hash frag</a>',
            "</body>",
            "</html>",
        ]
        sub_lines = [
            "<html>",
            "<body>",
            '<div id="there"></div>',
            '<div id="there x"></div>',
            '<a href="#missing">self bad</a>',
            '<a href="../index.html#top">back ok</a>',
            "</body>",
            "</html>",
        ]
        output = {
            "index.html": "\n".join(index_lines) + "\n",
            "sub/page.html": "\n".join(sub_lines) + "\n",
            "dir/index.html": "<html><body>dir</body></html>\n",
        }
    else:
        output = {
            "index.html": '<!doctype html>\n<html><body><a href="sub/page.html#there">ok</a><a href="#top">top</a><a href="sub/page.html?x=1#there">q</a><a href="dir/">dir</a><a href="mailto:a@b">m</a><a href="https://example.com">e</a><div id="top"></div></body></html>\n',
            "sub/page.html": '<html><body><div id="there"></div><a href="../index.html#top">back</a></body></html>\n',
            "dir/index.html": "<html><body>dir</body></html>\n",
        }
    write_status_site(site, config=config, templates=templates, assets=assets, output=output, export_ref=export_ref)
    return site


def audit_normalize(text, site):
    text = normalize_root(text, site)
    text = re.sub(r"\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\]", "[TIMESTAMP]", text)
    text = re.sub(r"link-report-\d{8}_\d{6}\.md", "link-report-TIMESTAMP.md", text)
    text = re.sub(r"a11y-report-\d{8}_\d{6}\.md", "a11y-report-TIMESTAMP.md", text)
    text = re.sub(r"a11y-result\.[A-Za-z0-9]+", "a11y-result.RANDOM", text)
    return text


def audit_json(stdout):
    return json.loads(stdout[:stdout.rindex("}") + 1])


def links_a11y_fixture(root):
    site = write_audit_site(root / "audit-native-broken", broken=True)
    result = invoke(site, "links", "--json", "--dry-run", expected=1)
    data = audit_json(result.stdout)
    assert data["scan_root"] == str((site / "output").resolve())
    assert data["pages"] == 3 and data["checked"] == 16 and data["failures"] == 9
    details = data["failures_detail"]
    assert [(d["source"], d["target"], d["type"], d["line"]) for d in details] == [
        ("index.html", "missing.css", "missing file", 4),
        ("index.html", "missing.js", "missing file", 5),
        ("index.html", "sub/page.html#nope", "missing anchor", 11),
        ("index.html", "#absent", "missing anchor", 12),
        ("index.html", "missing.html", "missing file", 13),
        ("index.html", "../outside.html", "outside rendered root", 14),
        ("index.html", "missing.png", "missing file", 22),
        ("index.html", "sub/page.html#there#more", "missing anchor", 23),
        ("sub/page.html", "#missing", "missing anchor", 5),
    ]
    assert details[0]["excerpt"] == '<link rel="stylesheet" href="missing.css">'
    assert "[DRY-RUN] Would write link audit report to" in result.stdout
    assert not list((site / "bones/reports").glob("link-report-*.md"))

    result = invoke(site, "links", "--report", "bones/reports/links.md", expected=1)
    report = (site / "bones/reports/links.md").read_text()
    assert report.startswith("# Rendered Link Audit\n")
    assert f"- Scan root: `{(site / 'output').resolve()}`" in report
    assert "- Pages: 3\n- Local links/assets checked: 16\n- Failures: 9\n" in report
    assert "- **missing file** (line 4): `index.html` → `missing.css`" in report
    assert "  - excerpt: `<link rel=\"stylesheet\" href=\"missing.css\">`" in report
    assert "✗ 7/16 links OK — 9 broken in 2 pages" in result.stdout
    assert "index.html: 8 broken — e.g. missing.css (missing file line 4)" in result.stdout
    assert "sub/page.html: 1 broken — e.g. #missing (missing anchor line 5)" in result.stdout
    assert "  run with --fix-hint for per-failure hints, --json for machine" in result.stdout

    result = invoke(site, "links", "--dry-run", "--verbose", "--fix-hint", expected=1)
    assert '  index.html:4 [missing file] missing.css — excerpt: <link rel="stylesheet" href="missing.css"> — hint: file not found under ' in result.stdout
    assert '  index.html:11 [missing anchor] sub/page.html#nope — excerpt: <a href="sub/page.html#nope">bad anchor</a> — hint: anchor not found (check id in index.html)' in result.stdout
    assert '  index.html:14 [outside rendered root] ../outside.html — excerpt: <a href="../outside.html">outside</a>' in result.stdout
    assert '  sub/page.html:5 [missing anchor] #missing — excerpt: <a href="#missing">self bad</a> — hint: anchor not found (check id in sub/page.html)' in result.stdout

    result = invoke(site, "links", "--json", "--report", "bones/reports/links-json.md", expected=1)
    report = (site / "bones/reports/links-json.md").read_text()
    assert report.startswith("# Rendered Link Audit (JSON mode)\n")
    assert "- Failures: 9\n" in report

    for path in (site / "bones/reports").glob("link-report-*.md"):
        path.unlink()
    result = invoke(site, "links", expected=1)
    reports = list((site / "bones/reports").glob("link-report-*.md"))
    assert len(reports) == 1 and reports[0].read_text().startswith("# Rendered Link Audit\n")

    result = invoke(site, "links", "--verbose", "--report", "bones/reports/links-verbose.md", expected=1)
    assert "[INFO] Link audit report written to" in result.stdout

    result = invoke(site, "links", "--root", "output/sub", "--json", "--dry-run", expected=1)
    data = audit_json(result.stdout)
    assert data["pages"] == 1 and data["checked"] == 2 and data["failures"] == 2
    assert [d["target"] for d in data["failures_detail"]] == ["#missing", "../index.html#top"]

    clean = write_audit_site(root / "audit-native-clean", broken=False)
    result = invoke(clean, "links", "--json", "--dry-run")
    data = audit_json(result.stdout)
    assert data["pages"] == 3 and data["checked"] == 5 and data["failures"] == 0
    assert data["failures_detail"] == []
    result = invoke(clean, "links", "--report", "bones/reports/links.md")
    assert "✓ 5/5 links OK — 0 broken — output clean" in result.stdout
    assert "All local rendered links and asset references resolve." in (clean / "bones/reports/links.md").read_text()

    for args, needle in [
        (("links", "--root", "../outside"), "--root must resolve under OUTPUT_DIR"),
        (("links", "--root", "output/nope"), "Rendered scan directory does not exist"),
        (("links", "--bogus"), "Unknown option: --bogus"),
        (("links", "--root"), "--root requires an argument"),
    ]:
        result = invoke(site, *args, expected=1)
        assert needle in result.stderr, (args, result.stderr)

    result = invoke(site, "a11y", "--json", "--dry-run", expected=1)
    data = audit_json(result.stdout)
    assert data["standard"] == "WCAG 2.x AA" and data["aa_normal"] == 4.5 and data["aa_large"] == 3.0
    assert data["skipped_templates"] == ["no-css.html"]
    assert [t["css"] for t in data["themes"]] == ["theme-a.css", "theme-b.css", "theme-c.css"]
    assert data["themes"][0]["imports"] == ["partial.css"]
    assert data["themes"][0]["templates"] == ["theme-a.html"]
    assert [t["verdict"] for t in data["themes"]] == ["FAIL", "PASS", "FAIL"]
    assert data["summary"] == {"themes": 3, "pass": 1, "warn": 0, "fail": 2}
    assert data["themes"][0]["inline_pairs"][0]["selector"] == ".bad-inline"
    assert data["themes"][0]["inline_pairs"][0]["ratio"] == 1.26
    assert data["themes"][0]["inline_pairs"][1]["ratio"] == 4.48
    assert "[INFO] Accessibility audit JSON emitted: 2 theme(s) failing" in result.stdout
    assert not list((site / "bones/tmp").glob("a11y-result.*"))
    assert not list((site / "bones/reports").glob("a11y-report-*.md"))

    result = invoke(site, "a11y", "--report", "bones/reports/a11y.md", expected=1)
    report = (site / "bones/reports/a11y.md").read_text()
    assert report.startswith("# Theme Accessibility Audit\n")
    assert "- Themes audited: 3 (discovered from template stylesheet links)" in report
    assert "- Verdicts: 1 pass, 0 warn, 2 fail" in report
    assert "- Templates without stylesheet links (skipped): no-css.html" in report
    assert "| `theme-a.css` | `theme-a.html` | 3 | 1.11:1 | PASS | PASS | FAIL |" in report
    assert "### theme-a.css (`theme-a.css` <- `partial.css`)" in report
    assert "#### scope `palette-amber` — FAIL" in report
    assert "| body text / surface | --text #000000 | --surface #111111 | 1.11:1 | 4.5:1 | FAIL |  |" in report
    assert "#### hardcoded color/background pairs" in report
    assert "| `.bad-inline` | `#777777` | `#888888` | 1.26:1 | FAIL | hardcoded pair below AA; verify rendered font size |" in report
    assert "✗ theme-a.css —" in result.stdout
    assert "✓ theme-b.css — all scopes pass" in result.stdout
    assert "✗ theme-c.css —" in result.stdout
    assert "✗ a11y: 2 theme(s) failing — see" in result.stdout

    result = invoke(site, "a11y", "--dry-run", expected=1)
    assert "✗ theme-a.css —" in result.stdout
    assert "[DRY-RUN] Would write accessibility report to" in result.stdout
    assert "📄 Accessibility audit preview written to" in result.stdout
    previews = list((site / "bones/tmp").glob("a11y-result.*"))
    assert previews and previews[0].read_text().startswith("# Theme Accessibility Audit\n")
    assert not list((site / "bones/reports").glob("a11y-report-*.md"))

    result = invoke(site, "a11y", "--verbose", "--report", "bones/reports/a11y-verbose.md", expected=1)
    assert "[INFO] Accessibility report written to" in result.stdout

    result = invoke(site, "a11y", "--css-dir", "home/assets/css", "--json", "--dry-run", expected=1)
    assert len(audit_json(result.stdout)["themes"]) == 3

    clean_a11y = write_audit_site(root / "audit-native-a11y-clean", broken=False)
    for rel in ["bones/templates/theme-a.html", "bones/templates/theme-c.html",
                "home/assets/css/theme-a.css", "home/assets/css/theme-c.css", "home/assets/css/partial.css"]:
        (clean_a11y / rel).unlink()
    result = invoke(clean_a11y, "a11y", "--json", "--dry-run")
    data = audit_json(result.stdout)
    assert [t["css"] for t in data["themes"]] == ["theme-b.css"]
    assert data["summary"] == {"themes": 1, "pass": 1, "warn": 0, "fail": 0}
    (clean_a11y / "bones/reports").mkdir(parents=True)
    result = invoke(clean_a11y, "a11y", "--report", "bones/reports/a11y.md")
    assert "✓ a11y: all 1 themes pass WCAG AA contrast, focus, and legibility checks" in result.stdout

    for args, needle in [
        (("a11y", "--css-dir", "../outside"), "--css-dir must resolve under ASSETS_DIR"),
        (("a11y", "--css-dir", "home/assets/nope"), "Theme CSS directory does not exist"),
        (("a11y", "--bogus"), "Unknown option: --bogus"),
        (("a11y", "--css-dir"), "--css-dir requires an argument"),
    ]:
        result = invoke(site, *args, expected=1)
        assert needle in result.stderr, (args, result.stderr)

    result = invoke(site, "a11y", "--report", "missing-dir/report.md", expected=1)
    assert not (site / "missing-dir").exists()
    assert result.stderr != ""
    print("links and a11y fixture passed")


def links_a11y_differential_fixture(root):
    oracle = write_audit_site(root / "audit-diff-oracle", broken=True, export_ref=True)
    native = write_audit_site(root / "audit-diff-native", broken=True, export_ref=True)

    def compare_links(args, sort_lines=False, report=None):
        ro = ref_run(oracle, *args)
        rn = invoke(native, *args, expected=ro.returncode)
        assert ro.returncode == rn.returncode, (args, ro.returncode, rn.returncode)
        a = audit_normalize(ro.stdout, oracle)
        b = audit_normalize(rn.stdout, native)
        if sort_lines:
            assert sorted(a.splitlines()) == sorted(b.splitlines()), (args, a, b)
        else:
            assert a == b, (args, a, b)
        if report:
            ra = normalize_root((oracle / report).read_text(), oracle)
            rb = normalize_root((native / report).read_text(), native)
            assert ra == rb, (args, report)

    for args in [
        ("links", "--json", "--dry-run"),
        ("links", "--json", "--report", "bones/reports/links-json.md"),
        ("links", "--dry-run", "--verbose", "--fix-hint"),
        ("links", "--dry-run", "--verbose"),
        ("links", "--dry-run", "--fix-hint"),
        ("links", "--dry-run"),
        ("links", "--report", "bones/reports/links.md"),
        ("links", "--report", "bones/reports/links-hint.md", "--fix-hint"),
    ]:
        sort_lines = "--verbose" not in args and "--json" not in args
        report = args[args.index("--report") + 1] if "--report" in args else None
        compare_links(args, sort_lines=sort_lines, report=report)

    clean_o = write_audit_site(root / "audit-diff-clean-oracle", broken=False, export_ref=True)
    clean_n = write_audit_site(root / "audit-diff-clean-native", broken=False, export_ref=True)
    for args in [("links", "--json", "--dry-run"), ("links", "--dry-run"),
                 ("links", "--report", "bones/reports/links.md")]:
        ro = ref_run(clean_o, *args)
        rn = invoke(clean_n, *args, expected=ro.returncode)
        assert ro.returncode == rn.returncode == 0, args
        assert audit_normalize(ro.stdout, clean_o) == audit_normalize(rn.stdout, clean_n), args
        if "--report" in args:
            assert normalize_root((clean_o / "bones/reports/links.md").read_text(), clean_o) == \
                normalize_root((clean_n / "bones/reports/links.md").read_text(), clean_n)

    for args in [
        ("a11y", "--json", "--dry-run"),
        ("a11y", "--json"),
        ("a11y", "--dry-run"),
        ("a11y", "--dry-run", "--verbose"),
        ("a11y", "--report", "bones/reports/a11y.md"),
        ("a11y", "--verbose", "--report", "bones/reports/a11y-verbose.md"),
    ]:
        ro = ref_run(oracle, *args)
        rn = invoke(native, *args, expected=ro.returncode)
        assert ro.returncode == rn.returncode, (args, ro.returncode, rn.returncode)
        assert audit_normalize(ro.stdout, oracle) == audit_normalize(rn.stdout, native), args
        if "--report" in args:
            report = args[args.index("--report") + 1]
            assert normalize_root((oracle / report).read_text(), oracle) == \
                normalize_root((native / report).read_text(), native), args

    for site in (clean_o, clean_n):
        for rel in ["bones/templates/theme-a.html", "bones/templates/theme-c.html",
                    "home/assets/css/theme-a.css", "home/assets/css/theme-c.css", "home/assets/css/partial.css"]:
            (site / rel).unlink()
    for args in [("a11y", "--json", "--dry-run"), ("a11y", "--dry-run"),
                 ("a11y", "--report", "bones/reports/a11y.md")]:
        ro = ref_run(clean_o, *args)
        rn = invoke(clean_n, *args, expected=ro.returncode)
        assert ro.returncode == rn.returncode == 0, args
        assert audit_normalize(ro.stdout, clean_o) == audit_normalize(rn.stdout, clean_n), args
        if "--report" in args:
            assert normalize_root((clean_o / "bones/reports/a11y.md").read_text(), clean_o) == \
                normalize_root((clean_n / "bones/reports/a11y.md").read_text(), clean_n)

    for args, needle in [
        (("links", "--root", "../outside"), "--root must resolve under OUTPUT_DIR"),
        (("links", "--root", "output/nope"), "Rendered scan directory does not exist"),
        (("links", "--bogus"), "Unknown option: --bogus"),
        (("a11y", "--css-dir", "../outside"), "--css-dir must resolve under ASSETS_DIR"),
        (("a11y", "--css-dir", "home/assets/nope"), "Theme CSS directory does not exist"),
        (("a11y", "--bogus"), "Unknown option: --bogus"),
    ]:
        ro = ref_run(oracle, *args)
        rn = invoke(native, *args, expected=ro.returncode)
        assert ro.returncode == rn.returncode == 1, args
        assert needle in normalize_root(ro.stdout, oracle), (args, ro.stdout)
        assert needle in normalize_root(rn.stderr, native), (args, rn.stderr)
    for args in [("links", "--root"), ("a11y", "--css-dir")]:
        ro = ref_run(oracle, *args)
        rn = invoke(native, *args, expected=ro.returncode)
        assert ro.returncode == rn.returncode == 1, args
    print("links and a11y differential fixture passed")


def write_fixture_file(path, data, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode()
    path.write_bytes(data)
    os.chmod(path, mode)


def tar_logical(path):
    import io
    import tarfile
    result = {}
    with tarfile.open(path, "r:gz") as tf:
        for m in tf.getmembers():
            name = m.name.rstrip("/")
            if not name:
                continue
            if any(part.startswith("._") for part in name.split("/")):
                continue
            if m.isdir():
                result[name + "/"] = ("dir", m.mode & 0o7777, b"")
            elif m.isfile():
                f = tf.extractfile(m)
                result[name] = ("file", m.mode & 0o7777, f.read() if f else b"")
            else:
                result[name] = ("other", m.mode & 0o7777, b"")
    return result


def tar_metadata(path):
    import io
    import tarfile
    with tarfile.open(path, "r:gz") as tf:
        try:
            f = tf.extractfile("metadata.json")
        except KeyError:
            return None
        return json.loads(f.read().decode()) if f else None


def tar_payload_sha(path):
    import gzip
    raw = gzip.decompress(Path(path).read_bytes())
    off = 0
    while off + 512 <= len(raw):
        block = raw[off:off + 512]
        if block == b"\0" * 512:
            break
        name = block[:100].split(b"\0")[0]
        size_field = block[124:136].split(b"\0")[0].strip()
        try:
            size = int(size_field, 8) if size_field else 0
        except ValueError:
            size = 0
        if b"metadata" in name:
            return hashlib.sha256(raw[:off] + b"\0" * 1024).hexdigest()
        off += 512 + ((size + 511) // 512) * 512
    return None


def zip_logical(path):
    import zipfile
    result = {}
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        for info in z.infolist():
            name = info.filename
            mode = (info.external_attr >> 16) & 0o7777
            if name.endswith("/"):
                result[name] = ("dir", mode, b"")
            else:
                result[name] = ("file", mode, z.read(info))
    return result


def normalize_bump_text(text):
    text = re.sub(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", "<TS>", text)
    text = re.sub(r"\d{4}-\d{2}-\d{2}", "<DATE>", text)
    return text


def pack_site(root, name):
    site = root / name
    for rel in ["bones/config", "bones/templates", "bones/meta", "bones/scripts",
                "home/content/docs/road-to-bones", "home/content/help", "home/content/sub",
                "home/assets/nested", "output/sub"]:
        (site / rel).mkdir(parents=True, exist_ok=True)
    write_fixture_file(site / "bones/config/rotkeeper.yaml",
                       "layout_style: crypt\nmarkdown_extensions: [comments]\ndefault_template: test.html\n")
    write_fixture_file(site / "bones/config/version", "0.10.0\n")
    write_fixture_file(site / "bones/templates/test.html", "<title>$title$</title>$body$ $assets_root$\n")
    write_fixture_file(site / "bones/scripts/rc-utils.sh", "#!/usr/bin/env bash\necho utils\n", 0o755)
    write_fixture_file(site / "rotkeeper.sh", "#!/usr/bin/env bash\necho hi\n", 0o755)
    write_fixture_file(site / "CHANGELOG.md", "## [0.10.0] - 2026-12-20\n\n- Initial\n")
    write_fixture_file(site / "home/content/docs/road-to-bones/index.md",
                       "---\ntitle: Road\n---\n# Road\n<!-- LIVING_BUILDLOG_START -->\n* `v0.10.0` - (2026-12-20 18:30) - Initial\n")
    write_fixture_file(site / "home/content/index.md", "---\ntitle: Home\ntags: [a, b]\n---\n# Home\n")
    write_fixture_file(site / "home/content/help/index.md", "---\ntitle: Help\n---\n# Help\n")
    write_fixture_file(site / "home/content/note_temp.md", "temp\n")
    write_fixture_file(site / "home/content/sub/nested.md", "---\ntitle: Nested\n---\n# Nested\n")
    write_fixture_file(site / "home/assets/a.txt", "alpha", 0o751)
    write_fixture_file(site / "home/assets/nested/b.bin", bytes(range(256)))
    write_fixture_file(site / "output/index.html", "<h1>Home</h1>\n", 0o640)
    write_fixture_file(site / "output/sub/page.html", "<h1>Sub</h1>\n", 0o755)
    write_fixture_file(site / "output/empty.bin", b"")
    write_fixture_file(site / "output/nested/blob.bin", bytes(range(256)) * 3)
    return site


def pack_fixture(root):
    site = pack_site(root, "pack-native")
    before = snapshot(site)
    result = invoke(site, "pack", "--dry-run")
    assert snapshot(site) == before
    assert not (site / "bones/archive").exists()
    assert "[DRY-RUN]" in result.stdout and "no writes" in result.stdout

    result = invoke(site, "pack")
    assert "Archived to" in result.stdout and "Export complete" in result.stdout
    tombs = sorted((site / "bones/archive").glob("tomb-*.tar.gz"))
    tombs = [p for p in tombs if not p.name.startswith("tomb-content-")]
    assert len(tombs) == 1
    tomb = tombs[0]
    stamp = tomb.name[len("tomb-"):-len(".tar.gz")]
    export = site / f"bones/archive/tomb-export-{stamp}.json"
    assert export.exists()
    manifest_lines = (site / "bones/manifest.txt").read_text().splitlines()
    assert len(manifest_lines) == 2
    assert manifest_lines[0] == f"bones/archive/{tomb.name}  {hashlib.sha256(tomb.read_bytes()).hexdigest()}"
    assert manifest_lines[1] == f"bones/archive/{export.name}"

    logical = tar_logical(tomb)
    assert sorted(logical) == [
        "metadata.json", "output/", "output/empty.bin", "output/index.html",
        "output/nested/", "output/nested/blob.bin", "output/sub/", "output/sub/page.html"]
    assert logical["output/"][0] == "dir" and logical["output/"][1] == 0o755
    assert logical["output/index.html"] == ("file", 0o640, b"<h1>Home</h1>\n")
    assert logical["output/sub/page.html"] == ("file", 0o755, b"<h1>Sub</h1>\n")
    assert logical["output/empty.bin"] == ("file", 0o644, b"")
    assert logical["output/nested/blob.bin"][2] == bytes(range(256)) * 3
    meta = tar_metadata(tomb)
    assert meta["name"] == f"tomb-{stamp}.tar"
    assert meta["mode"] == "default" and meta["file_count"] == 7
    assert meta["timestamp"] == stamp
    assert re.fullmatch(r"[0-9a-f]{64}", meta["payload_sha256"])
    assert meta["payload_sha256"] == tar_payload_sha(tomb)
    assert "tar before metadata.json was appended" in meta["payload_sha256_scope"]

    exported = json.loads(export.read_text())
    by_rel = {e["relative_path"]: e for e in exported}
    assert sorted(by_rel) == [
        "home/content/docs/road-to-bones/index.md", "home/content/help/index.md",
        "home/content/index.md", "home/content/note_temp.md", "home/content/sub/nested.md"]
    home = by_rel["home/content/index.md"]
    assert home["absolute_path"] == str((site / "home/content/index.md").resolve())
    assert home["frontmatter"] == {"title": "Home", "tags": ["a", "b"]}
    assert home["source_markdown"] == (site / "home/content/index.md").read_text()
    assert by_rel["home/content/note_temp.md"]["frontmatter"] == "temp"

    result = invoke(site, "pack", "--content")
    assert "Archived source content" in result.stdout
    content_tombs = sorted((site / "bones/archive").glob("tomb-content-*.tar.gz"))
    assert len(content_tombs) == 1
    content = content_tombs[0]
    content_logical = tar_logical(content)
    assert sorted(content_logical) == [
        "home/content/", "home/content/docs/", "home/content/docs/road-to-bones/",
        "home/content/docs/road-to-bones/index.md", "home/content/index.md",
        "home/content/sub/", "home/content/sub/nested.md"]
    assert "home/content/help/" not in content_logical
    assert "home/content/note_temp.md" not in content_logical
    assert tar_metadata(content) is None
    last = (site / "bones/manifest.txt").read_text().splitlines()[-1]
    assert last == f"bones/archive/{content.name}  {hashlib.sha256(content.read_bytes()).hexdigest()}"

    result = invoke(site, "pack", "--self")
    assert "Archived full tombkit" in result.stdout
    self_tombs = sorted((site / "bones/archive").glob("tombkit-*.tar.gz"))
    assert len(self_tombs) == 1
    self_tomb = self_tombs[0]
    self_logical = tar_logical(self_tomb)
    assert "rotkeeper.sh" in self_logical
    assert "bones/config/rotkeeper.yaml" in self_logical
    assert "home/content/help/index.md" in self_logical
    assert "home/content/note_temp.md" in self_logical
    assert "output/index.html" in self_logical
    assert not any(k.startswith("bones/archive") for k in self_logical)
    self_meta = tar_metadata(self_tomb)
    assert self_meta["name"] == f"tombkit-{self_tomb.name[len('tombkit-'):-len('.tar.gz')]}.tar"
    assert self_meta["mode"] == "self"
    assert self_meta["file_count"] == len(self_logical) - 1
    assert self_meta["payload_sha256"] == tar_payload_sha(self_tomb)
    last = (site / "bones/manifest.txt").read_text().splitlines()[-1]
    assert last == f"bones/archive/{self_tomb.name}  {hashlib.sha256(self_tomb.read_bytes()).hexdigest()}"

    invoke(site, "pack")
    invoke(site, "pack")
    names = [p.name for p in (site / "bones/archive").glob("tomb-*.tar.gz") if not p.name.startswith("tomb-content-")]
    assert len(names) == len(set(names)) == 3

    shutil.rmtree(site / "output")
    before = snapshot(site)
    result = invoke(site, "pack", expected=1)
    assert "No output directory to pack" in result.stderr
    assert snapshot(site) == before
    invoke(site, "pack", "--dry-run")
    assert snapshot(site) == before
    (site / "output").mkdir()
    write_fixture_file(site / "output/index.html", "<h1>Home</h1>\n", 0o640)

    outside = root / "pack-outside"
    outside.write_bytes(b"secret")
    (site / "output/evil-link").symlink_to(outside)
    before = snapshot(site)
    result = invoke(site, "pack", expected=1)
    assert "refusing" in result.stderr
    assert snapshot(site) == before
    (site / "output/evil-link").unlink()

    manifest = site / "bones/manifest.txt"
    manifest_bytes = manifest.read_bytes()
    manifest.unlink()
    manifest.symlink_to(outside)
    before = snapshot(site)
    result = invoke(site, "pack", expected=1)
    assert "refusing" in result.stderr
    assert snapshot(site) == before
    assert outside.read_bytes() == b"secret"
    manifest.unlink()
    manifest.write_bytes(manifest_bytes)

    (site / "rotkeeper.sh").rename(site / "rotkeeper.sh.bak")
    before = snapshot(site)
    result = invoke(site, "pack", "--self", expected=1)
    assert "rotkeeper.sh not found" in result.stderr
    assert snapshot(site) == before
    (site / "rotkeeper.sh.bak").rename(site / "rotkeeper.sh")
    print("pack fixture passed")


def release_site(root, name, style="crypt"):
    site = root / name
    for rel in ["bones/config", "bones/templates", "bones/scripts", "bones/meta",
                "home/content/docs", "home/content/help", "home/assets", "output",
                "docs", "scripts"]:
        (site / rel).mkdir(parents=True, exist_ok=True)
    write_fixture_file(site / "bones/config/rotkeeper.yaml",
                       f"layout_style: {style}\nmarkdown_extensions: [comments]\ndefault_template: test.html\n")
    write_fixture_file(site / "bones/config/version", "0.10.0\n")
    write_fixture_file(site / "bones/templates/test.html", "<title>$title$</title>$body$ $assets_root$\n")
    write_fixture_file(site / "bones/scripts/rc-utils.sh", "#!/usr/bin/env bash\necho utils\n", 0o755)
    write_fixture_file(site / "bones/meta/index.soul.md", "---\ntitle: Soul\n---\n")
    write_fixture_file(site / "bones/asset-manifest.yaml", "# assets: []\n")
    write_fixture_file(site / "rotkeeper.sh", "#!/usr/bin/env bash\necho hi\n", 0o755)
    write_fixture_file(site / "rotatui.sh", "#!/usr/bin/env bash\necho ui\n", 0o644)
    write_fixture_file(site / "README.md", "# Readme\n")
    write_fixture_file(site / "CHANGELOG.md", "## [0.10.0] - 2026-12-20\n\n- Initial\n")
    write_fixture_file(site / "AGENTS.md", "# Agents\n")
    write_fixture_file(site / ".gitignore", "output/\n")
    write_fixture_file(site / ".editorconfig", "root = true\n")
    write_fixture_file(site / "docs/guide.md", "# Guide\n")
    write_fixture_file(site / "scripts/setup.sh", "#!/usr/bin/env bash\necho setup\n", 0o755)
    write_fixture_file(site / "home/content/index.md", "---\ntitle: Home\n---\n# Home\n")
    write_fixture_file(site / "home/content/docs/guide.md", "# Guide\n")
    write_fixture_file(site / "home/content/help/index.md", "# Help\n")
    write_fixture_file(site / "home/assets/a.txt", "alpha", 0o640)
    write_fixture_file(site / "output/leak.html", "leak\n")
    write_fixture_file(site / "bones/logs/run.log", "log\n")
    write_fixture_file(site / "bones/tmp/stage/x", "tmp\n")
    write_fixture_file(site / "bones/archive/old.tar.gz", b"old")
    write_fixture_file(site / "bones/archive/releases/old.zip", b"old")
    write_fixture_file(site / "bones/reports/r.md", "report\n")
    write_fixture_file(site / "bones/book-reports/b.md", "book\n")
    write_fixture_file(site / "home/content/messages/m.md", "message\n")
    write_fixture_file(site / ".git/config", "[core]\n")
    write_fixture_file(site / ".github/workflow.yml", "name: ci\n")
    write_fixture_file(site / ".vscode/settings.json", "{}\n")
    write_fixture_file(site / ".freebuff/x", "x\n")
    write_fixture_file(site / "home/assets/.DS_Store", b"junk")
    write_fixture_file(site / "home/content/notes_temp.md", "temp\n")
    if style == "busy":
        (site / "home/assets").rename(site / "assets")
        (site / "bones/templates").rename(site / "templates")
    elif style == "sterile":
        (site / "src").mkdir()
        (site / "home/assets").rename(site / "src/assets")
        (site / "config").mkdir()
        (site / "bones/templates").rename(site / "config/templates")
        (site / "home/content").rename(site / "src/content")
        (site / "output").rename(site / "dist")
    return site


def release_fixture(root):
    site = release_site(root, "release-native")
    before = snapshot(site)
    result = invoke(site, "release", "0.11.0", "--dry-run")
    assert snapshot(site) == before
    assert not (site / "bones/archive/releases/rotkeeper-0.11.0.zip").exists()
    assert "[DRY-RUN]" in result.stdout and "rotkeeper-0.11.0.zip" in result.stdout

    result = invoke(site, "release", "0.11.0")
    assert "Release complete" in result.stdout and "rotkeeper-0.11.0.zip" in result.stdout
    zip_path = site / "bones/archive/releases/rotkeeper-0.11.0.zip"
    assert zip_path.exists()
    logical = zip_logical(zip_path)
    assert "rotkeeper/" in logical and logical["rotkeeper/"][0] == "dir"
    assert logical["rotkeeper/rotkeeper.sh"] == ("file", 0o755, b"#!/usr/bin/env bash\necho hi\n")
    assert logical["rotkeeper/bones/scripts/rc-utils.sh"][1] == 0o755
    assert logical["rotkeeper/home/assets/a.txt"] == ("file", 0o640, b"alpha")
    assert logical["rotkeeper/README.md"][1] == 0o644
    assert logical["rotkeeper/bones/"][0] == "dir" and logical["rotkeeper/bones/"][1] == 0o755
    for excluded in ["rotkeeper/output/", "rotkeeper/bones/logs/", "rotkeeper/bones/tmp/",
                     "rotkeeper/bones/archive/", "rotkeeper/bones/reports/",
                     "rotkeeper/bones/book-reports/", "rotkeeper/home/content/messages/",
                     "rotkeeper/.git/", "rotkeeper/.github/", "rotkeeper/.vscode/",
                     "rotkeeper/.freebuff/", "rotkeeper/home/assets/.DS_Store",
                     "rotkeeper/home/content/notes_temp.md"]:
        assert excluded not in logical, excluded
    assert all(k.startswith("rotkeeper/") for k in logical)
    manifest = logical["rotkeeper/bones/config/release-manifest.txt"][2].decode()
    lines = manifest.splitlines()
    assert lines[0] == "Rotkeeper framework distribution manifest"
    assert lines[1] == "version: 0.11.0"
    assert lines[3] == "ruleset: release allowlist v1 (explicit root entries, required spine, forbidden prefixes and artifacts)"
    listed = int(lines[4].split(": ")[1])
    entries = lines[6:]
    assert listed == len(entries)
    assert entries == sorted(entries)
    assert entries == sorted(k for k, v in logical.items() if v[0] == "file" and k != "rotkeeper/bones/config/release-manifest.txt")
    for req in ["rotkeeper/rotkeeper.sh", "rotkeeper/bones/config/rotkeeper.yaml",
                "rotkeeper/bones/config/version", "rotkeeper/bones/config/release-manifest.txt",
                "rotkeeper/bones/scripts/rc-utils.sh"]:
        assert req in logical
    first_bytes = zip_path.read_bytes()
    invoke(site, "release", "0.11.0")
    assert zip_path.read_bytes() == first_bytes

    invoke(site, "release")
    assert (site / "bones/archive/releases/rotkeeper-0.10.0.zip").exists()

    before = snapshot(site)
    for bad in ["../evil", "1.2/../../x", "a\\b"]:
        result = invoke(site, "release", bad, expected=1)
        assert "Invalid release version" in result.stderr
    result = invoke(site, "release", "--bogus", expected=1)
    assert "Unknown flag" in result.stderr
    result = invoke(site, "release", "0.11.0", "--bogus", expected=1)
    assert "Unknown flag" in result.stderr
    assert snapshot(site) == before

    unexpected = site / "unexpected.txt"
    unexpected.write_text("x\n")
    before = snapshot(site)
    result = invoke(site, "release", "0.12.0", expected=1)
    assert "Unexpected root-level entry" in result.stderr
    assert not (site / "bones/archive/releases/rotkeeper-0.12.0.zip").exists()
    assert snapshot(site) == before
    unexpected.unlink()

    for rel in ["bones/secret.pem", "home/content/.env"]:
        path = site / rel
        path.write_text("secret\n")
        before = snapshot(site)
        result = invoke(site, "release", "0.12.0", expected=1)
        assert "Forbidden artifact" in result.stderr
        assert not (site / "bones/archive/releases/rotkeeper-0.12.0.zip").exists()
        assert snapshot(site) == before
        path.unlink()

    rc_utils = site / "bones/scripts/rc-utils.sh"
    rc_utils.rename(site / "bones/scripts/rc-utils.sh.bak")
    before = snapshot(site)
    result = invoke(site, "release", "0.12.0", expected=1)
    assert "Required framework entry missing" in result.stderr
    assert not (site / "bones/archive/releases/rotkeeper-0.12.0.zip").exists()
    assert snapshot(site) == before
    (site / "bones/scripts/rc-utils.sh.bak").rename(rc_utils)

    for style, output_rel, content_rel in [("busy", "output", "home/content"), ("sterile", "dist", "src/content")]:
        other = release_site(root, f"release-native-{style}", style)
        invoke(other, "release", "0.11.0")
        z = other / "bones/archive/releases/rotkeeper-0.11.0.zip"
        assert z.exists()
        inv = zip_logical(z)
        assert f"rotkeeper/{output_rel}/" not in inv
        assert f"rotkeeper/{content_rel}/messages/" not in inv
        assert "rotkeeper/bones/config/release-manifest.txt" in inv
        assert "rotkeeper/rotkeeper.sh" in inv
    print("release fixture passed")


def bump_site(root, name, style="crypt"):
    site = root / name
    content = "home/content" if style != "sterile" else "src/content"
    assets = "home/assets" if style == "crypt" else ("assets" if style == "busy" else "src/assets")
    for rel in ["bones/config", "bones/templates", "bones/meta", assets, f"{content}/docs/road-to-bones", f"{content}/help"]:
        (site / rel).mkdir(parents=True, exist_ok=True)
    write_fixture_file(site / "bones/config/rotkeeper.yaml",
                       f"layout_style: {style}\nmarkdown_extensions: [comments]\ndefault_template: test.html\n")
    write_fixture_file(site / "bones/config/version", "0.10.0\n")
    write_fixture_file(site / "bones/templates/test.html", "<title>$title$</title>$body$ $assets_root$\n")
    write_fixture_file(site / f"{content}/index.md", "---\ntitle: Home\n---\n# Home\n")
    write_fixture_file(site / f"{content}/docs/road-to-bones/index.md",
                       "---\ntitle: Road\n---\n# Road\n<!-- LIVING_BUILDLOG_START -->\n* `v0.10.0` - (2026-12-20 18:30) - Initial\n")
    write_fixture_file(site / "CHANGELOG.md", "## [0.10.0] - 2026-12-20\n\n- Initial\n")
    if style == "busy":
        (site / "bones/templates").rename(site / "templates")
    elif style == "sterile":
        (site / "config").mkdir()
        (site / "bones/templates").rename(site / "config/templates")
    return site


def bump_fixture(root):
    site = bump_site(root, "bump-native")
    before = snapshot(site)
    result = invoke(site, "bump", "--patch", "-m", "Test patch", "--dry-run")
    assert snapshot(site) == before
    assert "Would inject into roadmap" in result.stdout
    assert "Would prepend to CHANGELOG.md" in result.stdout
    assert "Would write 0.10.1" in result.stdout
    assert "Would commit changes with message: bump: 0.10.1 - Test patch" in result.stdout

    invoke(site, "bump", "--patch", "-m", "Test patch")
    assert (site / "bones/config/version").read_text() == "0.10.1\n"
    changelog = (site / "CHANGELOG.md").read_text()
    assert re.match(r"## \[0\.10\.1\] - \d{4}-\d{2}-\d{2}\n\n- Test patch\n\n## \[0\.10\.0\]", changelog)
    roadmap = (site / "home/content/docs/road-to-bones/index.md").read_text()
    assert re.search(r"<!-- LIVING_BUILDLOG_START -->\n\* `v0\.10\.1` - \(\d{4}-\d{2}-\d{2} \d{2}:\d{2}\) - Test patch\n\* `v0\.10\.0`", roadmap)

    invoke(site, "bump", "--minor", "-m", "Test minor")
    assert (site / "bones/config/version").read_text() == "0.11.0\n"
    assert (site / "CHANGELOG.md").read_text().startswith("## [0.11.0] - ")
    assert "* `v0.11.0`" in (site / "home/content/docs/road-to-bones/index.md").read_text()

    invoke(site, "bump", "--major", "-m", "Test major")
    assert (site / "bones/config/version").read_text() == "1.0.0\n"
    invoke(site, "bump", "--to", "2.3.4", "-m", "Explicit")
    assert (site / "bones/config/version").read_text() == "2.3.4\n"
    invoke(site, "bump", "--patch", "Positional", "message")
    assert (site / "bones/config/version").read_text() == "2.3.5\n"
    assert "- Positional message" in (site / "CHANGELOG.md").read_text()

    leading = bump_site(root, "bump-leading")
    (leading / "bones/config/version").write_text(" v0.10.0 \n")
    invoke(leading, "bump", "--patch", "-m", "Leading v")
    assert (leading / "bones/config/version").read_text() == "0.10.1\n"

    invalid = bump_site(root, "bump-invalid")
    cases = [
        (("bump", "--patch"), "No update message"),
        (("bump", "-m", "msg"), "Specify exactly one"),
        (("bump", "--patch", "--minor", "-m", "msg"), "Specify exactly one"),
        (("bump", "--to", "1.2", "-m", "msg"), "--to requires a semver-style version"),
        (("bump", "--to", "1.2.3-beta", "-m", "msg"), "--to requires a semver-style version"),
        (("bump", "--to", "v1.2.3", "-m", "msg"), "--to requires a semver-style version"),
        (("bump", "--to", "0.10.0", "-m", "msg"), "equals current version"),
        (("bump", "--bogus", "-m", "msg"), "Unknown flag"),
        (("bump", "--to"), "--to requires an argument"),
        (("bump", "--patch", "-m"), "--message requires an argument"),
        (("bump", "--patch", "-m", "Commit", "--commit"), "--commit is not supported"),
    ]
    for args, needle in cases:
        before = snapshot(invalid)
        result = invoke(invalid, *args, expected=1)
        assert needle in result.stderr, (args, result.stderr)
        assert snapshot(invalid) == before, args

    bad_version = bump_site(root, "bump-bad-version")
    (bad_version / "bones/config/version").write_text("not-semver\n")
    before = snapshot(bad_version)
    result = invoke(bad_version, "bump", "--patch", "-m", "Bad", expected=1)
    assert "Canonical version file" in result.stderr
    assert snapshot(bad_version) == before
    (bad_version / "bones/config/version").unlink()
    before = snapshot(bad_version)
    result = invoke(bad_version, "bump", "--patch", "-m", "Missing", expected=1)
    assert "Canonical version file" in result.stderr
    assert snapshot(bad_version) == before

    no_anchor = bump_site(root, "bump-no-anchor")
    roadmap_path = no_anchor / "home/content/docs/road-to-bones/index.md"
    roadmap_path.write_text(roadmap_path.read_text().replace("<!-- LIVING_BUILDLOG_START -->", "<!-- NOPE -->"))
    before = snapshot(no_anchor)
    result = invoke(no_anchor, "bump", "--patch", "-m", "No anchor", expected=1)
    assert "Living Buildlog anchor" in result.stderr
    assert snapshot(no_anchor) == before

    no_header = bump_site(root, "bump-no-header")
    changelog_path = no_header / "CHANGELOG.md"
    changelog_path.write_text("# Changelog\n")
    before = snapshot(no_header)
    result = invoke(no_header, "bump", "--patch", "-m", "No header", expected=1)
    assert "CHANGELOG release header" in result.stderr
    assert snapshot(no_header) == before

    missing = bump_site(root, "bump-missing")
    (missing / "home/content/docs/road-to-bones/index.md").unlink()
    (missing / "CHANGELOG.md").unlink()
    result = invoke(missing, "bump", "--patch", "-m", "No files")
    assert (missing / "bones/config/version").read_text() == "0.10.1\n"
    assert not (missing / "CHANGELOG.md").exists()
    assert not (missing / "home/content/docs/road-to-bones/index.md").exists()
    assert "Roadmap file not found" in result.stderr and "CHANGELOG.md not found" in result.stderr

    for style, content in [("busy", "home/content"), ("sterile", "src/content")]:
        other = bump_site(root, f"bump-native-{style}", style)
        invoke(other, "bump", "--patch", "-m", "Layout")
        assert (other / "bones/config/version").read_text() == "0.10.1\n"
        assert "* `v0.10.1`" in (other / f"{content}/docs/road-to-bones/index.md").read_text()
        assert (other / "CHANGELOG.md").read_text().startswith("## [0.10.1] - ")
    print("bump fixture passed")


def convert_layout(site, style):
    if style == "busy":
        (site / "home/assets").rename(site / "assets")
        (site / "bones/templates").rename(site / "templates")
        with open(site / "bones/config/rotkeeper.yaml", "a") as handle:
            handle.write("\nlayout_style: busy\n")
    elif style == "sterile":
        (site / "src").mkdir()
        (site / "home/assets").rename(site / "src/assets")
        (site / "config").mkdir()
        (site / "bones/templates").rename(site / "config/templates")
        (site / "home/content").rename(site / "src/content")
        with open(site / "bones/config/rotkeeper.yaml", "a") as handle:
            handle.write("\nlayout_style: sterile\n")


def add_release_fixture(site, output_rel, content_rel, assets_rel):
    write_fixture_file(site / "rotatui.sh", "#!/usr/bin/env bash\necho ui\n", 0o644)
    write_fixture_file(site / "docs/guide.md", "# Guide\n")
    write_fixture_file(site / "scripts/setup.sh", "#!/usr/bin/env bash\necho setup\n", 0o755)
    write_fixture_file(site / "bones/asset-manifest.yaml", "# assets: []\n")
    write_fixture_file(site / "bones/meta/index.soul.md", "---\ntitle: Soul\n---\n")
    write_fixture_file(site / f"{assets_rel}/a.txt", "alpha", 0o640)
    write_fixture_file(site / f"{output_rel}/leak.html", "leak\n")
    write_fixture_file(site / "bones/logs/run.log", "log\n")
    write_fixture_file(site / "bones/tmp/stage/x", "tmp\n")
    write_fixture_file(site / "bones/archive/old.tar.gz", b"old")
    write_fixture_file(site / "bones/reports/r.md", "report\n")
    write_fixture_file(site / "bones/book-reports/b.md", "book\n")
    write_fixture_file(site / f"{content_rel}/messages/m.md", "message\n")
    write_fixture_file(site / ".git/config", "[core]\n")
    write_fixture_file(site / ".github/workflow.yml", "name: ci\n")
    write_fixture_file(site / ".vscode/settings.json", "{}\n")
    write_fixture_file(site / ".freebuff/x", "x\n")
    write_fixture_file(site / f"{assets_rel}/.DS_Store", b"junk")
    write_fixture_file(site / f"{content_rel}/notes_temp.md", "temp\n")


def pack_differential_fixture(root):
    oracle, native = root / "pack-diff-oracle", root / "pack-diff-native"
    for site in (oracle, native):
        export(site)
        write_fixture_file(site / "output/index.html", "<h1>Home</h1>\n", 0o640)
        write_fixture_file(site / "output/sub/page.html", "<h1>Sub</h1>\n", 0o755)
        write_fixture_file(site / "output/empty.bin", b"")
        write_fixture_file(site / "output/nested/blob.bin", bytes(range(256)) * 3)
        write_fixture_file(site / "home/content/note_temp.md", "temp\n")
    ro = ref_run(oracle, "pack")
    rn = invoke(native, "pack")
    assert ro.returncode == rn.returncode == 0, (ro.stdout, ro.stderr, rn.stderr)
    ot = sorted(p for p in (oracle / "bones/archive").glob("tomb-*.tar.gz") if not p.name.startswith("tomb-content-"))[0]
    nt = sorted(p for p in (native / "bones/archive").glob("tomb-*.tar.gz") if not p.name.startswith("tomb-content-"))[0]
    lo, ln = tar_logical(ot), tar_logical(nt)
    assert sorted(lo) == sorted(ln)
    for key in lo:
        if key == "metadata.json":
            continue
        assert lo[key] == ln[key], key
    mo, mn = tar_metadata(ot), tar_metadata(nt)
    for field in ["mode", "file_count", "payload_sha256_scope"]:
        assert mo[field] == mn[field], field
    assert re.fullmatch(r"tomb-\d{4}-\d{2}-\d{2}_\d{6}-\d{4}\.tar", mo["name"])
    assert re.fullmatch(r"tomb-\d{4}-\d{2}-\d{2}_\d{6}-\d{4}\.tar", mn["name"])
    assert mo["payload_sha256"] == tar_payload_sha(ot)
    assert mn["payload_sha256"] == tar_payload_sha(nt)
    om = (oracle / "bones/manifest.txt").read_text().splitlines()
    nm = (native / "bones/manifest.txt").read_text().splitlines()
    assert len(om) == len(nm) == 2
    for lines, tomb in [(om, ot), (nm, nt)]:
        assert lines[0] == f"bones/archive/{tomb.name}  {hashlib.sha256(tomb.read_bytes()).hexdigest()}"
        assert re.fullmatch(r"bones/archive/tomb-export-\d{4}-\d{2}-\d{2}_\d{6}-\d{4}\.json", lines[1])
    oe = json.loads((oracle / "bones/archive" / om[1].split("/")[-1]).read_text())
    ne = json.loads((native / "bones/archive" / nm[1].split("/")[-1]).read_text())
    omap = {e["relative_path"]: e for e in oe}
    nmap = {e["relative_path"]: e for e in ne}
    assert sorted(omap) == sorted(nmap)
    for key in omap:
        a, b = dict(omap[key]), dict(nmap[key])
        a["absolute_path"] = normalize_root(a["absolute_path"], oracle)
        b["absolute_path"] = normalize_root(b["absolute_path"], native)
        assert a == b, key

    ro = ref_run(oracle, "pack", "--content")
    rn = invoke(native, "pack", "--content")
    assert ro.returncode == rn.returncode == 0
    oc = sorted((oracle / "bones/archive").glob("tomb-content-*.tar.gz"))[-1]
    nc = sorted((native / "bones/archive").glob("tomb-content-*.tar.gz"))[-1]
    lo, ln = tar_logical(oc), tar_logical(nc)
    assert sorted(lo) == sorted(ln)
    for key in lo:
        assert lo[key] == ln[key], key
    assert "home/content/help/" not in lo and "home/content/note_temp.md" not in lo
    assert tar_metadata(oc) is None and tar_metadata(nc) is None

    ro = ref_run(oracle, "pack", "--self")
    rn = invoke(native, "pack", "--self")
    assert ro.returncode == rn.returncode == 0
    os_ = sorted((oracle / "bones/archive").glob("tombkit-*.tar.gz"))[-1]
    ns_ = sorted((native / "bones/archive").glob("tombkit-*.tar.gz"))[-1]
    lo, ln = tar_logical(os_), tar_logical(ns_)
    ref_logs = {k for k in lo if k == "bones/logs/" or k.startswith("bones/logs/")}
    nat_logs = {k for k in ln if k == "bones/logs/" or k.startswith("bones/logs/")}
    assert ref_logs and not nat_logs
    lo_filtered = {k: v for k, v in lo.items() if k not in ref_logs and k not in ("metadata.json", "bones/manifest.txt")}
    ln_filtered = {k: v for k, v in ln.items() if k not in nat_logs and k not in ("metadata.json", "bones/manifest.txt")}
    assert sorted(lo_filtered) == sorted(ln_filtered)
    for key in lo_filtered:
        assert lo_filtered[key] == ln_filtered[key], key
    for tomb in (os_, ns_):
        meta = tar_metadata(tomb)
        assert meta["mode"] == "self"
        assert meta["payload_sha256"] == tar_payload_sha(tomb)
        assert meta["file_count"] == len(tar_logical(tomb)) - 1

    def payload_snapshot(site):
        return {k: v for k, v in snapshot(site).items() if not k.startswith("bones/logs/")}
    for site in (oracle, native):
        before = payload_snapshot(site)
        result = ref_run(site, "pack", "--dry-run") if site is oracle else invoke(site, "pack", "--dry-run")
        assert result.returncode == 0
        assert payload_snapshot(site) == before
    print("pack differential fixture passed")


def release_differential_fixture(root):
    oracle, native = root / "release-diff-oracle", root / "release-diff-native"
    for site in (oracle, native):
        export(site)
        add_release_fixture(site, "output", "home/content", "home/assets")
    ro = ref_run(oracle, "release", "0.11.0")
    rn = invoke(native, "release", "0.11.0")
    assert ro.returncode == rn.returncode == 0, (ro.stdout, ro.stderr, rn.stderr)
    oz = oracle / "bones/archive/releases/rotkeeper-0.11.0.zip"
    nz = native / "bones/archive/releases/rotkeeper-0.11.0.zip"
    lo, ln = zip_logical(oz), zip_logical(nz)
    assert sorted(lo) == sorted(ln)
    for key in lo:
        assert lo[key] == ln[key], key
    for excluded in ["rotkeeper/output/", "rotkeeper/bones/logs/", "rotkeeper/bones/tmp/",
                     "rotkeeper/bones/archive/", "rotkeeper/bones/reports/",
                     "rotkeeper/bones/book-reports/", "rotkeeper/home/content/messages/",
                     "rotkeeper/.git/", "rotkeeper/.github/", "rotkeeper/.vscode/",
                     "rotkeeper/.freebuff/", "rotkeeper/home/assets/.DS_Store",
                     "rotkeeper/home/content/notes_temp.md"]:
        assert excluded not in lo, excluded

    def payload_snapshot(site):
        return {k: v for k, v in snapshot(site).items() if not k.startswith("bones/logs/")}
    for site in (oracle, native):
        before = payload_snapshot(site)
        result = ref_run(site, "release", "0.11.0", "--dry-run") if site is oracle else invoke(site, "release", "0.11.0", "--dry-run")
        assert result.returncode == 0
        assert payload_snapshot(site) == before

    for bad in ["../evil", "1.2/../../x"]:
        ro = ref_run(oracle, "release", bad)
        rn = invoke(native, "release", bad, expected=1)
        assert ro.returncode != 0 and rn.returncode == 1
        assert not (oracle / "bones/archive/releases" / f"rotkeeper-{bad}.zip").exists()

    rc_utils = "bones/scripts/rc-utils.sh"
    for site in (oracle, native):
        (site / rc_utils).rename(site / f"{rc_utils}.bak")
    ro = ref_run(oracle, "release", "0.12.0")
    rn = invoke(native, "release", "0.12.0", expected=1)
    assert ro.returncode != 0 and rn.returncode == 1
    assert not (oracle / "bones/archive/releases/rotkeeper-0.12.0.zip").exists()
    assert not (native / "bones/archive/releases/rotkeeper-0.12.0.zip").exists()
    for site in (oracle, native):
        (site / f"{rc_utils}.bak").rename(site / rc_utils)

    for rel in ["bones/secret.pem", "home/content/.env"]:
        for site in (oracle, native):
            write_fixture_file(site / rel, "secret\n")
        ro = ref_run(oracle, "release", "0.12.0")
        rn = invoke(native, "release", "0.12.0", expected=1)
        assert ro.returncode != 0 and rn.returncode == 1
        assert not (oracle / "bones/archive/releases/rotkeeper-0.12.0.zip").exists()
        assert not (native / "bones/archive/releases/rotkeeper-0.12.0.zip").exists()
        for site in (oracle, native):
            (site / rel).unlink()

    for site in (oracle, native):
        write_fixture_file(site / "unexpected.txt", "x\n")
    ro = ref_run(oracle, "release", "0.12.0")
    rn = invoke(native, "release", "0.12.0", expected=1)
    assert ro.returncode != 0 and rn.returncode == 1
    assert not (oracle / "bones/archive/releases/rotkeeper-0.12.0.zip").exists()
    assert not (native / "bones/archive/releases/rotkeeper-0.12.0.zip").exists()
    for site in (oracle, native):
        (site / "unexpected.txt").unlink()

    for style, output_rel, content_rel, assets_rel in [
        ("busy", "output", "home/content", "assets"),
        ("sterile", "dist", "src/content", "src/assets"),
    ]:
        o2, n2 = root / f"release-diff-{style}-oracle", root / f"release-diff-{style}-native"
        for site in (o2, n2):
            export(site)
            convert_layout(site, style)
            add_release_fixture(site, output_rel, content_rel, assets_rel)
        ro = ref_run(o2, "release", "0.11.0")
        rn = invoke(n2, "release", "0.11.0")
        assert ro.returncode == rn.returncode == 0, (style, ro.stdout, ro.stderr, rn.stderr)
        lo = zip_logical(o2 / "bones/archive/releases/rotkeeper-0.11.0.zip")
        ln = zip_logical(n2 / "bones/archive/releases/rotkeeper-0.11.0.zip")
        assert sorted(lo) == sorted(ln), style
        for key in lo:
            assert lo[key] == ln[key], (style, key)
        assert f"rotkeeper/{output_rel}/" not in lo
        assert f"rotkeeper/{content_rel}/messages/" not in lo
    print("release differential fixture passed")


def bump_differential_fixture(root):
    oracle, native = root / "bump-diff-oracle", root / "bump-diff-native"
    for site in (oracle, native):
        export(site)

    def compare_files(label, content_rel="home/content"):
        for rel in ["bones/config/version", "CHANGELOG.md", f"{content_rel}/docs/road-to-bones/index.md"]:
            a = normalize_bump_text((oracle / rel).read_text())
            b = normalize_bump_text((native / rel).read_text())
            assert a == b, (label, rel, a, b)

    for args in [
        ("bump", "--patch", "-m", "Test patch"),
        ("bump", "--minor", "-m", "Test minor"),
        ("bump", "--major", "-m", "Test major"),
        ("bump", "--to", "2.3.4", "-m", "Explicit"),
    ]:
        ro = ref_run(oracle, *args)
        rn = invoke(native, *args)
        assert ro.returncode == rn.returncode == 0, (args, ro.stdout, ro.stderr, rn.stderr)
        compare_files(args)

    def payload_snapshot(site):
        return {k: v for k, v in snapshot(site).items() if not k.startswith("bones/logs/")}
    for site in (oracle, native):
        before = payload_snapshot(site)
        result = ref_run(site, "bump", "--patch", "-m", "Dry", "--dry-run") if site is oracle else invoke(site, "bump", "--patch", "-m", "Dry", "--dry-run")
        assert result.returncode == 0
        assert payload_snapshot(site) == before
        assert "Would inject into roadmap" in result.stdout
        assert "Would prepend to CHANGELOG.md" in result.stdout
        assert "Would write" in result.stdout
        assert "Would commit changes with message: bump:" in result.stdout

    io, in_ = root / "bump-diff-invalid-oracle", root / "bump-diff-invalid-native"
    for site in (io, in_):
        export(site)
    invalid_cases = [
        (("bump", "--patch"), "No update message"),
        (("bump", "-m", "msg"), "Specify exactly one"),
        (("bump", "--patch", "--minor", "-m", "msg"), "Specify exactly one"),
        (("bump", "--to", "1.2", "-m", "msg"), "--to requires a semver-style version"),
        (("bump", "--to", "1.2.3-beta", "-m", "msg"), "--to requires a semver-style version"),
        (("bump", "--to", "0.10.0", "-m", "msg"), "equals current version"),
        (("bump", "--bogus", "-m", "msg"), "Unknown flag"),
        (("bump", "--to"), "--to requires an argument"),
        (("bump", "--patch", "-m"), "--message requires an argument"),
    ]
    for args, needle in invalid_cases:
        before = payload_snapshot(io)
        ro = ref_run(io, *args)
        rn = invoke(in_, *args, expected=1)
        assert ro.returncode != 0 and rn.returncode == 1, args
        assert needle in rn.stderr, (args, rn.stderr)
        assert payload_snapshot(io) == before, args
        assert payload_snapshot(in_) == before, args

    for label, mutate, args, needle in [
        ("no anchor", lambda s: (s / "home/content/docs/road-to-bones/index.md").write_text(
            (s / "home/content/docs/road-to-bones/index.md").read_text().replace("<!-- LIVING_BUILDLOG_START -->", "<!-- NOPE -->")),
         ("bump", "--patch", "-m", "No anchor"), "Living Buildlog anchor"),
        ("no header", lambda s: (s / "CHANGELOG.md").write_text("# Changelog\n"),
         ("bump", "--patch", "-m", "No header"), "CHANGELOG release header"),
        ("bad current", lambda s: (s / "bones/config/version").write_text("not-semver\n"),
         ("bump", "--patch", "-m", "Bad"), "Canonical version file"),
    ]:
        o2, n2 = root / f"bump-diff-{label.replace(' ', '-')}-oracle", root / f"bump-diff-{label.replace(' ', '-')}-native"
        for site in (o2, n2):
            export(site)
            mutate(site)
        before_o, before_n = payload_snapshot(o2), payload_snapshot(n2)
        ro = ref_run(o2, *args)
        rn = invoke(n2, *args, expected=1)
        assert ro.returncode != 0 and rn.returncode == 1, label
        assert needle in rn.stderr, (label, rn.stderr)
        assert payload_snapshot(o2) == before_o, label
        assert payload_snapshot(n2) == before_n, label

    mo, mn = root / "bump-diff-missing-oracle", root / "bump-diff-missing-native"
    for site in (mo, mn):
        export(site)
        (site / "home/content/docs/road-to-bones/index.md").unlink()
        (site / "CHANGELOG.md").unlink()
    ro = ref_run(mo, "bump", "--patch", "-m", "Missing")
    rn = invoke(mn, "bump", "--patch", "-m", "Missing")
    assert ro.returncode == rn.returncode == 0
    assert (mo / "bones/config/version").read_text() == (mn / "bones/config/version").read_text() == "0.10.1\n"
    assert not (mo / "CHANGELOG.md").exists() and not (mn / "CHANGELOG.md").exists()
    assert not (mo / "home/content/docs/road-to-bones/index.md").exists()
    assert not (mn / "home/content/docs/road-to-bones/index.md").exists()

    for style, content_rel in [("busy", "home/content"), ("sterile", "src/content")]:
        o2, n2 = root / f"bump-diff-{style}-oracle", root / f"bump-diff-{style}-native"
        for site in (o2, n2):
            export(site)
            convert_layout(site, style)
        ro = ref_run(o2, "bump", "--patch", "-m", "Layout")
        rn = invoke(n2, "bump", "--patch", "-m", "Layout")
        assert ro.returncode == rn.returncode == 0, style
        for rel in ["bones/config/version", "CHANGELOG.md", f"{content_rel}/docs/road-to-bones/index.md"]:
            a = normalize_bump_text((o2 / rel).read_text())
            b = normalize_bump_text((n2 / rel).read_text())
            assert a == b, (style, rel, a, b)
    print("bump differential fixture passed")



def docs_site(root, name):
    site = root / name
    for rel in ["bones/config", "bones/templates", "bones/scripts", "bones/meta",
                "bones/reports", "bones/book-reports", "home/content/docs", "home/content/help",
                "home/assets", "output"]:
        (site / rel).mkdir(parents=True, exist_ok=True)
    write_fixture_file(site / "bones/config/rotkeeper.yaml",
                       "layout_style: crypt\nmarkdown_extensions: [comments]\ndefault_template: theme-test.html\n")
    write_fixture_file(site / "bones/config/version", "0.10.0\n")
    write_fixture_file(site / "bones/templates/theme-test.html", "<title>$title$</title>$body$ $assets_root$\n")
    write_fixture_file(site / "bones/templates/theme-other.html", "<title>$title$</title>$body$ $description$\n")
    write_fixture_file(site / "bones/templates/plain.html", "<title>$title$</title>$body$\n")
    write_fixture_file(site / "home/content/docs/index.md",
                       "---\ntitle: Docs\n---\n# Docs\n\n<!-- DIP-COMMAND-INDEX-START -->\nold row\n<!-- DIP-COMMAND-INDEX-END -->\n")
    write_fixture_file(site / "home/content/help/index.md", "---\ntitle: Help\n---\n# Help\n")
    write_fixture_file(site / "home/content/index.md", "---\ntitle: Home\n---\n# Home\n")
    write_fixture_file(site / "home/assets/a.txt", "alpha\n")
    write_fixture_file(site / "CHANGELOG.md",
                       "## [0.10.0] - 2026-01-01\n\n- Added rc-alpha.sh support.\n\n## [0.9.0] - 2025-01-01\n\n- Other change.\n")
    write_fixture_file(site / "rotkeeper.sh",
        "#!/usr/bin/env bash\n# @HELP\n# rotkeeper.sh — Rotkeeper CLI v{VERSION}\n#\n# Commands:\n#   alpha       Run alpha ritual\n#\n# @END-HELP\ncase \"$command\" in\n  alpha)\n    bash \"$BONES/rc-alpha.sh\" \"$@\"\n    ;;\nesac\n", 0o755)
    write_fixture_file(site / "bones/scripts/rc-alpha.sh",
        "#!/usr/bin/env bash\n"
        "# Purpose: Alpha ritual for testing.\n"
        "# Env assumptions: reads ALPHA_DIR.\n"
        "# CWD assumptions: none.\n"
        "# Input/Output contracts: reads input and writes output.\n"
        "# @HELP\n"
        "# rc-alpha.sh — Alpha ritual v{VERSION}\n"
        "#\n"
        "# Usage:\n"
        "#   bash rotkeeper.sh alpha [options]\n"
        "#\n"
        "# Options:\n"
        "#   --dry-run      Preview alpha\n"
        "#   --verbose      Verbose alpha\n"
        "#\n"
        "# Examples:\n"
        "#   bash rotkeeper.sh alpha\n"
        "#\n"
        "# Exit codes:\n"
        "#   0    Success\n"
        "# @END-HELP\n"
        "# SIDE EFFECT (write): writes the alpha output file\n"
        "#   and keeps a backup\n"
        "echo hi > \"$OUT_FILE\"\n"
        "cp \"$SRC_FILE\" \"$DST_FILE\"\n", 0o755)
    write_fixture_file(site / "bones/scripts/rc-beta.sh",
        "#!/usr/bin/env bash\n# no help block here\n# --dry-run --verbose\n", 0o755)
    write_fixture_file(site / "bones/meta/bones/scripts/rc-alpha.soul.md",
        "---\ntitle: rc-alpha\n---\nAlpha sidecar prose.\n")
    write_fixture_file(site / "bones/meta/orphan.soul.md", "---\ntitle: orphan\n---\nOrphan prose.\n")
    return site


def book_fixture(root):
    site = docs_site(root, "book-site")
    before = snapshot(site)
    dry = invoke(site, "book", "--all", "--dry-run")
    assert snapshot(site) == before
    assert "Would generate all binders" in dry.stdout
    invoke(site, "book", "--all")
    reports = site / "bones/book-reports"
    expected = ["collapsed-content.yaml", "rotkeeper-configbook.md", "rotkeeper-contentbook.md",
                "rotkeeper-contentmeta.yaml", "rotkeeper-docbook-clean.md", "rotkeeper-docbook.md",
                "rotkeeper-files.md", "rotkeeper-scriptbook-full.md"]
    assert sorted(p.name for p in reports.iterdir()) == expected
    assert "rc-alpha.sh" in (reports / "rotkeeper-scriptbook-full.md").read_text()
    assert "rotkeeper.sh" in (reports / "rotkeeper-scriptbook-full.md").read_text()
    assert "home/content/docs/index.md" in (reports / "rotkeeper-docbook.md").read_text()
    assert "# Docs" in (reports / "rotkeeper-docbook-clean.md").read_text()
    assert "rotkeeper.yaml" in (reports / "rotkeeper-configbook.md").read_text()
    assert "theme-test.html" in (reports / "rotkeeper-configbook.md").read_text()
    assert "home/content/docs/index.md" in (reports / "rotkeeper-contentbook.md").read_text()
    assert "- path: home/content/docs/index.md" in (reports / "rotkeeper-contentmeta.yaml").read_text()
    assert "- home/content/docs/index.md" in (reports / "rotkeeper-files.md").read_text()
    assert "- filename: rotkeeper-docbook.md" in (reports / "collapsed-content.yaml").read_text()
    for mode in ["--fsbook", "--docbook", "--docbook-clean", "--scriptbook-full", "--configbook",
                 "--contentbook", "--contentmeta", "--collapse"]:
        invoke(site, "book", mode)
    assert "Unknown option" in invoke(site, "book", "--bogus", expected=1).stderr
    big = site / "home/content/docs/big.md"
    big.write_text("x" * 5_300_000)
    assert "massive (>5MB)" in invoke(site, "book", "--fsbook", expected=1).stderr
    invoke(site, "book", "--fsbook", "--force-bind")
    big.unlink()
    target = site / "bones/book-reports/rotkeeper-files.md"
    target.unlink()
    target.symlink_to(Path("/tmp"))
    result = invoke(site, "book", "--fsbook", expected=3)
    assert "Boundary violation" in result.stderr
    print("book fixture passed")


def autopsy_fixture(root):
    site = docs_site(root, "autopsy-site")
    write_fixture_file(site / "bones/scripts/rc-assets.sh",
        "#!/usr/bin/env bash\n"
        "# Purpose: Alpha ritual for testing.\n"
        "# Env assumptions: reads ALPHA_DIR.\n"
        "# CWD assumptions: none.\n"
        "# Input/Output contracts: reads input and writes output.\n"
        "# @HELP\n"
        "# rc-assets.sh — Alpha ritual v{VERSION}\n"
        "#\n"
        "# Usage:\n"
        "#   bash rotkeeper.sh assets [options]\n"
        "#\n"
        "# Options:\n"
        "#   --dry-run      Preview alpha\n"
        "#   --verbose      Verbose alpha\n"
        "#\n"
        "# Examples:\n"
        "#   bash rotkeeper.sh assets\n"
        "#\n"
        "# Exit codes:\n"
        "#   0    Success\n"
        "# @END-HELP\n"
        "# SIDE EFFECT (write): writes the alpha output file\n"
        "#   and keeps a backup\n"
        "echo hi > $OUT_FILE\n"
        "cp \"$SRC_FILE\" \"$DST_FILE\"\n", 0o755)
    write_fixture_file(site / "bones/scripts/rc-env.sh",
        "#!/usr/bin/env bash\n# no help block here\n# --dry-run --verbose\n", 0o755)
    write_fixture_file(site / "bones/scripts/rc-rogue.sh", "#!/usr/bin/env bash\n# @HELP\n# rogue\n# @END-HELP\n", 0o755)
    before = snapshot(site)
    dry = invoke(site, "autopsy", "--all", "--dry-run")
    assert snapshot(site) == before
    assert "Would generate help report" in dry.stdout
    invoke(site, "autopsy", "--all")
    help_md = (site / "bones/reports/autopsy-help.md").read_text()
    assert "## rc-assets.sh" in help_md and "bash rotkeeper.sh assets [options]" in help_md
    assert "## rc-env.sh" in help_md and "--dry-run" in help_md
    assert "## rc-rogue.sh" not in help_md
    outputs = (site / "bones/reports/autopsy-outputs.md").read_text()
    assert "## rc-assets.sh" in outputs
    assert "OUT_FILE" in outputs and "SRC_FILE" in outputs
    (site / "bones/reports/autopsy-outputs.md").unlink()
    invoke(site, "autopsy", "--help-report")
    assert (site / "bones/reports/autopsy-help.md").exists()
    assert not (site / "bones/reports/autopsy-outputs.md").exists()
    invoke(site, "autopsy", "--output-report")
    assert (site / "bones/reports/autopsy-outputs.md").exists()
    print("autopsy fixture passed")


def showcase_fixture(root):
    site = docs_site(root, "showcase-site")
    write_fixture_file(site / "bones/templates/theme-alpha.html", "<title>$title$</title>$body$ $description$ $custom$\n")
    write_fixture_file(site / "bones/templates/theme-beta.html", "<title>$title$</title>$body$ $description$\n")
    before = snapshot(site)
    dry = invoke(site, "showcase", "--dry-run")
    assert snapshot(site) == before
    assert "Would scaffold showcase page" in dry.stdout
    invoke(site, "showcase")
    sc = site / "home/content/showcase"
    names = sorted(p.name for p in sc.iterdir())
    assert names == ["index.md", "showcase-alpha.md", "showcase-beta.md", "showcase-other.md", "showcase-plain.md", "showcase-test.md"]
    alpha = (sc / "showcase-alpha.md").read_text()
    beta = (sc / "showcase-beta.md").read_text()
    assert 'title: "Showcase — alpha"' in alpha and 'template: "theme-alpha.html"' in alpha
    assert 'custom: "Dummy value for custom"' in alpha
    assert "description:" not in alpha
    assert 'description: "Programmatic description for beta"' in beta
    assert "5 themes" in (sc / "index.md").read_text()
    assert "Theme Gallery" in (site / "output/showcase/index.html").read_text()
    (site / "bones/templates/theme-empty.html").write_text("")
    result = invoke(site, "showcase", expected=1)
    assert "empty or missing" in result.stderr
    print("showcase fixture passed")


def dip_fixture(root):
    site = docs_site(root, "dip-site")
    write_fixture_file(site / "bones/config/dip-whitelist.txt",
                       "home/content/docs/whitelisted.md\nexempt: old/exempt.txt | Explicit test exemption\n")
    write_fixture_file(site / "notes.txt", "notes core\n")
    write_fixture_file(site / "placeholder.txt", "placeholder core\n")
    write_fixture_file(site / "collide", "one\n")
    write_fixture_file(site / "collide.txt", "two\n")
    write_fixture_file(site / "home/content/docs/notes.md",
        "---\ntarget_file: notes.txt\ndate: \"2026-01-01T00:00:00Z\"\ntemplate: rotkeeper-doc.html\nstatus: active\n---\n\n# notes\n\nAuthored prose.\n\n## Reads and writes\n<!-- DIP-ENV-EXTRACTED: 0000-00-00T00:00:00Z -->\nOld env.\n\n## Usage\n<!-- DIP-HELP-EXTRACTED: 0000-00-00T00:00:00Z -->\nOld help.\n\n## History\n<!-- DIP-HISTORY-EXTRACTED: 0000-00-00T00:00:00Z -->\nOld history.\n\n## Notes\n<!-- DIP-SOUL-EXTRACTED: 0000-00-00T00:00:00Z -->\nOld notes.\n")
    write_fixture_file(site / "bones/meta/notes.soul.md", "---\ntitle: notes\n---\nAuthored sidecar notes.\n")
    write_fixture_file(site / "home/content/docs/placeholder.md",
        "---\ntarget_file: placeholder.txt\ndate: \"2026-01-01T00:00:00Z\"\ntemplate: rotkeeper-doc.html\nstatus: stub\nversion: 0.1.0\nauthor: Rotkeeper DIP\nproject: Rotkeeper\n---\n\n# placeholder\n\n## Overview\n<!-- DIP-GENERATED-MARKER: Overview -->\nTODO: fill me\n\n## Usage\n<!-- DIP-HELP-EXTRACTED: 0000-00-00T00:00:00Z -->\nNo CLI.\n\n## Reads and writes\n<!-- DIP-ENV-EXTRACTED: 0000-00-00T00:00:00Z -->\nNo env.\n\n## History\n<!-- DIP-HISTORY-EXTRACTED: 0000-00-00T00:00:00Z -->\nNo history.\n\n## Notes\n<!-- DIP-SOUL-EXTRACTED: 0000-00-00T00:00:00Z -->\nNo notes.\n")
    write_fixture_file(site / "bones/meta/placeholder.soul.md", "---\ntitle: placeholder\n---\nSidecar prose for placeholder.\n")
    write_fixture_file(site / "home/content/docs/obsolete.md", "---\ntarget_file: old/thing.txt\n---\n# Obsolete\n")
    write_fixture_file(site / "home/content/docs/whitelisted.md", "---\ntarget_file: old/other.txt\n---\n# Whitelisted\n")
    write_fixture_file(site / "home/content/docs/exempted.md", "---\ntarget_file: old/exempt.txt\n---\n# Exempted\n")
    write_fixture_file(site / "home/content/docs/guide-incomplete.md",
        "---\ntitle: Guide Incomplete\ndoc_type: guide\nreviewed: 2026-01-01\n---\n# Guide\n\nTODO: finish this\n")
    write_fixture_file(site / "home/content/docs/guide-future.md",
        "---\ntitle: Guide Future\ndoc_type: guide\nreviewed: 2099-01-01\n---\n# Future\n\nDone.\n")
    write_fixture_file(site / "home/content/docs/guide-reviewed.md",
        "---\ntitle: Guide Reviewed\ndoc_type: guide\nreviewed: 2026-01-01\n---\n# Reviewed\n\nDone.\n")
    invoke(site, "book", "--fsbook")
    invoke(site, "autopsy", "--all")
    before = snapshot(site)
    dry = invoke(site, "dip", "--dry-run")
    assert snapshot(site) == before
    assert "Would generate DIP matrix" in dry.stdout
    out = invoke(site, "dip", "--json").stdout
    js = json.loads(out[out.find('{\n  "schema"'):out.rfind("\n}") + 2])
    matrix = (site / "home/content/docs/dip-matrix.md").read_text()
    assert "Document Improvement Project Matrix" in matrix
    assert "| `bones/scripts/rc-alpha.sh` | [bones/scripts/rc-alpha.md]" in matrix
    assert "| `Unknown` | [docs/obsolete.md]" not in matrix
    assert "## Authored task guides" in matrix
    assert "| [docs/guide-incomplete.md](../docs/guide-incomplete.md) | 2026-01-01 | Incomplete | 1 |" in matrix
    assert "| [docs/guide-future.md](../docs/guide-future.md) | 2099-01-01 | Needs review | 0 |" in matrix
    assert "| [docs/guide-reviewed.md](../docs/guide-reviewed.md) | 2026-01-01 | Reviewed | 0 |" in matrix
    assert "## Target exemptions" in matrix and "old/exempt.txt" in matrix
    assert "## Orphaned sidecars" in matrix and "bones/meta/orphan.soul.md" in matrix
    assert "## Ownership collisions" in matrix and "collide" in matrix and "collide.txt" in matrix
    assert (site / "home/obsolete/docs/obsolete.md").exists()
    assert not (site / "home/content/docs/obsolete.md").exists()
    assert (site / "home/content/docs/whitelisted.md").exists()
    assert (site / "home/content/docs/exempted.md").exists()
    ref = (site / "home/content/docs/bones/scripts/rc-alpha.md").read_text()
    assert "reference_contract: rotkeeper.command-reference.v1" in ref
    assert "target_file: bones/scripts/rc-alpha.sh" in ref
    assert "description: Alpha ritual for testing." in ref
    assert "## Side effects" in ref and "- **write:** writes the alpha output file" in ref
    assert "  and keeps a backup" in ref
    assert "### [0.10.0] - 2026-01-01" in ref
    assert "Alpha sidecar prose." in ref
    notes = (site / "home/content/docs/notes.md").read_text()
    assert "This file is not a script; no script environment contract applies." in notes
    assert "This file has no command-line interface." in notes
    assert "Authored sidecar notes." in notes
    assert "Authored prose." in notes
    index = (site / "home/content/docs/index.md").read_text()
    assert "| `alpha` | Run alpha ritual | [rc-alpha.sh](bones/scripts/rc-alpha.html) |" in index
    assert "old row" not in index
    assert js["schema"] == "rotkeeper.dip-matrix.v1"
    assert js["ownership_collisions"] and js["ownership_collisions"][0]["claims"] == ["collide", "collide.txt"]
    assert js["obsolete_moved"] == ["obsolete.md"]
    assert js["orphaned_sidecars"] == ["bones/meta/orphan.soul.md"]
    assert js["degraded"] == {"autopsy_report": False, "fsbook_catalog": False, "help_input": False}
    assert any(r["status"] == "Stub" and r["placeholder_count"] == 1 for r in js["rows"])
    before2 = snapshot(site)
    invoke(site, "dip")
    assert snapshot(site) == before2
    print("dip fixture passed")


def dip_git_fixture(root):
    site = root / "dip-git-site"
    for rel in ["bones/config", "bones/meta", "bones/reports", "bones/book-reports",
                "home/content/docs", "home/content/help", "home/assets", "bones/templates"]:
        (site / rel).mkdir(parents=True, exist_ok=True)
    write_fixture_file(site / "bones/config/rotkeeper.yaml",
                       "layout_style: crypt\nmarkdown_extensions: [comments]\ndefault_template: test.html\n")
    write_fixture_file(site / "bones/config/version", "0.10.0\n")
    write_fixture_file(site / "bones/templates/test.html", "<title>$title$</title>$body$\n")
    write_fixture_file(site / "CHANGELOG.md", "## [0.10.0] - 2026-01-01\n\n- notes.txt initial\n")
    write_fixture_file(site / "notes.txt", "notes core\n")
    write_fixture_file(site / "home/content/docs/notes.md",
        "---\ntarget_file: notes.txt\ndate: \"2026-01-01T00:00:00Z\"\ntemplate: rotkeeper-doc.html\nstatus: active\n---\n\n# notes\n\n## Overview\n\nOverview text.\n\n## Usage\n<!-- DIP-HELP-EXTRACTED: 0000-00-00T00:00:00Z -->\nNo CLI.\n\n## Reads and writes\n<!-- DIP-ENV-EXTRACTED: 0000-00-00T00:00:00Z -->\nNo env.\n\n## History\n<!-- DIP-HISTORY-EXTRACTED: 0000-00-00T00:00:00Z -->\nNo history.\n\n## Notes\n<!-- DIP-SOUL-EXTRACTED: 0000-00-00T00:00:00Z -->\nNo notes.\n")
    write_fixture_file(site / "bones/meta/notes.soul.md", "---\ntitle: notes\n---\nNotes prose.\n")
    invoke(site, "book", "--fsbook")
    invoke(site, "autopsy", "--all")
    subprocess.run(["git", "init", "-q"], cwd=site, check=True)
    subprocess.run(["git", "config", "user.name", "Tester"], cwd=site, check=True)
    subprocess.run(["git", "config", "user.email", "tester@example.com"], cwd=site, check=True)
    subprocess.run(["git", "add", "-A"], cwd=site, check=True)
    env = dict(os.environ, GIT_AUTHOR_DATE="2026-01-02T03:04:05+0000", GIT_COMMITTER_DATE="2026-01-02T03:04:05+0000")
    subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=site, env=env, check=True)
    invoke(site, "dip")
    matrix = (site / "home/content/docs/dip-matrix.md").read_text()
    assert "| `notes.txt` | [notes.md](notes.md) | 2026-01-02 | 2026-01-02 | OK | 0 |" in matrix
    assert "**Staleness:**" in matrix
    out = invoke(site, "dip", "--json").stdout
    js = json.loads(out[out.find('{\n  "schema"'):out.rfind("\n}") + 2])
    assert js["staleness"]["git_history"] == "complete"
    subprocess.run(["git", "add", "-A"], cwd=site, check=True)
    env1b = dict(os.environ, GIT_AUTHOR_DATE="2026-01-03T04:05:06+0000", GIT_COMMITTER_DATE="2026-01-03T04:05:06+0000")
    subprocess.run(["git", "commit", "-q", "-m", "dip output"], cwd=site, env=env1b, check=True)
    write_fixture_file(site / "notes.txt", "notes core changed\n")
    subprocess.run(["git", "add", "notes.txt"], cwd=site, check=True)
    env2 = dict(os.environ, GIT_AUTHOR_DATE="2026-02-03T04:05:06+0000", GIT_COMMITTER_DATE="2026-02-03T04:05:06+0000")
    subprocess.run(["git", "commit", "-q", "-m", "change"], cwd=site, env=env2, check=True)
    invoke(site, "dip")
    matrix = (site / "home/content/docs/dip-matrix.md").read_text()
    assert "| `notes.txt` | [notes.md](notes.md) | 2026-02-03 | 2026-01-03 | Stale | 0 |" in matrix
    assert "stale docs: 1" in matrix
    shallow = root / "dip-git-shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{site}", str(shallow)], check=True)
    for rel in ["bones/reports", "bones/book-reports", "home/content/help", "home/assets"]:
        (shallow / rel).mkdir(parents=True, exist_ok=True)
    invoke(shallow, "book", "--fsbook")
    invoke(shallow, "autopsy", "--all")
    invoke(shallow, "dip")
    smatrix = (shallow / "home/content/docs/dip-matrix.md").read_text()
    assert "**Staleness:** unknown" in smatrix
    sout = invoke(shallow, "dip", "--json").stdout
    sjs = json.loads(sout[sout.find('{\n  "schema"'):sout.rfind("\n}") + 2])
    assert sjs["staleness"]["git_history"] == "shallow"
    print("dip git fixture passed")


def normalize_docs_tree(root):
    out = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if rel.startswith("bones/logs") or rel.startswith("bones/tmp") or rel.startswith(".git"):
            continue
        if p.is_file():
            t = p.read_text(errors="replace")
            t = re.sub(r"::[0-9a-f]{8} -->", "::SUFFIX -->", t)
            t = re.sub(r'generated: ".*"', 'generated: "X"', t)
            t = re.sub(r"generated: \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", "generated: X", t)
            t = re.sub(r'^date: ".*"$', "date: X", t, flags=re.M)
            t = re.sub(r"<!-- DIP-[A-Z-]+-EXTRACTED: [^>]+ -->", "<!-- DIP-MARKER -->", t)
            t = t.replace(str(root.resolve()), "<ROOT>").replace(str(root), "<ROOT>")
            out[rel] = t
    return out


def docs_commands_differential_fixture(root):
    oracle = root / "docs-oracle"
    native = root / "docs-native"
    export(oracle)
    export(native)
    for args in [("book", "--all"), ("autopsy", "--all"), ("showcase",), ("dip",)]:
        ref = ref_run(oracle, *args)
        nat = invoke(native, *args)
        assert ref.returncode == nat.returncode == 0, (args, ref.stderr, nat.stderr)
        if args[0] == "dip":
            assert ref.stdout.strip().splitlines()[-1] == nat.stdout.strip().splitlines()[-1]
    a = normalize_docs_tree(oracle)
    b = normalize_docs_tree(native)
    assert sorted(a) == sorted(b), (set(a) ^ set(b))
    for rel in sorted(a):
        assert a[rel] == b[rel], rel
    ref_json = ref_run(oracle, "dip", "--json").stdout
    nat_json = invoke(native, "dip", "--json").stdout
    def extract(t):
        return t[t.find('{\n  "schema"'):t.rfind("\n}") + 2]
    ja = re.sub(r'"generated_at": "[^"]+"', '"generated_at": "X"', extract(ref_json))
    jb = re.sub(r'"generated_at": "[^"]+"', '"generated_at": "X"', extract(nat_json))
    assert ja == jb
    print("docs commands differential fixture: book, autopsy, showcase and dip match the reference")


def write_harness_site(site):
    for rel in ["bones/config", "bones/meta", "bones/scripts", "bones/reports", "bones/archive",
                "bones/logs", "bones/tmp", "bones/book-reports", "home/content/docs/road-to-bones",
                "home/content/help", "home/content/field-station", "bones/templates",
                "home/assets/css", "home/assets/nested"]:
        (site / rel).mkdir(parents=True, exist_ok=True)
    write_fixture_file(site / "bones/config/rotkeeper.yaml",
        "project: \"Test Tomb\"\nauthor: \"Test Necromancer\"\ntitle: \"Test Tomb\"\n"
        "layout_style: crypt\ninput_format: markdown\nrender_profile: html\n"
        "markdown_extensions: [comments, highlights, callouts]\n"
        "default_template: theme-test.html\n"
        "theme_registry:\n  default: theme-test.html\n  test: theme-test.html\n  fieldnotes: theme-fieldnotes.html\n"
        "navigation:\n  label: \"Primary Navigation\"\n  items:\n"
        "    - label: \"Home\"\n      target: \"index.html\"\n"
        "    - label: \"Docs\"\n      target: \"docs/index.html\"\n")
    write_fixture_file(site / "bones/config/version", "0.10.0\n")
    write_fixture_file(site / "CHANGELOG.md", "# Changelog\n\n## [0.10.0] - 2026-01-01\n\n- Initial\n")
    write_fixture_file(site / "home/content/docs/road-to-bones/index.md",
        "# Road to Bones\n\n<!-- LIVING_BUILDLOG_START -->\n* `v0.10.0` - (2026-01-01 00:00) - Initial\n")
    template = ("<!doctype html>\n<html>\n<head>\n<meta charset=\"utf-8\">\n<title>$title$</title>\n"
                "<link rel=\"stylesheet\" href=\"$assets_root$css/theme-test.css\">\n</head>\n"
                "<body class=\"rk-page\">\n<site-nav></site-nav>\n<h1>$title$</h1>\n$body$\n</body>\n</html>\n")
    write_fixture_file(site / "bones/templates/theme-test.html", template)
    write_fixture_file(site / "bones/templates/theme-fieldnotes.html",
                       template.replace("theme-test.css", "theme-fieldnotes.css"))
    css = (":root { --bg: #ffffff; --text: #000000; --muted: #000000; --accent: #000000; "
           "--code-bg: #000000; --code-text: #ffffff; --surface: #f0f0f0; }\n"
           ".btn:focus { outline: 2px solid #000; }\ntable { overflow-x: auto; } pre { overflow-x: auto; }\n")
    write_fixture_file(site / "home/assets/css/theme-test.css", css)
    write_fixture_file(site / "home/assets/css/theme-fieldnotes.css", css)
    write_fixture_file(site / "home/content/index.md", "---\ntitle: Test Tomb\n---\n# Test Tomb\n\nWelcome.\n")
    write_fixture_file(site / "home/content/guide.md",
        "---\ntitle: Guide\n---\n# Guide\n\n<a id=\"section-1\"></a>\n<a id=\"fragment\"></a>\n## Section 1\n\nBack to [Home](index.md).\n")
    write_fixture_file(site / "home/content/docs/index.md",
        "---\ntitle: Docs\n---\n# Docs\n\nSee [Guide](guide.md).\n")
    write_fixture_file(site / "home/content/docs/guide.md",
        "---\ntitle: Docs Guide\n---\n# Docs Guide\n\n<a id=\"details\"></a>\n## Details\n\nSee [Docs](index.md) and [Help](../help/index.md).\n")
    write_fixture_file(site / "home/content/help/index.md",
        "---\ntitle: Help\n---\n# Help\n\nSee [Docs](../docs/index.md).\n")
    write_fixture_file(site / "home/content/field-station/index.md",
        "---\ntitle: The Field Station\ntemplate: theme-fieldnotes.html\n---\n## A little closer\n\n"
        "<ol><li><a href=\"edges.html\">Edges</a></li></ol>\n\n> Quote.\n")
    write_fixture_file(site / "home/content/field-station/edges.md",
        "---\ntitle: Edges\ntemplate: theme-fieldnotes.html\n---\n## Edges\n\n> Quote.\n\n1. one\n2. two\n")
    write_fixture_file(site / "home/content/field-station/rain.md",
        "---\ntitle: Rain\ntemplate: theme-fieldnotes.html\n---\n## Rain\n\n| A | B |\n|---|---|\n| 1 | 2 |\n")
    write_fixture_file(site / "home/content/field-station/notebook.md",
        "---\ntitle: Notebook\ntemplate: theme-fieldnotes.html\n---\n## Notebook\n\n```text\ncode\n```\n")
    write_fixture_file(site / "home/content/field-station/about.md",
        "---\ntitle: About\ntemplate: theme-fieldnotes.html\n---\n## About\n\nText.\n")
    write_fixture_file(site / "bones/meta/index.soul.md", "---\ntitle: 'A & B'\n---\n")
    write_fixture_file(site / "rotkeeper.sh", "#!/usr/bin/env bash\necho rotkeeper\n", 0o755)
    write_fixture_file(site / "bones/scripts/rc-utils.sh", "# rc-utils\n")
    write_fixture_file(site / "bones/asset-manifest.yaml", "# assets: []\n")


def harness_fixture(root):
    site = root / "harness-site"
    write_harness_site(site)
    before = snapshot(site)
    dry_test = invoke(site, "test", "--dry-run")
    dry_smoke = invoke(site, "smoke", "--dry-run")
    assert dry_test.stdout == dry_smoke.stdout
    assert snapshot(site) == before
    assert len(dry_test.stdout.strip().splitlines()) == 7
    assert "Regression tests for legacy rituals" in dry_test.stdout
    for cmd in ["ingest", "sync-inbox", "cleanup", "reseed"]:
        assert f"Command '{cmd}' correctly triggered deprecation error" in dry_test.stdout
    assert "Layout" not in dry_test.stdout and "Site gates" not in dry_test.stdout and "Command contract" not in dry_test.stdout

    site_test = invoke(site, "test", "--site")
    site_smoke = invoke(site, "smoke", "--site")
    assert site_test.stdout == site_smoke.stdout
    assert "Site gates passed on disposable export" in site_test.stdout
    assert snapshot(site) == before
    assert not (site / "output").exists()

    docs = site / "home/content/docs/index.md"
    docs_orig = docs.read_text()
    docs.write_text(docs_orig + "\n[Broken](missing.md)\n")
    bad = invoke(site, "test", "--site", expected=171)
    assert "Gate links failed" in bad.stdout
    docs.write_text(docs_orig)
    invoke(site, "test", "--site")

    textile = site / "home/content/extra.textile"
    textile.write_text("h1. Extra\n")
    invoke(site, "test", "--site")
    textile.unlink()
    cook = site / "home/content/extra.cook"
    cook.write_text(">> recipe: Test\n")
    unsupported = invoke(site, "test", "--site", expected=1)
    assert "[UNSUPPORTED] non-Markdown sources" in unsupported.stdout
    cook.unlink()

    empty = root / "harness-empty"
    empty.mkdir()
    result = invoke(empty, "test", "--site", expected=1)
    assert "no Rotkeeper site found" in result.stderr
    result = invoke(site, "test", "--site", "--dry-run", expected=1)
    assert "Use --site without other flags." in result.stderr
    result = invoke(site, "test", "--bogus", expected=1)
    assert "Unknown option: --bogus" in result.stderr

    for cmd in ["test", "smoke"]:
        help_out = invoke(site, cmd, "--help").stdout
        assert "Integration test harness matrix" in help_out
        ver_out = invoke(site, cmd, "--version").stdout
        assert re.search(r"v\d+\.\d+\.\d+", ver_out)

    full_test = invoke(root, "test")
    full_smoke = invoke(root, "smoke")
    assert full_test.stdout == full_smoke.stdout
    out = full_test.stdout
    for marker in [
        "--- Layout crypt ---", "--- Layout busy ---", "--- Layout sterile ---",
        "--- Site gates (crypt) ---", "--- Site gates (busy) ---", "--- Site gates (sterile) ---",
        "[DEFERRED] init and new", "[DEFERRED] scan and glue",
        "[UNSUPPORTED] Oliver adapter contract probes", "[UNSUPPORTED] Git probes",
        "✓ book --help exits 0 with output", "✓ dip --help exits 0 with output",
        "✓ autopsy --help exits 0 with output", "✓ showcase --help exits 0 with output",
        "Passed:", "failed: 0", "3/3 layouts",
    ]:
        assert marker in out, marker
    assert "[DEFERRED] book, dip, autopsy, showcase" not in out
    assert "[UNSUPPORTED] DIP matrix, command index, sidecar and guide gates" in out
    assert "[UNSUPPORTED] DIP negative regressions" in out
    assert "✗" not in out and "FAIL:" not in out
    site_out = invoke(site, "test", "--site").stdout
    for marker in [
        "✓ site book --fsbook succeeds", "✓ site autopsy --all succeeds",
        "✓ site showcase --dry-run succeeds", "✓ site dip --dry-run succeeds",
        "✓ Site gates passed on disposable export",
    ]:
        assert marker in site_out, marker
    assert "✗" not in site_out and "FAIL:" not in site_out
    print("test and smoke harness fixture passed")


XHTML_TEMPLATE = "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<html xmlns=\"http://www.w3.org/1999/xhtml\">\n<head><title>$title$</title></head>\n<body>\n$body$\n</body>\n</html>\n"
HTML_TEMPLATE = "<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\"><title>$title$</title></head><body>$body$</body></html>\n"


def xhtml_config(profile="html", default="h.html", extra=""):
    return ("project: Probe\nlayout_style: crypt\ninput_format: markdown\n"
            f"render_profile: {profile}\nmarkdown_extensions: [comments, highlights, callouts]\n"
            f"default_template: {default}\n" + extra)


def assert_well_formed_xml(path):
    import xml.etree.ElementTree as ET
    data = path.read_bytes()
    ET.fromstring(data)
    if shutil.which("xmllint"):
        subprocess.run(["xmllint", "--noout", str(path)], check=True, capture_output=True)
    return data


def xhtml_fixture(root):
    templates = {"h.html": HTML_TEMPLATE, "x.html": XHTML_TEMPLATE}
    rich = ("---\ntitle: \"XHTML & Page\"\ntemplate: x.html\nrender_profile: xhtml\n---\n"
            "# XHTML Page\n\nText & more with **bold**, *em*, `code`, [link](index.md), and <https://example.com>.\n\n"
            "---\n\nline  \nbreak\n\n![alt](i.png)\n\n"
            "| A | B |\n| --- | --- |\n| 1 | 2 |\n\n"
            "- one\n- two\n\n> quote\n\n"
            "> [!note] Callout\n> body\n\n"
            "==highlight== %%private%%\n\n"
            "[angle](<index.md>) and ![<b>alt</b>](i.png)\n")
    site = root / "xhtml-profile"
    write_template_site(site, xhtml_config(), templates, {
        "index.md": "---\ntitle: Home\n---\n# Home\n",
        "xhtml.md": rich,
        "safe.textile": "---\ntitle: Safe Textile\ntemplate: x.html\nrender_profile: xhtml\n---\nh1. Safe\n\nbc. <b>escaped</b>\n",
        "raw.md": "---\ntitle: Raw\ntemplate: x.html\nrender_profile: xhtml\n---\n# Raw\n\n<b>bad</b>\n",
        "raw-block.md": "---\ntitle: Raw Block\ntemplate: x.html\nrender_profile: xhtml\n---\n<div>bad</div>\n",
        "raw-comment.md": "---\ntitle: Raw Comment\ntemplate: x.html\nrender_profile: xhtml\n---\n<!-- bad -->\n",
        "raw-table.md": "---\ntitle: Raw Table\ntemplate: x.html\nrender_profile: xhtml\n---\n| A |\n| - |\n| <b>bad</b> |\n",
        "raw-callout.md": "---\ntitle: Raw Callout\ntemplate: x.html\nrender_profile: xhtml\n---\n> [!note] <b>bad</b>\n> body\n",
        "raw-highlight.md": "---\ntitle: Raw Highlight\ntemplate: x.html\nrender_profile: xhtml\n---\n==<b>bad</b>==\n",
        "raw-pre.textile": "---\ntitle: Raw Pre\ntemplate: x.html\nrender_profile: xhtml\n---\nh1. T\n\npre. <b>bad</b>\n",
        "raw-notextile.textile": "---\ntitle: Raw Notextile\ntemplate: x.html\nrender_profile: xhtml\n---\nh1. T\n\nnotextile. <b>bad</b>\n",
        "raw-eq.textile": "---\ntitle: Raw Eq\ntemplate: x.html\nrender_profile: xhtml\n---\nh1. T\n\n==\n<b>bad</b>\n==\n",
    }, {})
    invoke(site, "render", "--page", "index.md", "--page", "xhtml.md", "--page", "safe.textile")
    xhtml_out = assert_well_formed_xml(site / "output/xhtml.html")
    assert xhtml_out.startswith(b"<?xml version=\"1.0\" encoding=\"UTF-8\"?>")
    assert b'xmlns="http://www.w3.org/1999/xhtml"' in xhtml_out
    assert b"<hr />" in xhtml_out and b"<br />" in xhtml_out and b"<img src=\"i.png\"" in xhtml_out
    assert b"&lt;b&gt;alt&lt;/b&gt;" in xhtml_out
    assert b"private" not in xhtml_out
    assert (site / "output/index.html").read_text().startswith("<!DOCTYPE html>")
    safe = assert_well_formed_xml(site / "output/safe.html")
    assert b"&lt;b&gt;escaped&lt;/b&gt;" in safe
    for page in ["raw.md", "raw-block.md", "raw-comment.md", "raw-table.md", "raw-callout.md", "raw-highlight.md",
                 "raw-pre.textile", "raw-notextile.textile", "raw-eq.textile"]:
        before = snapshot(site)
        result = invoke(site, "render", "--page", page, expected=1)
        assert "RawHtmlNotXmlWellFormed" in result.stderr, page
        assert snapshot(site) == before, page
        assert not (site / "output" / Path(page).with_suffix(".html").name).exists(), page

    clean = root / "xhtml-site"
    write_template_site(clean, xhtml_config("xhtml", "x.html"), templates, {
        "index.md": "---\ntitle: Home\n---\n# Home\n\nText & more.\n\n---\n\nline  \nbreak\n",
        "textile.textile": "---\ntitle: Textile\n---\nh1. Textile\n\nbc. <b>escaped</b>\n",
    }, {})
    assert invoke(clean, "preflight").stdout == "Native preflight: PASS (markdown → xhtml).\n"
    invoke(clean, "render")
    assert_well_formed_xml(clean / "output/index.html")
    assert_well_formed_xml(clean / "output/textile.html")
    assert b'xmlns="http://www.w3.org/1999/xhtml"' in (clean / "output/index.html").read_bytes()
    (clean / "home/content/raw.md").write_text("---\ntitle: Raw\n---\n# Raw\n\n<b>bad</b>\n")
    before_raw = snapshot(clean)
    result = invoke(clean, "render", expected=1)
    assert "RawHtmlNotXmlWellFormed" in result.stderr
    assert snapshot(clean) == before_raw
    (clean / "home/content/raw.md").unlink()
    (clean / "home/content/recipe.cook").write_text(">> recipe: Test\n")
    before_cook = snapshot(clean)
    result = invoke(clean, "render", expected=1)
    assert "recipe.cook: unsupported input (cooklang is not supported by the native renderer)" in result.stderr
    assert snapshot(clean) == before_cook
    assert "1 md/1 textile/1 cook" in invoke(clean, "status", "--short").stdout
    (clean / "home/content/recipe.cook").unlink()
    invoke(clean, "render")
    assert_well_formed_xml(clean / "output/index.html")
    assert_well_formed_xml(clean / "output/textile.html")

    override = root / "xhtml-override"
    write_template_site(override, xhtml_config("xhtml", "x.html"), templates, {
        "index.md": "---\ntitle: Home\n---\n# Home\n",
        "html-page.md": "---\ntitle: HTML Page\ntemplate: h.html\nrender_profile: html\n---\n# HTML Page\n\n<b>raw</b>\n",
    }, {})
    invoke(override, "render")
    assert (override / "output/html-page.html").read_text().startswith("<!DOCTYPE html>")
    assert b"<b>raw</b>" in (override / "output/html-page.html").read_bytes()
    assert_well_formed_xml(override / "output/index.html")

    bad_wrapper = root / "xhtml-bad-wrapper"
    write_template_site(bad_wrapper, xhtml_config("xhtml", "h.html"), templates, {
        "index.md": "---\ntitle: Home\n---\n# Home\n",
    }, {})
    before = snapshot(bad_wrapper)
    result = invoke(bad_wrapper, "render", expected=1)
    assert "XHTML document is not well-formed XML" in result.stderr
    assert snapshot(bad_wrapper) == before
    assert not (bad_wrapper / "output/index.html").exists()

    bad_xml = root / "xhtml-bad-xml"
    write_template_site(bad_xml, xhtml_config("xhtml", "bad.html"), {
        "bad.html": "<?xml version=\"1.0\"?><html xmlns=\"http://www.w3.org/1999/xhtml\"><body><div></span></body></html>\n",
    }, {"index.md": "---\ntitle: Home\n---\n# Home\n"}, {})
    result = invoke(bad_xml, "render", expected=1)
    assert "XHTML document is not well-formed XML" in result.stderr and "mismatched closing tag" in result.stderr
    assert not (bad_xml / "output/index.html").exists()

    bad_ns = root / "xhtml-bad-ns"
    write_template_site(bad_ns, xhtml_config("xhtml", "bad.html"), {
        "bad.html": "<?xml version=\"1.0\"?><x:root><x:child/></x:root>\n",
    }, {"index.md": "---\ntitle: Home\n---\n# Home\n"}, {})
    result = invoke(bad_ns, "render", expected=1)
    assert "XHTML document is not well-formed XML" in result.stderr and "unbound namespace prefix" in result.stderr
    assert not (bad_ns / "output/index.html").exists()

    textile_preflight = root / "xhtml-textile-preflight"
    write_template_site(textile_preflight, xhtml_config("xhtml", "x.html").replace("input_format: markdown", "input_format: textile"), templates, {
        "index.md": "---\ntitle: Home\n---\nh1. Home\n",
    }, {})
    assert invoke(textile_preflight, "preflight").stdout == "Native preflight: PASS (textile → xhtml).\n"
    print("xhtml profile, validation and failure fixture passed")


def xhtml_differential_fixture(root):
    templates = {"h.html": HTML_TEMPLATE, "x.html": XHTML_TEMPLATE}
    rich = ("---\ntitle: \"XHTML & Page\"\ntemplate: x.html\nrender_profile: xhtml\n---\n"
            "# XHTML Page\n\nText & more with **bold**, *em*, `code`, [link](index.md), and <https://example.com>.\n\n"
            "---\n\nline  \nbreak\n\n![alt](i.png)\n\n"
            "| A | B |\n| --- | --- |\n| 1 | 2 |\n\n"
            "- one\n- two\n\n> quote\n\n"
            "> [!note] Callout\n> body\n\n"
            "==highlight== %%private%%\n\n"
            "[angle](<index.md>) and ![<b>alt</b>](i.png)\n")
    pages = {
        "index.md": "---\ntitle: Home\n---\n# Home\n",
        "xhtml.md": rich,
        "textile.textile": "---\ntitle: Textile\ntemplate: x.html\nrender_profile: xhtml\n---\nh1. Textile\n\nbc. <b>escaped</b>\n",
        "html-page.md": "---\ntitle: HTML Page\ntemplate: h.html\nrender_profile: html\n---\n# HTML Page\n\n<b>raw</b>\n",
    }
    for label, config, extra_pages in [
        ("page-profile", xhtml_config("html", "h.html"), pages),
        ("site-profile", xhtml_config("xhtml", "x.html"), {
            "index.md": "---\ntitle: Home\n---\n# Home\n\nText & more.\n\n---\n\nline  \nbreak\n",
            "textile.textile": "---\ntitle: Textile\n---\nh1. Textile\n\nbc. <b>escaped</b>\n",
        }),
    ]:
        oracle, native = root / f"xhtml-{label}-oracle", root / f"xhtml-{label}-native"
        for site in (oracle, native):
            export(site)
            write_template_site(site, config, templates, extra_pages, {})
        subprocess.run(["bash", "rotkeeper.sh", "render"], cwd=oracle, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        invoke(native, "render")
        expected = sorted(p.relative_to(oracle / "output") for p in (oracle / "output").rglob("*.html"))
        actual = sorted(p.relative_to(native / "output") for p in (native / "output").rglob("*.html"))
        assert actual == expected, (label, actual, expected)
        for rel in expected:
            assert (native / "output" / rel).read_bytes() == (oracle / "output" / rel).read_bytes(), (label, rel)
        if "xhtml.html" in [p.name for p in expected]:
            assert_well_formed_xml(native / "output/xhtml.html")
            assert_well_formed_xml(oracle / "output/xhtml.html")
        print(f"xhtml differential fixture {label}: {len(expected)}/{len(expected)} pages match the reference")

    for label, page_name, content in [
        ("markdown-raw", "raw.md", "---\ntitle: Raw\ntemplate: x.html\nrender_profile: xhtml\n---\n# Raw\n\n<b>bad</b>\n"),
        ("textile-pre", "raw.textile", "---\ntitle: Raw\ntemplate: x.html\nrender_profile: xhtml\n---\nh1. T\n\npre. <b>bad</b>\n"),
    ]:
        oracle, native = root / f"xhtml-{label}-oracle", root / f"xhtml-{label}-native"
        for site in (oracle, native):
            export(site)
            write_template_site(site, xhtml_config("html", "h.html"), templates, {
                "index.md": "---\ntitle: Home\n---\n# Home\n",
                page_name: content,
            }, {})
        ro = ref_run(oracle, "render")
        rn = invoke(native, "render", expected=1)
        assert ro.returncode != 0 and rn.returncode != 0
        assert "RawHtmlNotXmlWellFormed" in rn.stderr
        assert "RawHtmlNotXmlWellFormed" in ro.stdout
        assert not (oracle / "output" / Path(page_name).with_suffix(".html").name).exists()
        assert not (native / "output" / Path(page_name).with_suffix(".html").name).exists()
    print("xhtml differential fixture: raw HTML fails closed in both renderers")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="rotkeeper-blood-") as temp:
        layouts(Path(temp))
        print("Three layout fixtures passed")
        assets_fixture(Path(temp))
        ownership_fixture(Path(temp))
        template_fixture(Path(temp))
        status_fixture(Path(temp))
        cooklang_fixture(Path(temp))
        xhtml_fixture(Path(temp))
        markdown_fixture(Path(temp), os.getenv("DIFFERENTIAL") == "1")
        links_a11y_fixture(Path(temp))
        pack_fixture(Path(temp))
        release_fixture(Path(temp))
        bump_fixture(Path(temp))
        book_fixture(Path(temp))
        autopsy_fixture(Path(temp))
        showcase_fixture(Path(temp))
        dip_fixture(Path(temp))
        dip_git_fixture(Path(temp))
        harness_fixture(Path(temp))
        if os.getenv("DIFFERENTIAL") == "1":
            differential(Path(temp))
            assets_layouts(Path(temp))
            ownership_differential_fixture(Path(temp))
            navigation_fixture(Path(temp))
            template_differential_fixture(Path(temp))
            status_differential_fixture(Path(temp))
            links_a11y_differential_fixture(Path(temp))
            pack_differential_fixture(Path(temp))
            release_differential_fixture(Path(temp))
            bump_differential_fixture(Path(temp))
            docs_commands_differential_fixture(Path(temp))
            xhtml_differential_fixture(Path(temp))
