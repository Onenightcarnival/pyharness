"""Records kept as files: what a session service without a LangGraph store writes to."""

from __future__ import annotations

import pytest

from pyxis_harness_sessions import NAMESPACE, TURNS, FileRecords


async def test_records_are_files_by_namespace_and_key(tmp_path):
    records = FileRecords(tmp_path)
    assert await records.aget(NAMESPACE, "s1") is None and await records.asearch(NAMESPACE) == []
    await records.aput(NAMESPACE, "s1", {"id": "s1", "title": "你好"})
    await records.aput(NAMESPACE, "s2", {"id": "s2"})
    await records.aput((*TURNS, "s1"), "r1", {"seq": 1})
    # The leading "pyharness" is not a directory.
    assert (tmp_path / "sessions" / "s1.json").is_file() and (tmp_path / "turns" / "s1" / "r1.json").is_file()
    found = await records.aget(NAMESPACE, "s1")
    assert (found.key, found.value, found.namespace) == ("s1", {"id": "s1", "title": "你好"}, NAMESPACE)
    assert {item.key for item in await records.asearch(NAMESPACE, limit=10)} == {"s1", "s2"}
    assert [item.key for item in await records.asearch((*TURNS, "s1"), limit=10)] == ["r1"]
    assert len(await records.asearch(NAMESPACE, limit=1)) == 1

    await records.aput(NAMESPACE, "s1", {"id": "s1", "title": "改了"})
    assert (await records.aget(NAMESPACE, "s1")).value["title"] == "改了"
    assert not [p for p in (tmp_path / "sessions").iterdir() if p.suffix != ".json"]  # no draft is left

    await records.adelete((*TURNS, "s1"), "r1")
    await records.adelete((*TURNS, "s1"), "r1")
    assert not (tmp_path / "turns").exists() and tmp_path.is_dir()  # emptied directories go, the root stays
    await records.adelete(NAMESPACE, "s1")
    assert [item.key for item in await records.asearch(NAMESPACE)] == ["s2"]


@pytest.mark.parametrize("name", ["", ".", "..", "a/b", "a\\b", "../x"])
async def test_a_name_is_one_path_segment(tmp_path, name):
    records = FileRecords(tmp_path)
    with pytest.raises(ValueError):
        await records.aput(NAMESPACE, name, {})
    with pytest.raises(ValueError):
        await records.aget((name,), "k")
