import grpc

import telemetry_pb2 as pb
import telemetry_pb2_grpc as pb_grpc

SERVER = "localhost:50051"


def main():
    with grpc.insecure_channel(SERVER) as channel:
        stub = pb_grpc.TelemetryServiceStub(channel)
        print("En attente d'alertes (Ctrl+C pour quitter)...", flush=True)
        try:
            # patient_id vide = toutes les alertes
            for alert in stub.SubscribeAlerts(pb.SubscribeRequest(patient_id="")):
                print(f"[{pb.Severity.Name(alert.severity)}] {alert.type} "
                      f"patient={alert.patient_id} : {alert.message}",
                      flush=True)
        except KeyboardInterrupt:
            print("Arrêt de l'abonné.")


if __name__ == "__main__":
    main()