const API_BASE = "http://127.0.0.1:9000";

const TOKEN_KEY = "jwt_token";
const USER_KEY = "jwt_user";

const Api = {
  onUnauthorized: null,

  getToken() {
    return sessionStorage.getItem(TOKEN_KEY);
  },

  getUser() {
    try {
      const raw = sessionStorage.getItem(USER_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  },

  setSession(authData) {
    sessionStorage.setItem(TOKEN_KEY, authData.token);
    sessionStorage.setItem(USER_KEY, JSON.stringify({
      username: authData.username,
      role: authData.role,
      name: authData.name,
      patientId: authData.patientId || null,
    }));
  },

  clearSession() {
    sessionStorage.removeItem(TOKEN_KEY);
    sessionStorage.removeItem(USER_KEY);
  },

  async request(method, path, body) {
    const options = { method, headers: {} };
    const token = this.getToken();
    if (token && path !== "/api/auth/login") {
      options.headers["Authorization"] = "Bearer " + token;
    }
    if (body !== undefined) {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
    const response = await fetch(API_BASE + path, options);
    const text = await response.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = text; }
    if (!response.ok) {
      if (response.status === 401 && path !== "/api/auth/login" && typeof this.onUnauthorized === "function") {
        this.onUnauthorized();
      }
      let message = response.statusText;
      if (data && data.detail) {
        message = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
      }
      throw new Error(`${response.status} : ${message}`);
    }
    return data;
  },

  get(path) { return this.request("GET", path); },
  post(path, body) { return this.request("POST", path, body); },
  put(path, body) { return this.request("PUT", path, body); },
  del(path) { return this.request("DELETE", path); },

  // ----- Authentification (JWT) -----
  login(username, password) {
    return this.post("/api/auth/login", { username, password });
  },
  me() {
    return this.get("/api/auth/me");
  },

  // ----- Santé & Télémétrie -----
  health() { return this.get("/api/health"); },
  sendVitals(vitals) { return this.post("/api/telemetry/vitals", vitals); },
  alertsStreamUrl() {
    const token = this.getToken() || "";
    return `${API_BASE}/api/telemetry/alerts/stream?token=${encodeURIComponent(token)}`;
  },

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
  ambulances() {
    return this.get("/api/portal/ambulances");
  },

  // ----- Assurance CNAM (SOAP via la Gateway) -----
  insuranceRights(patientId, codeActe) {
    const q = codeActe ? `?codeActe=${encodeURIComponent(codeActe)}` : "";
    return this.get(`/api/insurance/droits/${encodeURIComponent(patientId)}${q}`);
  },
  insuranceHistory(patientId) {
    return this.get(`/api/insurance/historique/${encodeURIComponent(patientId)}`);
  },
  emitFeuille(body) {
    return this.post("/api/insurance/feuilles", body);
  },
  compareGuarantees(patientId, feuille1, feuille2) {
    return this.get(
      `/api/insurance/comparaison?patientId=${encodeURIComponent(patientId)}` +
      `&feuille1=${encodeURIComponent(feuille1)}&feuille2=${encodeURIComponent(feuille2)}`
    );
  },
};
