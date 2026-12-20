"""
Telephony Ingress and SIP Attribute Extraction for LiveKit Voice Agent.

Detects whether an incoming session participant is a telephone caller (via SIP trunk)
or a browser WebRTC client, and normalizes phone numbers and SIP metadata.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

from livekit import rtc

logger = logging.getLogger("voice_telephony_ingress")


@dataclass(frozen=True)
class TelephonyIngressInfo:
    """Represents resolved telephony metadata for an incoming room participant."""
    is_sip_call: bool
    call_type: str  # "sip_inbound" | "sip_outbound" | "web_console"
    caller_phone: str | None
    clean_phone_digits: str | None
    sip_call_id: str | None
    sip_trunk_id: str | None
    caller_name: str | None


def normalize_phone_number(raw_phone: str | None) -> tuple[str | None, str | None]:
    """Clean and normalize a raw telephone identifier into formatted and digit representations.

    Returns:
        tuple of (formatted_phone_or_e164, raw_10_to_12_digits)
    """
    if not raw_phone:
        return None, None

    candidate = str(raw_phone).strip()
    # Remove SIP URI prefixes and domains (e.g. 'sip:+919820012345@domain.com')
    candidate = re.sub(r"^sip[_\:]", "", candidate, flags=re.IGNORECASE)
    candidate = candidate.split("@")[0].split(":")[0].strip()

    # Extract numeric digits
    digits = "".join(c for c in candidate if c.isdigit())
    if len(digits) < 7:
        # Too short to be a valid telephone number
        return None, None

    # Preserve leading + if present
    formatted = f"+{digits}" if candidate.startswith("+") else digits

    # If 12 digits starting with 91 (India) or 11 digits with 1 (US), extract local national digits
    national_digits = digits
    if len(digits) == 12 and digits.startswith("91"):
        national_digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("1"):
        national_digits = digits[1:]

    return formatted, national_digits


def extract_telephony_ingress(room: rtc.Room | None) -> TelephonyIngressInfo:
    """Analyze a connected LiveKit room to determine if it is a SIP telephony call.

    Scans room metadata and all remote participants for SIP carrier attributes
    (RFC 3261 attributes: sip.phoneNumber, sip.callerId, sip.callID, sip.trunkID).
    """
    if not room:
        return TelephonyIngressInfo(
            is_sip_call=False,
            call_type="web_console",
            caller_phone=None,
            clean_phone_digits=None,
            sip_call_id=None,
            sip_trunk_id=None,
            caller_name=None,
        )

    # 1. Check room name conventions (e.g. 'sip-inbound-...', 'sip_call_...')
    room_name = room.name or ""
    is_sip_room = "sip" in room_name.lower() or "telephony" in room_name.lower()

    # 2. Scan remote participants for SIP metadata
    for identity, participant in room.remote_participants.items():
        attributes: dict[str, Any] = dict(getattr(participant, "attributes", {}) or {})
        metadata_str = getattr(participant, "metadata", "") or ""

        # Candidates for caller phone number
        phone_candidates = [
            attributes.get("sip.phoneNumber"),
            attributes.get("sip.callerId"),
            attributes.get("sip.phoneNumberFrom"),
            attributes.get("phone_number"),
            attributes.get("phoneNumber"),
            identity,
            getattr(participant, "name", None),
        ]

        sip_call_id = attributes.get("sip.callID") or attributes.get("sip.callId")
        sip_trunk_id = attributes.get("sip.trunkID") or attributes.get("sip.trunkId")
        caller_name = getattr(participant, "name", None) or attributes.get("sip.callerName")

        # Check if participant is tagged with SIP attribute
        is_sip_participant = bool(
            sip_call_id or sip_trunk_id or "sip." in "".join(attributes.keys())
        )

        for cand in phone_candidates:
            if not cand:
                continue
            formatted, digits = normalize_phone_number(str(cand))
            if digits and len(digits) >= 10:
                call_type = "sip_inbound" if (is_sip_room or is_sip_participant) else "web_console"
                logger.info(
                    "📞 [Telephony Ingress] Detected caller: phone=%s, is_sip=%s, call_type=%s, sid=%s",
                    formatted,
                    is_sip_room or is_sip_participant,
                    call_type,
                    sip_call_id or "n/a",
                )
                return TelephonyIngressInfo(
                    is_sip_call=is_sip_room or is_sip_participant,
                    call_type=call_type,
                    caller_phone=formatted,
                    clean_phone_digits=digits,
                    sip_call_id=sip_call_id,
                    sip_trunk_id=sip_trunk_id,
                    caller_name=caller_name,
                )

    # If no phone number found, treat as browser web console
    return TelephonyIngressInfo(
        is_sip_call=is_sip_room,
        call_type="sip_inbound" if is_sip_room else "web_console",
        caller_phone=None,
        clean_phone_digits=None,
        sip_call_id=None,
        sip_trunk_id=None,
        caller_name=None,
    )
