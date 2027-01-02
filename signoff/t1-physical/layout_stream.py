"""One routed GDS, named by its raw path in the repository.

A sibling .ref.json selects one immutable artifact manifest, even if an
older .gz is still in Git. Reading the expected digest is offline. Only
a live verify followed by a verified get can stage a stored layout.
"""
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import check_artifact_manifests as manifests  # noqa: E402

LIMIT = 5_000_000


def write_gzip(source, archive):
    """Write a deterministic report or layout archive. The caller owns the source."""
    archive.write_bytes(gzip.compress(source.read_bytes(), compresslevel=9, mtime=0))


def design_revision(root):
    """Capture HEAD where the route starts, never at upload time."""
    if not (root / ".git").exists():
        return None
    return subprocess.check_output(
        ["git", "rev-parse", "--verify", "HEAD"], cwd=root, text=True).strip()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def entry_for(manifest, name, sha256):
    doc = json.loads(manifest.read_text())
    problems = manifests.schema_problems(doc)
    if problems:
        raise SystemExit(f"{manifest.name}: {', '.join(problems)}")
    entries = doc["entries"]
    if (len(entries) != 1 or entries[0]["name"] != name
            or entries[0]["sha256"] != sha256):
        raise SystemExit(f"{manifest.name}: wrong layout or revision for {name}")
    return entries[0]


def verify(klt, manifest, entry):
    """Consume only the pinned broker command's JSON, never a saved receipt."""
    if not os.environ.get("KLT_ARTIFACT_BROKER", "").strip():
        raise SystemExit("NOT_RUN: broker verification requires KLT_ARTIFACT_BROKER")
    p = klt("artifact", "verify", manifest, "--format", "json")
    expected = {k: entry[k] for k in ("name", "sha256", "size")}
    try:
        report = json.loads(p.stdout)
        ok = (p.returncode == 0 and "mode" not in report
              and report["schema_version"] == 1 and report["manifest"] == str(manifest)
              and report["status"] == "ok" and report["failed_count"] == 0
              and report["entry_count"] == 1
              and report["entries"] == [{**expected, "status": "ok"}])
    except (ValueError, TypeError, KeyError):
        ok = False
    if not ok:
        raise SystemExit(f"{entry['name']}: broker verification required for {entry['sha256']}")
    print("broker verify ok", entry["name"], entry["sha256"], flush=True)


class Layout:
    def __init__(self, root, raw):
        self.root = root
        self.raw = raw
        self.archive = raw.with_suffix(".gds.gz")
        self.ref = raw.with_suffix(".gds.ref.json")
        self.directory = root / manifests.MANIFEST_DIR

    @property
    def stored(self):
        return self.ref.exists()

    @property
    def name(self):
        return self.raw.relative_to(self.root).as_posix()

    def manifest_path(self, route_id):
        return self.directory / f"layout-{self.raw.stem}-{route_id}{manifests.MANIFEST_SUFFIX}"

    def selected(self):
        ref = json.loads(self.ref.read_text())
        filename = ref["manifest"]
        if not re.fullmatch(r"[\w.-]+\.manifest\.json", filename):
            raise SystemExit(f"{self.ref}: expected a manifest basename")
        manifest = self.directory / filename
        return manifest, entry_for(manifest, self.name, ref["sha256"])

    def expected(self):
        """Offline report binding and regeneration, never evidence of custody."""
        if self.stored:
            return self.selected()[1]["sha256"]
        with gzip.open(self.archive, "rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()

    def compare(self, regenerated):
        actual = digest(regenerated)
        if actual != self.expected():
            raise SystemExit(f"{self.name}: regenerated GDS differs ({actual})")
        print("regeneration PASS", self.name, actual)

    @contextmanager
    def staged(self, klt, target=None, *, pending=None):
        """Check bytes before replacing the tool input. Restore it on every exit."""
        target = target or self.raw
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            ready = Path(tmp) / "input.gds"
            prior = Path(tmp) / "prior"
            if pending or self.stored:
                manifest, entry = pending or self.selected()
                verify(klt, manifest, entry)
                p = klt("artifact", "get", f"{manifest}#{self.name}", "-o", ready)
                if (p.returncode or not ready.is_file()
                        or ready.stat().st_size != entry["size"]
                        or digest(ready) != entry["sha256"]):
                    raise SystemExit(f"{self.name}: missing or corrupt artifact download")
                sha = entry["sha256"]
                print("staged", self.name, sha, flush=True)
            else:
                with gzip.open(self.archive, "rb") as src, ready.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                sha = digest(ready)
            if target.exists():
                target.replace(prior)
            try:
                ready.replace(target)
                yield target, sha
            finally:
                if prior.exists():
                    prior.replace(target)
                else:
                    target.unlink(missing_ok=True)

    @contextmanager
    def pack(self, source, klt, route, summary):
        """Stage the candidate before selecting it. A retry reuses its upload."""
        size = source.stat().st_size
        if size <= LIMIT:
            write_gzip(source, self.archive)
            self.ref.unlink(missing_ok=True)
            with self.staged(klt):
                yield
            return

        sha = route["outputs"][self.raw.name]
        manifest = self.manifest_path(route["id"])
        stem = manifest.name.removesuffix(manifests.MANIFEST_SUFFIX)
        described = self.directory / (stem + manifests.SUMMARY_SUFFIX)
        scratch = self.raw.parent / ".klt"
        pending = scratch / manifest.name
        if not manifest.exists() and not pending.exists():
            with tempfile.TemporaryDirectory(dir=scratch) as tmp:
                work = Path(tmp) / manifest.name
                p = klt("artifact", "put", "--manifest", work, "--name", self.name,
                        "--commit", route["revision"], "--media-type",
                        manifests.GDS_MEDIA_TYPE, source)
                if p.returncode or not work.is_file():
                    raise SystemExit(f"{self.name}: upload failed, no gzip fallback")
                work.replace(pending)

        candidate = manifest if manifest.exists() else pending
        entry = entry_for(candidate, self.name, sha)
        if entry["size"] != size or entry["producer"].get("commit") != route["revision"]:
            raise SystemExit(f"{self.name}: wrong uploaded size or design revision")
        text = summary(entry)
        if manifests.forbidden_problems(candidate.read_text() + text, candidate.name):
            raise SystemExit(f"{self.name}: unsafe manifest or summary")
        with self.staged(klt, pending=(candidate, entry)):
            self.directory.mkdir(parents=True, exist_ok=True)
            if not manifest.exists():
                with manifest.open("xb") as out:
                    out.write(pending.read_bytes())
            if not described.exists():
                with described.open("x") as out:
                    out.write(text)
            elif described.read_text() != text:
                raise SystemExit(f"{self.name}: conflicting route summary")
            ref = scratch / "ref.tmp"
            ref.write_text(json.dumps({"manifest": manifest.name, "sha256": sha}, indent=2) + "\n")
            ref.replace(self.ref)
            pending.unlink(missing_ok=True)
            yield
