# Herdr Agent Recency

A theme-aware, searchable Herdr agent picker sorted by the latest meaningful
Codex or Claude activity.

![Herdr Agent Recency picker with fictional workspaces](assets/agent-recency-picker-public.png)

The documentation images are rendered from the real fzf pane output using the
fictional rows in `scripts/demo_picker.py`. They contain no personal workspace
or transcript data.

The picker keeps Herdr's status language: working agents have an animated
yellow spinner; blocked, done, idle, and unknown agents use the matching Herdr
glyphs and terminal colors. Selecting a row focuses that agent.

## Why this plugin exists

Herdr's built-in agent views are useful for status and grouping. Agent Recency
adds a fast cross-workspace view for the question: “Which agent did I interact
with most recently?”

It deliberately reads timestamps from meaningful JSONL transcript records. It
does not sort by file modification time, because session files may be touched
or rewritten without a real interaction.

MRU (most recently used) switchers built on Herdr focus events, such as
[herdr-recent-navigator](https://github.com/beyondlex/herdr-recent-navigator),
answer a related but different question: which workspace, tab, or pane you
focused last, tracked from install time onward. Agent Recency instead reads the
agents' own transcripts, so it surfaces the latest real Codex or Claude
interaction — including sessions that were never focused, and retroactively for
activity from before the plugin was installed.

## Requirements

- macOS
- Herdr 0.7.0 or newer
- Python 3.9 or newer
- [fzf](https://github.com/junegunn/fzf)

## Install and try it

Install the reviewed `v0.1.0` release and open the picker immediately:

```sh
brew install fzf
herdr plugin install ugurtarlig/herdr-agent-recency --ref v0.1.0
herdr plugin action invoke ugurtarlig.agent-recency.open
```

If fzf is already installed, skip the first command. The final command is a
one-time smoke test; the key binding below makes the picker available during
normal Herdr use. No manual file copying or plugin-directory setup is required.

To follow the moving default branch instead of a tagged release:

```sh
herdr plugin install ugurtarlig/herdr-agent-recency
```

## Key binding

Add a plugin action to `~/.config/herdr/config.toml`:

```toml
[[keys.command]]
key = "prefix+alt+g"
type = "plugin_action"
command = "ugurtarlig.agent-recency.open"
description = "open recent agents"
```

Reload the config:

```sh
herdr server reload-config
```

The author's terminal maps Cmd-G to this Herdr key sequence, but that outer
terminal mapping is personal configuration and is not installed by the plugin.
Herdr's native `prefix+g` picker remains unchanged.

## Controls

- Type to search across activity time, status, agent, and workspace.
- Press Enter to close the picker and focus the selected agent.
- Press Escape to close it.

Search uses literal substring matching across the complete visible row. For
example, `wor` shows only rows containing `wor`, such as agents whose status is
`working`:

![Filtering agents by working status](assets/agent-recency-picker-search-working.png)

## Status display

- `⠋ working` — animated Braille spinner in yellow
- `◉ blocked` — red
- `● done` — teal
- `✓ idle` — green
- `○ unknown` — dimmed

The picker uses the terminal's default foreground and background colors, so it
adapts to Herdr and terminal light/dark theme changes.

![Herdr sidebar status reference](assets/herdr-sidebar-status-reference.png)

## How “last active” is calculated

For Codex and Claude sessions, the plugin resolves the native session ID and
scans the transcript backwards. Claude activity is a non-metadata user or
assistant message. Codex activity is any response item produced by the session,
including messages, reasoning, and tool activity. Metadata-only records are
ignored.

If a trustworthy transcript timestamp cannot be resolved, it falls back to the
latest Herdr `pane.agent_detected` or `pane.agent_status_changed` event. This
fallback state is stored in Herdr's plugin state directory.

The plugin reads local transcript data only. It sends no transcript content to
Herdr, GitHub, or any network service.

## Live spinner security

When supported by the installed fzf, animation uses fzf's local action server.
The listener binds to an ephemeral `127.0.0.1` port and uses a random per-run
API key. Older fzf versions fall back to a static frame.

Picker and detached focus failures are appended to
`~/.config/herdr/plugin-state/ugurtarlig.agent-recency/errors.log`.

## Diagnostics

Print the sorted data without opening fzf:

```sh
python3 agent_recency.py print
```

Measure every plugin-controlled phase before fzf starts:

```sh
python3 agent_recency.py diagnose
```

If `plugin pre-fzf total` is low but the overlay still appears slowly, the
delay is in Herdr pane scheduling or terminal rendering, not transcript parsing.

## Local development

```sh
git clone https://github.com/ugurtarlig/herdr-agent-recency.git
cd herdr-agent-recency
herdr plugin link .
python3 -m unittest discover -s tests -v
```

Render the real picker with the same fictional documentation data:

```sh
python3 scripts/demo_picker.py
python3 scripts/demo_picker.py wor
```

Remove the development link with:

```sh
herdr plugin unlink ugurtarlig.agent-recency
```

## Uninstall

```sh
herdr plugin uninstall ugurtarlig.agent-recency
```

## Marketplace

Once the repository is public and has the `herdr-plugin` GitHub topic, Herdr's
marketplace indexes it automatically. See the official
[plugin documentation](https://herdr.dev/docs/plugins/) and
[marketplace guide](https://herdr.dev/docs/marketplace/).

## License

MIT
