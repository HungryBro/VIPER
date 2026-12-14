"""Q239 (T13): every audit action the server writes has a label in the frontend."""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LABELS = ROOT / "my-react-flow-app" / "src" / "components" / "AdminAuditLogView.tsx"
ACTION = re.compile(r"[a-z_]+\.[a-z_]+")


def written_actions() -> set[str]:
    """String constants passed as action=..., or as the action argument of lesson_activities._audit."""
    found: set[str] = set()
    for path in (ROOT / "server").rglob("*.py"):
        for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(call, ast.Call):
                continue
            values = [keyword.value for keyword in call.keywords if keyword.arg == "action"]
            if isinstance(call.func, ast.Name) and call.func.id == "_audit" and len(call.args) > 3:
                values.append(call.args[3])
            found |= {
                node.value for value in values for node in ast.walk(value)
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and ACTION.fullmatch(node.value)
            }
    return found


def test_every_audit_action_has_a_label():
    table = LABELS.read_text(encoding="utf-8").split("export const actionLabels", 1)[1].split("\n};", 1)[0]
    labelled = set(re.findall(r"^\s*'([a-z_.]+)':", table, re.MULTILINE))
    actions = written_actions()

    # กันตัวสแกนหาไม่เจอแล้วผ่านเปล่า
    assert {"auth.login", "processing.upload", "activity.create", "trash.purge"} <= actions
    assert actions - labelled == set()
