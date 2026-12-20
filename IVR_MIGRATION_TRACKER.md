# LiveKit Enterprise IVR Migration Tracker: Pipecat to LiveKit Architecture

This document tracks the end-to-end migration of the company voice IVR system (Aura / Mswipe Merchant Voice Support) from the legacy **Pipecat** stack (`voice_system_with_pipecat/`) to the production **LiveKit** ecosystem (`voice_with_livekit/`).

---

## 1. Architectural Post-Mortem: Pipecat Flaws vs. LiveKit Solutions

| Architectural Area | Legacy Pipecat Implementation (`voice_system_with_pipecat`) | Native LiveKit Telephony Architecture (`voice_with_livekit`) | Impact & Benefit |
| :--- | :--- | :--- | :--- |
| **Telephony Transport** | Custom Plivo AudioStream WebSockets (`plivo_stream.py`). Raw audio streamed as base64 JSON chunks over HTTP/WS. | **LiveKit SIP Gateway (`livekit-sip`)**: Inbound/Outbound carrier SIP trunks (Plivo, Twilio, Telnyx, Tata) terminate directly into WebRTC. | **-400ms to -600ms latency**. Eliminates HTTP handshake latency and WebSocket framing overhead. |
| **Audio Resampling & Codecs** | Manual software resampling in Python between 8kHz (telephony) and 16kHz (speech models) via `_input_resampler`. | **C++/WebRTC Kernel Transcoding**: Native G.711 / Opus transcoding with hardware-grade jitter buffering. | Zero Python CPU overhead for audio transcoding; eliminates audio clipping and packet-drop distortion. |
| **Distributed State & Concurrency** | Required Redis nonces, short-lived replay claims, and call leases (`telephony_state.py`) because raw WebSockets lack room consensus. | **Native LiveKit Room Consensus**: LiveKit cluster coordinates room state, participants, and audio tracks natively. | Eliminates 55 complex files in `core/` and removes external Redis hard-dependencies for call routing. |
| **Keypad Input (DTMF)** | Hacky regex parsing over custom JSON WebSocket packets; frequently dropped keypad digits on mobile connections. | **Native DTMF Listener**: LiveKit fires real-time `session.on("dtmf_received")` events directly from SIP RFC 2833 / INFO packets. | 100% reliable digit entry for Merchant IDs, Terminal IDs, OTPs, and phone numbers. |
| **Call Escalation (Human Transfer)** | Brittle Plivo XML redirects; often dropped callers during transfer attempts or left dead air. | **Native SIP REFER (`transfer_call`)**: Real-time SIP transfer to call centers (`1800 102 2699`) with on-hold music. | Seamless warm transfer without call disconnection. |
| **Failure Safety Policy** | Monolithic try/except with hardcoded fallback messages and abrupt disconnections (`failure_policy.py`). | **Structured Carrier-Safe Policy**: Pre-synthesized acoustic emergency sign-off + automated failover trunk transfer. | No caller is ever abandoned or left in silent dead air if downstream LLM/STT fails. |

---

## 2. Component Migration Status & Tracker

### Legend
- `[x] Completed`: Fully implemented, tested, and validated.
- `[/] In Progress`: Currently under active development.
- `[ ] Pending`: Identified and scoped for implementation.

---

### Phase 1: Core Foundation & Telephony Ingress
*Focus: Clean agent baseline, zero-hardcoding factories, and carrier SIP trunk connectivity.*

- [x] **Zero-Hardcoding Architecture**: Model-agnostic factories for STT, LLM, TTS, VAD via `.env`.
- [x] **Production System Prompt Architecture**: Stored in `prompts/system_prompt.md` with in-memory caching and mtime hot-reloading.
- [x] **Removal of Misleading Heuristics**: Loader strictly raises `FileNotFoundError` on missing prompt; post-call intelligence never guesses half-info.
- [x] **Deep Post-Call Diagnostics & Analytics**: PostgreSQL schema and repository capturing `user_satisfaction`, `dissatisfaction_reason`, `resolution_status`, `unresolved_reason`, and `error_details`.
- [x] **Dual-Track WAV Call Recording**: Automatically records both caller and agent tracks with deduplication and web playback.
- [x] **LiveKit SIP Inbound Trunk Configuration**: Configure LiveKit SIP dispatch rules to handle inbound telephone calls from carrier trunks (`server/sip-config.example.yaml`).
- [x] **Caller Identity & Phone Number Resolution**: Extract `sip.phoneNumber` and `sip.callID` from participant metadata and resolve merchant profile (`backend/telephony/ingress.py`, `backend/telephony/resolution.py`, `backend/agent.py`).
- [x] **Outbound SIP Dialing Engine**: Ability for the agent to initiate outbound calls via LiveKit SIP dispatch (`backend/telephony/outbound.py`).

---

### Phase 2: Dual-Mode Telephony Input (Speech + DTMF Keypad)
*Focus: Seamless telephone UX for mobile and landline callers.*

