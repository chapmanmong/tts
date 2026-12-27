# Contributing to Local TTS

Thanks for considering a contribution. Bug reports, docs fixes, UI polish, and new features are all welcome. This guide covers local setup, tests, and how to get a pull request merged.

## Before you start

- Check existing issues and pull requests to avoid duplicate work.
- For anything larger than a small fix, open an issue first so the approach can be agreed before you write code.
- See [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) for community expectations.
- If you use AI tools or agents to help write a change, review the result, make sure you can explain it, and say so in the pull request.

## Claiming an issue

Comment on the issue that you would like to work on it. For larger items, wait for a maintainer to assign it to you so two people do not build the same thing. Issues labelled `good first issue` are scoped for newcomers and are a good place to start.

## Development setup

### Requirements

- Python 3.11+
- `antiword` for legacy `.doc` parsing. It is installed in the Docker image; on Debian/Ubuntu install it with `sudo apt install antiword`.
- Optional: Docker and Docker Compose.

### Local (virtual environment)

```bash
git clone https://github.com/chapmanmong/tts.git
cd tts
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app:app --reload
```

Open http://localhost:8000. The server serves the frontend from `static/` and writes generated audio to `cache/`.

### Docker

```bash
docker compose up --build
```

Or without Compose:

```bash
docker build -t tts-image .
docker run -p 8000:8000 -v "$(pwd)/cache:/app/cache" tts-image
```

Synthesis calls Microsoft Edge's online TTS service through `edge-tts`, so an internet connection is required even for local development.

## Project layout

- `app.py` — FastAPI app: document extraction, chunked synthesis, cache, and JSON API.
- `static/` — frontend (`index.html`, `app.js`, `style.css`); plain HTML/CSS/JS with no build step.
- `docs/` — screenshots and images used in the README.
- `Dockerfile`, `docker-compose.yml` — container packaging.

## Code style

- Match the style of the surrounding code and keep diffs focused; avoid unrelated reformatting.
- Keep the frontend dependency-free (no bundler or framework) unless there is a clear reason to change that.
- Update the README or `.env.example` when you change configuration, the API, or user-visible behavior.
- Never commit secrets or a populated `.env` file.

## Tests

Automated tests and CI are being added in #15. Once the test suite is in place, run it from the repository root with:

```bash
pytest
```

Until then, verify your change manually:

1. Start the server with `uvicorn app:app --reload`.
2. Load http://localhost:8000 and exercise the UI flow you changed.
3. Check the API directly, for example:

   ```bash
   curl -s http://localhost:8000/v1/voices
   curl -s -X POST http://localhost:8000/v1/tts \
     -H 'Content-Type: application/json' \
     -d '{"text": "Hello from Local TTS", "voice": "en-US-AriaNeural"}'
   ```

Include what you ran and what you saw in the pull request description.

## Submitting a pull request

1. Fork the repository and create a branch from `main`, for example `fix/upload-help-text` or `feat/openai-speech-endpoint`.
2. Make one logical change per pull request. Split large work or refactors into separate PRs.
3. Add or update tests and docs for your change.
4. Fill in the pull request template, including the related issue and how you tested it. Include a screenshot or short recording for visible UI changes.
5. Keep the branch up to date and make sure any required checks pass.

A maintainer will review as time permits. Address review comments with follow-up commits; there is no need to force-push unless asked.

## Reporting bugs and requesting features

Use the issue templates when opening a new issue. Include steps to reproduce, expected vs. actual behavior, and your environment for bugs.

## Security issues

Do not report vulnerabilities in a public issue. Follow [SECURITY.md](SECURITY.md) to report them privately.
