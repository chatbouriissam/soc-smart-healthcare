import queue
import threading
import time
import uuid
from concurrent import futures

import grpc

import telemetry_pb2 as pb
import telemetry_pb2_grpc as pb_grpc

PORT = 50051

# Mêmes seuils que docs/patients.json
HEART_RATE_MAX = 140
HEART_RATE_MIN = 40
SPO2_MIN = 90
TEMPERATURE_MAX = 39.5

# Évite de re-déclencher la même alerte en boucle pour un même patient
COOLDOWN_SECONDS = 30


def now_ms() -> int:
    return int(time.time() * 1000)


class AlertBus:
    """Distribue chaque alerte à tous les abonnés concernés."""

    def __init__(self):
        self._subscribers = []
        self._lock = threading.Lock()

    def subscribe(self, patient_id: str):
        entry = (patient_id, queue.Queue())
        with self._lock:
            self._subscribers.append(entry)
        return entry

    def unsubscribe(self, entry):
        with self._lock:
            if entry in self._subscribers:
                self._subscribers.remove(entry)

    def publish(self, alert):
        with self._lock:
            subscribers = list(self._subscribers)
        for patient_id, q in subscribers:
            if not patient_id or patient_id == alert.patient_id:
                q.put(alert)


def detect(vitals):
    """Retourne la liste des anomalies : (type, sévérité, message)."""
    found = []
    if vitals.heart_rate > HEART_RATE_MAX:
        found.append(("TACHYCARDIE", pb.CRITICAL,
                      f"Fréquence cardiaque élevée : {vitals.heart_rate} bpm"))
    elif 0 < vitals.heart_rate < HEART_RATE_MIN:
        found.append(("BRADYCARDIE", pb.CRITICAL,
                      f"Fréquence cardiaque basse : {vitals.heart_rate} bpm"))
    if 0 < vitals.spo2 < SPO2_MIN:
        found.append(("DETRESSE_RESPIRATOIRE", pb.CRITICAL,
                      f"Saturation en oxygène basse : {vitals.spo2} %"))
    if vitals.temperature > TEMPERATURE_MAX:
        found.append(("FIEVRE", pb.WARNING,
                      f"Température élevée : {vitals.temperature:.1f} °C"))
    if vitals.fall_detected:
        found.append(("CHUTE", pb.CRITICAL, "Chute détectée"))
    return found


class TelemetryService(pb_grpc.TelemetryServiceServicer):
    def __init__(self):
        self.bus = AlertBus()
        self._last_alert = {}  # (patient_id, type) -> timestamp

    def _in_cooldown(self, patient_id, alert_type) -> bool:
        key = (patient_id, alert_type)
        now = time.time()
        if now - self._last_alert.get(key, 0) < COOLDOWN_SECONDS:
            return True
        self._last_alert[key] = now
        return False

    def StreamVitals(self, request_iterator, context):
        received = 0
        alerts = 0
        for vitals in request_iterator:
            received += 1
            print(f"[VITALS] {vitals.patient_id} FC={vitals.heart_rate} "
                  f"SpO2={vitals.spo2} T={vitals.temperature:.1f} "
                  f"chute={vitals.fall_detected}", flush=True)

            for alert_type, severity, message in detect(vitals):
                if self._in_cooldown(vitals.patient_id, alert_type):
                    continue
                alert = pb.Alert(
                    alert_id=str(uuid.uuid4()),
                    patient_id=vitals.patient_id,
                    severity=severity,
                    type=alert_type,
                    message=message,
                    vitals=vitals,
                    created_at=now_ms(),
                )
                alerts += 1
                print(f"[ALERT] {pb.Severity.Name(severity)} "
                      f"{alert_type} patient={vitals.patient_id} : {message}",
                      flush=True)
                self.bus.publish(alert)

        print(f"[STREAM] terminé : {received} mesures, {alerts} alertes",
              flush=True)
        return pb.StreamSummary(received_count=received, alert_count=alerts)

    def SubscribeAlerts(self, request, context):
        entry = self.bus.subscribe(request.patient_id)
        target = request.patient_id or "tous les patients"
        print(f"[SUBSCRIBE] nouvel abonné : {target}", flush=True)
        try:
            while context.is_active():
                try:
                    yield entry[1].get(timeout=1)
                except queue.Empty:
                    continue
        finally:
            self.bus.unsubscribe(entry)
            print(f"[SUBSCRIBE] abonné parti : {target}", flush=True)


def serve():
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    pb_grpc.add_TelemetryServiceServicer_to_server(TelemetryService(), server)
    server.add_insecure_port(f"[::]:{PORT}")
    server.start()
    print(f"Serveur gRPC de télémétrie démarré sur le port {PORT}", flush=True)
    try:
        server.wait_for_termination()
    except KeyboardInterrupt:
        print("Arrêt du serveur...")
        server.stop(0)


if __name__ == "__main__":
    serve()