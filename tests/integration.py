"""Offline test driver only. All site writes are under a fresh temporary root."""
from html.parser import HTMLParser
import hashlib
import json
import os
from pathlib import Path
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
        invoke(site, "render")
        page = site / output / "index.html"
        assert page.read_text() == '<title>A &amp; B</title><p><a href="index.html?q#x">ok</a></p>\n ./assets/'
        assert (site / output / "assets/raw").read_bytes() == bytes(range(256))
        invoke(site, "render")
        assert (site / "bones/manifest.txt").read_text() == f"{output}/index.html\n"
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
        target = content / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        reference[name] = subprocess.check_output(
            ["oliver", "render", "--from", "markdown", "--comments", "--highlights", "--callouts"],
            input=body, cwd=site)
    invoke(site, "render")
    different, links = [], []
    for name, expected in reference.items():
        actual = (site / "output" / name.with_suffix(".html")).read_bytes()
        if actual != expected:
            different.append(name)
        if Targets(actual).links != Targets(expected).links:
            links.append(name)
    print(f"{len(reference)-len(different)}/{len(reference)} identical bodies, {len(links)} link differences")
    print("Different body targets:", *map(str, links))
    print("Different bodies:", *map(str, different))
    assert not different and not links


def differential(root):
    oracle, native = root / "oracle", root / "native"
    for site in (oracle, native):
        export(site)
    subprocess.run(["bash", "rotkeeper.sh", "render"], cwd=oracle, check=True)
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
    assert {p.relative_to(native) for p in (native / "output").rglob("*.html")} == targets
    identical = {p for p in targets if (native / p).read_bytes() == (oracle / p).read_bytes()}
    for name in ["index", "404", "my-first-page", "field-station/index"]:
        assert Path(f"output/{name}.html") in identical, name
    assert all(p.parts[1] in ("docs", "help") for p in targets - identical)

    def assets(site):
        return {name: digest for name, (_, digest) in snapshot(site / "output/assets").items()}
    assert assets(native) == assets(oracle)
    print(f"{len(identical)}/{len(targets)} identical full pages, {len(assets(native))} identical assets")
    print("Different pages:", *sorted(str(p) for p in targets - identical), sep="\n")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="rotkeeper-blood-") as temp:
        layouts(Path(temp))
        print("Three layout fixtures passed")
        if os.getenv("DIFFERENTIAL") == "1":
            differential(Path(temp))
