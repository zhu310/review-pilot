import os
from pathlib import Path

TEST_DB = Path(__file__).parent / "test.db"
if TEST_DB.exists():
    TEST_DB.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB}"

from fastapi.testclient import TestClient

from app.main import app
from app.db.session import get_sessionmaker
from app.models import AdminReview, ApprovalTask, MaterialRequirement, OperationLog, ReviewResult, RevisionRound, SceneTemplateVersion, Submission, SubmissionVersion, TaskAsset, TaskField, TaskRule, TaskVersion, User
from app.services.document_parser import parse_document


def _auth_headers(client, email="student@campus.local", password="student123"):
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['token']}"}


def _admin_headers(client):
    return _auth_headers(client, "admin@campus.local", "admin123")


def _student_headers(client):
    return _auth_headers(client, "student@campus.local", "student123")


def _count_rows(model):
    with get_sessionmaker()() as db:
        return db.query(model).count()


def _auto_task_payload(title="Fault Safe Review", materials=None, rules=None):
    return {
        "title": title,
        "status": "published",
        "review_policy": {"mode": "auto_review", "auto_approve_confidence": 0.9, "manual_review_confidence": 0.7},
        "fields": [
            {"field_key": "student_name", "label": "Student Name", "required": True, "source_material": "Application Form"}
        ],
        "materials": materials or [
            {"name": "Application Form", "required": True, "accepted_types": ["txt"]}
        ],
        "templates": [
            {
                "name": f"{title} Application Form",
                "template_type": "application_form",
                "file_type": "txt",
                "source": "uploaded_by_admin",
                "version": "v1",
                "status": "published",
            }
        ],
        "rules": rules or [],
    }


def _create_task(client, payload=None):
    next_payload = dict(payload or _auto_task_payload())
    next_payload["status"] = "draft"
    response = client.post("/api/tasks", json=next_payload, headers=_admin_headers(client))
    assert response.status_code == 200
    task = response.json()
    publish = client.post(f"/api/tasks/{task['id']}/publish", headers=_admin_headers(client))
    assert publish.status_code == 200, publish.text
    return client.get(f"/api/tasks/{task['id']}").json()


def _upload_asset(client, filename, content=b"broken", headers=None, task_id=None):
    data = {"asset_type": "submission_material"}
    if task_id is not None:
        data["task_id"] = str(task_id)
    response = client.post(
        "/api/assets",
        data=data,
        files={"file": (filename, content, "application/octet-stream")},
        headers=headers or _student_headers(client),
    )
    assert response.status_code == 200
    return response.json()


def _material_id(task, material_name="Application Form"):
    for material in task.get("materials", []):
        if material["name"] == material_name:
            return material["id"]
    raise AssertionError(f"material {material_name} not found in task {task.get('id')}")


def _file_from_asset(asset, material_name="Application Form", material_id=None):
    return {
        "asset_id": asset["id"],
        "name": asset["original_name"],
        "type": asset["file_type"],
        "material_id": material_id,
        "material_name": material_name,
        "download_url": asset["download_url"],
    }


def _with_material_ids(task, files):
    normalized = []
    for file in files:
        next_file = dict(file)
        if next_file.get("material_id") is None:
            next_file["material_id"] = _material_id(task, str(next_file.get("material_name") or "Application Form"))
        normalized.append(next_file)
    return normalized


def _text_file(client, filename, text, material_name="Application Form", headers=None, task_id=None, material_id=None):
    asset = _upload_asset(client, filename, text.encode("utf-8"), headers=headers, task_id=task_id)
    return _file_from_asset(asset, material_name, material_id)


def _submit_and_review(client, task_id, files, form_payload=None):
    task = client.get(f"/api/tasks/{task_id}").json()
    submission_response = client.post(
        f"/api/tasks/{task_id}/submissions",
        json={
            "title": "Fault safe package",
            "form_payload": {"student_name": "Li Ming"} if form_payload is None else form_payload,
            "files": _with_material_ids(task, files),
        },
        headers=_student_headers(client),
    )
    assert submission_response.status_code == 200
    review_response = client.get(f"/api/submissions/{submission_response.json()['id']}/review", headers=_student_headers(client))
    assert review_response.status_code == 200
    return review_response.json()


def _first_scene_version(client, scene_key="contest_score_recognition"):
    response = client.get("/api/scene-templates")
    assert response.status_code == 200
    for scene in response.json():
        if scene["scene_key"] == scene_key:
            return scene["versions"][0]
    raise AssertionError(f"scene {scene_key} not found")


def _fill_contest_parameters(client, task_id, mapping=None):
    values = {
        "recognition_start_date": "2025-09-01",
        "recognition_end_date": "2026-08-31",
    }
    response = client.patch(f"/api/tasks/{task_id}", json={"parameter_values": values}, headers=_admin_headers(client))
    assert response.status_code == 200
    return response.json()


def _create_pending_submission(client, status="submitted", title="Pending Review Case", task=None, headers=None):
    task = task or _create_task(client, _auto_task_payload(title))
    asset = _upload_asset(client, f"{title} Application Form.txt", b"Student Name: Li Ming", headers=headers)
    file_payload = _file_from_asset(asset, material_id=_material_id(task))
    with get_sessionmaker()() as db:
        student = db.query(User).filter(User.email == "student@campus.local").one()
        submission = Submission(
            task_id=task["id"],
            student_id=student.id,
            title=title,
            status=status,
            current_round=1,
            form_payload={"student_name": "Li Ming"},
            files=[file_payload],
        )
        db.add(submission)
        db.flush()
        version = SubmissionVersion(
            submission_id=submission.id,
            version_no=1,
            title=submission.title,
            status=status,
            form_payload=submission.form_payload,
            files=submission.files,
            change_summary=["manual pending review fixture"],
        )
        db.add(version)
        db.commit()
        return task, submission.id


def _create_ready_for_review_submission(client, title="Manual Review Case"):
    task = _create_task(
        client,
        {
            **_auto_task_payload(title),
            "review_policy": {"mode": "assisted_review", "auto_approve_confidence": 0.9, "manual_review_confidence": 0.7},
        },
    )
    file_payload = _text_file(client, f"{title} Application Form.txt", "Student Name: Li Ming", material_id=_material_id(task))
    submission_response = client.post(
        f"/api/tasks/{task['id']}/submissions",
        json={
            "title": f"{title} package",
            "form_payload": {"student_name": "Li Ming"},
            "files": [file_payload],
        },
        headers=_student_headers(client),
    )
    assert submission_response.status_code == 200
    review_response = client.get(f"/api/submissions/{submission_response.json()['id']}/review", headers=_student_headers(client))
    assert review_response.status_code == 200
    assert review_response.json()["status"] == "ready_for_review"
    return task, submission_response.json()


def test_login_and_dashboard():
    with TestClient(app) as client:
        response = client.post("/api/auth/login", json={"email": "admin@campus.local", "password": "admin123"})
        assert response.status_code == 200
        assert response.json()["user"]["role"] == "admin"

        dashboard = client.get("/api/dashboard/admin")
        assert dashboard.status_code == 200
        assert dashboard.json()["tasks"]

        evaluation = client.get("/api/dashboard/evaluation")
        assert evaluation.status_code == 200
        assert "ai_human_consistency_rate" in evaluation.json()


def test_admin_review_rejects_auto_approved_decision():
    with TestClient(app) as client:
        _, submission = _create_ready_for_review_submission(client, "Reject Auto Decision")
        response = client.post(
            f"/api/submissions/{submission['id']}/admin-review",
            json={"decision": "auto_approved", "comment": "forged"},
            headers=_admin_headers(client),
        )
        assert response.status_code == 422


def test_admin_review_rejects_unknown_decision():
    with TestClient(app) as client:
        _, submission = _create_ready_for_review_submission(client, "Reject Unknown Decision")
        response = client.post(
            f"/api/submissions/{submission['id']}/admin-review",
            json={"decision": "maybe", "comment": "unknown"},
            headers=_admin_headers(client),
        )
        assert response.status_code == 422


def test_admin_review_requires_authentication_and_admin_role():
    with TestClient(app) as client:
        _, submission = _create_ready_for_review_submission(client, "Auth Required Decision")
        unauthenticated = client.post(
            f"/api/submissions/{submission['id']}/admin-review",
            json={"decision": "approved", "comment": "ok"},
        )
        assert unauthenticated.status_code == 401
        student = client.post(
            f"/api/submissions/{submission['id']}/admin-review",
            json={"decision": "approved", "comment": "ok"},
            headers=_student_headers(client),
        )
        assert student.status_code == 403


def test_admin_can_apply_supported_manual_decisions():
    with TestClient(app) as client:
        for decision in ["approved", "rejected", "need_revision"]:
            _, submission = _create_ready_for_review_submission(client, f"Manual {decision}")
            response = client.post(
                f"/api/submissions/{submission['id']}/admin-review",
                json={"decision": decision, "comment": f"{decision} comment"},
                headers=_admin_headers(client),
            )
            assert response.status_code == 200
            assert response.json()["decision"] == decision
            stored = client.get(f"/api/submissions/{submission['id']}", headers=_admin_headers(client)).json()
            assert stored["status"] == decision


