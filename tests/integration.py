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


def invoke(site, *args, expected=0):
    result = subprocess.run([BINARY, *args], cwd=site, env={"PATH": "/nonexistent"},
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
    assert "assets directory not found" in result.stderr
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
    assert "expected an existing Markdown path" in invoke(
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
    (site / "bones/templates/body.html").write_text("$body$")
    (site / "bones/config/rotkeeper.yaml").write_text(
        "default_template: body.html\nmarkdown_extensions: [comments, highlights, callouts]\n")
    reference = {}
    for path in sorted(sources.rglob("*.md")):
        name = path.relative_to(sources)
        raw = path.read_bytes()
        body = raw
        if raw.startswith(b"---\n"):
            _, sep, body = raw[4:].partition(b"\n---\n")
            assert sep, name
        target = content / "bodies" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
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
        Path("home/content/docs/textile-guide.textile"),
        Path("home/content/docs/textile-showcase.textile"),
        Path("home/content/recipes/necromancers-stew.cook"),
        Path("home/content/recipes/gravediggers-pie.cook"),
        Path("home/content/docs/xhtml-profile.md"),
    ]
    for rel in excluded:
        (equiv / rel).unlink()
    old_manifest = (oracle / "bones/asset-manifest.yaml").read_bytes()
    subprocess.run(["bash", "rotkeeper.sh", "render"], cwd=oracle, check=True)
    subprocess.run(["bash", "rotkeeper.sh", "render"], cwd=equiv, check=True)
    sources = native / "home/content"
    bodies(root, sources)
    pages = sorted(p.relative_to(sources) for p in sources.rglob("*.md"))
    assert len(pages) == 133
    xhtml = Path("docs/xhtml-profile.md")
    before = snapshot(native)
    assert "xhtml" in invoke(native, "render", "--page", xhtml, expected=1).stderr
    invoke(native, "render", expected=1)
    assert before == snapshot(native)
    selected = [p for p in pages if p != xhtml]
    invoke(native, "render", *[a for p in selected for a in ("--page", p)])
    targets = {Path("output") / p.with_suffix(".html") for p in selected}
    assert set((native / "bones/manifest.txt").read_text().splitlines()) == set(map(str, targets))
    assert set(map(str, targets)) <= set((oracle / "bones/manifest.txt").read_text().splitlines())
    assert set((equiv / "bones/manifest.txt").read_text().splitlines()) == set(map(str, targets))
    assert {p.relative_to(native) for p in (native / "output").rglob("*.html")} == targets
    assert {p.relative_to(equiv) for p in (equiv / "output").rglob("*.html")} == targets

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
    print(f"{len(equivalent)}/{len(targets)} identical full pages on equivalent source inventory, {len(assets(native))} identical assets")

    identical = {p for p in targets if (native / p).read_bytes() == (oracle / p).read_bytes()}
    different = targets - identical
    for name in ["index", "404", "my-first-page", "field-station/index"]:
        assert Path(f"output/{name}.html") in identical, name
    assert all(p.parts[1] in ("docs", "help") for p in different)
    assert different == {p for p in targets if p.parts[1] == "docs"}
    print(f"full-site coverage: {len(identical)}/{len(targets)} identical pages against the 137-page reference build; {len(different)} docs pages differ because the reference inventory includes 3 excluded docs pages")
    print("Full-site differing pages:", *sorted(str(p) for p in different), sep="\n")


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
    shipped = sorted(p.name for p in (REFERENCE / "bones/templates").glob("*.html")
                     if p.name != "theme-spooky-dark-xhtml.html")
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


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="rotkeeper-blood-") as temp:
        layouts(Path(temp))
        print("Three layout fixtures passed")
        assets_fixture(Path(temp))
        ownership_fixture(Path(temp))
        template_fixture(Path(temp))
        markdown_fixture(Path(temp), os.getenv("DIFFERENTIAL") == "1")
        if os.getenv("DIFFERENTIAL") == "1":
            differential(Path(temp))
            assets_layouts(Path(temp))
            ownership_differential_fixture(Path(temp))
            navigation_fixture(Path(temp))
            template_differential_fixture(Path(temp))
