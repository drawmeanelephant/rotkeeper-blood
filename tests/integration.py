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
        markdown_fixture(Path(temp), os.getenv("DIFFERENTIAL") == "1")
        if os.getenv("DIFFERENTIAL") == "1":
            differential(Path(temp))
            navigation_fixture(Path(temp))
