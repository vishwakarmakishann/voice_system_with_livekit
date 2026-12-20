"""
Outbound Telephony Dialing and SIP Call Transfer Service for LiveKit.

Enables the voice agent to:
1. Dial outbound phone numbers via LiveKit SIP Gateway (e.g., proactive merchant reach-out,
   callback requests, automated payment reminders).
2. Execute SIP REFER call transfers (blind/warm transfer to Mswipe Human Helpdesk: 1800 102 2699).

Zero-hardcoding: Carrier Trunk IDs, caller IDs, and transfer destinations are dynamically
configured via environment variables.
"""

from __future__ import annotations

import logging
import os
from typing import Any

from livekit import api
from .ingress import normalize_phone_number

logger = logging.getLogger("voice_telephony_outbound")


def _get_livekit_api() -> api.LiveKitAPI:
    """Create an authenticated LiveKit API client using environment configuration."""
    url = os.getenv("LIVEKIT_URL", "http://127.0.0.1:7880")
    api_key = os.getenv("LIVEKIT_API_KEY", "devkey")
    api_secret = os.getenv("LIVEKIT_API_SECRET", "secret")
    return api.LiveKitAPI(url=url, api_key=api_key, api_secret=api_secret)


async def dial_outbound_sip_participant(
    room_name: str,
    phone_number: str,
    sip_trunk_id: str | None = None,
    caller_name: str | None = None,
    wait_until_answered: bool = False,
    extra_attributes: dict[str, str] | None = None,
) -> api.SIPParticipantInfo | None:
    """Initiate an outbound telephone call by dispatching a SIP participant to a LiveKit room.

    Args:
        room_name: The target LiveKit room for the agent and caller to meet.
        phone_number: Destination telephone number (E.164 or 10-digit).
        sip_trunk_id: LiveKit Outbound SIP Trunk ID (defaults to SIP_OUTBOUND_TRUNK_ID env var).
        caller_name: Display name for the participant.
        wait_until_answered: If True, blocks until the remote telephone rings and answers.
        extra_attributes: Custom room metadata attributes to attach to the caller.

    Returns:
        SIPParticipantInfo on successful dispatch, or None on failure.
    """
    formatted_phone, national_digits = normalize_phone_number(phone_number)
    if not formatted_phone:
        logger.error("Cannot dial outbound call: invalid destination phone '%s'", phone_number)
        return None

    trunk_id = sip_trunk_id or os.getenv("SIP_OUTBOUND_TRUNK_ID")
    if not trunk_id:
        logger.warning(
            "SIP_OUTBOUND_TRUNK_ID is not configured in environment. "
            "Dialing will proceed with default LiveKit server routing."
        )

    clean_identity = f"sip_{national_digits or formatted_phone.replace('+', '')}"
    display_name = caller_name or f"Merchant ({formatted_phone})"

    attributes = {
        "sip.phoneNumber": formatted_phone,
        "sip.callDirection": "outbound",
        "phone_number": national_digits or formatted_phone,
    }
    if extra_attributes:
        attributes.update(extra_attributes)

    lkapi = _get_livekit_api()
    try:
        req = api.CreateSIPParticipantRequest(
            room_name=room_name,
            sip_call_to=formatted_phone,
            sip_trunk_id=trunk_id or "",
            participant_identity=clean_identity,
            participant_name=display_name,
            participant_attributes=attributes,
            play_ringtone=True,
            wait_until_answered=wait_until_answered,
        )

        logger.info(
            "📞 [Outbound SIP] Initiating dial out to %s in room %s (trunk=%s)",
            formatted_phone,
            room_name,
            trunk_id or "default",
        )
        info = await lkapi.sip.create_sip_participant(req)
        logger.info(
            "✅ [Outbound SIP] Participant created successfully: id=%s, sip_call_id=%s",
            info.participant_id,
            getattr(info, "sip_call_id", "n/a"),
        )
        return info
    except Exception as e:
        logger.exception("❌ [Outbound SIP] Failed to dial %s: %s", formatted_phone, e)
        return None
    finally:
        await lkapi.aclose()


async def transfer_sip_call(
    room_name: str,
    participant_identity: str,
    transfer_to: str,
    play_dialtone: bool = True,
) -> bool:
    """Transfer an active SIP telephony caller to another phone number via SIP REFER.

    Typically used to transfer caller to human helpdesk (e.g. Mswipe Toll-Free: 1800 102 2699).

    Args:
        room_name: LiveKit room where caller is connected.
        participant_identity: Identity of the SIP participant in the room.
        transfer_to: Destination telephone number or SIP URI.
        play_dialtone: Whether to play transfer dialtone to the caller.

    Returns:
        True if transfer was initiated, False otherwise.
    """
    dest_phone, _ = normalize_phone_number(transfer_to)
    target = dest_phone or transfer_to

    lkapi = _get_livekit_api()
    try:
        logger.info(
            "🔀 [SIP Transfer] Transferring participant %s in room %s to %s",
            participant_identity,
            room_name,
            target,
        )
        req = api.TransferSIPParticipantRequest(
            room_name=room_name,
            participant_identity=participant_identity,
            transfer_to=target,
            play_dialtone=play_dialtone,
        )
        await lkapi.sip.transfer_sip_participant(req)
        logger.info("✅ [SIP Transfer] Successfully dispatched REFER transfer to %s", target)
        return True
    except Exception as e:
        logger.exception("❌ [SIP Transfer] Failed to transfer participant %s: %s", participant_identity, e)
        return False
    finally:
        await lkapi.aclose()
