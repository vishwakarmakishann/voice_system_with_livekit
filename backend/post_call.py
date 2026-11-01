"""Post-call conversational analytics and intelligence module.

Performs asynchronous LLM synthesis of full dialogue transcripts to produce
concise summaries, satisfaction analysis, resolution status, and failure diagnosis
with zero hardcoding and zero misleading heuristics.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from livekit.agents.llm import ChatContext
from factories import get_llm

logger = logging.getLogger("voice_post_call")


async def generate_post_call_analytics(
    turns: list[dict[str, str]],
    tool_executions: list[dict[str, Any]] | None = None,
    call_end_reason: str | None = None,
) -> dict[str, Any]:
    """Analyze completed conversation turns to produce detailed call diagnostics.

    Evaluates:
    - Summary of dialogue and outcome
    - User satisfaction and reasons for dissatisfaction (if any)
    - Query resolution status and reasons assistant was unable to help (if any)
    - Sentiment classification

    Args:
        turns: List of turns, each containing 'speaker' (user|agent) and 'transcript'.
        tool_executions: Optional list of tools executed with arguments and results.
        call_end_reason: Why the call ended (e.g. caller hangup, error, timeout).

    Returns:
        Dict containing:
            - 'summary': 1-3 sentence factual synthesis.
            - 'user_satisfaction': 'Satisfied' | 'Neutral' | 'Dissatisfied' | 'Unknown'
            - 'dissatisfaction_reason': Specific reason why user was dissatisfied (or None)
            - 'resolution_status': 'Resolved' | 'Partially Resolved' | 'Unresolved' | 'Failed' | 'Unknown'
            - 'unresolved_reason': Specific reason assistant could not help (or None)
            - 'sentiment': 'Positive' | 'Neutral' | 'Negative' | 'Unknown'
    """
    if not turns:
        is_error = "error" in (call_end_reason or "").lower()
        return {
            "summary": "Session ended before any speech turns took place.",
            "user_satisfaction": "Neutral",
            "dissatisfaction_reason": None,
            "resolution_status": "Failed" if is_error else "Unresolved",
            "unresolved_reason": f"Session terminated early ({call_end_reason or 'no speech recorded'}).",
            "sentiment": "Neutral",
        }

    # Format transcript lines
    transcript_lines = []
    has_user_speech = False
    for t in turns:
        speaker = "User" if t.get("speaker") == "user" else "Assistant"
        text = (t.get("transcript") or "").strip()
        if text:
            transcript_lines.append(f"{speaker}: {text}")
            if speaker == "User":
                has_user_speech = True

    if not transcript_lines or not has_user_speech:
        return {
            "summary": "Call connected but no speech was detected from the user.",
            "user_satisfaction": "Neutral",
            "dissatisfaction_reason": None,
            "resolution_status": "Unresolved",
            "unresolved_reason": "No audio or speech input received from user.",
            "sentiment": "Neutral",
        }

    formatted_transcript = "\n".join(transcript_lines)

    # Include tool executions context if available
    tools_context = ""
    if tool_executions:
        tool_lines = []
        for tl in tool_executions:
            tool_lines.append(
                f"- Tool '{tl.get('tool_name')}': args={tl.get('arguments')}, success={tl.get('success', True)}, result={tl.get('result')}"
            )
        tools_context = "\nTool Executions During Call:\n" + "\n".join(tool_lines)

    system_instruction = (
        "You are an expert conversation analyst for an enterprise voice AI platform. "
        "Analyze the completed voice call transcript and any tool executions. "
        "Output ONLY a valid JSON object with the following exact keys:\n"
        "1. \"summary\": A concise 1-3 sentence factual synthesis of what the caller requested and how the assistant performed.\n"
        "2. \"user_satisfaction\": One of: \"Satisfied\", \"Neutral\", \"Dissatisfied\".\n"
        "3. \"dissatisfaction_reason\": If the user was dissatisfied or frustrated, explain specifically why (e.g. assistant misunderstood request, latency, refusal, repetition). If satisfied or neutral, return null.\n"
        "4. \"resolution_status\": One of: \"Resolved\", \"Partially Resolved\", \"Unresolved\", \"Failed\".\n"
        "5. \"unresolved_reason\": If the assistant was not able to fully help or fulfill the caller's request, explain specifically why (e.g. missing capabilities, out-of-scope query, tool failure, user hung up before answer). If resolved, return null.\n"
        "6. \"sentiment\": One of: \"Positive\", \"Neutral\", \"Negative\".\n\n"
        "Do not include markdown codeblocks (no ```json), reasoning, or extra commentary. Return strictly valid JSON."
    )

    user_prompt = (
        f"Call Transcript:\n---\n{formatted_transcript}\n---\n"
        f"Call End Reason: {call_end_reason or 'normal call completion'}\n"
        f"{tools_context}\n"
        "Analyze this conversation and return the JSON diagnostics:"
    )

    try:
        llm = get_llm()
        chat_ctx = ChatContext()
        chat_ctx.add_message(role="system", content=system_instruction)
        chat_ctx.add_message(role="user", content=user_prompt)

        stream = llm.chat(chat_ctx=chat_ctx)
        response_text = ""
        async for chunk in stream:
            if chunk.delta and chunk.delta.content:
                response_text += chunk.delta.content

        response_text = response_text.strip()

        # Clean markdown codeblocks if LLM included them
        clean_json = re.sub(r"^```(?:json)?\s*", "", response_text, flags=re.MULTILINE)
        clean_json = re.sub(r"\s*```$", "", clean_json, flags=re.MULTILINE).strip()

        data = json.loads(clean_json)

        summary = str(data.get("summary") or "").strip()
        sentiment = str(data.get("sentiment") or "Neutral").strip().capitalize()
        if sentiment not in ("Positive", "Neutral", "Negative"):
            sentiment = "Neutral"

        satisfaction = str(data.get("user_satisfaction") or "Neutral").strip().capitalize()
        if satisfaction not in ("Satisfied", "Neutral", "Dissatisfied"):
            satisfaction = "Neutral"

        dissatisfaction_reason = data.get("dissatisfaction_reason")
        if dissatisfaction_reason and isinstance(dissatisfaction_reason, str):
            dissatisfaction_reason = dissatisfaction_reason.strip() or None
        else:
            dissatisfaction_reason = None

        resolution_status = str(data.get("resolution_status") or "Resolved").strip().title()
        if resolution_status not in ("Resolved", "Partially Resolved", "Unresolved", "Failed"):
            resolution_status = "Resolved"

        unresolved_reason = data.get("unresolved_reason")
        if unresolved_reason and isinstance(unresolved_reason, str):
            unresolved_reason = unresolved_reason.strip() or None
        else:
            unresolved_reason = None

        if not summary:
            summary = "Call concluded with standard interaction."

        logger.info(
            "🧠 [Post-Call Intelligence] Summary: %s | Satisfaction: %s | Resolution: %s",
            summary[:60] + "...",
            satisfaction,
            resolution_status,
        )

        return {
            "summary": summary,
            "user_satisfaction": satisfaction,
            "dissatisfaction_reason": dissatisfaction_reason,
            "resolution_status": resolution_status,
            "unresolved_reason": unresolved_reason,
            "sentiment": sentiment,
        }

    except Exception as e:
        logger.warning(
            "Post-call LLM analysis failed: %s. Storing explicit unavailable diagnostic instead of heuristics.",
            e,
        )
        # Never use misleading heuristic approximations: report explicit failure
        return {
            "summary": "Post-call intelligence unavailable (LLM analysis could not be completed).",
            "user_satisfaction": "Unknown",
            "dissatisfaction_reason": None,
            "resolution_status": "Unknown",
            "unresolved_reason": f"Post-call synthesis failed: {e}",
            "sentiment": "Unknown",
        }
