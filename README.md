# SOC - Plateforme Smart Healthcare

Plateforme orientée services (gRPC, SOAP, REST, GraphQL) pour la télésurveillance médicale à domicile, la prise en charge automatisée d'alertes et le portail patient/médecin/administrateur.

## Architecture des services

| Service | Technologie | Port | Dossier |
| --- | --- | --- | --- |
| Télémétrie IoT | gRPC (`TelemetryService`) | `50051` | [telemetry-grpc/](telemetry-grpc/server.py) |
| Assurance CNAM | SOAP / WSDL (`FastAPI` + `lxml`) | `8001` | [insurance-soap/](insurance-soap/server.py) |
| Portail Patient & Urgences | REST (`FastAPI`) | `8002` | [portal-rest/](portal-rest/server.py) |
| Tableau de bord médical | GraphQL (`Apollo Server`) | `8003` | [dashboard-graphql/](dashboard-graphql/index.js) |
| Orchestrateur d'alertes | `FastAPI` + client gRPC/SOAP/REST/GraphQL | `8005` | [orchestrator/](orchestrator/server.py) |
| API Gateway & Auth JWT | `FastAPI` + `PyJWT` + SSE | `9000` | [gateway/](gateway/server.py) |
| Client Web | HTML / CSS / JS (`http.server`) | `3000` | [web-client/](web-client/index.html) |
| Simulateur de capteurs | Client gRPC streaming | — | [iot-simulator/](iot-simulator/simulator.py) |

## Démarrage rapide (Windows)

1. Lancer tous les services :
   ```bat
   start_all.bat
   ```
2. Ouvrir le client web : http://127.0.0.1:3000
3. (Optionnel) Lancer le simulateur IoT dans un autre terminal :
   ```bat
   cd iot-simulator && ..\telemetry-grpc\venv\Scripts\python.exe simulator.py
   ```
4. Arrêter tous les services :
   ```bat
   stop_all.bat
   ```

## Comptes de démonstration (JWT)

- **Patient** : `p001` .. `p005` / `patient123` (accès limité à son propre dossier)
- **Médecin** : `medecin` / `medecin123` (dossier patient GraphQL, CNAM SOAP, alertes SSE, interventions, ambulances)
- **Administrateur** : `admin` / `admin123` (santé des services, simulation de constantes, alertes SSE)

## Tests

Avec les services démarrés :

```bat
gateway\venv\Scripts\python.exe gateway\test_gateway_v2.py
orchestrator\venv\Scripts\python.exe orchestrator\test_workflow.py
portal-rest\venv\Scripts\python.exe portal-rest\test_api.py
insurance-soap\venv\Scripts\python.exe insurance-soap\test_client.py
node dashboard-graphql\test_graphql.js
```
