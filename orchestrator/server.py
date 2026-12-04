import datetime as dt
import os
import threading
import time
import uuid
from contextlib import asynccontextmanager
from typing import Optional

import grpc
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from zeep import Client
from zeep.exceptions import Fault
from zeep.helpers import serialize_object

import telemetry_pb2 as pb
import telemetry_pb2_grpc as pb_grpc

# Adresses des services (surchargeables par variables d'environnement pour Docker)
GRPC_ADDR = os.getenv("GRPC_ADDR", "localhost:50051")
SOAP_WSDL = os.getenv("SOAP_WSDL", "http://localhost:8001/soap?wsdl")
REST_URL = os.getenv("REST_URL", "http://localhost:8002")
GRAPHQL_URL = os.getenv("GRAPHQL_URL", "http://localhost:8003/")

HTTP_TIMEOUT = 5.0

INTERVENTIONS = []
HANDLED_ALERTS = set()
STATE_LOCK = threading.Lock()
WORKFLOW_LOCK = threading.Lock()   # un seul workflow à la fois
_soap_cache = {"client": None}
_listener = {"connected": False}


# ====================== Appels aux services ======================

def soap_service():
    if _soap_cache["client"] is None:
        _soap_cache["client"] = Client(SOAP_WSDL)
    return _soap_cache["client"].service


def fault_text(fault: Fault) -> str:
    code = None
    if fault.detail is not None:
        for el in fault.detail.iter():
            if isinstance(el.tag, str) and el.tag.endswith("}code"):
                code = el.text
    return f"[{code}] {fault.message}" if code else str(fault.message)


def rest_call(method: str, path: str, body=None):
    resp = httpx.request(method, REST_URL + path, json=body, timeout=HTTP_TIMEOUT)
    if resp.status_code >= 400:
        raise RuntimeError(f"REST {resp.status_code} : {resp.text[:200]}")
    return resp.json()


def graphql_call(query: str, variables=None):
    resp = httpx.post(GRAPHQL_URL, json={"query": query, "variables": variables or {}},
                      timeout=HTTP_TIMEOUT)
    payload = resp.json()
    if payload.get("errors"):
        raise RuntimeError(f"GraphQL : {payload['errors'][0]['message']}")
    return payload["data"]


RECORD_VITALS = """
mutation($i: VitalsInput!) { recordVitals(input: $i) { heartRate } }
"""

RECORD_ALERT = """
mutation($i: AlertInput!) { recordAlert(input: $i) { id } }
"""

PATIENT_SHEET = """
query($id: ID!) {
  patient(id: $id) {
    id fullName age gender department pathology riskLevel
    insurance { regime coverageRate active validUntil }
    currentTreatment { drug dose frequency }
    latestVitals { heartRate spo2 temperature fallDetected timestamp }
    recentAlerts(limit: 3) { id type severity message acknowledged createdAt }
    careSummary { total lastEventDate byKind { kind count } }
  }
}
"""


# ====================== Le workflow ======================

def run_step(steps: list, name: str, service: str, func):
    """Exécute une étape, mesure sa durée, et n'interrompt jamais le workflow."""
    started = time.perf_counter()
    entry = {"step": name, "service": service, "status": "OK", "detail": ""}
    result = None
    try:
        result, entry["detail"] = func()
    except Fault as fault:
        entry["status"], entry["detail"] = "ERROR", fault_text(fault)
    except Exception as exc:
        entry["status"], entry["detail"] = "ERROR", f"{type(exc).__name__} : {exc}"
    entry["durationMs"] = round((time.perf_counter() - started) * 1000)
    steps.append(entry)
    print(f"[WORKFLOW] {name} ({service}) -> {entry['status']} {entry['detail']}",
          flush=True)
    return result


