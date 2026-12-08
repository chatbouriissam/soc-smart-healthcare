import datetime as dt
import json
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:9000"
ok_count = 0
ko_count = 0
TOKENS = {}


def call(method, path, body=None, token=None, timeout=10):
    """Retourne (status, texte). Ne lève pas d'exception sur les codes HTTP d'erreur."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        return 0, str(e)


def check(nom, condition, detail=""):
    global ok_count, ko_count
    if condition:
        ok_count += 1
        print(f"  [OK] {nom}")
    else:
        ko_count += 1
        print(f"  [KO] {nom}")
        if detail:
            print(f"       -> {detail[:300]}")


def titre(t):
    print("\n" + "=" * 60)
    print(t)
    print("=" * 60)


def login(username, password):
    s, t = call("POST", "/api/auth/login",
                {"username": username, "password": password})
    if s == 200:
        return json.loads(t)["token"]
    return None


# ---------------------------------------------------------------
titre("0. Connexion des trois rôles")
TOKENS["admin"] = login("admin", "admin123")
TOKENS["doctor"] = login("medecin", "medecin123")
TOKENS["patient"] = login("p001", "patient123")
for role, tok in TOKENS.items():
    check(f"connexion {role}", tok is not None)
if not TOKENS["admin"]:
    print("\nImpossible de continuer sans jeton administrateur "
          "(Gateway lancée avec auth.py ?).")
    sys.exit(1)
ADMIN = TOKENS["admin"]

# ---------------------------------------------------------------
titre("1. Santé agrégée (/api/health, route publique)")
s, t = call("GET", "/api/health")
check("statut 200 sans jeton", s == 200, f"{s} {t}")
check("5 services UP", t.count("UP") >= 5, t)

# ---------------------------------------------------------------
titre("2. Proxy REST (portail patient) avec jeton administrateur")
s, t = call("GET", "/api/portal/doctors", token=ADMIN)
check("GET /api/portal/doctors -> 200", s == 200, f"{s} {t}")
check("contient des médecins (D001)", "D001" in t, t)

# ---------------------------------------------------------------
titre("3. Traduction SOAP -> JSON (assurance)")
s, t = call("GET", "/api/insurance/droits/P001", token=ADMIN)
check("P001 -> 200", s == 200, f"{s} {t}")
check("P001 -> taux 80", "80" in t, t)
s, t = call("GET", "/api/insurance/droits/P003", token=ADMIN)
check("P003 -> 200", s == 200, f"{s} {t}")
check("P003 -> taux 50", "50" in t, t)
s, t = call("GET", "/api/insurance/droits/P005", token=ADMIN)
check("P005 (droits expirés) -> 200 ou 4xx", s == 200 or 400 <= s < 500, f"{s} {t}")
s, t = call("GET", "/api/insurance/droits/P999", token=ADMIN)
check("P999 (inconnu) -> 4xx", 400 <= s < 500, f"{s} {t}")
s, t = call("GET", "/api/insurance/historique/P001", token=ADMIN)
check("historique P001 -> 200", s == 200, f"{s} {t}")
s, t = call("POST", "/api/insurance/feuilles",
            {"patientId": "P001", "doctorId": "D001", "codeActe": "ECG"},
            token=ADMIN)
check("emettre feuille P001 -> 201", s == 201 and "FS-2026-" in t, f"{s} {t}")
s, t = call("POST", "/api/insurance/feuilles",
            {"patientId": "P005", "doctorId": "D002", "codeActe": "CS"},
            token=ADMIN)
check("emettre feuille P005 (droits expirés) -> 403", s == 403, f"{s} {t}")
s, t = call("GET",
            "/api/insurance/comparaison?patientId=P001&feuille1=FS-2026-0001&feuille2=FS-2026-0002",
            token=ADMIN)
check("comparer garanties P001 -> 200", s == 200 and "ecartRemboursement" in t, f"{s} {t}")

# ---------------------------------------------------------------
titre("4. Proxy GraphQL")
s, t = call("POST", "/graphql", {"query": "{ __typename }"}, token=ADMIN)
check("POST /graphql -> 200", s == 200, f"{s} {t}")
check("réponse contient 'data'", '"data"' in t, t)

# ---------------------------------------------------------------
titre("5. Proxy orchestrateur")
s, t = call("GET", "/api/orchestrator/interventions", token=ADMIN)
check("liste des interventions -> 200", s == 200, f"{s} {t}")

# ---------------------------------------------------------------
titre("6. Traduction JSON -> gRPC (envoi de constantes)")
body = {"patientId": "P002", "heartRate": 80, "spo2": 98, "temperature": 36.8}
s, t = call("POST", "/api/telemetry/vitals", body, token=ADMIN)
check("POST /api/telemetry/vitals -> 200", s == 200, f"{s} {t}")

# ---------------------------------------------------------------
titre("7. Flux temps réel SSE (jeton en paramètre d'URL)")
try:
    req = urllib.request.Request(
        BASE + "/api/telemetry/alerts/stream?token=" + ADMIN)
    with urllib.request.urlopen(req, timeout=5) as r:
        ctype = r.headers.get("Content-Type", "")
        check("statut 200", r.status == 200)
        check("Content-Type text/event-stream", "text/event-stream" in ctype, ctype)
except Exception as e:
    check("connexion au flux SSE", False, str(e))
s, t = call("GET", "/api/telemetry/alerts/stream")
check("flux sans jeton -> 401", s == 401, f"{s} {t}")

# ---------------------------------------------------------------
titre("8. Gestion d'erreurs")
s, t = call("GET", "/api/route-inconnue", token=ADMIN)
check("route inconnue -> 404", s == 404, f"{s} {t}")

# ---------------------------------------------------------------
titre("9. Authentification")
s, t = call("POST", "/api/auth/login", {"username": "admin", "password": "faux"})
check("mauvais mot de passe -> 401", s == 401, f"{s} {t}")
s, t = call("GET", "/api/portal/doctors")
check("route protégée sans jeton -> 401", s == 401, f"{s} {t}")
s, t = call("GET", "/api/portal/doctors", token="abc.def.ghi")
check("jeton invalide -> 401", s == 401, f"{s} {t}")
s, t = call("GET", "/api/auth/me", token=TOKENS["patient"])
check("/api/auth/me -> patient P001", s == 200 and "P001" in t, f"{s} {t}")

# ---------------------------------------------------------------
titre("10. Rôle patient (P001) : accès limité à son dossier")
P = TOKENS["patient"]
s, t = call("GET", "/api/portal/doctors", token=P)
check("liste des médecins -> 200", s == 200, f"{s} {t}")
s, t = call("GET", "/api/portal/patients/P001", token=P)
check("son profil -> 200", s == 200, f"{s} {t}")
s, t = call("GET", "/api/portal/patients/P002", token=P)
check("profil d'un autre patient -> 403", s == 403, f"{s} {t}")
s, t = call("GET", "/api/portal/appointments?patientId=P001", token=P)
check("ses rendez-vous -> 200", s == 200, f"{s} {t}")
target_day = (dt.date.today() + dt.timedelta(days=5)).isoformat()
s, t = call("GET", f"/api/portal/slots?doctorId=D001&date={target_day}", token=P)
slots = json.loads(t).get("slots", []) if s == 200 else []
check("créneaux disponibles -> 200", s == 200 and len(slots) >= 2, f"{s} {t}")
if len(slots) >= 2:
    s, t = call("POST", "/api/portal/appointments",
                {"patientId": "P001", "doctorId": "D001", "date": target_day,
                 "time": slots[0], "reason": "Suivi test gateway"}, token=P)
    appt_id = json.loads(t).get("id") if s == 201 else None
    check("réserver pour soi (P001) -> 201", s == 201 and bool(appt_id), f"{s} {t}")
    if appt_id:
        s, t = call("PUT", f"/api/portal/appointments/{appt_id}",
                    {"time": slots[1], "reason": "Suivi modifié"}, token=P)
        check("modifier son RDV -> 200", s == 200, f"{s} {t}")
        s, t = call("DELETE", f"/api/portal/appointments/{appt_id}", token=P)
        check("annuler son RDV -> 200 CANCELLED",
              s == 200 and "CANCELLED" in t, f"{s} {t}")
s, t = call("GET", "/api/portal/appointments?patientId=P002", token=P)
check("rendez-vous d'un autre patient -> 403", s == 403, f"{s} {t}")
s, t = call("POST", "/api/portal/appointments",
            {"patientId": "P002", "doctorId": "D001", "date": "2026-12-14",
             "time": "09:00", "reason": "Test"}, token=P)
check("réserver pour un autre patient -> 403", s == 403, f"{s} {t}")
s, t = call("POST", "/graphql", {"query": "{ __typename }"}, token=P)
check("GraphQL (réservé au personnel) -> 403", s == 403, f"{s} {t}")
s, t = call("GET", "/api/insurance/droits/P001", token=P)
check("assurance (réservée au personnel) -> 403", s == 403, f"{s} {t}")
s, t = call("GET", "/api/orchestrator/interventions", token=P)
check("interventions -> 403", s == 403, f"{s} {t}")
s, t = call("POST", "/api/telemetry/vitals", body, token=P)
check("envoi de constantes -> 403", s == 403, f"{s} {t}")

# ---------------------------------------------------------------
titre("11. Rôle médecin")
D = TOKENS["doctor"]
s, t = call("POST", "/graphql", {"query": "{ __typename }"}, token=D)
check("GraphQL -> 200", s == 200, f"{s} {t}")
s, t = call("GET", "/api/orchestrator/interventions", token=D)
check("interventions -> 200", s == 200, f"{s} {t}")
s, t = call("GET", "/api/portal/ambulances", token=D)
check("ambulances -> 200", s == 200, f"{s} {t}")
s, t = call("GET", "/api/portal/ambulances", token=P)
check("ambulances (patient) -> 403", s == 403, f"{s} {t}")
s, t = call("POST", "/api/orchestrator/workflow/trigger",
            {"patientId": "P004", "type": "CHUTE", "severity": "WARNING",
             "message": "Test workflow depuis gateway", "fallDetected": True},
            token=D)
check("déclencher workflow -> 200", s == 200 and "interventionId" in t, f"{s} {t}")
s, t = call("GET", "/api/insurance/droits/P001", token=D)
check("assurance -> 200", s == 200, f"{s} {t}")
s, t = call("POST", "/api/telemetry/vitals", body, token=D)
check("envoi de constantes (admin seulement) -> 403", s == 403, f"{s} {t}")

# ---------------------------------------------------------------
print("\n" + "=" * 60)
print(f"RÉSULTAT : {ok_count} OK, {ko_count} KO")
print("=" * 60)
sys.exit(1 if ko_count else 0)