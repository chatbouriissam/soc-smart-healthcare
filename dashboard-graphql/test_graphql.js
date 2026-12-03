const URL = 'http://localhost:8003/';
let passed = 0;
let failed = 0;

async function gql(query, variables = {}) {
  const res = await fetch(URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ query, variables }),
  });
  return res.json();
}

function check(name, condition, detail = '') {
  if (condition) {
    passed++;
    console.log(`  PASS  ${name}`);
  } else {
    failed++;
    console.log(`  FAIL  ${name}  ${detail}`);
  }
}

const ids = (list) => list.map((p) => p.id).sort().join(',');

console.log('\n--- Fiche patient en une requête');
let r = await gql(`{
  patient(id: "P001") {
    fullName age riskLevel
    insurance { regime coverageRate active }
    currentTreatment { drug }
    latestVitals { heartRate spo2 }
    recentAlerts(limit: 3) { type acknowledged }
  }
}`);
const p1 = r.data?.patient;
check('Nom complet', p1?.fullName === 'Ahmed Ben Salah', JSON.stringify(r));
check('Âge calculé', typeof p1?.age === 'number' && p1.age > 60);
check('Assurance 80 %', p1?.insurance.coverageRate === 80 && p1.insurance.active);
check('2 médicaments', p1?.currentTreatment.length === 2);
check('Dernières constantes', p1?.latestVitals.heartRate === 78 && p1.latestVitals.spo2 === 96);
check('Alerte TACHYCARDIE présente',
  p1?.recentAlerts.some((a) => a.type === 'TACHYCARDIE'));

console.log('\n--- Filtrage dynamique');
r = await gql('{ patients(department: "Cardiologie") { id } }');
check('Service Cardiologie -> P001, P003', ids(r.data.patients) === 'P001,P003');

r = await gql('{ patients(riskLevel: HIGH) { id } }');
check('Risque HIGH -> P001, P003, P005', ids(r.data.patients) === 'P001,P003,P005');

r = await gql('{ patients(department: "pneumologie", riskLevel: HIGH) { id } }');
check('Pneumologie + HIGH (sans accent ni majuscule) -> P005',
  ids(r.data.patients) === 'P005');

r = await gql('{ patients(pathology: "asthme") { id } }');
check('Pathologie "asthme" -> P002', ids(r.data.patients) === 'P002');

r = await gql('{ patients { id } }');
check('Sans filtre -> 5 patients', r.data.patients.length === 5);

console.log('\n--- Agrégation de l\'historique de soins');
r = await gql(`{
  patient(id: "P001") {
    careSummary { total lastEventDate byKind { kind count } }
    careHistory(limit: 2) { kind }
  }
}`);
const p1c = r.data?.patient;
check('Résumé : 4 événements', p1c?.careSummary.total === 4, JSON.stringify(r));
check('Résumé : 4 types distincts', p1c?.careSummary.byKind.length === 4);
check('Historique limité à 2', p1c?.careHistory.length === 2);

r = await gql('{ patient(id: "P001") { careHistory(kind: "EXAMEN") { description } } }');
check('Filtre par type EXAMEN -> 1 événement (ECG)',
  r.data.patient.careHistory.length === 1
    && r.data.patient.careHistory[0].description.includes('ECG'));

r = await gql('{ patient(id: "P001") { vitalsHistory(limit: 2) { heartRate } } }');
check('Historique de constantes limité à 2, le plus récent d\'abord',
  r.data.patient.vitalsHistory.length === 2
    && r.data.patient.vitalsHistory[0].heartRate === 78);

console.log('\n--- Mutations (utilisées par l\'orchestrateur)');
r = await gql(`mutation {
  recordVitals(input: { patientId: "P004", heartRate: 150, spo2: 94, temperature: 37.2 }) {
    heartRate
  }
}`);
check('recordVitals', r.data?.recordVitals.heartRate === 150, JSON.stringify(r));

r = await gql('{ patient(id: "P004") { latestVitals { heartRate } } }');
check('Les nouvelles constantes deviennent les dernières',
  r.data.patient.latestVitals.heartRate === 150);

const alertMutation = `mutation {
  recordAlert(input: {
    id: "A-TEST-1", patientId: "P003", type: "CHUTE",
    severity: CRITICAL, message: "Chute détectée"
  }) { id patientId severity acknowledged }
}`;
r = await gql(alertMutation);
check('recordAlert', r.data?.recordAlert.id === 'A-TEST-1'
  && r.data.recordAlert.acknowledged === false, JSON.stringify(r));

await gql(alertMutation);
r = await gql('{ alerts(patientId: "P003") { id } }');
check('recordAlert idempotent (même id enregistré une seule fois)',
  r.data.alerts.filter((a) => a.id === 'A-TEST-1').length === 1);

r = await gql('{ patient(id: "P003") { careHistory(kind: "ALERTE") { id } } }');
check('L\'alerte apparaît dans l\'historique de soins', r.data.patient.careHistory.length === 1);

r = await gql('{ alerts(severity: CRITICAL) { id severity } }');
check('Filtre alerts(severity: CRITICAL)',
  r.data.alerts.length >= 3 && r.data.alerts.every((a) => a.severity === 'CRITICAL'));

r = await gql('mutation { acknowledgeAlert(id: "A-SEED-2") { acknowledged } }');
check('acknowledgeAlert', r.data?.acknowledgeAlert.acknowledged === true, JSON.stringify(r));

console.log('\n--- Erreurs');
r = await gql('{ patient(id: "P999") { fullName } }');
check('Patient inconnu -> NOT_FOUND', r.errors?.[0].extensions.code === 'NOT_FOUND');

r = await gql('mutation { acknowledgeAlert(id: "XXX") { id } }');
check('Alerte inconnue -> NOT_FOUND', r.errors?.[0].extensions.code === 'NOT_FOUND');

r = await gql('{ alerts(severity: URGENT) { id } }');
check('Valeur d\'enum invalide rejetée', Boolean(r.errors));

r = await gql('{ patient(id: "P001") { champInexistant } }');
check('Champ inexistant rejeté', Boolean(r.errors));

console.log(`\n=== Résultat : ${passed} réussis, ${failed} échecs`);