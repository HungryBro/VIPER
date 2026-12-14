"""Q237/Q238 (T13): publishing needs one lesson with a complete Lab."""
import os

os.environ["AUTO_CREATE_TABLES"] = "false"

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from server.models import Lesson, LessonActivity
from server.routers import courses
from server.routers import lesson_activities as activities
from test_answer_templates import env  # noqa: F401 (a fixture)
from test_lesson_activities import base, update, with_answer
from test_lesson_criteria import create_empty, criterion, pipeline

NO_LAB = courses.NO_COMPLETE_LAB_BLOCKER
# ค่าเริ่มต้นจริง อ่านก่อนที่ fixture ใดจะปิด
DEFAULT = courses.PUBLISH_REQUIRES_LAB


@pytest.fixture
def lab_env(env, monkeypatch):  # noqa: F811
    """env's course back to draft, with the rule switched on again."""
    monkeypatch.setattr(courses, "PUBLISH_REQUIRES_LAB", True)
    assert status(env, "draft").status_code == 200
    with Session(env["engine"]) as db:
        env["title"] = db.get(Lesson, env["lesson"]).title
    return env


def status(env, value: str):  # noqa: F811
    return env["login"]("a").post(f"/api/courses/{env['course']}/status", json={"status": value})


def blockers(env) -> list[str]:  # noqa: F811
    client = env["login"]("a")
    one = client.get(f"/api/courses/{env['course']}").json()["publish_blockers"]
    listed = client.get("/api/courses/managed").json()["items"][0]["publish_blockers"]
    assert one == listed
    return one


def refused(env, expected: list[str]) -> None:  # noqa: F811
    assert blockers(env) == expected
    response = status(env, "published")
    assert response.status_code == 409
    assert response.json()["detail"]["blockers"] == expected


def empty_lesson(env) -> None:  # noqa: F811
    """The Lab's lesson has no text ; another lesson (no Lab) keeps the course's content rule satisfied."""
    client = env["login"]("a")
    other = client.post(f"/api/courses/{env['course']}/lessons").json()["id"]
    assert client.patch(f"/api/lessons/{other}", json={"content_md": "content"}).status_code == 200
    assert client.patch(f"/api/lessons/{env['lesson']}", json={"content_md": "", "content_html": "<p> </p>"}).status_code == 200


def reference(env, value: str) -> None:  # noqa: F811
    with Session(env["engine"]) as db:
        activity = db.scalar(select(LessonActivity).where(LessonActivity.deleted_at.is_(None)))
        activity.reference_status = value
        if value == "done":
            activity.reference_results = {"fingerprint": activities.answer_fingerprint(activity), "nodes": {
                "feat": {"type": "sift", "metrics": {"num_keypoints": 500}, "files": {}}}}
        db.commit()


def complete_lab(env) -> None:  # noqa: F811
    with_answer(env, pipeline())
    assert update(env, instructions_md="ทำตามโจทย์").status_code == 200
    # เกณฑ์เทียบเฉลยจึงต้องรันเฉลย ; ผลรันมีค่า จึงไม่ชน blocker ค่าอ้างอิงเป็น 0
    assert update(env, criteria=[criterion(node_type="sift", source="answer")]).status_code == 200
    reference(env, "done")


def test_the_rule_is_on_by_default():
    assert DEFAULT is True


def test_a_course_without_a_lab_is_blocked(lab_env):
    refused(lab_env, [NO_LAB])


def test_a_lab_without_an_answer_or_a_question_says_so(lab_env):
    assert create_empty(lab_env).status_code == 201
    empty_lesson(lab_env)
    title = lab_env["title"]
    refused(lab_env, [NO_LAB, f'บท "{title}": ยังไม่มีเฉลย', f'บท "{title}": ยังไม่มีโจทย์'])


@pytest.mark.parametrize("value", ["pending", "running", "failed"])
def test_an_answer_that_has_not_run_is_blocked(lab_env, value):
    complete_lab(lab_env)
    reference(lab_env, value)
    assert f'บท "{lab_env["title"]}": เฉลยยังรันไม่เสร็จ' in blockers(lab_env)
    assert status(lab_env, "published").status_code == 409


@pytest.mark.parametrize("fields", [{"instructions_md": "  "}, {"instructions_md": "", "instructions_html": "<p> </p>"}])
def test_an_empty_question_is_blocked(lab_env, fields):
    complete_lab(lab_env)
    empty_lesson(lab_env)
    assert update(lab_env, **fields).status_code == 200
    refused(lab_env, [NO_LAB, f'บท "{lab_env["title"]}": ยังไม่มีโจทย์'])


def test_the_lesson_text_counts_as_the_question(lab_env):
    complete_lab(lab_env)
    assert update(lab_env, instructions_md="", instructions_html="").status_code == 200

    assert blockers(lab_env) == []
    assert status(lab_env, "published").status_code == 200


def test_one_complete_lab_is_enough(lab_env):
    client = lab_env["login"]("a")
    other = client.post(f"/api/courses/{lab_env['course']}/lessons").json()["id"]
    client.patch(f"/api/lessons/{other}", json={"content_md": "content"})
    assert client.post(f"/api/lessons/{other}/activity").status_code == 201  # an incomplete Lab elsewhere
    complete_lab(lab_env)

    assert blockers(lab_env) == []
    assert status(lab_env, "published").status_code == 200


def test_a_lab_with_nothing_to_run_counts_without_a_run(lab_env):
    with_answer(lab_env, pipeline())
    shape = criterion(kind="structure", metric="structure", node_type=None)
    assert update(lab_env, instructions_md="ทำ", criteria=[shape]).status_code == 200
    assert blockers(lab_env) == []


def test_a_hidden_node_outside_a_restricted_library_is_blocked(lab_env, monkeypatch):
    complete_lab(lab_env)
    assert update(lab_env, allowed_node_types=["sift"]).status_code == 200
    assert blockers(lab_env) == []  # the library is not restricted by default

    monkeypatch.setattr(activities, "LESSON_LIBRARY_RESTRICTED", True)
    refused(lab_env, [NO_LAB, f'บท "{lab_env["title"]}": โหนดที่ซ่อนในเฉลยไม่อยู่ในคลังของผู้เรียน'])


def test_a_published_course_that_fails_stays_published_and_warns_its_manager(lab_env, monkeypatch):
    monkeypatch.setattr(courses, "PUBLISH_REQUIRES_LAB", False)
    assert status(lab_env, "published").status_code == 200
    monkeypatch.setattr(courses, "PUBLISH_REQUIRES_LAB", True)

    assert blockers(lab_env) == [NO_LAB]
    url = f"/api/courses/{lab_env['course']}"
    assert lab_env["login"]("a").get(url).json()["status"] == "published"
    learner = lab_env["login"]("learner").get(url)
    assert (learner.status_code, learner.json()["publish_blockers"]) == (200, None)
