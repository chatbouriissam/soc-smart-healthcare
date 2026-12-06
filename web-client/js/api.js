const API_BASE = "http://127.0.0.1:9000";

const Api = {
  async request(method, path, body) {
    const options = { method, headers: {} };
    if (body !== undefined) {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
    // Étape 6.3 (JWT) : ajouter ici l'en-tête Authorization
    const response = await fetch(API_BASE + path, options);
    const text = await response.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = text; }
    if (!response.ok) {
      const message = (data && data.detail) || response.statusText;
      throw new Error(`${response.status} : ${message}`);
    }
    return data;
  },

  get(path) { return this.request("GET", path); },
  post(path, body) { return this.request("POST", path, body); },
  put(path, body) { return this.request("PUT", path, body); },
  del(path) { return this.request("DELETE", path); },

  health() { return this.get("/api/health"); },
  sendVitals(vitals) { return this.post("/api/telemetry/vitals", vitals); },
  alertsStreamUrl() { return API_BASE + "/api/telemetry/alerts/stream"; },

  // ----- Portail patient (REST via la Gateway) -----
  doctors() { return this.get("/api/portal/doctors"); },
  slots(doctorId, date) {
    return this.get(`/api/portal/slots?doctorId=${encodeURIComponent(doctorId)}&date=${encodeURIComponent(date)}`);
  },
  appointments(patientId) {
    return this.get(`/api/portal/appointments?patientId=${encodeURIComponent(patientId)}`);
  },
  bookAppointment(body) { return this.post("/api/portal/appointments", body); },
  updateAppointment(id, body) {
    return this.put(`/api/portal/appointments/${encodeURIComponent(id)}`, body);
  },
  cancelAppointment(id) {
    return this.del(`/api/portal/appointments/${encodeURIComponent(id)}`);
  },
  profile(patientId) { return this.get(`/api/portal/patients/${encodeURIComponent(patientId)}`); },
  updateProfile(patientId, body) {
    return this.put(`/api/portal/patients/${encodeURIComponent(patientId)}`, body);
  },
  prescriptions(patientId) {
    return this.get(`/api/portal/patients/${encodeURIComponent(patientId)}/prescriptions`);
  },
};