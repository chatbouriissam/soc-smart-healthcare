const views = {
  login: document.getElementById("view-login"),
  patient: document.getElementById("view-patient"),
  doctor: document.getElementById("view-doctor"),
  admin: document.getElementById("view-admin"),
};
let healthTimer = null;
let eventSource = null;

function $(id) { return document.getElementById(id); }

// ---------- Rôles ----------
function showRole(role) {
  Object.entries(views).forEach(([name, el]) => {
    if (el) el.hidden = name !== role;
  });

  if (role === "admin") startAdmin(); else stopAdmin();
  if (role === "doctor") {
    if (typeof startDoctor === "function") startDoctor();
  } else {
    if (typeof stopDoctor === "function") stopDoctor();
  }
  if (role === "patient") startPatient();
}

// ---------- Vue administrateur ----------
async function refreshHealth() {
  const box = $("services");
  const global = $("global-status");
  try {
    const h = await Api.health();
    global.textContent = h.status;
    global.className = h.status === "UP" ? "up" : "down";
    box.innerHTML = "";
    Object.entries(h.services).forEach(([name, s]) => {
      const card = document.createElement("div");
      card.className = "card";
      const cls = s.status === "UP" ? "up" : "down";
      card.innerHTML = `<strong>${name}</strong><br>
        <span class="${cls}">${s.status}</span>
        <span class="muted"> · ${s.latencyMs} ms</span>`;
      box.appendChild(card);
    });
  } catch (e) {
    global.textContent = "Gateway injoignable";
    global.className = "down";
    box.innerHTML = `<p class="muted">${e.message}</p>`;
  }
}

function addAlert(raw) {
  let a;
  try { a = JSON.parse(raw); } catch { a = null; }

  const li = document.createElement("li");
  if (!a) {
    li.textContent = raw;
  } else {
    const heure = new Date(a.createdAt || Date.now()).toLocaleTimeString("fr-FR");
    const v = a.vitals || {};

    const titre = document.createElement("strong");
    titre.textContent = `${a.patientId} · ${String(a.type).replaceAll("_", " ")}`;

    const badge = document.createElement("span");
    badge.className = "badge " + String(a.severity || "").toLowerCase();
    badge.textContent = a.severity;

    const msg = document.createElement("div");
    msg.textContent = a.message;

    const detail = document.createElement("div");
    detail.className = "muted";
    detail.textContent =
      `${heure} · FC ${v.heartRate} bpm · SpO2 ${v.spo2} % · ${v.temperature} °C`;

    li.append(titre, " ", badge, msg, detail);
  }

  const list = $("alerts");
  list.prepend(li);
  while (list.children.length > 30) list.lastChild.remove();
}

function connectStream() {
  const status = $("sse-status");
  eventSource = new EventSource(Api.alertsStreamUrl());
  eventSource.onopen = () => { status.textContent = "connecté"; status.className = "up"; };
  eventSource.onerror = () => { status.textContent = "reconnexion…"; status.className = "down"; };
  const handler = (ev) => addAlert(ev.data);
  eventSource.onmessage = handler;
  eventSource.addEventListener("alert", handler);
}

function startAdmin() {
  refreshHealth();
  healthTimer = setInterval(refreshHealth, 5000);
  if (!eventSource) connectStream();
}

function stopAdmin() {
  clearInterval(healthTimer);
  healthTimer = null;
  if (eventSource) { eventSource.close(); eventSource = null; }
  const status = $("sse-status");
  if (status) { status.textContent = "déconnecté"; status.className = ""; }
}

async function sendVitals(vitals) {
  const out = $("send-result");
  out.textContent = "Envoi…";
  try {
    const r = await Api.sendVitals(vitals);
    out.textContent = "Réponse : " + JSON.stringify(r);
  } catch (e) {
    out.textContent = "Erreur : " + e.message;
  }
}

$("btn-send").addEventListener("click", () => {
  sendVitals({
    patientId: $("v-patient").value,
    heartRate: Number($("v-hr").value),
    spo2: Number($("v-spo2").value),
    temperature: Number($("v-temp").value),
    fallDetected: $("v-fall").checked,
  });
});

