"""
Provider-Agnostic Component Factories for LiveKit Voice Agent.
Zero-hardcoding: All providers, models, voices, and credentials are dynamically loaded from environment variables.
"""

import os
import logging
from dataclasses import dataclass
from typing import Optional
from prompts import load_system_prompt

logger = logging.getLogger("voice_factories")


@dataclass
class AgentPersona:
    name: str
    instructions: str
    greeting: str


def get_agent_persona(
    caller_context: Optional[str] = None,
    custom_greeting: Optional[str] = None,
) -> AgentPersona:
    """Load agent persona configuration with dynamic caller context injection."""
    instructions = load_system_prompt()
    if caller_context:
        instructions = f"{instructions}\n\n# Dynamic Caller Information:\n{caller_context}"

    greeting = custom_greeting or os.getenv("AGENT_GREETING", "Hello! How can I help you today?")
    return AgentPersona(
        name=os.getenv("AGENT_NAME", "VoiceBot"),
        instructions=instructions,
        greeting=greeting,
    )


def get_stt(provider: Optional[str] = None):
    """
    Factory for Speech-to-Text (STT) provider.
    Supported: deepgram, groq
    """
    provider = (provider or os.getenv("STT_PROVIDER", "deepgram")).lower().strip()
    model = os.getenv("STT_MODEL", "nova-3-general")
    language = os.getenv("STT_LANGUAGE", "en")

    if provider == "deepgram":
        api_key = os.getenv("DEEPGRAM_API_KEY")
        if not api_key:
            raise ValueError("DEEPGRAM_API_KEY is not set in environment or .env file.")
        from livekit.plugins import deepgram
        logger.info(f"Initialized STT: Deepgram (model={model}, language={language})")
        return deepgram.STT(model=model, language=language)

    elif provider == "groq":
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise ValueError("GROQ_API_KEY is not set in environment or .env file.")
        from livekit.plugins import groq
        groq_stt_model = os.getenv("STT_MODEL", "whisper-large-v3")
        logger.info(f"Initialized STT: Groq (model={groq_stt_model})")
        return groq.STT(model=groq_stt_model, language=language)

    else:
        raise ValueError(
            f"Unsupported STT_PROVIDER '{provider}'. Supported options: 'deepgram', 'groq'."
        )


def get_llm(provider: Optional[str] = None):
    """
    Factory for Large Language Model (LLM) provider.
    Supported: gemini (google), groq
    """
    provider = (provider or os.getenv("LLM_PROVIDER", "gemini")).lower().strip()
    temperature = float(os.getenv("LLM_TEMPERATURE", "0.7"))

    if provider in ("gemini", "google"):
        api_key = os.getenv("GOOGLE_API_KEY")
        if not api_key:
            raise ValueError("GOOGLE_API_KEY is not set in environment or .env file.")
        from livekit.plugins import google
        model = os.getenv("LLM_MODEL", "gemini-2.5-flash")
        logger.info(f"Initialized LLM: Google Gemini (model={model}, temp={temperature})")
        return google.LLM(model=model, temperature=temperature)

    elif provider == "groq":
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise ValueError("GROQ_API_KEY is not set in environment or .env file.")
        from livekit.plugins import groq
        model = os.getenv("GROQ_MODEL") or os.getenv("LLM_MODEL", "openai/gpt-oss-120b")
        logger.info(f"Initialized LLM: Groq (model={model}, temp={temperature})")
        return groq.LLM(model=model, temperature=temperature)

    else:
        raise ValueError(
            f"Unsupported LLM_PROVIDER '{provider}'. Supported options: 'gemini', 'groq'."
        )


def get_tts(provider: Optional[str] = None):
    """
    Factory for Text-to-Speech (TTS) provider.
    Supported: deepgram (extensible to cartesia, elevenlabs)
    """
    provider = (provider or os.getenv("TTS_PROVIDER", "deepgram")).lower().strip()
    model = os.getenv("TTS_MODEL", "aura-asteria-en")

    if provider == "deepgram":
        api_key = os.getenv("DEEPGRAM_API_KEY")
        if not api_key:
            raise ValueError("DEEPGRAM_API_KEY is not set in environment or .env file.")
        from livekit.plugins import deepgram
        logger.info(f"Initialized TTS: Deepgram (model={model})")
        return deepgram.TTS(model=model)

    elif provider == "cartesia":
        api_key = os.getenv("CARTESIA_API_KEY")
        if not api_key:
            raise ValueError("CARTESIA_API_KEY is not set in environment or .env file.")
        from livekit.plugins import cartesia
        voice = os.getenv("TTS_VOICE", "248be419-c632-4f23-adf1-5324ed7dbf10")
        logger.info(f"Initialized TTS: Cartesia (model={model}, voice={voice})")
        return cartesia.TTS(model=model, voice=voice)

    else:
        raise ValueError(
            f"Unsupported TTS_PROVIDER '{provider}'. Supported options: 'deepgram', 'cartesia'."
        )


def get_vad(provider: Optional[str] = None, prewarmed=None):
    """
    Factory for Voice Activity Detection (VAD) provider.
    Supported: silero
    """
    if prewarmed is not None:
        logger.info("Using prewarmed VAD instance")
        return prewarmed

    provider = (provider or os.getenv("VAD_PROVIDER", "silero")).lower().strip()

    if provider == "silero":
        from livekit.plugins import silero
        logger.info("Initialized VAD: Silero")
        return silero.VAD.load()
    else:
        raise ValueError(
            f"Unsupported VAD_PROVIDER '{provider}'. Supported options: 'silero'."
        )