def test_admin_review_rejects_illegal_state_transition():
    with TestClient(app) as client:
        task = _create_task(client, _auto_task_payload("Illegal Transition"))
        file_payload = _text_file(client, "Illegal Transition Application Form.txt", "Student Name: Li Ming", material_id=_material_id(task))
        submission = client.post(
            f"/api/tasks/{task['id']}/submissions",
            json={"title": "Submitted only", "form_payload": {"student_name": "Li Ming"}, "files": [file_payload]},
            headers=_student_headers(client),
        )
        assert submission.status_code == 200
        assert submission.json()["status"] == "auto_approved"
        response = client.post(
            f"/api/submissions/{submission.json()['id']}/admin-review",
            json={"decision": "approved", "comment": "too early"},
            headers=_admin_headers(client),
        )
        assert response.status_code == 409
        stored = client.get(f"/api/submissions/{submission.json()['id']}", headers=_admin_headers(client)).json()
        assert stored["status"] == "auto_approved"


def test_task_update_cannot_write_auto_approved():
    with TestClient(app) as client:
        task = _create_task(client, _auto_task_payload("Task Status Guard"))
        response = client.patch(f"/api/tasks/{task['id']}", json={"status": "auto_approved"}, headers=_admin_headers(client))
        assert response.status_code == 422


def test_only_draft_tasks_can_be_deleted():
    with TestClient(app) as client:
        draft = client.post("/api/tasks", json={"title": "可删除草稿"}, headers=_admin_headers(client))
        assert draft.status_code == 200
        deleted = client.delete(f"/api/tasks/{draft.json()['id']}", headers=_admin_headers(client))
        assert deleted.status_code == 200
        missing = client.get(f"/api/tasks/{draft.json()['id']}", headers=_admin_headers(client))
        assert missing.status_code == 404

        published = _create_task(client, _auto_task_payload("不可删除已发布任务"))
        blocked = client.delete(f"/api/tasks/{published['id']}", headers=_admin_headers(client))
        assert blocked.status_code == 409


def test_submission_file_requires_real_asset_id():
    with TestClient(app) as client:
        task = _create_task(client, _auto_task_payload("No Inline Content"))
        response = client.post(
            f"/api/tasks/{task['id']}/submissions",
            json={
                "title": "Inline only",
                "form_payload": {"student_name": "Li Ming"},
                "files": [{"name": "No Inline Content Application Form.txt", "material_name": "Application Form", "content_text": "Student Name: Li Ming"}],
            },
            headers=_student_headers(client),
        )
        assert response.status_code == 422


def test_submission_rejects_asset_with_forged_content_text():
    with TestClient(app) as client:
        task = _create_task(client, _auto_task_payload("Forged Inline Content"))
        asset = _upload_asset(client, "Forged Inline Content Application Form.txt", b"Student Name: Real")
        file_payload = _file_from_asset(asset, material_id=_material_id(task))
        file_payload["content_text"] = "Student Name: Forged"
        response = client.post(
            f"/api/tasks/{task['id']}/submissions",
            json={"title": "Forged inline", "form_payload": {"student_name": "Forged"}, "files": [file_payload]},
            headers=_student_headers(client),
        )
        assert response.status_code == 422


def test_submission_rejects_missing_or_foreign_asset():
    with TestClient(app) as client:
        task = _create_task(client, _auto_task_payload("Asset Ownership"))
        missing = client.post(
            f"/api/tasks/{task['id']}/submissions",
            json={
                "title": "Missing asset",
                "form_payload": {"student_name": "Li Ming"},
                "files": [{"asset_id": 999999, "material_name": "Application Form"}],
            },
            headers=_student_headers(client),
        )
        assert missing.status_code == 400
        foreign_asset = _upload_asset(client, "Asset Ownership Application Form.txt", b"Student Name: Admin", headers=_admin_headers(client))
        foreign = client.post(
            f"/api/tasks/{task['id']}/submissions",
            json={"title": "Foreign asset", "form_payload": {"student_name": "Admin"}, "files": [_file_from_asset(foreign_asset, material_id=_material_id(task))]},
            headers=_student_headers(client),
        )
        assert foreign.status_code == 403


def test_review_uses_server_asset_content_not_client_claims():
    with TestClient(app) as client:
        task = _create_task(client, _auto_task_payload("Server Content Truth"))
        file_payload = _text_file(client, "Server Content Truth Application Form.txt", "Student Name: Server Truth", material_id=_material_id(task))
        review = _submit_and_review(client, task["id"], [file_payload], form_payload={})
        assert review["status"] == "auto_approved"
        assert review["extracted_fields"]["student_name"] == "Server Truth"


def test_forged_template_version_does_not_pass_template_check():
    with TestClient(app) as client:
        task = _create_task(client, _auto_task_payload("Template Version Forgery"))
        asset = _upload_asset(client, "not-the-template.txt", b"Student Name: Li Ming")
        file_payload = _file_from_asset(asset)
        file_payload["template_version"] = "v1"
        review = _submit_and_review(client, task["id"], [file_payload])
        assert review["status"] == "need_revision"
        assert any("模板版本" in item for item in review["template_errors"])


def test_document_parser_reads_text_file(tmp_path):
    sample = tmp_path / "material.txt"
    sample.write_text("Student Name: Li Ming\nProject Level: National", encoding="utf-8")
    parsed = parse_document(sample, "txt")
    assert parsed.parser == "plain_text"
    assert "Li Ming" in parsed.text


def test_missing_submission_versions_are_backfilled():
    with TestClient(app) as client:
        task = _create_task(client, _auto_task_payload("版本补齐测试"))
        submission_response = client.post(
            f"/api/tasks/{task['id']}/submissions",
            json={
                "title": "李明的申请材料包",
                "form_payload": {"student_name": "李明"},
                "files": [],
            },
            headers=_student_headers(client),
        )
        submission_id = submission_response.json()["id"]

        with get_sessionmaker()() as db:
            submission = db.query(Submission).filter(Submission.id == submission_id).one()
            submission.current_round = 3
            db.add_all(
                [
                    RevisionRound(submission_id=submission_id, round_no=2, status="need_revision", suggestions=["第二轮补正"]),
                    RevisionRound(submission_id=submission_id, round_no=3, status="ready_for_review", suggestions=["第三轮待复核"]),
                ]
            )
            db.query(SubmissionVersion).filter(
                SubmissionVersion.submission_id == submission_id,
                SubmissionVersion.version_no > 1,
            ).delete(synchronize_session=False)
            db.commit()

        versions = client.get(f"/api/submissions/{submission_id}/versions", headers=_student_headers(client))
        assert versions.status_code == 200
        assert [item["version_no"] for item in versions.json()] == [1, 2, 3]

        with get_sessionmaker()() as db:
            db.add(
                RevisionRound(
                    submission_id=submission_id,
                    round_no=2,
                    status="ready_for_review",
                    suggestions=["重复的第二轮记录"],
                )
            )
            db.commit()

        rounds = client.get(f"/api/submissions/{submission_id}/revision-rounds", headers=_student_headers(client))
        assert rounds.status_code == 200
        assert [item["round_no"] for item in rounds.json()] == [1, 2, 3]


def test_template_task_submission_review_flow():
    with TestClient(app) as client:
        template_before = client.get("/api/templates")
        assert template_before.status_code == 200
        before_count = len(template_before.json())

        task = _create_task(
            client,
            {
                "title": "测试审批任务",
                "description": "用于验证完整审批链路。",
                "status": "draft",
                "review_policy": {"mode": "assisted_review"},
                "fields": [
                    {
                        "field_key": "student_name",
                        "label": "姓名",
                        "required": True,
                        "source_material": "申请表",
                    }
                ],
                "materials": [
                    {
                        "name": "申请表",
                        "required": True,
                        "accepted_types": ["txt"],
                        "missing_message": "请上传申请表。",
                    }
                ],
                "templates": [
                    {
                        "name": "测试审批任务申请表",
                        "template_type": "application_form",
                        "file_type": "txt",
                        "source": "uploaded_by_admin",
                        "version": "v1",
                        "status": "published",
                    }
                ],
            },
        )
        task_id = task["id"]

        template_after = client.get("/api/templates")
        assert len(template_after.json()) == before_count + 1
        file_payload = _text_file(client, "测试审批任务申请表.txt", "姓名: 李明\nStudent Name: Li Ming", "申请表", material_id=_material_id(task, "申请表"))

        submission_response = client.post(
            f"/api/tasks/{task_id}/submissions",
            json={
                "title": "测试材料包",
                "form_payload": {"student_name": "李明"},
                "files": [file_payload],
            },
            headers=_student_headers(client),
        )
        assert submission_response.status_code == 200
        submission_id = submission_response.json()["id"]

        review_response = client.get(f"/api/submissions/{submission_id}/review", headers=_student_headers(client))
        assert review_response.status_code == 200
        review = review_response.json()
        assert review["status"] in {"auto_approved", "ready_for_review", "need_revision"}
        assert "route" in review
        assert review["version_no"] == 1

        version_review = client.get(f"/api/submissions/{submission_id}/versions/1/review", headers=_student_headers(client))
        assert version_review.status_code == 200
        assert version_review.json()["version_no"] == 1

        rounds_response = client.get(f"/api/submissions/{submission_id}/revision-rounds", headers=_student_headers(client))
        assert rounds_response.status_code == 200
        assert rounds_response.json()

        admin_response = client.post(
            f"/api/submissions/{submission_id}/admin-review",
            json={"decision": "approved", "comment": "通过"},
            headers=_admin_headers(client),
        )
        assert admin_response.status_code == 200
        assert admin_response.json()["decision"] == "approved"
        assert admin_response.json()["version_no"] == 1

        version_admin_review = client.get(f"/api/submissions/{submission_id}/versions/1/admin-review", headers=_admin_headers(client))
        assert version_admin_review.status_code == 200
        assert version_admin_review.json()["decision"] == "approved"


