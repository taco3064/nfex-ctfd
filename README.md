# nfex-ctfd

> **Nibfin experiments.** This repository is one of a series that tests how far [Nibfin](https://nibfin.com/) can go beyond everyday feature work. Each one starts from a Proposal with numbered rules. Nibfin splits it into Issues, its station writes and checks the work, and after every merge Nibfin starts a workflow that verifies the result.
>
> | Experiment | What Nibfin makes | Status |
> | --- | --- | --- |
> | [nfex-intro](https://github.com/taco3064/nfex-intro) | A narrated introduction film, as code | Done · [watch it](https://taco3064.github.io/nfex-intro/) |
> | [nfex-3d](https://github.com/taco3064/nfex-3d) | A rigged 3D character, as code | In progress |
> | [nfex-tetris](https://github.com/taco3064/nfex-tetris) | An old React 15 game, upgraded to React 19 | Upgrade done · [play it](https://taco3064.github.io/nfex-tetris/?lan=en) |
> | [nfex-spring](https://github.com/taco3064/nfex-spring) | A Spring Boot 2.6 backend, upgraded to Spring Boot 4 | Upgrade done |
> | [nfex-ctfd](https://github.com/taco3064/nfex-ctfd) | A Python platform on Flask 2 and SQLAlchemy 1.4, brought to the current releases | In progress |
>
> **Try Nibfin:** [Quick start](https://nibfin.com/quick-start/) · [How it works](https://nibfin.com/how-it-works/) · [Beyond software](https://nibfin.com/extended-uses/) · [Live results](https://nibfin.com/live/) · [GitHub Marketplace](https://github.com/marketplace/nibfin) · [Claude plugin](https://claude.ai/customize/plugins/id/9d673008-814c-47be-8563-b7cfa7d05827%40anthropic-plugin-directory?via=directory)

A Capture The Flag platform that people run real competitions on, whose Python dependencies Nibfin brings to their current releases without changing what players, admins and API clients see.

**This is a fork, with thanks to [Kevin Chung](https://github.com/ColdHeat), its author, and to the [CTFd](https://github.com/CTFd) contributors.** The platform and its design are the original authors' work, from [CTFd/CTFd](https://github.com/CTFd/CTFd), licensed under the [Apache License 2.0](LICENSE). Please give that repository your star, and use it, not this fork, to run a competition. The original documentation is kept in this fork: [ORIGINAL-README.md](ORIGINAL-README.md).

**Why this project.** It is a living product with about 24,000 lines of Python and more than 700 tests, and it still builds on releases that the Python community finds hard to leave: SQLAlchemy 1.4, Pydantic 1, marshmallow 2, Flask 2 and WTForms 2. Each of them changed how code is written, and they meet in the same models, forms and API. It also has to work on SQLite, MySQL, MariaDB and PostgreSQL. Can Nibfin upgrade all of it and move the code to the style the new versions recommend, while old databases, exports and API tokens keep working?

## How Nibfin builds this

| Step | In this repo |
| --- | --- |
| Proposal | What the platform does and the upgrade rules, with numbered rules: what a user or client sees, how current the dependencies must be, and the order of an upgrade |
| Issues | One request, which Nibfin splits into [Issues](https://github.com/taco3064/nfex-ctfd/issues?q=is%3Aissue): tests first, then the upgrades and the rewrites, then the clean-up. `Blocked by` decides the order |
| Build | Nibfin's station writes the code for each Issue, checks the result against the rules and merges it |
| Verify | After each merge, Nibfin starts the `Test` workflow, which runs the tests on four databases, and the `E2E` workflow, which starts the container image with MariaDB and Redis and calls it over HTTP |

## Use it as a reference

| To see | Look at |
| --- | --- |
| How the checks and the verification after each merge are set up | [`.nibfin/settings.json`](.nibfin/settings.json) and [`.github/workflows/`](.github/workflows/) |
| How the request is split and ordered | [Issues](https://github.com/taco3064/nfex-ctfd/issues?q=is%3Aissue) |

## Scripts

The project uses [uv](https://docs.astral.sh/uv/), which also installs the right Python version.

| Script | Does |
| --- | --- |
| `uv run serve.py` | Runs the platform at http://localhost:4000 with a SQLite database |
| `uv run make test` | Runs the tests; `TESTING_DATABASE_URL` chooses the database |
| `uv run ruff check CTFd/ migrations/ tests/` | Lints the Python source |
| `uv run ruff format .` | Formats the Python source |
| `make requirements` | Writes `requirements.txt` from `uv.lock` |

## Build your own with Nibfin

Write a Proposal for what you want, and Nibfin plans the Issues, builds each one, verifies the result after every merge and opens a fix when a check fails. It runs on your own Claude subscription, and you can drive it from a chat through the [Nibfin MCP](https://nibfin.com/mcp/).

[Get started](https://nibfin.com/quick-start/) · [See what else it builds](https://nibfin.com/extended-uses/) · [Install from GitHub Marketplace](https://github.com/marketplace/nibfin)
