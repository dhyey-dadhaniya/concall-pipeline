"""Stage 4 (publish): web page, REST list and WebSocket live updates."""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

from . import config, db, pipeline

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("app")
clients = set()


async def broadcast(event):
    for ws in list(clients):
        try:
            await ws.send_json(event)
        except Exception:
            clients.discard(ws)  # that browser tab was closed


async def watcher():
    """Runs forever: check for filings, process them, sleep."""
    loop = asyncio.get_running_loop()

    def emit(event):  # called from the worker thread
        log.info(event.get("message") or "New summary ready")
        asyncio.run_coroutine_threadsafe(broadcast(event), loop)

    while True:
        try:
            # The pipeline is slow blocking code, so it runs outside the web server loop
            await asyncio.to_thread(pipeline.run_cycle, emit)
        except Exception:
            log.exception("Cycle failed")
        await asyncio.sleep(config.POLL_SECONDS)


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(watcher())
    yield
    task.cancel()


app = FastAPI(title="Concall Transcript Pipeline", lifespan=lifespan)


@app.get("/")
def home():
    return FileResponse(config.STATIC_DIR / "index.html")


@app.get("/api/summaries")
def summaries():
    return db.all_summaries()


@app.websocket("/ws")
async def websocket(ws: WebSocket):
    await ws.accept()
    clients.add(ws)
    try:
        while True:
            await ws.receive_text()  # keeps the connection open
    except WebSocketDisconnect:
        clients.discard(ws)