def test_default_rules_and_hybrid_review_findings():
    with TestClient(app) as client:
        task = _create_task(
            client,
            {
                "title": "Project Evidence Review",
                "description": "Verify default rules and cross-file review.",
                "status": "draft",
                "review_policy": {"mode": "auto_review"},
                "fields": [
                    {"field_key": "student_name", "label": "Student Name", "required": True, "source_material": "Application Form"},
                    {"field_key": "project_level", "label": "Project Level", "required": True, "source_material": "Project Evidence"},
                ],
                "materials": [
                    {"name": "Application Form", "required": True, "accepted_types": ["pdf"]},
                    {"name": "Project Evidence", "required": True, "accepted_types": ["pdf"]},
                ],
                "templates": [
                    {
                            "name": "Project Evidence Review Application Form",
                        "template_type": "application_form",
                        "file_type": "pdf",
                        "source": "uploaded_by_admin",
                        "version": "v1",
                        "status": "published",
                    }
                ],
            },
        )
        assert "identity_consistency" in {rule["rule_type"] for rule in task["rules"]}
        evidence_file = _text_file(client, "project-evidence.txt", "Student Name: Li Ming\nProject Level: School", "Project Evidence", material_id=_material_id(task, "Project Evidence"))
        application_file = _text_file(client, "wrong-application.txt", "Student Name: Li Ming\nProject Level: National", "Application Form", material_id=_material_id(task, "Application Form"))

        submission_response = client.post(
            f"/api/tasks/{task['id']}/submissions",
            json={
                "title": "Project evidence package",
                "form_payload": {"student_name": "Li Ming", "project_level": "National"},
                "files": [evidence_file, application_file],
            },
            headers=_student_headers(client),
        )
        assert submission_response.status_code == 200

        review_response = client.get(f"/api/submissions/{submission_response.json()['id']}/review", headers=_student_headers(client))
        assert review_response.status_code == 200
        review = review_response.json()
        assert review["status"] == "need_revision"
        assert any("类型" in item or "type" in item.lower() for item in review["template_errors"])
        assert review["inconsistent_fields"]
        finding_types = {item["finding_type"] for item in review["findings"]}
        assert "template_error" in finding_types
        assert "cross_file_inconsistency" in finding_types


def test_calibrated_auto_approval_and_incomplete_task_routing():
    with TestClient(app) as client:
        task = _create_task(
            client,
            {
                "title": "Calibrated Auto Review",
                "description": "A complete low-risk task can auto approve after calibration thresholds are met.",
                "status": "draft",
                "review_policy": {
                    "mode": "calibration",
                    "min_review_samples": 0,
                    "max_error_rate": 1,
                    "max_false_approve_rate": 1,
                    "auto_approve_confidence": 0.9,
                    "manual_review_confidence": 0.7,
                    "sampling_rate": 0,
                },
                "fields": [
                    {"field_key": "student_name", "label": "Student Name", "required": True, "source_material": "Application Form"}
                ],
                "materials": [
                    {"name": "Application Form", "required": True, "accepted_types": ["txt"]},
                ],
                "templates": [
                    {
                        "name": "Calibrated Auto Review Application Form",
                        "template_type": "application_form",
                        "file_type": "txt",
                        "source": "uploaded_by_admin",
                        "version": "v1",
                        "status": "published",
                    }
                ],
            },
        )
        file_payload = _text_file(client, "Calibrated Auto Review Application Form.txt", "Student Name: Li Ming", material_id=_material_id(task))
        submission_response = client.post(
            f"/api/tasks/{task['id']}/submissions",
            json={
                "title": "Complete low-risk package",
                "form_payload": {"student_name": "Li Ming"},
                "files": [file_payload],
            },
            headers=_student_headers(client),
        )
        review_response = client.get(f"/api/submissions/{submission_response.json()['id']}/review", headers=_student_headers(client))
        assert review_response.status_code == 200
        review = review_response.json()
        assert review["status"] == "auto_approved"
        assert review["route"] == "calibrated_auto_approve"

        empty_task_response = client.post(
            "/api/tasks",
            json={
                "title": "Empty Task",
                "description": "",
                "status": "draft",
                "review_policy": {"mode": "auto_review"},
            },
            headers=_admin_headers(client),
        )
        assert empty_task_response.status_code == 200
        publish = client.post(f"/api/tasks/{empty_task_response.json()['id']}/publish", headers=_admin_headers(client))
        assert publish.status_code == 200
        assert publish.json()["snapshot"]["material_requirements"] == []


def test_required_pdf_parse_failure_cannot_auto_approve():
    with TestClient(app) as client:
        task = _create_task(
            client,
            _auto_task_payload(
                "Broken PDF Review",
                materials=[{"name": "Application Form", "required": True, "accepted_types": ["pdf"]}],
            ),
        )
        asset = _upload_asset(client, "Broken PDF Review Application Form.pdf", b"not a pdf")
        review = _submit_and_review(
            client,
            task["id"],
            [
                {
                    "asset_id": asset["id"],
                    "name": asset["original_name"],
                    "type": "pdf",
                    "material_name": "Application Form",
                    "template_version": "v1",
                    "download_url": asset["download_url"],
                }
            ],
        )
        assert review["status"] == "ready_for_review"
        assert review["route"] == "required_check_incomplete"
        assert any("document_parse" in item for item in review["risk_items"])


def test_required_image_ocr_failure_cannot_auto_approve():
    with TestClient(app) as client:
        task = _create_task(
            client,
            _auto_task_payload(
                "Broken Image Review",
                materials=[{"name": "Application Form", "required": True, "accepted_types": ["jpg"]}],
            ),
        )
        asset = _upload_asset(client, "Broken Image Review Application Form.jpg", b"not an image")
        review = _submit_and_review(
            client,
            task["id"],
            [
                {
                    "asset_id": asset["id"],
                    "name": asset["original_name"],
                    "type": "jpg",
                    "material_name": "Application Form",
                    "template_version": "v1",
                    "download_url": asset["download_url"],
                }
            ],
        )
        assert review["status"] == "ready_for_review"
        assert review["route"] == "required_check_incomplete"
        assert any("ocr" in item.lower() or "document_parse" in item for item in review["risk_items"])


def test_missing_model_key_with_required_semantic_rule_cannot_auto_approve(monkeypatch):
    import app.services.llm_audit as llm_audit

    monkeypatch.setattr(llm_audit.settings, "DEEPSEEK_API_KEY", "")
    monkeypatch.setattr(llm_audit.settings, "OPENAI_API_KEY", "")
    with TestClient(app) as client:
        task = _create_task(
            client,
            _auto_task_payload(
                "Semantic Key Missing",
                rules=[{"name": "Uploaded policy", "rule_type": "rule_file", "severity": "high", "message": "Must run semantic audit."}],
            ),
        )
        review = _submit_and_review(
            client,
            task["id"],
            [_text_file(client, "Semantic Key Missing Application Form.txt", "Student Name: Li Ming")],
        )
        assert review["status"] == "ready_for_review"
        assert review["route"] == "required_check_incomplete"
        assert any("llm_not_configured" in item or "semantic_audit" in item for item in review["risk_items"])


def test_model_timeout_cannot_auto_approve(monkeypatch):
    import app.routes.platform as platform

    monkeypatch.setattr(
        platform,
        "semantic_audit",
        lambda **_: {"enabled": False, "status": "ERROR", "findings": [], "summary": "timeout", "risk_level": "unknown", "error_code": "llm_timeout", "confidence": 0},
    )
    with TestClient(app) as client:
        task = _create_task(client, _auto_task_payload("Semantic Timeout", rules=[{"name": "LLM", "rule_type": "rule_file", "severity": "high"}]))
        review = _submit_and_review(
            client,
            task["id"],
            [_text_file(client, "Semantic Timeout Application Form.txt", "Student Name: Li Ming")],
        )
        assert review["status"] == "ready_for_review"
        assert any("llm_timeout" in item or "semantic_audit" in item for item in review["risk_items"])


