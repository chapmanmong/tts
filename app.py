import asyncio, subprocess, tempfile, hashlib, os, html
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response, FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
import fitz
from docx import Document
from asyncio import create_subprocess_exec, subprocess, create_task, as_completed
import uuid

app = FastAPI(title="Local TTS API")

CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]
ANALYTICS_URL = os.getenv("ANALYTICS_URL", "").rstrip("/")
ANALYTICS_WEBSITE_ID = os.getenv("ANALYTICS_WEBSITE_ID", "")

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve frontend
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/")
async def index():
    page = (Path("static") / "index.html").read_text(encoding="utf-8")
    if ANALYTICS_URL and ANALYTICS_WEBSITE_ID:
        url = html.escape(ANALYTICS_URL, quote=True)
        site_id = html.escape(ANALYTICS_WEBSITE_ID, quote=True)
        tags = (
            f'<script defer src="{url}/script.js" data-website-id="{site_id}"></script>\n'
            f'<script defer src="{url}/recorder.js" data-website-id="{site_id}"></script>\n'
        )
        page = page.replace("</head>", tags + "</head>", 1)
    return HTMLResponse(page)

CACHE_DIR = Path(os.getenv("CACHE_DIR", "cache"))
CACHE_DIR.mkdir(exist_ok=True)

# In-memory task tracking with id and status.
tasks: dict[str, dict] = {}


@app.get("/v1/voices")
async def list_voices():
    """Return available Edge TTS voices."""
    import edge_tts
    all_voices = await edge_tts.list_voices()
    voices = [
        {
            "name": v["ShortName"],
            "locale": v["Locale"],
            "gender": v["Gender"],
            "description": v.get("FriendlyName", v["ShortName"]),
        }
        for v in all_voices
    ]
    return {"voices": voices}


@app.post("/v1/tts")
async def text_to_speech(request: Request, voice: str = "en-US-AriaNeural"):
    task_id = str(uuid.uuid4())

    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        body = await request.json()
        text = body.get("text")
        file = None

    elif "multipart/form-data" in content_type:
        form = await request.form()
        voice = form.get("voice", voice)
        text = form.get("text")
        file = form.get("file")

    if not text and file:
        print("File upload detected, parsing text...")
        tasks[task_id] = {"status": "parsing", "progress": 0}
        filename = file.filename.lower() or ""
        raw = await file.read()
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if ext == "pdf":
            doc = fitz.open(stream=raw, filetype="pdf")
            text = "\n".join(page.get_text() for page in doc)
            
        elif ext == "docx":
            import io
            doc = Document(io.BytesIO(raw))
            text = "\n".join(p.text for p in doc.paragraphs)

        elif ext == "txt":
            text = raw.decode("utf-8")

        elif ext == "doc":
            with tempfile.NamedTemporaryFile(suffix=".doc", delete=False) as tmp:
                tmp.write(raw)
                tmp_path = Path(tmp.name)
                proc = await create_subprocess_exec(
                    "antiword", str(tmp_path),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                stdout, stderr = await proc.communicate()
                if proc.returncode != 0:
                    raise HTTPException(400, f"Failed to parse .doc: {stderr.decode()}")
                text = stdout.decode()

        else:
            raise HTTPException(
                status_code=400,
                detail="Unsupported file type. Only PDF, DOCX and TXT are supported.",
            )
        
        print("parsing complete, text length:", len(text))

    # Cache check — hash text + voice
    cache_key = hashlib.sha256(f"{voice}:{text}".encode()).hexdigest()
    cache_file = CACHE_DIR / f"{cache_key}.mp3"
    if cache_file.exists():
        tasks[task_id] = {"status": "done", "progress": 100, "file": str(cache_file)}
        return {"task_id": task_id, "status": "done"}

    # Conversion begins after this
    tasks[task_id] = {"status": "queued", "progress": 0}
    create_task(process_tts(task_id, text, voice, cache_file))
    return {"task_id": task_id, "status": "queued"}

# route for checking task status
@app.get("/v1/tts/status/{task_id}")
def get_task_status(task_id: str):
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task

# route for retrieving the generated audio file
@app.get("/v1/tts/file/{task_id}")
def get_tts_file(task_id: str):
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task["status"] != "done":
        raise HTTPException(status_code=400, detail="Task not completed yet")
    file_path = Path(task["file"])
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    
    print(f"Serving file for task {task_id}: {file_path}")
    return Response(
        content=file_path.read_bytes(),
        media_type="audio/mpeg",
        headers={"Content-Disposition": 'attachment; filename="output.mp3"'},
    )


CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "500"))        # words per chunk
MAX_CONCURRENT = int(os.getenv("MAX_CONCURRENT", "5"))  # max parallel requests to Edge TTS


async def process_tts(task_id: str, text: str, voice: str, cache_file: Path):
    mp3_file = cache_file.with_suffix(".mp3.tmp")
    try:
        import edge_tts

        words = text.split()
        total_chunks = max(1, (len(words) + CHUNK_SIZE - 1) // CHUNK_SIZE)
        tasks[task_id] = {"status": "synthesizing", "progress": 10, "chunk": 0, "total_chunks": total_chunks}

        print(f"[{task_id[:8]}] Synthesizing {len(words)} words in {total_chunks} chunks, voice={voice}")

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            sem = asyncio.Semaphore(MAX_CONCURRENT)

            async def synthesize_one(i: int) -> None:
                chunk_text = " ".join(words[i * CHUNK_SIZE:(i + 1) * CHUNK_SIZE])
                chunk_file = tmp / f"chunk_{i:04d}.mp3"
                async with sem:
                    communicate = edge_tts.Communicate(chunk_text, voice=voice)
                    await communicate.save(str(chunk_file))

            # Fire off all chunks concurrently, update progress as each finishes
            tasks_list = [asyncio.create_task(synthesize_one(i)) for i in range(total_chunks)]
            done = 0
            next_log = 5
            for task in as_completed(tasks_list):
                await task
                done += 1
                pct = 10 + int(85 * done / total_chunks)
                tasks[task_id].update({"progress": pct, "chunk": done, "total_chunks": total_chunks})
                log_pct = int(100 * done / total_chunks)
                if log_pct >= next_log:
                    print(f"[{task_id[:8]}]  {log_pct}%  ({done}/{total_chunks} chunks)")
                    next_log += 5

            # Concatenate all chunks — MP3s are self-framing, simple cat works
            print(f"[{task_id[:8]}] Concatenating {total_chunks} chunks with cat...")
            tasks[task_id].update({"status": "concatenating", "progress": 96})
            chunk_files = sorted(tmp.glob("chunk_*.mp3"))
            proc = await create_subprocess_exec(
                "cat", *[str(f) for f in chunk_files],
                stdout=open(mp3_file, "wb"), stderr=subprocess.PIPE,
            )
            _, stderr = await proc.communicate()
            if proc.returncode != 0:
                print(f"[{task_id[:8]}] Concat failed: {stderr.decode()[:200]}")
                tasks[task_id] = {"status": "error", "progress": 0, "error": f"Concat error: {stderr.decode()}"}
                return

        mp3_file.rename(cache_file)
        tasks[task_id] = {"status": "done", "progress": 100, "file": str(cache_file)}
        print(f"[{task_id[:8]}] Done → {cache_file.name} ({cache_file.stat().st_size / 1e6:.1f} MB)")

    except Exception as e:
        print(f"[{task_id[:8]}] Error: {e}")
        tasks[task_id].update({"status": "error", "progress": 0, "error": str(e)})
        if mp3_file.exists():
            mp3_file.unlink()