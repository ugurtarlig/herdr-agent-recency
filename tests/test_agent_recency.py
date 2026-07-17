from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch


MODULE_PATH = Path(__file__).parents[1] / "agent_recency.py"
SPEC = importlib.util.spec_from_file_location("agent_recency", MODULE_PATH)
assert SPEC and SPEC.loader
agent_recency = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(agent_recency)

DEMO_MODULE_PATH = Path(__file__).parents[1] / "scripts" / "demo_picker.py"
DEMO_SPEC = importlib.util.spec_from_file_location("demo_picker", DEMO_MODULE_PATH)
assert DEMO_SPEC and DEMO_SPEC.loader
demo_picker = importlib.util.module_from_spec(DEMO_SPEC)
DEMO_SPEC.loader.exec_module(demo_picker)


class AgentRecencyTests(unittest.TestCase):
    def test_public_plugin_id_uses_github_namespace(self) -> None:
        self.assertEqual(agent_recency.PLUGIN_ID, "ugurtarlig.agent-recency")

    def test_resolve_fzf_uses_standard_path_when_server_path_is_minimal(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            fzf = Path(temporary) / "fzf"
            fzf.write_text("#!/bin/sh\n", encoding="utf-8")
            fzf.chmod(0o755)
            with (
                patch.object(agent_recency, "FZF_FALLBACK_PATHS", (fzf,)),
                patch.object(agent_recency.shutil, "which", return_value=None),
                patch.dict(os.environ, {"PATH": "/usr/bin:/bin"}, clear=False),
            ):
                self.assertEqual(agent_recency.resolve_fzf(), str(fzf))

    def test_resolve_fzf_prefers_explicit_override(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            fzf = Path(temporary) / "custom-fzf"
            fzf.write_text("#!/bin/sh\n", encoding="utf-8")
            fzf.chmod(0o755)
            with (
                patch.object(agent_recency.shutil, "which", return_value=None),
                patch.dict(os.environ, {"FZF_BIN": str(fzf)}, clear=False),
            ):
                self.assertEqual(agent_recency.resolve_fzf(), str(fzf))

    def test_relative_time(self) -> None:
        now = 10_000.0
        self.assertEqual(agent_recency.relative_time(now - 3, now), "now")
        self.assertEqual(agent_recency.relative_time(now - 42, now), "42s ago")
        self.assertEqual(agent_recency.relative_time(now - 125, now), "2m ago")
        self.assertEqual(agent_recency.relative_time(now - 7_201, now), "2h ago")
        self.assertEqual(agent_recency.relative_time(None, now), "—")

    def test_status_symbols_match_herdr_sidebar(self) -> None:
        self.assertEqual(agent_recency.status_symbol("blocked", 0), "◉")
        self.assertEqual(agent_recency.status_symbol("working", 0), "⠋")
        self.assertEqual(agent_recency.status_symbol("done", 0), "●")
        self.assertEqual(agent_recency.status_symbol("idle", 0), "✓")
        self.assertEqual(agent_recency.status_symbol("unknown", 0), "○")

    def test_visible_row_colors_symbol_and_status_with_terminal_palette(self) -> None:
        row = agent_recency.visible_agent_row(900, "working", "codex", "herdr", 1000)
        self.assertIn("\x1b[33m⠋ working ", row)
        self.assertTrue(row.endswith("codex     herdr"))

    def test_render_picker_input_advances_working_spinner(self) -> None:
        rows = [
            {
                "pane_id": "w1:p2",
                "timestamp": 900.0,
                "status": "working",
                "agent_name": "codex",
                "workspace": "herdr",
            }
        ]
        first = agent_recency.render_picker_input(rows, 1000.0)
        second = agent_recency.render_picker_input(rows, 1000.125)
        self.assertIn("⠋ working", first)
        self.assertIn("⠙ working", second)

    def test_find_pane_id_in_nested_event(self) -> None:
        event = {"event": {"pane": {"pane_id": "w1:p2"}}}
        self.assertEqual(agent_recency.find_pane_id(event), "w1:p2")

    def test_codex_session_activity_uses_record_timestamp_not_file_mtime(self) -> None:
        session_id = "019f65ec-55c9-7c73-b5b0-46460bf7404a"
        with tempfile.TemporaryDirectory() as temporary:
            codex_home = Path(temporary)
            session_dir = codex_home / "sessions" / "2026" / "07" / "15"
            session_dir.mkdir(parents=True)
            session_file = session_dir / f"rollout-2026-07-15T15-16-55-{session_id}.jsonl"
            session_file.write_text(
                json.dumps(
                    {
                        "timestamp": "2026-07-15T15:16:55Z",
                        "type": "response_item",
                        "payload": {"type": "message", "role": "user"},
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            os.utime(session_file, (9_999_999_999, 9_999_999_999))
            agent = {
                "agent": "codex",
                "agent_session": {"agent": "codex", "source": "herdr:codex", "value": session_id},
            }
            with patch.dict(os.environ, {"CODEX_HOME": str(codex_home)}):
                self.assertEqual(
                    agent_recency.session_activity(agent),
                    datetime.fromisoformat("2026-07-15T15:16:55+00:00").timestamp(),
                )

    def test_claude_session_activity_skips_metadata_and_ignores_file_mtime(self) -> None:
        session_id = "00000000-0000-4000-8000-000000000001"
        with tempfile.TemporaryDirectory() as temporary:
            claude_home = Path(temporary)
            session_dir = claude_home / "projects" / "-Users-ugur-code-agent-lab"
            session_dir.mkdir(parents=True)
            session_file = session_dir / f"{session_id}.jsonl"
            records = [
                {
                    "timestamp": "2026-07-15T09:43:09Z",
                    "type": "user",
                    "message": {"role": "user", "content": "hello"},
                },
                {
                    "timestamp": "2026-07-15T19:43:08Z",
                    "type": "system",
                    "subtype": "away_summary",
                },
            ]
            session_file.write_text(
                "\n".join(json.dumps(record) for record in records) + "\n", encoding="utf-8"
            )
            os.utime(session_file, (9_999_999_999, 9_999_999_999))
            agent = {
                "agent": "claude",
                "agent_session": {
                    "agent": "claude",
                    "source": "herdr:claude",
                    "value": session_id,
                },
            }
            with patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(claude_home)}):
                self.assertEqual(
                    agent_recency.session_activity(agent),
                    datetime.fromisoformat("2026-07-15T09:43:09+00:00").timestamp(),
                )

    def test_transcript_activity_wins_over_newer_status_event(self) -> None:
        agent = {"pane_id": "w1:p2"}
        state = {"panes": {"w1:p2": {"last_event_unix": 2000}}}
        with patch.object(agent_recency, "session_activity", return_value=1000):
            self.assertEqual(agent_recency.last_activity(agent, state), 1000)

    def test_event_record_is_removed_when_pane_closes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            event = json.dumps({"pane_id": "w1:p2"})
            base_env = {
                "HERDR_PLUGIN_STATE_DIR": temporary,
                "HERDR_PLUGIN_EVENT_JSON": event,
            }
            with patch.dict(os.environ, {**base_env, "HERDR_PLUGIN_EVENT": "pane.agent_status_changed"}):
                self.assertEqual(agent_recency.record_event(), 0)
            state_path = Path(temporary) / agent_recency.STATE_FILENAME
            self.assertIn("w1:p2", agent_recency.load_state(state_path)["panes"])
            with patch.dict(os.environ, {**base_env, "HERDR_PLUGIN_EVENT": "pane.closed"}):
                self.assertEqual(agent_recency.record_event(), 0)
            self.assertNotIn("w1:p2", agent_recency.load_state(state_path)["panes"])

    def test_picker_omits_its_own_unknown_pane(self) -> None:
        agents = [
            {"pane_id": "w1:p2", "agent": "codex", "workspace_id": "w1", "agent_status": "idle"},
            {"pane_id": "w1:p3", "workspace_id": "w1", "agent_status": "unknown"},
        ]
        workspaces = [{"workspace_id": "w1", "label": "project"}]

        def fake_result(args: list[str]) -> dict[str, object]:
            return {"agents": agents} if args[:2] == ["agent", "list"] else {"workspaces": workspaces}

        with tempfile.TemporaryDirectory() as temporary:
            with (
                patch.object(agent_recency, "herdr_result", side_effect=fake_result),
                patch.object(agent_recency, "session_activity", return_value=None),
                patch.dict(
                    os.environ,
                    {"HERDR_PLUGIN_STATE_DIR": temporary, "HERDR_PANE_ID": "w1:p3"},
                ),
            ):
                rows = agent_recency.agent_rows()
        self.assertEqual([row["pane_id"] for row in rows], ["w1:p2"])

    def test_fzf_searches_the_visible_agent_row(self) -> None:
        fzf = shutil.which("fzf")
        if not fzf:
            self.skipTest("fzf is not installed")
        row = "w1:p2\t1234\t2m ago        2026-07-15 17:30:00  idle      claude    journaling"
        result = subprocess.run(
            [*agent_recency.fzf_command(fzf, "HEADER"), "--filter=journal"],
            input=row,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("journaling", result.stdout)

    def test_fzf_search_uses_exact_substrings_not_fuzzy_subsequences(self) -> None:
        fzf = shutil.which("fzf")
        if not fzf:
            self.skipTest("fzf is not installed")
        rows = "\n".join(
            [
                "w1:p1\t1\t1m ago  working  codex   atlas-docs-indexer",
                "w1:p2\t2\t2m ago  unknown  claude  lunar-mobile-journal",
                "w1:p3\t3\t3m ago  done     codex   comet-markdown-exporter",
            ]
        )
        result = subprocess.run(
            [*agent_recency.fzf_command(fzf, "HEADER"), "--filter=wor"],
            input=rows,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("working", result.stdout)
        self.assertNotIn("unknown", result.stdout)
        self.assertNotIn("exporter", result.stdout)

    def test_fzf_uses_terminal_default_theme_colors(self) -> None:
        command = agent_recency.fzf_command("fzf", "HEADER")
        self.assertIn("--ansi", command)
        self.assertIn("--exact", command)
        color_option = next(item for item in command if item.startswith("--color="))
        self.assertIn("bg:-1", color_option)
        self.assertIn("bg+:-1", color_option)
        self.assertIn("fg:-1", color_option)
        self.assertIn("fg+:-1", color_option)

    def test_demo_picker_ignores_default_opts_file(self) -> None:
        with (
            patch.object(demo_picker.agent_recency, "resolve_fzf", return_value="fzf"),
            patch.object(
                demo_picker.agent_recency,
                "run_picker_ui",
                return_value=(130, ""),
            ),
            patch.dict(
                os.environ,
                {
                    "FZF_DEFAULT_OPTS": "--layout=default",
                    "FZF_DEFAULT_OPTS_FILE": "/tmp/private-fzf-options",
                },
                clear=False,
            ),
        ):
            self.assertEqual(demo_picker.main(["demo_picker.py"]), 0)
            self.assertNotIn("FZF_DEFAULT_OPTS_FILE", os.environ)
            self.assertIn("--border-label", os.environ["FZF_DEFAULT_OPTS"])

    def test_live_fzf_tracks_selection_and_listens_only_on_localhost(self) -> None:
        command = agent_recency.fzf_command("fzf", "HEADER", listen_port=54321)
        self.assertIn("--listen-unsafe=127.0.0.1:54321", command)
        self.assertIn("--track", command)

    def test_diagnose_startup_reports_plugin_controlled_phases(self) -> None:
        with (
            patch.object(agent_recency, "agent_rows", return_value=[]),
            patch.object(agent_recency, "resolve_fzf", return_value="/opt/homebrew/bin/fzf"),
            patch.object(agent_recency, "fzf_supports_live_reload", return_value=True),
            patch("builtins.print") as output,
        ):
            self.assertEqual(agent_recency.diagnose_startup(), 0)
        rendered = "\n".join(" ".join(str(value) for value in call.args) for call in output.call_args_list)
        self.assertIn("plugin pre-fzf total:", rendered)
        self.assertIn("live reload: yes", rendered)

    def test_picker_reports_real_fzf_errors(self) -> None:
        with (
            patch.object(agent_recency, "agent_rows", return_value=[{"pane_id": "w1:p1"}]),
            patch.object(agent_recency, "resolve_fzf", return_value="fzf"),
            patch.object(agent_recency, "run_picker_ui", return_value=(2, "")),
            patch.object(agent_recency, "log_error") as logged,
            patch.object(agent_recency.time, "sleep"),
            patch("builtins.print") as output,
        ):
            self.assertEqual(agent_recency.picker(), 2)
        logged.assert_called_once_with("fzf exited with status 2")
        self.assertTrue(output.called)

    def test_focus_failure_is_written_to_plugin_error_log(self) -> None:
        failed = subprocess.CompletedProcess(
            ["herdr", "agent", "focus", "w1:p1"],
            1,
            stdout="",
            stderr="pane not found",
        )
        with tempfile.TemporaryDirectory() as temporary:
            with (
                patch.object(agent_recency, "run_herdr", return_value=failed),
                patch.object(agent_recency.time, "sleep"),
                patch.dict(os.environ, {"HERDR_PLUGIN_STATE_DIR": temporary}),
            ):
                self.assertEqual(agent_recency.focus_after_close("w1:p1"), 1)
            log = (Path(temporary) / agent_recency.ERROR_LOG_FILENAME).read_text(encoding="utf-8")
        self.assertIn("could not focus w1:p1: pane not found", log)


if __name__ == "__main__":
    unittest.main()
