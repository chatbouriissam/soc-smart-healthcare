import json
import sys
import urllib.request

limit = int(sys.argv[1]) if len(sys.argv) > 1 else 6
with urllib.request.urlopen("http://127.0.0.1:8005/api/interventions") as resp:
    rows = json.loads(resp.read().decode("utf-8"))

print(f"{len(rows)} intervention(s) au total, {min(limit, len(rows))} affichée(s)\n")
for it in rows[:limit]:
    alert = it["alert"]
    sheet = it.get("patientSheet") or {}
    appt = it.get("appointment") or {}
    amb = it.get("ambulance") or {}
    print(f"{it['interventionId']} | {it['status']} | priorité {it['priority']} "
          f"| couverture {it['coverageStatus']}")
    print(f"  Alerte      : {alert['type']} ({alert['severity']}) - {alert['message']}")
    print(f"  Patient     : {sheet.get('fullName', '?')} - {sheet.get('department', '?')} "
          f"- risque {sheet.get('riskLevel', '?')}")
    print(f"  Rendez-vous : {appt.get('id', '-')} ({appt.get('doctorName', '-')})"
          f"   Ambulance : {amb.get('dispatchId', '-')}")
    for step in it["steps"]:
        print(f"    {step['status']:<5} {step['service']:<8} {step['step']}")
    print()