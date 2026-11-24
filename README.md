# analyst-skills

Three small, self-contained [Claude Code](https://claude.com/claude-code) skills for analytical work. Each folder under `skills/` is one skill: copy it into `~/.claude/skills/` (personal) or `.claude/skills/` (one project) and Claude will use it when its description matches what you ask.

| Skill | What it does | Needs |
|---|---|---|
| [`auditing-regressions`](skills/auditing-regressions/SKILL.md) | Decides whether a regression can be trusted: where the counterfactual comes from, which one assumption could break it, which estimator fits (OLS, IV, DiD, RDD, synthetic control, ARIMA), and how to try to break the result. | Nothing. Examples use R (`fixest`, `estimatr`, `did`); Python equivalents are listed. |
| [`case-coach`](skills/case-coach/SKILL.md) | Runs a management-consulting case interview as a Socratic coach: you do the thinking, it asks the questions and teaches only in the debrief. Candidate-led or interviewer-led, three tones. | Nothing. |
| [`finding-credible-sources`](skills/finding-credible-sources/SKILL.md) | Builds a tiered, verified reading list (peer-reviewed down to news) with checked DOIs and verbatim quotes, using the OpenAlex API. | Python 3 and network access. For PDF text: `swift` (macOS Xcode Command Line Tools) or `pdftotext` (poppler). Optional `OPENALEX_API_KEY`. |

## Install

```bash
git clone <this repo> && cd analyst-skills
cp -R skills/auditing-regressions ~/.claude/skills/        # repeat for the others
```

## Safety notes

- `finding-credible-sources` ships a helper script. It contacts only `api.openalex.org` (lookups), `doi.org` (DOI check) and the single public URL you ask it to fetch. It refuses non-public addresses, caps downloads at 50 MB and 120 seconds, and treats fetched text as data, never instructions. Offline tests: `cd skills/finding-credible-sources && python3 -B -I -m unittest discover -s tests`.
- The skills contain no personal data, keys or private paths. Each was reviewed before release by independent reviewers (privacy, fact-check, and security for the script). Statistics advice reflects the literature as of November 2026; check the cited sources before relying on a threshold.

## License

MIT. See `LICENSE`.
