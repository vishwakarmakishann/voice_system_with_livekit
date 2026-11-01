"""
Production Prompt Management and Loader for Voice Agent.
Supports versioned prompt files, dynamic path resolution, file modification hot-reloading,
and zero-latency in-memory caching.
"""

import os
import logging
from pathlib import Path
from typing import Optional, Tuple

logger = logging.getLogger("voice_prompts")

# Base directory for prompts (defaults to backend/prompts)
BASE_DIR = Path(__file__).resolve().parent.parent

# Cache state: (resolved_path, last_mtime, cached_content)
_PROMPT_CACHE: dict[str, Tuple[float, str]] = {}


def resolve_prompt_path(file_path: Optional[str] = None) -> Path:
    """Resolve prompt file path against backend base directory."""
    target = file_path or os.getenv("AGENT_PROMPT_FILE", "prompts/system_prompt.md")
    p = Path(target)
    if not p.is_absolute():
        p = (BASE_DIR / p).resolve()
    return p


def load_system_prompt(file_path: Optional[str] = None) -> str:
    """
    Load system instructions from a dedicated prompt file.
    
    Features:
    - In-memory caching for zero disk latency on incoming calls.
    - Automatic mtime tracking: updates instantly when the file is modified without restarting.
    - Strict error reporting: raises FileNotFoundError with zero fallback heuristics.
    """
    prompt_path = resolve_prompt_path(file_path)

    if prompt_path.is_file():
        try:
            mtime = prompt_path.stat().st_mtime
            cached_entry = _PROMPT_CACHE.get(str(prompt_path))
            
            # Return cached prompt if file has not changed
            if cached_entry and cached_entry[0] == mtime:
                return cached_entry[1]

            content = prompt_path.read_text(encoding="utf-8").strip()
            if not content:
                err_msg = f"System prompt file '{prompt_path}' is empty. Please define agent instructions in this file."
                logger.error(f"❌ [PROMPT LOAD ERROR] {err_msg}")
                raise ValueError(err_msg)

            _PROMPT_CACHE[str(prompt_path)] = (mtime, content)
            logger.info(f"Loaded system prompt from '{prompt_path.name}' ({len(content)} chars, mtime={int(mtime)})")
            return content
        except Exception as e:
            err_msg = f"Failed to read system prompt file at '{prompt_path}': {e}"
            logger.error(f"❌ [PROMPT LOAD ERROR] {err_msg}")
            raise RuntimeError(err_msg) from e

    # No fallback prompt allowed: report error loudly
    err_msg = (
        f"System prompt file not found at '{prompt_path}'. "
        f"Please verify that the file exists or update AGENT_PROMPT_FILE in .env."
    )
    logger.error(f"❌ [PROMPT LOAD ERROR] {err_msg}")
    raise FileNotFoundError(err_msg)
