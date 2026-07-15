import subprocess, tempfile, hashlib
from pathlib import Path
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import Response

app = FastAPI(title="Local TTS API")

VOICES_DIR = Path("voices")
CACHE_DIR = Path("cache")
CACHE_DIR.mkdir(exist_ok=True)


@app.get("/v1/voices")
def list_voices():
    """Return available voice models."""
    voices = sorted(set(f.stem for f in VOICES_DIR.glob("*.onnx")))
    return {"voices": voices}


@app.post("/v1/tts")
def text_to_speech(
    text: str = Query(..., description="Text to speak"),
    voice: str = Query("en_US-amy-medium", description="Voice model name"),
):
    # Validate voice
    model_path = VOICES_DIR / f"{voice}.onnx"
    config_path = model_path.with_suffix(".onnx.json")
    if not model_path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"Voice model '{voice}' not found. GET /v1/voices for available voices.",
        )

    # Cache check — hash text + voice
    cache_key = hashlib.sha256(f"{voice}:{text}".encode()).hexdigest()
    cache_file = CACHE_DIR / f"{cache_key}.mp3"
    if cache_file.exists():
        return Response(content=cache_file.read_bytes(), media_type="audio/mpeg")

    # Everything inside the tempdir so cleanup works
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)

        # Write text to a temp file — Piper reads from file, not stdin
        input_file = tmp / "input.txt"
        input_file.write_text(text)

        wav_file = tmp / "output.wav"
        mp3_file = tmp / "output.mp3"

        # Run Piper
        proc = subprocess.run(
            [
                "piper",
                "--model", str(model_path),
                "--config", str(config_path),
                "--input-file", str(input_file),
                "--output-file", str(wav_file),
            ],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise HTTPException(
                status_code=500,
                detail=f"Piper error: {proc.stderr}",
            )

        # Convert WAV to MP3
        proc = subprocess.run(
            [
                "ffmpeg", "-y",
                "-i", str(wav_file),
                "-codec:a", "libmp3lame",
                "-q:a", "2",
                str(mp3_file),
            ],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise HTTPException(
                status_code=500,
                detail=f"FFmpeg error: {proc.stderr}",
            )

        data = mp3_file.read_bytes()

    # Cache the result
    cache_file.write_bytes(data)
    return Response(content=data, media_type="audio/mpeg")
