# Development notes

## Test locally

Run `python -m unittest discover -s tests -v`. Tests exercise project detection,
recommendation filtering, metadata handling, comparison and approval refusal
using a fake API. They do not clone repositories.

For a live check, run
`python scripts/repo_finder.py plan --project examples/python-app`.
The public GitHub API must be reachable. If it reports a rate limit, retry later.
Review the returned repository links and reasons. Use an interactive terminal
for the fetch approval prompt.

## Catalog changes

Update the language-to-stage mapping, canonical repository hints and purpose text
in scripts/repo_finder.py together. Hints are verified against GitHub at runtime.
Update the README stage bars using the number of entries per language in STAGES.

## Release checklist

1. Run the offline tests.
2. Run the live sample plan with internet access.
3. Review the README and sample output.
4. Choose a license for the project and add its text.
5. Configure the intended GitHub remote, review changes and publish.
