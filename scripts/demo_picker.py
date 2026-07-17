#!/usr/bin/env python3
"""Render the real picker with fictional rows for documentation screenshots."""

from __future__ import annotations

import os
import shlex
import sys
import time
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT))

import agent_recency  # noqa: E402


FICTIONAL_AGENTS = (
    (5, "working", "codex", "photon-chat-api"),
    (12, "working", "codex", "atlas-docs-indexer"),
    (18, "blocked", "codex", "orbit-agent-control"),
    (15 * 60, "done", "codex", "nova-api-gateway"),
    (27 * 60, "idle", "claude", "quasar-knowledge-base"),
    (3 * 3600, "unknown", "claude", "lunar-mobile-journal"),
    (5 * 3600, "working", "codex", "mission-dashboard"),
    (19 * 3600, "blocked", "codex", "oracle-semantic-search"),
    (22 * 3600, "done", "claude", "comet-markdown-exporter"),
    (25 * 3600, "idle", "codex", "forge-plugin-sdk"),
    (28 * 3600, "unknown", "claude", "chaos-test-harness"),
    (31 * 3600, "working", "claude", "vault-archive-verifier"),
    (34 * 3600, "idle", "claude", "radar-job-scanner"),
    (37 * 3600, "done", "claude", "relay-session-notes"),
    (40 * 3600, "blocked", "claude", "pixel-portfolio"),
    (3 * 86400, "idle", "claude", "pulse-status-page"),
    (4 * 86400, "unknown", "claude", "raven-mail-classifier"),
)


def demo_rows(now: float) -> list[dict[str, object]]:
    return [
        {
            "pane_id": f"demo:pane-{index}",
            "timestamp": now - age,
            "status": status,
            "agent_name": agent,
            "workspace": workspace,
        }
        for index, (age, status, agent, workspace) in enumerate(FICTIONAL_AGENTS, start=1)
    ]


def main(argv: list[str]) -> int:
    query = argv[1] if len(argv) > 1 else ""
    fzf = agent_recency.resolve_fzf()
    if not fzf:
        print("fzf is required", file=sys.stderr)
        return 1

    additions = ["--border-label= Recent agents "]
    if query:
        additions.append(f"--query={query}")
    # Documentation captures must not inherit the maintainer's personal fzf
    # layout or palette. The picker command itself supplies all runtime colors.
    os.environ.pop("FZF_DEFAULT_OPTS_FILE", None)
    os.environ["FZF_DEFAULT_OPTS"] = " ".join(
        shlex.quote(option) for option in additions
    )

    header = (
        f"{'LAST ACTIVE':<12}  {'TIMESTAMP':<19}  "
        f"{'STATUS':<10}  {'AGENT':<8}  WORKSPACE"
    )
    returncode, _ = agent_recency.run_picker_ui(fzf, header, demo_rows(time.time()))
    return 0 if returncode in {0, 1, 130} else returncode


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
