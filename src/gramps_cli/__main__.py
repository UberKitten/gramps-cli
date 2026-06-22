"""gramps-cli command-line interface.

Command groups:
* ``person``  — read and edit people (name, surname, gender, names)
* ``rel``     — relationships (marry, add-child, set-parent)
* ``attach``  — citations, notes, media on a person

Global behavior: ``--json`` prints machine-readable output; config comes from
``~/.config/gramps-cli/config.toml`` or ``GRAMPS_HOST``/``GRAMPS_USER``/
``GRAMPS_PASSWORD`` environment variables.
"""

from __future__ import annotations

import json as _json
import sys
from typing import Annotated, cast

import typer

from gramps_cli.client import ApiError, GrampsClient
from gramps_cli.config import ConfigError, load_config
from gramps_cli.editor import Editor, EditorError
from gramps_cli.models import Citation, Event, Family, Gender, Note, Person, Place, Source

app = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    help="Edit a Gramps Web family tree from the command line.",
)
person_app = typer.Typer(no_args_is_help=True, help="Read and edit people.")
rel_app = typer.Typer(no_args_is_help=True, help="Edit relationships.")
attach_app = typer.Typer(no_args_is_help=True, help="Attach notes and citations to people.")
event_app = typer.Typer(no_args_is_help=True, help="Add life events (birth, death, etc.).")
app.add_typer(person_app, name="person")
app.add_typer(rel_app, name="rel")
app.add_typer(attach_app, name="attach")
app.add_typer(event_app, name="event")

_GENDER_MAP = {"f": Gender.FEMALE, "m": Gender.MALE, "u": Gender.UNKNOWN}


def _editor() -> Editor:
    """Construct an Editor from resolved config, exiting cleanly on error."""
    try:
        config = load_config()
    except ConfigError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(2) from exc
    return Editor(GrampsClient(config))


