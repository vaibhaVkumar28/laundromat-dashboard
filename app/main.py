"""FastAPI app: REST API for the dashboard + serves the mobile web app from /static."""
import base64
import pathlib
import secrets
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config
from .engine import Engine
from .ingest import Simulator, start_mqtt
from .ml import FEATURES

engine = None
simulator = None


@asynccontextmanager
async def lifespan(app):
    global engine, simulator
    engine = Engine()
    if config.MQTT_HOST:
        start_mqtt(engine)
        print("MQTT ingest enabled:", config.MQTT_HOST)
    if config.SIMULATE:
        simulator = Simulator(engine)
        threading.Thread(target=simulator.run, daemon=True).start()
        print("Simulator enabled")
    yield
    if simulator:
        simulator.stop.set()


app = FastAPI(title="Laundromat predictive maintenance", lifespan=lifespan)

OPEN_PATHS = ("/api/health", "/api/ingest/")


@app.middleware("http")
async def basic_auth(request: Request, call_next):
    if config.APP_PASSWORD and not request.url.path.startswith(OPEN_PATHS):
        ok = False
        auth = request.headers.get("authorization", "")
        if auth.startswith("Basic "):
            try:
                user, _, pw = base64.b64decode(auth[6:]).decode().partition(":")
                ok = secrets.compare_digest(pw, config.APP_PASSWORD)
            except Exception:
                ok = False
        if not ok:
            return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="dashboard"'})
    return await call_next(request)


class Reading(BaseModel):
    temp_c: float
    vib_g: float
    current_a: float


class ServiceIn(BaseModel):
    work: str = Field(min_length=1, max_length=200)
    technician: str = Field(default="", max_length=80)
    note: str = Field(default="", max_length=500)


class FaultIn(BaseModel):
    machine_id: str
    feature: str = "vib_g"


def _machine_or_404(mid):
    if mid not in engine.machines:
        raise HTTPException(404, "unknown machine")


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/overview")
def overview():
    return engine.overview()


@app.get("/api/machines/{mid}")
def machine(mid: str, minutes: int = 30):
    d = engine.machine_detail(mid, max(1, min(minutes, 240)))
    if d is None:
        raise HTTPException(404, "unknown machine")
    return d


@app.post("/api/machines/{mid}/retrain")
def retrain(mid: str):
    _machine_or_404(mid)
    engine.retrain(mid)
    return {"ok": True}


@app.get("/api/predictions")
def predictions():
    return engine.predictions()


@app.get("/api/alerts")
def alerts(status: str = "open"):
    return engine.alerts(status)


@app.post("/api/alerts/{alert_id}/ack")
def ack(alert_id: int):
    engine.ack_alert(alert_id)
    return {"ok": True}


@app.get("/api/service/{mid}")
def service(mid: str):
    _machine_or_404(mid)
    return {"machine": engine.machine_detail(mid, 1), "records": engine.service_records(mid)}


@app.post("/api/service/{mid}")
def add_service(mid: str, body: ServiceIn):
    _machine_or_404(mid)
    engine.add_service(mid, body.work.strip(), body.technician.strip(), body.note.strip())
    return {"ok": True}


@app.post("/api/ingest/{mid}")
def ingest(mid: str, body: Reading, x_ingest_key: str = Header(default="")):
    """HTTP fallback for the ESP32 when MQTT port 8883 is blocked on the network."""
    if not config.INGEST_KEY or not secrets.compare_digest(x_ingest_key, config.INGEST_KEY):
        raise HTTPException(401, "bad ingest key")
    r = engine.process(mid, body.model_dump())
    return {"ok": True, "score": r["score"]}


@app.post("/api/simulate/fault")
def simulate_fault(body: FaultIn):
    if not simulator:
        raise HTTPException(400, "simulator is off (set SIMULATE=1)")
    if body.feature not in FEATURES:
        raise HTTPException(400, f"feature must be one of {FEATURES}")
    _machine_or_404(body.machine_id)
    simulator.inject(body.machine_id, body.feature)
    return {"ok": True}


@app.get("/api/config")
def client_config():
    return {"simulate": config.SIMULATE, "threshold": config.ALERT_THRESHOLD, "machines": engine.machines}


app.mount("/", StaticFiles(directory=pathlib.Path(__file__).parent.parent / "static", html=True), name="static")
