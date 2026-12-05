const views = {
  patient: document.getElementById("view-patient"),
  doctor: document.getElementById("view-doctor"),
  admin: document.getElementById("view-admin"),
};
let healthTimer = null;
let eventSource = null;

// ---------- Rôles ----------
function showRole(role) {
  Object.entries(views).forEach(([name, el]) => { el.hidden = name !== role; });
  document.querySelectorAll("#roles button").forEach((b) => {
    b.classList.toggle("active", b.dataset.role === role);
  });
  sessionStorage.setItem("role", role);

  if (role === "admin") startAdmin(); else stopAdmin();
}

document.querySelectorAll("#roles button").forEach((b) => {
  b.addEventListener("click", () => showRole(b.dataset.role));
});

// ---------- Vue administrateur ----------
async function refreshHealth() {
  const box = document.getElementById("services");
  const global = document.getElementById("global-status");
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

  const list = document.getElementById("alerts");
  list.prepend(li);
  while (list.children.length > 30) list.lastChild.remove();
}

function connectStream() {
  const status = document.getElementById("sse-status");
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
}

async function sendVitals(vitals) {
  const out = document.getElementById("send-result");
  out.textContent = "Envoi…";
  try {
    const r = await Api.sendVitals(vitals);
    out.textContent = "Réponse : " + JSON.stringify(r);
  } catch (e) {
    out.textContent = "Erreur : " + e.message;
  }
}

document.getElementById("btn-send").addEventListener("click", () => {
  sendVitals({
    patientId: document.getElementById("v-patient").value,
    heartRate: Number(document.getElementById("v-hr").value),
    spo2: Number(document.getElementById("v-spo2").value),
    temperature: Number(document.getElementById("v-temp").value),
  });
});

document.getElementById("btn-critical").addEventListener("click", () => {
  sendVitals({
    patientId: document.getElementById("v-patient").value,
    heartRate: 155,
    spo2: 85,
    temperature: 36.8,
  });
});

// ---------- Démarrage ----------
showRole(sessionStorage.getItem("role") || "admin");