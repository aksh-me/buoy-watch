// The map, with one label per buoy. MapLibre draws it and OpenFreeMap sends the map itself.

const LIBRARY = "https://cdn.jsdelivr.net/npm/maplibre-gl@5.24.1/dist/maplibre-gl";
// The browser refuses to run these files if even one character has changed.
const SCRIPT_HASH = "sha384-nXMl9YiLoSG5KBPTFgvxVuIqQQcqIvo0bFrvoEaGJC6r7IibIzF1S36Zbf/sKBtL";
const STYLE_HASH = "sha384-uTttxo/aOKbdE5RlD/SPzSDoDmNvGlUYPjONi2MN/b7c9HPSvW07OIuyP7uL6jxK";

const STYLE = "https://tiles.openfreemap.org/styles/positron";
const AREA = [[-57.3, 46.35], [-51.4, 48.6]];
const SHOWN = ["water", "landcover"]; // no roads, buildings, borders or place names

// Which side of its point each label sits on, so that none of them overlap.
const SIDES = {
  "st-johns": { anchor: "bottom", offset: [0, 5] },
  "holyrood": { anchor: "top", offset: [0, -5] },
  "mamka": { anchor: "bottom", offset: [0, 5] },
  "red-island-shoal": { anchor: "right", offset: [5, 0] },
};

let starting = null; // the map, or null if it failed
const labels = new Map();

// Each buoy here has an id, a position, a `description` and the `content` of its label.
export async function showMap(container, buoys, selectedId, onSelect) {
  starting ??= start(container)
    .catch(() => start(container)) // most failures are a moment's hiccup, so try once more
    .catch((error) => {
      console.warn(error);
      container.replaceChildren("The map couldn't load.");
      return null;
    });
  const map = await starting;
  if (!map) return;

  for (const buoy of buoys) {
    // Labels are made once and then updated, so a refresh never steals the keyboard's place.
    if (!labels.has(buoy.id)) labels.set(buoy.id, newLabel(map, buoy, onSelect));
    const label = labels.get(buoy.id);
    label.setAttribute("aria-pressed", buoy.id === selectedId);
    label.setAttribute("aria-label", buoy.description);
    label.firstChild.replaceChildren(...buoy.content);
  }
}

function newLabel(map, buoy, onSelect) {
  const side = SIDES[buoy.id] ?? { anchor: "bottom", offset: [0, 5] };
  const label = document.createElement("button");
  label.type = "button";
  label.className = `pin ${side.anchor}`;
  label.append(document.createElement("span"), document.createElement("i"));
  label.addEventListener("click", () => onSelect(buoy.id));
  new window.maplibregl.Marker({ element: label, ...side })
    .setLngLat([buoy.longitude, buoy.latitude])
    .addTo(map);
  return label;
}

async function start(container) {
  if (!window.maplibregl) await loadLibrary();
  const map = new window.maplibregl.Map({
    container,
    style: STYLE,
    bounds: AREA,
    fitBoundsOptions: { padding: 14 },
    attributionControl: { compact: false },
    // Scrolling down the page must never zoom or drag the map.
    scrollZoom: false,
    cooperativeGestures: true,
    dragRotate: false,
    touchPitch: false,
  });
  try {
    await new Promise((resolve, reject) => {
      map.once("style.load", resolve);
      map.once("error", (event) => reject(event.error));
      // Graphics can reset while the map starts, and MapLibre then waits forever.
      map.once("webglcontextlost", () => reject(new Error("The graphics were reset")));
      setTimeout(() => reject(new Error("The map took too long")), 20_000);
    });
  } catch (error) {
    map.remove();
    throw error;
  }
  for (const layer of map.getStyle().layers) {
    if (layer.type === "background") map.setPaintProperty(layer.id, "background-color", "#f3f1ea");
    else if (!SHOWN.includes(layer["source-layer"])) map.setLayoutProperty(layer.id, "visibility", "none");
    else if (layer.id === "water") map.setPaintProperty(layer.id, "fill-color", "#c3dbe7");
  }
  map.addControl(new window.maplibregl.NavigationControl({ showCompass: false }), "top-right");
  return map;
}

function loadLibrary() {
  const add = (tag, properties) =>
    new Promise((resolve, reject) => {
      const node = Object.assign(document.createElement(tag), { crossOrigin: "anonymous", ...properties });
      node.onload = resolve;
      node.onerror = () => reject(new Error(`Couldn't load ${node.src || node.href}`));
      document.head.append(node);
    });
  return Promise.all([
    add("script", { src: `${LIBRARY}.js`, integrity: SCRIPT_HASH }),
    add("link", { rel: "stylesheet", href: `${LIBRARY}.css`, integrity: STYLE_HASH }),
  ]);
}
