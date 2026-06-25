"""LLM semantic audit service.

The rule engine remains authoritative. This service adds semantic findings when
an OpenAI-compatible DeepSeek endpoint is configured, and degrades silently when
LLM credentials are absent.
"""

from __future__ import annotations

import json
from typing import Any

from openai import APITimeoutError, OpenAI

from app.config import settings


def _client() -> OpenAI | None:
    api_key = settings.DEEPSEEK_API_KEY or settings.OPENAI_API_KEY
    if not api_key:
        return None
    base_url = settings.DEEPSEEK_BASE_URL or settings.OPENAI_BASE_URL or None
    return OpenAI(api_key=api_key, base_url=base_url)


def semantic_audit(
    task: dict[str, Any],
    form_payload: dict[str, Any],
    documents: list[dict[str, Any]],
    deterministic_findings: list[dict[str, Any]],
) -> dict[str, Any]:
    client = _client()
    if client is None:
        return {
            "enabled": False,
            "status": "UNKNOWN",
            "findings": [],
            "summary": "未配置 DeepSeek/OpenAI API Key，已跳过大模型语义审核。",
            "risk_level": "unknown",
            "error_code": "llm_not_configured",
            "confidence": 0,
        }

    prompt = {
        "task": task,
        "form_payload": form_payload,
        "documents": documents[:12],
        "deterministic_findings": deterministic_findings[:20],
        "output_schema": {
            "summary": "string",
            "risk_level": "low|medium|high",
            "findings": [
                {
                    "finding_type": "semantic_risk|cross_file_inconsistency|missing_evidence|pass_evidence",
                    "description": "string",
                    "file_name": "string",
                    "page": "number|null",
                    "field_key": "string",
                    "rule_basis": "string",
                    "evidence_text": "string",
                    "risk_level": "low|medium|high",
                    "suggestion": "string",
                }
            ],
        },
    }
    try:
        response = client.chat.completions.create(
            model=settings.DEEPSEEK_LLM_MODEL or settings.LLM_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "你是高校材料审批助手。只输出 JSON，不要输出 markdown。必须基于证据，不确定时给出人工复核建议。",
                },
                {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)},
            ],
            temperature=0.1,
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content or "{}"
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            return {
                "enabled": False,
                "status": "ERROR",
                "findings": [],
                "summary": f"大模型返回非法 JSON：{exc}",
                "risk_level": "unknown",
                "error_code": "llm_invalid_json",
                "confidence": 0,
            }
        if not isinstance(parsed, dict) or "summary" not in parsed or "risk_level" not in parsed or "findings" not in parsed:
            return {
                "enabled": False,
                "status": "ERROR",
                "findings": [],
                "summary": "大模型返回缺少必要字段，无法形成可靠语义审核结论。",
                "risk_level": "unknown",
                "error_code": "llm_invalid_schema",
                "confidence": 0,
            }
        findings = parsed.get("findings", [])
        if not isinstance(findings, list):
            return {
                "enabled": False,
                "status": "ERROR",
                "findings": [],
                "summary": "大模型 findings 字段格式非法。",
                "risk_level": "unknown",
                "error_code": "llm_invalid_findings",
                "confidence": 0,
            }
        confidence = int(parsed.get("confidence", 85) or 0)
        if confidence < 60:
            return {
                "enabled": True,
                "status": "UNKNOWN",
                "summary": str(parsed.get("summary", "大模型置信度不足。")),
                "risk_level": "unknown",
                "findings": [item for item in findings if isinstance(item, dict)],
                "error_code": "llm_low_confidence",
                "confidence": confidence,
            }
        return {
            "enabled": True,
            "status": "PASS",
            "summary": str(parsed.get("summary", "")),
            "risk_level": str(parsed.get("risk_level", "low")),
            "findings": [item for item in findings if isinstance(item, dict)],
            "error_code": "",
            "confidence": confidence,
        }
    except APITimeoutError as exc:
        return {
            "enabled": False,
            "status": "ERROR",
            "findings": [],
            "summary": f"大模型请求超时：{exc}",
            "risk_level": "unknown",
            "error_code": "llm_timeout",
            "confidence": 0,
        }
    except Exception as exc:
        return {
            "enabled": False,
            "status": "ERROR",
            "findings": [],
            "summary": f"大模型语义审核失败：{exc}",
            "risk_level": "unknown",
            "error_code": "llm_error",
            "confidence": 0,
        }
