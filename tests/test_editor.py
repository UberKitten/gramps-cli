"""Tests for the integrity-safe editor (client mocked via respx)."""

from __future__ import annotations

import base64
import json
import time
from typing import cast

import httpx
import pytest
import respx

from gramps_cli.client import GrampsClient
from gramps_cli.config import Config
from gramps_cli.editor import Editor, EditorError
from gramps_cli.models import Gender

HOST = "http://test.local"


def _jwt() -> str:
    payload = base64.urlsafe_b64encode(json.dumps({"exp": int(time.time()) + 3600}).encode()).rstrip(b"=").decode()
    return f"h.{payload}.s"


@pytest.fixture
def editor(config: Config) -> Editor:
    return Editor(GrampsClient(config))


def _index(router: respx.Router) -> None:
    """Mock token + the list endpoints the editor indexes on first use."""
    router.post("/api/token/").mock(return_value=httpx.Response(200, json={"access_token": _jwt()}))
    router.get("/api/people/").mock(
        return_value=httpx.Response(
            200,
            json=[
                {"_class": "Person", "handle": "pa", "gramps_id": "I0001"},
                {"_class": "Person", "handle": "pb", "gramps_id": "I0002"},
                {"_class": "Person", "handle": "pc", "gramps_id": "I0003"},
            ],
        )
    )
    router.get("/api/families/").mock(
        return_value=httpx.Response(
            200,
            json=[{"_class": "Family", "handle": "fa", "gramps_id": "F0001"}],
        )
    )


@respx.mock
def test_resolve_unknown_id_raises(editor: Editor) -> None:
    _index(respx.mock)
    with pytest.raises(EditorError, match="No person"):
        editor.person_handle("I9999")


@respx.mock
def test_set_gender(editor: Editor) -> None:
    _index(respx.mock)
    respx.get("/api/people/pa").mock(
        return_value=httpx.Response(200, json={"_class": "Person", "handle": "pa", "gender": 2})
    )
    put = respx.put("/api/people/pa").mock(return_value=httpx.Response(200, json={}))
    editor.set_gender("I0001", Gender.FEMALE)
    assert put.called


@respx.mock
def test_married_name_adds_birth_alternate(editor: Editor) -> None:
    _index(respx.mock)
    respx.get("/api/people/pa").mock(
        return_value=httpx.Response(
            200,
            json={
                "_class": "Person",
                "handle": "pa",
                "primary_name": {"_class": "Name", "first_name": "Jane Doe", "surname_list": []},
                "alternate_names": [],
            },
        )
    )
    captured: dict[str, object] = {}

    def _capture(request: httpx.Request) -> httpx.Response:
        body = cast("dict[str, object]", json.loads(request.content))
        captured.update(body)
        return httpx.Response(200, json={})

    respx.put("/api/people/pa").mock(side_effect=_capture)
    editor.set_married_name("I0001", "Jane", "Smith", "Doe")

    assert captured["primary_name"]["surname_list"][0]["surname"] == "Smith"  # type: ignore[index]
    alts = captured["alternate_names"]
    assert any(a["surname_list"][0]["surname"] == "Doe" for a in alts)  # type: ignore[index]


@respx.mock
def test_add_child_updates_both_sides(editor: Editor) -> None:
    _index(respx.mock)
    respx.get("/api/families/fa").mock(
        return_value=httpx.Response(
            200,
            json={"_class": "Family", "handle": "fa", "child_ref_list": []},
        )
    )
    respx.get("/api/people/pc").mock(
        return_value=httpx.Response(
            200,
            json={"_class": "Person", "handle": "pc", "parent_family_list": []},
        )
    )
    fam_put = respx.put("/api/families/fa").mock(return_value=httpx.Response(200, json={}))
    person_put = respx.put("/api/people/pc").mock(return_value=httpx.Response(200, json={}))

    editor.add_child("F0001", "I0003")

    assert fam_put.called  # child_ref_list side
    assert person_put.called  # parent_family_list side


