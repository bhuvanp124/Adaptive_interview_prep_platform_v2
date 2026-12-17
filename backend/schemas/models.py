from typing import Any, Dict, List, Literal, Optional, TypedDict
from pydantic import BaseModel, Field


class ResumeAnalysis(BaseModel):
    skills: List[str] = Field(default_factory=list, description="Technical and soft skills extracted from the resume.")
    education: List[str] = Field(default_factory=list, description="Educational degrees, institutions, and years.")
    experience: List[str] = Field(default_factory=list, description="Work experiences including roles and companies.")
    projects: List[str] = Field(default_factory=list, description="Notable projects mentioned in the resume.")
    certifications: List[str] = Field(default_factory=list, description="Certifications or licenses.")
    experience_level: Literal["junior", "mid", "senior", "unknown"] = Field(
        default="junior",
        description="Inferred seniority level based on resume experience.",
    )
    strengths: List[str] = Field(default_factory=list, description="Key candidate strengths inferred from resume.")
    knowledge_gaps: List[str] = Field(
        default_factory=list,
        description="Potential skill or depth gaps relative to the target role.",
    )
    summary: str = Field(default="", description="Concise candidate profile summary.")


class TopicPlanItem(BaseModel):
    topic: str = Field(description="Specific interview topic, e.g. 'Java Collections', 'React State Management'.")
    language_or_domain: str = Field(
        description="Programming language or domain tag, e.g. 'java', 'python', 'javascript', 'react', 'sql', 'system_design', 'behavioral'."
    )
    target_difficulty: int = Field(ge=1, le=10, description="Initial target difficulty for this topic (1-10).")
    rationale: str = Field(description="Why this topic was selected based on resume and target role.")


class InterviewPlan(BaseModel):
    target_role: str = Field(description="Target job role for the interview.")
    interview_type: str = Field(default="Technical", description="Interview mode (Technical, Behavioral, Mixed).")
    initial_difficulty: int = Field(ge=1, le=10, description="Starting difficulty calibrated to candidate experience.")
    max_questions: int = Field(default=6, ge=2, le=15, description="Maximum number of questions in the session.")
    max_followups_per_topic: int = Field(default=2, ge=1, le=3, description="Maximum follow-ups allowed per topic.")
    topics_queue: List[TopicPlanItem] = Field(description="Ordered list of topics to cover.")
    strategy_summary: str = Field(description="Brief explanation of the personalized interview strategy.")


class TurnEvaluation(BaseModel):
    overall_score: int = Field(ge=1, le=10, description="Overall score between 1 and 10.")
    grammar_score: int = Field(ge=1, le=10, description="Score between 1 and 10 for grammar.")
    clarity_score: int = Field(ge=1, le=10, description="Score between 1 and 10 for clarity.")
    relevance_score: int = Field(ge=1, le=10, description="Score between 1 and 10 for relevance.")
    star_format_score: int = Field(ge=1, le=10, description="Score between 1 and 10 for STAR format.")
    technical_accuracy_score: int = Field(ge=1, le=10, description="Score between 1 and 10 for technical accuracy.")
    communication_quality_score: int = Field(ge=1, le=10, description="Score between 1 and 10 for communication quality.")
    confidence_score: int = Field(ge=1, le=10, description="Score between 1 and 10 for perceived confidence.")
    feedback: str = Field(description="Detailed, constructive feedback for the candidate.")
    strengths: List[str] = Field(default_factory=list, description="Key strengths in the answer.")
    weaknesses: List[str] = Field(default_factory=list, description="Areas of improvement in the answer.")
    missing_concepts: List[str] = Field(
        default_factory=list,
        description="Expected technical concepts omitted by the candidate.",
    )
    incorrect_explanations: List[str] = Field(
        default_factory=list,
        description="Any factually incorrect or misleading statements in the answer.",
    )
    identified_knowledge_gaps: List[str] = Field(
        default_factory=list,
        description="Specific knowledge gaps revealed by this answer.",
    )
    followup_needed: bool = Field(
        default=False,
        description="Whether a targeted follow-up question is warranted on the current topic.",
    )
    followup_reason: str = Field(
        default="",
        description="Reason why follow-up is or is not needed.",
    )


