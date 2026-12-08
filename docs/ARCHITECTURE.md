# Architecture de la plateforme Smart Healthcare
 
Les diagrammes ci-dessous sont écrits en Mermaid : GitHub et VS Code (avec l'extension Markdown Preview Mermaid Support) les affichent directement.
 
## 1. Architecture microservices
 
```mermaid
flowchart LR
    subgraph Navigateur
        WEB["Client web<br/>HTML, CSS, JS<br/>nginx :3000"]
    end
 
    subgraph Reseau_Docker["Réseau interne Docker"]
        GW["API Gateway<br/>FastAPI :9000<br/>JWT, rôles, traduction"]
        ORCH["Orchestrateur<br/>FastAPI :8005"]
        SOAP["Assurance CNAM<br/>SOAP :8001"]
        REST["Portail patient<br/>REST :8002"]
        GQL["Tableau de bord<br/>GraphQL :8003"]
        GRPC["Télémétrie<br/>gRPC :50051"]
    end
 
    IOT["Simulateur IoT<br/>script"]
 
    WEB -->|"HTTP JSON + jeton JWT"| GW
    WEB -.->|"SSE : alertes en direct"| GW
    GW -->|"proxy REST"| REST
    GW -->|"proxy GraphQL"| GQL
    GW -->|"proxy REST"| ORCH
    GW -->|"traduction JSON vers SOAP"| SOAP
    GW -->|"traduction JSON vers gRPC"| GRPC
 
    IOT -->|"StreamVitals"| GRPC
    GRPC -->|"SubscribeAlerts<br/>flux d'alertes"| ORCH
    ORCH -->|"SOAP"| SOAP
    ORCH -->|"REST"| REST
    ORCH -->|"GraphQL"| GQL
```
 
Points à retenir :
 
- Le client web ne parle **qu'à la Gateway**. Un navigateur ne sait pas appeler SOAP ni gRPC : la Gateway traduit ces deux protocoles en JSON.
- Dans Docker, seuls la Gateway (9000) et le client web (3000) sont exposés à la machine hôte.
- Les alertes arrivent au navigateur en temps réel par **Server-Sent Events**, relayées depuis le flux gRPC.
 
## 2. Séquence du workflow de prise en charge d'une alerte
 
```mermaid
sequenceDiagram
    autonumber
    participant IOT as Capteur IoT
    participant TEL as Télémétrie (gRPC)
    participant ORCH as Orchestrateur
    participant SOAP as Assurance (SOAP)
    participant REST as Portail (REST)
    participant GQL as Tableau de bord (GraphQL)
    participant GW as Gateway
    participant MED as Médecin (client web)
 
    MED->>GW: Ouvre le flux SSE des alertes (jeton JWT)
    GW->>TEL: SubscribeAlerts
 
    IOT->>TEL: StreamVitals (constantes du patient)
    Note over TEL: Seuil critique ? Délai de 30 s par patient et type d'alerte
    TEL-->>ORCH: Alert (flux serveur)
    TEL-->>GW: Alert (flux serveur)
    GW-->>MED: Événement SSE "alert"
 
    ORCH->>SOAP: verifierDroitsCNAM(patientId)
    SOAP-->>ORCH: Droits valides, ou SOAP Fault DROITS_EXPIRES
    ORCH->>SOAP: consulterHistorique(patientId)
    SOAP-->>ORCH: Feuilles de soins certifiées
 
    ORCH->>REST: POST /api/appointments/emergency
    REST-->>ORCH: Créneau d'urgence réservé
    opt Gravité CRITICAL
        ORCH->>REST: POST /api/ambulances/dispatch
        REST-->>ORCH: Ambulance envoyée
    end
 
    ORCH->>GQL: recordAlert (idempotent)
    ORCH->>GQL: Fiche patient consolidée
    GQL-->>ORCH: Profil, constantes, alertes, traitement
    Note over ORCH: Statut final : COMPLETED, NON_COUVERT ou DEGRADED
 
    MED->>GW: Consulte la fiche et les interventions
    GW->>GQL: Requête GraphQL unique
    GQL-->>GW: Fiche patient
    GW-->>MED: JSON
```
 
### Règles de décision de l'orchestrateur
 
| Situation | Comportement | Statut |
|---|---|---|
| Tout répond | enchaînement complet | `COMPLETED` |
| Droits CNAM expirés (par exemple P005) | l'urgence est quand même prise en charge | `NON_COUVERT` |
| Un service est injoignable | le workflow continue avec les étapes disponibles | `DEGRADED` |
| Alerte de gravité `CRITICAL` | une ambulance est envoyée en plus du créneau d'urgence | |
| Même alerte répétée en moins de 30 s | ignorée par le service de télémétrie | |
| Coupure du flux gRPC | l'orchestrateur se réabonne automatiquement | |
 
## 3. Authentification et contrôle d'accès
 
```mermaid
sequenceDiagram
    participant U as Utilisateur
    participant WEB as Client web
    participant GW as Gateway
    participant SVC as Service métier
 
    U->>WEB: Identifiant et mot de passe
    WEB->>GW: POST /api/auth/login
    GW-->>WEB: Jeton JWT (rôle, patientId, expiration)
    WEB->>GW: Requête + en-tête Authorization: Bearer
    Note over GW: Jeton valide ? Rôle autorisé ?<br/>Patient : uniquement son dossier
    alt Autorisé
        GW->>SVC: Appel du service
        SVC-->>GW: Réponse
        GW-->>WEB: Réponse JSON
    else Refusé
        GW-->>WEB: 401 (jeton absent, invalide ou expiré) ou 403 (rôle ou dossier interdit)
    end
```
 
## 4. Déploiement
 
Le fichier `docker-compose.yml` décrit 7 conteneurs permanents et un conteneur de simulation lancé à la demande. L'ordre de démarrage est piloté par des health checks :
 
1. `telemetry-grpc`, `insurance-soap`, `portal-rest`, `dashboard-graphql`
2. `orchestrator` (dépend des quatre précédents)
3. `gateway` (dépend des cinq précédents)
4. `web-client` (dépend de la Gateway)
5. `iot-simulator` (profil `simulation`, dépend de `telemetry-grpc`)
 
Les adresses entre services passent par des variables d'environnement (`GRPC_ADDR`, `SOAP_WSDL`, `REST_URL`, `GRAPHQL_URL`, `ORCH_URL`, `SOAP_HEALTH_URL`) qui pointent vers les noms de services Docker ; le secret JWT se règle avec `JWT_SECRET`.
 