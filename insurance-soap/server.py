import hashlib
import json
from datetime import date
from pathlib import Path

from fastapi import FastAPI, Request, Response
from lxml import etree

NS = "http://soc.hospital.tn/insurance"
SOAP_ENV = "http://schemas.xmlsoap.org/soap/envelope/"
BASE = Path(__file__).parent

with open(BASE / "patients.json", encoding="utf-8") as f:
    DATA = json.load(f)

PATIENTS = {p["patientId"]: p for p in DATA["patients"]}
DOCTORS = {d["doctorId"]: d for d in DATA["doctors"]}
ACTS = {a["code"]: a for a in DATA["medicalActs"]}

app = FastAPI(title="Service SOAP - Assurance CNAM")

# Parseur sécurisé : pas d'entités externes (protection XXE), pas de réseau
XML_PARSER = etree.XMLParser(resolve_entities=False, no_network=True)

FEUILLE_FIELDS = [
    "numeroFeuille", "patientId", "doctorId", "codeActe", "libelleActe",
    "montantActe", "tauxCouverture", "montantRembourse", "resteACharge",
    "dateEmission", "certification",
]
MONEY_FIELDS = {"montantActe", "montantRembourse", "resteACharge"}


# ---------- Erreurs SOAP ----------

class SoapFault(Exception):
    def __init__(self, code, message, faultcode="soap:Client"):
        super().__init__(message)
        self.code = code
        self.message = message
        self.faultcode = faultcode


# ---------- Outils XML ----------

def child_text(parent, name, required=True):
    for child in parent:
        if isinstance(child.tag, str) and etree.QName(child).localname == name:
            return (child.text or "").strip()
    if required:
        raise SoapFault("CHAMP_MANQUANT", f"Champ obligatoire manquant : {name}")
    return ""


def add(parent, name, value):
    el = etree.SubElement(parent, f"{{{NS}}}{name}")
    if isinstance(value, bool):
        el.text = "true" if value else "false"
    elif isinstance(value, float):
        el.text = f"{value:.3f}"
    else:
        el.text = str(value)
    return el


def new_response(name):
    return etree.Element(f"{{{NS}}}{name}", nsmap={"tns": NS})


def append_feuille(parent, feuille, tag="feuille"):
    el = etree.SubElement(parent, f"{{{NS}}}{tag}")
    for key in FEUILLE_FIELDS:
        add(el, key, feuille[key])


def envelope(child):
    env = etree.Element(f"{{{SOAP_ENV}}}Envelope", nsmap={"soap": SOAP_ENV})
    body = etree.SubElement(env, f"{{{SOAP_ENV}}}Body")
    body.append(child)
    return env


def to_response(env, status=200):
    xml = etree.tostring(env, xml_declaration=True, encoding="utf-8")
    return Response(content=xml, status_code=status,
                    media_type="text/xml; charset=utf-8")


def fault_response(fault: SoapFault):
    el = etree.Element(f"{{{SOAP_ENV}}}Fault")
    etree.SubElement(el, "faultcode").text = fault.faultcode
    etree.SubElement(el, "faultstring").text = fault.message
    detail = etree.SubElement(el, "detail")
    service_fault = etree.SubElement(detail, f"{{{NS}}}ServiceFault",
                                     nsmap={"tns": NS})
    add(service_fault, "code", fault.code)
    add(service_fault, "message", fault.message)
    return to_response(envelope(el), status=500)


# ---------- Données métier ----------

HISTORY = []
_counter = {"n": 0}


def get_patient(patient_id):
    patient = PATIENTS.get(patient_id)
    if patient is None:
        raise SoapFault("PATIENT_INCONNU", f"Patient inconnu : {patient_id}")
    return patient


def create_feuille(patient, doctor_id, act_code, emission=None):
    act = ACTS[act_code]
    taux = patient["cnam"]["coverageRate"]
    montant = float(act["tariff"])
    rembourse = round(montant * taux / 100, 3)
    reste = round(montant - rembourse, 3)
    _counter["n"] += 1
    numero = f"FS-2026-{_counter['n']:04d}"
    emission = emission or date.today().isoformat()

    # Signature de certification de la feuille de soins
    payload = "|".join([numero, patient["patientId"], doctor_id, act_code,
                        f"{montant:.3f}", str(taux), emission])
    certification = hashlib.sha256(payload.encode("utf-8")).hexdigest()

    feuille = {
        "numeroFeuille": numero,
        "patientId": patient["patientId"],
        "doctorId": doctor_id,
        "codeActe": act_code,
        "libelleActe": act["label"],
        "montantActe": montant,
        "tauxCouverture": taux,
        "montantRembourse": rembourse,
        "resteACharge": reste,
        "dateEmission": emission,
        "certification": certification,
    }
    HISTORY.append(feuille)
    return feuille


# Historique de départ
create_feuille(PATIENTS["P001"], "D001", "CS", "2026-09-12")
create_feuille(PATIENTS["P001"], "D001", "ECG", "2026-10-03")
create_feuille(PATIENTS["P002"], "D002", "CS", "2026-10-20")
create_feuille(PATIENTS["P003"], "D001", "CS", "2026-11-05")


