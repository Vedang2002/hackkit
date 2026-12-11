@AGENTS.md

## Claude Code specifics
- Workflows are real slash commands here: `/ingest`, `/timeline`, `/scope`, `/feature`, `/log`, `/status`, `/pitch`, `/judge-qa`, `/polish`, `/ship-check`, `/interview-prep`.
- For broad searches across many files, use a subagent (Explore) so the file dumps stay out of the main context.
- One task per session: `/clear` after a feature is merged; `/compact` if a session must continue past ~60% context.
