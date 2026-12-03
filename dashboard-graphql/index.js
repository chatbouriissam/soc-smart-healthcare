import { ApolloServer } from '@apollo/server';
import { startStandaloneServer } from '@apollo/server/standalone';
import { GraphQLError } from 'graphql';
import { readFileSync } from 'node:fs';
import { randomUUID } from 'node:crypto';

const PORT = 8003;

const typeDefs = readFileSync(new URL('./schema.graphql', import.meta.url), 'utf-8');
const data = JSON.parse(
  readFileSync(new URL('./patients.json', import.meta.url), 'utf-8')
);

// ---------- Données en mémoire ----------

const patients = new Map(data.patients.map((p) => [p.patientId, p]));

const hoursAgo = (h) => new Date(Date.now() - h * 3600 * 1000).toISOString();
const daysAgo = (d) => hoursAgo(d * 24);

// Historique de constantes : 4 relevés par patient, le dernier = valeurs de base
const BASE = {
  P001: { hr: 78, spo2: 96, temp: 36.8 },
  P002: { hr: 72, spo2: 95, temp: 36.9 },
  P003: { hr: 85, spo2: 97, temp: 36.7 },
  P004: { hr: 70, spo2: 98, temp: 36.6 },
  P005: { hr: 88, spo2: 91, temp: 37.0 },
};
const DELTAS = [4, -2, 3, 0];
const vitals = new Map();
for (const [id, base] of Object.entries(BASE)) {
  vitals.set(
    id,
    DELTAS.map((d, i) => ({
      heartRate: base.hr + d,
      spo2: base.spo2,
      temperature: base.temp,
      fallDetected: false,
      timestamp: hoursAgo((DELTAS.length - 1 - i) * 6),
    }))
  );
}

const alerts = [
  {
    id: 'A-SEED-1', patientId: 'P001', type: 'TACHYCARDIE', severity: 'CRITICAL',
    message: 'Fréquence cardiaque élevée : 152 bpm',
    createdAt: daysAgo(2), acknowledged: true,
  },
  {
    id: 'A-SEED-2', patientId: 'P005', type: 'DETRESSE_RESPIRATOIRE', severity: 'CRITICAL',
    message: 'Saturation en oxygène basse : 88 %',
    createdAt: daysAgo(1), acknowledged: false,
  },
];

let careSeq = 0;
const careEvent = (patientId, date, kind, description) => ({
  id: `CE-${++careSeq}`, patientId, date, kind, description,
});
const careEvents = [
  careEvent('P001', '2026-09-12T09:00:00.000Z', 'CONSULTATION', 'Consultation spécialiste (CS) - Dr. Amira Khelifi'),
  careEvent('P001', '2026-10-03T10:30:00.000Z', 'EXAMEN', 'Électrocardiogramme (ECG)'),
  careEvent('P001', '2026-10-15T08:00:00.000Z', 'PRESCRIPTION', 'Renouvellement Bisoprolol 5 mg et Furosémide 40 mg'),
  careEvent('P001', daysAgo(2), 'ALERTE', 'TACHYCARDIE : Fréquence cardiaque élevée : 152 bpm'),
  careEvent('P002', '2026-10-20T14:00:00.000Z', 'CONSULTATION', 'Consultation spécialiste (CS) - Dr. Walid Hamdi'),
  careEvent('P003', '2026-11-05T09:30:00.000Z', 'CONSULTATION', 'Consultation spécialiste (CS) - Dr. Amira Khelifi'),
  careEvent('P005', '2026-08-18T11:00:00.000Z', 'HOSPITALISATION', 'Hospitalisation 3 jours - exacerbation BPCO'),
  careEvent('P005', daysAgo(1), 'ALERTE', 'DETRESSE_RESPIRATOIRE : Saturation en oxygène basse : 88 %'),
];

// ---------- Outils ----------

const requirePatient = (id) => {
  const patient = patients.get(id);
  if (!patient) {
    throw new GraphQLError(`Patient inconnu : ${id}`, {
      extensions: { code: 'NOT_FOUND' },
    });
  }
  return patient;
};

const byDateDesc = (field) => (a, b) => new Date(b[field]) - new Date(a[field]);