$("btn-critical").addEventListener("click", () => {
  sendVitals({
    patientId: $("v-patient").value,
    heartRate: 155,
    spo2: 85,
    temperature: 36.8,
    fallDetected: $("v-fall").checked,
  });
});

// ---------- Vue patient ----------
const P = { chosenTime: null, editingId: null, ready: false };

function todayStr() { return new Date().toLocaleDateString("sv-SE"); }

function pMsg(text, isError) {
  const m = $("p-msg");
  m.textContent = text;
  m.className = isError ? "down" : "up";
}

function btn(label, onClick, cls) {
  const b = document.createElement("button");
  b.textContent = label;
  if (cls) b.className = cls;
  b.addEventListener("click", onClick);
  return b;
}

function itemLi(title, detail, buttons, cls) {
  const li = document.createElement("li");
  if (cls) li.className = cls;
  const t = document.createElement("strong");
  t.textContent = title;
  const d = document.createElement("div");
  d.className = "muted";
  d.textContent = detail;
  li.append(t, d);
  if (buttons && buttons.length) {
    const row = document.createElement("div");
    row.className = "row";
    buttons.forEach((b) => row.appendChild(b));
    li.appendChild(row);
  }
  return li;
}

async function startPatient() {
  const user = Api.getUser();
  if (user && user.patientId) {
    $("p-patient").value = user.patientId;
    $("p-patient").disabled = true;
  } else {
    $("p-patient").disabled = false;
  }
  resetBooking();
  $("p-slots").innerHTML = "";
  if (!P.ready) {
    try {
      const doctors = await Api.doctors();
      const sel = $("p-doctor");
      sel.innerHTML = "";
      doctors.forEach((d) => {
        const o = document.createElement("option");
        o.value = d.doctorId;
        o.textContent = `${d.name} (${d.department})`;
        sel.appendChild(o);
      });
      $("p-date").value = todayStr();
      P.ready = true;
    } catch (e) {
      pMsg("Impossible de charger les médecins : " + e.message, true);
      return;
    }
  }
  loadPatientData();
}

function loadPatientData() {
  pMsg("", false);
  loadProfile();
  loadAppointments();
  loadPrescriptions();
}

async function loadProfile() {
  try {
    const p = await Api.profile($("p-patient").value);
    $("p-identity").textContent =
      `${p.firstName} ${p.lastName} · ${p.gender} · né(e) le ${p.birthDate} · ${p.department}`;
    $("p-phone").value = p.phone || "";
    $("p-address").value = p.address || "";
    $("p-email").value = p.email || "";
  } catch (e) {
    pMsg("Profil : " + e.message, true);
  }
}

async function saveProfile() {
  const email = $("p-email").value.trim();
  try {
    await Api.updateProfile($("p-patient").value, {
      phone: $("p-phone").value.trim(),
      address: $("p-address").value.trim(),
      email: email === "" ? null : email,
    });
    pMsg("Coordonnées enregistrées.");
    loadProfile();
  } catch (e) {
    pMsg("Profil : " + e.message, true);
  }
}

async function loadSlots() {
  const box = $("p-slots");
  box.innerHTML = "";
  P.chosenTime = null;
  $("p-chosen").textContent = "aucun";
  const doctorId = $("p-doctor").value;
  const date = $("p-date").value;
  if (!doctorId || !date) { pMsg("Choisis un médecin et une date.", true); return; }
  try {
    const r = await Api.slots(doctorId, date);
    if (!r.slots.length) { box.textContent = "Aucun créneau disponible ce jour-là."; return; }
    r.slots.forEach((s) => {
      const b = btn(s, () => chooseSlot(s));
      b.dataset.time = s;
      box.appendChild(b);
    });
  } catch (e) {
    pMsg("Créneaux : " + e.message, true);
  }
}

function chooseSlot(time) {
  P.chosenTime = time;
  $("p-chosen").textContent = `${$("p-date").value} à ${time}`;
  document.querySelectorAll("#p-slots button").forEach((b) => {
    b.classList.toggle("active", b.dataset.time === time);
  });
}

