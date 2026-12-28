#!/usr/bin/env python3
"""#889 -- a byte-identical duplicate cannot reappear under `reports/`
without a committed `kept:` reason.

What this pins, and what it does NOT:

  * PINS: every byte-identical group under `reports/`, derived from the git
    index (same blob id over `git ls-files -s -z -- reports/`), has each of its
    non-canonical members -- every path but the byte-order-first -- either
    covered by exactly one note line of the form
    ``- `<member>`: identical to `<canonical>`, sha256=..., kept: <reason>``
    whose `<canonical>` is that group's canonical copy, or zero bytes
    (`reports/DEDUP-NOTES.md`, "Zero-byte duplicates are excluded"). A note
    for a path that is not a non-canonical member is stale and fails too.
    A new unnoted duplicate fails here naming its path.
  * DOES NOT: run a report's generator, validate any report's content, judge
    a keep's reason, or claim anything about fidelity, preset support,
    synthesis or hardware. This is dedup bookkeeping only -- issue #172's
    canonical-first rule (`reports/DEDUP-NOTES.md`) made permanent: it says
    no copy was re-added without a recorded reason, never that any report
    is right.

Why it exists: PR #886 removed 34 duplicate members and left 51 in place
(47 with a `kept:` note, 4 zero-byte), but its verifier was a scratch
one-off, so nothing stood between a future commit and a silent
re-duplication (PR #886, "Not proved"). Generators under `tools/` still
write per-run copies; the first commit that keeps one without a note fails
here instead of passing unnoticed.

The index, not `HEAD`, is the source of truth: `git ls-tree HEAD` cannot
see a staged scratch copy, so a `HEAD`-derived check would pass falsely
under the failure control below. On a clean checkout the index equals
`HEAD`. The allowlist is exactly `NOTE_FILES`, read from the same index:
`reports/DEDUP-NOTES.md`, `reports/SXT-043/EVIDENCE.md` and
`reports/SXT-028e-sse/EVIDENCE.md`. A note line anywhere else (a generated
output, say) excuses nothing; a new note file is added to `NOTE_FILES` in a
reviewed change. Only the whole line form counts, with a non-blank reason:
those files also carry prose with "identical to", removal notes with the
same opening, and a header that mentions `kept:`.
"""

import collections
import os
import re
import subprocess

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCOPE = "reports/"
NOTE_FILES = ("reports/DEDUP-NOTES.md",
              "reports/SXT-043/EVIDENCE.md",
              "reports/SXT-028e-sse/EVIDENCE.md")
NOTE_LINE = re.compile(
    r"^- `(?P<member>[^`]+)`: identical to `(?P<canonical>[^`]+)`, "
    r"sha256=(?P<sha256>[0-9a-f]{64}), kept: (?P<reason>.*\S.*)$")

# The issue's failure control: a copy of this canonical member, staged at a
# path that sorts after it, is an unnoted non-zero-byte duplicate.
SCRATCH_SOURCE = "reports/SXT-039/artifacts/refcoef-sub12db.f32"
SCRATCH = "reports/zz-scratch-copy.f32"


# ------------------------------------------------------------ the index
def run_git(*args, env=None, stdin=None, text=True):
    return subprocess.run(["git", "-C", REPO, *args], capture_output=True,
                          text=text, check=True, env=env, input=stdin)


def index_blobs(env=None):
    """`{raw path bytes: blob id}` for every staged path under `reports/`."""
    out = run_git("ls-files", "-s", "-z", "--", SCOPE,
                  env=env, text=False).stdout
    blobs = {}
    for record in out.split(b"\0"):
        if not record:
            continue
        meta, path = record.split(b"\t", 1)
        _mode, blob, stage = meta.split()
        if stage != b"0":
            raise RuntimeError(
                f"unmerged index entry, not a tree this guard can read: "
                f"{record!r}")
        blobs[path] = blob.decode("ascii")
    return blobs


def blob_sizes(ids, env=None):
    """`{blob id: size in bytes}` straight from the object database."""
    ids = sorted(ids)
    if not ids:
        return {}
    out = run_git("cat-file", "--batch-check=%(objectname) %(objectsize)",
                  env=env, stdin="".join(i + "\n" for i in ids)).stdout
    sizes = {}
    for line in out.splitlines():
        blob, size = line.split()
        sizes[blob] = int(size)
    return sizes


