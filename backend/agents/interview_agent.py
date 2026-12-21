import json
import logging
from typing import Any, Dict, List, Optional

from langchain_core.prompts import PromptTemplate

from agents.llm import get_groq_llm, invoke_structured_with_retry
from schemas.models import QuestionOutput

logger = logging.getLogger("interviewai.agents.interview")

GENERATE_QUESTION_PROMPT = PromptTemplate(
    template="""You are an expert Technical Interview Agent conducting a {interview_type} interview for {target_role}.

Candidate Summary:
{resume_summary}

Current Topic: {topic}
Language/Domain: {language_or_domain}
Target Difficulty (1-10): {difficulty}
Is Follow-up Question: {is_followup}
Routing Rationale: {routing_reason}

Latest Evaluation & Gaps (if any):
{evaluation_context}

Retrieved Questions from QuestionBankTool (use/adapt these if relevant to the topic and difficulty, and list their IDs in `used_tool_question_ids`):
{retrieved_questions_json}

Previously Asked Questions (DO NOT repeat):
{previous_questions}

Generate the next interview question:
- If `Is Follow-up Question` is True, directly probe the candidate's missing concepts, incorrect explanations, or knowledge gaps on `{topic}`.
- If `Is Follow-up Question` is False and difficulty increased, explore a deeper/more advanced aspect of `{topic}` or transition cleanly.
- Set `expected_difficulty` to {difficulty} (or within +/-1 if adapted from a tool question).
- Provide a concise `rationale` explaining how this question targets the candidate's state.

{format_instructions}""",
    input_variables=[
        "interview_type",
        "target_role",
        "resume_summary",
        "topic",
        "language_or_domain",
        "difficulty",
        "is_followup",
        "routing_reason",
        "evaluation_context",
        "retrieved_questions_json",
        "previous_questions",
    ],
    partial_variables={"format_instructions": ""},
)


def generate_interview_question(
    target_role: str,
    interview_type: str,
    resume_summary: str,
    topic: str,
    language_or_domain: str,
    difficulty: int,
    is_followup: bool = False,
    routing_reason: str = "",
    evaluation_context: Optional[Dict[str, Any]] = None,
    retrieved_questions: Optional[List[Dict[str, Any]]] = None,
    previous_questions: Optional[List[str]] = None,
    llm: Optional[Any] = None,
) -> QuestionOutput:
    """Generate the next contextual question or targeted follow-up."""
    resolved_llm = llm or get_groq_llm(temperature=0.5)
    prev_q_text = "\n".join(f"- {q}" for q in (previous_questions or [])) or "None"
    eval_text = json.dumps(evaluation_context, indent=2) if evaluation_context else "None (opening question)"
    tool_q_text = json.dumps(retrieved_questions or [], indent=2)

    logger.info(
        "Running InterviewAgent | topic=%s diff=%d is_followup=%s tool_results=%d",
        topic,
        difficulty,
        is_followup,
        len(retrieved_questions or []),
    )

    return invoke_structured_with_retry(
        llm=resolved_llm,
        prompt=GENERATE_QUESTION_PROMPT,
        variables={
            "interview_type": interview_type,
            "target_role": target_role,
            "resume_summary": resume_summary,
            "topic": topic,
            "language_or_domain": language_or_domain,
            "difficulty": difficulty,
            "is_followup": str(is_followup),
            "routing_reason": routing_reason or "Initial topic question",
            "evaluation_context": eval_text,
            "retrieved_questions_json": tool_q_text,
            "previous_questions": prev_q_text,
        },
        schema_cls=QuestionOutput,
        max_retries=2,
    )
