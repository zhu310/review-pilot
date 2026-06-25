"""Prepare repeatable local acceptance data for manual browser E2E checks.

Run from backend:
    python scripts/e2e_acceptance_seed.py
    python scripts/e2e_acceptance_seed.py --reset
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy import or_


ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

import app.models  # noqa: F401
from app.db.base import Base
from app.db.session import get_engine, get_sessionmaker
from app.main import app
from app.models import ApprovalTask, TaskAsset, TaskRule, User
from app.routes.platform import _hash_password, ensure_database_schema, seed_database


ADMIN_EMAIL = "e2e.admin@campus.local"
STUDENT_EMAIL = "e2e.student@campus.local"
PASSWORD = "e2e123456"
PREFIX = "E2E "
ASSET_DIR = REPO_ROOT / "docs" / "e2e-acceptance-assets"


def ensure_schema_and_base_seed() -> None:
    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    ensure_database_schema(engine)
    with get_sessionmaker()() as db:
        seed_database(db)


def reset_e2e_data() -> None:
    with get_sessionmaker()() as db:
        task_ids = [item.id for item in db.query(ApprovalTask).filter(ApprovalTask.title.like(f"{PREFIX}%")).all()]
        user_ids = [item.id for item in db.query(User).filter(User.email.in_([ADMIN_EMAIL, STUDENT_EMAIL])).all()]
        asset_filters = []
        if task_ids:
            asset_filters.append(TaskAsset.task_id.in_(task_ids))
        if user_ids:
            asset_filters.append(TaskAsset.owner_id.in_(user_ids))
        assets = db.query(TaskAsset).filter(or_(*asset_filters)).all() if asset_filters else []
        for asset in assets:
            try:
                Path(asset.storage_path).unlink(missing_ok=True)
            except OSError:
                pass
            db.delete(asset)
        for task in db.query(ApprovalTask).filter(ApprovalTask.id.in_(task_ids)).all() if task_ids else []:
            db.delete(task)
        for user in db.query(User).filter(User.id.in_(user_ids)).all() if user_ids else []:
            db.delete(user)
        db.commit()


def upsert_accounts() -> None:
    with get_sessionmaker()() as db:
        admin = db.query(User).filter(User.email == ADMIN_EMAIL).first()
        if not admin:
            db.add(User(name="E2E 管理员", email=ADMIN_EMAIL, password_hash=_hash_password(PASSWORD), role="admin"))
        else:
            admin.password_hash = _hash_password(PASSWORD)
            admin.role = "admin"
        student = db.query(User).filter(User.email == STUDENT_EMAIL).first()
        if not student:
            db.add(User(name="E2E 申请人", email=STUDENT_EMAIL, password_hash=_hash_password(PASSWORD), role="student"))
        else:
            student.password_hash = _hash_password(PASSWORD)
            student.role = "student"
        db.commit()


def login(client: TestClient, email: str) -> dict[str, str]:
    response = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    response.raise_for_status()
    return {"Authorization": f"Bearer {response.json()['token']}"}


def get_json(client: TestClient, path: str, headers: dict[str, str] | None = None):
    response = client.get(path, headers=headers)
    response.raise_for_status()
    return response.json()


def post_json(client: TestClient, path: str, payload: dict | None = None, headers: dict[str, str] | None = None):
    response = client.post(path, json=payload or {}, headers=headers)
    response.raise_for_status()
    return response.json()


def patch_json(client: TestClient, path: str, payload: dict, headers: dict[str, str]):
    response = client.patch(path, json=payload, headers=headers)
    response.raise_for_status()
    return response.json()


def create_custom_task(client: TestClient, headers: dict[str, str], title: str, mode: str) -> dict:
    payload = {
        "title": title,
        "description": "本地人工端到端验收夹具，可删除重建。",
        "category": "general",
        "review_policy": {
            "mode": mode,
            "min_review_samples": 0,
            "max_error_rate": 1,
            "max_false_approve_rate": 1,
            "auto_approve_confidence": 0.90,
            "manual_review_confidence": 0.70,
            "sampling_rate": 0,
            "high_risk_manual_review": True,
        },
        "fields": [
            {"field_key": "student_name", "label": "姓名", "required": True, "source_material": "申请表"},
            {"field_key": "student_id", "label": "学号", "required": True, "source_material": "申请表"},
            {"field_key": "project_level", "label": "项目级别", "required": True, "source_material": "项目证明"},
        ],
        "materials": [
            {"name": "申请表", "required": True, "accepted_types": ["txt"], "missing_message": "请上传申请表。"},
            {"name": "项目证明", "required": True, "accepted_types": ["txt"], "missing_message": "请上传项目证明。"},
        ],
    }
    task = post_json(client, "/api/tasks", payload, headers)
    post_json(client, f"/api/tasks/{task['id']}/publish", headers=headers)
    return get_json(client, f"/api/tasks/{task['id']}")


def upload_file(client: TestClient, headers: dict[str, str], filename: str, content: str) -> dict:
    response = client.post(
        "/api/assets",
        data={"asset_type": "submission_material", "description": "E2E 人工验收文件"},
        files={"file": (filename, content.encode("utf-8"), "text/plain")},
        headers=headers,
    )
    response.raise_for_status()
    return response.json()


def material_id(task: dict, name: str) -> int:
    return next(item["id"] for item in task["materials"] if item["name"] == name)


def submit_package(client: TestClient, headers: dict[str, str], task: dict, title: str, complete: bool) -> dict:
    app_asset = upload_file(
        client,
        headers,
        f"{title}-申请表.txt",
        "姓名: 李明\n学号: 2026123001\n项目级别: 国家级\n",
    )
    files = [
        {
            "asset_id": app_asset["id"],
            "material_id": material_id(task, "申请表"),
            "material_name": "申请表",
        }
    ]
    if complete:
        proof_asset = upload_file(
            client,
            headers,
            f"{title}-项目证明.txt",
            "项目证明\n姓名: 李明\n学号: 2026123001\n项目级别: 国家级\n",
        )
        files.append(
            {
                "asset_id": proof_asset["id"],
                "material_id": material_id(task, "项目证明"),
                "material_name": "项目证明",
            }
        )
    return post_json(
        client,
        f"/api/tasks/{task['id']}/submissions",
        {
            "title": title,
            "form_payload": {"student_name": "李明", "student_id": "2026123001", "project_level": "国家级"},
            "files": files,
        },
        headers,
    )


def create_scene_published_sample(client: TestClient, admin_headers: dict[str, str]) -> dict:
    scenes = get_json(client, "/api/scene-templates")
    contest = next(scene for scene in scenes if scene["scene_key"] == "contest_score_recognition")
    version_id = contest["versions"][0]["id"]
    task = post_json(
        client,
        "/api/tasks/from-scene",
        {"scene_template_version_id": version_id, "title": f"{PREFIX}竞赛加分认定已发布样本"},
        admin_headers,
    )
    task = patch_json(
        client,
        f"/api/tasks/{task['id']}",
        {
            "parameter_values": {
                "recognition_start_date": "2025-09-01",
                "recognition_end_date": "2026-08-31",
                "award_score_mapping": {"国家级一等奖": 5, "省级一等奖": 3},
            }
        },
        admin_headers,
    )
    post_json(client, f"/api/tasks/{task['id']}/publish", headers=admin_headers)
    return get_json(client, f"/api/tasks/{task['id']}")


def create_scene_draft_with_suggested_rule(client: TestClient, admin_headers: dict[str, str]) -> dict:
    scenes = get_json(client, "/api/scene-templates")
    contest = next(scene for scene in scenes if scene["scene_key"] == "contest_score_recognition")
    version_id = contest["versions"][0]["id"]
    task = post_json(
        client,
        "/api/tasks/from-scene",
        {"scene_template_version_id": version_id, "title": f"{PREFIX}场景草稿含 suggested 规则"},
        admin_headers,
    )
    with get_sessionmaker()() as db:
        exists = db.query(TaskRule).filter(TaskRule.task_id == task["id"], TaskRule.name == "E2E 待确认建议规则").first()
        if not exists:
            db.add(
                TaskRule(
                    task_id=task["id"],
                    name="E2E 待确认建议规则",
                    rule_type="required_field",
                    source="suggested",
                    confirmed=False,
                    enabled=True,
                    decision="active",
                    config={"required_fields": ["student_name"]},
                    message="建议确认姓名为必填字段。",
                    applicant_visible=True,
                    applicant_message="姓名为必填字段。",
                )
            )
            db.commit()
    return get_json(client, f"/api/tasks/{task['id']}")


def write_local_files() -> None:
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    (ASSET_DIR / "revision-replacement-project-proof.txt").write_text(
        "项目证明\n姓名: 李明\n学号: 2026123001\n项目级别: 国家级\n",
        encoding="utf-8",
    )
    (ASSET_DIR / "unchanged-application-form.txt").write_text(
        "姓名: 李明\n学号: 2026123001\n项目级别: 国家级\n",
        encoding="utf-8",
    )


def prepare() -> None:
    ensure_schema_and_base_seed()
    reset_e2e_data()
    upsert_accounts()
    write_local_files()
    with TestClient(app) as client:
        admin_headers = login(client, ADMIN_EMAIL)
        student_headers = login(client, STUDENT_EMAIL)
        history = create_custom_task(client, admin_headers, f"{PREFIX}可复制历史任务", "assisted_review")
        scene_sample = create_scene_published_sample(client, admin_headers)
        suggested_draft = create_scene_draft_with_suggested_rule(client, admin_headers)
        ready_task = create_custom_task(client, admin_headers, f"{PREFIX}人工复核任务", "assisted_review")
        revision_task = create_custom_task(client, admin_headers, f"{PREFIX}补正继承任务", "assisted_review")
        auto_task = create_custom_task(client, admin_headers, f"{PREFIX}自动审批任务", "auto_review")
        ready = submit_package(client, student_headers, ready_task, f"{PREFIX}ready_for_review 申请", True)
        need_revision = submit_package(client, student_headers, revision_task, f"{PREFIX}need_revision 申请", False)
        auto = submit_package(client, student_headers, auto_task, f"{PREFIX}auto_approved 申请", True)
        print("E2E acceptance data ready")
        print(f"admin={ADMIN_EMAIL} password={PASSWORD}")
        print(f"student={STUDENT_EMAIL} password={PASSWORD}")
        print(f"history_task_id={history['id']}")
        print(f"scene_published_task_id={scene_sample['id']}")
        print(f"suggested_draft_task_id={suggested_draft['id']}")
        print(f"ready_submission_id={ready['id']} status={ready['status']}")
        print(f"need_revision_submission_id={need_revision['id']} status={need_revision['status']}")
        print(f"auto_submission_id={auto['id']} status={auto['status']}")
        print(f"asset_dir={ASSET_DIR}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true", help="delete only E2E-prefixed tasks, E2E users, and their uploaded assets")
    args = parser.parse_args()
    ensure_schema_and_base_seed()
    if args.reset:
        reset_e2e_data()
        print("E2E acceptance data removed")
        return
    prepare()


if __name__ == "__main__":
    main()
