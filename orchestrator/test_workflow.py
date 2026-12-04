import json
import urllib.error
import urllib.request

BASE = "http://localhost:8005"
passed = 0
failed = 0


def call(method, path, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def check(name, condition, detail=""):
    global passed, failed
    if condition:
        passed += 1
        print(f"  PASS  {name}")
    else:
        failed += 1
        print(f"  FAIL  {name}  {detail}")


def show(intervention):
    for s in intervention["steps"]:
        print(f"        {s['status']:<5} {s['service']:<8} {s['step']} "
              f"({s['durationMs']} ms) {s['detail']}")


def trigger(**kwargs):
    return call("POST", "/api/workflow/trigger", kwargs)


print("\n--- Technique")
status, body = call("GET", "/health")
check("GET /health -> 200 UP", status == 200 and body["status"] == "UP")

print("\n--- Cas nominal : alerte CRITICAL, patient couvert (P001)")
status, i1 = trigger(patientId="P001", type="TACHYCARDIE", severity="CRITICAL",
                     message="Fréquence cardiaque élevée : 158 bpm",
                     heartRate=158, spo2=92)
check("Workflow -> 200", status == 200, i1)
show(i1)
check("6 étapes exécutées (SOAP x2, REST x2, GraphQL x2)", len(i1["steps"]) == 6)
check("Toutes les étapes OK, statut COMPLETED", i1["status"] == "COMPLETED")
check("Couverture COUVERT", i1["coverageStatus"] == "COUVERT")
check("Priorité URGENTE", i1["priority"] == "URGENTE")
check("Créneau d'urgence réservé (type EMERGENCY)",
      i1["appointment"] and i1["appointment"]["type"] == "EMERGENCY")
check("Ambulance envoyée", i1["ambulance"] and i1["ambulance"]["status"] == "DISPATCHED")
sheet = i1["patientSheet"] or {}
check("Fiche consolidée : nom du patient", sheet.get("fullName") == "Ahmed Ben Salah")
check("Fiche consolidée : constantes de l'alerte (FC 158)",
      (sheet.get("latestVitals") or {}).get("heartRate") == 158)
check("Fiche consolidée : alerte enregistrée dans le dossier",
      any(a["id"] == i1["alertId"] for a in sheet.get("recentAlerts", [])))
check("Historique certifié consulté (au moins 2 feuilles)",
      (i1["certifiedSheetsCount"] or 0) >= 2)

print("\n--- Droits expirés (P005) : l'urgence est quand même prise en charge")
status, i2 = trigger(patientId="P005", type="DETRESSE_RESPIRATOIRE",
                     severity="CRITICAL",
                     message="Saturation en oxygène basse : 85 %",
                     heartRate=95, spo2=85)
show(i2)
check("Couverture NON_COUVERT", i2["coverageStatus"] == "NON_COUVERT")
check("Urgence quand même prise en charge (créneau + ambulance)",
      i2["appointment"] is not None and i2["ambulance"] is not None)
check("Note de facturation à régulariser", bool(i2["coverageNote"]))
check("Statut COMPLETED", i2["status"] == "COMPLETED")

print("\n--- Alerte WARNING (P002) : pas d'ambulance")
status, i3 = trigger(patientId="P002", type="FIEVRE", severity="WARNING",
                     message="Température élevée : 40.1 °C", temperature=40.1)
show(i3)
check("5 étapes (pas d'ambulance)", len(i3["steps"]) == 5)
check("Priorité NORMALE", i3["priority"] == "NORMALE")
check("Aucune ambulance", i3["ambulance"] is None)

print("\n--- Patient inconnu (P999) : mode dégradé, sans plantage")
status, i4 = trigger(patientId="P999", type="CHUTE", severity="CRITICAL",
                     message="Chute détectée", fallDetected=True)
show(i4)
check("Workflow terminé quand même (200)", status == 200)
check("Statut DEGRADED", i4["status"] == "DEGRADED")
check("Couverture INCONNUE", i4["coverageStatus"] == "INCONNUE")
check("Erreurs détaillées dans les étapes",
      any(s["status"] == "ERROR" for s in i4["steps"]))

print("\n--- Consultation des interventions")
status, rows = call("GET", "/api/interventions")
check("Liste : au moins 4 interventions", status == 200 and len(rows) >= 4)
status, one = call("GET", f"/api/interventions/{i1['interventionId']}")
check("Lecture d'une intervention", status == 200
      and one["interventionId"] == i1["interventionId"])
status, _ = call("GET", "/api/interventions/INT-9999")
check("Intervention inconnue -> 404", status == 404)

status, _ = trigger(patientId="P001", severity="INFO")
check("Sévérité INFO refusée -> 422", status == 422)

print(f"\n=== Résultat : {passed} réussis, {failed} échecs")