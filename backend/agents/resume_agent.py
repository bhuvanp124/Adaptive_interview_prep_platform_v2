import json
import logging
from typing import Any, Dict, Optional

from langchain_core.prompts import PromptTemplate

from agents.llm import get_groq_llm, invoke_structured_with_retry
from schemas.models import ResumeAnalysis

logger = logging.getLogger("interviewai.agents.resume")

RESUME_ANALYSIS_PROMPT = PromptTemplate(
    template="""You are a Senior Technical Recruiter and Resume Analysis Agent.
Analyze the candidate's resume information for the target role: {target_role}.

Resume Input:
{resume_input}

Extract all verified skills, education, experience, projects, and certifications.
Also infer:
1. experience_level ("junior", "mid", "senior", or "unknown") based strictly on the resume.
2. strengths: concrete technical strengths evidenced by projects/experience.
3. knowledge_gaps: specific areas expected for "{target_role}" that are missing, shallow, or unverified in the resume.
4. summary: a concise 2-3 sentence technical summary.

Never invent experience, employers, dates, or skills not present in the resume.
{format_instructions}""",
    input_variables=["target_role", "resume_input"],
    partial_variables={"format_instructions": ""},
)


def run_resume_analysis(
    resume_raw_text: Optional[str] = None,
    resume_data: Optional[Dict[str, Any]] = None,
    target_role: str = "Software Engineer",
    llm: Optional[Any] = None,
) -> ResumeAnalysis:
    """Analyze raw resume text or structured resume JSON into ResumeAnalysis."""
    if resume_raw_text and resume_raw_text.strip():
        resume_input = resume_raw_text.strip()
    elif resume_data:
        resume_input = json.dumps(resume_data, indent=2)
    else:
        resume_input = "No resume provided. Candidate is interviewing for general readiness."

    resolved_llm = llm or get_groq_llm(temperature=0.0)
    logger.info("Running ResumeAnalysisAgent | target_role=%s has_raw=%s has_data=%s", target_role, bool(resume_raw_text), bool(resume_data))
    return invoke_structured_with_retry(
        llm=resolved_llm,
        prompt=RESUME_ANALYSIS_PROMPT,
        variables={"target_role": target_role, "resume_input": resume_input},
        schema_cls=ResumeAnalysis,
        max_retries=2,
    )
