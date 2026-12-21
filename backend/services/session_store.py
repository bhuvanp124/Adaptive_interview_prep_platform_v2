import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger("interviewai.services.session_store")


class SessionStore:
    """Durable session persistence backed by local JSON storage and optional Supabase sync.

    Preserves complete interview state, history, evaluations, difficulty transitions,
    and explainable agent decision logs across requests and server restarts.
    """

    def __init__(
        self,
        storage_dir: Optional[str] = None,
        supabase_client: Optional[Any] = None,
    ) -> None:
        base_dir = storage_dir or os.path.join(os.path.dirname(os.path.dirname(__file__)), "sessions")
        self.storage_dir = Path(base_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.supabase = supabase_client
        self._cache: Dict[str, Dict[str, Any]] = {}

    def _session_path(self, session_id: str) -> Path:
        safe_id = "".join(c for c in session_id if c.isalnum() or c in ("-", "_"))
        return self.storage_dir / f"{safe_id}.json"

    def save_session(self, session_id: str, state: Dict[str, Any]) -> None:
        """Persist session state to memory cache, local disk, and optionally Supabase."""
        serialized = json.loads(json.dumps(state, default=str))
        self._cache[session_id] = serialized

        path = self._session_path(session_id)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(serialized, f, indent=2)

        logger.debug("Session saved locally | session_id=%s turns=%s", session_id, serialized.get("turn_count", 0))

        if self.supabase is not None:
            try:
                self.supabase.table("interview_sessions").upsert({
                    "id": session_id,
                    "user_id": serialized.get("user_id", ""),
                    "state": serialized,
                    "interview_completed": bool(serialized.get("interview_completed", False)),
                }).execute()
            except Exception as exc:
                # Optional table: do not fail session persistence if schema migration hasn't been applied
                logger.debug("Supabase interview_sessions sync skipped: %s", str(exc))

    def load_session(self, session_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Load session state from cache, local disk, or Supabase."""
        state = self._cache.get(session_id)
        if state is None:
            path = self._session_path(session_id)
            if path.exists():
                with open(path, "r", encoding="utf-8") as f:
                    state = json.load(f)
                self._cache[session_id] = state

        if state is None and self.supabase is not None:
            try:
                resp = self.supabase.table("interview_sessions").select("state").eq("id", session_id).execute()
                if resp.data:
                    state = resp.data[0].get("state")
                    if state:
                        self._cache[session_id] = state
            except Exception as exc:
                logger.debug("Supabase interview_sessions load skipped: %s", str(exc))

        if state is not None and user_id and state.get("user_id") and state.get("user_id") != user_id:
            logger.warning("Session ownership mismatch | session_id=%s", session_id)
            return None

        return state

    def save_completed_report_to_supabase(self, state: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Persist final report into existing Supabase `interview_reports` table without schema changes."""
        if self.supabase is None:
            return None

        report = state.get("final_report") or {}
        payload = {
            "user_id": state.get("user_id", ""),
            "mode": state.get("interview_type", "Technical"),
            "overall_score": int(report.get("overall_score", 0)),
            "technical_score": int(report.get("technical_score", 0)),
            "communication_score": int(report.get("communication_score", 0)),
            "confidence_score": int(report.get("confidence_score", 0)),
            "body_language_score": int(report.get("body_language_score", 0)),
            "strengths": report.get("strengths", []),
            "weaknesses": report.get("weaknesses", []),
            "improvement_suggestions": report.get("improvement_suggestions", []),
            "history": {
                "turns": state.get("history", []),
                "decision_log": state.get("decision_log", []),
                "knowledge_gaps": state.get("knowledge_gaps", []),
                "topic_breakdown": report.get("topic_breakdown", []),
                "learning_roadmap": report.get("learning_roadmap", []),
                "executive_summary": report.get("executive_summary", ""),
                "target_role": state.get("target_role", ""),
                "session_id": state.get("session_id", ""),
            },
        }
        try:
            response = self.supabase.table("interview_reports").insert(payload).execute()
            if response.data:
                logger.info("Saved completed report to Supabase | session_id=%s report_id=%s", state.get("session_id"), response.data[0].get("id"))
                return response.data[0]
        except Exception as exc:
            logger.error("Failed to save completed report to Supabase: %s", str(exc))
        return None
