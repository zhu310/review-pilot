"""Scene-driven task creation, publish checks, and immutable task snapshots."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import re
from typing import Any

from sqlalchemy.orm import Session, object_session

from app.models import (
    ApprovalTask,
    MaterialRequirement,
    SceneTemplate,
    SceneTemplateVersion,
    TaskField,
    TaskRule,
    TaskVersion,
    TemplateLibraryItem,
)


SYSTEM_DEFAULT_RULES = [
    {
        "name": "文件必须真实存在",
        "rule_type": "file_exists",
        "severity": "medium",
        "message": "所有提交文件必须来自系统保存的真实上传文件。",
        "config": {"scope": "uploaded_assets"},
    },
    {
        "name": "文件必须能够解析",
        "rule_type": "document_parse",
        "severity": "high",
        "message": "必要材料无法解析时不得自动通过。",
        "config": {"scope": "required_materials"},
    },
    {
        "name": "必交材料必须齐全",
        "rule_type": "material_required",
        "severity": "high",
        "message": "缺少必交材料时需要补正。",
        "config": {"scope": "materials"},
    },
    {
        "name": "必填字段必须完整",
        "rule_type": "required_field",
        "severity": "high",
        "message": "必填字段必须填写完整。",
        "config": {"scope": "fields"},
    },
    {
        "name": "必要检查无法完成时不得自动通过",
        "rule_type": "required_check_incomplete_blocks_auto_pass",
        "severity": "medium",
        "message": "必要检查无法完成时进入人工复核或退回补正。",
        "config": {"scope": "routing"},
    },
    {
        "name": "关键个人信息一致性建议",
        "rule_type": "identity_consistency",
        "severity": "medium",
        "message": "姓名、学号等关键个人信息建议跨材料一致。",
        "config": {"field_keywords": ["姓名", "学号", "student_name", "student_id"]},
    },
    {
        "name": "附件类型合规",
        "rule_type": "file_type_allowed",
        "severity": "medium",
        "message": "上传文件类型必须符合附件要求。",
        "config": {"scope": "materials"},
    },
    {
        "name": "模板版本一致",
        "rule_type": "template_version_match",
        "severity": "high",
        "message": "已填写表格必须使用当前任务发布的正式模板。",
        "config": {"scope": "template"},
    },
    {
        "name": "表格内容需有材料依据",
        "rule_type": "cross_file_evidence_required",
        "severity": "high",
        "message": "表格中填写的关键申请信息应能在证明材料中找到依据。",
        "config": {"exclude_sources": ["申请表"]},
    },
    {
        "name": "高风险问题不得自动通过",
        "rule_type": "high_risk_manual_review",
        "severity": "high",
        "message": "存在高风险问题时必须进入人工复核或退回补正。",
        "config": {"scope": "routing"},
    },
]


BUILTIN_SCENES = [
    {
        "name": "竞赛加分认定",
        "description": "用于审核竞赛获奖材料、获奖等级、获奖日期和申请人信息一致性。",
        "scene_key": "contest_score_recognition",
        "category": "score_recognition",
        "display_name": "竞赛加分认定（2025-2026 学年版）",
        "academic_year_label": "2025-2026",
        "materials": [
            {"name": "申请表", "description": "填写姓名、学号、竞赛名称、获奖等级和获奖日期。", "required": True, "accepted_types": ["pdf", "doc", "docx"], "missing_message": "请上传竞赛认定申请表。"},
            {"name": "获奖证书", "description": "能够证明竞赛名称、获奖等级、获奖日期和获奖人的证书。", "required": True, "accepted_types": ["pdf", "jpg", "jpeg", "png"], "missing_message": "请上传获奖证书。"},
        ],
        "fields": [
            {"field_key": "student_name", "label": "姓名", "source_material": "申请表"},
            {"field_key": "student_id", "label": "学号", "source_material": "申请表"},
            {"field_key": "contest_name", "label": "竞赛名称", "source_material": "获奖证书"},
            {"field_key": "award_level", "label": "获奖等级", "data_type": "enum", "source_material": "获奖证书"},
            {"field_key": "award_date", "label": "获奖日期", "data_type": "date", "source_material": "获奖证书"},
        ],
        "rules": [
            {"name": "必交材料", "rule_type": "material_required", "config": {"required_materials": ["申请表", "获奖证书"]}, "message": "申请表和获奖证书必须齐全。"},
            {"name": "必填字段", "rule_type": "required_field", "config": {"required_fields": ["student_name", "student_id", "contest_name", "award_level", "award_date"]}, "message": "申请信息必须填写完整。"},
            {"name": "姓名一致性", "rule_type": "field_consistency", "field_key": "student_name", "config": {"compare_materials": ["申请表", "获奖证书"]}, "message": "申请表姓名须与获奖证书一致。"},
            {"name": "学号格式", "rule_type": "regex", "field_key": "student_id", "config": {"pattern": "^\\d{8,14}$"}, "message": "学号应为 8 至 14 位数字。"},
            {"name": "竞赛名称一致性", "rule_type": "field_consistency", "field_key": "contest_name", "config": {"compare_materials": ["申请表", "获奖证书"]}, "message": "申请表竞赛名称须与证书一致。"},
            {"name": "获奖等级一致性", "rule_type": "field_consistency", "field_key": "award_level", "config": {"compare_materials": ["申请表", "获奖证书"]}, "message": "申请表获奖等级须与证书一致。"},
            {"name": "获奖日期范围", "rule_type": "date_range", "field_key": "award_date", "config": {"start_parameter": "recognition_start_date", "end_parameter": "recognition_end_date"}, "message": "获奖日期必须在本次认定范围内。"},
        ],
        "parameters": [
            {"key": "recognition_start_date", "label": "认定开始日期", "data_type": "date", "required": True, "default_value": None, "description": "本次认定可接受的最早获奖日期。", "validation": {}, "applicant_visible": True},
            {"key": "recognition_end_date", "label": "认定结束日期", "data_type": "date", "required": True, "default_value": None, "description": "本次认定可接受的最晚获奖日期。", "validation": {}, "applicant_visible": True},
        ],
    },
    {
        "name": "实习证明审核",
        "description": "用于审核实习单位、周期、证明材料和申请人身份一致性。",
        "scene_key": "internship_certificate_review",
        "category": "practice",
        "display_name": "实习证明审核（2026 年修订版）",
        "academic_year_label": "2026",
        "materials": [
            {"name": "实习证明", "description": "由实习单位出具并盖章的证明。", "required": True, "accepted_types": ["pdf", "jpg", "png"], "missing_message": "请上传实习证明。"},
            {"name": "申请表", "description": "填写实习单位、岗位和实习周期。", "required": True, "accepted_types": ["pdf", "doc", "docx"], "missing_message": "请上传申请表。"},
        ],
        "fields": [
            {"field_key": "student_name", "label": "姓名", "source_material": "申请表"},
            {"field_key": "student_id", "label": "学号", "source_material": "申请表"},
            {"field_key": "company_name", "label": "实习单位", "source_material": "实习证明"},
            {"field_key": "internship_start_date", "label": "实习开始日期", "data_type": "date", "source_material": "实习证明"},
            {"field_key": "internship_end_date", "label": "实习结束日期", "data_type": "date", "source_material": "实习证明"},
        ],
        "rules": [
            {"name": "必交材料", "rule_type": "material_required", "config": {"required_materials": ["实习证明", "申请表"]}, "message": "实习证明和申请表必须齐全。"},
            {"name": "必填字段", "rule_type": "required_field", "config": {"required_fields": ["student_name", "student_id", "company_name", "internship_start_date", "internship_end_date"]}, "message": "实习信息必须填写完整。"},
            {"name": "实习周期范围", "rule_type": "date_range", "field_key": "internship_start_date", "config": {"start_parameter": "allowed_start_date", "end_parameter": "allowed_end_date", "paired_end_field": "internship_end_date"}, "message": "实习周期必须落在本次允许范围内。"},
            {"name": "单位名称一致性", "rule_type": "field_consistency", "field_key": "company_name", "config": {"compare_materials": ["申请表", "实习证明"]}, "message": "申请表和证明中的实习单位应一致。"},
        ],
        "parameters": [
            {"key": "allowed_start_date", "label": "允许开始日期", "data_type": "date", "required": True, "default_value": None, "description": "实习开始日期不得早于该日期。", "validation": {}, "applicant_visible": True},
            {"key": "allowed_end_date", "label": "允许结束日期", "data_type": "date", "required": True, "default_value": None, "description": "实习结束日期不得晚于该日期。", "validation": {}, "applicant_visible": True},
            {"key": "min_internship_days", "label": "最少实习天数", "data_type": "integer", "required": True, "default_value": None, "description": "本次认定要求的最少实习天数。", "validation": {"min": 1}, "applicant_visible": True},
        ],
    },
    {
        "name": "科研成果认定",
        "description": "用于审核论文、专利或项目成果及对应级别、日期和申请人信息。",
        "scene_key": "research_achievement_recognition",
        "category": "research",
        "display_name": "科研成果认定（2026 年修订版）",
        "academic_year_label": "2026",
        "materials": [
            {"name": "成果证明", "description": "论文录用、专利授权或项目结题等证明。", "required": True, "accepted_types": ["pdf", "jpg", "png"], "missing_message": "请上传成果证明。"},
            {"name": "申请表", "description": "填写成果名称、类型、级别和申请人信息。", "required": True, "accepted_types": ["pdf", "doc", "docx"], "missing_message": "请上传申请表。"},
        ],
        "fields": [
            {"field_key": "student_name", "label": "姓名", "source_material": "申请表"},
            {"field_key": "achievement_title", "label": "成果名称", "source_material": "成果证明"},
            {"field_key": "achievement_type", "label": "成果类型", "data_type": "enum", "source_material": "申请表"},
            {"field_key": "achievement_date", "label": "成果日期", "data_type": "date", "source_material": "成果证明"},
            {"field_key": "achievement_level", "label": "成果级别", "data_type": "enum", "source_material": "成果证明"},
        ],
        "rules": [
            {"name": "必交材料", "rule_type": "material_required", "config": {"required_materials": ["成果证明", "申请表"]}, "message": "成果证明和申请表必须齐全。"},
            {"name": "必填字段", "rule_type": "required_field", "config": {"required_fields": ["student_name", "achievement_title", "achievement_type", "achievement_date", "achievement_level"]}, "message": "成果信息必须填写完整。"},
            {"name": "成果日期范围", "rule_type": "date_range", "field_key": "achievement_date", "config": {"start_parameter": "recognition_start_date", "end_parameter": "recognition_end_date"}, "message": "成果日期必须在本次认定范围内。"},
        ],
        "parameters": [
            {"key": "recognition_start_date", "label": "认定开始日期", "data_type": "date", "required": True, "default_value": None, "description": "本次认定可接受的最早成果日期。", "validation": {}, "applicant_visible": True},
            {"key": "recognition_end_date", "label": "认定结束日期", "data_type": "date", "required": True, "default_value": None, "description": "本次认定可接受的最晚成果日期。", "validation": {}, "applicant_visible": True},
        ],
    },
]


AMBIGUOUS_WORDS = ["本学年", "规定时间内", "相应分值", "合理范围", "相关证明", "符合学校要求"]
TIME_SENSITIVE_TYPES = {"date_range"}


def seed_builtin_scene_templates(db: Session) -> None:
    builtin_version_ids: list[int] = []
    for spec in BUILTIN_SCENES:
        scene = db.query(SceneTemplate).filter(SceneTemplate.scene_key == spec["scene_key"]).first()
        if not scene:
            scene = SceneTemplate(
                name=spec["name"],
                description=spec["description"],
                scene_key=spec["scene_key"],
                scope="system_builtin",
                status="active",
                category=spec["category"],
            )
            db.add(scene)
            db.flush()
        scene.name = spec["name"]
        scene.description = spec["description"]
        scene.category = spec["category"]
        snapshot = {
            "materials": deepcopy(spec["materials"]),
            "fields": deepcopy(spec["fields"]),
            "rules": deepcopy(spec["rules"]),
            "templates": [],
        }
        version = db.query(SceneTemplateVersion).filter(SceneTemplateVersion.scene_template_id == scene.id).first()
        if not version:
            version = SceneTemplateVersion(
                    scene_template_id=scene.id,
                    display_name=spec["display_name"],
                    academic_year_label=spec["academic_year_label"],
                    internal_revision_no=1,
                    is_active=True,
                )
            db.add(version)
            db.flush()
        version.display_name = spec["display_name"]
        version.academic_year_label = spec["academic_year_label"]
        version.specification_snapshot = snapshot
        version.parameter_schema = deepcopy(spec["parameters"])
        version.is_active = True
        builtin_version_ids.append(version.id)
    _remove_score_requirements_from_draft_scene_tasks(db, builtin_version_ids)


def _remove_score_requirements_from_draft_scene_tasks(db: Session, scene_version_ids: list[int]) -> None:
    if not scene_version_ids:
        return
    tasks = (
        db.query(ApprovalTask)
        .filter(
            ApprovalTask.status == "draft",
            ApprovalTask.scene_template_version_id.in_(scene_version_ids),
        )
        .all()
    )
    for task in tasks:
        values = dict(task.parameter_values or {})
        for key in ["award_score_mapping", "achievement_score_mapping"]:
            values.pop(key, None)
        task.parameter_values = values
        db.query(TaskField).filter(TaskField.task_id == task.id, TaskField.field_key == "claimed_score").delete(synchronize_session=False)
        db.query(TaskRule).filter(TaskRule.task_id == task.id, TaskRule.rule_type == "enum_score_mapping").delete(synchronize_session=False)
        for rule in task.rules:
            config = dict(rule.config or {})
            required_fields = config.get("required_fields")
            if isinstance(required_fields, list) and "claimed_score" in required_fields:
                config["required_fields"] = [item for item in required_fields if item != "claimed_score"]
                rule.config = config


def system_default_rule_rows(task_id: int, source: str = "system_default") -> list[TaskRule]:
    return [
        TaskRule(
            task_id=task_id,
            source=source,
            applicant_visible=True,
            applicant_message=item["message"],
            confirmed=True,
            **item,
        )
        for item in SYSTEM_DEFAULT_RULES
    ]


def task_snapshot(task: ApprovalTask) -> dict[str, Any]:
    return {
        "task": {
            "id": task.id,
            "title": task.title,
            "description": task.description,
            "category": task.category,
            "start_at": task.start_at,
            "end_at": task.end_at,
            "output_format": task.output_format,
        },
        "creation_source": task.creation_source,
        "scene_template_version_id": task.scene_template_version_id,
        "copied_from_task_id": task.copied_from_task_id,
        "parameter_values": deepcopy(task.parameter_values or {}),
        "material_requirements": [_material_snapshot(item) for item in task.materials],
        "field_definitions": [_field_snapshot(item) for item in task.fields],
        "template_requirements": [_template_snapshot(item) for item in task.templates],
        "rules": [_rule_snapshot(item) for item in task.rules if item.enabled and item.confirmed and item.decision != "ignored"],
        "review_policy": deepcopy(task.review_policy or {}),
        "parameter_schema": _parameter_schema_for_task(task),
        "applicant_visible_requirements": applicant_visible_requirements(task),
        "published_at": datetime.utcnow().isoformat(),
    }


def create_task_from_scene(db: Session, version: SceneTemplateVersion, title: str | None, description: str | None, owner_id: int | None) -> ApprovalTask:
    spec = deepcopy(version.specification_snapshot or {})
    task = ApprovalTask(
        owner_id=owner_id,
        title=title or version.display_name,
        description=description if description is not None else (version.scene_template.description if version.scene_template else ""),
        category=(version.scene_template.category if version.scene_template else "general"),
        status="draft",
        creation_source="scene",
        scene_template_version_id=version.id,
        parameter_values={},
    )
    db.add(task)
    db.flush()
    _copy_config_to_task(db, task, spec, "scene_default")
    return task


def create_custom_task(db: Session, payload: Any, owner_id: int | None) -> ApprovalTask:
    task = ApprovalTask(
        owner_id=owner_id,
        title=payload.title,
        description=payload.description,
        category=payload.category,
        status="draft",
        start_at=payload.start_at,
        end_at=payload.end_at,
        output_format=payload.output_format,
        ai_features=payload.ai_features,
        review_policy=payload.review_policy.model_dump(),
        creation_source="custom",
        parameter_values=payload.parameter_values,
    )
    db.add(task)
    db.flush()
    for field in payload.fields:
        db.add(TaskField(task_id=task.id, **field.model_dump(exclude={"id"})))
    for material in payload.materials:
        db.add(MaterialRequirement(task_id=task.id, **material.model_dump()))
    for template in payload.templates:
        db.add(TemplateLibraryItem(task_id=task.id, **template.model_dump()))
    existing_types = {rule.rule_type for rule in payload.rules}
    for rule in payload.rules:
        data = rule.model_dump(exclude={"id"})
        if data.get("applicant_visible", True) and not (data.get("applicant_message") or data.get("message")):
            data["applicant_message"] = data.get("name", "")
        db.add(TaskRule(task_id=task.id, **data))
    for rule in system_default_rule_rows(task.id, "system_default"):
        if rule.rule_type not in existing_types:
            db.add(rule)
    return task


def copy_task_from_history(db: Session, source: ApprovalTask, title: str | None, description: str | None, owner_id: int | None) -> ApprovalTask:
    snapshot = _latest_snapshot(db, source)
    task_info = snapshot.get("task", {})
    task = ApprovalTask(
        owner_id=owner_id,
        title=title or f"{source.title}（复制）",
        description=description if description is not None else task_info.get("description", source.description),
        category=task_info.get("category", source.category),
        status="draft",
        start_at=task_info.get("start_at"),
        end_at=task_info.get("end_at"),
        output_format=task_info.get("output_format", source.output_format),
        ai_features=deepcopy(source.ai_features or {}),
        review_policy=deepcopy(snapshot.get("review_policy") or source.review_policy or {}),
        creation_source="history",
        scene_template_version_id=snapshot.get("scene_template_version_id"),
        copied_from_task_id=source.id,
        parameter_values=_mark_parameters_unconfirmed(snapshot.get("parameter_values") or {}),
    )
    db.add(task)
    db.flush()
    for item in snapshot.get("field_definitions", []):
        db.add(TaskField(task_id=task.id, **{key: item.get(key) for key in ["field_key", "label", "description", "data_type", "required", "source_material", "allow_ai_suggestion"]}))
    for item in snapshot.get("material_requirements", []):
        db.add(MaterialRequirement(task_id=task.id, **{key: item.get(key) for key in ["name", "description", "required", "accepted_types", "min_count", "max_count", "requires_template", "missing_message"] if key in item}))
    for item in snapshot.get("template_requirements", []):
        db.add(TemplateLibraryItem(task_id=task.id, **{key: item.get(key) for key in ["name", "template_type", "file_type", "source", "version", "description", "fields", "related_rules", "status", "download_url"]}))
    for item in snapshot.get("rules", []):
        data = {key: item.get(key) for key in ["name", "rule_type", "field_key", "config", "severity", "message", "enabled", "source", "applicant_visible", "applicant_message", "confirmed"]}
        if data["rule_type"] in TIME_SENSITIVE_TYPES:
            data["confirmed"] = False
            data["config"] = {**(data.get("config") or {}), "requires_reconfirmation": True}
        db.add(TaskRule(task_id=task.id, **data))
    return task


def publish_task(db: Session, task: ApprovalTask) -> tuple[TaskVersion, dict[str, Any]]:
    check = check_task_publish_ready(task)
    version_no = db.query(TaskVersion).filter(TaskVersion.task_id == task.id).count() + 1
    snapshot = task_snapshot(task)
    snapshot["version_no"] = version_no
    version = TaskVersion(task_id=task.id, version_no=version_no, snapshot=snapshot)
    db.add(version)
    db.flush()
    task.status = "published"
    task.current_task_version_id = version.id
    return version, check


def check_task_publish_ready(task: ApprovalTask) -> dict[str, Any]:
    important_suggestions: list[str] = []
    warnings: list[str] = []
    suggestions: list[str] = []
    missing_parameters: list[str] = []
    fields = {item.field_key for item in task.fields}
    materials = {item.name for item in task.materials}

    if not task.title.strip():
        important_suggestions.append("建议补充任务名称和基本信息，便于申请人识别。")
    if not task.materials:
        important_suggestions.append("建议配置材料要求，便于申请人按任务提交附件。")
    required_material_rules = [rule for rule in task.rules if rule.enabled and rule.confirmed and rule.rule_type == "material_required"]
    required_field_rules = [rule for rule in task.rules if rule.enabled and rule.confirmed and rule.rule_type == "required_field"]
    if any(item.required for item in task.materials) and not required_material_rules:
        suggestions.append("建议为必交材料配置材料完整性检查。")
    if any(item.required for item in task.fields) and not required_field_rules:
        suggestions.append("建议为必填字段配置完整性检查。")

    schema = _parameter_schema_for_task(task)
    values = task.parameter_values or {}
    for param in schema:
        key = param.get("key")
        if param.get("required") and (key not in values or values.get(key) in [None, ""]):
            missing_parameters.append(str(key))
            important_suggestions.append(f"建议填写场景参数：{param.get('label') or key}。")
            continue
        if key in values and values.get(key) not in [None, ""]:
            error = _validate_parameter_value(param, values.get(key))
            if error:
                warnings.append(error)

    for rule in task.rules:
        config = rule.config or {}
        if not rule.enabled:
            continue
        if rule.decision == "ignored":
            continue
        if rule.source == "suggested" and not rule.confirmed:
            warnings.append("仍存在未确认的 suggested 规则。")
            continue
        if rule.field_key and rule.field_key not in fields:
            warnings.append(f"规则引用不存在的字段：{rule.name} -> {rule.field_key}。")
        for field_key in config.get("required_fields", []):
            if field_key not in fields:
                warnings.append(f"规则引用不存在的字段：{rule.name} -> {field_key}。")
        for material_name in config.get("required_materials", []):
            if material_name not in materials:
                warnings.append(f"规则引用不存在的材料：{rule.name} -> {material_name}。")
        if rule.rule_type in {"date_range", "enum_score_mapping"} and not config:
            warnings.append(f"规则缺少必要 config：{rule.name}。")
        if any(word in f"{rule.name} {rule.message} {config}" for word in AMBIGUOUS_WORDS):
            suggestions.append(f"建议将模糊规则转换成精确参数：{rule.name}。")
        if config.get("requires_template") and not [item for item in task.templates if item.status == "published" or item.download_url]:
            warnings.append("配置要求使用模板但没有有效模板。")
        if rule.enabled and rule.confirmed and rule.severity == "high" and not (rule.applicant_visible and (rule.applicant_message or rule.message)):
            suggestions.append(f"建议补充申请人可见说明：{rule.name}。")
        if rule.config and rule.config.get("requires_reconfirmation"):
            warnings.append("历史复制任务的时效性参数尚未重新确认。")

    if _has_name_field(task) and not _has_rule_type(task, {"identity_consistency", "field_consistency", "consistency"}):
        warnings.append("姓名字段没有跨材料一致性规则。")
    if _has_student_id_field(task) and not _has_rule_type(task, {"regex", "student_id_format"}):
        warnings.append("学号字段没有格式规则。")
    for field in task.fields:
        if field.required and not field.source_material:
            suggestions.append(f"关键申请字段没有证明材料来源：{field.label}。")
    for material in task.materials:
        if material.name not in {field.source_material for field in task.fields} and not any(material.name in str(rule.config or {}) for rule in task.rules):
            warnings.append(f"材料存在但没有任何字段或规则引用：{material.name}。")

    return {
        "can_publish": True,
        "blocking_errors": [],
        "warnings": list(dict.fromkeys(warnings)),
        "suggestions": list(dict.fromkeys([*important_suggestions, *suggestions])),
        "missing_parameters": list(dict.fromkeys(missing_parameters)),
        "confirmed_rules_count": len([rule for rule in task.rules if rule.enabled and rule.confirmed and rule.decision != "ignored"]),
        "applicant_visible_requirements": applicant_visible_requirements(task),
    }


def applicant_requirements_from_snapshot(snapshot: dict[str, Any], task_version_id: int, task_id: int) -> dict[str, Any]:
    task_info = snapshot.get("task", {})
    materials = snapshot.get("material_requirements", [])
    schema = snapshot.get("parameter_schema") or []
    values = snapshot.get("parameter_values") or {}
    return {
        "task_id": task_id,
        "task_version_id": task_version_id,
        "title": task_info.get("title", ""),
        "description": task_info.get("description", ""),
        "required_materials": [_public_material(item) for item in materials if item.get("required")],
        "optional_materials": [_public_material(item) for item in materials if not item.get("required")],
        "fields": [_public_field(item) for item in snapshot.get("field_definitions", [])],
        "templates": [_public_template(item) for item in snapshot.get("template_requirements", [])],
        "public_parameters": [
            {"key": item.get("key"), "label": item.get("label"), "description": item.get("description"), "value": values.get(item.get("key"))}
            for item in schema
            if item.get("applicant_visible")
        ],
        "public_rules": [
            rule.get("applicant_message") or rule.get("message")
            for rule in snapshot.get("rules", [])
            if rule.get("applicant_visible") and (rule.get("applicant_message") or rule.get("message"))
        ],
    }


def _copy_config_to_task(db: Session, task: ApprovalTask, spec: dict[str, Any], source: str) -> None:
    for field in spec.get("fields", []):
        data = {"description": "", "data_type": "text", "required": True, "source_material": "", "allow_ai_suggestion": True, **field}
        db.add(TaskField(task_id=task.id, **data))
    for material in spec.get("materials", []):
        data = {"description": "", "required": True, "accepted_types": [], "missing_message": "", **material}
        db.add(MaterialRequirement(task_id=task.id, **data))
    for template in spec.get("templates", []):
        data = {"template_type": "application_form", "file_type": "docx", "source": "scene_default", "version": "v1", "description": "", "fields": [], "related_rules": [], "status": "draft", "download_url": "", **template}
        db.add(TemplateLibraryItem(task_id=task.id, **data))
    for rule in spec.get("rules", []):
        data = {"field_key": None, "severity": "high", "message": "", "enabled": True, "source": source, "applicant_visible": True, "applicant_message": rule.get("message", ""), "confirmed": True, **rule}
        db.add(TaskRule(task_id=task.id, **data))


def _latest_snapshot(db: Session, source: ApprovalTask) -> dict[str, Any]:
    version = None
    if source.current_task_version_id:
        version = db.query(TaskVersion).filter(TaskVersion.id == source.current_task_version_id).first()
    if not version:
        version = db.query(TaskVersion).filter(TaskVersion.task_id == source.id).order_by(TaskVersion.version_no.desc()).first()
    return deepcopy(version.snapshot) if version else task_snapshot(source)


def _mark_parameters_unconfirmed(values: dict[str, Any]) -> dict[str, Any]:
    return {"values": deepcopy(values), "requires_reconfirmation": True}


def _parameter_schema_for_task(task: ApprovalTask) -> list[dict[str, Any]]:
    if task.scene_template_version_id:
        db = object_session(task)
        if db:
            version = db.query(SceneTemplateVersion).filter(SceneTemplateVersion.id == task.scene_template_version_id).first()
            return deepcopy(version.parameter_schema or []) if version else []
    return []


def _validate_parameter_value(param: dict[str, Any], value: Any) -> str:
    key = param.get("key")
    data_type = param.get("data_type")
    if data_type == "date":
        if not isinstance(value, str) or not re.match(r"^\d{4}-\d{2}-\d{2}$", value):
            return f"参数类型错误：{key} 应为日期。"
    elif data_type == "integer":
        if not isinstance(value, int) or isinstance(value, bool):
            return f"参数类型错误：{key} 应为整数。"
        min_value = (param.get("validation") or {}).get("min")
        if min_value is not None and value < min_value:
            return f"参数范围错误：{key} 小于最小值。"
    elif data_type == "decimal":
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return f"参数类型错误：{key} 应为数字。"
    elif data_type == "boolean":
        if not isinstance(value, bool):
            return f"参数类型错误：{key} 应为布尔值。"
    elif data_type in {"enum_mapping", "enum_score_mapping"}:
        if not isinstance(value, dict) or not value:
            return f"参数类型错误：{key} 应为枚举映射。"
        value_type = (param.get("validation") or {}).get("value_type")
        if value_type in {"decimal", "integer"} and any(not isinstance(item, (int, float)) or isinstance(item, bool) for item in value.values()):
            return f"参数类型错误：{key} 映射值应为数字。"
    elif data_type == "date_range":
        if not isinstance(value, dict) or not value.get("start") or not value.get("end"):
            return f"参数类型错误：{key} 应为日期范围。"
    elif data_type == "enum":
        if not isinstance(value, str):
            return f"参数类型错误：{key} 应为枚举值。"
    elif data_type == "string":
        if not isinstance(value, str):
            return f"参数类型错误：{key} 应为字符串。"
    return ""


def applicant_visible_requirements(task: ApprovalTask) -> list[dict[str, Any]]:
    return [
        {"type": "rule", "name": rule.name, "message": rule.applicant_message or rule.message}
        for rule in task.rules
        if rule.enabled and rule.confirmed and rule.applicant_visible and (rule.applicant_message or rule.message)
    ]


def _material_snapshot(item: MaterialRequirement) -> dict[str, Any]:
    return {"id": item.id, "name": item.name, "description": item.description, "required": item.required, "accepted_types": item.accepted_types or [], "min_count": item.min_count, "max_count": item.max_count, "requires_template": item.requires_template, "missing_message": item.missing_message}


def _field_snapshot(item: TaskField) -> dict[str, Any]:
    return {"field_key": item.field_key, "label": item.label, "description": item.description, "data_type": item.data_type, "required": item.required, "source_material": item.source_material, "allow_ai_suggestion": item.allow_ai_suggestion}


def _template_snapshot(item: TemplateLibraryItem) -> dict[str, Any]:
    return {"name": item.name, "template_type": item.template_type, "file_type": item.file_type, "source": item.source, "version": item.version, "description": item.description, "fields": item.fields or [], "related_rules": item.related_rules or [], "status": item.status, "download_url": item.download_url}


def _rule_snapshot(item: TaskRule) -> dict[str, Any]:
    return {"id": item.id, "name": item.name, "rule_type": item.rule_type, "field_key": item.field_key, "config": item.config or {}, "severity": item.severity, "message": item.message, "enabled": item.enabled, "source": item.source, "applicant_visible": item.applicant_visible, "applicant_message": item.applicant_message, "confirmed": item.confirmed, "decision": item.decision or "active"}


def _public_material(item: dict[str, Any]) -> dict[str, Any]:
    return {"name": item.get("name"), "description": item.get("description"), "accepted_types": item.get("accepted_types", []), "min_count": item.get("min_count", 1), "max_count": item.get("max_count", 1), "requires_template": item.get("requires_template", False), "missing_message": item.get("missing_message", "")}


def _public_field(item: dict[str, Any]) -> dict[str, Any]:
    return {"field_key": item.get("field_key"), "label": item.get("label"), "description": item.get("description"), "data_type": item.get("data_type"), "required": item.get("required"), "source_material": item.get("source_material")}


def _public_template(item: dict[str, Any]) -> dict[str, Any]:
    return {"name": item.get("name"), "file_type": item.get("file_type"), "version": item.get("version"), "description": item.get("description"), "download_url": item.get("download_url")}


def _has_name_field(task: ApprovalTask) -> bool:
    return any(field.field_key in {"student_name", "name"} or field.label == "姓名" for field in task.fields)


def _has_student_id_field(task: ApprovalTask) -> bool:
    return any(field.field_key in {"student_id", "student_no"} or field.label == "学号" for field in task.fields)


def _has_rule_type(task: ApprovalTask, rule_types: set[str]) -> bool:
    return any(rule.enabled and rule.confirmed and rule.rule_type in rule_types for rule in task.rules)