def handle_alert(alert: dict) -> Optional[dict]:
    """Prise en charge automatisée d'une alerte médicale à domicile."""
    with STATE_LOCK:
        if alert["alertId"] in HANDLED_ALERTS:
            return None
        HANDLED_ALERTS.add(alert["alertId"])

    with WORKFLOW_LOCK:
        patient_id = alert["patientId"]
        critical = alert["severity"] == "CRITICAL"
        steps = []
        received_at = dt.datetime.now().isoformat(timespec="seconds")
        print(f"\n[WORKFLOW] === Alerte {alert['type']} patient={patient_id} "
              f"({alert['severity']})", flush=True)

        # --- Étape 1 : SOAP, droits d'assurance
        def check_rights():
            r = serialize_object(soap_service().verifierDroitsCNAM(patient_id))
            return r, f"{r['regime']} - " + (
                f"droits ouverts ({r['tauxCouverture']} %)"
                if r["droitsValides"] else r["motif"])

        coverage = run_step(steps, "Vérification des droits CNAM", "SOAP", check_rights)

        # --- Étape 2 : SOAP, historique certifié
        def history():
            r = serialize_object(soap_service().consulterHistorique(patient_id))
            # zeep renvoie une liste directement quand il y a plusieurs feuilles
            if isinstance(r, dict):
                rows = r.get("feuille") or []
            else:
                rows = r or []
            return rows, f"{len(rows)} feuille(s) de soins certifiée(s)"

        sheets = run_step(steps, "Consultation de l'historique certifié", "SOAP", history)

        # --- Étape 3 : REST, créneau d'urgence
        def emergency_slot():
            r = rest_call("POST", "/api/appointments/emergency", {
                "patientId": patient_id,
                "reason": f"{alert['type']} - {alert['message']}",
                "alertId": alert["alertId"],
            })
            return r, f"{r['id']} avec {r['doctorName']} à {r['time']}"

        appointment = run_step(steps, "Réservation du créneau d'urgence", "REST",
                               emergency_slot)

        # --- Étape 4 : REST, ambulance (alertes critiques uniquement)
        ambulance = None
        if critical:
            def dispatch():
                r = rest_call("POST", "/api/ambulances/dispatch", {
                    "patientId": patient_id, "alertId": alert["alertId"]})
                return r, f"{r['dispatchId']} - arrivée estimée {r['etaMinutes']} min"

            ambulance = run_step(steps, "Envoi d'une ambulance", "REST", dispatch)

        # --- Étape 5 : GraphQL, enregistrement dans le dossier médical
        def record():
            v = alert["vitals"]
            graphql_call(RECORD_VITALS, {"i": {
                "patientId": patient_id, "heartRate": v["heartRate"],
                "spo2": v["spo2"], "temperature": v["temperature"],
                "fallDetected": v["fallDetected"]}})
            graphql_call(RECORD_ALERT, {"i": {
                "id": alert["alertId"], "patientId": patient_id,
                "type": alert["type"], "severity": alert["severity"],
                "message": alert["message"]}})
            return True, "constantes et alerte enregistrées"

        run_step(steps, "Enregistrement des constantes et de l'alerte", "GraphQL", record)

        # --- Étape 6 : GraphQL, fiche d'intervention consolidée
        def sheet():
            data = graphql_call(PATIENT_SHEET, {"id": patient_id})
            return data["patient"], f"fiche de {data['patient']['fullName']}"

        patient_sheet = run_step(steps, "Consolidation de la fiche d'intervention",
                                 "GraphQL", sheet)

        # --- Synthèse
        if coverage is None:
            coverage_status = "INCONNUE"
        elif coverage["droitsValides"]:
            coverage_status = "COUVERT"
        else:
            coverage_status = "NON_COUVERT"

        failed = [s for s in steps if s["status"] == "ERROR"]
        with STATE_LOCK:
            number = len(INTERVENTIONS) + 1
        intervention = {
            "interventionId": f"INT-{number:04d}",
            "alertId": alert["alertId"],
            "patientId": patient_id,
            "alert": alert,
            "priority": "URGENTE" if critical else "NORMALE",
            "status": "COMPLETED" if not failed else "DEGRADED",
            "coverageStatus": coverage_status,
            "coverageNote": (
                "Urgence prise en charge ; facturation à régulariser"
                if coverage_status == "NON_COUVERT" else None),
            "certifiedSheetsCount": len(sheets) if sheets is not None else None,
            "appointment": appointment,
            "ambulance": ambulance,
            "patientSheet": patient_sheet,
            "steps": steps,
            "receivedAt": received_at,
            "completedAt": dt.datetime.now().isoformat(timespec="seconds"),
        }
        with STATE_LOCK:
            INTERVENTIONS.append(intervention)
        print(f"[WORKFLOW] === {intervention['interventionId']} "
              f"{intervention['status']} couverture={coverage_status}\n", flush=True)
        return intervention


