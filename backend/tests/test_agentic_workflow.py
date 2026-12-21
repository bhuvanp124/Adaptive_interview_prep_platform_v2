import json
import os
import sys
import tempfile
from typing import Any, List
from unittest.mock import MagicMock

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

# Ensure backend/ is on sys.path
BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from graph.workflow import InterviewWorkflowEngine
from services.session_store import SessionStore
from tools.question_bank import query_question_bank, search_question_bank


def _make_fake_llm(responses: List[dict]) -> GenericFakeChatModel:
    """Create a deterministic fake chat model returning JSON strings for PydanticOutputParser."""
    messages = iter([AIMessage(content=json.dumps(r)) for r in responses])
    return GenericFakeChatModel(messages=messages)


def _sample_resume_analysis_json():
    return {
        "skills": ["Java", "Spring Boot", "SQL"],
        "education": ["B.E. Computer Science"],
        "experience": ["Software Engineer Intern at FinTech Corp"],
        "projects": ["Order Processing API"],
        "certifications": [],
        "experience_level": "junior",
        "strengths": ["REST API design", "Java basics"],
        "knowledge_gaps": ["Java Collections internals", "SQL indexing"],
        "summary": "Junior Java backend developer with internship experience in REST APIs.",
    }


def _sample_plan_json():
    return {
        "target_role": "Backend Java Engineer",
        "interview_type": "Technical",
        "initial_difficulty": 5,
        "max_questions": 4,
        "max_followups_per_topic": 2,
        "topics_queue": [
            {
                "topic": "Java Collections",
                "language_or_domain": "java",
                "target_difficulty": 5,
                "rationale": "Test identified resume gap in Java Collections internals.",
            },
            {
                "topic": "SQL Indexing & Queries",
                "language_or_domain": "sql",
                "target_difficulty": 5,
                "rationale": "Verify database fundamentals for backend role.",
            },
        ],
        "strategy_summary": "Start with Java Collections to probe depth, then move to SQL Indexing.",
    }


def test_question_bank_tool_filters_by_language_topic_and_difficulty():
    results = search_question_bank.invoke({
        "language_or_domain": "java",
        "topic": "Java Collections",
        "min_difficulty": 4,
        "max_difficulty": 7,
    })
    assert len(results) >= 1
    assert all(r["language"] == "java" for r in results)
    assert all(4 <= r["difficulty"] <= 7 for r in results)
    assert any(r["id"] == "java_col_2" for r in results)


def test_setup_graph_runs_resume_planner_tool_and_question():
    responses = [
        _sample_resume_analysis_json(),
        _sample_plan_json(),
        {
            "question": "How does HashMap work internally in Java, and how are collisions handled?",
            "topic": "Java Collections",
            "expected_difficulty": 5,
            "is_followup": False,
            "rationale": "Adapted from QuestionBankTool java_col_2 for initial assessment.",
            "used_tool_question_ids": ["java_col_2"],
        },
    ]
    fake_llm = _make_fake_llm(responses)

    with tempfile.TemporaryDirectory() as tmpdir:
        engine = InterviewWorkflowEngine(
            session_store=SessionStore(storage_dir=tmpdir),
            llm_factory=lambda: fake_llm,
        )
        state = engine.start_session(
            user_id="user_123",
            target_role="Backend Java Engineer",
            interview_type="Technical",
            resume_raw_text="Java, Spring Boot, SQL intern",
        )

        assert state["resume_analysis"]["experience_level"] == "junior"
        assert state["current_topic"] == "Java Collections"
        assert state["current_difficulty"] == 5
        assert len(state["retrieved_questions"]) >= 1
        assert "HashMap" in state["current_question"]
        assert len(state["decision_log"]) == 4  # resume, planner, tool, question_generator