def test_model_invalid_json_cannot_auto_approve(monkeypatch):
    import app.routes.platform as platform

    monkeypatch.setattr(
        platform,
        "semantic_audit",
        lambda **_: {"enabled": False, "status": "ERROR", "findings": [], "summary": "invalid json", "risk_level": "unknown", "error_code": "llm_invalid_json", "confidence": 0},
    )
    with TestClient(app) as client:
        task = _create_task(client, _auto_task_payload("Semantic Invalid JSON", rules=[{"name": "LLM", "rule_type": "rule_file", "severity": "high"}]))
        review = _submit_and_review(
            client,
            task["id"],
            [_text_file(client, "Semantic Invalid JSON Application Form.txt", "Student Name: Li Ming")],
        )
        assert review["status"] == "ready_for_review"
        assert any("llm_invalid_json" in item or "semantic_audit" in item for item in review["risk_items"])


def test_all_required_checks_pass_before_auto_approval():
    with TestClient(app) as client:
        task = _create_task(client, _auto_task_payload("All Pass Auto Review"))
        review = _submit_and_review(
            client,
            task["id"],
            [_text_file(client, "All Pass Auto Review Application Form.txt", "Student Name: Li Ming")],
        )
        assert review["status"] == "auto_approved"
        assert review["route"] == "auto_approve"


def test_missing_required_material_is_need_revision_not_manual_review():
    with TestClient(app) as client:
        task = _create_task(client, _auto_task_payload("Missing Material Review"))
        review = _submit_and_review(client, task["id"], [])
        assert review["status"] == "need_revision"
        assert review["route"] == "revision_required"
        assert "Application Form" in review["missing_materials"]


def test_required_unknown_takes_manual_review_over_warning():
    with TestClient(app) as client:
        task = _create_task(
            client,
            _auto_task_payload(
                "Unknown And Warning",
                materials=[
                    {"name": "Application Form", "required": True, "accepted_types": ["pdf"]},
                    {"name": "Optional Attachment", "required": False, "accepted_types": ["jpg"]},
                ],
            ),
        )
        required_asset = _upload_asset(client, "Unknown And Warning Application Form.pdf", b"broken pdf")
        optional_asset = _upload_asset(client, "Optional Attachment.jpg", b"broken image")
        review = _submit_and_review(
            client,
            task["id"],
            [
                {"asset_id": required_asset["id"], "name": required_asset["original_name"], "type": "pdf", "material_name": "Application Form", "template_version": "v1", "download_url": required_asset["download_url"]},
                {"asset_id": optional_asset["id"], "name": optional_asset["original_name"], "type": "jpg", "material_name": "Optional Attachment", "download_url": optional_asset["download_url"]},
            ],
        )
        assert review["status"] == "ready_for_review"
        assert review["route"] == "required_check_incomplete"


def test_optional_unreferenced_parse_failure_does_not_block_auto_approval():
    with TestClient(app) as client:
        task = _create_task(
            client,
            _auto_task_payload(
                "Optional Parse Failure",
                materials=[
                    {"name": "Application Form", "required": True, "accepted_types": ["txt"]},
                    {"name": "Optional Attachment", "required": False, "accepted_types": ["jpg"]},
                ],
            ),
        )
        optional_asset = _upload_asset(client, "Optional Attachment.jpg", b"broken image")
        review = _submit_and_review(
            client,
            task["id"],
            [
                _text_file(client, "Optional Parse Failure Application Form.txt", "Student Name: Li Ming"),
                {"asset_id": optional_asset["id"], "name": optional_asset["original_name"], "type": "jpg", "material_name": "Optional Attachment", "download_url": optional_asset["download_url"]},
            ],
        )
        assert review["status"] == "auto_approved"


def test_empty_findings_with_unexecuted_required_rule_cannot_auto_approve():
    with TestClient(app) as client:
        task = _create_task(
            client,
                _auto_task_payload(
                    "Unexecuted Rule Review",
                    rules=[
                        {
                            "name": "Date window must execute",
                            "rule_type": "date_range",
                            "severity": "high",
                            "message": "Date window must be checked.",
                            "config": {"start_parameter": "start_date", "end_parameter": "end_date"},
                        }
                    ],
                ),
            )
        review = _submit_and_review(
            client,
            task["id"],
            [_text_file(client, "Unexecuted Rule Review Application Form.txt", "Student Name: Li Ming")],
        )
        assert review["status"] == "ready_for_review"
        assert review["route"] == "required_check_incomplete"
        assert any("rule_not_executed" in item or "rule_execution" in item for item in review["risk_items"])


def test_run_review_auth_owner_admin_and_waiting_statuses():
    with TestClient(app) as client:
        _, applicant_submission_id = _create_pending_submission(client, title="Applicant Run Review")

        anonymous = client.post(f"/api/submissions/{applicant_submission_id}/run-review")
        assert anonymous.status_code == 401
        applicant = client.post(f"/api/submissions/{applicant_submission_id}/run-review", headers=_student_headers(client))
        assert applicant.status_code == 200

        _, other_submission_id = _create_pending_submission(client, status="submitted", title="Other Owner Run Review")
        register = client.post(
            "/api/auth/register",
            json={"name": "Run Review Other", "email": "run-review-other@example.com", "password": "student123"},
        )
        other_headers = {"Authorization": f"Bearer {register.json()['token']}"}
        forbidden = client.post(f"/api/submissions/{other_submission_id}/run-review", headers=other_headers)
        assert forbidden.status_code == 403

        _, admin_submission_id = _create_pending_submission(client, status="resubmitted", title="Admin Run Review")
        admin = client.post(f"/api/submissions/{admin_submission_id}/run-review", headers=_admin_headers(client))
        assert admin.status_code == 200


def test_run_review_cannot_override_terminal_or_illegal_statuses():
    with TestClient(app) as client:
        for status in ["approved", "rejected", "auto_approved", "archived"]:
            _, submission_id = _create_pending_submission(client, status=status, title=f"Terminal {status}")
            before_reviews = _count_rows(ReviewResult)
            response = client.post(f"/api/submissions/{submission_id}/run-review", headers=_admin_headers(client))
            assert response.status_code == 409
            with get_sessionmaker()() as db:
                unchanged = db.query(Submission).filter(Submission.id == submission_id).one()
                version = db.query(SubmissionVersion).filter(SubmissionVersion.submission_id == submission_id).one()
                assert unchanged.status == status
                assert version.status == status
            assert _count_rows(ReviewResult) == before_reviews

        _, illegal_id = _create_pending_submission(client, status="need_revision", title="Illegal Need Revision Run Review")
        response = client.post(f"/api/submissions/{illegal_id}/run-review", headers=_admin_headers(client))
        assert response.status_code == 409
        with get_sessionmaker()() as db:
            unchanged = db.query(Submission).filter(Submission.id == illegal_id).one()
            assert unchanged.status == "need_revision"


def test_get_review_is_pure_read_and_enforces_owner():
    with TestClient(app) as client:
        task = _create_task(client, _auto_task_payload("Pure Read Review"))
        with get_sessionmaker()() as db:
            user = db.query(Submission).first().student
            submission = Submission(
                task_id=task["id"],
                student_id=user.id,
                title="Manual pending package",
                status="submitted",
                current_round=1,
                form_payload={"student_name": "Li Ming"},
                files=[],
            )
            db.add(submission)
            db.flush()
            version = SubmissionVersion(
                submission_id=submission.id,
                version_no=1,
                title=submission.title,
                status=submission.status,
                form_payload=submission.form_payload,
                files=[],
                change_summary=["manual pending"],
            )
            db.add(version)
            db.commit()
            submission_id = submission.id

        before_reviews = _count_rows(ReviewResult)
        response = client.get(f"/api/submissions/{submission_id}/review", headers=_student_headers(client))
        assert response.status_code == 404
        assert _count_rows(ReviewResult) == before_reviews
        with get_sessionmaker()() as db:
            unchanged = db.query(Submission).filter(Submission.id == submission_id).one()
            version = db.query(SubmissionVersion).filter(SubmissionVersion.submission_id == submission_id).one()
            assert unchanged.status == "submitted"
            assert version.status == "submitted"

        register = client.post(
            "/api/auth/register",
            json={"name": "Other Student", "email": "other-reader@example.com", "password": "student123"},
        )
        assert register.status_code == 200
        other_headers = {"Authorization": f"Bearer {register.json()['token']}"}
        forbidden = client.get(f"/api/submissions/{submission_id}/review", headers=other_headers)
        assert forbidden.status_code == 403
        admin = client.get(f"/api/submissions/{submission_id}/review", headers=_admin_headers(client))
        assert admin.status_code == 404


