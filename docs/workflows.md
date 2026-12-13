# Workflows

Two workflows, both GitHub-official actions only. Dependabot
(`.github/dependabot.yml`) watches github-actions, pip, and npm
(`web/`) with grouped monthly updates.

## CI (`.github/workflows/ci.yml`)

Runs on push and pull requests to `main`. Two jobs:

- **test** — Ubuntu + Windows × Python 3.10/3.11/3.12/3.13
  (`fail-fast: false`, so a Windows-only failure does not cancel
  the Linux evidence): install `.[dev,web]`, ruff check + format
  check (`src tests scripts`), mypy strict, pytest with the 80%
  coverage floor.
- **web** — Node 22: `npm ci`, Vitest, Vite build.

`permissions: contents: read`; concurrency cancels superseded runs
on the same ref.

## Deploy web frontend to GitHub Pages (`.github/workflows/web.yml`)

Runs on push to `main` and manual dispatch. Three separate jobs
(validate → build → deploy), because a single job that uploads the
Pages artifact and deploys it can hit deploy-pages'
"Found 0 artifact(s)" transient, and a failed deploy job can be
re-run on its own:

- **validate** — Node 22: `npm ci`, Vitest, Vite build.
- **build** — rebuilds the story site, installs `.[web]` on
  Python 3.13, freezes the seed-only app into `web/dist/app`,
  uploads `web/dist` as the Pages artifact.
- **deploy** — publishes the artifact to the `github-pages`
  environment.

## Actions used

| Action | Pinned | Vendor / where to find it | Typical usage | Role here |
|---|---|---|---|---|
| `actions/checkout` | v7 | GitHub — <https://github.com/actions/checkout> | Check out the repository at the triggering ref | Every job |
| `actions/setup-python` | v7 | GitHub — <https://github.com/actions/setup-python> | Install a Python version, optionally cache pip | CI test matrix; Pages freeze |
| `actions/setup-node` | v7 | GitHub — <https://github.com/actions/setup-node> | Install a Node version, optionally cache npm | CI web job; Pages validate/build |
| `actions/configure-pages` | v6 | GitHub — <https://github.com/actions/configure-pages> | Configure GitHub Pages for the deployment | Pages build job |
| `actions/upload-pages-artifact` | v5 | GitHub — <https://github.com/actions/upload-pages-artifact> | Package a directory as the Pages deployment artifact | Uploads `web/dist` |
| `actions/deploy-pages` | v5 | GitHub — <https://github.com/actions/deploy-pages> | Deploy the uploaded artifact to GitHub Pages | Pages deploy job |

All six are GitHub's own actions (no community actions). Majors are
bumped together when Dependabot proposes them; the upload/deploy
pair moves as a couple.
