# analyst-skills

Three small, self-contained [Claude Code](https://claude.com/claude-code) skills for analytical work. Each folder under `skills/` is one skill: copy it into `~/.claude/skills/` (personal) or `.claude/skills/` (one project) and Claude will use it when its description matches what you ask.

| Skill | What it does | Needs |
|---|---|---|
| [`auditing-regressions`](skills/auditing-regressions/SKILL.md) | Decides whether a regression can be trusted: where the counterfactual comes from, which one assumption could break it, which estimator fits (OLS, IV, DiD, RDD, synthetic control, ARIMA), and how to try to break the result. | Nothing. Examples use R (`fixest`, `estimatr`, `did`); Python equivalents are listed. |
| [`case-coach`](skills/case-coach/SKILL.md) | Runs a management-consulting case interview as a Socratic coach: you do the thinking, it asks the questions and teaches only in the debrief. Candidate-led or interviewer-led, three tones. | Nothing. |
| [`finding-credible-sources`](skills/finding-credible-sources/SKILL.md) | Builds a tiered, verified reading list (peer-reviewed down to news) with checked DOIs and verbatim quotes, using the OpenAlex API. | Python 3 and network access. For PDF text: `swift` (macOS Xcode Command Line Tools) or `pdftotext` (poppler). Optional `OPENALEX_API_KEY`. |

## Coming soon

Five more skills are in regular use and being prepared for release. No dates yet: each goes through the same review as the three above before it lands here.

| Skill | What it does |
|---|---|
| `delegating-to-subagents` | Hands work to subagents and checks what comes back: review lanes with separate jobs and evidence, a ledger that gives every finding a recorded fate, and a gate that fails while any finding lacks one. Ships as a bundle: the skill, 7 reference pages, 12 scripts with tests, and 4 reviewer agents. |
| `authoring-skills` | Decides whether a new skill is worth writing, and checks one before it ships (strict-YAML frontmatter, a scan for personal references). |
| `condensing-docs` | Trims a long document without losing a fact, with a script that compares the short version against the original and lists what went missing. |
| `building-r-reports` | Turns an R analysis into a PDF report, with charts, tables and text built in R. |
| `presenting-slides-and-scripts` | Builds slides plus a spoken script, or a script for slides that already exist. |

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
