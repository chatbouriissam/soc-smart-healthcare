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

  health() { return this.get("/api/health"); },
  sendVitals(vitals) { return this.post("/api/telemetry/vitals", vitals); },
  alertsStreamUrl() { return API_BASE + "/api/telemetry/alerts/stream"; },
};