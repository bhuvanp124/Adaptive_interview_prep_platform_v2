import json
import logging
from typing import Any, Dict, List, Optional

from langchain_core.prompts import PromptTemplate

from agents.llm import get_groq_llm, invoke_structured_with_retry
from schemas.models import FinalPerformanceReport

logger = logging.getLogger("interviewai.agents.feedback")

FINAL_FEEDBACK_PROMPT = PromptTemplate(
    template="""You are a Final Feedback & Career Coaching Agent synthesizing a completed technical interview.

Target Role: {target_role}
Interview Type: {interview_type}
Identified Knowledge Gaps: {knowledge_gaps}

Computed Aggregate Metrics from Verified Turn Evaluations:
{computed_metrics_json}

Complete Interview History (questions, answers, evaluations, difficulty changes, agent decisions):
{history_json}

Produce a comprehensive `FinalPerformanceReport`:
- Use the computed aggregate metrics as your grounded baseline for `overall_score`, `technical_score`, `communication_score`, `confidence_score`, and `body_language_score` (0-10).
- Synthesize concrete `strengths`, `weaknesses`, and `improvement_suggestions` backed by specific turns.
- Populate `topic_breakdown` with per-topic performance summaries.
- Build a prioritized `learning_roadmap` targeting the candidate's actual `knowledge_gaps` and weak turns, with actionable study steps.
- Write a concise `executive_summary`.

{format_instructions}""",
    input_variables=[
        "target_role",
        "interview_type",
        "knowledge_gaps",
        "computed_metrics_json",
        "history_json",
    ],
    partial_variables={"format_instructions": ""},
)


def compute_grounded_metrics(history: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute exact averages from verified turn evaluations and CV analytics."""
    evals = [
        turn["evaluation"]
        for turn in history
        if turn.get("evaluation_status") == "success" and isinstance(turn.get("evaluation"), dict)
    ]
    cv_scores = [
        turn["cv_analytics"].get("attentionScore", 0)
        for turn in history
        if isinstance(turn.get("cv_analytics"), dict) and "attentionScore" in turn["cv_analytics"]
    ]

    if evals:
        overall = round(sum(e.get("overall_score", 0) for e in evals) / len(evals))
        technical = round(sum(e.get("technical_accuracy_score", 0) for e in evals) / len(evals))
        communication = round(sum(e.get("communication_quality_score", 0) for e in evals) / len(evals))
        confidence = round(sum(e.get("confidence_score", 0) for e in evals) / len(evals))
    else:
        overall = technical = communication = confidence = 0

    body_language = round((sum(cv_scores) / len(cv_scores)) / 10) if cv_scores else 0

    return {
        "evaluated_turns": len(evals),
        "total_turns": len(history),
        "overall_score": overall,
        "technical_score": technical,
        "communication_score": communication,
        "confidence_score": confidence,
        "body_language_score": min(10, max(0, body_language)),
    }


def run_final_feedback(
    target_role: str,
    interview_type: str,
    history: List[Dict[str, Any]],
    knowledge_gaps: List[str],
    llm: Optional[Any] = None,
) -> FinalPerformanceReport:
    """Synthesize the complete interview history into a FinalPerformanceReport."""
    metrics = compute_grounded_metrics(history)
    resolved_llm = llm or get_groq_llm(temperature=0.2)
    logger.info(
        "Running FinalFeedbackAgent | target_role=%s turns=%d evaluated=%d gaps=%d",
        target_role,
        len(history),
        metrics["evaluated_turns"],
        len(knowledge_gaps),
    )

    return invoke_structured_with_retry(
        llm=resolved_llm,
        prompt=FINAL_FEEDBACK_PROMPT,
        variables={
            "target_role": target_role,
            "interview_type": interview_type,
            "knowledge_gaps": json.dumps(knowledge_gaps),
            "computed_metrics_json": json.dumps(metrics, indent=2),
            "history_json": json.dumps(history, indent=2),
        },
        schema_cls=FinalPerformanceReport,
        max_retries=2,
    )
