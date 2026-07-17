# Release checklist

This repository is prepared for review. Do not run the publication commands
below until Ugur explicitly approves the release.

## Before publishing

- [ ] Review `README.md`, screenshots, plugin ID, and MIT license attribution.
- [ ] Confirm documentation screenshots came from `scripts/demo_picker.py` and contain only fictional data.
- [ ] Confirm the local linked plugin still behaves correctly in light and dark themes.
- [ ] Confirm search, Escape, Enter/focus, and the working spinner.
- [ ] Run `python3 -m unittest discover -s tests -v`.
- [ ] Run `python3 agent_recency.py diagnose` from a Herdr-aware shell.
- [ ] Confirm `git remote -v` is empty before approval.

## Publish after approval

```sh
git commit -m "feat: release Agent Recency 0.1.0"

gh repo create ugurtarlig/herdr-agent-recency \
  --public \
  --source=. \
  --remote=origin \
  --description "Theme-aware Herdr picker sorted by meaningful Codex and Claude activity"

git push -u origin main
git tag -a v0.1.0 -m "Agent Recency 0.1.0"
git push origin v0.1.0

gh repo edit ugurtarlig/herdr-agent-recency \
  --add-topic herdr-plugin \
  --add-topic herdr \
  --add-topic fzf \
  --add-topic codex \
  --add-topic claude-code
```

## Verify the release

Use a clean Herdr profile or unlink the development copy first, then run:

```sh
herdr plugin install ugurtarlig/herdr-agent-recency --ref v0.1.0
herdr plugin list --plugin ugurtarlig.agent-recency
```

- [ ] Invoke `ugurtarlig.agent-recency.open`.
- [ ] Confirm all picker controls and status animation.
- [ ] Confirm the repository appears on https://herdr.dev/plugins/ after the marketplace refresh window.
- [ ] Create a GitHub release from tag `v0.1.0` if desired.

## Migrate the author's existing local installation

The current private development copy still uses `ugur.agent-recency`. Keep it
active until the public repository has passed the clean-install smoke test.
Then:

1. Change the keybinding command in `~/.config/herdr/config.toml` to
   `ugurtarlig.agent-recency.open`.
2. Run `herdr server reload-config`.
3. Confirm the new plugin opens from the existing keybinding.
4. Disable or unlink `ugur.agent-recency` only after that confirmation.

The namespace change creates a new plugin-state directory. Transcript-based
recency is unaffected; only fallback Herdr event timestamps start fresh.

## Marketplace behavior

Herdr discovers public GitHub repositories carrying the `herdr-plugin` topic.
There is no submission form or review queue. The marketplace refreshes roughly
every 30 minutes. This behavior is documented in Herdr's stable
[plugin documentation](https://herdr.dev/docs/plugins/) and
[marketplace guide](https://herdr.dev/docs/marketplace/).