def duplicate_groups(blobs):
    """`[(blob id, [canonical, *others])]` for every blob staged at two or
    more paths; members in byte order, so `[0]` is the canonical copy."""
    by_blob = collections.defaultdict(list)
    for path, blob in blobs.items():
        by_blob[blob].append(path)
    groups = [(blob, sorted(paths))
              for blob, paths in by_blob.items() if len(paths) > 1]
    return sorted(groups, key=lambda group: group[1][0])


# ------------------------------------------------------- the allowlist
def parse_note_lines(hits):
    """`{member: [(canonical, where), ...]}` from `(where, line)` pairs.

    Only a whole-line match of the note form counts; `NOTE_LINE` is anchored
    at column 0 and runs through `kept: <reason>`, so prose that merely
    contains "identical to" or `kept:` is not a note.
    """
    notes = collections.defaultdict(list)
    for where, line in hits:
        found = NOTE_LINE.match(line)
        if found:
            member = found["member"].encode("utf-8", "surrogateescape")
            canonical = found["canonical"].encode("utf-8", "surrogateescape")
            notes[member].append((canonical, where))
    return dict(notes)


def kept_notes(blobs, env=None):
    """Read the staged note blobs by ID, independent of Git's display settings."""
    hits = []
    for path in NOTE_FILES:
        blob = blobs.get(path.encode("ascii"))
        if blob is None:
            continue
        content = run_git("cat-file", "blob", blob, env=env, text=False).stdout
        if b"\0" in content:
            continue
        lines = content.decode("utf-8", "surrogateescape").split("\n")
        for lineno, line in enumerate(lines, start=1):
            hits.append((f"{path}:{lineno}", line.removesuffix("\r")))
    return parse_note_lines(hits)


def derive(env=None):
    """`(groups, sizes, notes)` for the index `env` selects."""
    blobs = index_blobs(env)
    groups = duplicate_groups(blobs)
    sizes = blob_sizes({blob for blob, _ in groups}, env)
    return groups, sizes, kept_notes(blobs, env)


# ------------------------------------------------------------------ audit
def summarize(groups, sizes, notes):
    non_canonical = [(blob, m) for blob, ms in groups for m in ms[1:]]
    members = sum(len(ms) for _, ms in groups)
    return (f"{len(groups)} byte-identical groups / {members} members / "
            f"{len(non_canonical)} non-canonical = "
            f"{sum(1 for _, m in non_canonical if m in notes)} noted keeps + "
            f"{sum(1 for b, _ in non_canonical if sizes[b] == 0)} zero-byte")


def display_path(path):
    """Escape control characters and invalid UTF-8 bytes in diagnostics."""
    decoded = path.decode("utf-8", "surrogateescape")
    return decoded if decoded.isprintable() else repr(path)


def audit(groups, sizes, notes):
    """Findings for every rule the guard enforces; `[]` is PASS."""
    findings = []
    non_canonical = {}
    for blob, members in groups:
        canonical = members[0]
        for member in members[1:]:
            non_canonical[member] = canonical
            hits = notes.get(member, [])
            member_path = display_path(member)
            if len(hits) > 1:
                findings.append(
                    f"{member_path}: noted {len(hits)} times "
                    f"({', '.join(where for _, where in hits)}); a kept: "
                    "member is noted exactly once")
            if not hits and sizes[blob] != 0:
                findings.append(
                    f"{member_path}: byte-identical to {display_path(canonical)} "
                    f"({sizes[blob]} bytes, blob {blob[:12]}) with no kept: "
                    "note line -- remove it, or record why it stays with a "
                    f"note line in one of {', '.join(NOTE_FILES)}")
            for noted, where in hits:
                if noted != canonical:
                    findings.append(
                        f"{where}: notes {member_path} as identical to "
                        f"{display_path(noted)}, "
                        "but the canonical (byte-order-first) copy of its "
                        f"group is {display_path(canonical)}")
    for member, hits in notes.items():
        if member not in non_canonical:
            findings.append(
                f"{hits[0][1]}: a kept: note for {display_path(member)}, "
                "which is not a non-canonical member of any byte-identical group under "
                "reports/ -- the note is stale")
    return sorted(findings)


