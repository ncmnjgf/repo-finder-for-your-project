# REPOS.md

The skill uses Python's standard library. No repositories need to be cloned to run it.

## Project references

The following user-supplied GitHub pages were reachable during this session.
Live API metadata could not be retrieved from the local environment, so license
and activity are unknown here.

| Repository | Purpose |
| --- | --- |
| [actions/checkout](https://github.com/actions/checkout) | CI checkout |
| [actions/setup-python](https://github.com/actions/setup-python) | CI Python setup |
| [astral-sh/ruff](https://github.com/astral-sh/ruff) | CI code checks |
| [agentskills/agentskills](https://github.com/agentskills/agentskills) | Skill format reference |
| [anthropics/skills](https://github.com/anthropics/skills) | Example skills |
| [DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) | Example of distributing a skill to agents |

## Next step

Run `python -m unittest discover -s tests -v`, then run
`python scripts/repo_finder.py plan --project "path/to/your/project"`.
The plan requires access to GitHub's public API. Review recommendations and
licenses before approving any fetch. Use package managers for libraries.
