"""
The README states facts about the API that the code can check (issue #54):
the current version and the public endpoint table. These tests fail when
either drifts, so the README cannot fall behind a release again.
"""

import re
from pathlib import Path

from api.main import app

README = (Path(__file__).resolve().parents[2] / "README.md").read_text(encoding="utf-8")


def _public_routes():
    return {
        (method, route.path)
        for route in app.routes
        if getattr(route, "include_in_schema", False)
        for method in route.methods - {"HEAD"}
    }


def _readme_endpoint_table():
    section = README.split("## API", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(r"^\| `([^`]+)` \| (GET|POST|PUT|PATCH|DELETE) \|", section, re.M)
    return {(method, path) for path, method in rows}


def test_readme_version_matches_api():
    match = re.search(r"\*\*Current version:\*\* v(\S+)", README)
    assert match, "README has no 'Current version' line"
    assert match.group(1) == app.version


def test_readme_endpoint_table_lists_every_public_endpoint():
    assert _readme_endpoint_table() == _public_routes()


def test_readme_endpoint_count_matches():
    match = re.search(r"FastAPI app, (\d+) public endpoints", README)
    assert match, "README repository layout has no endpoint count"
    assert int(match.group(1)) == len(_public_routes())


def test_readme_has_no_unfilled_placeholders():
    assert "[VERSION]" not in README