@respx.mock
def test_add_child_idempotent(editor: Editor) -> None:
    _index(respx.mock)
    respx.get("/api/families/fa").mock(
        return_value=httpx.Response(
            200,
            json={
                "_class": "Family",
                "handle": "fa",
                "child_ref_list": [{"_class": "ChildRef", "ref": "pc"}],
            },
        )
    )
    respx.get("/api/people/pc").mock(
        return_value=httpx.Response(
            200,
            json={"_class": "Person", "handle": "pc", "parent_family_list": ["fa"]},
        )
    )
    fam_put = respx.put("/api/families/fa").mock(return_value=httpx.Response(200, json={}))
    person_put = respx.put("/api/people/pc").mock(return_value=httpx.Response(200, json={}))

    editor.add_child("F0001", "I0003")

    assert not fam_put.called  # already linked -> no write
    assert not person_put.called


@respx.mock
def test_set_surname_and_first_name(editor: Editor) -> None:
    _index(respx.mock)
    respx.get("/api/people/pa").mock(
        return_value=httpx.Response(
            200,
            json={
                "_class": "Person",
                "handle": "pa",
                "primary_name": {"_class": "Name", "first_name": "Old", "surname_list": []},
            },
        )
    )
    put = respx.put("/api/people/pa").mock(return_value=httpx.Response(200, json={}))
    editor.set_surname("I0001", "Newsurname")
    editor.set_first_name("I0001", "Newfirst")
    assert put.call_count == 2


@respx.mock
def test_add_alternate_name_idempotent(editor: Editor) -> None:
    _index(respx.mock)
    respx.get("/api/people/pa").mock(
        return_value=httpx.Response(
            200,
            json={
                "_class": "Person",
                "handle": "pa",
                "alternate_names": [
                    {
                        "_class": "Name",
                        "first_name": "Jane",
                        "surname_list": [{"_class": "Surname", "surname": "Doe"}],
                    }
                ],
            },
        )
    )
    put = respx.put("/api/people/pa").mock(return_value=httpx.Response(200, json={}))
    editor.add_alternate_name("I0001", "Jane", "Doe", "Birth Name")
    assert not put.called  # already present -> no write


@respx.mock
def test_set_parent_mother_slot(editor: Editor) -> None:
    _index(respx.mock)
    respx.get("/api/families/fa").mock(return_value=httpx.Response(200, json={"_class": "Family", "handle": "fa"}))
    respx.get("/api/people/pb").mock(
        return_value=httpx.Response(200, json={"_class": "Person", "handle": "pb", "family_list": []})
    )
    fam_put = respx.put("/api/families/fa").mock(return_value=httpx.Response(200, json={}))
    person_put = respx.put("/api/people/pb").mock(return_value=httpx.Response(200, json={}))
    editor.set_parent("F0001", "I0002", as_father=False)
    assert fam_put.called
    assert person_put.called


@respx.mock
def test_unknown_family_id_raises(editor: Editor) -> None:
    _index(respx.mock)
    with pytest.raises(EditorError, match="No family"):
        editor.family_handle("F9999")


@respx.mock
def test_create_partnership(editor: Editor) -> None:
    _index(respx.mock)
    respx.post("/api/families/").mock(return_value=httpx.Response(201, json={"handle": "newfam"}))
    respx.get("/api/families/newfam").mock(
        return_value=httpx.Response(200, json={"_class": "Family", "handle": "newfam"})
    )
    respx.get("/api/people/pa").mock(
        return_value=httpx.Response(200, json={"_class": "Person", "handle": "pa", "family_list": []})
    )
    respx.get("/api/people/pb").mock(
        return_value=httpx.Response(200, json={"_class": "Person", "handle": "pb", "family_list": []})
    )
    respx.put("/api/families/newfam").mock(return_value=httpx.Response(200, json={}))
    respx.put("/api/people/pa").mock(return_value=httpx.Response(200, json={}))
    respx.put("/api/people/pb").mock(return_value=httpx.Response(200, json={}))

    assert editor.create_partnership("I0001", "I0002") == "newfam"


