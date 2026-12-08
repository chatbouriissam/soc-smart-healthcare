"""Authentification JWT et contrôle d'accès par rôle de la Gateway (étape 6.3).

- POST /api/auth/login : identifiant + mot de passe -> jeton JWT (HS256)
- GET  /api/auth/me    : identité décrite par le jeton
- authorize()          : dépendance globale appliquée à toutes les routes de la Gateway
"""
import hmac
import os
import re
import time
from typing import Optional

import httpx
import jwt
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

JWT_SECRET = os.getenv(
    "JWT_SECRET", "smart-healthcare-dev-secret-change-me-in-production")
JWT_TTL_SECONDS = int(os.getenv("JWT_TTL_SECONDS", "7200"))
REST_URL = os.getenv("REST_URL", "http://127.0.0.1:8002")

# Comptes de démonstration (en production : base de données et mots de passe hachés).
USERS = {
    "admin": {"password": "admin123", "role": "admin", "name": "Administrateur"},
    "medecin": {"password": "medecin123", "role": "doctor", "name": "Médecin (démo)"},
}
for _i in range(1, 6):
    _pid = f"P{_i:03d}"
    USERS[_pid.lower()] = {"password": "patient123", "role": "patient",
                           "patientId": _pid, "name": f"Patient {_pid}"}

ALL_ROLES = ("patient", "doctor", "admin")
STAFF = ("doctor", "admin")
STREAM_PATH = "/api/telemetry/alerts/stream"

PATIENT_PATH = re.compile(r"^/api/portal/patients/([^/]+)")
APPOINTMENT_PATH = re.compile(r"^/api/portal/appointments/([^/]+)$")

router = APIRouter(prefix="/api/auth", tags=["Authentification"])


class LoginRequest(BaseModel):
    username: str
    password: str


@router.post("/login")
def login(body: LoginRequest):
    username = body.username.strip().lower()
    user = USERS.get(username)
    if user is None or not hmac.compare_digest(
            user["password"].encode(), body.password.encode()):
        raise HTTPException(401, "Identifiant ou mot de passe incorrect",
                            headers={"WWW-Authenticate": "Bearer"})
    now = int(time.time())
    claims = {"sub": username, "role": user["role"], "name": user["name"],
              "patientId": user.get("patientId"),
              "iat": now, "exp": now + JWT_TTL_SECONDS}
    token = jwt.encode(claims, JWT_SECRET, algorithm="HS256")
    return {"token": token, "username": username, "role": user["role"],
            "name": user["name"], "patientId": user.get("patientId"),
            "expiresIn": JWT_TTL_SECONDS}


@router.get("/me")
def me(request: Request):
    claims = request.state.user
    return {"username": claims["sub"], "role": claims["role"],
            "name": claims["name"], "patientId": claims.get("patientId")}


# ----------------------- contrôle d'accès -----------------------

def required_roles(method: str, path: str) -> Optional[tuple]:
    """Rôles autorisés pour une route ; None = route publique."""
    if (method, path) == ("POST", "/api/auth/login") or path == "/api/health":
        return None
    if path == "/api/auth/me":
        return ALL_ROLES
    # Urgences du portail : réservées au personnel soignant et à l'administration
    if path.startswith("/api/portal/ambulances") \
            or path.startswith("/api/portal/appointments/emergency"):
        return STAFF
    if path.startswith("/api/portal/"):
        return ALL_ROLES
    if path == "/graphql" or path.startswith("/api/orchestrator/"):
        return STAFF
    if path.startswith("/api/insurance/"):
        return STAFF
    if path == "/api/telemetry/vitals":
        return ("admin",)
    if path == STREAM_PATH:
        return STAFF
    return ALL_ROLES


def extract_token(request: Request, path: str) -> str:
    header = request.headers.get("Authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    # EventSource (SSE) ne sait pas envoyer d'en-tête : jeton en paramètre de requête
    if path == STREAM_PATH and request.query_params.get("token"):
        return request.query_params["token"]
    raise HTTPException(401, "Authentification requise",
                        headers={"WWW-Authenticate": "Bearer"})


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Session expirée, reconnecte-toi",
                            headers={"WWW-Authenticate": "Bearer"})
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Jeton invalide",
                            headers={"WWW-Authenticate": "Bearer"})


def forbidden(message: str = "Accès refusé : ce dossier ne vous appartient pas"):
    return HTTPException(403, message)


async def appointment_owner(appointment_id: str) -> Optional[str]:
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(f"{REST_URL}/api/appointments/{appointment_id}")
        if r.status_code == 200:
            return r.json().get("patientId")
    except httpx.HTTPError:
        pass
    return None


async def check_patient_scope(request: Request, claims: dict) -> None:
    """Un patient n'accède qu'à ses propres données."""
    own = claims.get("patientId")
    path, method = request.url.path, request.method

    m = PATIENT_PATH.match(path)
    if m and m.group(1) != own:
        raise forbidden()

    if path == "/api/portal/appointments":
        if method == "GET" and request.query_params.get("patientId") != own:
            raise forbidden()
        if method == "POST":
            try:
                data = await request.json()
            except Exception:
                data = {}
            if not isinstance(data, dict) or data.get("patientId") != own:
                raise forbidden()

    m = APPOINTMENT_PATH.match(path)
    if m:
        owner = await appointment_owner(m.group(1))
        if owner is not None and owner != own:
            raise forbidden()


async def authorize(request: Request) -> None:
    """Dépendance globale : vérifie le jeton, le rôle et le périmètre du patient."""
    roles = required_roles(request.method, request.url.path)
    if roles is None:
        return
    claims = decode_token(extract_token(request, request.url.path))
    if claims.get("role") not in roles:
        raise forbidden(f"Accès refusé pour le rôle « {claims.get('role')} »")
    request.state.user = claims
    if claims["role"] == "patient":
        await check_patient_scope(request, claims)