def test_get_review_reads_existing_result_for_owner_and_admin_without_writing():
    with TestClient(app) as client:
        task = _create_task(client, _auto_task_payload("Existing Review Read"))
        asset = _upload_asset(client, "Existing Review Read Application Form.txt", b"Student Name: Li Ming")
        submission_response = client.post(
            f"/api/tasks/{task['id']}/submissions",
            json={
                "title": "Existing review",
                "form_payload": {"student_name": "Li Ming"},
                "files": [_file_from_asset(asset, material_id=_material_id(task))],
            },
            headers=_student_headers(client),
        )
        assert submission_response.status_code == 200
        submission_id = submission_response.json()["id"]

        with get_sessionmaker()() as db:
            before_reviews = db.query(ReviewResult).count()
            before_status = db.query(Submission).filter(Submission.id == submission_id).one().status
            before_version_status = db.query(SubmissionVersion).filter(SubmissionVersion.submission_id == submission_id).one().status

        owner = client.get(f"/api/submissions/{submission_id}/review", headers=_student_headers(client))
        assert owner.status_code == 200
        admin = client.get(f"/api/submissions/{submission_id}/review", headers=_admin_headers(client))
        assert admin.status_code == 200
        assert admin.json()["submission_id"] == submission_id

        with get_sessionmaker()() as db:
            assert db.query(ReviewResult).count() == before_reviews
            assert db.query(Submission).filter(Submission.id == submission_id).one().status == before_status
            assert db.query(SubmissionVersion).filter(SubmissionVersion.submission_id == submission_id).one().status == before_version_status


def test_public_registration_and_token_forgery_are_rejected():
    with TestClient(app) as client:
        admin_register = client.post(
            "/api/auth/register",
            json={"name": "Bad Admin", "email": "bad-admin@example.com", "password": "student123", "role": "admin"},
        )
        assert admin_register.status_code == 400
        student_register = client.post(
            "/api/auth/register",
            json={"name": "Good Student", "email": "good-student@example.com", "password": "student123"},
        )
        assert student_register.status_code == 200
        assert student_register.json()["user"]["role"] == "student"

        forged = client.get("/api/submissions", headers={"Authorization": "Bearer local-token-1"})
        assert forged.status_code == 401
        token = student_register.json()["token"]
        tampered = token[:-1] + ("a" if token[-1] != "a" else "b")
        bad_signature = client.get("/api/submissions", headers={"Authorization": f"Bearer {tampered}"})
        assert bad_signature.status_code == 401


def test_admin_review_uses_authenticated_reviewer_not_payload():
    with TestClient(app) as client:
        _, submission = _create_ready_for_review_submission(client, "Reviewer Payload Ignored")
        response = client.post(
            f"/api/submissions/{submission['id']}/admin-review",
            json={"decision": "approved", "comment": "ok", "reviewer_id": 999999},
            headers=_admin_headers(client),
        )
        assert response.status_code == 200
        with get_sessionmaker()() as db:
            review = db.query(OperationLog).filter(OperationLog.target_id == submission["id"]).order_by(OperationLog.id.desc()).first()
            assert review.payload["actor_id"] == 1


def test_task_status_schema_rejects_submission_statuses_and_defaults_draft():
    with TestClient(app) as client:
        rejected = client.post(
            "/api/tasks",
            json={"title": "Bad Task Status", "status": "auto_approved"},
            headers=_admin_headers(client),
        )
        assert rejected.status_code == 422
        illegal = client.post(
            "/api/tasks",
            json={"title": "Illegal Task Status", "status": "need_revision"},
            headers=_admin_headers(client),
        )
        assert illegal.status_code == 422
        created = client.post("/api/tasks", json={"title": "Default Draft Task"}, headers=_admin_headers(client))
        assert created.status_code == 200
        assert created.json()["status"] == "draft"


def test_asset_task_binding_material_id_and_missing_file_guards():
    with TestClient(app) as client:
        task1 = _create_task(client, _auto_task_payload("Asset Bound One"))
        task2 = _create_task(client, _auto_task_payload("Asset Bound Two"))
        bound_asset = _upload_asset(client, "Asset Bound One Application Form.txt", b"Student Name: Li Ming", task_id=task1["id"])
        rejected = client.post(
            f"/api/tasks/{task2['id']}/submissions",
            json={"title": "Cross task", "form_payload": {"student_name": "Li Ming"}, "files": [_file_from_asset(bound_asset)]},
            headers=_student_headers(client),
        )
        assert rejected.status_code == 400
        with get_sessionmaker()() as db:
            asset = db.query(TaskAsset).filter(TaskAsset.id == bound_asset["id"]).one()
            assert asset.task_id == task1["id"]

        foreign_material_asset = _upload_asset(client, "Foreign Material Id Application Form.txt", b"Student Name: Li Ming")
        foreign_material = client.post(
            f"/api/tasks/{task1['id']}/submissions",
            json={
                "title": "Foreign material id",
                "form_payload": {"student_name": "Li Ming"},
                "files": [_file_from_asset(foreign_material_asset, material_id=_material_id(task2))],
            },
            headers=_student_headers(client),
        )
        assert foreign_material.status_code == 400

        with get_sessionmaker()() as db:
            material_id = db.query(TaskAsset).filter(TaskAsset.id == bound_asset["id"]).one().task.materials[0].id
        mismatch_asset = _upload_asset(client, "Material Id Mismatch Application Form.txt", b"Student Name: Li Ming")
        mismatch_payload = _file_from_asset(mismatch_asset, "Wrong Material")
        mismatch_payload["material_id"] = material_id
        mismatch = client.post(
            f"/api/tasks/{task1['id']}/submissions",
            json={"title": "Mismatch", "form_payload": {"student_name": "Li Ming"}, "files": [mismatch_payload]},
            headers=_student_headers(client),
        )
        assert mismatch.status_code == 400

        missing_asset = _upload_asset(client, "Missing File Application Form.txt", b"Student Name: Li Ming")
        with get_sessionmaker()() as db:
            asset = db.query(TaskAsset).filter(TaskAsset.id == missing_asset["id"]).one()
            Path(asset.storage_path).unlink()
            db.commit()
        missing = client.post(
            f"/api/tasks/{task1['id']}/submissions",
            json={"title": "Missing file", "form_payload": {"student_name": "Li Ming"}, "files": [_file_from_asset(missing_asset)]},
            headers=_student_headers(client),
        )
        assert missing.status_code == 400

        legal = client.post(
            f"/api/tasks/{task1['id']}/submissions",
            json={
                "title": "Current task asset",
                "form_payload": {"student_name": "Li Ming"},
                "files": [_file_from_asset(bound_asset, material_name="", material_id=_material_id(task1))],
            },
            headers=_student_headers(client),
        )
        assert legal.status_code == 200
        stored_file = legal.json()["files"][0]
        assert stored_file["material_id"] == _material_id(task1)
        assert stored_file["material_name"] == "Application Form"


def test_resubmit_uses_same_asset_validation_and_terminal_statuses_block_reopen():
    with TestClient(app) as client:
        task = _create_task(client, _auto_task_payload("Resubmit Boundary"))
        review = _submit_and_review(client, task["id"], [])
        assert review["status"] == "need_revision"
        submission_id = review["submission_id"]
        bad_asset = _upload_asset(client, "Other Task Asset.txt", b"Student Name: Li Ming", task_id=_create_task(client, _auto_task_payload("Other Task"))["id"])
        bad = client.post(
            f"/api/submissions/{submission_id}/resubmit",
            json={"title": "Bad resubmit", "form_payload": {"student_name": "Li Ming"}, "files": [_file_from_asset(bad_asset)]},
            headers=_student_headers(client),
        )
        assert bad.status_code == 400
        with get_sessionmaker()() as db:
            unchanged_bad_asset = db.query(TaskAsset).filter(TaskAsset.id == bad_asset["id"]).one()
            assert unchanged_bad_asset.task_id is not None
            assert unchanged_bad_asset.task_id != task["id"]

        approved_task = _create_task(client, _auto_task_payload("Terminal Resubmit"))
        terminal = _submit_and_review(
            client,
            approved_task["id"],
            [_text_file(client, "Terminal Resubmit Application Form.txt", "Student Name: Li Ming")],
        )
        assert terminal["status"] == "auto_approved"
        retry_asset = _upload_asset(client, "Retry Terminal Application Form.txt", b"Student Name: Li Ming")
        blocked = client.post(
            f"/api/submissions/{terminal['submission_id']}/resubmit",
            json={"title": "Retry", "form_payload": {"student_name": "Li Ming"}, "files": [_file_from_asset(retry_asset)]},
            headers=_student_headers(client),
        )
        assert blocked.status_code == 409


