"""Saved roadmaps and the progress tracker, including ownership boundaries."""

from datetime import datetime, timedelta, timezone

import pytest

TODAY = datetime.now(timezone.utc).date()  # the server's reference date when no ?today= is sent


def roadmap_payload(title="Tutor scheduling app"):
    return {
        "title": title,
        "inputs": {"idea": "A web app for tutors", "category": "saas"},
        "content": {
            "title": title, "categoryLabel": "SaaS", "architecture": {"type": "technical"},
            "phases": [
                {"id": "validation", "name": "Idea validation", "milestone": "Assumptions listed",
                 "targetDate": str(TODAY - timedelta(days=3)),
                 "tasks": [{"id": "validation-1", "title": "Describe the problem", "priority": "high",
                            "targetDate": str(TODAY - timedelta(days=2)), "instructions": "Write it down.", "dependencies": []},
                           {"id": "validation-2", "title": "List risks", "priority": "high",
                            "targetDate": str(TODAY + timedelta(days=5)), "dependencies": ["validation-1"]}]},
                {"id": "launch", "name": "Launch plan", "milestone": "Launched",
                 "targetDate": str(TODAY + timedelta(days=7)),
                 "tasks": [{"id": "launch-1", "title": "Launch", "priority": "medium",
                            "targetDate": str(TODAY + timedelta(days=7)), "dependencies": ["validation-2"]}]},
            ],
        },
    }


@pytest.mark.asyncio
async def test_roadmap_save_edit_track_and_progress(signed_in):
    client = await signed_in()
    saved = await client.post("/api/roadmaps", json=roadmap_payload())
    assert saved.status_code == 201, saved.text
    roadmap = saved.json()
    assert roadmap["phase_count"] == 2 and roadmap["task_count"] == 3 and roadmap["project_id"] is None
    assert roadmap["content"]["architecture"]["type"] == "technical"  # extra fields preserved

    edited = roadmap_payload("Renamed plan")
    edited["content"]["phases"][0]["tasks"][0]["title"] = "Describe the customer problem"
    updated = await client.put(f"/api/roadmaps/{roadmap['id']}", json=edited)
    assert updated.json()["title"] == "Renamed plan"
    assert updated.json()["content"]["phases"][0]["tasks"][0]["title"] == "Describe the customer problem"

    tracked = await client.post(f"/api/roadmaps/{roadmap['id']}/track")
    assert tracked.status_code == 201, tracked.text
    project = tracked.json()
    assert [m["title"] for m in project["milestones"]] == ["Idea validation", "Launch plan"]
    assert project["stats"] == {"total_tasks": 3, "done_tasks": 0, "in_progress_tasks": 0,
                                "overdue_tasks": 1, "percent_complete": 0.0}  # no fake progress
    assert (await client.post(f"/api/roadmaps/{roadmap['id']}/track")).status_code == 409
    assert (await client.get("/api/roadmaps")).json()[0]["project_id"] == project["id"]

    overdue_task = project["milestones"][0]["tasks"][0]
    assert overdue_task["is_overdue"] is True
    done = await client.patch(f"/api/tasks/{overdue_task['id']}", json={"status": "done", "notes": "Interviewed 5 tutors"})
    assert done.json()["status"] == "done" and done.json()["completed_at"] and done.json()["is_overdue"] is False

    detail = (await client.get(f"/api/projects/{project['id']}")).json()
    assert detail["stats"]["done_tasks"] == 1 and detail["stats"]["percent_complete"] == 33.3
    assert detail["milestones"][0]["stats"]["percent_complete"] == 50.0

    summary = (await client.get("/api/progress/summary")).json()
    assert summary["overdue"] == []
    assert [m["title"] for m in summary["upcoming_milestones"]] == ["Launch plan"]

    reopened = await client.patch(f"/api/tasks/{overdue_task['id']}", json={"status": "in_progress"})
    assert reopened.json()["completed_at"] is None

    # Deleting the roadmap keeps the tracked project and its progress.
    assert (await client.delete(f"/api/roadmaps/{roadmap['id']}")).status_code == 204
    assert (await client.get(f"/api/projects/{project['id']}")).json()["roadmap_id"] is None


