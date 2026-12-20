"""
Telephony and IVR Integration Package for LiveKit.

Provides:
- Ingress detection and SIP metadata extraction (E.164 normalization).
- Caller merchant identity resolution (live API lookup & fallback).
- Outbound dialing and SIP REFER human agent transfer.
"""

from .ingress import (
    TelephonyIngressInfo,
    extract_telephony_ingress,
    normalize_phone_number,
)
from .resolution import (
    MerchantDevice,
    MerchantProfile,
    resolve_caller_identity,
)
from .outbound import (
    dial_outbound_sip_participant,
    transfer_sip_call,
)

__all__ = [
    "TelephonyIngressInfo",
    "extract_telephony_ingress",
    "normalize_phone_number",
    "MerchantDevice",
    "MerchantProfile",
    "resolve_caller_identity",
    "dial_outbound_sip_participant",
    "transfer_sip_call",
]
