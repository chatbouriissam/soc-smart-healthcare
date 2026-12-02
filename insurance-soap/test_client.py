from zeep import Client
from zeep.exceptions import Fault
from zeep.helpers import serialize_object

WSDL = "http://localhost:8001/soap?wsdl"

client = Client(WSDL)
svc = client.service


def fault_code(fault):
    """Extrait le code métier (ex. DROITS_EXPIRES) du détail de la Fault."""
    if fault.detail is None:
        return "?"
    for el in fault.detail.iter():
        if isinstance(el.tag, str) and el.tag.endswith("}code"):
            return el.text
    return "?"


def run(title, func, *args):
    print(f"\n=== {title}")
    try:
        result = serialize_object(func(*args))
        if isinstance(result, dict) and "feuille" in result:
            result = result["feuille"]
        if isinstance(result, list):
            for row in result:
                print(f"  {row['numeroFeuille']} | {row['dateEmission']} | "
                      f"{row['codeActe']} | {row['montantActe']} DT | "
                      f"taux {row['tauxCouverture']}% | "
                      f"remboursé {row['montantRembourse']} DT")
        else:
            for key, value in result.items():
                print(f"  {key}: {value}")
    except Fault as fault:
        print(f"  FAULT [{fault_code(fault)}] {fault.message}")


# 1. Vérification des droits
run("verifierDroitsCNAM P001 (80 %)", svc.verifierDroitsCNAM, "P001", "CS")
run("verifierDroitsCNAM P003 (50 %)", svc.verifierDroitsCNAM, "P003", "CS")
run("verifierDroitsCNAM P005 (droits expirés)", svc.verifierDroitsCNAM, "P005", "CS")

# 2. Émission de feuilles de soins
run("emettreFeuilleDeSoins P001 / D001 / ECG", svc.emettreFeuilleDeSoins,
    "P001", "D001", "ECG")
run("emettreFeuilleDeSoins P005 (doit échouer)", svc.emettreFeuilleDeSoins,
    "P005", "D002", "CS")

# 3. Historique
run("consulterHistorique P001", svc.consulterHistorique, "P001")

# 4. Comparaison de garanties
run("comparerGaranties P001 (FS-2026-0001 vs FS-2026-0002)",
    svc.comparerGaranties, "P001", "FS-2026-0001", "FS-2026-0002")

# 5. Cas d'erreur
run("Patient inconnu", svc.verifierDroitsCNAM, "P999", "CS")
run("Acte inconnu", svc.verifierDroitsCNAM, "P001", "ZZZ")
run("Feuille inconnue", svc.comparerGaranties, "P001", "FS-0000", "FS-2026-0001")