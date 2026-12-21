import logging
import uuid
from typing import Any, Callable, Dict, List, Optional

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from agents.evaluation_agent import run_answer_evaluation
from agents.feedback_agent import run_final_feedback
from agents.interview_agent import generate_interview_question
from agents.llm import append_decision_log
from agents.planner_agent import run_interview_planning
from agents.resume_agent import run_resume_analysis
from schemas.models import InterviewState
from services.session_store import SessionStore
from tools.question_bank import search_question_bank

logger = logging.getLogger("interviewai.graph.workflow")


class InterviewWorkflowEngine:
    """LangGraph-orchestrated Agentic Interview Engine.

    Orchestrates ResumeAnalysisAgent, InterviewPlannerAgent, EvaluationAgent,
    QuestionBankTool, InterviewAgent, and FinalFeedbackAgent over a shared
    typed InterviewState with conditional routing, loop guards, and persistent sessions.
    """

    def __init__(
        self,
        session_store: Optional[SessionStore] = None,
        checkpointer: Optional[MemorySaver] = None,
        llm_factory: Optional[Callable[[], Any]] = None,
    ) -> None:
        self.session_store = session_store or SessionStore()
        self.checkpointer = checkpointer or MemorySaver()
        self.llm_factory = llm_factory

        self.setup_graph = self._build_setup_graph()
        self.turn_graph = self._build_turn_graph()
        self.complete_graph = self._build_complete_graph()

    def _get_llm(self) -> Optional[Any]:
        return self.llm_factory() if self.llm_factory else None

    # ------------------------------------------------------------------
    # Graph Nodes
    # ------------------------------------------------------------------
    def _resume_analysis_node(self, state: InterviewState) -> Dict[str, Any]:
        analysis = run_resume_analysis(
            resume_raw_text=state.get("resume_raw_text"),
            resume_data=state.get("resume_data"),
            target_role=state.get("target_role", "Software Engineer"),
            llm=self._get_llm(),
        )
        analysis_dict = analysis.model_dump()
        log = append_decision_log(
            state.get("decision_log"),
            node="resume_analysis",
            decision=f"Classified level={analysis.experience_level}",
            reason=f"Extracted {len(analysis.skills)} skills and {len(analysis.knowledge_gaps)} initial gaps for {state.get('target_role')}.",
            metadata={"experience_level": analysis.experience_level, "gaps": analysis.knowledge_gaps},
        )
        return {
            "resume_analysis": analysis_dict,
            "knowledge_gaps": list(dict.fromkeys(analysis.knowledge_gaps)),
            "decision_log": log,
        }

    def _interview_planner_node(self, state: InterviewState) -> Dict[str, Any]:
        plan = run_interview_planning(
            resume_analysis=state.get("resume_analysis", {}),
            target_role=state.get("target_role", "Software Engineer"),
            interview_type=state.get("interview_type", "Technical"),
            llm=self._get_llm(),
        )
        plan_dict = plan.model_dump()
        topics_queue = plan_dict.get("topics_queue", [])
        if not topics_queue:
            topics_queue = [
                {
                    "topic": "Core Software Engineering",
                    "language_or_domain": "python",
                    "target_difficulty": plan.initial_difficulty,
                    "rationale": "Default fallback topic when planner returns empty queue.",
                }
            ]

        first_topic = topics_queue[0]
        log = append_decision_log(
            state.get("decision_log"),
            node="interview_planner",
            decision=f"Planned {len(topics_queue)} topics starting at '{first_topic['topic']}' (diff={first_topic['target_difficulty']})",
            reason=plan.strategy_summary,
            metadata={"topics": [t["topic"] for t in topics_queue], "initial_difficulty": plan.initial_difficulty},
        )
        return {
            "interview_plan": plan_dict,
            "topics_queue": topics_queue,
            "current_topic_index": 0,
            "current_topic": first_topic["topic"],
            "current_language": first_topic.get("language_or_domain", "python"),
            "current_difficulty": first_topic.get("target_difficulty", plan.initial_difficulty),
            "max_questions": plan.max_questions,
            "max_followups_per_topic": plan.max_followups_per_topic,
            "followups_on_current_topic": 0,
            "is_followup": False,
            "decision_log": log,
        }

    def _tool_retrieval_node(self, state: InterviewState) -> Dict[str, Any]:
        """Execute QuestionBankTool for the current topic, language, and difficulty window."""
        tool_calls = state.get("tool_calls_this_turn", 0)
        max_calls = state.get("max_tool_calls_per_turn", 2)
        if tool_calls >= max_calls:
            log = append_decision_log(
                state.get("decision_log"),
                node="tool_retrieval",
                decision="Skipped QuestionBankTool (tool cap reached)",
                reason=f"Reached max_tool_calls_per_turn={max_calls} to prevent loops.",
            )
            return {"retrieved_questions": [], "decision_log": log}

        topic = state.get("current_topic", "Core Software Engineering")
        language = state.get("current_language", "python")
        difficulty = int(state.get("current_difficulty", 5))
        min_diff = max(1, difficulty - 2)
        max_diff = min(10, difficulty + 2)

        results = search_question_bank.invoke({
            "language_or_domain": language,
            "topic": topic,
            "min_difficulty": min_diff,
            "max_difficulty": max_diff,
        })

        log = append_decision_log(
            state.get("decision_log"),
            node="tool_retrieval",
            decision=f"QuestionBankTool returned {len(results)} question(s)",
            reason=f"Queried language='{language}', topic='{topic}', difficulty=[{min_diff}, {max_diff}].",
            metadata={"question_ids": [r.get("id") for r in results]},
        )
        return {
            "retrieved_questions": results,
            "tool_calls_this_turn": tool_calls + 1,
            "decision_log": log,
        }

    def _question_generator_node(self, state: InterviewState) -> Dict[str, Any]:
        history = state.get("history", [])
        previous_questions = [turn["question"] for turn in history if turn.get("question")]
        if state.get("current_question") and state["current_question"] not in previous_questions:
            previous_questions.append(state["current_question"])

        outcome = state.get("latest_evaluation_outcome") or {}
        eval_context = outcome.get("evaluation") if outcome.get("status") == "success" else None

        resume_summary = (state.get("resume_analysis") or {}).get("summary", "No resume summary available.")
        decision_entries = state.get("decision_log") or []
        routing_reason = decision_entries[-1]["reason"] if decision_entries else "Planned interview progression."

        q_out = generate_interview_question(
            target_role=state.get("target_role", "Software Engineer"),
            interview_type=state.get("interview_type", "Technical"),
            resume_summary=resume_summary,
            topic=state.get("current_topic", "Core Software Engineering"),
            language_or_domain=state.get("current_language", "python"),
            difficulty=int(state.get("current_difficulty", 5)),
            is_followup=bool(state.get("is_followup", False)),
            routing_reason=routing_reason,
            evaluation_context=eval_context,
            retrieved_questions=state.get("retrieved_questions", []),
            previous_questions=previous_questions,
            llm=self._get_llm(),
        )

        log = append_decision_log(
            state.get("decision_log"),
            node="question_generator",
            decision=f"Generated {'follow-up' if q_out.is_followup else 'topic'} question on '{q_out.topic}' (diff={q_out.expected_difficulty})",
            reason=q_out.rationale or "Contextual question generation.",
            metadata={"used_tool_question_ids": q_out.used_tool_question_ids},
        )
        return {
            "current_question": q_out.question,
            "current_topic": q_out.topic or state.get("current_topic"),
            "current_difficulty": q_out.expected_difficulty,
            "is_followup": q_out.is_followup,
            "decision_log": log,
        }

    def _evaluate_answer_node(self, state: InterviewState) -> Dict[str, Any]:
        topic = state.get("current_topic", "General")
        difficulty = int(state.get("current_difficulty", 5))
        question = state.get("current_question", "")
        answer = state.get("latest_answer", "")
        is_followup = bool(state.get("is_followup", False))

        outcome = run_answer_evaluation(
            target_role=state.get("target_role", "Software Engineer"),
            interview_type=state.get("interview_type", "Technical"),
            topic=topic,
            difficulty=difficulty,
            question=question,
            answer=answer,
            speech_analytics=state.get("latest_speech_analytics", {}),
            cv_analytics=state.get("latest_cv_analytics", {}),
            llm=self._get_llm(),
        )

        outcome_dict = outcome.model_dump()
        history = list(state.get("history", []))
        gaps = list(state.get("knowledge_gaps", []))

        if outcome.status == "success" and outcome.evaluation is not None:
            ev = outcome.evaluation
            for g in ev.identified_knowledge_gaps:
                if g not in gaps:
                    gaps.append(g)

            turn_record = {
                "turn_number": len(history) + 1,
                "topic": topic,
                "language": state.get("current_language", "python"),
                "difficulty": difficulty,
                "is_followup": is_followup,
                "question": question,
                "answer": answer,
                "speech_analytics": state.get("latest_speech_analytics", {}),
                "cv_analytics": state.get("latest_cv_analytics", {}),
                "evaluation_status": "success",
                "evaluation": ev.model_dump(),
                "difficulty_change": 0,
                "agent_decision": "",
            }
            history.append(turn_record)
            log = append_decision_log(
                state.get("decision_log"),
                node="evaluate_answer",
                decision=f"Evaluated turn {len(history)}: overall={ev.overall_score}/10, tech={ev.technical_accuracy_score}/10",
                reason=ev.followup_reason or ev.feedback[:180],
                metadata={
                    "missing_concepts": ev.missing_concepts,
                    "identified_knowledge_gaps": ev.identified_knowledge_gaps,
                    "followup_needed": ev.followup_needed,
                },
            )
            return {
                "latest_evaluation_outcome": outcome_dict,
                "history": history,
                "knowledge_gaps": gaps,
                "turn_count": len(history),
                "tool_calls_this_turn": 0,
                "error": None,
                "decision_log": log,
            }

        # Explicit failure: never fabricate scores
        turn_record = {
            "turn_number": len(history) + 1,
            "topic": topic,
            "language": state.get("current_language", "python"),
            "difficulty": difficulty,
            "is_followup": is_followup,
            "question": question,
            "answer": answer,
            "speech_analytics": state.get("latest_speech_analytics", {}),
            "cv_analytics": state.get("latest_cv_analytics", {}),
            "evaluation_status": "failed",
            "evaluation": None,
            "error": outcome.error,
            "difficulty_change": 0,
            "agent_decision": "evaluation_failed",
        }
        history.append(turn_record)
        log = append_decision_log(
            state.get("decision_log"),
            node="evaluate_answer",
            decision="Evaluation failed (no scores fabricated)",
            reason=outcome.error or "Unknown evaluation error",
        )
        return {
            "latest_evaluation_outcome": outcome_dict,
            "history": history,
            "turn_count": len(history),
            "tool_calls_this_turn": 0,
            "error": outcome.error,
            "decision_log": log,
        }

    def _handle_eval_failure_node(self, state: InterviewState) -> Dict[str, Any]:
        err = state.get("error") or "Evaluation failed."
        log = append_decision_log(
            state.get("decision_log"),
            node="handle_eval_failure",
            decision="Returned explicit evaluation error",
            reason=err,
        )
        return {
            "next_action": "error",
            "error": err,
            "decision_log": log,
        }

    def _prepare_followup_node(self, state: InterviewState) -> Dict[str, Any]:
        followups = int(state.get("followups_on_current_topic", 0)) + 1
        current_diff = int(state.get("current_difficulty", 5))
        eval_data = (state.get("latest_evaluation_outcome") or {}).get("evaluation") or {}
        score = int(eval_data.get("overall_score", 5))
        new_diff = max(1, current_diff - 1) if score <= 3 else current_diff
        diff_delta = new_diff - current_diff

        history = list(state.get("history", []))
        if history:
            history[-1]["difficulty_change"] = diff_delta
            history[-1]["agent_decision"] = "followup"

        reason = (
            f"Candidate scored {score}/10 on '{state.get('current_topic')}' with gaps/missing concepts; "
            f"triggering targeted follow-up #{followups} (diff {current_diff}->{new_diff})."
        )
        log = append_decision_log(
            state.get("decision_log"),
            node="prepare_followup",
            decision="Route -> followup",
            reason=reason,
            metadata={"followups_on_current_topic": followups, "new_difficulty": new_diff},
        )
        return {
            "is_followup": True,
            "followups_on_current_topic": followups,
            "current_difficulty": new_diff,
            "next_action": "followup",
            "history": history,
            "decision_log": log,
        }

    def _escalate_difficulty_node(self, state: InterviewState) -> Dict[str, Any]:
        current_diff = int(state.get("current_difficulty", 5))
        new_diff = min(10, current_diff + 1)
        diff_delta = new_diff - current_diff

        topics_queue = state.get("topics_queue", [])
        idx = int(state.get("current_topic_index", 0))
        followups = int(state.get("followups_on_current_topic", 0))

        history = list(state.get("history", []))
        if history:
            history[-1]["difficulty_change"] = diff_delta
            history[-1]["agent_decision"] = "escalate"

        # If we already asked a follow-up on this topic or difficulty is high, advance to next topic at higher difficulty
        next_idx = idx + 1 if (followups >= 1 or current_diff >= 8) else idx
        if next_idx >= len(topics_queue) and next_idx != idx:
            log = append_decision_log(
                state.get("decision_log"),
                node="escalate_difficulty",
                decision="All planned topics mastered -> complete",
                reason=f"Strong performance (diff {current_diff}->{new_diff}) and no remaining topics.",
            )
            return {
                "current_difficulty": new_diff,
                "current_topic_index": next_idx,
                "next_action": "complete",
                "history": history,
                "decision_log": log,
            }

        topic_obj = topics_queue[next_idx] if next_idx < len(topics_queue) else {"topic": state.get("current_topic"), "language_or_domain": state.get("current_language")}
        moved = next_idx != idx
        log = append_decision_log(
            state.get("decision_log"),
            node="escalate_difficulty",
            decision=f"Route -> escalate (diff {current_diff}->{new_diff})",
            reason=f"Strong answer; {'advancing to ' + topic_obj['topic'] if moved else 'deepening ' + topic_obj['topic']} at difficulty {new_diff}.",
        )
        return {
            "current_difficulty": new_diff,
            "current_topic_index": next_idx,
            "current_topic": topic_obj["topic"],
            "current_language": topic_obj.get("language_or_domain", state.get("current_language", "python")),
            "followups_on_current_topic": 0 if moved else followups,
            "is_followup": False,
            "next_action": "escalate",
            "history": history,
            "decision_log": log,
        }

    def _advance_topic_node(self, state: InterviewState) -> Dict[str, Any]:
        topics_queue = state.get("topics_queue", [])
        next_idx = int(state.get("current_topic_index", 0)) + 1

        history = list(state.get("history", []))
        if history:
            history[-1]["agent_decision"] = "advance_topic"

        if next_idx >= len(topics_queue):
            log = append_decision_log(
                state.get("decision_log"),
                node="advance_topic",
                decision="All planned topics covered -> complete",
                reason="Completed final topic in interview plan.",
            )
            return {
                "current_topic_index": next_idx,
                "next_action": "complete",
                "history": history,
                "decision_log": log,
            }

        next_topic = topics_queue[next_idx]
        target_diff = int(next_topic.get("target_difficulty", state.get("current_difficulty", 5)))
        log = append_decision_log(
            state.get("decision_log"),
            node="advance_topic",
            decision=f"Route -> advance_topic ('{next_topic['topic']}', diff={target_diff})",
            reason=f"Moving to next planned topic ({next_idx + 1}/{len(topics_queue)}).",
        )
        return {
            "current_topic_index": next_idx,
            "current_topic": next_topic["topic"],
            "current_language": next_topic.get("language_or_domain", "python"),
            "current_difficulty": target_diff,
            "followups_on_current_topic": 0,
            "is_followup": False,
            "next_action": "advance_topic",
            "history": history,
            "decision_log": log,
        }

    def _final_feedback_node(self, state: InterviewState) -> Dict[str, Any]:
        history = list(state.get("history", []))
        if history and not history[-1].get("agent_decision"):
            history[-1]["agent_decision"] = "complete"

        report = run_final_feedback(
            target_role=state.get("target_role", "Software Engineer"),
            interview_type=state.get("interview_type", "Technical"),
            history=history,
            knowledge_gaps=state.get("knowledge_gaps", []),
            llm=self._get_llm(),
        )
        log = append_decision_log(
            state.get("decision_log"),
            node="final_feedback",
            decision=f"Generated FinalPerformanceReport (overall={report.overall_score}/10)",
            reason=f"Synthesized {len(history)} turns and {len(report.learning_roadmap)} roadmap items.",
        )
        return {
            "interview_completed": True,
            "next_action": "complete",
            "final_report": report.model_dump(),
            "history": history,
            "decision_log": log,
        }

    # ------------------------------------------------------------------
    # Conditional Edge Routers
    # ------------------------------------------------------------------
    def _route_after_evaluation(self, state: InterviewState) -> str:
        outcome = state.get("latest_evaluation_outcome") or {}
        if outcome.get("status") == "failed" or not outcome.get("evaluation"):
            return "error"

        turn_count = int(state.get("turn_count", 0))
        max_questions = int(state.get("max_questions", 6))
        if turn_count >= max_questions:
            return "complete"

        ev = outcome["evaluation"]
        score = int(ev.get("overall_score", 5))
        has_gaps = bool(ev.get("missing_concepts") or ev.get("incorrect_explanations") or ev.get("followup_needed"))
        followups = int(state.get("followups_on_current_topic", 0))
        max_followups = int(state.get("max_followups_per_topic", 2))

        if (score <= 5 or has_gaps) and followups < max_followups:
            return "followup"
        if score >= 8:
            return "escalate"
        return "advance_topic"

    def _route_after_topic_update(self, state: InterviewState) -> str:
        if state.get("next_action") == "complete":
            return "complete"
        return "continue"

    # ------------------------------------------------------------------
    # Graph Builders
    # ------------------------------------------------------------------
    def _build_setup_graph(self):
        builder = StateGraph(InterviewState)
        builder.add_node("resume_analysis", self._resume_analysis_node)
        builder.add_node("interview_planner", self._interview_planner_node)
        builder.add_node("tool_retrieval", self._tool_retrieval_node)
        builder.add_node("question_generator", self._question_generator_node)

        builder.add_edge(START, "resume_analysis")
        builder.add_edge("resume_analysis", "interview_planner")
        builder.add_edge("interview_planner", "tool_retrieval")
        builder.add_edge("tool_retrieval", "question_generator")
        builder.add_edge("question_generator", END)

        return builder.compile(checkpointer=self.checkpointer)

    def _build_turn_graph(self):
        builder = StateGraph(InterviewState)
        builder.add_node("evaluate_answer", self._evaluate_answer_node)
        builder.add_node("handle_eval_failure", self._handle_eval_failure_node)
        builder.add_node("prepare_followup", self._prepare_followup_node)
        builder.add_node("escalate_difficulty", self._escalate_difficulty_node)
        builder.add_node("advance_topic", self._advance_topic_node)
        builder.add_node("tool_retrieval", self._tool_retrieval_node)
        builder.add_node("question_generator", self._question_generator_node)
        builder.add_node("final_feedback", self._final_feedback_node)

        builder.add_edge(START, "evaluate_answer")
        builder.add_conditional_edges(
            "evaluate_answer",
            self._route_after_evaluation,
            {
                "error": "handle_eval_failure",
                "complete": "final_feedback",
                "followup": "prepare_followup",
                "escalate": "escalate_difficulty",
                "advance_topic": "advance_topic",
            },
        )
        builder.add_edge("handle_eval_failure", END)
        builder.add_edge("prepare_followup", "tool_retrieval")
        builder.add_conditional_edges(
            "escalate_difficulty",
            self._route_after_topic_update,
            {"complete": "final_feedback", "continue": "tool_retrieval"},
        )
        builder.add_conditional_edges(
            "advance_topic",
            self._route_after_topic_update,
            {"complete": "final_feedback", "continue": "tool_retrieval"},
        )
        builder.add_edge("tool_retrieval", "question_generator")
        builder.add_edge("question_generator", END)
        builder.add_edge("final_feedback", END)

        return builder.compile(checkpointer=self.checkpointer)

    def _build_complete_graph(self):
        builder = StateGraph(InterviewState)
        builder.add_node("final_feedback", self._final_feedback_node)
        builder.add_edge(START, "final_feedback")
        builder.add_edge("final_feedback", END)
        return builder.compile(checkpointer=self.checkpointer)

    # ------------------------------------------------------------------
    # Public Orchestration API
    # ------------------------------------------------------------------
    def start_session(
        self,
        user_id: str,
        target_role: str = "Software Engineer",
        interview_type: str = "Technical",
        resume_raw_text: Optional[str] = None,
        resume_data: Optional[Dict[str, Any]] = None,
        session_id: Optional[str] = None,
    ) -> InterviewState:
        sid = session_id or str(uuid.uuid4())
        initial_state: InterviewState = {
            "session_id": sid,
            "user_id": user_id,
            "target_role": target_role,
            "interview_type": interview_type,
            "resume_raw_text": resume_raw_text or "",
            "resume_data": resume_data or {},
            "history": [],
            "knowledge_gaps": [],
            "decision_log": [],
            "turn_count": 0,
            "tool_calls_this_turn": 0,
            "max_tool_calls_per_turn": 2,
            "interview_completed": False,
            "error": None,
        }
        config = {"configurable": {"thread_id": f"{sid}:setup"}}
        result = self.setup_graph.invoke(initial_state, config=config)
        self.session_store.save_session(sid, result)
        return result

    def submit_turn(
        self,
        session_id: str,
        user_id: str,
        answer: str,
        speech_analytics: Optional[Dict[str, Any]] = None,
        cv_analytics: Optional[Dict[str, Any]] = None,
    ) -> InterviewState:
        state = self.session_store.load_session(session_id, user_id=user_id)
        if state is None:
            raise KeyError(f"Interview session '{session_id}' not found.")
        if state.get("interview_completed"):
            return state

        state["latest_answer"] = answer
        state["latest_speech_analytics"] = speech_analytics or {}
        state["latest_cv_analytics"] = cv_analytics or {}

        config = {"configurable": {"thread_id": f"{session_id}:turn:{state.get('turn_count', 0) + 1}"}}
        result = self.turn_graph.invoke(state, config=config)
        self.session_store.save_session(session_id, result)

        if result.get("interview_completed"):
            self.session_store.save_completed_report_to_supabase(result)

        return result

    def complete_session(self, session_id: str, user_id: str) -> InterviewState:
        state = self.session_store.load_session(session_id, user_id=user_id)
        if state is None:
            raise KeyError(f"Interview session '{session_id}' not found.")
        if state.get("interview_completed") and state.get("final_report"):
            return state

        config = {"configurable": {"thread_id": f"{session_id}:complete"}}
        result = self.complete_graph.invoke(state, config=config)
        self.session_store.save_session(session_id, result)
        self.session_store.save_completed_report_to_supabase(result)
        return result