# ====================== Écoute des alertes gRPC ======================

def alert_to_dict(a) -> dict:
    return {
        "alertId": a.alert_id,
        "patientId": a.patient_id,
        "severity": pb.Severity.Name(a.severity),
        "type": a.type,
        "message": a.message,
        "createdAt": a.created_at,
        "vitals": {
            "heartRate": a.vitals.heart_rate,
            "spo2": a.vitals.spo2,
            "temperature": a.vitals.temperature,
            "fallDetected": a.vitals.fall_detected,
        },
    }


def alert_listener():
    """S'abonne au flux d'alertes gRPC et se reconnecte automatiquement."""
    warned = False
    while True:
        try:
            with grpc.insecure_channel(GRPC_ADDR) as channel:
                stub = pb_grpc.TelemetryServiceStub(channel)
                stream = stub.SubscribeAlerts(pb.SubscribeRequest(patient_id=""))
                for a in stream:
                    if not _listener["connected"]:
                        _listener["connected"] = True
                        warned = False
                        print("[GRPC] abonné au flux d'alertes", flush=True)
                    alert = alert_to_dict(a)
                    if alert["severity"] == "INFO":
                        continue
                    try:
                        handle_alert(alert)
                    except Exception as exc:  # le listener ne doit jamais mourir
                        print(f"[WORKFLOW] erreur inattendue : {exc}", flush=True)
        except grpc.RpcError as err:
            _listener["connected"] = False
            if not warned:
                print(f"[GRPC] service de télémétrie injoignable "
                      f"({err.code().name}), nouvelle tentative toutes les 3 s",
                      flush=True)
                warned = True
        time.sleep(3)


# ====================== API HTTP ======================

@asynccontextmanager
async def lifespan(_app):
    threading.Thread(target=alert_listener, daemon=True).start()
    yield


app = FastAPI(
    title="Orchestrateur - prise en charge des alertes médicales",
    description="Enchaîne gRPC, SOAP, REST et GraphQL pour traiter une alerte à domicile.",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(CORSMiddleware, allow_origins=["*"],
                   allow_methods=["*"], allow_headers=["*"])


class TriggerRequest(BaseModel):
    patientId: str
    type: str = "TACHYCARDIE"
    severity: str = "CRITICAL"
    message: str = "Alerte déclenchée manuellement"
    heartRate: int = 150
    spo2: int = 94
    temperature: float = 37.0
    fallDetected: bool = False


@app.post("/api/workflow/trigger", tags=["Workflow"])
def trigger(body: TriggerRequest):
    """Déclenche le workflow sans passer par gRPC (utile pour tester)."""
    if body.severity not in ("WARNING", "CRITICAL"):
        raise HTTPException(422, "severity doit valoir WARNING ou CRITICAL")
    alert = {
        "alertId": str(uuid.uuid4()),
        "patientId": body.patientId,
        "severity": body.severity,
        "type": body.type,
        "message": body.message,
        "createdAt": int(time.time() * 1000),
        "vitals": {"heartRate": body.heartRate, "spo2": body.spo2,
                   "temperature": body.temperature,
                   "fallDetected": body.fallDetected},
    }
    return handle_alert(alert)


@app.get("/api/interventions", tags=["Workflow"])
def list_interventions():
    with STATE_LOCK:
        return list(reversed(INTERVENTIONS))


@app.get("/api/interventions/{intervention_id}", tags=["Workflow"])
def read_intervention(intervention_id: str):
    with STATE_LOCK:
        for item in INTERVENTIONS:
            if item["interventionId"] == intervention_id:
                return item
    raise HTTPException(404, f"Intervention inconnue : {intervention_id}")


@app.get("/health", tags=["Technique"])
def health():
    return {"status": "UP", "service": "orchestrator",
            "grpcConnected": _listener["connected"],
            "interventions": len(INTERVENTIONS)}