# ------------------------------------------------------------- the contract
def test_the_scan_sees_a_nonempty_tree():
    """Coverage leg: the scan reads real files, and the failure controls'
    source is there to copy. Nothing here requires the corpus to keep any
    duplicate -- the audit's branches are exercised by the synthetic and
    staged controls below, so a cleanup under `reports/` stays legal."""
    assert SCRATCH_SOURCE.encode("ascii") in index_blobs()
    print(summarize(*derive()))


def test_every_duplicate_member_under_reports_is_canonical_noted_or_empty():
    """The whole point: a re-added duplicate fails here naming its path.

    A finding means a copy was staged under `reports/` without a committed
    reason. The fix is to remove the copy, or to add its note line in the
    same change -- never to relax this audit.
    """
    groups, sizes, notes = derive()
    findings = audit(groups, sizes, notes)
    assert findings == [], "\n".join([summarize(groups, sizes, notes)]
                                     + findings)


# -------------------------------------------------------- failure controls
def test_control_only_the_note_line_form_counts():
    """The parser is anchored on the whole form, not a substring."""
    sha = "ab" * 32
    keep = (f"- `reports/x/b.wav`: identical to `reports/x/a.wav`, "
            f"sha256={sha}, kept: read by tools/x.py")
    not_notes = [
        "or kept in place with a `kept:` reason when its path is read",
        f"- `reports/x/b.wav`: identical to `reports/x/a.wav`, sha256={sha}",
        "- `reports/x/b.wav` is identical to `reports/x/a.wav`; kept: for now",
        "- `reports/x/b.wav`: identical to `reports/x/a.wav`, kept: read by "
        "tools/x.py",
        f"- `reports/x/b.wav`: identical to `reports/x/a.wav`, "
        f"sha256={sha[:40]}, kept: read by tools/x.py",
        f"  {keep}",
        f"- `reports/x/b.wav`: identical to `reports/x/a.wav`, "
        f"sha256={sha}, kept:",
        f"- `reports/x/b.wav`: identical to `reports/x/a.wav`, "
        f"sha256={sha}, kept:    ",
        f"- `reports/x/b.wav`: identical to `reports/x/a.wav`, "
        f"sha256={sha}, kept: \t ",
    ]
    where = "reports/x/EVIDENCE.md:"
    assert parse_note_lines(
        [(where + str(i), line) for i, line in enumerate(not_notes)]) == {}
    assert parse_note_lines([(where + "9", keep)]) == {
        b"reports/x/b.wav": [(b"reports/x/a.wav", where + "9")]}


def test_control_the_audit_fires_on_each_broken_rule_and_only_then():
    """Synthetic groups: every rule fails when broken and passes when met."""
    pair = [("b1", [b"r/a", b"r/b"])]
    ten_bytes = {"b1": 10}

    def noted(*pairs):
        return {m: [(c, f"notes.md:{i}")] for i, (m, c) in enumerate(pairs)}

    unnoted = audit(pair, ten_bytes, {})
    assert [f.startswith("r/b:") for f in unnoted] == [True], unnoted
    assert audit(pair, ten_bytes, noted((b"r/b", b"r/a"))) == []

    twice = {b"r/b": [(b"r/a", "notes.md:1"), (b"r/a", "notes.md:2")]}
    assert [f.startswith("r/b:") for f in audit(pair, ten_bytes, twice)] == \
        [True]

    wrong = audit(pair, ten_bytes, noted((b"r/b", b"r/other")))
    assert len(wrong) == 1 and wrong[0].startswith("notes.md:0:"), wrong
    assert "r/other" in wrong[0] and "r/a" in wrong[0]

    assert audit([("b2", [b"r/z", b"r/y"])], {"b2": 0}, {}) == []

    stale = audit(pair, ten_bytes,
                  {**noted((b"r/b", b"r/a")), b"r/a": [(b"r/b", "notes.md:7")]})
    assert len(stale) == 1 and stale[0].startswith("notes.md:7:"), stale

    three = [("b3", [b"r/c", b"r/d", b"r/e"])]
    partial = audit(three, {"b3": 10}, noted((b"r/d", b"r/c")))
    assert len(partial) == 1 and partial[0].startswith("r/e:"), partial
    assert "r/c" in partial[0] and "r/d" not in partial[0]