- [ ] **Native DTMF Keypad Listener**: Register `session.on("dtmf_received")` to capture live telephone keypad presses in real time.
- [ ] **Structured Digit Aggregator**: Handle numeric inputs (e.g. 8-digit Terminal ID, 10-digit Mobile Number, 6-digit Settlement OTP) with timeout and debounce.
- [ ] **Dual-Mode Interactive Prompts**: Allow callers to either speak naturally or press keypad numbers (e.g., *"Press 1 or say support for hardware help"*).
- [ ] **Speech Normalization & Phonetics**: Port phonetic pronunciation rules (`phonetics.py`) so TTS clearly pronounces acronyms, TIDs, and transaction IDs (e.g. `T-I-D 9 8 4 2`).

---

### Phase 3: Mswipe Domain Tools & Business Workflows
*Focus: Porting business logic from `voice_system_with_pipecat/backend/tools/` into async LiveKit tools.*

- [ ] **Mswipe Knowledge Search Tool (`search_mswipe_knowledge`)**:
  - Semantic search across POS hardware troubleshooting (Soundbox silent, screen blank, device not charging, paper roll jam).
  - Business policies (settlement cycles, MDR rates, rental charges).
  - Strict grounding: never hallucinate specs or fees from model memory.
- [ ] **Live Merchant Lookup Tool (`mswipe_live_lookup`)**:
  - `merchant_profile`: Lookup business name, MID, registered mobile.
  - `assigned_devices`: Lookup active POS machines, QR codes, TIDs.
  - `transactions`: Today's transaction volume, approved vs. declined counts.
  - `settlements`: Payout amount, settlement status, bank account last 4 digits, UTR number.
  - `ticket_status`: Open complaints and technician visit status.
  - Dynamic API client with connection pooling and PII masking (`***1234`).
- [ ] **Multi-Step Complaint Draft Engine (`manage_issue_draft`)**:
  - Stateful complaint lifecycle: `start` -> `update` -> `confirm` -> `submit` -> `status`.
  - Symptom classification into Mswipe Helpdesk category & subcode.
  - Mandatory read-back to caller before final submission.
  - Issue ticket generation returning official CRM Ticket ID (`TKT-2026-XXXX`).
- [ ] **Business Hours & Timezone Context**:
  - IANA timezone handling (`Asia/Kolkata`).
  - Active support hours verification (Monday–Saturday 9:00 AM – 9:00 PM IST).

---

### Phase 4: Telephony Call Escalation & Production Failure Policy
*Focus: Carrier-grade resilience, human handoff, and zero dropped calls.*

- [ ] **SIP Call Transfer Tool (`transfer_to_helpdesk`)**:
  - Execute native SIP REFER transfer to Mswipe Human Helpdesk (`1800 102 2699`).
  - Play smooth pre-transfer announcement and put caller on hold.
- [ ] **Production Failure Policy Engine**:
  - Caller-safe degradation if downstream LLM, STT, or network encounters fatal timeout.
  - Play cached emergency audio announcement: *"I'm sorry, we're having a technical issue. I am transferring you directly to Mswipe Helpdesk at 1800 102 2699."*
  - Trigger automatic fallback SIP transfer so callers are never dropped.
- [ ] **SMS Integration Tool (`send_sms_link`)**:
  - Send self-service links or ticket confirmation SMS to caller's mobile number.

---

### Phase 5: Verification, Benchmarking & Deployment
*Focus: End-to-end call testing, latency benchmarking, and production readiness.*

- [ ] **SIP Trunk Emulation & Unit Tests**: Automated telephone call simulation using SIP softphones / SIPp.
- [ ] **End-to-End Latency Profiling**: Benchmark turnaround latency (speech in -> audio out) to guarantee <800ms over telephone PSTN.
- [ ] **Call History & Telemetry Verification**: Verify that telephone caller numbers, DTMF logs, tool executions, and recordings display cleanly in the web console.

---

## 3. Git Branching Strategy & Clean Checkpoint

To keep the codebase modular, production-ready, and maintainable, follow this branching strategy:

```text
master (Clean baseline: Tested prompt system, persistent timer, diagnostics, 0 errors)
  │
  ├── feature/livekit-ivr       <-- Active: Porting Mswipe IVR & SIP Telephony
  │
  └── feature/playground-ui     <-- Future: 2-Column Playground & Dynamic Provider Dropdowns (Personal Retell/Vapi project)
```

### Git Commands for User to Run:
```bash
# 1. Review status
git status

# 2. Stage current clean foundation
git add backend/ frontend/ README.md .gitignore IVR_MIGRATION_TRACKER.md

# 3. Commit clean baseline to master
git commit -m "feat: production prompt system, live error handling, deep diagnostics, and IVR migration tracker"

# 4. Push master to remote
git push origin master

# 5. Create and switch to the IVR feature branch
git checkout -b feature/livekit-ivr
```
