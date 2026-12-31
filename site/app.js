const REPO = "https://github.com/lindlmam/seaIce_Isfjorden";
// WMO standard colours for total sea ice concentration. Order = legend order.
const CLASSES = {
  "Fast Ice": ["#969696", "land-fast"],
  "Very Close Drift Ice": ["#ff0000", "9–10 tenths"],
  "Close Drift Ice": ["#ff7d07", "7–8 tenths"],
  "Open Drift Ice": ["#ffff00", "4–6 tenths"],
  "Very Open Drift Ice": ["#8cffa0", "1–3 tenths"],
  "Open Water": ["#96c8ff", "under 1 tenth"],
  "Ice Free": ["#0064ff", "no ice"],
};
const VIEWS = {
  isfjorden: [[77.95, 13.0], [78.85, 17.6]],
  svalbard: [[76.3, 9], [80.9, 34]],
};
const $ = (id) => document.getElementById(id);
const getJSON = async (url, opts) => {
  const r = await fetch(url, opts);
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r.json();
};

const map = L.map("map", { zoomSnap: 0.25, minZoom: 3, maxZoom: 12, attributionControl: false });
map.createPane("land").style.zIndex = 450; // ice polygons run over land, so land goes on top
map.getPane("land").style.pointerEvents = "none";
L.control.scale({ imperial: false }).addTo(map);
map.fitBounds(VIEWS.isfjorden);
document.querySelectorAll("[data-view]").forEach((b) =>
  b.addEventListener("click", () => map.fitBounds(VIEWS[b.dataset.view])));

for (const [name, [color, note]] of Object.entries(CLASSES)) {
  const li = document.createElement("li"), i = document.createElement("i");
  i.style.background = color;
  li.append(i, `${name} (${note})`);
  $("legend").append(li);
}

let charts = [], current = -1, layer = null;
const cache = new Map();

async function show(index) {
  current = index;
  const { date, raw } = charts[index];
  $("slider").value = index;
  $("date").value = date;
  $("prev").disabled = index === 0;
  $("next").disabled = index === charts.length - 1;
  $("raw").href = `${REPO}/raw/main/${raw}`;
  if (!cache.has(date)) cache.set(date, getJSON(`data/${date}.json`));
  let data;
  try {
    data = await cache.get(date);
  } catch (e) {
    cache.delete(date);
    if (index === current) $("sub").textContent = `Could not load the chart of ${date}.`;
    return;
  }
  if (index !== current) return; // the slider has moved on
  const fresh = L.geoJSON(data, {
    style: (f) => ({ fillColor: (CLASSES[f.properties.class] || ["#ff00ff"])[0], fillOpacity: 0.85, color: "#333", weight: 0.6 }),
    onEachFeature: (f, l) => l.bindTooltip(f.properties.class, { sticky: true }),
  }).addTo(map);
  if (layer) layer.remove();
  layer = fresh;
  const day = new Date(`${date}T00:00:00Z`);
  $("title").textContent = "Svalbard ice chart, " + day.toLocaleDateString("en-GB",
    { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
  $("sub").textContent = `${index === charts.length - 1 ? "Newest chart" : "Older chart"}, ${index + 1} of ${charts.length} collected`;
  history.replaceState(null, "", `#${date}`);
}

// The last chart on or before a date, since there are none at weekends.
function nearest(date) {
  const i = charts.findLastIndex((c) => c.date <= date);
  return i < 0 ? 0 : i;
}

(async () => {
  getJSON("land.json").then((land) => L.geoJSON(land, {
    pane: "land", interactive: false,
    style: { fillColor: "#e9e4d8", fillOpacity: 1, color: "#4a4a45", weight: 0.8 },
  }).addTo(map)).catch(console.error);
  try {
    charts = (await getJSON("data/index.json", { cache: "no-cache" })).charts;
    if (!charts.length) throw new Error("no charts");
  } catch (e) {
    $("sub").textContent = "No charts could be loaded.";
    return;
  }
  $("slider").max = charts.length - 1;
  $("slider").disabled = charts.length < 2;
  $("date").min = charts[0].date;
  $("date").max = charts.at(-1).date;
  $("slider").addEventListener("input", (e) => show(+e.target.value));
  $("prev").addEventListener("click", () => current > 0 && show(current - 1));
  $("next").addEventListener("click", () => current < charts.length - 1 && show(current + 1));
  $("date").addEventListener("change", (e) => e.target.value && show(nearest(e.target.value)));
  const wanted = location.hash.slice(1);
  show(/^\d{4}-\d\d-\d\d$/.test(wanted) ? nearest(wanted) : charts.length - 1);
})();