def test_control_a_new_unnoted_duplicate_fails_naming_its_path(tmp_path):
    """The issue's failure control: in a temporary index seeded from HEAD,
    stage a copy of `SCRATCH_SOURCE`'s blob at `SCRATCH`; the audit must
    FAIL naming that path, and PASS again once it is removed. The real
    index and the worktree are never touched."""
    env = {**os.environ, "GIT_INDEX_FILE": str(tmp_path / "index")}
    run_git("read-tree", "HEAD", env=env)
    groups, sizes, notes = derive(env)
    assert audit(groups, sizes, notes) == []  # non-vacuity: HEAD is clean
    scratch_path = SCRATCH.encode("ascii")
    assert scratch_path not in index_blobs(env)
    assert scratch_path not in index_blobs()

    mode, blob, _stage = run_git(
        "ls-files", "-s", "-z", "--", SCRATCH_SOURCE, env=env
    ).stdout.split("\t")[0].split()
    run_git("update-index", "--add", "--cacheinfo",
            f"{mode},{blob},{SCRATCH}", env=env)

    groups, sizes, notes = derive(env)
    findings = audit(groups, sizes, notes)
    print(f"failure control: {summarize(groups, sizes, notes)}")
    print("\n".join(findings))
    assert [f.startswith(SCRATCH + ":") for f in findings] == [True], findings

    run_git("update-index", "--force-remove", SCRATCH, env=env)
    assert audit(*derive(env)) == []
    assert scratch_path not in index_blobs()


@pytest.mark.parametrize(("canonical", "member"), [
    (b"reports/zz-review\nresult.txt", b"reports/zz-review\rresult.txt"),
    (b"reports/zz-review-\xfe.f32", b"reports/zz-review-\xff.f32"),
])
def test_control_duplicate_paths_keep_their_exact_index_bytes(
    tmp_path, canonical, member,
):
    env = {**os.environ, "GIT_INDEX_FILE": str(tmp_path / "index")}
    run_git("read-tree", "HEAD", env=env)
    blob = run_git("hash-object", "-w", "--stdin", env=env,
                   stdin="duplicate guard path control\n").stdout.strip()
    for path in (canonical, member):
        run_git("update-index", "--add", "--cacheinfo",
                f"100644,{blob},".encode("ascii") + path, env=env)

    findings = audit(*derive(env))
    assert len(findings) == 1, findings
    assert findings[0].startswith(f"{member!r}: byte-identical to {canonical!r} ")
    print(findings[0])


def test_control_a_note_counts_only_in_a_designated_file(tmp_path):
    """The same valid note line leaves the finding in place when staged in an
    unrelated file under `reports/`, and clears it in a designated one. Runs
    in a temporary index; only unreferenced blobs reach the object store."""
    # Git's column-display setting must have no effect on either verdict.
    env = {**os.environ, "GIT_INDEX_FILE": str(tmp_path / "index"),
           "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "grep.column",
           "GIT_CONFIG_VALUE_0": "true"}
    run_git("read-tree", "HEAD", env=env)
    mode, blob, _stage = run_git(
        "ls-files", "-s", "-z", "--", SCRATCH_SOURCE, env=env
    ).stdout.split("\t")[0].split()

    def stage(path, blob_id, blob_mode="100644"):
        run_git("update-index", "--add", "--cacheinfo",
                f"{blob_mode},{blob_id},{path}", env=env)

    def write_blob(content):
        return run_git("hash-object", "-w", "--stdin", env=env,
                       stdin=content, text=False).stdout.strip().decode("ascii")

    stage(SCRATCH, blob, mode)
    # The canonical of the group may predate SCRATCH_SOURCE; ask the tree.
    groups = duplicate_groups(index_blobs(env))
    canonical = next(members[0] for oid, members in groups if oid == blob)
    note = (b"- `%s`: identical to `%s`, sha256=%s, kept: control\n"
            % (SCRATCH.encode("ascii"), canonical, b"ab" * 32))
    elsewhere = "reports/zz-generated-output.txt"
    designated = NOTE_FILES[0]
    original = run_git("show", f":{designated}", env=env, text=False).stdout

    stage(elsewhere, write_blob(note))
    findings = audit(*derive(env))
    assert [f.startswith(SCRATCH + ":") for f in findings] == [True], findings

    run_git("update-index", "--force-remove", elsewhere, env=env)
    stage(designated, write_blob(original + b"\n" + note))
    assert audit(*derive(env)) == []