const ageOf = (birthDate) => {
  const born = new Date(birthDate);
  const now = new Date();
  let age = now.getFullYear() - born.getFullYear();
  const hadBirthday =
    now.getMonth() > born.getMonth() ||
    (now.getMonth() === born.getMonth() && now.getDate() >= born.getDate());
  return hadBirthday ? age : age - 1;
};

const normalize = (s) =>
  s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

// ---------- Résolveurs ----------

const resolvers = {
  Query: {
    patient: (_, { id }) => requirePatient(id),

    patients: (_, { department, pathology, riskLevel }) =>
      [...patients.values()].filter(
        (p) =>
          (!department || normalize(p.department) === normalize(department)) &&
          (!pathology || normalize(p.pathology).includes(normalize(pathology))) &&
          (!riskLevel || p.riskLevel === riskLevel)
      ),

    alerts: (_, { severity, patientId, limit }) =>
      alerts
        .filter(
          (a) =>
            (!severity || a.severity === severity) &&
            (!patientId || a.patientId === patientId)
        )
        .sort(byDateDesc('createdAt'))
        .slice(0, limit),
  },

  Patient: {
    id: (p) => p.patientId,
    fullName: (p) => `${p.firstName} ${p.lastName}`,
    age: (p) => ageOf(p.birthDate),
    insurance: (p) => ({
      regime: p.cnam.regime,
      coverageRate: p.cnam.active ? p.cnam.coverageRate : 0,
      active: p.cnam.active,
      validUntil: p.cnam.validUntil,
    }),
    latestVitals: (p) => (vitals.get(p.patientId) ?? []).at(-1) ?? null,
    vitalsHistory: (p, { limit }) =>
      [...(vitals.get(p.patientId) ?? [])].reverse().slice(0, limit),
    recentAlerts: (p, { limit }) =>
      alerts
        .filter((a) => a.patientId === p.patientId)
        .sort(byDateDesc('createdAt'))
        .slice(0, limit),
    careHistory: (p, { limit, kind }) =>
      careEvents
        .filter((e) => e.patientId === p.patientId && (!kind || e.kind === kind))
        .sort(byDateDesc('date'))
        .slice(0, limit),
    careSummary: (p) => {
      const events = careEvents.filter((e) => e.patientId === p.patientId);
      const counts = new Map();
      for (const e of events) counts.set(e.kind, (counts.get(e.kind) ?? 0) + 1);
      return {
        total: events.length,
        lastEventDate: events.sort(byDateDesc('date'))[0]?.date ?? null,
        byKind: [...counts].map(([kind, count]) => ({ kind, count })),
      };
    },
  },

  Mutation: {
    recordVitals: (_, { input }) => {
      requirePatient(input.patientId);
      const reading = {
        heartRate: input.heartRate,
        spo2: input.spo2,
        temperature: input.temperature,
        fallDetected: input.fallDetected,
        timestamp: new Date().toISOString(),
      };
      vitals.set(input.patientId, [...(vitals.get(input.patientId) ?? []), reading]);
      return reading;
    },

    recordAlert: (_, { input }) => {
      requirePatient(input.patientId);
      // Idempotent : une alerte déjà enregistrée avec le même id est renvoyée telle quelle
      if (input.id) {
        const existing = alerts.find((a) => a.id === input.id);
        if (existing) return existing;
      }
      const alert = {
        id: input.id ?? randomUUID(),
        patientId: input.patientId,
        type: input.type,
        severity: input.severity,
        message: input.message,
        createdAt: new Date().toISOString(),
        acknowledged: false,
      };
      alerts.push(alert);
      careEvents.push(
        careEvent(alert.patientId, alert.createdAt, 'ALERTE', `${alert.type} : ${alert.message}`)
      );
      return alert;
    },

    acknowledgeAlert: (_, { id }) => {
      const alert = alerts.find((a) => a.id === id);
      if (!alert) {
        throw new GraphQLError(`Alerte inconnue : ${id}`, {
          extensions: { code: 'NOT_FOUND' },
        });
      }
      alert.acknowledged = true;
      return alert;
    },
  },
};

// ---------- Démarrage ----------

const server = new ApolloServer({ typeDefs, resolvers });
const { url } = await startStandaloneServer(server, { listen: { port: PORT } });
console.log(`Service GraphQL du tableau de bord démarré sur ${url}`);