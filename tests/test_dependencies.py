"""The manifest, the imports and the README must agree on what this plugin needs. No network, no install.

A rig's interpreter holds every package OctoPrint brings, so the suite stays green while the plugin imports
something `pyproject.toml` never declared. These tests read the files instead. They check names, never
versions, and see imports inside functions too. They see packages, not programs the code starts.

Needs Python 3.11 or later, for tomllib.
"""

import ast
import re
import sys
from pathlib import Path

import pytest

tomllib = pytest.importorskip("tomllib")

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = "octoprint_systemcommandeditor"
# Import name: the name it is declared under.
DISTRIBUTION = {"yaml": "pyyaml"}
# Imported and never declared. import name: reason.
PROVIDED_BY_THE_HOST = {
    "octoprint": "the host itself: a plugin runs inside OctoPrint and must never install it",
}


def runtime_files():
    return sorted((ROOT / PACKAGE).rglob("*.py"))


def outside_imports():
    """Import name of each outside package the plugin imports, with one file that does."""
    found = {}
    for path in runtime_files():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                tops = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                tops = [node.module.split(".")[0]]
            else:
                continue
            for top in tops:
                if top not in sys.stdlib_module_names and top != PACKAGE:
                    found.setdefault(top, path.name)
    return found


def project():
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def declared():
    return {
        re.split(r"[\s<>=!~;\[]", line.strip(), maxsplit=1)[0].lower().replace("_", "-")
        for line in project()["dependencies"]
    }


def readme_dependencies():
    """The text of the README's Dependencies section, or an empty text when it has none."""
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    found = re.search(r"^## Dependencies\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return found.group(1).lower() if found else ""


def test_the_reader_sees_the_plugin():
    # de-vacuum: with no files or no imports found, the checks below would pass on nothing
    assert len(runtime_files()) >= 5
    assert "octoprint" in outside_imports()


def test_every_outside_import_is_declared():
    missing = {name: where for name, where in outside_imports().items()
               if name not in PROVIDED_BY_THE_HOST and DISTRIBUTION.get(name, name) not in declared()}
    assert missing == {}, "imported by the plugin and not in pyproject.toml's dependencies"


def test_nothing_declared_is_unused():
    used = {DISTRIBUTION.get(name, name) for name in outside_imports()}
    assert declared() - used == set()


def test_pyproject_is_the_one_place_that_declares():
    # a second list in setup.py, or a dynamic one, would be read by the installer and by none of the checks above
    assert "dependencies" not in project().get("dynamic", [])
    for node in ast.walk(ast.parse((ROOT / "setup.py").read_text(encoding="utf-8"))):
        if isinstance(node, ast.keyword):
            assert node.arg not in ("install_requires", "requires", None), "setup.py declares dependencies"


def test_the_host_allowance_is_still_true():
    for name in PROVIDED_BY_THE_HOST:
        assert name in outside_imports()
        assert name not in declared()


def test_the_readme_names_each_runtime_package():
    section = readme_dependencies()
    assert section, "README.md has no '## Dependencies' section"
    for name in sorted(outside_imports()):
        package = DISTRIBUTION.get(name, name)
        assert re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(package), section), package
