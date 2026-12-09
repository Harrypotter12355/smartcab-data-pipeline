// Helpers shared by all pages.
// Login data: "Keep me logged in" -> localStorage (survives closing the browser);
// otherwise sessionStorage (one login per browser tab, handy for testing driver + customer side by side).
const el = (id) => document.getElementById(id);
const show = (id) => { el(id).hidden = false; };
const hide = (id) => { el(id).hidden = true; };
const rupees = (x) => "₹" + Number(x).toFixed(0);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const getStored = (key) => sessionStorage.getItem(key) ?? localStorage.getItem(key);

// Colours used on the maps (same palette as style.css)
const COLORS = { pickup: "#2F7D5B", dest: "#B3402F", me: "#6F4E37" };

function saveSession(data, remember) {
  const store = remember ? localStorage : sessionStorage;
  if (remember) ["token", "role", "name"].forEach((k) => sessionStorage.removeItem(k));
  store.setItem("token", data.token);
  store.setItem("role", data.role);
  store.setItem("name", data.name);
}
function logout() { sessionStorage.clear(); localStorage.clear(); location.href = "index.html"; }
function requireRole(role) {
  if (!getStored("token") || getStored("role") !== role) location.href = "index.html";
}

function errorText(data) {
  if (!data) return "Something went wrong";
  if (typeof data.detail === "string") return data.detail;
  if (Array.isArray(data.detail)) return data.detail.map((d) => (d.loc ? d.loc[d.loc.length - 1] + ": " : "") + d.msg).join("; ");
  return "Something went wrong";
}

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json" };
  const token = getStored("token");
  if (token) headers["Authorization"] = "Bearer " + token;
  const res = await fetch(path, { method: options.method || "GET", headers, body: options.body ? JSON.stringify(options.body) : undefined });
  let data = null;
  try { data = await res.json(); } catch (e) { /* no body */ }
  if (res.status === 401 && !path.startsWith("/auth/")) { logout(); throw new Error("Please log in again"); }
  if (!res.ok) throw new Error(errorText(data));
  return data;
}

let errorTimer = null;
function showError(message) {
  const box = el("msg");
  if (!box) return;
  box.textContent = message;
  clearTimeout(errorTimer);
  errorTimer = setTimeout(() => { box.textContent = ""; }, 6000);
}

// Approximate centre points of Pune areas. A pin is labelled with the nearest one,
// so the analytics ("demand by area") get clean area names.
const AREAS = [
  ["Kothrud", 18.5074, 73.8077], ["Hinjewadi", 18.5912, 73.7389], ["Baner", 18.5590, 73.7868],
  ["Wakad", 18.5987, 73.7600], ["Viman Nagar", 18.5679, 73.9143], ["Hadapsar", 18.5089, 73.9259],
  ["Shivajinagar", 18.5308, 73.8475], ["Aundh", 18.5580, 73.8075], ["Kharadi", 18.5511, 73.9474],
  ["Swargate", 18.5018, 73.8636], ["Pimpri", 18.6279, 73.8009], ["Camp", 18.5130, 73.8800],
];
function nearestArea(lat, lng) {
  let best = AREAS[0], bestD = Infinity;
  for (const a of AREAS) {
    const d = (a[1] - lat) ** 2 + (a[2] - lng) ** 2;
    if (d < bestD) { bestD = d; best = a; }
  }
  return best[0];
}

// Map helpers (Leaflet + OpenStreetMap)
function makeMap() {
  const map = L.map("map").setView([18.5204, 73.8567], 12);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "&copy; OpenStreetMap contributors" }).addTo(map);
  return map;
}
const markerStore = {};
function setMarker(map, key, lat, lng, color, tip) {
  if (markerStore[key]) markerStore[key].setLatLng([lat, lng]);
  else markerStore[key] = L.circleMarker([lat, lng], { radius: 10, color: "#fff", weight: 3, fillColor: color, fillOpacity: 1 }).addTo(map);
  if (tip) markerStore[key].unbindTooltip().bindTooltip(tip);
}
function removeMarker(key) { if (markerStore[key]) { markerStore[key].remove(); delete markerStore[key]; } }
