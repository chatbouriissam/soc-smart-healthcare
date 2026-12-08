# Smart Healthcare : plateforme d'hôpital connecté et de suivi de santé à domicile

Projet de la matière **Service Oriented Computing** (3ème année cycle ingénieur en génie informatique, ENICarthage, 2026-2027).

La plateforme interconnecte quatre services qui utilisent chacun un protocole différent (SOAP, REST, GraphQL, gRPC). Un orchestrateur enchaîne ces services pour prendre en charge automatiquement une alerte médicale à domicile. Une API Gateway est l'unique point d'entrée du client web.

## Architecture

```
Client web (HTML/CSS/JS, nginx)  :3000
        |  HTTP + JSON, jeton JWT
        v
API Gateway (FastAPI)            :9000   authentification JWT, rôles, traduction SOAP/gRPC -> JSON, SSE
        |
        +--> Orchestrateur (FastAPI)  :8005   workflow de prise en charge d'une alerte
        |         |
        |         +--> SOAP     (assurance CNAM)       :8001
        |         +--> REST     (portail patient)      :8002
        |         +--> GraphQL  (tableau de bord)      :8003
        |         +--> gRPC     (télémétrie) <-- abonnement aux alertes
        |
        +--> SOAP, REST, GraphQL, gRPC (appels directs traduits par la Gateway)

Simulateur IoT (script) --gRPC--> Service de télémétrie :50051
```

Les diagrammes détaillés (architecture et séquence du workflow) sont dans [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Les services

| Dossier | Protocole | Rôle | Port | Contrat |
|---|---|---|---|---|
| `insurance-soap` | SOAP | Dossier patient informatisé et facturation (droits CNAM, feuilles de soins certifiées, historique, comparaison de garanties) | 8001 | `docs/insurance.wsdl` |
| `portal-rest` | REST | Portail patient : rendez-vous (CRUD), créneaux, ordonnances, profil, urgences | 8002 | `docs/openapi_portal.json` |
| `dashboard-graphql` | GraphQL | Tableau de bord médical : fiche patient en une requête, filtres, historique agrégé | 8003 | `docs/schema.graphql` |
| `telemetry-grpc` | gRPC | Télémétrie en temps réel et détection de seuils critiques | 50051 | `docs/telemetry.proto` |
| `orchestrator` | REST | Workflow de prise en charge d'une alerte | 8005 | |
| `gateway` | REST | Point d'entrée unique, authentification, traduction | 9000 | `docs/openapi_gateway.json` |
| `web-client` | HTML, CSS, JS | Interface patient, médecin et administrateur | 3000 | |
| `iot-simulator` | script gRPC | Simule un capteur cardiaque | | |

## Le workflow d'orchestration

1. Le service gRPC reçoit le flux de constantes et détecte un seuil critique (fréquence cardiaque supérieure à 140 ou inférieure à 40, SpO2 inférieure à 90, température supérieure à 39,5, chute). Un délai de 30 secondes par patient et par type d'alerte évite les alertes en double.
2. L'orchestrateur, abonné au flux d'alertes, interroge le service **SOAP** : vérification des droits CNAM puis historique des feuilles de soins.
3. Il appelle le service **REST** : réservation d'un créneau d'urgence, et envoi d'une ambulance si l'alerte est `CRITICAL`.
4. Il enregistre l'alerte dans le service **GraphQL** et consolide la fiche d'intervention, affichée sur le tableau de bord du médecin.

Choix de conception :

- **Droits expirés** : l'urgence est quand même prise en charge (statut `NON_COUVERT`), car la sécurité du patient passe avant la facturation.
- **Service en panne** : le workflow continue en statut `DEGRADED` au lieu de s'arrêter.
- **Reconnexion automatique** : l'orchestrateur se réabonne au flux gRPC en cas de coupure.

## Sécurité et rôles

La Gateway authentifie les utilisateurs par **jeton JWT** (HS256, valable 2 heures) et applique les droits par rôle.

| Rôle | Accès |
|---|---|
| `patient` | portail REST, uniquement son propre dossier |
| `doctor` | portail complet, GraphQL, assurance, interventions, flux d'alertes |
| `admin` | tout ce que fait le médecin, plus l'envoi de constantes |

Comptes de démonstration :

| Identifiant | Mot de passe | Rôle |
|---|---|---|
| `admin` | `admin123` | admin |
| `medecin` | `medecin123` | doctor |
| `p001` à `p005` | `patient123` | patient (P001 à P005) |

Le secret de signature se règle avec la variable d'environnement `JWT_SECRET`. Les comptes sont en dur pour la démonstration ; en production, ils seraient stockés en base avec des mots de passe hachés.

## Lancer la plateforme avec Docker

Prérequis : Docker Desktop démarré.

```
docker compose up --build -d
docker compose ps
```

Puis ouvrir `http://127.0.0.1:3000` et se connecter. Seuls la Gateway (9000) et le client web (3000) sont exposés ; les autres services ne sont joignables que par le réseau interne.

Lancer le simulateur de capteur (17 mesures, dont des valeurs critiques) :

```
docker compose --profile simulation run --rm iot-simulator
```

Arrêter :

```
docker compose down
```

Pour fixer un secret JWT, créer un fichier `.env` à la racine contenant `JWT_SECRET=votre_secret`.

## Lancer sans Docker (Windows)

Chaque service Python possède son environnement virtuel (`venv`) et son `requirements.txt` ; GraphQL utilise `npm install`. Les scripts `start_all.bat` et `stop_all.bat` (à la racine) démarrent et arrêtent les 7 processus. Ports utilisés : 50051, 8001, 8002, 8003, 8005, 9000 et 3000.

## Tests

| Fichier | Dossier de lancement | Ce qu'il vérifie |
|---|---|---|
| `test_client.py` | `insurance-soap` | les opérations SOAP, dont le cas d'erreur P005 |
| `test_api.py` | `portal-rest` | le CRUD des rendez-vous, les créneaux, les ordonnances, les urgences |
| `test_graphql.js` | `dashboard-graphql` | schéma, fiche patient, filtres, mutations |
| `subscriber_test.py` | `telemetry-grpc` | l'abonnement aux alertes |
| `test_workflow.py` | `orchestrator` | le workflow complet |
| `test_gateway_v2.py` | `gateway` | routage, traductions, SSE, JWT et rôles |

Tous les tests supposent que les services sont lancés.

## Documentation technique

Le dossier [`docs/`](docs/) contient les contrats des services : `insurance.wsdl` (SOAP), `openapi_portal.json` et `openapi_gateway.json` (REST), `schema.graphql` (GraphQL), `telemetry.proto` (gRPC), ainsi que `ARCHITECTURE.md` (diagrammes) et `patients.json` (données de test communes : 5 patients, 3 médecins).

Jeu de données : P005 a des droits CNAM expirés (cas d'erreur), P003 est couvert à 50 %, les autres à 80 %.

## Limites connues

- L'état (rendez-vous, interventions, historique) est conservé en mémoire : il repart de zéro au redémarrage d'un service.
- Les comptes utilisateurs sont en dur dans la Gateway.
- Le jeton JWT est conservé dans `sessionStorage` du navigateur.