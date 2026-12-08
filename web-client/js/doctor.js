// ---------- Vue médecin (étape 7.3) ----------
// Ce fichier s'ajoute à api.js et app_client.js sans les modifier.

Object.assign(Api, {
  // Requête GraphQL via la Gateway (POST /graphql)
  graphql(query, variables) {
    return this.post("/graphql", { query, variables }).then((r) => {
      if (r && r.errors && r.errors.length) throw new Error(r.errors[0].message);
      return r.data;
    });
  },
  // Interventions d'urgence construites par l'orchestrateur
  interventions() { return this.get("/api/orchestrator/interventions"); },
});

const D = { optionsReady: false, selected: null, source: null, doctors: null };

const ACTS = [
  { code: "C", label: "C - Consultation généraliste (30 DT)" },
  { code: "CS", label: "CS - Consultation spécialiste (45 DT)" },
  { code: "K", label: "K - Acte chirurgical (120 DT)" },
  { code: "B", label: "B - Analyse biologique (25 DT)" },
  { code: "ECG", label: "ECG - Électrocardiogramme (40 DT)" },
];

const Q_PATIENTS = `
  query ($department: String, $pathology: String, $riskLevel: RiskLevel) {
    patients(department: $department, pathology: $pathology, riskLevel: $riskLevel) {
      id fullName age gender department pathology riskLevel
      latestVitals { heartRate spo2 temperature }
    }
  }`;

const Q_FILE = `
  query ($id: ID!) {
    patient(id: $id) {
      id fullName age gender department pathology riskLevel
      insurance { regime coverageRate active validUntil }
      currentTreatment { drug dose frequency }
      latestVitals { heartRate spo2 temperature fallDetected timestamp }
      vitalsHistory(limit: 5) { heartRate spo2 temperature fallDetected timestamp }
      recentAlerts(limit: 5) { id type severity message createdAt acknowledged }
      careSummary { total lastEventDate byKind { kind count } }
      careHistory(limit: 5) { id date kind description }
    }
  }`;

const M_ACK = `
  mutation ($id: ID!) {
    acknowledgeAlert(id: $id) { id acknowledged }
  }`;

function dMsg(text, isError) {
  const m = $("d-msg");
  m.textContent = text;
  m.className = isError ? "down" : "up";
}

