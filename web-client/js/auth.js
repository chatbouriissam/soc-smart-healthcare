// ---------- Authentification JWT (étape 6.3) ----------

function setLoginMsg(text, isError) {
  const el = $("login-msg");
  el.textContent = text || "";
  el.className = isError ? "down" : "muted";
}

function showUserBar(user) {
  const bar = $("userbar");
  const info = $("user-info");
  if (user) {
    const roleLabel = {
      patient: "Patient",
      doctor: "Médecin",
      admin: "Administrateur",
    }[user.role] || user.role;
    info.textContent = `${user.name} (${roleLabel})`;
    bar.hidden = false;
  } else {
    info.textContent = "";
    bar.hidden = true;
  }
}

function logout(message) {
  Api.clearSession();
  showUserBar(null);
  showRole("login");
  $("login-pass").value = "";
  setLoginMsg(message || "", Boolean(message));
}

async function handleLogin() {
  const username = $("login-user").value.trim();
  const password = $("login-pass").value;
  if (!username || !password) {
    setLoginMsg("Saisis un identifiant et un mot de passe.", true);
    return;
  }
  setLoginMsg("Connexion…", false);
  $("btn-login").disabled = true;
  try {
    const data = await Api.login(username, password);
    Api.setSession(data);
    showUserBar(data);
    setLoginMsg("", false);
    $("login-pass").value = "";
    showRole(data.role);
  } catch (e) {
    setLoginMsg(e.message, true);
  } finally {
    $("btn-login").disabled = false;
  }
}

Api.onUnauthorized = () => {
  logout("Session expirée ou invalide. Reconnecte-toi.");
};

$("btn-login").addEventListener("click", handleLogin);
$("login-pass").addEventListener("keydown", (e) => {
  if (e.key === "Enter") handleLogin();
});
$("login-user").addEventListener("keydown", (e) => {
  if (e.key === "Enter") handleLogin();
});
$("btn-logout").addEventListener("click", () => logout("Déconnecté."));

async function initAuth() {
  const token = Api.getToken();
  if (!token) {
    showUserBar(null);
    showRole("login");
    return;
  }
  try {
    const me = await Api.me();
    Api.setSession({ ...me, token });
    showUserBar(me);
    showRole(me.role);
  } catch {
    logout();
  }
}

initAuth();
