# analyst-skills (maintainer notes)

Last updated: 2026-11-23

- One folder per skill under `skills/`, each with a `SKILL.md`. Keep descriptions free of `: ` and ` #` (strict YAML).
- Before any release: strict-YAML/personal-reference scan, then one cold reviewer per skill (facts, privacy, and a security read for scripts). Do not publish a skill that states facts nobody outside the author has checked.
- `finding-credible-sources/tests` must pass offline: `python3 -B -I -m unittest discover -s tests` (always `-B`).
- Never add personal paths, names, keys or course-specific rules. Private additions belong in a local copy, not here.
