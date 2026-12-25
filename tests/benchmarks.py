"""Release benchmarks and offline verification on disposable site exports."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

PROJECT = Path(__file__).resolve().parents[1]
BINARY = PROJECT / "rotkeeper-blood"
REFERENCE = Path(os.environ.get("ROTKEEPER_SRC", PROJECT.parent / "rotkeeper")).resolve()
REV = "df9918a323832e0c63de133557b874d31d1fe4c6"
EXCLUDED = [
    Path("home/content/recipes/necromancers-stew.cook"),
    Path("home/content/recipes/gravediggers-pie.cook"),
]

INTERPOSER_C = r"""
#include <errno.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

static void note(const char *name) {
    const char *path = getenv("ROTKEEPER_CHILD_LOG");
    if (!path) return;
    FILE *f = fopen(path, "a");
    if (f) { fprintf(f, "%s\n", name); fclose(f); }
}

#ifdef __APPLE__
#define DYLD_INTERPOSE(_replacement, _replacee) \
    __attribute__((used)) static struct { const void *replacement; const void *replacee; } \
    _interpose_##_replacee __attribute__((section("__DATA,__interpose"))) = { \
        (const void *)(unsigned long)&_replacement, (const void *)(unsigned long)&_replacee };
static int my_fork(void) { note("fork"); errno = ENOSYS; return -1; }
static pid_t my_vfork(void) { note("vfork"); errno = ENOSYS; return -1; }
static int my_posix_spawn(pid_t *pid, const char *path, const posix_spawn_file_actions_t *fa, const posix_spawnattr_t *attr, char *const argv[], char *const envp[]) { note("posix_spawn"); return ENOSYS; }
static int my_posix_spawnp(pid_t *pid, const char *file, const posix_spawn_file_actions_t *fa, const posix_spawnattr_t *attr, char *const argv[], char *const envp[]) { note("posix_spawnp"); return ENOSYS; }
static int my_execve(const char *path, char *const argv[], char *const envp[]) { note("execve"); errno = ENOSYS; return -1; }
static int my_execv(const char *path, char *const argv[]) { note("execv"); errno = ENOSYS; return -1; }
static int my_execvp(const char *file, char *const argv[]) { note("execvp"); errno = ENOSYS; return -1; }
static int my_system(const char *cmd) { note("system"); errno = ENOSYS; return -1; }
static FILE *my_popen(const char *cmd, const char *type) { note("popen"); errno = ENOSYS; return NULL; }
DYLD_INTERPOSE(my_fork, fork)
DYLD_INTERPOSE(my_vfork, vfork)
DYLD_INTERPOSE(my_posix_spawn, posix_spawn)
DYLD_INTERPOSE(my_posix_spawnp, posix_spawnp)
DYLD_INTERPOSE(my_execve, execve)
DYLD_INTERPOSE(my_execv, execv)
DYLD_INTERPOSE(my_execvp, execvp)
DYLD_INTERPOSE(my_system, system)
DYLD_INTERPOSE(my_popen, popen)
#else
int fork(void) { note("fork"); errno = ENOSYS; return -1; }
pid_t vfork(void) { note("vfork"); errno = ENOSYS; return -1; }
int posix_spawn(pid_t *pid, const char *path, const posix_spawn_file_actions_t *fa, const posix_spawnattr_t *attr, char *const argv[], char *const envp[]) { note("posix_spawn"); return ENOSYS; }
int posix_spawnp(pid_t *pid, const char *file, const posix_spawn_file_actions_t *fa, const posix_spawnattr_t *attr, char *const argv[], char *const envp[]) { note("posix_spawnp"); return ENOSYS; }
int execve(const char *path, char *const argv[], char *const envp[]) { note("execve"); errno = ENOSYS; return -1; }
int execv(const char *path, char *const argv[]) { note("execv"); errno = ENOSYS; return -1; }
int execvp(const char *file, char *const argv[]) { note("execvp"); errno = ENOSYS; return -1; }
int system(const char *cmd) { note("system"); errno = ENOSYS; return -1; }
FILE *popen(const char *cmd, const char *type) { note("popen"); errno = ENOSYS; return NULL; }
#endif
"""

PROBE_C = r"""
#include <spawn.h>
#include <stdlib.h>
#include <sys/wait.h>
int main(void) {
    int r = system("true");
    pid_t pid;
    char *argv[] = {"/usr/bin/true", 0};
    char *envp[] = {0};
    int s = posix_spawn(&pid, "/usr/bin/true", 0, 0, argv, envp);
    if (s == 0) waitpid(pid, 0, 0);
    return (r == 0 && s == 0) ? 0 : 1;
}
"""

LAUNCHER_C = r"""
#include <stdio.h>
#include <stdlib.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <unistd.h>
int main(int argc, char **argv) {
    if (argc < 3) return 2;
    const char *rssfile = argv[1];
    pid_t pid = fork();
    if (pid < 0) return 2;
    if (pid == 0) { execv(argv[2], &argv[2]); _exit(127); }
    int status = 0;
    struct rusage ru;
    if (wait4(pid, &status, 0, &ru) < 0) return 2;
    FILE *f = fopen(rssfile, "w");
    if (f) { fprintf(f, "%ld\n", (long)ru.ru_maxrss); fclose(f); }
    if (WIFEXITED(status)) return WEXITSTATUS(status);
    if (WIFSIGNALED(status)) return 128 + WTERMSIG(status);
    return 1;
}
"""


def export_site(dest):
    dest.mkdir(parents=True)
    archive = subprocess.check_output(["git", "-C", str(REFERENCE), "archive", REV])
    subprocess.run(["tar", "xf", "-"], input=archive, cwd=dest, check=True)
    for rel in EXCLUDED:
        (dest / rel).unlink()
    return dest


def copy_site(template, dest):
    shutil.copytree(template, dest)
    return dest


def tree_digest(root):
    digest = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            rel = path.relative_to(root).as_posix()
            digest[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return digest


def run_measured(args, cwd, env=None, capture=False):
    run_env = {"PATH": "/nonexistent"}
    if env:
        run_env.update(env)
    out = tempfile.TemporaryFile() if capture else subprocess.DEVNULL
    err = tempfile.TemporaryFile() if capture else subprocess.DEVNULL
    start = time.perf_counter()
    proc = subprocess.Popen([str(BINARY), *args], cwd=cwd, env=run_env, stdout=out, stderr=err)
    _, status, usage = os.wait4(proc.pid, 0)
    elapsed = time.perf_counter() - start
    proc.returncode = os.waitstatus_to_exitcode(status)
    rss = usage.ru_maxrss if sys.platform == "darwin" else usage.ru_maxrss * 1024
    stdout = stderr = b""
    if capture:
        out.seek(0)
        stdout = out.read()
        err.seek(0)
        stderr = err.read()
        out.close()
        err.close()
    return {"elapsed": elapsed, "rss": rss, "code": proc.returncode, "stdout": stdout, "stderr": stderr}


def measure(name, args, iterations, setup, launcher=None):
    times, rss = [], []
    for _ in range(iterations):
        cwd = setup()
        result = run_measured(args, cwd)
        assert result["code"] == 0, (name, result["code"])
        times.append(result["elapsed"])
        rss.append(result["rss"])
    peak_rss = max(rss)
    if launcher:
        peak_rss = measure_rss(launcher, args, setup())
    return {
        "name": name,
        "args": list(args),
        "runs": iterations,
        "median_s": statistics.median(times),
        "min_s": min(times),
        "max_s": max(times),
        "peak_rss_bytes": peak_rss,
        "times_s": times,
        "rss_bytes": rss,
    }


def build_launcher(root):
    clang = shutil.which("clang")
    if not clang:
        return None
    source = root / "launcher.c"
    source.write_text(LAUNCHER_C)
    launcher = root / "launcher"
    subprocess.run([clang, "-O2", "-o", str(launcher), str(source)], check=True, capture_output=True)
    return launcher


def measure_rss(launcher, args, cwd):
    with tempfile.NamedTemporaryFile(prefix="rotkeeper-rss-", delete=False) as handle:
        rss_path = Path(handle.name)
    try:
        result = subprocess.run(
            [str(launcher), str(rss_path), str(BINARY), *args],
            cwd=cwd, env={"PATH": "/nonexistent"}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        assert result.returncode == 0, (args, result.returncode)
        value = int(rss_path.read_text().strip())
    finally:
        rss_path.unlink(missing_ok=True)
    return value if sys.platform == "darwin" else value * 1024


def build_interposer(root):
    clang = shutil.which("clang")
    if not clang:
        return None
    source = root / "interpose.c"
    source.write_text(INTERPOSER_C)
    if sys.platform == "darwin":
        library = root / "interpose.dylib"
        cmd = [clang, "-dynamiclib", "-O2", "-Wno-deprecated-declarations", "-o", str(library), str(source)]
        variable = "DYLD_INSERT_LIBRARIES"
    else:
        library = root / "interpose.so"
        cmd = [clang, "-shared", "-fPIC", "-O2", "-Wno-deprecated-declarations", "-o", str(library), str(source)]
        variable = "LD_PRELOAD"
    subprocess.run(cmd, check=True, capture_output=True)
    probe_source = root / "probe.c"
    probe_source.write_text(PROBE_C)
    probe = root / "probe"
    subprocess.run([clang, "-O2", "-o", str(probe), str(probe_source)], check=True, capture_output=True)
    log = root / "probe.log"
    env = {"PATH": "/nonexistent", variable: str(library), "ROTKEEPER_CHILD_LOG": str(log)}
    subprocess.run([str(probe)], env=env, capture_output=True)
    calls = log.read_text().splitlines() if log.exists() else []
    assert "system" in calls and "posix_spawn" in calls, calls
    return {"library": library, "variable": variable}


def child_calls(interposer, args, cwd, root):
    log = root / "children.log"
    if log.exists():
        log.unlink()
    env = {interposer["variable"]: str(interposer["library"]), "ROTKEEPER_CHILD_LOG": str(log)}
    result = run_measured(args, cwd, env=env)
    calls = log.read_text().splitlines() if log.exists() else []
    return result, calls


def sandbox_render(root, template, binary):
    sandbox = shutil.which("sandbox-exec")
    if sys.platform != "darwin" or not sandbox:
        return {"status": "unavailable"}
    site = copy_site(template, root / "sandbox-site")
    profile = f'(version 1)(allow default)(deny process-fork)(deny network*)(allow process-exec (literal "{binary}"))'
    result = subprocess.run(
        [sandbox, "-p", profile, str(binary), "render"],
        cwd=site, env={"PATH": "/nonexistent"}, capture_output=True, text=True,
    )
    return {
        "status": "pass" if result.returncode == 0 else "fail",
        "exit_code": result.returncode,
        "output": tree_digest(site / "output"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=5)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    if not BINARY.exists():
        raise SystemExit(f"missing binary: {BINARY} (run make build)")

    binary_bytes = BINARY.stat().st_size
    binary_sha = hashlib.sha256(BINARY.read_bytes()).hexdigest()
    version = run_measured(["--version"], PROJECT, capture=True)
    assert version["code"] == 0
    version_text = version["stdout"].decode().strip()

    with tempfile.TemporaryDirectory(prefix="rotkeeper-blood-bench-") as temp:
        root = Path(temp)
        template = export_site(root / "template")
        interposer = build_interposer(root)
        launcher = build_launcher(root)

        def fresh(name):
            def setup():
                dest = Path(tempfile.mkdtemp(dir=root, prefix=name + "-")) / "site"
                return copy_site(template, dest)
            return setup

        def same(site):
            return lambda: site

        built = copy_site(template, root / "built")
        result = run_measured(["render"], built)
        assert result["code"] == 0
        clean_output = tree_digest(built / "output")
        clean_manifest = (built / "bones/manifest.txt").read_bytes()
        clean_ledger = (built / "bones/asset-manifest.yaml").read_bytes()
        page_count = len(list((built / "output").rglob("*.html")))
        asset_count = len([p for p in (built / "output/assets").rglob("*") if p.is_file()])

        benchmarks = []
        benchmarks.append(measure("startup (--version)", ["--version"], args.iterations, same(root), launcher))
        benchmarks.append(measure("config (preflight)", ["preflight"], args.iterations, fresh("config-site"), launcher))
        benchmarks.append(measure("discovery (status --json)", ["status", "--json"], args.iterations, fresh("discovery-site"), launcher))
        benchmarks.append(measure("page (render --page index.md)", ["render", "--page", "index.md"], args.iterations, fresh("page-site"), launcher))
        benchmarks.append(measure("site (clean render)", ["render"], args.iterations, fresh("site-site"), launcher))
        benchmarks.append(measure("incremental (unchanged)", ["render"], args.iterations, same(built), launcher))

        changed_page = built / "home/content/my-first-page.md"
        original_page = changed_page.read_bytes()

        def prepare_changed():
            changed_page.write_bytes(original_page + b"\n\nIncremental benchmark probe.\n")
            return built

        benchmarks.append(measure("incremental (one page changed)", ["render"], args.iterations, prepare_changed, launcher))
        changed_output = tree_digest(built / "output")
        changed_files = sorted(k for k in set(clean_output) | set(changed_output)
                               if clean_output.get(k) != changed_output.get(k))
        assert changed_files == ["my-first-page.html"], changed_files
        changed_page.write_bytes(original_page)
        result = run_measured(["render"], built)
        assert result["code"] == 0
        assert tree_digest(built / "output") == clean_output

        def prepare_pack():
            for path in (built / "bones/archive").glob("tomb-*"):
                path.unlink()
            return built

        benchmarks.append(measure("packaging (pack)", ["pack"], args.iterations, prepare_pack, launcher))

        def prepare_release():
            releases = built / "bones/archive/releases"
            if releases.exists():
                shutil.rmtree(releases)
            return built

        benchmarks.append(measure("packaging (release)", ["release", "0.10.0"], args.iterations, prepare_release, launcher))

        child_results = {}
        if interposer:
            checks = [
                ("startup (--version)", ["--version"], root),
                ("config (preflight)", ["preflight"], copy_site(template, root / "child-config")),
                ("discovery (status --json)", ["status", "--json"], copy_site(template, root / "child-discovery")),
                ("page (render --page index.md)", ["render", "--page", "index.md"], copy_site(template, root / "child-page")),
                ("site (clean render)", ["render"], copy_site(template, root / "child-site")),
                ("incremental (unchanged)", ["render"], built),
                ("packaging (pack)", ["pack"], built),
                ("packaging (release)", ["release", "0.10.0"], built),
            ]
            for name, cmd, cwd in checks:
                run_result, calls = child_calls(interposer, cmd, cwd, root)
                assert run_result["code"] == 0, (name, run_result["code"])
                assert not calls, (name, calls)
                child_results[name] = calls
            for row in benchmarks:
                row["children"] = len(child_results.get(row["name"], []))
        else:
            for row in benchmarks:
                row["children"] = None

        second = copy_site(template, root / "second")
        result = run_measured(["render"], second)
        assert result["code"] == 0
        second_output = tree_digest(second / "output")
        reproducible = {
            "output_identical": second_output == clean_output,
            "manifest_identical": (second / "bones/manifest.txt").read_bytes() == clean_manifest,
            "ledger_identical": (second / "bones/asset-manifest.yaml").read_bytes() == clean_ledger,
        }
        assert all(reproducible.values()), reproducible

        sandbox = sandbox_render(root, template, BINARY)
        if sandbox["status"] == "pass":
            sandbox["output_identical"] = sandbox.pop("output") == clean_output
            assert sandbox["output_identical"]
        else:
            sandbox.pop("output", None)

        report = {
            "platform": {
                "system": platform.system(),
                "machine": platform.machine(),
                "release": platform.release(),
                "python": platform.python_version(),
            },
            "binary": {
                "path": str(BINARY),
                "bytes": binary_bytes,
                "mib": round(binary_bytes / (1024 * 1024), 3),
                "sha256": binary_sha,
                "version": version_text,
            },
            "site": {
                "reference_revision": REV,
                "pages": page_count,
                "assets": asset_count,
                "excluded": [str(p) for p in EXCLUDED],
            },
            "iterations": args.iterations,
            "benchmarks": benchmarks,
            "incremental_comparison": {
                "unchanged_output_identical": True,
                "changed_files": changed_files,
            },
            "offline": {
                "path": "/nonexistent",
                "status": "pass",
            },
            "sandbox": sandbox,
            "reproducibility": reproducible,
            "children": {
                "interposer": "clang" if interposer else "unavailable",
                "calls": child_results,
                "total": sum(len(v) for v in child_results.values()),
            },
        }

        print(f"Rotkeeper Blood benchmarks — {platform.system()} {platform.machine()} — {version_text}")
        print(f"binary: {binary_bytes:,} bytes ({binary_bytes / (1024 * 1024):.2f} MiB) sha256 {binary_sha}")
        print(f"site: {page_count} pages, {asset_count} assets (reference {REV[:12]}, Cooklang sources excluded)")
        print(f"{'benchmark':<36} {'median':>9} {'min':>9} {'max':>9} {'peak RSS':>10} {'children':>8}")
        for row in benchmarks:
            children = "n/a" if row["children"] is None else str(row["children"])
            print(f"{row['name']:<36} {row['median_s']:>8.3f}s {row['min_s']:>8.3f}s {row['max_s']:>8.3f}s "
                  f"{row['peak_rss_bytes'] / (1024 * 1024):>8.2f} MiB {children:>8}")
        print(f"offline: PATH=/nonexistent pass; sandbox: {sandbox['status']}")
        print(f"reproducibility: output={reproducible['output_identical']} manifest={reproducible['manifest_identical']} "
              f"ledger={reproducible['ledger_identical']}")
        print(f"incremental: unchanged identical; one-page change touched {changed_files}")
        if interposer:
            print(f"child processes: {report['children']['total']} (interposer verified with probe)")
        if args.json:
            args.json.write_text(json.dumps(report, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
