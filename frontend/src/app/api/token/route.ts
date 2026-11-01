import { AccessToken } from 'livekit-server-sdk';
import { NextRequest, NextResponse } from 'next/server';

export async function GET(req: NextRequest) {
  try {
    const room =
      req.nextUrl.searchParams.get('room') ||
      process.env.NEXT_PUBLIC_DEFAULT_ROOM ||
      'voice-agent-room';
    const identity =
      req.nextUrl.searchParams.get('identity') ||
      `user-${Math.floor(Math.random() * 10000)}`;

    const apiKey = process.env.LIVEKIT_API_KEY;
    const apiSecret = process.env.LIVEKIT_API_SECRET;
    const livekitUrl = process.env.LIVEKIT_URL;

    if (!apiKey || !apiSecret || !livekitUrl) {
      return NextResponse.json(
        { error: 'LiveKit credentials or URL are missing in frontend/.env.local' },
        { status: 500 }
      );
    }

    const at = new AccessToken(apiKey, apiSecret, {
      identity,
      ttl: '1h',
    });

    at.addGrant({
      room,
      roomJoin: true,
      canPublish: true,
      canSubscribe: true,
    });

    const token = await at.toJwt();

    return NextResponse.json({
      token,
      url: livekitUrl,
      room,
      identity,
    });
  } catch (err: unknown) {
    const message = err instanceof Error ? err.message : 'Unknown error generating token';
    return NextResponse.json({ error: message }, { status: 500 });
  }
}
