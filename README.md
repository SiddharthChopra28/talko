# Talko 🎙️

**An AI-powered voice calling agent that places real phone calls and holds natural conversations — entirely on your infrastructure.**

[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.136-green.svg)](https://fastapi.tiangolo.com/)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Deployed](https://img.shields.io/badge/live-talko--frontend.vercel.app-brightgreen)](https://talko-frontend.vercel.app/)

> Give Talko a phone number, a persona, and an objective — it'll call, converse, and report back.

🌐 **Live Demo**: [https://talko-frontend.vercel.app/](https://talko-frontend.vercel.app/)

---

## What is Talko?

Talko is a real-time voice AI agent backend that can autonomously conduct phone calls. You configure the agent's persona, objective, and constraints through a simple UI — Talko generates a dynamic system prompt, places the call via Twilio, and handles the full conversation loop end-to-end.

Every part of the speech pipeline — transcription and text-to-speech — runs **locally on the server**, eliminating round-trip latency to third-party APIs and keeping voice data private.

---

## Features

| Feature | Details |
|---|---|
| 🤖 **AI-driven call agent** | LLM generates system prompt + opening message from your objective |
| 🎧 **Local STT** | Faster-Whisper (small, int8) transcribes speech on-device |
| 🔊 **Local TTS** | Piper synthesizes voice audio on-device, streamed in real time |
| ⚡ **Low talk-back latency** | Sentence-boundary streaming: TTS begins before LLM finishes |
| 🔄 **Async + multi-worker ready** | Built on FastAPI + asyncio; designed for concurrent calls across workers |
| 🗄️ **Redis state cache** | Call metadata, system prompts, status, and chat history stored in Redis |
| 📞 **Twilio integration** | Outbound calls with WebSocket media streaming |
| 🌐 **Production deployment** | AWS (backend) + Nginx (reverse proxy) + Cloudflare (CDN/SSL) + Vercel (frontend) |
| ✅ **Phone validation** | Twilio Lookup API validates and normalizes numbers before dialing |
| 📋 **Post-call summary** | Full chat history retrievable per call SID |

---

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│                      Frontend (Vercel)                    │
│              talko-frontend.vercel.app                    │
└────────────────────────┬─────────────────────────────────┘
                         │ HTTPS REST
┌────────────────────────▼─────────────────────────────────┐
│         Cloudflare  →  Nginx  →  FastAPI (AWS EC2)        │
│                                                           │
│  POST /api/place-call                                     │
│    ├─ LLM generates system prompt + opening message       │
│    ├─ Twilio places outbound call                         │
│    └─ Call metadata saved to Redis                        │
│                                                           │
│  WebSocket /call/stream  (Twilio Media Stream)            │
│    ├─ Audio buffer + silence detection                    │
│    ├─ Faster-Whisper STT  (local, int8)                   │
│    ├─ LLM inference via Groq (streaming)                  │
│    └─ Piper TTS  (local, sentence-streamed)               │
│                                                           │
│  Redis  ──  stores call state across workers              │
└──────────────────────────────────────────────────────────┘
```

---

## Why Talko is Fast

The entire voice response pipeline is optimised for minimal perceived latency:

**1. Local STT (no API round trip)**
Faster-Whisper runs on-device with `int8` quantisation. No audio is sent to an external transcription service.

**2. Sentence-boundary TTS streaming**
The LLM response is streamed token-by-token. Talko begins synthesising and sending audio as soon as it detects a sentence boundary (`.`, `!`, `?`) — so the caller hears the first sentence while the LLM is still generating the rest.

**3. Local TTS (no API round trip)**
Piper synthesises speech on-device. Audio is resampled from the model's native rate to Twilio's 8kHz μ-law format inline, without any external service call.

**4. asyncio task offloading**
STT (a CPU-bound operation) runs in a `ThreadPoolExecutor`. The `respond()` coroutine is spawned with `asyncio.create_task()` so it does not block the WebSocket receive loop.

---

## Scalability Design

Talko is built to scale horizontally across multiple Uvicorn workers:

- **Stateless per-request logic**: all call state (system prompt, opening message, status, chat history) lives in Redis, not in process memory. Any worker can handle any webhook from Twilio.
- **In-memory conversation history**: the per-turn chat history is kept in the WebSocket handler's local scope. Since a single call's entire WebSocket lifecycle stays on one worker, there is no need to serialise every message to Redis — only the final history is persisted on call end.
- **Async HTTP client**: Twilio's `AsyncTwilioHttpClient` is used throughout, so outbound API calls never block the event loop.
- **Thread pool for blocking inference**: Whisper transcription uses a dedicated `ThreadPoolExecutor` with a threading lock, preventing GPU/CPU contention between concurrent calls.
- **Redis as shared bus**: the `verified_numbers` list and per-call hashes are shared across all workers, enabling stateless horizontal scaling behind a load balancer.

---

## Tech Stack

| Layer | Technology |
|---|---|
| **API framework** | FastAPI + Uvicorn |
| **LLM** | Groq API (`openai/gpt-oss-120b`) via LangChain |
| **Speech-to-Text** | Faster-Whisper (small, int8, local) |
| **Text-to-Speech** | Piper TTS (local, ONNX) |
| **Telephony** | Twilio (outbound calls + WebSocket media streams) |
| **Cache / state** | Redis (async, via `redis.asyncio`) |
| **Audio processing** | `audioop`, `soxr`, `numpy` |
| **Backend hosting** | AWS EC2 |
| **Reverse proxy** | Nginx |
| **CDN / SSL** | Cloudflare |
| **Frontend hosting** | Vercel |
| **Language** | Python 3.10+ |

---

## Project Structure

```
talko/
├── main.py           # FastAPI app, REST endpoints (/api/place-call, /api/status, etc.)
├── calling.py        # WebSocket handler, audio buffering, STT→LLM→TTS pipeline
├── lifespan.py       # App startup: loads Whisper, Piper, Redis, Twilio, LLM
├── stt.py            # Faster-Whisper transcription (thread-safe)
├── tts.py            # Piper TTS synthesis + audio format conversion (async generator)
├── models.py         # Pydantic request models
├── config.py         # Environment variable loading
├── requirements.txt  # Python dependencies
└── static/
    └── piper-voice/  # Piper ONNX voice model files
```

---

## Getting Started

### Prerequisites

- Python 3.10+
- Redis running on `localhost:6379`
- A [Twilio](https://www.twilio.com/) account with a verified phone number
- A [Groq](https://groq.com/) API key
- A publicly accessible HTTPS URL for the backend (Twilio requires this for WebSocket media streams — use Nginx + a domain, or a tunnelling tool like `ngrok` for local dev)
- A [Piper](https://github.com/rhasspy/piper) ONNX voice model

### Installation

```bash
# Clone the repo
git clone https://github.com/SiddharthChopra28/talko.git
cd talko

# Create and activate a virtual environment
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

### Configuration

Create a `.env` file in the project root:

```env
TWILIO_ACCOUNT_SID=your_twilio_account_sid
TWILIO_AUTH_TOKEN=your_twilio_auth_token
TWILIO_MOBILE_NO=+1xxxxxxxxxx        # Your Twilio number
GROQ_API_KEY=your_groq_api_key
BASE_URL=your.public.domain.com      # No https:// prefix; used for WebSocket URLs
PIPER_MODEL_PATH=/path/to/model.onnx
```

### Running Locally

```bash
# Start Redis (if not already running)
redis-server

# Start the API server
uvicorn main:app --host 0.0.0.0 --port 8000
```

For multi-worker deployment:
```bash
uvicorn main:app --host 0.0.0.0 --port 8000 --workers 4
```

---

## API Reference

### `POST /api/place-call`

Initiates an outbound AI call.

```json
{
  "to_number": "+919810706119",
  "target_name": "Alice",
  "agent_persona": "A friendly customer support rep from Acme Corp",
  "objective": "Confirm the delivery address for order #1234",
  "constraints": "Do not discuss pricing or discounts",
  "opening_msg": null
}
```

Returns `{ "callsid": "CAxxxxxxxx" }`.

### `POST /api/status`

```json
{ "callsid": "CAxxxxxxxx" }
```

Returns `{ "status": "initiated" | "in-progress" | "completed" }`.

### `POST /api/summary`

```json
{ "callsid": "CAxxxxxxxx" }
```

Returns `{ "chat_history": "[...]" }` — the full JSON conversation history.

### `POST /api/verify_num`

```json
{ "number": "+919810706119" }
```

Validates a number and initiates Twilio caller verification if needed.

---

## Deployment

The production backend runs on **AWS EC2** behind **Nginx** as a reverse proxy, with **Cloudflare** handling DNS, SSL termination, and CDN. The frontend is deployed on **Vercel**.

Nginx proxies both regular HTTP and WebSocket connections (`/call/stream`) to Uvicorn. Make sure your Nginx config upgrades WebSocket connections:

```nginx
location /call/stream {
    proxy_pass http://127.0.0.1:8000;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "Upgrade";
    proxy_set_header Host $host;
}
```

---

## FAQ

<details>
<summary>Why run STT and TTS locally instead of using cloud APIs?</summary>

Cloud STT/TTS APIs add 200–600ms of network latency per request, which is very noticeable in a live phone conversation. Running Faster-Whisper and Piper locally eliminates those round trips, keeping talk-back time low. It also avoids per-character/per-minute API costs at scale.

</details>

<details>
<summary>Why is conversation history kept in memory rather than Redis?</summary>

Each call's entire WebSocket session lives on a single worker for its entire duration. Serialising every LLM message to Redis would add unnecessary write latency. Instead, the history is kept in the WebSocket handler's local scope and only written to Redis at call end for retrieval via `/api/summary`.

</details>

<details>
<summary>How does Talko handle multiple concurrent calls?</summary>

All shared state (call metadata, verified numbers) lives in Redis, so any worker can handle any inbound Twilio webhook. The LLM is called via async Groq API, and Whisper runs in a thread pool with a lock to serialise transcription within a worker. For higher concurrency, simply increase the number of Uvicorn workers.

</details>

<details>
<summary>What voices are available?</summary>

Talko uses Piper TTS. Any Piper-compatible ONNX voice model can be used — see the [Piper voice samples](https://rhasspy.github.io/piper-samples/) for options. Set the path in `PIPER_MODEL_PATH`.

</details>

---

## Roadmap

- [ ] Interruption handling (barge-in detection)
- [ ] Multiple concurrent voice model support
- [ ] Streaming STT (chunk-level transcription for lower latency)
- [ ] Call scheduling and retry logic
- [ ] Dashboard for call history and analytics
- [ ] Docker + docker-compose setup

---

## License

MIT © [SiddharthChopra28](https://github.com/SiddharthChopra28)

---

## Star History

If you find this useful, a ⭐ goes a long way!

[![Star History Chart](https://api.star-history.com/svg?repos=SiddharthChopra28/talko&type=Date)](https://star-history.com/#SiddharthChopra28/talko&Date)
