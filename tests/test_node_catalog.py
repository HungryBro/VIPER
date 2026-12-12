"""server/node_catalog.py must list exactly the enabled nodes of nodeCatalog.ts."""
import re
from pathlib import Path

from server.node_catalog import LESSON_NODE_TYPES, MAY_RUN_UNCONNECTED, NODE_LABELS, REQUIRED_HANDLES, TRAINING_NODE_TYPES

SOURCE = (Path(__file__).resolve().parents[1] / "my-react-flow-app/src/lib/nodeCatalog.ts").read_text(encoding="utf-8")


def block(name: str) -> str:
    start = SOURCE.index(f"export const {name} = [")
    return SOURCE[start:SOURCE.index("] as const satisfies", start)]


def groups() -> dict[str, bool]:
    text = block("NODE_GROUPS")
    found = re.findall(r"\{\s*name: '([^']+)'[^{}]*?enabled: (true|false)\s*\}", text)
    assert len(found) == len(re.findall(r"\bname: '", text)), "a group the pattern did not read"
    return {name: enabled == "true" for name, enabled in found}


def nodes() -> dict[str, str]:
    text = block("NODE_CATALOG")
    found = re.findall(r"\{\s*type: '([^']+)'[^{}]*?group: '([^']+)'", text)
    assert len(found) == len(re.findall(r"\btype: '", text)), "a node the pattern did not read"
    assert len({node_type for node_type, _ in found}) == len(found)
    return dict(found)


def test_lesson_node_types_are_the_enabled_nodes_with_their_groups():
    enabled = groups()
    expected = {node_type: group for node_type, group in nodes().items() if enabled[group]}

    assert LESSON_NODE_TYPES == expected


def test_nodes_of_disabled_groups_are_not_offered():
    enabled = groups()
    disabled = {node_type for node_type, group in nodes().items() if not enabled[group]}

    assert disabled, "the catalog is expected to have switched-off groups"
    assert not disabled & set(LESSON_NODE_TYPES)


def test_training_nodes_are_lesson_nodes():
    assert TRAINING_NODE_TYPES <= set(LESSON_NODE_TYPES)


def test_the_connection_rules_are_the_web_apps(): # Q184
    start = SOURCE.index("export const REQUIRED_HANDLES")
    text = SOURCE[start:SOURCE.index("};", start)]
    handles = {kind: tuple(re.findall(r"'([^']+)'", names)) for kind, names in re.findall(r"'?([\w-]+)'?: \[([^\]]*)\]", text)}
    start = SOURCE.index("export const MAY_RUN_UNCONNECTED")
    free = set(re.findall(r"'([^']+)'", SOURCE[start:SOURCE.index("];", start)]))

    assert handles == REQUIRED_HANDLES
    assert free == MAY_RUN_UNCONNECTED


def test_node_labels_are_the_web_apps():  # Q194
    pattern = r"type: '([^']+)'[^{}]*?label: (?:'([^']*)'|\"([^\"]*)\")"
    found = {kind: single or double for kind, single, double in re.findall(pattern, block("NODE_CATALOG"))}

    assert NODE_LABELS == {kind: found[kind] for kind in LESSON_NODE_TYPES}
