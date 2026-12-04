import json
import sys
import urllib.request
import urllib.error

BASE = "http://127.0.0.1:9000"
ok_count = 0
ko_count = 0


def call(method, path, body=None, timeout=10):
    """Retourne (status, texte). Ne lève pas d'exception sur les codes HTTP d'erreur."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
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


# ---------------------------------------------------------------
titre("1. Santé agrégée (/api/health)")
s, t = call("GET", "/api/health")
check("statut 200", s == 200, f"{s} {t}")
check("au moins 5 services UP", t.count("UP") >= 5, t)

# ---------------------------------------------------------------
titre("2. Proxy REST (portail patient)")
s, t = call("GET", "/api/portal/doctors")
check("GET /api/portal/doctors -> 200", s == 200, f"{s} {t}")
check("contient des médecins (D001)", "D001" in t, t)

# ---------------------------------------------------------------
titre("3. Traduction SOAP -> JSON (assurance)")
s, t = call("GET", "/api/insurance/droits/P001")
check("P001 -> 200", s == 200, f"{s} {t}")
check("P001 -> taux 80", "80" in t, t)

s, t = call("GET", "/api/insurance/droits/P003")
check("P003 -> 200", s == 200, f"{s} {t}")
check("P003 -> taux 50", "50" in t, t)

s, t = call("GET", "/api/insurance/droits/P005")
check("P005 (droits expirés) -> réponse exploitable (200 ou 4xx)",
      s == 200 or 400 <= s < 500, f"{s} {t}")

s, t = call("GET", "/api/insurance/droits/P999")
check("P999 (inconnu) -> erreur 4xx", 400 <= s < 500, f"{s} {t}")

s, t = call("GET", "/api/insurance/historique/P001")  # À ADAPTER si la route diffère
check("historique P001 -> 200", s == 200, f"{s} {t}")

# ---------------------------------------------------------------
titre("4. Proxy GraphQL")
s, t = call("POST", "/graphql", {"query": "{ __typename }"})
check("POST /graphql -> 200", s == 200, f"{s} {t}")
check("réponse contient 'data'", '"data"' in t, t)

# ---------------------------------------------------------------
titre("5. Proxy orchestrateur")
s, t = call("GET", "/api/orchestrator/interventions")  # À ADAPTER si la route diffère
check("liste des interventions -> 200", s == 200, f"{s} {t}")

# ---------------------------------------------------------------
titre("6. Traduction JSON -> gRPC (envoi de constantes)")
# À ADAPTER : noms des champs du corps JSON attendu par ta Gateway
body = {"patientId": "P001", "heartRate": 80, "spo2": 98, "temperature": 36.8}
s, t = call("POST", "/api/telemetry/vitals", body)
check("POST /api/telemetry/vitals -> 200", s == 200, f"{s} {t}")

# ---------------------------------------------------------------
titre("7. Flux temps réel SSE")
try:
    req = urllib.request.Request(BASE + "/api/telemetry/alerts/stream")
    with urllib.request.urlopen(req, timeout=5) as r:
        ctype = r.headers.get("Content-Type", "")
        check("statut 200", r.status == 200)
        check("Content-Type text/event-stream", "text/event-stream" in ctype, ctype)
except Exception as e:
    check("connexion au flux SSE", False, str(e))

# ---------------------------------------------------------------
titre("8. Gestion d'erreurs")
s, t = call("GET", "/api/route-inconnue")
check("route inconnue -> 404", s == 404, f"{s} {t}")

# ---------------------------------------------------------------
print("\n" + "=" * 60)
print(f"RÉSULTAT : {ok_count} OK, {ko_count} KO")
print("=" * 60)
sys.exit(1 if ko_count else 0)