function dEl(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

function dBadge(text) {
  return dEl("span", "badge " + String(text).toLowerCase(), text);
}

function fmtTime(v) {
  if (v === null || v === undefined || v === "") return "";
  const s = String(v);
  let x = v;
  if (/^\d+$/.test(s)) { x = Number(s); if (s.length <= 11) x *= 1000; }
  const d = new Date(x);
  return isNaN(d) ? s : d.toLocaleString("fr-FR");
}

// ----- Liste des patients et filtres -----

function dFillOptions(patients) {
  const fill = (id, values) => {
    const sel = $(id);
    [...new Set(values)].sort().forEach((v) => {
      const o = document.createElement("option");
      o.value = v;
      o.textContent = v;
      sel.appendChild(o);
    });
  };
  fill("d-dept", patients.map((p) => p.department));
  fill("d-path", patients.map((p) => p.pathology));
}

function dPatientLi(p) {
  const li = dEl("li");
  const head = dEl("strong", "", `${p.fullName} · ${p.age} ans `);
  head.appendChild(dBadge(p.riskLevel));
  li.appendChild(head);
  li.appendChild(dEl("div", "muted", `${p.department} · ${p.pathology}`));
  if (p.latestVitals) {
    const v = p.latestVitals;
    li.appendChild(dEl("div", "muted",
      `FC ${v.heartRate} bpm · SpO2 ${v.spo2} % · ${v.temperature} °C`));
  }
  const row = dEl("div", "row");
  row.appendChild(btn("Ouvrir la fiche", () => dOpenFile(p.id)));
  li.appendChild(row);
  return li;
}

async function dLoadPatients() {
  const list = $("d-patients");
  const vars = {
    department: $("d-dept").value || null,
    pathology: $("d-path").value || null,
    riskLevel: $("d-risk").value || null,
  };
  try {
    const data = await Api.graphql(Q_PATIENTS, vars);
    if (!D.optionsReady) { dFillOptions(data.patients); D.optionsReady = true; }
    list.innerHTML = "";
    if (!data.patients.length) {
      list.appendChild(dEl("li", "", "Aucun patient ne correspond aux filtres."));
      return;
    }
    data.patients.forEach((p) => list.appendChild(dPatientLi(p)));
  } catch (e) {
    dMsg("Patients : " + e.message, true);
  }
}

// ----- Fiche patient (une seule requête GraphQL) -----

function dSection(parent, title) {
  parent.appendChild(dEl("h3", "", title));
}

function dRenderFile(p) {
  const box = $("d-file");
  box.innerHTML = "";
  box.className = "card";

  const head = dEl("strong", "", `${p.fullName} `);
  head.appendChild(dBadge(p.riskLevel));
  box.appendChild(head);
  box.appendChild(dEl("div", "muted",
    `${p.age} ans · ${p.gender} · ${p.department} · ${p.pathology}`));

  dSection(box, "Assurance");
  const ins = p.insurance;
  box.appendChild(dEl("div", "",
    `${ins.regime} · couverture ${ins.coverageRate} % · ` +
    `${ins.active ? "droits actifs" : "droits expirés"} (jusqu'au ${ins.validUntil})`));

  dSection(box, "Dernières constantes");
  if (p.latestVitals) {
    const v = p.latestVitals;
    box.appendChild(dEl("div", "",
      `FC ${v.heartRate} bpm · SpO2 ${v.spo2} % · ${v.temperature} °C` +
      `${v.fallDetected ? " · chute détectée" : ""}`));
    box.appendChild(dEl("div", "muted", fmtTime(v.timestamp)));
  } else {
    box.appendChild(dEl("div", "muted", "Aucune mesure enregistrée."));
  }

  if (p.vitalsHistory && p.vitalsHistory.length > 1) {
    dSection(box, "Historique récent des constantes");
    const ul = dEl("ul", "plain");
    p.vitalsHistory.forEach((v) =>
      ul.appendChild(dEl("li", "",
        `${fmtTime(v.timestamp)} · FC ${v.heartRate} bpm · SpO2 ${v.spo2} % · ${v.temperature} °C` +
        `${v.fallDetected ? " · chute" : ""}`)));
    box.appendChild(ul);
  }

  dSection(box, "Traitement en cours");
  if (p.currentTreatment.length) {
    const ul = dEl("ul", "plain");
    p.currentTreatment.forEach((t) =>
      ul.appendChild(dEl("li", "", `${t.drug} ${t.dose} · ${t.frequency}`)));
    box.appendChild(ul);
  } else {
    box.appendChild(dEl("div", "muted", "Aucun traitement."));
  }

  dSection(box, "Alertes récentes");
  if (p.recentAlerts.length) {
    const ul = dEl("ul", "alerts");
    p.recentAlerts.forEach((a) => {
      const li = dEl("li");
      const t = dEl("strong", "", `${String(a.type).replaceAll("_", " ")} `);
      t.appendChild(dBadge(a.severity));
      li.appendChild(t);
      li.appendChild(dEl("div", "", a.message));
      li.appendChild(dEl("div", "muted",
        `${fmtTime(a.createdAt)} · ${a.acknowledged ? "acquittée" : "non acquittée"}`));
      if (!a.acknowledged) {
        const row = dEl("div", "row");
        row.appendChild(btn("Acquitter", () => dAck(a.id)));
        li.appendChild(row);
      }
      ul.appendChild(li);
    });
    box.appendChild(ul);
  } else {
    box.appendChild(dEl("div", "muted", "Aucune alerte."));
  }

  dSection(box, "Historique de soins");
  const s = p.careSummary;
  const kinds = s.byKind.map((k) => `${k.kind} (${k.count})`).join(", ");
  box.appendChild(dEl("div", "",
    `${s.total} acte(s)${kinds ? " : " + kinds : ""}` +
    `${s.lastEventDate ? " · dernier le " + fmtTime(s.lastEventDate) : ""}`));
  if (p.careHistory.length) {
    const ul = dEl("ul", "plain");
    p.careHistory.forEach((c) =>
      ul.appendChild(dEl("li", "", `${fmtTime(c.date)} · ${c.kind} · ${c.description}`)));
    box.appendChild(ul);
  }
}

// ----- Assurance CNAM (SOAP) -----

function dFmtMoney(v) {
  const n = Number(v);
  return Number.isFinite(n) ? n.toFixed(3) : String(v ?? "0");
}

function dRenderInsurance(patientId, rights, sheets) {
  const box = $("d-insurance");
  box.innerHTML = "";
  box.className = "card";

  const head = dEl("strong", "", `Droits CNAM · ${patientId} `);
  head.appendChild(dEl("span", "badge " + (rights.droitsValides ? "completed" : "critical"),
    rights.droitsValides ? "ACTIF" : "EXPIRÉ"));
  box.appendChild(head);
  box.appendChild(dEl("div", "muted",
    `${rights.regime} · taux ${rights.tauxCouverture} % · valable jusqu'au ${rights.dateValidite} · ${rights.motif}`));

  dSection(box, "Émettre une feuille de soins (SOAP)");
  const docLabel = dEl("label", "", "Médecin");
  const docSel = document.createElement("select");
  (D.doctors || []).forEach((doc) => {
    const o = document.createElement("option");
    o.value = doc.doctorId;
    o.textContent = `${doc.name} (${doc.department})`;
    docSel.appendChild(o);
  });
  docLabel.appendChild(docSel);

  const actLabel = dEl("label", "", "Acte médical");
  const actSel = document.createElement("select");
  ACTS.forEach((a) => {
    const o = document.createElement("option");
    o.value = a.code;
    o.textContent = a.label;
    actSel.appendChild(o);
  });
  actLabel.appendChild(actSel);

  const insMsg = dEl("p", "muted", "");
  const emitBtn = btn("Émettre la feuille de soins", async () => {
    insMsg.textContent = "Émission en cours…";
    insMsg.className = "muted";
    try {
      const f = await Api.emitFeuille({
        patientId,
        doctorId: docSel.value,
        codeActe: actSel.value,
      });
      dMsg(`Feuille ${f.numeroFeuille} émise (${dFmtMoney(f.montantRembourse)} DT remboursés).`);
      dLoadInsurance(patientId);
    } catch (e) {
      insMsg.textContent = e.message;
      insMsg.className = "down";
    }
  }, "primary");
  box.append(docLabel, actLabel, emitBtn, insMsg);

  dSection(box, `Feuilles de soins certifiées (${sheets.length})`);
  if (!sheets.length) {
    box.appendChild(dEl("div", "muted", "Aucune feuille de soins enregistrée."));
    return;
  }
  const ul = dEl("ul", "plain");
  sheets.forEach((f) => {
    ul.appendChild(dEl("li", "",
      `${f.numeroFeuille} · ${f.dateEmission} · ${f.codeActe} (${f.libelleActe}) · ` +
      `${dFmtMoney(f.montantActe)} DT · remb. ${f.tauxCouverture}% (${dFmtMoney(f.montantRembourse)} DT, ` +
      `reste ${dFmtMoney(f.resteACharge)} DT) · cert. ${String(f.certification || "").slice(0, 12)}…`));
  });
  box.appendChild(ul);

  if (sheets.length >= 2) {
    dSection(box, "Comparer deux garanties");
    const row = dEl("div", "row");
    const s1 = document.createElement("select");
    const s2 = document.createElement("select");
    sheets.forEach((f) => {
      const label = `${f.numeroFeuille} (${f.codeActe})`;
      s1.add(new Option(label, f.numeroFeuille));
      s2.add(new Option(label, f.numeroFeuille));
    });
    s2.selectedIndex = 1;
    const cmpOut = dEl("div", "muted", "");
    const cmpBtn = btn("Comparer", async () => {
      try {
        const c = await Api.compareGuarantees(patientId, s1.value, s2.value);
        cmpOut.className = "";
        cmpOut.textContent =
          `${c.numeroFeuille1} (${c.tauxCouverture1} %, ${dFmtMoney(c.montantRembourse1)} DT) vs ` +
          `${c.numeroFeuille2} (${c.tauxCouverture2} %, ${dFmtMoney(c.montantRembourse2)} DT) · ` +
          `écart ${dFmtMoney(c.ecartRemboursement)} DT · ${c.memeTaux ? "même taux" : "taux différent"}`;
      } catch (e) {
        cmpOut.className = "down";
        cmpOut.textContent = e.message;
      }
    });
    row.append(s1, s2, cmpBtn);
    box.append(row, cmpOut);
  }
}

async function dLoadInsurance(patientId) {
  try {
    if (!D.doctors) D.doctors = await Api.doctors();
    const [rights, rawSheets] = await Promise.all([
      Api.insuranceRights(patientId),
      Api.insuranceHistory(patientId),
    ]);
    const sheets = Array.isArray(rawSheets) ? rawSheets : (rawSheets ? [rawSheets] : []);
    dRenderInsurance(patientId, rights, sheets);
  } catch (e) {
    const box = $("d-insurance");
    box.className = "card down";
    box.textContent = "Assurance CNAM : " + e.message;
  }
}

async function dOpenFile(id) {
  D.selected = id;
  try {
    const data = await Api.graphql(Q_FILE, { id });
    dRenderFile(data.patient);
    dLoadInsurance(id);
    $("d-file").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (e) {
    dMsg("Fiche : " + e.message, true);
  }
}

async function dAck(alertId) {
  try {
    await Api.graphql(M_ACK, { id: alertId });
    dMsg("Alerte acquittée.");
    if (D.selected) dOpenFile(D.selected);
  } catch (e) {
    dMsg("Acquittement : " + e.message, true);
  }
}

// ----- Alertes en temps réel (SSE) -----

function dAlertLi(a) {
  const li = dEl("li");
  const t = dEl("strong", "", `${a.patientId} · ${String(a.type).replaceAll("_", " ")} `);
  t.appendChild(dBadge(a.severity));
  li.appendChild(t);
  li.appendChild(dEl("div", "", a.message));
  const v = a.vitals || {};
  li.appendChild(dEl("div", "muted",
    `${fmtTime(a.createdAt)} · FC ${v.heartRate} bpm · SpO2 ${v.spo2} % · ${v.temperature} °C`));
  return li;
}

function dOnAlert(raw) {
  let a;
  try { a = JSON.parse(raw); } catch { return; }
  const list = $("d-alerts");
  list.prepend(dAlertLi(a));
  while (list.children.length > 30) list.lastChild.remove();

  // L'orchestrateur enchaîne SOAP, REST puis GraphQL : on laisse un délai avant de relire.
  setTimeout(() => {
    dLoadPatients();
    dLoadInterventions();
    dLoadAmbulances();
    if (D.selected === a.patientId) dOpenFile(a.patientId);
  }, 4000);
}

function dConnect() {
  if (D.source) return;
  const status = $("d-sse");
  D.source = new EventSource(Api.alertsStreamUrl());
  D.source.onopen = () => { status.textContent = "connecté"; status.className = "up"; };
  D.source.onerror = () => { status.textContent = "reconnexion…"; status.className = "down"; };
  D.source.addEventListener("alert", (ev) => dOnAlert(ev.data));
}

function dDisconnect() {
  if (D.source) { D.source.close(); D.source = null; }
  const status = $("d-sse");
  status.textContent = "déconnecté";
  status.className = "";
}

// ----- Interventions d'urgence (orchestrateur) -----

async function dLoadInterventions() {
  const list = $("d-interventions");
  try {
    const r = await Api.interventions();
    const items = Array.isArray(r) ? r : (r.interventions || r.items || []);
    list.innerHTML = "";
    if (!items.length) {
      list.appendChild(dEl("li", "", "Aucune intervention pour le moment."));
      return;
    }
    items.slice(0, 10).forEach((i) => {
      const li = dEl("li");
      const head = dEl("strong", "", `${i.interventionId || "?"} · ${i.patientId || "?"} `);
      if (i.status) head.appendChild(dBadge(i.status));
      if (i.priority) {
        head.appendChild(document.createTextNode(" "));
        head.appendChild(dBadge(i.priority === "URGENTE" ? "CRITICAL" : "INFO"));
      }
      if (i.coverageStatus) {
        head.appendChild(document.createTextNode(" "));
        head.appendChild(dEl("span", "badge", i.coverageStatus));
      }
      li.appendChild(head);

      const alert = i.alert || {};
      if (alert.type || alert.message) {
        li.appendChild(dEl("div", "", `${alert.type || ""} : ${alert.message || ""}`));
      }
      const resources = [];
      if (i.appointment) {
        resources.push(`RDV ${i.appointment.id} (${i.appointment.doctorName} à ${i.appointment.time})`);
      }
      if (i.ambulance) {
        resources.push(`Ambulance ${i.ambulance.dispatchId} (ETA ${i.ambulance.etaMinutes} min)`);
      }
      if (i.coverageNote) resources.push(i.coverageNote);
      if (resources.length) {
        li.appendChild(dEl("div", "muted", resources.join(" · ")));
      }
      if (Array.isArray(i.steps) && i.steps.length) {
        const stepsWrap = dEl("div", "");
        i.steps.forEach((st) => {
          const row = dEl("div", "step-row");
          row.appendChild(dEl("span", "", `${st.service} · ${st.step}`));
          const right = dEl("span", st.status === "OK" ? "up" : "down",
            `${st.status} (${st.durationMs} ms)`);
          row.appendChild(right);
          stepsWrap.appendChild(row);
        });
        li.appendChild(stepsWrap);
      }

      const details = document.createElement("details");
      details.appendChild(dEl("summary", "", "JSON brut"));
      details.appendChild(dEl("pre", "", JSON.stringify(i, null, 2)));
      li.appendChild(details);
      list.appendChild(li);
    });
  } catch (e) {
    dMsg("Interventions : " + e.message, true);
  }
}

async function dLoadAmbulances() {
  const list = $("d-ambulances");
  if (!list) return;
  try {
    const items = await Api.ambulances();
    list.innerHTML = "";
    if (!items.length) {
      list.appendChild(dEl("li", "", "Aucune ambulance dépêchée."));
      return;
    }
    [...items].reverse().slice(0, 10).forEach((a) => {
      const li = dEl("li");
      const head = dEl("strong", "", `${a.dispatchId} · ${a.patientId} `);
      head.appendChild(dBadge("CRITICAL"));
      li.appendChild(head);
      li.appendChild(dEl("div", "", `${a.address} · ETA ${a.etaMinutes} min · ${a.status}`));
      li.appendChild(dEl("div", "muted", fmtTime(a.dispatchedAt)));
      list.appendChild(li);
    });
  } catch (e) {
    dMsg("Ambulances : " + e.message, true);
  }
}

// ----- Démarrage de la vue -----

function startDoctor() {
  dMsg("", false);
  dLoadPatients();
  dLoadInterventions();
  dLoadAmbulances();
  dConnect();
}

function stopDoctor() {
  dDisconnect();
}

$("d-dept").addEventListener("change", dLoadPatients);
$("d-path").addEventListener("change", dLoadPatients);
$("d-risk").addEventListener("change", dLoadPatients);
$("d-reset").addEventListener("click", () => {
  $("d-dept").value = "";
  $("d-path").value = "";
  $("d-risk").value = "";
  dLoadPatients();
});
$("d-refresh-int").addEventListener("click", () => {
  dLoadInterventions();
  dLoadAmbulances();
});