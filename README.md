# nfex-ctfd

> **Nibfin experiments.** This repository is one of a series that tests how far [Nibfin](https://nibfin.com/) can go beyond everyday feature work. Each one starts from a Proposal with numbered rules. Nibfin splits it into Issues, its station writes and checks the work, and after every merge Nibfin starts a workflow that verifies the result.
>
> | Experiment | What Nibfin makes | Status |
> | --- | --- | --- |
> | [nfex-intro](https://github.com/taco3064/nfex-intro) | A narrated introduction film, as code | Done · [watch it](https://taco3064.github.io/nfex-intro/) |
> | [nfex-tetris](https://github.com/taco3064/nfex-tetris) | An old React 15 game, upgraded to React 19 | Upgrade done · [play it](https://taco3064.github.io/nfex-tetris/?lan=en) |
> | [nfex-spring](https://github.com/taco3064/nfex-spring) | A Spring Boot 2.6 backend, upgraded to Spring Boot 4 | Upgrade done |
> | [nfex-ctfd](https://github.com/taco3064/nfex-ctfd) | A Python platform on Flask 2 and SQLAlchemy 1.4, upgraded to Flask 3 and SQLAlchemy 2 | Upgrade done |
>
> **Try Nibfin:** [Quick start](https://nibfin.com/quick-start/) · [How it works](https://nibfin.com/how-it-works/) · [Beyond software](https://nibfin.com/extended-uses/) · [Live results](https://nibfin.com/live/) · [GitHub Marketplace](https://github.com/marketplace/nibfin) · [Claude plugin](https://claude.ai/customize/plugins/id/9d673008-814c-47be-8563-b7cfa7d05827%40anthropic-plugin-directory?via=directory)

A Capture The Flag platform that people run real competitions on, whose Python dependencies Nibfin brought to their current releases without changing what players, admins and API clients see.

**This is a fork, with thanks to [Kevin Chung](https://github.com/ColdHeat), its author, and to the [CTFd](https://github.com/CTFd) contributors.** The platform and its design are the original authors' work, from [CTFd/CTFd](https://github.com/CTFd/CTFd), licensed under the [Apache License 2.0](LICENSE); the changes made in this fork are listed under [What changed](#what-changed). Please give that repository your star, and use it, not this fork, to run a competition. The original documentation is kept in this fork: [ORIGINAL-README.md](ORIGINAL-README.md).

**Why this project.** It is a living product with about 24,000 lines of Python and more than 700 tests, and it still built on releases that the Python community finds hard to leave: SQLAlchemy 1.4, Pydantic 1, marshmallow 2, Flask 2 and WTForms 2. Each of them changed how code is written, and they meet in the same models, forms and API. It also has to work on SQLite, MySQL, MariaDB and PostgreSQL. Can Nibfin upgrade all of it and move the code to the style the new versions recommend, while old databases, exports and API tokens keep working?

## How Nibfin built this

| Step | In this repo |
| --- | --- |
| Proposal | What the platform does and the upgrade rules, with numbered rules: what a user or client sees, how current the dependencies must be, and the order of an upgrade |
| Issues | [One request](https://github.com/taco3064/nfex-ctfd/issues/1) became 41 Issues: tests first, then the upgrades and the rewrites, then the clean-up. `Blocked by` decides the order |
| Build | Nibfin's station wrote the code for each Issue, checked the result against the rules and merged it |
| Verify | After each merge, Nibfin starts the `Test` workflow, which runs the tests on four databases, and the `E2E` workflow, which starts the container image with MariaDB and Redis and calls it over HTTP |

## What changed

| Part | Before | After |
| --- | --- | --- |
| Python | 3.11 | 3.14 |
| Web framework | Flask 2.2, Werkzeug 2.2 | Flask 3.1, Werkzeug 3.1 |
| Database access | SQLAlchemy 1.4, `Model.query` | SQLAlchemy 2.1, typed models and `select()` |
| API schemas | marshmallow 2, Pydantic 1 | marshmallow 4, Pydantic 2 |
| Forms | WTForms 2 | WTForms 3 |
| Services | redis 4, gunicorn 23, gevent 25 | redis 8, gunicorn 27, gevent 26 |
| Unmaintained packages | `six`, `flask_profiler` | Removed; profiling uses the debug toolbar that was already there |
| Compatibility tests | Parts of the API and the pages | Added for the API's answers, forms, sessions, old exports and databases, and a running container, most of them before the package they protect was upgraded |

Only Python packages were in scope. The npm packages of the themes were left as they were.

## What this experiment shows

- **One request can carry a large upgrade.** All 21 direct dependencies that were behind by a major version, and Python itself, reached their current releases in 41 Issues and about 23 hours, on a station shared with other projects.
- **New versions mean new style.** The rules ask for the style the new version recommends, so the models and queries were rewritten for SQLAlchemy 2 instead of being kept because they still worked.
- **The new tests found a mistake that was already there.** On PostgreSQL, the original version already answered with a server error when a client sent `true` for a whole number of a challenge. SQLite accepts it, so only the run on four databases showed it, after a merge that added a test for this input. Nibfin [opened a request](https://github.com/taco3064/nfex-ctfd/issues/75) by itself and [merged the fix](https://github.com/taco3064/nfex-ctfd/issues/76) 75 minutes after that merge.
- **Old data still works.** We recorded 549 answers of the old version, including from an old database and an old export, and kept them out of Nibfin's sight. 537 are the same. The other 12 are redirects to the login page that write the same return address with fewer escaped characters; signing in leads to the same page.
- **The limits are honest.** The code needed no help from a person, but the work around it did: the time limit for the MySQL tests was set too low at first, and a person changed the order of the Issues to leave room for other projects. Two Issues stopped when their container did not start, and Nibfin restarted both by itself.

## Use it as a reference

| To see | Look at |
| --- | --- |
| How the checks and the verification after each merge are set up | [`.nibfin/settings.json`](.nibfin/settings.json) and [`.github/workflows/`](.github/workflows/) |
| How old databases, exports and passwords are protected before an upgrade | [`tests/upgrade/`](tests/upgrade/) and [`tests/utils/test_stored_passwords.py`](tests/utils/test_stored_passwords.py) |
| How a whole API is compared before and after | [`tests/api/v1/contract/`](tests/api/v1/contract/) |
| How large models look in the SQLAlchemy 2 style | [`CTFd/models/__init__.py`](CTFd/models/__init__.py) |
| How the request was split and ordered | [Issues](https://github.com/taco3064/nfex-ctfd/issues?q=is%3Aissue) |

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
