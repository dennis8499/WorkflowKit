"""Publish an authorized workbench BA report through the Wiki transaction."""
from __future__ import annotations

from datetime import date
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import runpy

from frontmatter import parse_frontmatter_text
from wiki_transaction import commit


NOTES = re.compile(r"<!-- codebase-wiki:user-notes:start -->(.*?)<!-- codebase-wiki:user-notes:end -->", re.DOTALL)
SHA256 = re.compile(r"[a-f0-9]{64}\Z")
REPORT_PATH = re.compile(r"wiki/synthesis/ba-verification-[a-f0-9]{16}\.md\Z")


def _fingerprint(path):
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("report evidence must be a regular file in the selected source")
    digest = hashlib.sha256()
    read = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            read += len(chunk)
            if read > 64 * 1024 * 1024:
                raise ValueError("report evidence file exceeded 64 MiB")
            digest.update(chunk)
    return digest.hexdigest()


def _sources(root, source, listed):
    if not isinstance(listed, dict) or len(listed) > 100:
        raise ValueError("report sources must be a bounded path-to-SHA-256 map")
    result = {}
    for name, digest in listed.items():
        relative = PurePosixPath(name)
        if (not relative.parts or name != relative.as_posix() or relative.is_absolute() or
                any(part in (".", "..") or ":" in part or "\\" in part for part in relative.parts)
                or not isinstance(digest, str) or not SHA256.fullmatch(digest)):
            raise ValueError("report source reference or SHA-256 is invalid")
        file = root.joinpath(*relative.parts)
        relative_to_source = file.relative_to(source)
        if not relative_to_source.parts or relative_to_source.parts[0].casefold() in {
            ".agents", ".gitlab-workspace", ".git", "wiki"
        }:
            raise ValueError("report source is outside the raw source surface")
        result[file] = digest
    return result


def save_report(root, job, document, document_sha, source, relative_report, cancelled, *, scripts):
    if not isinstance(relative_report, str) or not REPORT_PATH.fullmatch(relative_report):
        raise ValueError("report path is outside the authorized BA output")
    source.relative_to(root)
    if source != root and source.parent != root:
        raise ValueError("a Group BA task must select one direct repository")
    snapshot = json.loads((job / "wiki-snapshot.json").read_bytes())
    model = job / "model.json"
    baseline = json.loads((job / "verified.json").read_bytes())
    draft = json.loads((job / "save.json").read_bytes())
    if (draft["document_sha256"] != document_sha or baseline["document_sha256"] != document_sha or
            draft["model_sha256"] != baseline["model_sha256"] or draft["model_sha256"] != _fingerprint(model)):
        raise ValueError("report hashes do not match the verified BA model")
    report = draft["report"]
    if not isinstance(report, str) or not report or "\0" in report:
        raise ValueError("expected a UTF-8 Markdown report")
    fm = parse_frontmatter_text(report)
    if (fm.get("type") != "synthesis" or not isinstance(fm.get("summary"), str) or
            not fm["summary"].strip() or "|" in fm["summary"] or "[[" in fm["summary"]):
        raise ValueError("report requires Synthesis frontmatter and a plain-text summary")
    sources = _sources(root, source, draft["sources"])
    declared = fm.get("sources")
    if (not isinstance(declared, list) or not all(isinstance(name, str) for name in declared)
            or len(declared) != len(sources) or set(declared) != set(draft["sources"])):
        raise ValueError("report frontmatter sources must match the evidence map")
    output = root / relative_report
    notes = NOTES.findall(report)
    if len(notes) != 1:
        raise ValueError("report requires one Wiki user-notes block")
    if output.exists():
        if output.resolve(strict=True) != output:
            raise ValueError("report path has changed")
        previous = NOTES.findall(output.read_text(encoding="utf-8"))
        if previous != notes:
            raise ValueError("report draft must preserve the existing user notes")

    def check_inputs():
        if cancelled():
            raise ValueError("BA report save was cancelled")
        if _fingerprint(document) != document_sha or any(_fingerprint(file) != digest for file, digest in sources.items()):
            raise ValueError("BA document or code evidence changed before the save")
        if cancelled():
            raise ValueError("BA report save was cancelled")

    check_inputs()
    if sources:
        stale = runpy.run_path(str(scripts / "check-stale.py"))
        cache = stale["SourceCache"](root, False, sources)
        fingerprint = stale["compute_source_digest"](root, declared, cache=cache)
        if "source_digest" in fm:
            if fingerprint != fm["source_digest"]:
                raise ValueError("report source_digest does not match its current sources")
        else:
            first_line = report.index("\n") + 1
            report = report[:first_line] + f'source_digest: "{fingerprint}"\n' + report[first_line:]
    validate_page = runpy.run_path(str(scripts / "validate-frontmatter.py"))["validate_page"]
    errors = validate_page(output, root / "wiki", text=report)
    if errors:
        raise ValueError(f"BA report frontmatter invalid: {errors[0]}")
    rebuild_index = runpy.run_path(str(scripts / "rebuild-index.py"))["rebuild_index"]
    index = rebuild_index(root / "wiki", proposed={output: report})
    log = f"## [{date.today().isoformat()}] synthesis | BA 檢查\n\n- Affected pages: [[{output.stem}]]\n"
    receipt = commit(root, {relative_report: report.encode("utf-8"), "wiki/index.md": index.encode("utf-8")},
                     snapshot, log_append=log.encode("utf-8"), check_inputs=check_inputs)
    return {"status": "saved", "report": relative_report, "files": receipt["files"],
            "document_sha256": document_sha, "model_sha256": baseline["model_sha256"]}
