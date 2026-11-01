"""
LiveKit Client Token Generator Utility.
Generates a JWT access token to join a room for local or browser testing (e.g. at https://agents-playground.livekit.io).
"""

import os
import sys
import argparse
from datetime import timedelta
from dotenv import load_dotenv
from livekit.api import AccessToken, VideoGrants

# Load environment variables from .env
load_dotenv()


def generate_token(
    room_name: str = "demo-room",
    identity: str = "local-tester",
    name: str = "Tester",
    ttl_hours: int = 24,
) -> str:
    api_key = os.getenv("LIVEKIT_API_KEY", "devkey")
    api_secret = os.getenv("LIVEKIT_API_SECRET", "secret")

    if not api_key or not api_secret:
        raise ValueError("LIVEKIT_API_KEY and LIVEKIT_API_SECRET must be set.")

    token = (
        AccessToken(api_key, api_secret)
        .with_identity(identity)
        .with_name(name)
        .with_ttl(timedelta(hours=ttl_hours))
        .with_grants(
            VideoGrants(
                room_join=True,
                room=room_name,
                can_publish=True,
                can_subscribe=True,
                can_publish_data=True,
            )
        )
    )

    return token.to_jwt()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate LiveKit Room Access Token")
    parser.add_argument("--room", default="demo-room", help="Room name (default: demo-room)")
    parser.add_argument("--identity", default="user-1", help="Participant identity (default: user-1)")
    parser.add_argument("--name", default="User", help="Display name (default: User)")

    args = parser.parse_args()

    jwt_token = generate_token(room_name=args.room, identity=args.identity, name=args.name)
    livekit_url = os.getenv("LIVEKIT_URL", "ws://127.0.0.1:7880")

    print("\n" + "=" * 60)
    print(" LiveKit Room Token Generated")
    print("=" * 60)
    print(f" LiveKit URL: {livekit_url}")
    print(f" Room:        {args.room}")
    print(f" Identity:    {args.identity}")
    print(f"\n Token:\n{jwt_token}\n")
    print(" Use this token at: https://agents-playground.livekit.io/")
    print("=" * 60 + "\n")