def test_conditional_routing_poor_answer_triggers_followup_and_tool():
    responses = [
        # Setup
        _sample_resume_analysis_json(),
        _sample_plan_json(),
        {
            "question": "How does HashMap work internally in Java?",
            "topic": "Java Collections",
            "expected_difficulty": 5,
            "is_followup": False,
            "rationale": "Opening question.",
            "used_tool_question_ids": ["java_col_2"],
        },
        # Turn 1: Poor evaluation
        {
            "overall_score": 4,
            "grammar_score": 7,
            "clarity_score": 6,
            "relevance_score": 5,
            "star_format_score": 5,
            "technical_accuracy_score": 3,
            "communication_quality_score": 6,
            "confidence_score": 5,
            "feedback": "Missed collision handling and Red-Black tree conversion.",
            "strengths": ["Mentioned key-value pairs"],
            "weaknesses": ["Did not explain hash collisions"],
            "missing_concepts": ["hashCode", "equals", "Red-Black tree"],
            "incorrect_explanations": [],
            "identified_knowledge_gaps": ["Java HashMap collision handling"],
            "followup_needed": True,
            "followup_reason": "Candidate omitted collision resolution.",
        },
        # Turn 1: Follow-up question
        {
            "question": "Can you explain what happens in a Java HashMap when two keys produce the same hashCode?",
            "topic": "Java Collections",
            "expected_difficulty": 5,
            "is_followup": True,
            "rationale": "Targeted follow-up on hash collisions.",
            "used_tool_question_ids": ["java_col_2"],
        },
    ]
    fake_llm = _make_fake_llm(responses)

    with tempfile.TemporaryDirectory() as tmpdir:
        engine = InterviewWorkflowEngine(
            session_store=SessionStore(storage_dir=tmpdir),
            llm_factory=lambda: fake_llm,
        )
        s0 = engine.start_session(user_id="u1", target_role="Backend Java Engineer", resume_raw_text="Java")
        s1 = engine.submit_turn(s0["session_id"], "u1", "HashMap stores keys and values in an array.")

        assert s1["next_action"] == "followup"
        assert s1["is_followup"] is True
        assert s1["followups_on_current_topic"] == 1
        assert s1["current_topic"] == "Java Collections"
        assert "Java HashMap collision handling" in s1["knowledge_gaps"]
        assert s1["history"][0]["agent_decision"] == "followup"


def test_conditional_routing_strong_answer_escalates_difficulty():
    responses = [
        _sample_resume_analysis_json(),
        _sample_plan_json(),
        {
            "question": "How does HashMap work internally?",
            "topic": "Java Collections",
            "expected_difficulty": 5,
            "is_followup": False,
            "rationale": "Initial question.",
            "used_tool_question_ids": ["java_col_2"],
        },
        # Turn 1: Strong evaluation (>= 8)
        {
            "overall_score": 9,
            "grammar_score": 9,
            "clarity_score": 9,
            "relevance_score": 9,
            "star_format_score": 8,
            "technical_accuracy_score": 9,
            "communication_quality_score": 9,
            "confidence_score": 9,
            "feedback": "Accurate explanation of buckets, equals/hashCode, and treeification.",
            "strengths": ["Deep understanding of Java 8 HashMap"],
            "weaknesses": [],
            "missing_concepts": [],
            "incorrect_explanations": [],
            "identified_knowledge_gaps": [],
            "followup_needed": False,
            "followup_reason": "Mastered core concept.",
        },
        # Turn 1: Escalated question
        {
            "question": "How does ConcurrentHashMap achieve thread safety without locking the entire map?",
            "topic": "Java Collections",
            "expected_difficulty": 6,
            "is_followup": False,
            "rationale": "Escalated difficulty after strong answer.",
            "used_tool_question_ids": ["java_col_3"],
        },
    ]
    fake_llm = _make_fake_llm(responses)

    with tempfile.TemporaryDirectory() as tmpdir:
        engine = InterviewWorkflowEngine(
            session_store=SessionStore(storage_dir=tmpdir),
            llm_factory=lambda: fake_llm,
        )
        s0 = engine.start_session(user_id="u1", target_role="Backend Java Engineer", resume_raw_text="Java")
        s1 = engine.submit_turn(s0["session_id"], "u1", "HashMap uses buckets, hashCode/equals, and Red-Black trees above threshold 8.")

        assert s1["next_action"] == "escalate"
        assert s1["current_difficulty"] == 6
        assert s1["history"][0]["difficulty_change"] == 1
        assert s1["history"][0]["agent_decision"] == "escalate"


