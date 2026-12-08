import json
import os
import queue
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

import grpc
import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from zeep import Client
from zeep.exceptions import Fault
from zeep.helpers import serialize_object

import telemetry_pb2 as pb
import telemetry_pb2_grpc as pb_grpc
from auth import authorize, router as auth_router

GRPC_ADDR = os.getenv("GRPC_ADDR", "127.0.0.1:50051")
SOAP_WSDL = os.getenv("SOAP_WSDL", "http://127.0.0.1:8001/soap?wsdl")
REST_URL = os.getenv("REST_URL", "http://127.0.0.1:8002")
GRAPHQL_URL = os.getenv("GRAPHQL_URL", "http://127.0.0.1:8003")
ORCH_URL = os.getenv("ORCH_URL", "http://127.0.0.1:8005")
SOAP_HEALTH_URL = os.getenv("SOAP_HEALTH_URL", "http://127.0.0.1:8001/health")

app = FastAPI(
    title="API Gateway - Plateforme Smart Healthcare",
    description="Point d'entrée unique du client web : routage vers les "
                "microservices, traduction SOAP/gRPC vers JSON, "
                "authentification JWT et contrôle d'accès par rôle.",
    version="1.1.0",
    dependencies=[Depends(authorize)],
)
app.add_middleware(CORSMiddleware, allow_origins=["http://127.0.0.1:3000", "http://localhost:3000"],
                   allow_methods=["*"], allow_headers=["*"])
app.include_router(auth_router)


# ====================== Proxy HTTP (REST, GraphQL, orchestrateur) ======================

async def forward(request: Request, base: str, path: str) -> Response:
    body = await request.body()
    headers = {"Content-Type": "application/json"} if body else None
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            upstream = await client.request(
                request.method, f"{base}{path}",
                params=request.query_params, content=body or None,
                headers=headers)
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"Service injoignable ({type(exc).__name__})")
    return Response(content=upstream.content, status_code=upstream.status_code,
                    media_type=upstream.headers.get("content-type",
                                                    "application/json"))


METHODS = ["GET", "POST", "PUT", "DELETE"]


@app.api_route("/api/portal/{path:path}", methods=METHODS, tags=["Portail (REST)"])
async def portal(path: str, request: Request):
    return await forward(request, REST_URL, f"/api/{path}")


@app.api_route("/api/orchestrator/{path:path}", methods=METHODS,
               tags=["Orchestrateur"])
async def orchestrator(path: str, request: Request):
    return await forward(request, ORCH_URL, f"/api/{path}")


@app.post("/graphql", tags=["Tableau de bord (GraphQL)"])
async def graphql(request: Request):
    return await forward(request, GRAPHQL_URL, "/")


# ====================== Assurance : SOAP vers JSON ======================

_soap = {"client": None}
FAULT_STATUS = {
    "PATIENT_INCONNU": 404, "ACTE_INCONNU": 404, "MEDECIN_INCONNU": 404,
    "FEUILLE_INCONNUE": 404, "DROITS_EXPIRES": 403,
}


def soap_service():
    if _soap["client"] is None:
        _soap["client"] = Client(SOAP_WSDL)
    return _soap["client"].service


def fault_info(fault: Fault):
    code = None
    if fault.detail is not None:
        for el in fault.detail.iter():
            if isinstance(el.tag, str) and el.tag.endswith("}code"):
                code = el.text
    return code or "ERREUR_SOAP", str(fault.message)


def soap_call(operation: str, *args):
    try:
        return serialize_object(getattr(soap_service(), operation)(*args))
    except Fault as fault:
        code, message = fault_info(fault)
        raise HTTPException(FAULT_STATUS.get(code, 400),
                            {"code": code, "message": message})
    except Exception as exc:
        _soap["client"] = None  # forcer une nouvelle lecture du WSDL
        raise HTTPException(502, f"Service d'assurance injoignable "
                                 f"({type(exc).__name__})")


class FeuilleRequest(BaseModel):
    patientId: str
    doctorId: str
    codeActe: str


@app.get("/api/insurance/droits/{patient_id}", tags=["Assurance (SOAP)"])
def verifier_droits(patient_id: str, codeActe: Optional[str] = None):
    return soap_call("verifierDroitsCNAM", patient_id, codeActe)


@app.post("/api/insurance/feuilles", status_code=201, tags=["Assurance (SOAP)"])
def emettre_feuille(body: FeuilleRequest):
    result = soap_call("emettreFeuilleDeSoins", body.patientId,
                       body.doctorId, body.codeActe)
    return result["feuille"] if isinstance(result, dict) and "feuille" in result \
        else result


@app.get("/api/insurance/historique/{patient_id}", tags=["Assurance (SOAP)"])
def historique(patient_id: str):
    result = soap_call("consulterHistorique", patient_id)
    if isinstance(result, dict):
        return result.get("feuille") or []
    return result or []


