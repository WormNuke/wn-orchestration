"""Prepare a synthetic context bundle offline without invoking a model."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from wn_orchestration import Context, execute

_SECRET_PATTERN = re.compile(
    r"(AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9]{20,}|-----BEGIN [A-Z ]+PRIVATE KEY-----)"
)


def run_example() -> dict:
    artifacts = Path("run-genai") / "artifacts"
    raw_path = artifacts / "synthetic_docs.json"
    norm_path = artifacts / "normalized_docs.json"
    policy_path = artifacts / "policy_check.json"
    context_path = artifacts / "context_bundle.json"
    manifest_path = artifacts / "execution_manifest.json"

    def prepare_docs(ctx: Context) -> None:
        artifacts.mkdir(exist_ok=ctx.attempt > 1)
        if artifacts.resolve() != Path.cwd().resolve() / artifacts:
            raise ValueError("unexpected artifact directory link")
        if raw_path.is_symlink() or (raw_path.exists() and raw_path.stat().st_nlink != 1):
            raise ValueError("unexpected artifact file link")
        docs = [
            {
                "id": "doc-arch",
                "text": "  WN Orchestration uses deterministic   DAG layers and atomic checkpoints.  ",
            },
            {
                "id": "doc-sec",
                "text": "The CLI accepts built-in actions and  never invokes a shell.",
            },
            {
                "id": "doc-rec",
                "text": "A plain resume skips completed tasks and retries unfinished work.",
            },
        ]
        raw_path.write_text(json.dumps(docs, indent=2), encoding="utf-8")

    def normalize_text(ctx: Context) -> None:
        docs = json.loads(raw_path.read_text(encoding="utf-8"))
        cleaned = [
            {
                "id": d["id"],
                "text": " ".join(d["text"].split()),
                "est_tokens": max(1, len(d["text"].split()) * 4 // 3),
            }
            for d in docs
        ]
        norm_path.write_text(json.dumps(cleaned, indent=2, sort_keys=True), encoding="utf-8")

    def validate_policy(ctx: Context) -> None:
        docs = json.loads(raw_path.read_text(encoding="utf-8"))
        findings = [d["id"] for d in docs if _SECRET_PATTERN.search(d["text"])]
        if findings:
            raise ValueError(f"Secret-like pattern detected in: {findings}")
        policy_path.write_text(
            json.dumps(
                {"passed": True, "checked_docs": len(docs), "secret_findings": len(findings)},
                sort_keys=True,
            ),
            encoding="utf-8",
        )

    def build_context(ctx: Context) -> None:
        cleaned = json.loads(norm_path.read_text(encoding="utf-8"))
        chunks = []
        for item in cleaned:
            digest = hashlib.sha256(item["text"].encode("utf-8")).hexdigest()
            chunks.append({**item, "sha256": digest})
        bundle = {
            "schema": "wn-context-bundle/1",
            "total_chunks": len(chunks),
            "estimated_tokens": sum(c["est_tokens"] for c in chunks),
            "chunks": chunks,
        }
        context_path.write_bytes(json.dumps(bundle, indent=2, sort_keys=True).encode("utf-8"))

    def emit_manifest(ctx: Context) -> None:
        bundle_bytes = context_path.read_bytes()
        policy = json.loads(policy_path.read_text(encoding="utf-8"))
        manifest = {
            "schema": "wn-genai-prep-manifest/1",
            "workflow": ctx.workflow,
            "llm_executed": False,
            "network_calls": 0,
            "policy_verified": policy["passed"],
            "context_artifact": context_path.name,
            "context_sha256": hashlib.sha256(bundle_bytes).hexdigest(),
        }
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")

    actions = {
        "prepare_docs": prepare_docs,
        "normalize_text": normalize_text,
        "validate_policy": validate_policy,
        "build_context": build_context,
        "emit_manifest": emit_manifest,
    }
    state = execute("examples/genai_prep_workflow.json", "run-genai", workers=2, actions=actions)
    return {
        "state": state,
        "manifest": json.loads(manifest_path.read_text(encoding="utf-8")),
    }


if __name__ == "__main__":
    out = run_example()
    print(json.dumps(out["manifest"], indent=2))
