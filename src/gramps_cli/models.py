"""Typed models for the Gramps Web API objects gramps-cli manipulates.

The Gramps API returns rich objects with many fields. We model only the
fields the CLI reads or writes, but every model allows and preserves extra
fields (``model_config = ConfigDict(extra="allow")``) so that a
GET -> mutate -> PUT round-trip never drops data the CLI didn't touch.

Gender encoding (Gramps ``Person.gender``): 0 = female, 1 = male, 2 = unknown.
"""

from __future__ import annotations

from enum import IntEnum
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field


class Gender(IntEnum):
    """Gramps person gender codes."""

    FEMALE = 0
    MALE = 1
    UNKNOWN = 2


class _GrampsObject(BaseModel):
    """Base for all Gramps objects: preserve unknown fields on round-trip."""

    model_config = ConfigDict(extra="allow")


class Addressable(_GrampsObject):
    """A top-level Gramps object addressable by handle under ``/api/<kind>/``."""

    #: REST collection name, e.g. "people" -> /api/people/. Set by subclasses.
    api_kind: ClassVar[str] = ""
    handle: str = ""


class Surname(_GrampsObject):
    """A single surname within a name."""

    class_name: str = Field(default="Surname", alias="_class")
    surname: str = ""
    prefix: str = ""
    primary: bool = True
    origintype: object = ""
    connector: str = ""


class Name(_GrampsObject):
    """A Gramps name (primary or alternate)."""

    class_name: str = Field(default="Name", alias="_class")
    first_name: str = ""
    suffix: str = ""
    surname_list: list[Surname] = Field(default_factory=list)
    type: object = "Birth Name"


class ChildRef(_GrampsObject):
    """Reference linking a child into a family.

    NOTE: ``frel``/``mrel`` are BARE STRINGS in the Gramps Web schema
    (e.g. "Birth"), not GrampsType objects. Sending an object there fails
    schema validation with HTTP 400.
    """

    class_name: str = Field(default="ChildRef", alias="_class")
    ref: str
    frel: str = "Birth"
    mrel: str = "Birth"
    citation_list: list[object] = Field(default_factory=list)
    note_list: list[object] = Field(default_factory=list)
    private: bool = False


class Person(Addressable):
    """A Gramps person."""

    api_kind: ClassVar[str] = "people"
    class_name: str = Field(default="Person", alias="_class")
    gramps_id: str = ""
    gender: int = Gender.UNKNOWN.value
    primary_name: Name = Field(default_factory=Name)
    alternate_names: list[Name] = Field(default_factory=list)
    family_list: list[str] = Field(default_factory=list)
    parent_family_list: list[str] = Field(default_factory=list)
    event_ref_list: list[EventRef] = Field(default_factory=list)
    note_list: list[str] = Field(default_factory=list)
    citation_list: list[str] = Field(default_factory=list)


class Family(Addressable):
    """A Gramps family (a partnership and its children)."""

    api_kind: ClassVar[str] = "families"
    class_name: str = Field(default="Family", alias="_class")
    gramps_id: str = ""
    father_handle: str | None = None
    mother_handle: str | None = None
    child_ref_list: list[ChildRef] = Field(default_factory=list)
    note_list: list[str] = Field(default_factory=list)
    citation_list: list[str] = Field(default_factory=list)
    attribute_list: list[object] = Field(default_factory=list)


class StyledText(_GrampsObject):
    """A Gramps note body: plain text plus optional inline formatting tags."""

    string: str = ""
    tags: list[object] = Field(default_factory=list)


class Note(Addressable):
    """A Gramps note (free text attached to another object)."""

    api_kind: ClassVar[str] = "notes"
    class_name: str = Field(default="Note", alias="_class")
    gramps_id: str = ""
    text: StyledText = Field(default_factory=StyledText)
    type: str = "General"
    format: int = 0


class Source(Addressable):
    """A Gramps source (a book, record, website that citations point at)."""

    api_kind: ClassVar[str] = "sources"
    class_name: str = Field(default="Source", alias="_class")
    gramps_id: str = ""
    title: str = ""
    author: str = ""
    pubinfo: str = ""
    abbrev: str = ""
    note_list: list[str] = Field(default_factory=list)
    media_list: list[object] = Field(default_factory=list)


