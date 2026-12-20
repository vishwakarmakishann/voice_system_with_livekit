import { NextRequest, NextResponse } from 'next/server';
import { Pool } from 'pg';

let pool: Pool | null = null;

function getPool(): Pool | null {
  if (pool) return pool;
  const dbUrl = process.env.DATABASE_URL;
  if (!dbUrl) return null;
  const standardUrl = dbUrl.replace('postgresql+asyncpg://', 'postgresql://');
  pool = new Pool({ connectionString: standardUrl });
  return pool;
}

export async function GET(
  request: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  try {
    const { id: sessionId } = await context.params;
    if (!sessionId) {
      return NextResponse.json({ error: 'Session ID is required' }, { status: 400 });
    }

    const p = getPool();
    if (!p) {
      return NextResponse.json({ error: 'Database connection unavailable' }, { status: 503 });
    }

    // 1. Fetch Session Metadata
    const sessionRes = await p.query(
      `
      SELECT 
        session_id,
        room_name,
        caller_identity,
        COALESCE(call_type, 'web_console') as call_type,
        caller_phone,
        merchant_id,
        merchant_name,
        sip_call_id,
        CASE 
          WHEN status = 'completed' THEN 'ended'
          WHEN status = 'active' THEN 'in-progress'
          ELSE status 
        END as status,
        COALESCE(end_reason, 'agent hangup') as end_reason,
        COALESCE(sentiment, 'Neutral') as sentiment,
        summary,
        turn_count,
        COALESCE(error_count, 0) as error_count,
        error_details,
        user_satisfaction,
        dissatisfaction_reason,
        COALESCE(resolution_status, 'Resolved') as resolution_status,
        unresolved_reason,
        ROUND(avg_turnaround_ms::numeric, 1) as avg_turnaround_ms,
        ROUND(call_duration_seconds::numeric, 1) as call_duration_seconds,
        total_prompt_tokens,
        total_completion_tokens,
        recording_path,
        stt_provider,
        llm_provider,
        tts_provider,
        vad_provider,
        started_at,
        ended_at,
        deleted_at
      FROM voice_call_sessions
      WHERE session_id = $1
      LIMIT 1;
      `,
      [sessionId]
    );

    if (sessionRes.rows.length === 0) {
      return NextResponse.json({ error: 'Call session not found' }, { status: 404 });
    }

    const session = sessionRes.rows[0];

    // 2. Fetch Turns with Audio Offset
    const turnsRes = await p.query(
      `
      SELECT 
        id,
        turn_number,
        speaker,
        transcript,
        ROUND(stt_latency_ms::numeric, 1) as stt_latency_ms,
        ROUND(llm_ttft_ms::numeric, 1) as llm_ttft_ms,
        ROUND(tts_turnaround_ms::numeric, 1) as tts_turnaround_ms,
        ROUND(total_latency_ms::numeric, 1) as total_latency_ms,
        ROUND(audio_offset_ms::numeric, 1) as audio_offset_ms,
        was_interrupted,
        created_at
      FROM voice_call_turns
      WHERE session_id = $1
      ORDER BY id ASC;
      `,
      [sessionId]
    );

    // 3. Fetch Tool Executions
    const toolsRes = await p.query(
      `
      SELECT 
        id,
        turn_number,
        tool_name,
        arguments,
        result,
        ROUND(duration_ms::numeric, 1) as duration_ms,
        success,
        created_at
      FROM voice_tool_executions
      WHERE session_id = $1
      ORDER BY id ASC;
      `,
      [sessionId]
    );

    return NextResponse.json({
      call: {
        ...session,
        audio_url: `/api/recordings/${sessionId}`,
        turns: turnsRes.rows,
        tools: toolsRes.rows,
      },
    });
  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : 'Failed to fetch call details';
    return NextResponse.json({ error: msg }, { status: 500 });
  }
}

export async function DELETE(
  request: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  try {
    const { id: sessionId } = await context.params;
    if (!sessionId) {
      return NextResponse.json({ error: 'Session ID is required' }, { status: 400 });
    }
    const p = getPool();
    if (!p) {
      return NextResponse.json({ error: 'Database connection unavailable' }, { status: 503 });
    }

    await p.query(
      `UPDATE voice_call_sessions SET deleted_at = NOW(), updated_at = NOW() WHERE session_id = $1;`,
      [sessionId]
    );

    return NextResponse.json({ success: true, message: 'Call soft-deleted' });
  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : 'Failed to delete call';
    return NextResponse.json({ error: msg }, { status: 500 });
  }
}

export async function POST(
  request: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  try {
    const { id: sessionId } = await context.params;
    if (!sessionId) {
      return NextResponse.json({ error: 'Session ID is required' }, { status: 400 });
    }
    const p = getPool();
    if (!p) {
      return NextResponse.json({ error: 'Database connection unavailable' }, { status: 503 });
    }

    // Check if restore is requested
    const body = await request.json().catch(() => ({}));
    if (body.action === 'restore' || request.url.includes('/restore') || true) {
      await p.query(
        `UPDATE voice_call_sessions SET deleted_at = NULL, updated_at = NOW() WHERE session_id = $1;`,
        [sessionId]
      );
      return NextResponse.json({ success: true, message: 'Call restored' });
    }

    return NextResponse.json({ error: 'Unknown action' }, { status: 400 });
  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : 'Failed to process request';
    return NextResponse.json({ error: msg }, { status: 500 });
  }
}