class EvaluationOutcome(BaseModel):
    status: Literal["success", "failed"] = Field(description="Whether evaluation succeeded without fabrication.")
    evaluation: Optional[TurnEvaluation] = Field(default=None, description="Structured evaluation when status=='success'.")
    error: Optional[str] = Field(default=None, description="Explicit error message when status=='failed'.")


class QuestionOutput(BaseModel):
    question: str = Field(description="The exact interview question to ask next.")
    topic: str = Field(description="The topic this question assesses.")
    expected_difficulty: int = Field(ge=1, le=10, description="Difficulty level (1-10).")
    is_followup: bool = Field(default=False, description="True if this is a follow-up probing a weak area.")
    rationale: str = Field(default="", description="Why this question was chosen or adapted.")
    used_tool_question_ids: List[str] = Field(
        default_factory=list,
        description="Question bank IDs retrieved via QuestionBankTool that informed this question.",
    )


class LearningRoadmapItem(BaseModel):
    topic: str = Field(description="Topic or skill to study.")
    priority: Literal["high", "medium", "low"] = Field(description="Study priority.")
    reason: str = Field(description="Why this topic is prioritized based on interview performance.")
    recommended_actions: List[str] = Field(default_factory=list, description="Concrete next steps or exercises.")


class FinalPerformanceReport(BaseModel):
    overall_score: int = Field(ge=0, le=10, description="Holistic overall score (0-10).")
    technical_score: int = Field(ge=0, le=10, description="Holistic technical score (0-10).")
    communication_score: int = Field(ge=0, le=10, description="Holistic communication score (0-10).")
    confidence_score: int = Field(ge=0, le=10, description="Holistic confidence score (0-10).")
    body_language_score: int = Field(ge=0, le=10, description="Body language score from CV analytics (0-10).")
    strengths: List[str] = Field(default_factory=list, description="Key strengths across the full interview.")
    weaknesses: List[str] = Field(default_factory=list, description="Key weaknesses across the full interview.")
    improvement_suggestions: List[str] = Field(default_factory=list, description="Actionable improvement suggestions.")
    knowledge_gaps: List[str] = Field(default_factory=list, description="Consolidated knowledge gaps identified.")
    topic_breakdown: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Per-topic summary with question count, average score, and gaps.",
    )
    learning_roadmap: List[LearningRoadmapItem] = Field(
        default_factory=list,
        description="Personalized post-interview learning roadmap.",
    )
    executive_summary: str = Field(default="", description="Concise narrative summary of interview performance.")


class DecisionLogEntry(BaseModel):
    timestamp: str
    node: str
    decision: str
    reason: str
    metadata: Dict[str, Any] = Field(default_factory=dict)


class InterviewState(TypedDict, total=False):
    session_id: str
    user_id: str
    target_role: str
    interview_type: str
    resume_raw_text: str
    resume_data: Dict[str, Any]
    resume_analysis: Dict[str, Any]
    interview_plan: Dict[str, Any]
    topics_queue: List[Dict[str, Any]]
    current_topic_index: int
    current_topic: str
    current_language: str
    current_difficulty: int
    current_question: str
    is_followup: bool
    followups_on_current_topic: int
    max_followups_per_topic: int
    max_questions: int
    turn_count: int
    tool_calls_this_turn: int
    max_tool_calls_per_turn: int
    retrieved_questions: List[Dict[str, Any]]
    history: List[Dict[str, Any]]
    latest_answer: str
    latest_speech_analytics: Dict[str, Any]
    latest_cv_analytics: Dict[str, Any]
    latest_evaluation_outcome: Dict[str, Any]
    knowledge_gaps: List[str]
    next_action: str
    interview_completed: bool
    final_report: Dict[str, Any]
    decision_log: List[Dict[str, Any]]
    error: Optional[str]