# ---------- Opérations SOAP ----------

def op_verifier_droits(req):
    patient = get_patient(child_text(req, "patientId"))
    code = child_text(req, "codeActe", required=False)
    if code and code not in ACTS:
        raise SoapFault("ACTE_INCONNU", f"Acte médical inconnu : {code}")

    cnam = patient["cnam"]
    valid = bool(cnam["active"])
    resp = new_response("verifierDroitsCNAMResponse")
    add(resp, "patientId", patient["patientId"])
    add(resp, "droitsValides", valid)
    add(resp, "regime", cnam["regime"])
    add(resp, "tauxCouverture", cnam["coverageRate"] if valid else 0)
    add(resp, "dateValidite", cnam["validUntil"])
    add(resp, "motif", "Droits ouverts" if valid
        else f"Droits expirés depuis le {cnam['validUntil']}")
    return resp


def op_emettre_feuille(req):
    patient = get_patient(child_text(req, "patientId"))
    doctor_id = child_text(req, "doctorId")
    code = child_text(req, "codeActe")
    if doctor_id not in DOCTORS:
        raise SoapFault("MEDECIN_INCONNU", f"Médecin inconnu : {doctor_id}")
    if code not in ACTS:
        raise SoapFault("ACTE_INCONNU", f"Acte médical inconnu : {code}")
    if not patient["cnam"]["active"]:
        raise SoapFault("DROITS_EXPIRES",
                        f"Droits CNAM expirés pour le patient {patient['patientId']}")

    feuille = create_feuille(patient, doctor_id, code)
    resp = new_response("emettreFeuilleDeSoinsResponse")
    append_feuille(resp, feuille)
    return resp


def op_consulter_historique(req):
    patient = get_patient(child_text(req, "patientId"))
    rows = sorted((h for h in HISTORY if h["patientId"] == patient["patientId"]),
                  key=lambda h: h["dateEmission"])
    resp = new_response("consulterHistoriqueResponse")
    for feuille in rows:
        append_feuille(resp, feuille)
    return resp


def op_comparer_garanties(req):
    patient = get_patient(child_text(req, "patientId"))
    n1 = child_text(req, "numeroFeuille1")
    n2 = child_text(req, "numeroFeuille2")

    def find(numero):
        for h in HISTORY:
            if h["numeroFeuille"] == numero and h["patientId"] == patient["patientId"]:
                return h
        raise SoapFault("FEUILLE_INCONNUE", f"Feuille de soins inconnue : {numero}")

    f1, f2 = find(n1), find(n2)
    resp = new_response("comparerGarantiesResponse")
    add(resp, "numeroFeuille1", n1)
    add(resp, "numeroFeuille2", n2)
    add(resp, "tauxCouverture1", f1["tauxCouverture"])
    add(resp, "tauxCouverture2", f2["tauxCouverture"])
    add(resp, "montantRembourse1", f1["montantRembourse"])
    add(resp, "montantRembourse2", f2["montantRembourse"])
    add(resp, "ecartRemboursement",
        round(f2["montantRembourse"] - f1["montantRembourse"], 3))
    add(resp, "memeTaux", f1["tauxCouverture"] == f2["tauxCouverture"])
    return resp


OPERATIONS = {
    "verifierDroitsCNAM": op_verifier_droits,
    "emettreFeuilleDeSoins": op_emettre_feuille,
    "consulterHistorique": op_consulter_historique,
    "comparerGaranties": op_comparer_garanties,
}


# ---------- Routes HTTP ----------

@app.get("/soap")
def wsdl(request: Request):
    location = str(request.base_url).rstrip("/") + "/soap"
    text = (BASE / "insurance.wsdl").read_text(encoding="utf-8")
    text = text.replace("__NS__", NS).replace("__LOCATION__", location)
    return Response(content=text, media_type="text/xml; charset=utf-8")


@app.post("/soap")
async def soap(request: Request):
    raw = await request.body()
    try:
        env = etree.fromstring(raw, XML_PARSER)
        body = env.find(f"{{{SOAP_ENV}}}Body")
        op_el = next(c for c in body if isinstance(c.tag, str))
        op_name = etree.QName(op_el).localname
    except (etree.XMLSyntaxError, StopIteration, TypeError, AttributeError):
        return fault_response(SoapFault("REQUETE_INVALIDE",
                                        "Enveloppe SOAP invalide"))

    handler = OPERATIONS.get(op_name)
    if handler is None:
        return fault_response(SoapFault("OPERATION_INCONNUE",
                                        f"Opération inconnue : {op_name}"))
    try:
        result = handler(op_el)
        print(f"[SOAP] {op_name} -> OK", flush=True)
        return to_response(envelope(result))
    except SoapFault as fault:
        print(f"[SOAP] {op_name} -> FAULT {fault.code}", flush=True)
        return fault_response(fault)


@app.get("/health")
def health():
    return {"status": "UP", "service": "insurance-soap"}