def test_review_and_admin_review_rollback_on_commit_failure(monkeypatch):
    import app.routes.platform as platform

    original_commit = platform._commit_or_rollback
    with TestClient(app, raise_server_exceptions=False) as client:
        task = _create_task(client, _auto_task_payload("Commit Failure Review"))
        file_payload = _text_file(client, "Commit Failure Review Application Form.txt", "Student Name: Li Ming", material_id=_material_id(task))

        def fail_commit(db):
            db.rollback()
            raise RuntimeError("commit failed")

        monkeypatch.setattr(platform, "_commit_or_rollback", fail_commit)
        response = client.post(
            f"/api/tasks/{task['id']}/submissions",
            json={"title": "Rollback", "form_payload": {"student_name": "Li Ming"}, "files": [file_payload]},
            headers=_student_headers(client),
        )
        assert response.status_code == 500
        with get_sessionmaker()() as db:
            assert db.query(Submission).filter(Submission.title == "Rollback").count() == 0

    monkeypatch.setattr(platform, "_commit_or_rollback", original_commit)
    with TestClient(app, raise_server_exceptions=False) as client:
        _, submission = _create_ready_for_review_submission(client, "Admin Commit Failure")
        original = client.get(f"/api/submissions/{submission['id']}", headers=_admin_headers(client)).json()["status"]

        def fail_admin_commit(db):
            db.rollback()
            raise RuntimeError("admin commit failed")

        monkeypatch.setattr(platform, "_commit_or_rollback", fail_admin_commit)
        failed = client.post(
            f"/api/submissions/{submission['id']}/admin-review",
            json={"decision": "approved", "comment": "will fail"},
            headers=_admin_headers(client),
        )
        assert failed.status_code == 500
        stored = client.get(f"/api/submissions/{submission['id']}", headers=_admin_headers(client)).json()
        assert stored["status"] == original


def test_scene_templates_create_draft_and_copy_configuration():
    with TestClient(app) as client:
        scenes = client.get("/api/scene-templates")
        assert scenes.status_code == 200
        assert {item["scene_key"] for item in scenes.json()} >= {
            "contest_score_recognition",
            "internship_certificate_review",
            "research_achievement_recognition",
        }
        version = _first_scene_version(client)
        created = client.post(
            "/api/tasks/from-scene",
            json={"scene_template_version_id": version["id"]},
            headers=_admin_headers(client),
        )
        assert created.status_code == 200
        task = created.json()
        assert task["status"] == "draft"
        assert task["creation_source"] == "scene"
        assert task["scene_template_version_id"] == version["id"]
        assert {"申请表", "获奖证书"} <= {item["name"] for item in task["materials"]}
        assert {"student_name", "student_id", "award_date", "award_level"} <= {item["field_key"] for item in task["fields"]}
        assert "claimed_score" not in {item["field_key"] for item in task["fields"]}
        assert {"date_range"} <= {item["rule_type"] for item in task["rules"]}
        assert "enum_score_mapping" not in {item["rule_type"] for item in task["rules"]}


def test_scene_snapshot_is_copied_and_required_parameters_warn_before_publish():
    with TestClient(app) as client:
        version = _first_scene_version(client)
        created = client.post(
            "/api/tasks/from-scene",
            json={"scene_template_version_id": version["id"], "title": "场景快照测试"},
            headers=_admin_headers(client),
        ).json()
        with get_sessionmaker()() as db:
            stored_version = db.query(SceneTemplateVersion).filter(SceneTemplateVersion.id == version["id"]).one()
            original_snapshot = dict(stored_version.specification_snapshot)
            snapshot = dict(stored_version.specification_snapshot)
            snapshot["materials"] = [{"name": "后续新增材料", "required": True}]
            stored_version.specification_snapshot = snapshot
            db.commit()
        unchanged = client.get(f"/api/tasks/{created['id']}").json()
        assert "后续新增材料" not in {item["name"] for item in unchanged["materials"]}
        with get_sessionmaker()() as db:
            stored_version = db.query(SceneTemplateVersion).filter(SceneTemplateVersion.id == version["id"]).one()
            stored_version.specification_snapshot = original_snapshot
            db.commit()

        check = client.get(f"/api/tasks/{created['id']}/publish-check", headers=_admin_headers(client))
        assert check.status_code == 200
        assert check.json()["can_publish"] is True
        assert "recognition_start_date" in check.json()["missing_parameters"]
        publish = client.post(f"/api/tasks/{created['id']}/publish", headers=_admin_headers(client))
        assert publish.status_code == 200


def test_scene_parameter_type_validation_warns_before_publish():
    with TestClient(app) as client:
        version = _first_scene_version(client)
        task = client.post("/api/tasks/from-scene", json={"scene_template_version_id": version["id"]}, headers=_admin_headers(client)).json()
        bad_date = {
            "recognition_start_date": "2025/09/01",
            "recognition_end_date": "2026-08-31",
        }
        client.patch(f"/api/tasks/{task['id']}", json={"parameter_values": bad_date}, headers=_admin_headers(client))
        check = client.get(f"/api/tasks/{task['id']}/publish-check", headers=_admin_headers(client)).json()
        assert any("应为日期" in item for item in check["warnings"])

def test_custom_task_defaults_suggested_rules_and_publish_suggestions():
    with TestClient(app) as client:
        created = client.post(
            "/api/tasks",
            json={
                "title": "自定义任务",
                "fields": [{"field_key": "student_name", "label": "姓名", "required": True, "source_material": "申请表"}],
                "materials": [{"name": "申请表", "required": True, "accepted_types": ["txt"]}],
            },
            headers=_admin_headers(client),
        )
        assert created.status_code == 200
        task = created.json()
        assert task["status"] == "draft"
        assert {"file_exists", "document_parse", "material_required", "required_field", "required_check_incomplete_blocks_auto_pass", "identity_consistency"} <= {rule["rule_type"] for rule in task["rules"]}

        with get_sessionmaker()() as db:
            db.add(
                TaskRule(
                    task_id=task["id"],
                    name="未确认建议",
                    rule_type="date_range",
                    field_key="missing_field",
                    source="suggested",
                    confirmed=False,
                    applicant_visible=True,
                    message="建议规则",
                    config={"start_parameter": "x", "end_parameter": "y"},
                )
            )
            db.commit()
        check = client.get(f"/api/tasks/{task['id']}/publish-check", headers=_admin_headers(client)).json()
        assert any("suggested" in item for item in check["warnings"])
        assert check["confirmed_rules_count"] == len([rule for rule in task["rules"] if rule["enabled"] and rule["confirmed"]])

        no_material = client.post("/api/tasks", json={"title": "无材料任务"}, headers=_admin_headers(client)).json()
        check = client.get(f"/api/tasks/{no_material['id']}/publish-check", headers=_admin_headers(client)).json()
        assert any("材料要求" in item for item in check["suggestions"])
        published = client.post(f"/api/tasks/{no_material['id']}/publish", headers=_admin_headers(client))
        assert published.status_code == 200


def test_publish_check_suggests_missing_required_rules_bad_refs_ambiguous_and_hidden_rules():
    with TestClient(app) as client:
        task = client.post(
            "/api/tasks",
            json={
                "title": "发布检查任务",
                "fields": [{"field_key": "student_name", "label": "姓名", "required": True, "source_material": "申请表"}],
                "materials": [{"name": "申请表", "required": True, "accepted_types": ["txt"]}],
                "rules": [
                    {"name": "错误字段引用", "rule_type": "date_range", "field_key": "missing", "config": {"start_parameter": "start", "end_parameter": "end"}, "severity": "high", "message": "日期检查"},
                    {"name": "本学年检查", "rule_type": "custom_check", "config": {}, "severity": "high", "message": "必须符合本学年要求"},
                    {"name": "隐藏强制规则", "rule_type": "custom_required", "config": {}, "severity": "high", "message": "隐藏", "applicant_visible": False},
                ],
            },
            headers=_admin_headers(client),
        ).json()
        with get_sessionmaker()() as db:
            db.query(TaskRule).filter(TaskRule.task_id == task["id"], TaskRule.rule_type == "material_required").delete(synchronize_session=False)
            db.query(TaskRule).filter(TaskRule.task_id == task["id"], TaskRule.rule_type == "required_field").delete(synchronize_session=False)
            db.commit()
        check = client.get(f"/api/tasks/{task['id']}/publish-check", headers=_admin_headers(client)).json()
        assert any("材料完整性检查" in item for item in check["suggestions"])
        assert any("完整性检查" in item for item in check["suggestions"])
        assert any("不存在的字段" in item for item in check["warnings"])
        assert any("模糊规则" in item for item in check["suggestions"])
        assert any("申请人可见说明" in item for item in check["suggestions"])


