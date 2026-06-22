# gramps-cli

A command-line tool for editing a [Gramps Web](https://www.grampsweb.org/) family
tree through its REST API — people, relationships, events, places, sources,
citations, and notes — without fighting the web UI, and scriptable enough to drive
from automation.

The tool talks to the **same database** the Gramps Web UI uses, so edits are live
and there is no file to drift out of sync.

## Install

```bash
git clone https://github.com/UberKitten/gramps-cli.git
cd gramps-cli
uv venv --python 3.12
uv pip install -e .            # add ".[dev]" for the test/lint toolchain
```

This installs a `gramps` command into the virtualenv. (Run it with `uv run gramps …`,
or activate the venv, or symlink `.venv/bin/gramps` onto your PATH.)

## Configure

Point it at your Gramps Web instance. Create `~/.config/gramps-cli/config.toml`
(see `config.toml.example`):

```toml
host = "https://gramps.example.com"
username = "your-account"
password = "your-password"
```

Or use environment variables, which take precedence:
`GRAMPS_HOST`, `GRAMPS_USER`, `GRAMPS_PASSWORD`.

The account needs edit rights on the tree. The password is used only to obtain a
JWT, which is cached at `~/.cache/gramps-cli/` (mode 0600) and reused until it
nears expiry — this avoids the API's token-endpoint rate limit on back-to-back
commands.

## Usage

Objects are referenced by their Gramps ID (`I0001` for the first person, `F0001`
for the first family, etc. — visible in the web UI).

```bash
# People
gramps person show I0001                     # name, gender, family links
gramps person show I0001 --json              # machine-readable
gramps person set-name I0001 --surname Smith --first Jane
gramps person set-gender I0001 f             # f / m / u
gramps person married-name I0001 --first Jane --married Smith --maiden Doe

# Relationships (both sides of the link are always kept consistent)
gramps rel marry I0001 I0002                 # create a partnership/family
gramps rel add-child F0001 I0003             # add a child to a family
gramps rel set-parent F0001 I0001 --father   # or --mother

# Attachments
gramps attach note I0001 "Served in the navy"
gramps attach cite I0001 "1900 Census" --page "p.5" --confidence 2

# Life events (date + place; place is found or created)
gramps event add I0001 Birth --date "3 Jul 1899" --place "Springfield"
gramps event add I0001 Death --date 1965

# Search, kinship, delete
gramps search "Smith"                        # full-text across the tree
gramps relation I0001 I0002                  # e.g. "grandfather"
gramps delete event <handle> --yes           # delete by handle (confirms unless --yes)
```

`attach cite` finds an existing source by title or creates one, makes a citation
into it (page + confidence 0-4), and links it to the person. `attach note` creates
a note and attaches it. `event add` accepts flexible dates — a bare year,
`D Mon YYYY`, ISO `YYYY-MM-DD`, or `M/D/YYYY` (month-first; day-first when the
first field is > 12). `delete` works on any object kind by its internal handle.

Every relationship command updates **both** the family record and the person
record, because the Gramps API does not maintain back-references automatically.
Operations are idempotent — re-running one is a no-op.

## Design notes / API quirks baked in

These are the non-obvious things this tool handles for you, learned the hard way
against a live Gramps Web instance:

- **Item PUT must not have a trailing slash.** `/api/people/<handle>` works;
  `/api/people/<handle>/` returns 405 and silently drops the write.
- **`child_ref` uses bare-string `frel`/`mrel`** (e.g. `"Birth"`), not GrampsType
  objects — an object there fails schema validation with 400.
- **Dates** are stored as `dateval = [day, month, year, slash]`; the API computes
  the sort value and year from it, so the tool only supplies `dateval`.
- **Gender** is an integer: 0 = female, 1 = male, 2 = unknown. Gramps has no
  non-binary option; `unknown` is the honest choice when neither fits.
- **Parent slots (`father`/`mother`) are positional, not gendered** — same-sex and
  partner families are fully supported.
- Models preserve unknown fields on round-trip, so a GET → mutate → PUT never
  drops data the tool didn't touch.

## Architecture

Every top-level Gramps object (`Person`, `Family`, `Event`, `Place`, `Source`,
`Citation`, `Note`, `Repository`, `Media`, `Tag`) is a typed Pydantic model that
inherits an `Addressable` base carrying its REST collection name. The client is
generic over those models:

```python
from gramps_cli.client import GrampsClient
from gramps_cli.config import load_config
from gramps_cli.models import Person

with GrampsClient(load_config()) as c:
    person = c.get(Person, handle)
    person.gender = 0
    c.update(person)
```

`gramps_cli.editor.Editor` is the higher-level layer that resolves Gramps IDs to
handles and keeps relationship back-references consistent.

## Develop

```bash
uv pip install -e ".[dev]"
uv run poe quality   # format + lint + typecheck + metrics + tests
uv run pytest        # tests (80% coverage gate)
```

Strict toolchain: ruff + basedpyright (strict) + pytest. MIT licensed.
