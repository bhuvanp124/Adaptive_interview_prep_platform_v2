import json
import logging
from typing import Any, Dict, Optional

from langchain_core.prompts import PromptTemplate

from agents.llm import get_groq_llm, invoke_structured_with_retry
from schemas.models import InterviewPlan

logger = logging.getLogger("interviewai.agents.planner")

INTERVIEW_PLANNER_PROMPT = PromptTemplate(
    template="""You are an Interview Planning Agent designing a personalized interview strategy.

Target Role: {target_role}
Interview Type: {interview_type}
Candidate Resume Analysis:
{resume_analysis_json}

Create an ordered interview plan with 3 to 5 focused topics in `topics_queue`.
Guidelines:
- Prioritize topics that test both the candidate's claimed skills/projects and their identified knowledge gaps for {target_role}.
- Calibrate `initial_difficulty` (1-10) to their experience_level (junior: 3-5, mid: 5-7, senior: 7-9).
- Set `language_or_domain` to one of: "java", "python", "javascript", "react", "sql", "system_design", "ai_llm", "behavioral", or the closest relevant domain.
- Set `max_questions` between 5 and 8, and `max_followups_per_topic` to 2.
- Explain clearly in `strategy_summary` why these topics and starting difficulty were chosen.

{format_instructions}""",
    input_variables=["target_role", "interview_type", "resume_analysis_json"],
    partial_variables={"format_instructions": ""},
)


def run_interview_planning(
    resume_analysis: Dict[str, Any],
    target_role: str = "Software Engineer",
    interview_type: str = "Technical",
    llm: Optional[Any] = None,
) -> InterviewPlan:
    """Create a personalized interview plan from resume analysis and target role."""
    resolved_llm = llm or get_groq_llm(temperature=0.2)
    logger.info("Running InterviewPlannerAgent | target_role=%s interview_type=%s", target_role, interview_type)
    return invoke_structured_with_retry(
        llm=resolved_llm,
        prompt=INTERVIEW_PLANNER_PROMPT,
        variables={
            "target_role": target_role,
            "interview_type": interview_type,
            "resume_analysis_json": json.dumps(resume_analysis, indent=2),
        },
        schema_cls=InterviewPlan,
        max_retries=2,
    )