@pytest.mark.asyncio
async def test_manual_projects_milestones_and_tasks(signed_in):
    client = await signed_in()
    project = (await client.post("/api/projects", json={"name": "Seed round prep", "description": "Investor materials"})).json()
    assert project["stats"]["percent_complete"] == 0.0 and project["milestones"] == []
    milestone = (await client.post(f"/api/projects/{project['id']}/milestones", json={
        "title": "Data room", "due_date": str(TODAY + timedelta(days=3)), "notes": "Folder structure"})).json()
    task = await client.post(f"/api/milestones/{milestone['id']}/tasks", json={
        "title": "Upload financials", "priority": "high", "due_date": str(TODAY - timedelta(days=1))})
    assert task.status_code == 201 and task.json()["is_overdue"] is True
    task_id = task.json()["id"]
    assert (await client.patch(f"/api/tasks/{task_id}", json={"clear_due_date": True})).json()["due_date"] is None
    assert (await client.patch(f"/api/milestones/{milestone['id']}", json={"title": "Data room v2"})).json()["title"] == "Data room v2"
    projects = (await client.get("/api/projects")).json()
    assert projects[0]["stats"]["total_tasks"] == 1 and projects[0]["milestone_count"] == 1

    bad = await client.post(f"/api/milestones/{milestone['id']}/tasks", json={"title": "x", "priority": "urgent"})
    assert bad.status_code == 422
    blank = await client.post("/api/projects", json={"name": "   "})
    assert blank.status_code == 422

    assert (await client.delete(f"/api/milestones/{milestone['id']}")).status_code == 204
    assert (await client.get(f"/api/projects/{project['id']}")).json()["stats"]["total_tasks"] == 0
    assert (await client.delete(f"/api/projects/{project['id']}")).status_code == 204
    assert (await client.get("/api/projects")).json() == []


@pytest.mark.asyncio
async def test_progress_records_are_isolated_between_users(signed_in):
    owner = await signed_in()
    other = await signed_in()
    roadmap = (await owner.post("/api/roadmaps", json=roadmap_payload())).json()
    project = (await owner.post(f"/api/roadmaps/{roadmap['id']}/track")).json()
    milestone_id = project["milestones"][0]["id"]
    task_id = project["milestones"][0]["tasks"][0]["id"]

    for method, path, body in [
        ("get", f"/api/roadmaps/{roadmap['id']}", None),
        ("put", f"/api/roadmaps/{roadmap['id']}", roadmap_payload("stolen")),
        ("delete", f"/api/roadmaps/{roadmap['id']}", None),
        ("post", f"/api/roadmaps/{roadmap['id']}/track", None),
        ("get", f"/api/projects/{project['id']}", None),
        ("put", f"/api/projects/{project['id']}", {"name": "stolen"}),
        ("delete", f"/api/projects/{project['id']}", None),
        ("post", f"/api/projects/{project['id']}/milestones", {"title": "x"}),
        ("patch", f"/api/milestones/{milestone_id}", {"title": "x"}),
        ("delete", f"/api/milestones/{milestone_id}", None),
        ("post", f"/api/milestones/{milestone_id}/tasks", {"title": "x"}),
        ("patch", f"/api/tasks/{task_id}", {"status": "done"}),
        ("delete", f"/api/tasks/{task_id}", None),
    ]:
        kwargs = {"json": body} if body is not None else {}
        response = await getattr(other, method)(path, **kwargs)
        assert response.status_code == 404, (method, path, response.status_code)

    assert (await other.get("/api/roadmaps")).json() == []
    assert (await other.get("/api/projects")).json() == []
    assert (await other.get("/api/progress/summary")).json()["overdue"] == []
    still = (await owner.get(f"/api/projects/{project['id']}")).json()
    assert still["stats"]["done_tasks"] == 0 and still["name"] == "Tutor scheduling app"


@pytest.mark.asyncio
async def test_roadmap_validation(signed_in):
    client = await signed_in()
    payload = roadmap_payload()
    payload["content"]["phases"] = []
    assert (await client.post("/api/roadmaps", json=payload)).status_code == 422
    payload = roadmap_payload()
    payload["content"]["phases"][0]["tasks"][0]["status"] = "finished"
    assert (await client.post("/api/roadmaps", json=payload)).status_code == 422
    payload = roadmap_payload()
    payload["content"]["blob"] = "x" * 210_000
    assert (await client.post("/api/roadmaps", json=payload)).status_code == 422
    client.cookies.clear()
    assert (await client.get("/api/projects")).status_code == 401
