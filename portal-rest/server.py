import datetime as dt
import json
from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

BASE = Path(__file__).parent
with open(BASE / "patients.json", encoding="utf-8") as f:
    DATA = json.load(f)

PATIENTS = {p["patientId"]: p for p in DATA["patients"]}
DOCTORS = {d["doctorId"]: d for d in DATA["doctors"]}
DEPT_DOCTOR = {d["department"]: d["doctorId"] for d in DATA["doctors"]}

# Créneaux de 30 min : 09:00-11:30 et 14:00-16:30
SLOT_TIMES = [f"{h:02d}:{m:02d}" for h in (9, 10, 11, 14, 15, 16) for m in (0, 30)]
TIME_PATTERN = r"^([01]\d|2[0-3]):[0-5]\d$"

app = FastAPI(
    title="Portail Patient et Rendez-vous (REST)",
    description="Service 2 de la plateforme Smart Healthcare : rendez-vous, "
                "prescriptions, profil patient et urgences.",
    version="1.0.0",
)
app.add_middleware(CORSMiddleware, allow_origins=["*"],
                   allow_methods=["*"], allow_headers=["*"])


# ====================== Modèles ======================

class Doctor(BaseModel):
    doctorId: str
    name: str
    department: str


class Slots(BaseModel):
    doctorId: str
    date: dt.date
    slots: List[str]


class AppointmentCreate(BaseModel):
    patientId: str
    doctorId: str
    date: dt.date
    time: str = Field(pattern=TIME_PATTERN, examples=["09:30"])
    reason: str = Field(min_length=3, max_length=200)


class AppointmentUpdate(BaseModel):
    date: Optional[dt.date] = None
    time: Optional[str] = Field(default=None, pattern=TIME_PATTERN)
    reason: Optional[str] = Field(default=None, min_length=3, max_length=200)


class Appointment(BaseModel):
    id: str
    patientId: str
    doctorId: str
    doctorName: str
    date: dt.date
    time: str
    reason: str
    type: str          # ROUTINE ou EMERGENCY
    status: str        # CONFIRMED ou CANCELLED
    alertId: Optional[str] = None
    createdAt: str


class EmergencyRequest(BaseModel):
    patientId: str
    reason: str = "Alerte médicale à domicile"
    alertId: Optional[str] = None


class AmbulanceRequest(BaseModel):
    patientId: str
    alertId: Optional[str] = None
    address: Optional[str] = None


class Ambulance(BaseModel):
    dispatchId: str
    patientId: str
    address: str
    alertId: Optional[str] = None
    status: str
    etaMinutes: int
    dispatchedAt: str


class Prescription(BaseModel):
    prescriptionId: str
    patientId: str
    doctorId: str
    doctorName: str
    date: dt.date
    drug: str
    dose: str
    frequency: str


class PatientProfile(BaseModel):
    patientId: str
    firstName: str
    lastName: str
    birthDate: str
    gender: str
    phone: str
    address: str
    email: Optional[str] = None
    department: str