function resetBooking() {
  P.editingId = null;
  P.chosenTime = null;
  $("p-reason").value = "";
  $("p-chosen").textContent = "aucun";
  $("p-booking-title").textContent = "Prendre un rendez-vous";
  $("p-book").textContent = "Confirmer le rendez-vous";
  $("p-cancel-edit").hidden = true;
  $("p-doctor").disabled = false;
}

function startEdit(a) {
  P.editingId = a.id;
  P.chosenTime = null;
  $("p-doctor").value = a.doctorId;
  $("p-doctor").disabled = true;
  $("p-date").value = a.date;
  $("p-reason").value = a.reason;
  $("p-booking-title").textContent = `Modifier le rendez-vous du ${a.date} à ${a.time}`;
  $("p-book").textContent = "Enregistrer la modification";
  $("p-cancel-edit").hidden = false;
  loadSlots();
  $("p-booking-title").scrollIntoView({ behavior: "smooth" });
  pMsg("Choisis un nouveau créneau, ou modifie seulement le motif.");
}

async function submitBooking() {
  const reason = $("p-reason").value.trim();
  if (reason.length < 3) { pMsg("Le motif doit contenir au moins 3 caractères.", true); return; }
  try {
    if (P.editingId) {
      const body = { reason };
      if (P.chosenTime) { body.date = $("p-date").value; body.time = P.chosenTime; }
      await Api.updateAppointment(P.editingId, body);
      pMsg("Rendez-vous modifié.");
    } else {
      if (!P.chosenTime) { pMsg("Choisis un créneau.", true); return; }
      await Api.bookAppointment({
        patientId: $("p-patient").value,
        doctorId: $("p-doctor").value,
        date: $("p-date").value,
        time: P.chosenTime,
        reason,
      });
      pMsg("Rendez-vous confirmé.");
    }
    resetBooking();
    loadAppointments();
    loadSlots();
  } catch (e) {
    pMsg("Rendez-vous : " + e.message, true);
  }
}

async function cancelAppointment(a) {
  if (!confirm(`Annuler le rendez-vous du ${a.date} à ${a.time} ?`)) return;
  try {
    await Api.cancelAppointment(a.id);
    pMsg("Rendez-vous annulé.");
    if (P.editingId === a.id) resetBooking();
    loadAppointments();
    loadSlots();
  } catch (e) {
    pMsg("Annulation : " + e.message, true);
  }
}

async function loadAppointments() {
  const list = $("p-appointments");
  list.innerHTML = "";
  try {
    const apps = await Api.appointments($("p-patient").value);
    if (!apps.length) { list.appendChild(itemLi("Aucun rendez-vous", "", [])); return; }
    apps.sort((x, y) => (x.date + x.time).localeCompare(y.date + y.time));
    apps.forEach((a) => {
      const cancelled = a.status === "CANCELLED";
      const buttons = cancelled ? [] : [
        btn("Modifier", () => startEdit(a)),
        btn("Annuler", () => cancelAppointment(a), "danger"),
      ];
      list.appendChild(itemLi(
        `${a.date} à ${a.time} · ${a.doctorName}`,
        `${a.reason} · ${a.type} · ${a.status}`,
        buttons,
        cancelled ? "cancelled" : "",
      ));
    });
  } catch (e) {
    pMsg("Rendez-vous : " + e.message, true);
  }
}

async function loadPrescriptions() {
  const list = $("p-prescriptions");
  list.innerHTML = "";
  try {
    const items = await Api.prescriptions($("p-patient").value);
    if (!items.length) { list.appendChild(itemLi("Aucune ordonnance", "", [])); return; }
    items.forEach((p) => {
      list.appendChild(itemLi(
        `${p.drug} · ${p.dose}`,
        `${p.frequency} · ${p.doctorName} · ${p.date}`,
        [],
      ));
    });
  } catch (e) {
    pMsg("Ordonnances : " + e.message, true);
  }
}

$("p-patient").addEventListener("change", () => {
  resetBooking();
  $("p-slots").innerHTML = "";
  loadPatientData();
});
$("p-save-profile").addEventListener("click", saveProfile);
$("p-load-slots").addEventListener("click", loadSlots);
$("p-book").addEventListener("click", submitBooking);
$("p-cancel-edit").addEventListener("click", () => {
  resetBooking();
  $("p-slots").innerHTML = "";
  pMsg("", false);
});