@respx.mock
def test_add_note_attaches_to_person(editor: Editor) -> None:
    _index(respx.mock)
    note_post = respx.post("/api/notes/").mock(
        return_value=httpx.Response(201, json={"handle": "note1"})
    )
    respx.get("/api/people/pa").mock(
        return_value=httpx.Response(200, json={"_class": "Person", "handle": "pa", "note_list": []})
    )
    person_put = respx.put("/api/people/pa").mock(return_value=httpx.Response(200, json={}))

    handle = editor.add_note("I0001", "a test note")

    assert handle == "note1"
    assert note_post.called
    assert person_put.called


@respx.mock
def test_add_citation_creates_source_and_links(editor: Editor) -> None:
    _index(respx.mock)
    respx.get("/api/sources/").mock(return_value=httpx.Response(200, json=[]))  # no existing
    src_post = respx.post("/api/sources/").mock(
        return_value=httpx.Response(201, json={"handle": "src1"})
    )
    cite_post = respx.post("/api/citations/").mock(
        return_value=httpx.Response(201, json={"handle": "cit1"})
    )
    respx.get("/api/people/pa").mock(
        return_value=httpx.Response(
            200, json={"_class": "Person", "handle": "pa", "citation_list": []}
        )
    )
    person_put = respx.put("/api/people/pa").mock(return_value=httpx.Response(200, json={}))

    handle = editor.add_citation("I0001", "Census 1900", page="p.5")

    assert handle == "cit1"
    assert src_post.called
    assert cite_post.called
    assert person_put.called


@respx.mock
def test_add_citation_reuses_existing_source(editor: Editor) -> None:
    _index(respx.mock)
    respx.get("/api/sources/").mock(
        return_value=httpx.Response(
            200, json=[{"_class": "Source", "handle": "src-existing", "title": "Census 1900"}]
        )
    )
    src_post = respx.post("/api/sources/").mock(
        return_value=httpx.Response(201, json={"handle": "should-not-create"})
    )
    captured: dict[str, object] = {}

    def _capture_cite(request: httpx.Request) -> httpx.Response:
        captured.update(cast("dict[str, object]", json.loads(request.content)))
        return httpx.Response(201, json={"handle": "cit1"})

    respx.post("/api/citations/").mock(side_effect=_capture_cite)
    respx.get("/api/people/pa").mock(
        return_value=httpx.Response(
            200, json={"_class": "Person", "handle": "pa", "citation_list": []}
        )
    )
    respx.put("/api/people/pa").mock(return_value=httpx.Response(200, json={}))

    editor.add_citation("I0001", "Census 1900")

    assert not src_post.called  # reused existing source
    assert captured["source_handle"] == "src-existing"


@respx.mock
def test_add_event_with_date_and_place(editor: Editor) -> None:
    _index(respx.mock)
    respx.get("/api/places/").mock(return_value=httpx.Response(200, json=[]))  # no existing place
    place_post = respx.post("/api/places/").mock(
        return_value=httpx.Response(201, json={"handle": "place1"})
    )
    captured: dict[str, object] = {}

    def _capture_event(request: httpx.Request) -> httpx.Response:
        captured.update(cast("dict[str, object]", json.loads(request.content)))
        return httpx.Response(201, json={"handle": "ev1"})

    respx.post("/api/events/").mock(side_effect=_capture_event)
    respx.get("/api/people/pa").mock(
        return_value=httpx.Response(
            200, json={"_class": "Person", "handle": "pa", "event_ref_list": []}
        )
    )
    person_put = respx.put("/api/people/pa").mock(return_value=httpx.Response(200, json={}))

    handle = editor.add_event("I0001", "Birth", date="3 Jul 1899", place="Springfield")

    assert handle == "ev1"
    assert place_post.called
    assert person_put.called
    assert captured["place"] == "place1"
    assert captured["date"]["dateval"] == [3, 7, 1899, False]  # type: ignore[index]


@respx.mock
def test_find_or_create_place_reuses(editor: Editor) -> None:
    _index(respx.mock)
    respx.get("/api/places/").mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    "_class": "Place",
                    "handle": "p-existing",
                    "title": "Springfield",
                    "name": {"_class": "PlaceName", "value": "Springfield"},
                }
            ],
        )
    )
    post = respx.post("/api/places/").mock(return_value=httpx.Response(201, json={"handle": "new"}))
    assert editor.find_or_create_place("Springfield") == "p-existing"
    assert not post.called
