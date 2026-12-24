# Copyright (c) 2026 Richard Graham. MIT License: see LICENSE.
"""The config file's schema, which editors complete and check it by, against the script.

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
LOKI = "http://127.0.0.1:3000/api/datasources/proxy/uid/loki/loki/api/v1/query"


def script_says(runtime_dir: Path, config: object = None) -> JsonObject:
    """Return what `--json` prints for a config: the names it takes, and its problems."""
    (runtime_dir / "config.json").write_text(json.dumps({} if config is None else config))
    args = ("--json",)
    result = run(STATUSLINE, "", columns=100, runtime_dir=runtime_dir, loki_url=None, args=args)
    said: JsonObject = json.loads(printed(result))
    return said


def test_the_schema_is_one() -> None:
    """It follows draft 7, the newest that VS Code supports in full."""
    Draft7Validator.check_schema(SCHEMA)


def test_the_schema_has_the_scripts_names_in_its_order(runtime_dir: Path) -> None:
    """A level, a layout or a segment added to the script comes with a line on what it shows."""
    said = script_says(runtime_dir)
    keys = SCHEMA["properties"]
    assert keys["level"]["enum"] == said["levels"]
    assert keys["layout"]["enum"] == said["layouts"]
    segments = [segment["name"] for segment in said["segments"]]
    assert list(keys["show"]["properties"]) == [*said["lines"], *said["groups"], *segments]
    described = [*keys.values(), *keys["show"]["properties"].values()]
    assert all(entry["description"] for entry in described)


@pytest.mark.parametrize(
    "config",
    [
        {},
        {"$schema": SCHEMA["$id"]},
        {"level": "lean", "layout": "columns", "loki": LOKI},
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
        {"layout": "wide"},
        {"layout": ["lines"]},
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


def test_the_readmes_example_names_the_schema_and_follows_it() -> None:
    """The address in it is the schema's own, on main, where this file is."""
    readme = (ROOT / "README.md").read_text()
    [example] = re.findall(r'```json\n(\{\n  "\$schema".*?\n\})\n```', readme, re.DOTALL)
    config = json.loads(example)
    assert not list(Draft7Validator(SCHEMA).iter_errors(config))
    assert config["$schema"] == SCHEMA["$id"]
    repository, _, path = SCHEMA["$id"].partition("/main/")
    assert repository == "https://raw.githubusercontent.com/Machai-Kydoimos/claude-statusline"
    assert ROOT / path == FILE


def test_set_keeps_the_schemas_address(runtime_dir: Path) -> None:
    """`--set`, and so `/sl`, changes only the keys it is given."""
    file = runtime_dir / "config.json"
    file.write_text(json.dumps({"$schema": SCHEMA["$id"], "level": "lean"}))
    args = ("--set", "level=full")
    printed(run(STATUSLINE, "", columns=100, runtime_dir=runtime_dir, loki_url=None, args=args))
    assert json.loads(file.read_text()) == {"$schema": SCHEMA["$id"], "level": "full"}