def test_loop_prevention_stops_followups_after_max_followups_and_completes():
    plan = _sample_plan_json()
    plan["max_questions"] = 2
    plan["max_followups_per_topic"] = 1

    low_eval = {
        "overall_score": 4,
        "grammar_score": 6,
        "clarity_score": 6,
        "relevance_score": 5,
        "star_format_score": 5,
        "technical_accuracy_score": 4,
        "communication_quality_score": 6,
        "confidence_score": 5,
        "feedback": "Needs deeper explanation.",
        "strengths": ["Attempted answer"],
        "weaknesses": ["Missing details"],
        "missing_concepts": ["buckets"],
        "incorrect_explanations": [],
        "identified_knowledge_gaps": ["Java Collections"],
        "followup_needed": True,
        "followup_reason": "Shallow answer.",
    }
    final_report = {
        "overall_score": 4,
        "technical_score": 4,
        "communication_score": 6,
        "confidence_score": 5,
        "body_language_score": 8,
        "strengths": ["Clear communication"],
        "weaknesses": ["Java Collections internals"],
        "improvement_suggestions": ["Study HashMap and ConcurrentHashMap internals"],
        "knowledge_gaps": ["Java Collections"],
        "topic_breakdown": [{"topic": "Java Collections", "avg_score": 4}],
        "learning_roadmap": [
            {
                "topic": "Java Collections",
                "priority": "high",
                "reason": "Low score across 2 turns.",
                "recommended_actions": ["Review HashMap source code in OpenJDK"],
            }
        ],
        "executive_summary": "Candidate needs stronger foundation in Java Collections.",
    }

    responses = [
        _sample_resume_analysis_json(),
        plan,
        {"question": "Q1", "topic": "Java Collections", "expected_difficulty": 5, "is_followup": False, "rationale": "Q1", "used_tool_question_ids": []},
        low_eval,
        {"question": "Q2 Followup", "topic": "Java Collections", "expected_difficulty": 5, "is_followup": True, "rationale": "Q2", "used_tool_question_ids": []},
        low_eval,
        final_report,
    ]
    fake_llm = _make_fake_llm(responses)

    with tempfile.TemporaryDirectory() as tmpdir:
        engine = InterviewWorkflowEngine(
            session_store=SessionStore(storage_dir=tmpdir),
            llm_factory=lambda: fake_llm,
        )
        s0 = engine.start_session(user_id="u1", target_role="Backend Java Engineer", resume_raw_text="Java")
        s1 = engine.submit_turn(s0["session_id"], "u1", "Weak answer 1")
        assert s1["next_action"] == "followup"

        # Turn 2 hits max_questions=2 -> completes interview & runs FinalFeedbackAgent
        s2 = engine.submit_turn(s0["session_id"], "u1", "Weak answer 2", cv_analytics={"attentionScore": 80})
        assert s2["interview_completed"] is True
        assert s2["final_report"]["learning_roadmap"][0]["topic"] == "Java Collections"

        # Verify persistence & recovery across a brand new engine instance
        recovered_engine = InterviewWorkflowEngine(session_store=SessionStore(storage_dir=tmpdir))
        recovered_state = recovered_engine.session_store.load_session(s0["session_id"], user_id="u1")
        assert recovered_state is not None
        assert len(recovered_state["history"]) == 2
        assert recovered_state["interview_completed"] is True


def test_evaluation_failure_never_fabricates_scores():
    broken_llm = MagicMock()
    broken_llm.invoke.side_effect = RuntimeError("Groq rate limit")

    # First set up session with working fake LLM, then switch to broken LLM for turn
    setup_llm = _make_fake_llm([
        _sample_resume_analysis_json(),
        _sample_plan_json(),
        {"question": "Q1", "topic": "Java Collections", "expected_difficulty": 5, "is_followup": False, "rationale": "Q1", "used_tool_question_ids": []},
    ])

    with tempfile.TemporaryDirectory() as tmpdir:
        store = SessionStore(storage_dir=tmpdir)
        engine1 = InterviewWorkflowEngine(session_store=store, llm_factory=lambda: setup_llm)
        s0 = engine1.start_session(user_id="u1", target_role="Backend Java Engineer", resume_raw_text="Java")

        engine2 = InterviewWorkflowEngine(session_store=store, llm_factory=lambda: broken_llm)
        s1 = engine2.submit_turn(s0["session_id"], "u1", "My answer")

        assert s1["next_action"] == "error"
        assert s1["error"] is not None
        assert s1["latest_evaluation_outcome"]["status"] == "failed"
        assert s1["latest_evaluation_outcome"]["evaluation"] is None
        assert s1["history"][0]["evaluation_status"] == "failed"
        assert s1["history"][0]["evaluation"] is None
