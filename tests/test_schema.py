# Copyright (c) 2026 Richard Graham. MIT License: see LICENSE.
"""The schemas of the config file and of a layout file, against the script.

An editor completes and checks the files by them.

The script decides: the schema has to list the names it takes, and flag each mistake that it
names. It may be stricter, as it is with a null, which the script takes for a key left out.
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

import pytest
from jsonschema import Draft7Validator

from statusline import ROOT, STATUSLINE, printed, run

if TYPE_CHECKING:
    from pathlib import Path

    from statusline import JsonObject

FILE = ROOT / "schemas" / "config.schema.json"
SCHEMA: JsonObject = json.loads(FILE.read_text())
LAYOUT_FILE = ROOT / "schemas" / "layout.schema.json"
LAYOUT_SCHEMA: JsonObject = json.loads(LAYOUT_FILE.read_text())
LOKI = "http://127.0.0.1:3000/api/datasources/proxy/uid/loki/loki/api/v1/query"


def script_says(runtime_dir: Path, config: object = None) -> JsonObject:
    """Return what `--json` prints for a config: the names it takes, and its problems."""
    (runtime_dir / "config.json").write_text(json.dumps({} if config is None else config))
    args = ("--json",)
    result = run(STATUSLINE, "", columns=100, runtime_dir=runtime_dir, loki_url=None, args=args)
    said: JsonObject = json.loads(printed(result))
    return said


@pytest.mark.parametrize("file", [FILE, LAYOUT_FILE], ids=["config", "layout"])
def test_each_schema_is_one_at_the_address_it_gives(file: Path) -> None:
    """It follows draft 7, the newest that VS Code supports in full, and is on main."""
    schema = json.loads(file.read_text())
    Draft7Validator.check_schema(schema)
    repository, _, path = schema["$id"].partition("/main/")
    assert repository == "https://raw.githubusercontent.com/Machai-Kydoimos/claude-statusline"
    assert ROOT / path == file


def test_the_schema_has_the_scripts_names_in_its_order(runtime_dir: Path) -> None:
    """A level, a layout or a segment added to the script comes with a line on what it shows."""
    said = script_says(runtime_dir)
    keys = SCHEMA["properties"]
    assert keys["level"]["enum"] == said["levels"]
    assert keys["wording"]["enum"] == said["wordings"]
    assert len(keys["wording"]["enumDescriptions"]) == len(said["wordings"])
    assert keys["wording"]["default"] == said["wording"]  # what a config that has none gets
    own = keys["layout"]["anyOf"][0]
    assert dict(zip(own["enum"], own["enumDescriptions"], strict=True)) == said["layouts_about"]
    segments = [segment["name"] for segment in said["segments"]]
    assert list(keys["show"]["properties"]) == [*said["lines"], *said["groups"], *segments]
    described = [*keys.values(), *keys["show"]["properties"].values()]
    assert all(entry["description"] for entry in described)
    # In a layout, a detail comes with its segment
    placed = LAYOUT_SCHEMA["definitions"]["name"]
    assert placed["enum"] == [*said["lines"], *(name for name in segments if "." not in name)]
    assert len(placed["enumDescriptions"]) == len(placed["enum"])


@pytest.mark.parametrize(
    "config",
    [
        {},
        {"$schema": SCHEMA["$id"]},
        {"level": "lean", "layout": "columns", "loki": LOKI},
        {"wording": "medium"},
        {"show": {"money": False, "where": True, "5h.spend": True, "context.compact": False}},
        {"loki": "https://loki.example.org/loki/api/v1/query"},
    ],
)
def test_both_take_a_config_without_mistakes(config: JsonObject, runtime_dir: Path) -> None:
    """The schema finds nothing, and the script neither, `$schema` included."""
    assert not list(Draft7Validator(SCHEMA).iter_errors(config))
    assert script_says(runtime_dir, config)["problems"] == []


@pytest.mark.parametrize(
    "config",
    [
        [],
        {"levle": "lean"},
        {"level": "loud"},
        {"level": 5},
        {"layout": "Wide"},
        {"layout": ["lines"]},
        {"wording": "loud"},
        {"wording": 1},
        {"show": ["cost"]},
        {"show": {"cahce": False}},
        {"show": {"cost": "no"}},
        {"show": {"cost": None}},
        {"loki": True},
        {"loki": "localhost:3000"},
        {"loki": "http://127.0.0.1:3000/a b"},
    ],
)
def test_both_flag_a_mistake(config: object, runtime_dir: Path) -> None:
    """An editor marks it as it is typed, before the status line has to say so."""
    assert list(Draft7Validator(SCHEMA).iter_errors(config))
    assert script_says(runtime_dir, config)["problems"]


def test_the_readmes_examples_name_their_schemas_and_follow_them() -> None:
    """There is one of the config file and one of a layout file."""
    readme = (ROOT / "README.md").read_text()
    examples = re.findall(r'```json\n(\{\n  "\$schema".*?\n\})\n```', readme, re.DOTALL)
    for schema, example in zip((SCHEMA, LAYOUT_SCHEMA), map(json.loads, examples), strict=True):
        assert not list(Draft7Validator(schema).iter_errors(example))
        assert example["$schema"] == schema["$id"]


@pytest.mark.parametrize(
    "file", sorted((ROOT / "layouts").glob("*.json")), ids=lambda file: file.stem
)
def test_the_gallery_follows_the_layout_schema(file: Path) -> None:
    """Each names the schema, so that a copy of it is completed and checked as well."""
    layout = json.loads(file.read_text())
    assert not list(Draft7Validator(LAYOUT_SCHEMA).iter_errors(layout))
    assert layout["$schema"] == LAYOUT_SCHEMA["$id"]


@pytest.mark.parametrize(
    "layout",
    [
        [],
        {},
        {"rows": [["cost"]], "columns": [["cost"]]},
        {"rows": ["cost"]},
        {"rows": []},
        {"rows": [["contxt"]]},
        {"rows": [["5h.spend"]]},
        {"rows": [["cost"]], "color": "red"},
        {"rows": [["cost"]], "separator": 5},
        {"rows": [["cost"]], "pack": "yes"},
        {"columns": [["cost"]], "pack": True},
        {"columns": [["cost", "fill"]]},
    ],
)
def test_both_flag_a_mistake_in_a_layout(layout: object, runtime_dir: Path) -> None:
    """All but a name listed twice, which only the script finds."""
    assert list(Draft7Validator(LAYOUT_SCHEMA).iter_errors(layout))
    (runtime_dir / "layouts").mkdir()
    (runtime_dir / "layouts" / "mine.json").write_text(json.dumps(layout))
    assert script_says(runtime_dir, {"layout": "mine"})["problems"]


def test_set_keeps_the_schemas_address(runtime_dir: Path) -> None:
    """`--set`, and so `/sl`, changes only the keys it is given."""
    file = runtime_dir / "config.json"
    file.write_text(json.dumps({"$schema": SCHEMA["$id"], "level": "lean"}))
    args = ("--set", "level=full")
    printed(run(STATUSLINE, "", columns=100, runtime_dir=runtime_dir, loki_url=None, args=args))
    assert json.loads(file.read_text()) == {"$schema": SCHEMA["$id"], "level": "full"}
