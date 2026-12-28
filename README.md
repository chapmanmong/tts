# Local TTS

A small self-hosted text-to-speech web app. Paste text or upload a document, pick a voice, and get an MP3. Built with FastAPI and [edge-tts](https://github.com/rany2/edge-tts), packaged as a single container.

![Local TTS web UI](docs/screenshot.png)

## Features

- Web UI with drag-and-drop file upload (PDF, DOCX, TXT, DOC) and paste-text input
- Voice picker covering all Edge TTS voices
- Long text split into chunks and synthesized concurrently, with live progress
- SHA-256 cache keyed on voice + text, so repeat requests are instant
- Minimal JSON API for scripting
- Optional Umami analytics, disabled by default

## Quick start

Docker Compose is the easiest path:

```bash
git clone https://github.com/chapmanmong/tts.git
cd tts
docker compose up -d --build
```

Open http://localhost:8000.

### Without Compose

```bash
docker build -t tts-image .
docker run -d --name tts-docker -p 8000:8000 -v "$(pwd)/cache:/app/cache" tts-image
```

### Local development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --reload
```

The `.doc` parser shells out to `antiword`; it is installed in the Docker image, but you need it on your host for local development.

## Configuration

All settings are environment variables. Copy `.env.example` to `.env` and adjust as needed.

- `PORT` (default `8000`): host port used by Docker Compose
- `CORS_ORIGINS` (default `*`): comma-separated allowed origins
- `CACHE_DIR` (default `cache`): directory for generated MP3s
- `CHUNK_SIZE` (default `500`): words per synthesis chunk
- `MAX_CONCURRENT` (default `5`): max parallel Edge TTS requests
- `MAX_UPLOAD_MB` (default `50`): max request body size; larger requests get HTTP 413
- `RATE_LIMIT_PER_MINUTE` (default `0`, disabled): per-IP limit on synthesis requests, returning HTTP 429 with `Retry-After`
- `API_TOKEN` (default unset): when set, `/v1/*` endpoints require `Authorization: Bearer <token>` or `X-API-Key: <token>`
- `TRUST_PROXY_HEADERS` (default `false`): read the client IP from `CF-Connecting-IP` or `X-Forwarded-For` for rate limiting when behind a trusted reverse proxy
- `ANALYTICS_URL` / `ANALYTICS_WEBSITE_ID`: optional Umami instance, both must be set to enable the analytics scripts

## API

- `GET /v1/voices` — list available voices
- `POST /v1/tts` — synthesize speech. JSON body: `{"text": "...", "voice": "en-US-AriaNeural"}`, or multipart form with `text`, `file`, and optional `voice`. Returns a task ID.
- `GET /v1/tts/status/{task_id}` — task status and progress
- `GET /v1/tts/file/{task_id}` — download the finished MP3

```bash
curl -s -X POST http://localhost:8000/v1/tts \
  -H 'Content-Type: application/json' \
  -d '{"text": "Hello from Local TTS", "voice": "en-US-AriaNeural"}'
```

When `API_TOKEN` is configured, add `-H 'Authorization: Bearer <token>'` or `-H 'X-API-Key: <token>'` to API requests. The requirement covers `/v1/*` only. Setting `API_TOKEN` also blocks browser UI requests, because the UI calls `/v1/*` without a token; leave it unset when the web UI should stay open, or put the UI behind separate auth.

## Limitations

- `edge-tts` is an unofficial client for Microsoft Edge's online TTS service. It needs outbound internet access, has no SLA, and is subject to Microsoft's terms.
- There is no authentication or rate limiting by default. Set `API_TOKEN`, `MAX_UPLOAD_MB`, and `RATE_LIMIT_PER_MINUTE` before exposing the app to the internet, and configure limits at your reverse proxy as well.
- Tasks and progress are tracked in memory and reset on restart. Cached audio persists in `CACHE_DIR` and is never pruned.
- Upload size is not capped by the app; enforce a limit at your reverse proxy.

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for local setup, tests, and pull request expectations.

## License

MIT — see [LICENSE](LICENSE).