class Citation(Addressable):
    """A Gramps citation: a specific reference into a source.

    ``confidence`` is 0-4 (very low / low / normal / high / very high);
    Gramps defaults to 2 (normal).
    """

    api_kind: ClassVar[str] = "citations"
    class_name: str = Field(default="Citation", alias="_class")
    gramps_id: str = ""
    source_handle: str = ""
    page: str = ""
    confidence: int = 2
    note_list: list[str] = Field(default_factory=list)
    media_list: list[object] = Field(default_factory=list)


class Date(_GrampsObject):
    """A Gramps date.

    The key field is ``dateval``: ``[day, month, year, slash]`` where ``slash``
    is a bool for dual-dated (Julian/Gregorian) years. A 0 component means
    "unknown" (e.g. ``[0, 0, 1899, False]`` = year only). The API computes
    ``sortval``/``year`` from ``dateval`` on write, so only ``dateval`` is
    needed to set a date. ``modifier`` (0 none / 1 before / 2 after / 3 about /
    4 range / 5 span) and ``quality`` are optional.
    """

    class_name: str = Field(default="Date", alias="_class")
    dateval: list[object] = Field(default_factory=lambda: [0, 0, 0, False])
    calendar: int = 0
    modifier: int = 0
    quality: int = 0
    text: str = ""


class EventRef(_GrampsObject):
    """Reference linking an event to a person/family, with a role."""

    class_name: str = Field(default="EventRef", alias="_class")
    ref: str
    role: str = "Primary"
    attribute_list: list[object] = Field(default_factory=list)
    citation_list: list[str] = Field(default_factory=list)
    note_list: list[str] = Field(default_factory=list)
    private: bool = False


class Event(Addressable):
    """A Gramps event (birth, death, marriage, etc.)."""

    api_kind: ClassVar[str] = "events"
    class_name: str = Field(default="Event", alias="_class")
    gramps_id: str = ""
    type: str = ""
    date: Date = Field(default_factory=Date)
    place: str = ""
    description: str = ""
    citation_list: list[str] = Field(default_factory=list)
    note_list: list[str] = Field(default_factory=list)
    media_list: list[object] = Field(default_factory=list)


class PlaceName(_GrampsObject):
    """A name for a place (places can have several over time)."""

    class_name: str = Field(default="PlaceName", alias="_class")
    value: str = ""
    lang: str = ""


class Place(Addressable):
    """A Gramps place."""

    api_kind: ClassVar[str] = "places"
    class_name: str = Field(default="Place", alias="_class")
    gramps_id: str = ""
    name: PlaceName = Field(default_factory=PlaceName)
    title: str = ""
    code: str = ""
    lat: str = ""
    long: str = ""
    place_type: str = ""
    note_list: list[str] = Field(default_factory=list)


class Repository(Addressable):
    """A Gramps repository (an archive/library holding sources)."""

    api_kind: ClassVar[str] = "repositories"
    class_name: str = Field(default="Repository", alias="_class")
    gramps_id: str = ""
    name: str = ""
    type: str = "Library"
    note_list: list[str] = Field(default_factory=list)


class Media(Addressable):
    """A Gramps media object (a file reference: path + mime + description)."""

    api_kind: ClassVar[str] = "media"
    class_name: str = Field(default="Media", alias="_class")
    gramps_id: str = ""
    path: str = ""
    mime: str = ""
    desc: str = ""
    date: Date = Field(default_factory=Date)
    note_list: list[str] = Field(default_factory=list)
    citation_list: list[str] = Field(default_factory=list)


class Tag(Addressable):
    """A Gramps tag (a colored label applied to objects)."""

    api_kind: ClassVar[str] = "tags"
    class_name: str = Field(default="Tag", alias="_class")
    name: str = ""
    color: str = "#000000000000"
    priority: int = 0


# Person.event_ref_list references EventRef, which is defined after Person.
Person.model_rebuild()
