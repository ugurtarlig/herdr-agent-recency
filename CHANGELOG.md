# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- Document how transcript-based recency differs from focus-based MRU switchers
  such as herdr-recent-navigator.

### Removed

- Drop the author-only local-migration section from the release checklist.

## [0.1.0] - 2026-07-17

### Added

- Searchable Herdr agent picker sorted by meaningful Codex and Claude transcript activity.
- Theme-aware fzf presentation with Herdr status colors and glyphs.
- Live spinner animation for working agents through fzf's localhost action server.
- Fallback event tracking when no trustworthy transcript timestamp is available.
- Focus handoff from the overlay to the selected agent.
- Startup diagnostics for distinguishing plugin work from pane-rendering latency.

### Changed

- Use exact substring matching so searches such as `wor` do not include fuzzy subsequence matches.
- Reduce live-refresh cadence when no agent is working.
- Document and continuously test support for Apple's Python 3.9.
- Replace generated UI mockups with real fzf-pane renders using fictional data.

### Fixed

- Surface real fzf failures instead of treating every non-zero exit as a normal close.
- Log detached pane-close and agent-focus failures in the plugin state directory.

[Unreleased]: https://github.com/ugurtarlig/herdr-agent-recency/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/ugurtarlig/herdr-agent-recency/releases/tag/v0.1.0
