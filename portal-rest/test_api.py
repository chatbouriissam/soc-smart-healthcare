import datetime as dt
import json
import urllib.error
import urllib.request

BASE = "http://localhost:8002"
passed = 0
failed = 0


def call(method, path, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8")
        try:
            return err.code, json.loads(raw)
        except ValueError:
            return err.code, raw


def check(name, condition, detail=""):
    global passed, failed
    if condition:
        passed += 1
        print(f"  PASS  {name}")
    else:
        failed += 1
        print(f"  FAIL  {name}  {detail}")


today = dt.date.today()
tomorrow = (today + dt.timedelta(days=1)).isoformat()
yesterday = (today - dt.timedelta(days=1)).isoformat()
target_day = (today + dt.timedelta(days=3)).isoformat()

print("\n--- Technique et médecins")
status, body = call("GET", "/health")
check("GET /health -> 200 UP", status == 200 and body["status"] == "UP")
status, body = call("GET", "/api/doctors")
check("GET /api/doctors -> 3 médecins", status == 200 and len(body) == 3)

print("\n--- Créneaux")
status, body = call("GET", f"/api/slots?doctorId=D001&date={tomorrow}")
check("09:00 absent (déjà réservé par le RDV de départ)",
      status == 200 and "09:00" not in body["slots"], body)
status, body = call("GET", "/api/slots?doctorId=D999")
check("Médecin inconnu -> 404", status == 404)

print("\n--- Rendez-vous (CRUD)")
status, body = call("POST", "/api/appointments", {
    "patientId": "P001", "doctorId": "D001", "date": tomorrow,
    "time": "09:00", "reason": "Test conflit"})
check("Créneau déjà pris -> 409", status == 409, body)

status, body = call("GET", f"/api/slots?doctorId=D001&date={target_day}")
slots = body["slots"]
t1, t2 = slots[0], slots[1]

status, body = call("POST", "/api/appointments", {
    "patientId": "P001", "doctorId": "D001", "date": target_day,
    "time": t1, "reason": "Contrôle de routine"})
check("Réservation -> 201 CONFIRMED",
      status == 201 and body["status"] == "CONFIRMED", body)
appt_id = body.get("id", "")

status, body = call("GET", f"/api/slots?doctorId=D001&date={target_day}")
check("Le créneau réservé disparaît de la liste", t1 not in body["slots"])

status, body = call("GET", f"/api/appointments/{appt_id}")
check("Lecture d'un RDV -> 200", status == 200 and body["time"] == t1)

status, body = call("PUT", f"/api/appointments/{appt_id}", {"time": t2})
check("Modification de l'heure -> 200",
      status == 200 and body["time"] == t2, body)

status, body = call("PUT", f"/api/appointments/{appt_id}", {"time": "09:15"})
check("Heure hors grille -> 422", status == 422, body)

status, body = call("POST", "/api/appointments", {
    "patientId": "P001", "doctorId": "D001", "date": target_day,
    "time": "9h", "reason": "Format invalide"})
check("Format d'heure invalide -> 422", status == 422)

status, body = call("POST", "/api/appointments", {
    "patientId": "P001", "doctorId": "D001", "date": yesterday,
    "time": "09:00", "reason": "Dans le passé"})
check("Date passée -> 422", status == 422, body)

status, body = call("POST", "/api/appointments", {
    "patientId": "P999", "doctorId": "D001", "date": target_day,
    "time": t1, "reason": "Patient inconnu"})
check("Patient inconnu -> 404", status == 404)

status, body = call("DELETE", f"/api/appointments/{appt_id}")
check("Annulation -> CANCELLED",
      status == 200 and body["status"] == "CANCELLED", body)

status, body = call("GET", f"/api/slots?doctorId=D001&date={target_day}")
check("Le créneau annulé redevient libre", t2 in body["slots"])

status, body = call("PUT", f"/api/appointments/{appt_id}", {"time": t1})
check("Modifier un RDV annulé -> 409", status == 409)

status, body = call("GET", "/api/appointments/RDV-9999")
check("RDV inconnu -> 404", status == 404)

status, body = call("GET", "/api/appointments?patientId=P001")
check("Liste filtrée par patient", status == 200 and len(body) >= 1
      and all(a["patientId"] == "P001" for a in body))

print("\n--- Urgences")
status, body = call("POST", "/api/appointments/emergency",
                    {"patientId": "P001", "alertId": "A-001"})
check("Créneau d'urgence -> 201 EMERGENCY",
      status == 201 and body["type"] == "EMERGENCY"
      and body["alertId"] == "A-001", body)

status, body = call("POST", "/api/ambulances/dispatch",
                    {"patientId": "P001", "alertId": "A-001"})
check("Ambulance -> 201 DISPATCHED à l'adresse du patient",
      status == 201 and body["status"] == "DISPATCHED"
      and body["address"] == "12 Rue de Marseille, Tunis", body)

print("\n--- Profil et prescriptions")
status, body = call("GET", "/api/patients/P001")
check("Profil P001 -> 200", status == 200 and body["lastName"] == "Ben Salah")

status, body = call("PUT", "/api/patients/P001", {"phone": "+21620999999"})
check("Mise à jour du téléphone -> 200",
      status == 200 and body["phone"] == "+21620999999", body)

status, body = call("PUT", "/api/patients/P001", {"phone": "abc"})
check("Téléphone invalide -> 422", status == 422)

status, body = call("GET", "/api/patients/P999")
check("Patient inconnu -> 404", status == 404)

status, body = call("GET", "/api/patients/P001/prescriptions")
check("Prescriptions P001 -> 2 ordonnances",
      status == 200 and len(body) == 2, body)

print(f"\n=== Résultat : {passed} réussis, {failed} échecs")