import json
import logging
from typing import Any, Dict, Optional

from langchain_core.prompts import PromptTemplate

from agents.llm import get_groq_llm, invoke_structured_with_retry
from schemas.models import EvaluationOutcome, TurnEvaluation

logger = logging.getLogger("interviewai.agents.evaluation")

EVALUATE_ANSWER_PROMPT = PromptTemplate(
    template="""You are a rigorous Technical Evaluation Agent assessing a candidate's interview answer.

Target Role: {target_role}
Interview Type: {interview_type}
Current Topic: {topic}
Question Difficulty (1-10): {difficulty}
Question Asked: {question}
Candidate's Answer Transcript: {answer}
Speech Analytics: {speech_analytics}
Computer Vision Analytics: {cv_analytics}

Evaluate the answer honestly and strictly:
- Score 1-10 on: overall_score, grammar_score, clarity_score, relevance_score, star_format_score, technical_accuracy_score, communication_quality_score, confidence_score.
- Identify `missing_concepts`: key technical concepts expected for this question that were omitted.
- Identify `incorrect_explanations`: any factually wrong or confused claims.
- Identify `identified_knowledge_gaps`: concise topic/concept gaps revealed (e.g., "Java HashMap collision handling").
- Set `followup_needed = true` if overall_score <= 5 OR significant missing_concepts/incorrect_explanations exist that merit a targeted follow-up probe.
- Explain `followup_reason` clearly.

{format_instructions}""",
    input_variables=[
        "target_role",
        "interview_type",
        "topic",
        "difficulty",
        "question",
        "answer",
        "speech_analytics",
        "cv_analytics",
    ],
    partial_variables={"format_instructions": ""},
)


def run_answer_evaluation(
    target_role: str,
    interview_type: str,
    topic: str,
    difficulty: int,
    question: str,
    answer: str,
    speech_analytics: Optional[Dict[str, Any]] = None,
    cv_analytics: Optional[Dict[str, Any]] = None,
    llm: Optional[Any] = None,
) -> EvaluationOutcome:
    """Evaluate a candidate's answer. Never fabricates scores if the LLM call fails."""
    try:
        resolved_llm = llm or get_groq_llm(temperature=0.1)
        evaluation = invoke_structured_with_retry(
            llm=resolved_llm,
            prompt=EVALUATE_ANSWER_PROMPT,
            variables={
                "target_role": target_role,
                "interview_type": interview_type,
                "topic": topic,
                "difficulty": difficulty,
                "question": question,
                "answer": answer,
                "speech_analytics": json.dumps(speech_analytics or {}),
                "cv_analytics": json.dumps(cv_analytics or {}),
            },
            schema_cls=TurnEvaluation,
            max_retries=2,
        )
        logger.info(
            "EvaluationAgent succeeded | topic=%s overall=%d tech=%d followup_needed=%s gaps=%s",
            topic,
            evaluation.overall_score,
            evaluation.technical_accuracy_score,
            evaluation.followup_needed,
            evaluation.identified_knowledge_gaps,
        )
        return EvaluationOutcome(status="success", evaluation=evaluation, error=None)
    except Exception as exc:
        logger.error("EvaluationAgent failed (no scores fabricated) | topic=%s error=%s", topic, str(exc))
        return EvaluationOutcome(
            status="failed",
            evaluation=None,
            error=f"Evaluation failed: {str(exc)}",
        )
