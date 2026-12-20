"""
Pluggable Function Tools for LiveKit Voice Agent.
Fully dynamic, zero-hardcoding tools with async connection pooling.
"""

import logging
import asyncio
from datetime import datetime
import httpx
from livekit.agents import function_tool, RunContext

logger = logging.getLogger("voice_tools")

# Global async HTTP client session for connection reuse & zero TLS handshake overhead
_http_client: httpx.AsyncClient | None = None


def _get_http_client() -> httpx.AsyncClient:
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient(timeout=4.0, headers={"User-Agent": "VoiceBot/2.0"})
    return _http_client


@function_tool
async def get_current_time(context: RunContext) -> str:
    """Get the current date and local time.

    Call this tool when the user asks for the current time, day, or date.
    """
    now = datetime.now()
    formatted = now.strftime("%A, %B %d, %Y at %I:%M %p")
    logger.info(f"⚡ Tool executed: get_current_time -> {formatted}")
    return f"The current time is {formatted}."


@function_tool
async def lookup_weather(context: RunContext, location: str) -> str:
    """Look up real-time live weather for any city or region worldwide.

    Args:
        location: The name of the city, state, or country (e.g. 'Tokyo', 'London', 'Paris').
    """
    logger.info(f"⚡ Tool executed: lookup_weather for '{location}'")
    client = _get_http_client()

    try:
        # Dynamic geocoding query with zero hardcoded data
        geo_url = f"https://geocoding-api.open-meteo.com/v1/search?name={httpx.URL(location.strip())}&count=1"
        geo_res = await client.get(geo_url)
        geo_data = geo_res.json()
        results = geo_data.get("results")
        if not results:
            return f"I couldn't find location coordinates for '{location}'."

        first = results[0]
        lat, lon = first["latitude"], first["longitude"]
        city_name = first.get("name", location)
        country = first.get("country", "")

        # Dynamic forecast query
        weather_url = (
            f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&current_weather=true"
        )
        w_res = await client.get(weather_url)
        w_data = w_res.json()
        current = w_data.get("current_weather", {})
        temp = current.get("temperature")
        wind = current.get("windspeed")

        code = current.get("weathercode", 0)
        condition = "clear skies"
        if code in (1, 2, 3):
            condition = "partly cloudy"
        elif code in (45, 48):
            condition = "foggy"
        elif code in (51, 53, 55, 61, 63, 65):
            condition = "rainy"
        elif code in (71, 73, 75):
            condition = "snowy"
        elif code >= 95:
            condition = "thunderstorms"

        report = f"In {city_name}, {country}, it is currently {temp}°C with {condition} and wind speed of {wind} km/h."
        logger.info(f"⚡ Weather result: {report}")
        return report

    except Exception as e:
        logger.error(f"Weather lookup error: {e}")
        return f"Sorry, I had trouble reaching the weather service for {location}."


@function_tool
async def end_call(context: RunContext) -> str:
    """End or hang up the voice call.

    Call this tool when the user says goodbye, asks to hang up, or explicitly wants to end the conversation.
    """
    logger.info("⚡ Tool executed: end_call requested by user")

    async def _delayed_close():
        await asyncio.sleep(1.8)
        try:
            await context.session.aclose()
        except Exception as e:
            logger.warning(f"Error during delayed close: {e}")

    asyncio.create_task(_delayed_close())
    return "Goodbye! Have a great day!"


@function_tool
async def transfer_to_helpdesk(context: RunContext, reason: str = "Merchant requested human support executive") -> str:
    """Transfer the caller to an Mswipe human support executive / helpdesk.

    Call this tool when:
    - The merchant explicitly asks to speak to a person, representative, human executive, supervisor, or helpdesk.
    - An issue cannot be resolved by the automated assistant and requires human escalation.

    Args:
        reason: The operational reason for transferring the call to a human executive.
    """
    import os
    logger.info("⚡ Tool executed: transfer_to_helpdesk (reason: %s)", reason)
    helpdesk_number = os.getenv("HELPDESK_PHONE_NUMBER", "1800 102 2699")

    try:
        from telephony import transfer_sip_call
        room = getattr(context.session, "_room", None)
        if room:
            for identity, p in room.remote_participants.items():
                attrs = getattr(p, "attributes", {}) or {}
                if "sip." in "".join(attrs.keys()) or "sip" in room.name.lower():
                    dest = os.getenv("HELPDESK_SIP_DESTINATION", helpdesk_number)
                    asyncio.create_task(transfer_sip_call(room.name, identity, dest))
                    return f"Transferring your call to our support executive at {helpdesk_number}. Please stay on the line."
    except Exception as e:
        logger.warning("SIP transfer execution warning: %s", e)

    return f"I am routing your call to our Mswipe merchant support helpdesk at {helpdesk_number}. Please hold on."


def get_default_tools() -> list:
    """Return the list of default registered function tools."""
    return [get_current_time, lookup_weather, end_call, transfer_to_helpdesk]
