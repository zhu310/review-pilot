"""Evaluation metrics for the AI/manual review calibration loop."""

from __future__ import annotations

from collections import Counter
from typing import Any

from app.models import AdminReview, ReviewFinding, Submission


def build_evaluation_report(submissions: list[Submission], admin_reviews: list[AdminReview], findings: list[ReviewFinding]) -> dict[str, Any]:
    total = len(submissions)
    approved = len([item for item in submissions if item.status in {"approved", "auto_approved"}])
    need_revision = len([item for item in submissions if item.status == "need_revision"])
    auto_approved = len([item for item in submissions if item.status == "auto_approved"])
    manual_count = len(admin_reviews)
    consistent = len([item for item in admin_reviews if item.ai_human_consistent])
    false_approve = len(
        [
            item
            for item in admin_reviews
            if item.ai_status in {"ready_for_review", "auto_approved", "approved"}
            and item.final_decision in {"rejected", "need_revision"}
        ]
    )
    false_reject = len(
        [
            item
            for item in admin_reviews
            if item.ai_status == "need_revision" and item.final_decision in {"approved", "auto_approved"}
        ]
    )
    error_counter = Counter(item.finding_type for item in findings)
    avg_round = sum((item.current_round or 1) for item in submissions) / total if total else 0
    return {
        "sample_count": total,
        "approval_rate": approved / total if total else 0,
        "revision_rate": need_revision / total if total else 0,
        "average_revision_round": avg_round,
        "manual_review_rate": manual_count / total if total else 0,
        "ai_human_consistency_rate": consistent / manual_count if manual_count else 0,
        "auto_approval_count": auto_approved,
        "false_approve_rate": false_approve / manual_count if manual_count else 0,
        "false_reject_rate": false_reject / manual_count if manual_count else 0,
        "major_error_types": [{"type": key, "count": value} for key, value in error_counter.most_common(8)],
        "calibration_ready": manual_count >= 50 and (1 - consistent / manual_count if manual_count else 1) <= 0.03,
    }
