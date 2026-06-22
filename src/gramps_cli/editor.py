"""High-level editing operations with relationship integrity baked in.

The Gramps API is raw CRUD: it does NOT maintain back-references. Linking a
child to a family requires updating BOTH the family's ``child_ref_list`` and
the child's ``parent_family_list``; making someone a spouse requires updating
BOTH the family's ``father_handle``/``mother_handle`` and the person's
``family_list``. Every operation here keeps both sides consistent, and each is
idempotent (re-running it is a no-op).

The editor resolves human-facing Gramps IDs (``I0001``, ``F0001``) to internal
handles, so callers and the CLI work in IDs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from gramps_cli.dates import parse_dateval
from gramps_cli.models import (
    ChildRef,
    Citation,
    Date,
    Event,
    EventRef,
    Family,
    Name,
    Note,
    Person,
    Place,
    PlaceName,
    Source,
    StyledText,
    Surname,
)

if TYPE_CHECKING:
    from gramps_cli.client import GrampsClient
    from gramps_cli.models import Gender


class EditorError(RuntimeError):
    """Raised when an edit cannot be resolved (e.g. unknown Gramps ID)."""


class Editor:
    """Stateful helper that resolves IDs and performs integrity-safe edits."""

    def __init__(self, client: GrampsClient) -> None:
        super().__init__()
        self.client = client
        self._people_by_id: dict[str, str] = {}
        self._families_by_id: dict[str, str] = {}
        self._loaded = False

    # -- id resolution ----------------------------------------------------

    def _ensure_index(self) -> None:
        if self._loaded:
            return
        self._people_by_id = {p.gramps_id: p.handle for p in self.client.list_all(Person)}
        self._families_by_id = {f.gramps_id: f.handle for f in self.client.list_all(Family)}
        self._loaded = True

    def person_handle(self, gramps_id: str) -> str:
        """Resolve a person Gramps ID (e.g. I0001) to a handle."""
        self._ensure_index()
        handle = self._people_by_id.get(gramps_id)
        if handle is None:
            raise EditorError(f"No person with Gramps ID {gramps_id!r}")
        return handle

    def family_handle(self, gramps_id: str) -> str:
        """Resolve a family Gramps ID (e.g. F0001) to a handle."""
        self._ensure_index()
        handle = self._families_by_id.get(gramps_id)
        if handle is None:
            raise EditorError(f"No family with Gramps ID {gramps_id!r}")
        return handle

    # -- person fields ----------------------------------------------------

    def set_gender(self, person_id: str, gender: Gender) -> None:
        """Set a person's gender."""
        person = self.client.get(Person, self.person_handle(person_id))
        person.gender = gender.value
        self.client.update(person)

    def set_surname(self, person_id: str, surname: str) -> None:
        """Replace a person's primary surname (single surname)."""
        person = self.client.get(Person, self.person_handle(person_id))
        person.primary_name.surname_list = [Surname(surname=surname)]
        self.client.update(person)

    def set_first_name(self, person_id: str, first_name: str) -> None:
        """Set a person's primary given name."""
        person = self.client.get(Person, self.person_handle(person_id))
        person.primary_name.first_name = first_name
        self.client.update(person)

    def add_alternate_name(self, person_id: str, first_name: str, surname: str, name_type: str) -> None:
        """Append an alternate name (e.g. a birth/maiden name) if not present."""
        person = self.client.get(Person, self.person_handle(person_id))
        if _has_alternate(person, first_name, surname):
            return
        person.alternate_names.append(
            Name(first_name=first_name, surname_list=[Surname(surname=surname)], type=name_type)
        )
        self.client.update(person)

    def set_married_name(self, person_id: str, first_name: str, married_surname: str, maiden_surname: str) -> None:
        """Apply the maiden->married convention in one call.

        Primary name becomes ``first_name married_surname`` (type "Married
        Name"); the maiden name is preserved as a "Birth Name" alternate.
        """
        person = self.client.get(Person, self.person_handle(person_id))
        person.primary_name.first_name = first_name
        person.primary_name.surname_list = [Surname(surname=married_surname)]
        person.primary_name.type = "Married Name"
        if not _has_alternate(person, first_name, maiden_surname):
            person.alternate_names.append(
                Name(
                    first_name=first_name,
                    surname_list=[Surname(surname=maiden_surname)],
                    type="Birth Name",
                )
            )
        self.client.update(person)

    # -- relationships ----------------------------------------------------

    def add_child(self, family_id: str, child_id: str) -> None:
        """Link a child into a family, updating BOTH sides idempotently."""
        family_handle = self.family_handle(family_id)
        child_handle = self.person_handle(child_id)

        family = self.client.get(Family, family_handle)
        if not any(ref.ref == child_handle for ref in family.child_ref_list):
            family.child_ref_list.append(ChildRef(ref=child_handle))
            self.client.update(family)

        child = self.client.get(Person, child_handle)
        if family_handle not in child.parent_family_list:
            child.parent_family_list.append(family_handle)
            self.client.update(child)

    def set_parent(self, family_id: str, person_id: str, *, as_father: bool) -> None:
        """Set a family's father/mother and update the person's family_list.

        ``as_father`` chooses the slot; the slots do not assert gender.
        """
        family_handle = self.family_handle(family_id)
        person_handle = self.person_handle(person_id)

        family = self.client.get(Family, family_handle)
        if as_father:
            family.father_handle = person_handle
        else:
            family.mother_handle = person_handle
        self.client.update(family)

        person = self.client.get(Person, person_handle)
        if family_handle not in person.family_list:
            person.family_list.append(family_handle)
            self.client.update(person)

    def create_partnership(self, partner_a_id: str, partner_b_id: str) -> str:
        """Create a new family with two partners; return its handle.

        ``partner_a`` goes in the father slot, ``partner_b`` in the mother
        slot (slots are positional, not gendered). Both people get the new
        family in their ``family_list``.
        """
        new_handle = self.client.create(Family())
        # set_parent needs IDs; refresh index so the new family resolves,
        # but we already have the handle, so operate by handle directly.
        self._set_parent_by_handle(new_handle, self.person_handle(partner_a_id), as_father=True)
        self._set_parent_by_handle(new_handle, self.person_handle(partner_b_id), as_father=False)
        return new_handle

    def _set_parent_by_handle(self, family_handle: str, person_handle: str, *, as_father: bool) -> None:
        family = self.client.get(Family, family_handle)
        if as_father:
            family.father_handle = person_handle
        else:
            family.mother_handle = person_handle
        self.client.update(family)

        person = self.client.get(Person, person_handle)
        if family_handle not in person.family_list:
            person.family_list.append(family_handle)
            self.client.update(person)

    # -- attachments: notes, sources, citations ---------------------------

    def add_note(self, person_id: str, text: str, *, note_type: str = "General") -> str:
        """Create a note and attach it to a person; return the note handle."""
        person_handle = self.person_handle(person_id)
        note_handle = self.client.create(
            Note(text=StyledText(string=text), type=note_type)
        )
        person = self.client.get(Person, person_handle)
        if note_handle not in person.note_list:
            person.note_list.append(note_handle)
            self.client.update(person)
        return note_handle

    def find_or_create_source(self, title: str, *, author: str = "") -> str:
        """Return the handle of a source with this title, creating it if absent."""
        for source in self.client.list_all(Source):
            if source.title == title:
                return source.handle
        return self.client.create(Source(title=title, author=author))

    def add_citation(
        self,
        person_id: str,
        source_title: str,
        *,
        page: str = "",
        confidence: int = 2,
        author: str = "",
    ) -> str:
        """Cite a source on a person.

        Finds or creates the source by title, creates a citation into it, and
        attaches the citation to the person. Returns the citation handle.
        """
        person_handle = self.person_handle(person_id)
        source_handle = self.find_or_create_source(source_title, author=author)
        citation_handle = self.client.create(
            Citation(source_handle=source_handle, page=page, confidence=confidence)
        )
        person = self.client.get(Person, person_handle)
        if citation_handle not in person.citation_list:
            person.citation_list.append(citation_handle)
            self.client.update(person)
        return citation_handle

    # -- events, places ---------------------------------------------------

    def find_or_create_place(self, name: str) -> str:
        """Return the handle of a place with this name, creating it if absent."""
        for place in self.client.list_all(Place):
            if name in {place.name.value, place.title}:
                return place.handle
        return self.client.create(Place(name=PlaceName(value=name), title=name))

    def add_event(
        self,
        person_id: str,
        event_type: str,
        *,
        date: str = "",
        place: str = "",
        description: str = "",
        role: str = "Primary",
    ) -> str:
        """Create an event and attach it to a person via an event reference.

        ``date`` is a human string (see :mod:`gramps_cli.dates`); ``place`` is a
        place name (found or created). Returns the new event handle.
        """
        person_handle = self.person_handle(person_id)
        event = Event(type=event_type, description=description)
        if date:
            event.date = Date(dateval=parse_dateval(date))
        if place:
            event.place = self.find_or_create_place(place)
        event_handle = self.client.create(event)

        person = self.client.get(Person, person_handle)
        if not any(ref.ref == event_handle for ref in person.event_ref_list):
            person.event_ref_list.append(EventRef(ref=event_handle, role=role))
            self.client.update(person)
        return event_handle


def _has_alternate(person: Person, first_name: str, surname: str) -> bool:
    """True if the person already has an alternate name with this first+surname."""
    for name in person.alternate_names:
        same_first = name.first_name == first_name
        same_surname = any(s.surname == surname for s in name.surname_list)
        if same_first and same_surname:
            return True
    return False
