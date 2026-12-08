import random
import time
import os
import grpc

import telemetry_pb2 as pb
import telemetry_pb2_grpc as pb_grpc

SERVER = os.getenv("GRPC_ADDR", "localhost:50051")
DELAY_SECONDS = 0.5


def now_ms() -> int:
    return int(time.time() * 1000)


def normal(patient_id: str) -> pb.Vitals:
    return pb.Vitals(
        patient_id=patient_id,
        heart_rate=random.randint(68, 88),
        spo2=random.randint(96, 99),
        temperature=round(random.uniform(36.5, 37.2), 1),
        fall_detected=False,
        timestamp=now_ms(),
    )


def critical(patient_id: str, heart_rate=75, spo2=97,
             temperature=36.8, fall=False) -> pb.Vitals:
    return pb.Vitals(
        patient_id=patient_id,
        heart_rate=heart_rate,
        spo2=spo2,
        temperature=temperature,
        fall_detected=fall,
        timestamp=now_ms(),
    )


def scenario():
    """Scénario : constantes normales, puis crises, puis retour au calme."""
    print(">>> Phase 1 : constantes normales (P001, P002)")
    for _ in range(5):
        yield normal("P001")
        time.sleep(DELAY_SECONDS)
        yield normal("P002")
        time.sleep(DELAY_SECONDS)

    print(">>> Phase 2 : tachycardie + désaturation pour P001")
    yield critical("P001", heart_rate=158, spo2=86)
    time.sleep(DELAY_SECONDS)

    print(">>> Phase 3 : même crise répétée (doit être ignorée : cooldown)")
    yield critical("P001", heart_rate=162, spo2=85)
    time.sleep(DELAY_SECONDS)

    print(">>> Phase 4 : chute détectée pour P003")
    yield critical("P003", fall=True)
    time.sleep(DELAY_SECONDS)

    print(">>> Phase 5 : forte fièvre pour P002")
    yield critical("P002", temperature=40.1)
    time.sleep(DELAY_SECONDS)

    print(">>> Phase 6 : retour à la normale pour P001")
    for _ in range(3):
        yield normal("P001")
        time.sleep(DELAY_SECONDS)


def main():
    with grpc.insecure_channel(SERVER) as channel:
        stub = pb_grpc.TelemetryServiceStub(channel)
        print(f"Connexion à {SERVER}...")
        summary = stub.StreamVitals(scenario())
        print(f"\nRésumé : {summary.received_count} mesures envoyées, "
              f"{summary.alert_count} alertes déclenchées")


if __name__ == "__main__":
    main()