def _run(action: object) -> None:
    """Run a callable, mapping API/editor errors to clean CLI exits."""
    try:
        action()  # type: ignore[operator]
    except (ApiError, EditorError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc


# -- person commands ------------------------------------------------------


@person_app.command("show")
def person_show(
    gramps_id: Annotated[str, typer.Argument(help="Person Gramps ID, e.g. I0001")],
    *,
    as_json: Annotated[bool, typer.Option("--json", help="Output JSON.")] = False,
) -> None:
    """Show a person's name, gender, and family links."""
    editor = _editor()

    def go() -> None:
        person = editor.client.get(Person, editor.person_handle(gramps_id))
        surname = "".join(s.surname for s in person.primary_name.surname_list)
        gender = Gender(person.gender).name.lower()
        if as_json:
            payload = {
                "gramps_id": person.gramps_id,
                "first_name": person.primary_name.first_name,
                "surname": surname,
                "gender": gender,
                "spouse_families": person.family_list,
                "parent_families": person.parent_family_list,
            }
            typer.echo(_json.dumps(payload))
        else:
            typer.echo(f"{person.gramps_id}  {person.primary_name.first_name} {surname}  [{gender}]")

    _run(go)


@person_app.command("set-name")
def person_set_name(
    gramps_id: Annotated[str, typer.Argument(help="Person Gramps ID.")],
    *,
    first: Annotated[str | None, typer.Option(help="New given name.")] = None,
    surname: Annotated[str | None, typer.Option(help="New primary surname.")] = None,
) -> None:
    """Set a person's given name and/or primary surname."""
    editor = _editor()

    def go() -> None:
        if first is not None:
            editor.set_first_name(gramps_id, first)
        if surname is not None:
            editor.set_surname(gramps_id, surname)
        if first is None and surname is None:
            typer.echo("nothing to do: pass --first and/or --surname", err=True)
            raise typer.Exit(2)
        typer.echo(f"updated {gramps_id}")

    _run(go)


@person_app.command("set-gender")
def person_set_gender(
    gramps_id: Annotated[str, typer.Argument(help="Person Gramps ID.")],
    gender: Annotated[str, typer.Argument(help="f (female), m (male), or u (unknown).")],
) -> None:
    """Set a person's gender (f/m/u)."""
    editor = _editor()
    key = gender.lower()[:1]
    if key not in _GENDER_MAP:
        typer.echo("error: gender must be f, m, or u", err=True)
        raise typer.Exit(2)

    def go() -> None:
        editor.set_gender(gramps_id, _GENDER_MAP[key])
        typer.echo(f"{gramps_id} gender -> {_GENDER_MAP[key].name.lower()}")

    _run(go)


@person_app.command("married-name")
def person_married_name(
    gramps_id: Annotated[str, typer.Argument(help="Person Gramps ID.")],
    *,
    first: Annotated[str, typer.Option(help="Given name.")],
    married: Annotated[str, typer.Option(help="Married (primary) surname.")],
    maiden: Annotated[str, typer.Option(help="Maiden surname, kept as birth-name alternate.")],
) -> None:
    """Apply the maiden->married convention (primary married + birth alternate)."""
    editor = _editor()

    def go() -> None:
        editor.set_married_name(gramps_id, first, married, maiden)
        typer.echo(f"{gramps_id}: {first} {married} (married), {first} {maiden} (birth)")

    _run(go)


# -- relationship commands ------------------------------------------------


@rel_app.command("marry")
def rel_marry(
    partner_a: Annotated[str, typer.Argument(help="First partner Gramps ID.")],
    partner_b: Annotated[str, typer.Argument(help="Second partner Gramps ID.")],
) -> None:
    """Create a partnership (family) between two people."""
    editor = _editor()

    def go() -> None:
        handle = editor.create_partnership(partner_a, partner_b)
        typer.echo(f"created family linking {partner_a} + {partner_b} ({handle[:8]}...)")

    _run(go)


@rel_app.command("add-child")
def rel_add_child(
    family_id: Annotated[str, typer.Argument(help="Family Gramps ID, e.g. F0001.")],
    child_id: Annotated[str, typer.Argument(help="Child person Gramps ID.")],
) -> None:
    """Add a child to a family (updates both sides)."""
    editor = _editor()

    def go() -> None:
        editor.add_child(family_id, child_id)
        typer.echo(f"linked {child_id} as child of {family_id}")

    _run(go)


@rel_app.command("set-parent")
def rel_set_parent(
    family_id: Annotated[str, typer.Argument(help="Family Gramps ID.")],
    person_id: Annotated[str, typer.Argument(help="Parent person Gramps ID.")],
    *,
    father: Annotated[bool, typer.Option("--father/--mother", help="Which slot.")] = True,
) -> None:
    """Set a family's father or mother slot (slots are positional, not gendered)."""
    editor = _editor()

    def go() -> None:
        editor.set_parent(family_id, person_id, as_father=father)
        slot = "father" if father else "mother"
        typer.echo(f"set {person_id} as {slot} of {family_id}")

    _run(go)


# -- attach commands ------------------------------------------------------


@attach_app.command("note")
def attach_note(
    gramps_id: Annotated[str, typer.Argument(help="Person Gramps ID.")],
    text: Annotated[str, typer.Argument(help="Note text.")],
    *,
    note_type: Annotated[str, typer.Option("--type", help="Note type label.")] = "General",
) -> None:
    """Attach a free-text note to a person."""
    editor = _editor()

    def go() -> None:
        handle = editor.add_note(gramps_id, text, note_type=note_type)
        typer.echo(f"added note to {gramps_id} ({handle[:8]}...)")

    _run(go)


@attach_app.command("cite")
def attach_cite(
    gramps_id: Annotated[str, typer.Argument(help="Person Gramps ID.")],
    source_title: Annotated[str, typer.Argument(help="Source title (found or created).")],
    *,
    page: Annotated[str, typer.Option(help="Page / locator within the source.")] = "",
    author: Annotated[str, typer.Option(help="Source author (only used if created).")] = "",
    confidence: Annotated[int, typer.Option(help="0-4 (very low..very high); default 2.")] = 2,
) -> None:
    """Cite a source on a person (finds or creates the source by title)."""
    editor = _editor()

    def go() -> None:
        handle = editor.add_citation(
            gramps_id, source_title, page=page, confidence=confidence, author=author
        )
        typer.echo(f"cited {source_title!r} on {gramps_id} ({handle[:8]}...)")

    _run(go)


# -- event commands -------------------------------------------------------


@event_app.command("add")
def event_add(
    gramps_id: Annotated[str, typer.Argument(help="Person Gramps ID.")],
    event_type: Annotated[str, typer.Argument(help="Event type, e.g. Birth, Death, Baptism.")],
    *,
    date: Annotated[str, typer.Option(help="Date, e.g. '1899', '3 Jul 1899', '1899-07-03'.")] = "",
    place: Annotated[str, typer.Option(help="Place name (found or created).")] = "",
    description: Annotated[str, typer.Option(help="Free-text description.")] = "",
) -> None:
    """Add a life event (with optional date and place) to a person."""
    editor = _editor()

    def go() -> None:
        handle = editor.add_event(
            gramps_id, event_type, date=date, place=place, description=description
        )
        bits = [event_type]
        if date:
            bits.append(f"date={date}")
        if place:
            bits.append(f"place={place}")
        typer.echo(f"added {' '.join(bits)} event to {gramps_id} ({handle[:8]}...)")

    _run(go)


# -- top-level: search, relation, delete ----------------------------------


@app.command("search")
def search(
    query: Annotated[str, typer.Argument(help="Text to search for across the tree.")],
    *,
    limit: Annotated[int, typer.Option(help="Max results.")] = 20,
) -> None:
    """Full-text search across the tree."""
    editor = _editor()

    def go() -> None:
        results = editor.client.search(query, pagesize=limit)
        if not results:
            typer.echo("(no results)")
            return
        for r in results:
            otype = str(r.get("object_type", "?"))
            obj = r.get("object", r)
            gid = cast("dict[str, object]", obj).get("gramps_id", "") if isinstance(obj, dict) else ""
            typer.echo(f"{otype:10} {gid!s}")

    _run(go)


@app.command("relation")
def relation(
    person_a: Annotated[str, typer.Argument(help="First person Gramps ID.")],
    person_b: Annotated[str, typer.Argument(help="Second person Gramps ID.")],
) -> None:
    """Show the kinship relationship between two people."""
    editor = _editor()

    def go() -> None:
        ha = editor.person_handle(person_a)
        hb = editor.person_handle(person_b)
        result = editor.client.relation(ha, hb)
        rel = result.get("relationship_string") or "(no direct relationship found)"
        typer.echo(f"{person_a} -> {person_b}: {rel}")

    _run(go)


_KINDS = {
    "person": Person,
    "family": Family,
    "event": Event,
    "place": Place,
    "source": Source,
    "citation": Citation,
    "note": Note,
}


@app.command("delete")
def delete(
    kind: Annotated[str, typer.Argument(help="Object kind: person/family/event/place/source/citation/note.")],
    handle: Annotated[str, typer.Argument(help="The object's handle (not Gramps ID).")],
    *,
    yes: Annotated[bool, typer.Option("--yes", help="Skip the confirmation prompt.")] = False,
) -> None:
    """Delete an object by handle. Asks for confirmation unless --yes."""
    model = _KINDS.get(kind.lower())
    if model is None:
        typer.echo(f"error: unknown kind {kind!r}; choose from {', '.join(_KINDS)}", err=True)
        raise typer.Exit(2)
    if not yes:
        typer.confirm(f"Delete {kind} {handle}?", abort=True)
    editor = _editor()

    def go() -> None:
        editor.client.delete(model, handle)
        typer.echo(f"deleted {kind} {handle}")

    _run(go)


def main() -> None:
    """Entry point."""
    try:
        app()
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