def test_update_cannot_publish_and_publish_creates_immutable_task_version():
    with TestClient(app) as client:
        version = _first_scene_version(client)
        task = client.post("/api/tasks/from-scene", json={"scene_template_version_id": version["id"], "title": "发布快照任务"}, headers=_admin_headers(client)).json()
        direct = client.patch(f"/api/tasks/{task['id']}", json={"status": "published"}, headers=_admin_headers(client))
        assert direct.status_code == 400

        _fill_contest_parameters(client, task["id"])
        published = client.post(f"/api/tasks/{task['id']}/publish", headers=_admin_headers(client))
        assert published.status_code == 200
        task_version = published.json()
        assert task_version["version_no"] == 1
        assert task_version["snapshot"]["creation_source"] == "scene"
        assert task_version["snapshot"]["material_requirements"]
        assert task_version["snapshot"]["field_definitions"]
        assert task_version["snapshot"]["rules"]
        assert task_version["snapshot"]["review_policy"] is not None
        assert task_version["snapshot"]["applicant_visible_requirements"]

        client.patch(f"/api/tasks/{task['id']}", json={"title": "发布后改名"}, headers=_admin_headers(client))
        with get_sessionmaker()() as db:
            version_row = db.query(TaskVersion).filter(TaskVersion.id == task_version["id"]).one()
            task_row = db.query(ApprovalTask).filter(ApprovalTask.id == task["id"]).one()
            assert task_row.current_task_version_id == version_row.id
            assert version_row.snapshot["task"]["title"] == "发布快照任务"


def test_history_copy_uses_snapshot_and_marks_time_sensitive_parameters_unconfirmed():
    with TestClient(app) as client:
        version = _first_scene_version(client)
        source = client.post("/api/tasks/from-scene", json={"scene_template_version_id": version["id"], "title": "历史源任务"}, headers=_admin_headers(client)).json()
        _fill_contest_parameters(client, source["id"])
        publish = client.post(f"/api/tasks/{source['id']}/publish", headers=_admin_headers(client))
        assert publish.status_code == 200

        copied = client.post("/api/tasks/copy", json={"source_task_id": source["id"], "title": "历史复制任务"}, headers=_admin_headers(client))
        assert copied.status_code == 200
        copy_task = copied.json()
        assert copy_task["status"] == "draft"
        assert copy_task["creation_source"] == "history"
        assert copy_task["copied_from_task_id"] == source["id"]
        assert copy_task["parameter_values"]["requires_reconfirmation"] is True
        assert any(rule["confirmed"] is False for rule in copy_task["rules"] if rule["rule_type"] == "date_range")

        client.patch(f"/api/tasks/{copy_task['id']}", json={"title": "复制任务已修改"}, headers=_admin_headers(client))
        assert client.get(f"/api/tasks/{source['id']}").json()["title"] == "历史源任务"
        check = client.get(f"/api/tasks/{copy_task['id']}/publish-check", headers=_admin_headers(client)).json()
        assert any("时效性参数尚未重新确认" in item for item in check["warnings"])
        published_copy = client.post(f"/api/tasks/{copy_task['id']}/publish", headers=_admin_headers(client))
        assert published_copy.status_code == 200


def test_applicant_requirements_are_public_and_submission_binds_task_version():
    with TestClient(app) as client:
        version = _first_scene_version(client)
        task = client.post("/api/tasks/from-scene", json={"scene_template_version_id": version["id"], "title": "申请人公开要求"}, headers=_admin_headers(client)).json()
        _fill_contest_parameters(client, task["id"])
        published = client.post(f"/api/tasks/{task['id']}/publish", headers=_admin_headers(client)).json()
        public = client.get(f"/api/tasks/{task['id']}/applicant-requirements")
        assert public.status_code == 200
        data = public.json()
        assert data["task_version_id"] == published["id"]
        assert data["required_materials"]
        assert data["fields"]
        assert data["public_parameters"]
        assert data["public_rules"]
        assert "internal_revision_no" not in str(data)
        assert "rule_type" not in str(data)
        assert "auto_approve_confidence" not in str(data)

        material_id = client.get(f"/api/tasks/{task['id']}").json()["materials"][0]["id"]
        file_payload = _text_file(client, "公开要求申请表.txt", "姓名: 李明", "申请表", material_id=material_id)
        submission = client.post(
            f"/api/tasks/{task['id']}/submissions",
            json={"title": "绑定版本提交", "form_payload": {"student_name": "李明"}, "files": [file_payload]},
            headers=_student_headers(client),
        )
        assert submission.status_code == 200
        assert submission.json()["task_version_id"] == published["id"]


def test_draft_material_and_field_crud_is_limited_to_drafts_and_validates_refs():
    with TestClient(app) as client:
        created = client.post("/api/tasks", json={"title": "配置编辑草稿"}, headers=_admin_headers(client))
        assert created.status_code == 200
        task = created.json()

        material = client.post(
            f"/api/tasks/{task['id']}/materials",
            json={
                "name": "申请表",
                "description": "申请人填写的表格",
                "required": True,
                "accepted_types": ["txt"],
                "min_count": 1,
                "max_count": 2,
                "requires_template": True,
                "missing_message": "请上传申请表",
            },
            headers=_admin_headers(client),
        )
        assert material.status_code == 200
        saved_material = material.json()["materials"][0]
        assert saved_material["max_count"] == 2
        assert saved_material["requires_template"] is True

        field = client.post(
            f"/api/tasks/{task['id']}/fields",
            json={
                "field_key": "student_name",
                "label": "姓名",
                "required": True,
                "data_type": "text",
                "source_material": "申请表",
                "description": "申请人姓名",
            },
            headers=_admin_headers(client),
        )
        assert field.status_code == 200
        assert field.json()["fields"][0]["source_material"] == "申请表"

        bad_field = client.post(
            f"/api/tasks/{task['id']}/fields",
            json={"field_key": "bad", "label": "错误来源", "source_material": "其他任务材料"},
            headers=_admin_headers(client),
        )
        assert bad_field.status_code == 400

        with get_sessionmaker()() as db:
            db.add(
                TaskRule(
                    task_id=task["id"],
                    name="引用姓名",
                    rule_type="required_field",
                    config={"required_fields": ["student_name"]},
                    source="custom",
                    confirmed=True,
                )
            )
            db.commit()

        blocked_delete = client.delete(f"/api/tasks/{task['id']}/fields/student_name", headers=_admin_headers(client))
        assert blocked_delete.status_code == 409
        assert "引用姓名" in blocked_delete.text

        updated = client.patch(
            f"/api/tasks/{task['id']}/materials/{saved_material['id']}",
            json={
                "name": "申请表",
                "description": "更新后的说明",
                "required": False,
                "accepted_types": ["pdf", "docx"],
                "min_count": 0,
                "max_count": 3,
                "requires_template": False,
                "missing_message": "",
            },
            headers=_admin_headers(client),
        )
        assert updated.status_code == 200
        assert updated.json()["materials"][0]["required"] is False

        _fill_contest_parameters(client, task["id"], mapping={"国家级一等奖": 5})
        with get_sessionmaker()() as db:
            task_row = db.query(ApprovalTask).filter(ApprovalTask.id == task["id"]).one()
            task_row.scene_template_version_id = _first_scene_version(client)["id"]
            db.add(TaskRule(task_id=task["id"], name="材料完整性", rule_type="material_required", config={"required_materials": ["申请表"]}, severity="high", message="材料齐全", confirmed=True))
            db.commit()
        published = client.post(f"/api/tasks/{task['id']}/publish", headers=_admin_headers(client))
        assert published.status_code in {200, 400}
        after_publish = client.post(f"/api/tasks/{task['id']}/materials", json={"name": "发布后材料"}, headers=_admin_headers(client))
        if published.status_code == 200:
            assert after_publish.status_code == 409


def test_suggested_rule_confirm_ignore_persist_and_publish_snapshot_filters():
    with TestClient(app) as client:
        task = client.post(
            "/api/tasks",
            json={
                "title": "建议规则任务",
                "fields": [{"field_key": "student_name", "label": "姓名", "source_material": "申请表"}],
                "materials": [{"name": "申请表", "accepted_types": ["txt"]}],
            },
            headers=_admin_headers(client),
        ).json()
        with get_sessionmaker()() as db:
            db.add_all(
                [
                    TaskRule(
                        task_id=task["id"],
                        name="待确认建议",
                        rule_type="required_field",
                        source="suggested",
                        confirmed=False,
                        enabled=True,
                        config={"required_fields": ["student_name"]},
                        message="建议补充姓名必填",
                    ),
                    TaskRule(
                        task_id=task["id"],
                        name="待忽略建议",
                        rule_type="regex",
                        field_key="student_name",
                        source="suggested",
                        confirmed=False,
                        enabled=True,
                        config={"pattern": "^李"},
                        message="建议姓氏检查",
                    ),
                ]
            )
            db.commit()

        fresh = client.get(f"/api/tasks/{task['id']}").json()
        suggest = {rule["name"]: rule for rule in fresh["rules"] if rule["source"] == "suggested"}
        check = client.get(f"/api/tasks/{task['id']}/publish-check", headers=_admin_headers(client)).json()
        assert any("suggested" in item for item in check["warnings"])

        confirmed = client.post(f"/api/tasks/{task['id']}/rules/{suggest['待确认建议']['id']}/confirm", headers=_admin_headers(client))
        assert confirmed.status_code == 200
        ignored = client.post(f"/api/tasks/{task['id']}/rules/{suggest['待忽略建议']['id']}/ignore", headers=_admin_headers(client))
        assert ignored.status_code == 200

        reloaded = client.get(f"/api/tasks/{task['id']}").json()
        rules = {rule["name"]: rule for rule in reloaded["rules"]}
        assert rules["待确认建议"]["confirmed"] is True
        assert rules["待确认建议"]["enabled"] is True
        assert rules["待忽略建议"]["decision"] == "ignored"
        assert rules["待忽略建议"]["enabled"] is False

        publish = client.post(f"/api/tasks/{task['id']}/publish", headers=_admin_headers(client))
        assert publish.status_code == 200, publish.text
        snapshot_rules = {rule["name"]: rule for rule in publish.json()["snapshot"]["rules"]}
        assert "待确认建议" in snapshot_rules
        assert "待忽略建议" not in snapshot_rules