class PatientUpdate(BaseModel):
    phone: Optional[str] = Field(default=None, pattern=r"^\+?[0-9 ]{8,15}$")
    address: Optional[str] = Field(default=None, min_length=5, max_length=200)
    email: Optional[str] = Field(
        default=None, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ====================== Données en mémoire ======================

APPOINTMENTS = {}
AMBULANCES = []
_seq = {"appt": 0, "amb": 0}

PROFILES = {
    pid: {
        "patientId": pid,
        "firstName": p["firstName"],
        "lastName": p["lastName"],
        "birthDate": p["birthDate"],
        "gender": p["gender"],
        "phone": p["phone"],
        "address": p["address"],
        "email": None,
        "department": p["department"],
    }
    for pid, p in PATIENTS.items()
}

PRESCRIPTIONS = {}
for pid, p in PATIENTS.items():
    doctor_id = DEPT_DOCTOR.get(p["department"], "D001")
    PRESCRIPTIONS[pid] = [
        {
            "prescriptionId": f"RX-{pid}-{i}",
            "patientId": pid,
            "doctorId": doctor_id,
            "doctorName": DOCTORS[doctor_id]["name"],
            "date": dt.date(2026, 10, 15),
            "drug": t["drug"],
            "dose": t["dose"],
            "frequency": t["frequency"],
        }
        for i, t in enumerate(p["currentTreatment"], start=1)
    ]


# ====================== Outils ======================

def get_patient(patient_id: str) -> dict:
    patient = PATIENTS.get(patient_id)
    if patient is None:
        raise HTTPException(404, f"Patient inconnu : {patient_id}")
    return patient


def get_doctor(doctor_id: str) -> dict:
    doctor = DOCTORS.get(doctor_id)
    if doctor is None:
        raise HTTPException(404, f"Médecin inconnu : {doctor_id}")
    return doctor


def get_appointment(appointment_id: str) -> dict:
    appt = APPOINTMENTS.get(appointment_id)
    if appt is None:
        raise HTTPException(404, f"Rendez-vous inconnu : {appointment_id}")
    return appt


def is_booked(doctor_id: str, day: dt.date, time_str: str) -> bool:
    return any(a["doctorId"] == doctor_id and a["date"] == day
               and a["time"] == time_str and a["status"] != "CANCELLED"
               for a in APPOINTMENTS.values())


def validate_slot(doctor_id: str, day: dt.date, time_str: str):
    if time_str not in SLOT_TIMES:
        raise HTTPException(
            422, "Heure invalide : créneaux de 30 min, de 09:00 à 11:30 "
                 "et de 14:00 à 16:30")
    now = dt.datetime.now()
    if day < now.date() or (day == now.date() and time_str <= now.strftime("%H:%M")):
        raise HTTPException(422, "Ce créneau est dans le passé")
    if is_booked(doctor_id, day, time_str):
        raise HTTPException(409, "Ce créneau est déjà réservé")


def free_slots(doctor_id: str, day: dt.date) -> List[str]:
    now = dt.datetime.now()
    result = []
    for t in SLOT_TIMES:
        if day < now.date():
            continue
        if day == now.date() and t <= now.strftime("%H:%M"):
            continue
        if not is_booked(doctor_id, day, t):
            result.append(t)
    return result


def create_appointment(patient_id, doctor_id, day, time_str, reason,
                       kind="ROUTINE", alert_id=None) -> dict:
    _seq["appt"] += 1
    appt = {
        "id": f"RDV-{_seq['appt']:04d}",
        "patientId": patient_id,
        "doctorId": doctor_id,
        "doctorName": DOCTORS[doctor_id]["name"],
        "date": day,
        "time": time_str,
        "reason": reason,
        "type": kind,
        "status": "CONFIRMED",
        "alertId": alert_id,
        "createdAt": dt.datetime.now().isoformat(timespec="seconds"),
    }
    APPOINTMENTS[appt["id"]] = appt
    return appt


# Rendez-vous de départ (demain)
_tomorrow = dt.date.today() + dt.timedelta(days=1)
create_appointment("P001", "D001", _tomorrow, "09:00", "Contrôle cardiologique")
create_appointment("P002", "D002", _tomorrow, "10:00", "Suivi asthme")


# ====================== Routes : médecins et créneaux ======================

@app.get("/api/doctors", response_model=List[Doctor], tags=["Médecins"])
def list_doctors():
    return list(DOCTORS.values())


@app.get("/api/slots", response_model=Slots, tags=["Rendez-vous"])
def list_slots(doctorId: str, date: Optional[dt.date] = None):
    """Créneaux disponibles d'un médecin pour un jour donné (aujourd'hui par défaut)."""
    get_doctor(doctorId)
    day = date or dt.date.today()
    return {"doctorId": doctorId, "date": day, "slots": free_slots(doctorId, day)}


# ====================== Routes : rendez-vous (CRUD) ======================

@app.post("/api/appointments/emergency", response_model=Appointment,
          status_code=201, tags=["Urgences"])
def emergency_appointment(body: EmergencyRequest):
    """Réserve immédiatement un créneau d'urgence (hors grille normale)."""
    patient = get_patient(body.patientId)
    doctor_id = DEPT_DOCTOR.get(patient["department"], "D001")
    now = dt.datetime.now()
    return create_appointment(
        patient["patientId"], doctor_id, now.date(), now.strftime("%H:%M"),
        f"URGENCE - {body.reason}", kind="EMERGENCY", alert_id=body.alertId)


@app.post("/api/appointments", response_model=Appointment,
          status_code=201, tags=["Rendez-vous"])
def book_appointment(body: AppointmentCreate):
    get_patient(body.patientId)
    get_doctor(body.doctorId)
    validate_slot(body.doctorId, body.date, body.time)
    return create_appointment(body.patientId, body.doctorId, body.date,
                              body.time, body.reason)


@app.get("/api/appointments", response_model=List[Appointment],
         tags=["Rendez-vous"])
def list_appointments(patientId: Optional[str] = None,
                      doctorId: Optional[str] = None,
                      status: Optional[str] = Query(
                          default=None, pattern="^(CONFIRMED|CANCELLED)$")):
    rows = list(APPOINTMENTS.values())
    if patientId:
        rows = [a for a in rows if a["patientId"] == patientId]
    if doctorId:
        rows = [a for a in rows if a["doctorId"] == doctorId]
    if status:
        rows = [a for a in rows if a["status"] == status]
    return sorted(rows, key=lambda a: (a["date"], a["time"]))


@app.get("/api/appointments/{appointment_id}", response_model=Appointment,
         tags=["Rendez-vous"])
def read_appointment(appointment_id: str):
    return get_appointment(appointment_id)


@app.put("/api/appointments/{appointment_id}", response_model=Appointment,
         tags=["Rendez-vous"])
def update_appointment(appointment_id: str, body: AppointmentUpdate):
    appt = get_appointment(appointment_id)
    if appt["status"] == "CANCELLED":
        raise HTTPException(409, "Ce rendez-vous est annulé")
    new_date = body.date or appt["date"]
    new_time = body.time or appt["time"]
    if (new_date, new_time) != (appt["date"], appt["time"]):
        validate_slot(appt["doctorId"], new_date, new_time)
        appt["date"], appt["time"] = new_date, new_time
    if body.reason:
        appt["reason"] = body.reason
    return appt


@app.delete("/api/appointments/{appointment_id}", response_model=Appointment,
            tags=["Rendez-vous"])
def cancel_appointment(appointment_id: str):
    """Annule le rendez-vous (il reste dans l'historique avec le statut CANCELLED)."""
    appt = get_appointment(appointment_id)
    appt["status"] = "CANCELLED"
    return appt


# ====================== Routes : ambulance ======================

@app.post("/api/ambulances/dispatch", response_model=Ambulance,
          status_code=201, tags=["Urgences"])
def dispatch_ambulance(body: AmbulanceRequest):
    patient = get_patient(body.patientId)
    _seq["amb"] += 1
    record = {
        "dispatchId": f"AMB-{_seq['amb']:04d}",
        "patientId": patient["patientId"],
        "address": body.address or patient["address"],
        "alertId": body.alertId,
        "status": "DISPATCHED",
        "etaMinutes": 12,
        "dispatchedAt": dt.datetime.now().isoformat(timespec="seconds"),
    }
    AMBULANCES.append(record)
    return record


@app.get("/api/ambulances", response_model=List[Ambulance], tags=["Urgences"])
def list_ambulances():
    return AMBULANCES


# ====================== Routes : patient ======================

@app.get("/api/patients/{patient_id}", response_model=PatientProfile,
         tags=["Patient"])
def read_profile(patient_id: str):
    get_patient(patient_id)
    return PROFILES[patient_id]


@app.put("/api/patients/{patient_id}", response_model=PatientProfile,
         tags=["Patient"])
def update_profile(patient_id: str, body: PatientUpdate):
    get_patient(patient_id)
    PROFILES[patient_id].update(body.model_dump(exclude_none=True))
    return PROFILES[patient_id]


@app.get("/api/patients/{patient_id}/prescriptions",
         response_model=List[Prescription], tags=["Patient"])
def list_prescriptions(patient_id: str):
    get_patient(patient_id)
    return PRESCRIPTIONS[patient_id]


@app.get("/health", tags=["Technique"])
def health():
    return {"status": "UP", "service": "portal-rest"}