@app.get("/api/insurance/comparaison", tags=["Assurance (SOAP)"])
def comparer(patientId: str, feuille1: str, feuille2: str):
    return soap_call("comparerGaranties", patientId, feuille1, feuille2)


# ====================== Télémétrie : gRPC vers JSON ======================

class VitalsRequest(BaseModel):
    patientId: str
    heartRate: int = Field(ge=0, le=300)
    spo2: int = Field(ge=0, le=100)
    temperature: float = Field(ge=20, le=45)
    fallDetected: bool = False


@app.post("/api/telemetry/vitals", tags=["Télémétrie (gRPC)"])
def send_vitals(body: VitalsRequest):
    """Envoie une mesure au service gRPC (simule un capteur depuis le web)."""
    vitals = pb.Vitals(
        patient_id=body.patientId, heart_rate=body.heartRate, spo2=body.spo2,
        temperature=body.temperature, fall_detected=body.fallDetected,
        timestamp=int(time.time() * 1000))
    try:
        with grpc.insecure_channel(GRPC_ADDR) as channel:
            stub = pb_grpc.TelemetryServiceStub(channel)
            summary = stub.StreamVitals(iter([vitals]), timeout=5)
    except grpc.RpcError as err:
        raise HTTPException(502, f"Service de télémétrie injoignable "
                                 f"({err.code().name})")
    return {"received": summary.received_count, "alerts": summary.alert_count}


def alert_to_dict(a) -> dict:
    return {
        "alertId": a.alert_id, "patientId": a.patient_id,
        "severity": pb.Severity.Name(a.severity), "type": a.type,
        "message": a.message, "createdAt": a.created_at,
        "vitals": {"heartRate": a.vitals.heart_rate, "spo2": a.vitals.spo2,
                   "temperature": a.vitals.temperature,
                   "fallDetected": a.vitals.fall_detected},
    }


def alert_events(patient_id: str):
    """Relaie le flux gRPC d'alertes vers le navigateur (Server-Sent Events)."""
    q = queue.Queue()
    channel = grpc.insecure_channel(GRPC_ADDR)
    call = pb_grpc.TelemetryServiceStub(channel).SubscribeAlerts(
        pb.SubscribeRequest(patient_id=patient_id))

    def reader():
        try:
            for alert in call:
                q.put(alert_to_dict(alert))
        except grpc.RpcError:
            pass
        finally:
            q.put(None)

    threading.Thread(target=reader, daemon=True).start()
    try:
        yield "retry: 3000\n: connecté\n\n"
        while True:
            try:
                item = q.get(timeout=15)
            except queue.Empty:
                yield ": keepalive\n\n"
                continue
            if item is None:
                break
            yield f"event: alert\ndata: {json.dumps(item)}\n\n"
    finally:
        call.cancel()
        channel.close()


@app.get("/api/telemetry/alerts/stream", tags=["Télémétrie (gRPC)"])
def alerts_stream(patientId: str = ""):
    return StreamingResponse(
        alert_events(patientId), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ====================== État de la plateforme ======================

def check_http(url: str, method="GET", body=None) -> dict:
    started = time.perf_counter()
    try:
        r = httpx.request(method, url, json=body, timeout=3)
        ok = r.status_code < 400
    except httpx.HTTPError:
        ok = False
    return {"status": "UP" if ok else "DOWN",
            "latencyMs": round((time.perf_counter() - started) * 1000)}


def check_grpc() -> dict:
    started = time.perf_counter()
    try:
        with grpc.insecure_channel(GRPC_ADDR) as channel:
            grpc.channel_ready_future(channel).result(timeout=2)
        ok = True
    except grpc.FutureTimeoutError:
        ok = False
    return {"status": "UP" if ok else "DOWN",
            "latencyMs": round((time.perf_counter() - started) * 1000)}


@app.get("/api/health", tags=["Technique"])
def platform_health():
    probes = {
        "telemetry-grpc": check_grpc,
        "insurance-soap": lambda: check_http(SOAP_HEALTH_URL),
        "portal-rest": lambda: check_http(f"{REST_URL}/health"),
        "dashboard-graphql": lambda: check_http(
            f"{GRAPHQL_URL}/", "POST", {"query": "{ __typename }"}),
        "orchestrator": lambda: check_http(f"{ORCH_URL}/health"),
    }
    with ThreadPoolExecutor(max_workers=len(probes)) as pool:
        futures = {name: pool.submit(probe) for name, probe in probes.items()}
        services = {name: f.result() for name, f in futures.items()}
    all_up = all(s["status"] == "UP" for s in services.values())
    return {"status": "UP" if all_up else "DEGRADED", "services": services}