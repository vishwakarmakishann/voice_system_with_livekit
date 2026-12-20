import { NextRequest, NextResponse } from 'next/server';
import { Pool } from 'pg';

let pool: Pool | null = null;

function getPool(): Pool | null {
  if (pool) return pool;
  const dbUrl = process.env.DATABASE_URL;
  if (!dbUrl) return null;
  // Convert asyncpg url if present
  const standardUrl = dbUrl.replace('postgresql+asyncpg://', 'postgresql://');
  pool = new Pool({ connectionString: standardUrl });
  return pool;
}

export async function GET(request: NextRequest) {
  try {
    const p = getPool();
    if (!p) {
      return NextResponse.json({ calls: [] });
    }

    const { searchParams } = new URL(request.url);
    const status = searchParams.get('status');
    const hasErrors = searchParams.get('has_errors') === 'true';
    const showDeleted = searchParams.get('deleted') === 'true';
    const search = searchParams.get('search')?.trim();
    const startedFrom = searchParams.get('started_from');
    const startedTo = searchParams.get('started_to');

    const conditions: string[] = [];
    const values: any[] = [];
    let paramIndex = 1;

    // Soft-delete filter
    if (showDeleted) {
      conditions.push(`deleted_at IS NOT NULL`);
    } else {
      conditions.push(`deleted_at IS NULL`);
    }

    // Status filter
    if (status) {
      if (status === 'ended' || status === 'completed') {
        conditions.push(`(status = 'ended' OR status = 'completed')`);
      } else if (status === 'in-progress' || status === 'active') {
        conditions.push(`(status = 'in-progress' OR status = 'active')`);
      } else {
        conditions.push(`status = $${paramIndex}`);
        values.push(status);
        paramIndex++;
      }
    }

    // Has errors filter
    if (hasErrors) {
      conditions.push(`(error_count > 0 OR status = 'error' OR end_reason ILIKE '%error%')`);
    }

    // Provider / Model / Session search
    const provider = searchParams.get('provider')?.trim();
    const model = searchParams.get('model')?.trim();

    if (search) {
      conditions.push(`(
        session_id ILIKE $${paramIndex} OR 
        caller_phone ILIKE $${paramIndex} OR 
        merchant_id ILIKE $${paramIndex} OR 
        merchant_name ILIKE $${paramIndex} OR 
        stt_provider ILIKE $${paramIndex} OR 
        llm_provider ILIKE $${paramIndex} OR 
        tts_provider ILIKE $${paramIndex}
      )`);
      values.push(`%${search}%`);
      paramIndex++;
    }

    if (provider) {
      conditions.push(`(
        stt_provider ILIKE $${paramIndex} OR 
        llm_provider ILIKE $${paramIndex} OR 
        tts_provider ILIKE $${paramIndex}
      )`);
      values.push(`%${provider}%`);
      paramIndex++;
    }

    if (model) {
      conditions.push(`(
        stt_provider ILIKE $${paramIndex} OR 
        llm_provider ILIKE $${paramIndex} OR 
        tts_provider ILIKE $${paramIndex}
      )`);
      values.push(`%${model}%`);
      paramIndex++;
    }

    // Date range filter
    if (startedFrom) {
      conditions.push(`started_at >= $${paramIndex}`);
      values.push(startedFrom);
      paramIndex++;
    }
    if (startedTo) {
      conditions.push(`started_at <= $${paramIndex}`);
      values.push(startedTo);
      paramIndex++;
    }

    const whereClause = conditions.length > 0 ? `WHERE ${conditions.join(' AND ')}` : '';

    const sessionsQuery = `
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
        recording_path,
        stt_provider,
        llm_provider,
        tts_provider,
        vad_provider,
        started_at,
        ended_at,
        deleted_at
      FROM voice_call_sessions
      ${whereClause}
      ORDER BY id DESC
      LIMIT 100;
    `;
    const res = await p.query(sessionsQuery, values);

    return NextResponse.json({ calls: res.rows });
  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : 'Database query failed';
    return NextResponse.json({ error: msg, calls: [] }, { status: 500 });
  }
}