def test_manual_review_actionable_statuses_match_dashboard_queue_and_admin_review():
    with TestClient(app) as client:
        ready_task, ready_id = _create_pending_submission(client, status="ready_for_review", title="Actionable Ready")
        resubmitted_task, resubmitted_id = _create_pending_submission(client, status="resubmitted", title="Not Actionable Resubmitted")
        under_task, under_id = _create_pending_submission(client, status="under_review", title="Not Actionable Under Review")

        dashboard = client.get("/api/dashboard/admin").json()
        task_row = next(item for item in dashboard["tasks"] if item["id"] == ready_task["id"])
        assert task_row["manual_review_count"] == 1
        assert next(item for item in dashboard["tasks"] if item["id"] == resubmitted_task["id"])["manual_review_count"] == 0
        assert next(item for item in dashboard["tasks"] if item["id"] == under_task["id"])["manual_review_count"] == 0
        queue_ids = [item["id"] for item in dashboard["submissions"] if item["status"] == "ready_for_review"]
        assert ready_id in queue_ids
        assert resubmitted_id not in queue_ids
        assert under_id not in queue_ids

        blocked_resubmitted = client.post(
            f"/api/submissions/{resubmitted_id}/admin-review",
            json={"decision": "approved"},
            headers=_admin_headers(client),
        )
        assert blocked_resubmitted.status_code == 409
        approved = client.post(
            f"/api/submissions/{ready_id}/admin-review",
            json={"decision": "approved"},
            headers=_admin_headers(client),
        )
        assert approved.status_code == 200
        after = client.get("/api/dashboard/admin").json()
        task_after = next(item for item in after["tasks"] if item["id"] == ready_task["id"])
        assert task_after["manual_review_count"] == 0


def test_task_submission_archive_and_dossier_include_version_reviews():
    with TestClient(app) as client:
        task, submission = _create_ready_for_review_submission(client, "Archive Dossier")
        archive = client.get(f"/api/tasks/{task['id']}/submissions", headers=_admin_headers(client))
        assert archive.status_code == 200
        row = next(item for item in archive.json() if item["submission"]["id"] == submission["id"])
        assert row["student"]["email"] == "student@campus.local"
        assert row["latest_review"]["status"] == "ready_for_review"
        assert row["latest_admin_review"] is None
        assert row["needs_manual_review"] is True

        reviewed = client.post(
            f"/api/submissions/{submission['id']}/admin-review",
            json={"decision": "approved", "comment": "archive approved"},
            headers=_admin_headers(client),
        )
        assert reviewed.status_code == 200

        dossier = client.get(f"/api/submissions/{submission['id']}/dossier", headers=_admin_headers(client))
        assert dossier.status_code == 200
        body = dossier.json()
        assert body["task"]["id"] == task["id"]
        assert body["student"]["email"] == "student@campus.local"
        assert body["versions"][0]["review"]["status"] == "ready_for_review"
        assert body["versions"][0]["admin_review"]["decision"] == "approved"
        assert body["versions"][0]["admin_review"]["comment"] == "archive approved"
        assert body["needs_manual_review"] is False


def test_dossier_deduplicates_submission_versions_and_keeps_reviews():
    with TestClient(app) as client:
        task, submission = _create_ready_for_review_submission(client, "Duplicate Versions")
        with get_sessionmaker()() as db:
            original = (
                db.query(SubmissionVersion)
                .filter(SubmissionVersion.submission_id == submission["id"], SubmissionVersion.version_no == 1)
                .one()
            )
            duplicate_a = SubmissionVersion(
                submission_id=submission["id"],
                version_no=2,
                title="duplicate a",
                status="ready_for_review",
                form_payload={"student_name": "A"},
                files=[],
            )
            duplicate_b = SubmissionVersion(
                submission_id=submission["id"],
                version_no=2,
                title="duplicate b",
                status="ready_for_review",
                form_payload={"student_name": "B"},
                files=[],
            )
            db.add_all([duplicate_a, duplicate_b])
            db.flush()
            db.add(
                ReviewResult(
                    submission_id=submission["id"],
                    version_id=duplicate_a.id,
                    status="ready_for_review",
                    risk_level="low",
                    route="assisted_manual_review",
                    confidence=95,
                )
            )
            db.add(
                AdminReview(
                    submission_id=submission["id"],
                    version_id=duplicate_b.id,
                    decision="approved",
                    comment="kept after dedupe",
                )
            )
            stored = db.query(Submission).filter(Submission.id == submission["id"]).one()
            stored.current_round = 2
            original.status = "ready_for_review"
            db.commit()

        dossier = client.get(f"/api/submissions/{submission['id']}/dossier", headers=_admin_headers(client))
        assert dossier.status_code == 200
        versions = dossier.json()["versions"]
        assert [item["version"]["version_no"] for item in versions] == [1, 2]
        second = versions[1]
        assert second["review"]["status"] == "ready_for_review"
        assert second["admin_review"]["comment"] == "kept after dedupe"

        with get_sessionmaker()() as db:
            duplicate_count = (
                db.query(SubmissionVersion)
                .filter(SubmissionVersion.submission_id == submission["id"], SubmissionVersion.version_no == 2)
                .count()
            )
            assert duplicate_count == 1


def test_submission_archive_permissions_and_asset_download_permissions():
    with TestClient(app) as client:
        task = _create_task(client, _auto_task_payload("Archive Permissions"))
        student_file = _text_file(client, "Archive Permissions Application Form.txt", "Student Name: Li Ming", material_id=_material_id(task))
        submission = client.post(
            f"/api/tasks/{task['id']}/submissions",
            json={"title": "Owned archive", "form_payload": {"student_name": "Li Ming"}, "files": [student_file]},
            headers=_student_headers(client),
        )
        assert submission.status_code == 200

        own = client.get(f"/api/submissions/{submission.json()['id']}/dossier", headers=_student_headers(client))
        assert own.status_code == 200
        admin = client.get(f"/api/tasks/{task['id']}/submissions", headers=_admin_headers(client))
        assert admin.status_code == 200
        forbidden = client.get(f"/api/tasks/{task['id']}/submissions", headers=_student_headers(client))
        assert forbidden.status_code == 403

        unauth_download = client.get(f"/api/assets/{student_file['asset_id']}/download")
        assert unauth_download.status_code == 401
        owner_download = client.get(f"/api/assets/{student_file['asset_id']}/download", headers=_student_headers(client))
        assert owner_download.status_code == 200
        admin_download = client.get(f"/api/assets/{student_file['asset_id']}/download", headers=_admin_headers(client))
        assert admin_download.status_code == 200


def test_resubmit_creates_version_reexecutes_review_and_does_not_remain_resubmitted():
    with TestClient(app) as client:
        task = _create_task(client, _auto_task_payload("补正继承与重审"))
        first_review = _submit_and_review(client, task["id"], [], form_payload={"student_name": ""})
        assert first_review["status"] == "need_revision"
        submission_id = first_review["submission_id"]
        first_versions = client.get(f"/api/submissions/{submission_id}/versions", headers=_student_headers(client)).json()
        assert len(first_versions) == 1

        file_payload = _text_file(client, "补正继承与重审 Application Form.txt", "Student Name: Li Ming", material_id=_material_id(task))
        resubmitted = client.post(
            f"/api/submissions/{submission_id}/resubmit",
            json={
                "title": "补正后材料",
                "form_payload": {"student_name": "Li Ming"},
                "files": [file_payload],
            },
            headers=_student_headers(client),
        )
        assert resubmitted.status_code == 200
        assert resubmitted.json()["status"] in {"ready_for_review", "auto_approved"}
        assert resubmitted.json()["status"] != "resubmitted"
        versions = client.get(f"/api/submissions/{submission_id}/versions", headers=_student_headers(client)).json()
        assert len(versions) == 2
        assert versions[0]["form_payload"] == {"student_name": ""}
        assert versions[1]["form_payload"] == {"student_name": "Li Ming"}
        latest_review = client.get(f"/api/submissions/{submission_id}/review", headers=_student_headers(client)).json()
        assert latest_review["version_no"] == 2
        assert latest_review["status"] == resubmitted.json()["status"]
