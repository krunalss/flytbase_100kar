// Draws the simulated property from above, with the people and vehicles in it.
// Positions are in metres from the drone dock. North is up, so y = -north.

const PAINT = {
  black: "#2b2d31", white: "#f5f5f1", grey: "#868d94", silver: "#c6ccd2", red: "#d4422f",
  blue: "#2f6fd6", green: "#3f9a55", yellow: "#f2c230", orange: "#ef8a35", brown: "#8b5e3c",
  dark: "#33363d",
};

// Where things stand in each zone: [east, north, heading in degrees].
const SPOTS = {
  "main gate": {
    entering: [2.4, -60, 0],
    leaving: [-2.4, -63, 180],
    vehicle: [[2.4, -73, 0]],
    person: [[9, -70], [12, -72], [5, -71]],
  },
  "parking lot": {
    driving: [-52, -13, 90],
    vehicle: [[-64.8, 0.5, 0], [-57.8, 0.5, 0], [-43.8, 0.5, 0], [-36.8, 0.5, 0]],
    person: [[-50, -9], [-46.5, -8], [-40, -12]],
  },
  garage: {
    vehicle: [[54, -7, 0], [66.5, -7, 0], [79, -7, 0]],
    person: [[60, -11.5], [71, -9], [61, -4], [73, -13]],
  },
  "back fence": {
    climbing: [22, 65.6],
    vehicle: [[10, 57, 90]],
    person: [[14, 60], [30, 59]],
  },
  dock: { vehicle: [[12, -6, 0]], person: [[10, 4]] },
};

/** Where to draw a person or vehicle. The same card always stands in the same spot. */
export function spotFor(card, zone, activity) {
  const spots = SPOTS[zone] ?? SPOTS.dock;
  const choices = spots[card.kind];
  return spots[activity] ?? choices[Number(card.id.slice(1)) % choices.length];
}

/** A person or vehicle seen from above, painted in the colour the frame mentions. */
export function icon(card, [east, north, heading = 0]) {
  const shape = card.kind === "person" ? person(card) : vehicle(card);
  return `<g transform="translate(${east} ${-north}) rotate(${heading})">${shape}</g>`;
}

/** What the drone's camera sees: the property from its height, with the objects in the frame. */
export function picture(frame, cards, night) {
  const width = Math.max(1.8 * (frame.altitude_m ?? 0), 24);
  const height = (width * 9) / 16;
  const view = [frame.east - width / 2, -frame.north - height / 2, width, height];
  const seen = frame.objects.map((object) => {
    const card = cards.get(object.card_id);
    return { card, spot: spotFor(card, object.zone, object.activity) };
  });
  return `<svg viewBox="${view.join(" ")}" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
    <use href="#property"/>${gate(moves(frame))}
    ${seen.map(({ card, spot }) => icon(card, spot)).join("")}
    ${night ? `<rect x="${view[0]}" y="${view[1]}" width="${width}" height="${height}" fill="url(#night)"/>` : ""}
    ${seen.map(({ card, spot }) => tag(card, spot, width)).join("")}</svg>`;
}

/** Does something drive through the gate in this frame? */
export const moves = (frame) =>
  frame.objects.some((object) => ["entering", "leaving"].includes(object.activity));

/** A detection box with the object's name. */
function tag(card, [east, north, heading = 0], viewWidth) {
  const [w, l] = card.kind === "person" ? [4.4, 3.4] : SIZES[card.type] ?? SIZES.car;
  const [across, down] = heading % 180 ? [l + 1.4, w + 1.4] : [w + 1.4, l + 1.4];
  const [x, y] = [east - across / 2, -north - down / 2];
  const size = viewWidth / 34;
  return `<g class="tag"><rect x="${x}" y="${y}" width="${across}" height="${down}" rx=".6"
    stroke-width="${viewWidth / 200}"/><text x="${x}" y="${y - size * 0.45}" font-size="${size}"
    stroke-width="${size / 4}">${safe(card.label)}</text></g>`;
}

const safe = (text) => text.replace(/[&<>"]/g, (character) => `&#${character.charCodeAt(0)};`);

const paintFor = (words, otherwise) =>
  PAINT[Object.keys(PAINT).find((name) => words?.includes(name))] ?? otherwise;

function person(card) {
  const clothes = card.name === "security guard" ? "#27508f" : paintFor(card.clothing, "#a58b6f");
  return `<ellipse cx=".4" cy=".7" rx="2.3" ry="1.5" opacity=".25"/>
    <ellipse rx="2.1" ry="1.2" fill="${clothes}"/><circle r="1.05" fill="#4a3a30"/>`;
}

const SIZES = { car: [3.4, 7.4], van: [3.9, 8.8], truck: [3.9, 9.4], bus: [4.4, 15], motorbike: [1.4, 3.6] };

function vehicle(card) {
  const [w, l] = SIZES[card.type] ?? SIZES.car;
  const box = (x, y, width, height, fill, radius) =>
    `<rect x="${x}" y="${y}" width="${width}" height="${height}" fill="${fill}" rx="${radius}"/>`;
  const inner = w - 0.9;
  const pane = (y, height, fill = "#27313d") => box(-inner / 2, y, inner, height, fill, 0.4);
  const details = {
    truck: pane(-l / 2 + 4.9, l - 5.5, "rgba(0,0,0,.45)"), // the open bed
    van: pane(-l / 2 + 3.4, 0.25, "rgba(0,0,0,.3)"), // the line behind the cab
    car: pane(l / 2 - 1.9, 0.9) + pane(-0.6, 2, "rgba(255,255,255,.22)"), // rear window and roof
  };
  return (
    box(-w / 2 + 0.4, -l / 2 + 0.6, w, l, "rgba(0,0,0,.28)", 1) +
    box(-w / 2, -l / 2, w, l, paintFor(card.colour, "#9aa1a8"), 1) +
    pane(-l / 2 + 1.5, 1.3) +
    (details[card.type] ?? "")
  );
}

/** The gate stands open while a vehicle enters or leaves. */
export function gate(open) {
  const leaves = open ? "M-7 66V59.5M7 66V59.5" : "M-6.4 66H-.5M.5 66H6.4";
  return `<path d="${leaves}" stroke="#6b4b2a" stroke-width="1.3" stroke-linecap="round"/>`;
}

/** The drone floats beside the spot below it, further away when it flies higher. */
export function droneAt(altitude) {
  const [x, y] = [-0.25 * altitude, -0.3 * altitude];
  return `<path d="M0 0 ${x} ${y}" stroke="currentColor" stroke-width=".7" stroke-dasharray="1.6 1.4"/>
    <circle r="1.1" fill="currentColor"/>
    <g transform="translate(${x} ${y}) scale(.78)"><circle r="7.4" fill="rgba(255,255,255,.8)"/>
      <path d="M-3.4-3.4 3.4 3.4M3.4-3.4-3.4 3.4" stroke="currentColor" stroke-width="1.4"/>
      <g fill="#fff" stroke="currentColor"><circle cx="-3.6" cy="-3.6" r="2.3"/><circle cx="3.6" cy="-3.6" r="2.3"/>
        <circle cx="-3.6" cy="3.6" r="2.3"/><circle cx="3.6" cy="3.6" r="2.3"/></g>
      <rect x="-1.8" y="-2.4" width="3.6" height="4.8" rx="1.2" fill="currentColor"/></g>`;
}

const TREES = [
  [-88, 44, 6], [-74, 52, 4.5], [-60, 41, 5], [-30, 47, 5.5], [-12, 40, 4], [47, 45, 5], [62, 52, 6],
  [82, 43, 5], [-44, 74, 6], [-4, 75, 5], [44, 75, 6.5], [74, 74, 5], [-80, -56, 5], [-62, -50, 4],
  [-34, -55, 5.5], [30, -52, 5], [48, -57, 4], [70, -48, 6], [87, -58, 4.5], [-19, -47, 4], [18, -44, 3.6],
];
const tree = ([east, north, r]) => `
  <circle cx="${east + 0.8}" cy="${1 - north}" r="${r}" fill="rgba(30,50,20,.18)"/>
  <circle cx="${east}" cy="${-north}" r="${r}" fill="#8fae78"/>
  <circle cx="${east - r / 4}" cy="${-north - r / 4}" r="${r * 0.6}" fill="#a3bf8c"/>`;

const stallLines = (north) =>
  Array.from({ length: 9 }, (_, i) => `M${-82.3 + i * 7} ${-north}v-10.5`).join("");

/** The whole property, drawn once. The map and every picture show a part of it. */
export const property = `
  <rect x="-160" y="-140" width="320" height="280" fill="#d5dfc6"/>
  <rect x="-94" y="-66" width="188" height="132" fill="#e1e8d5"/>
  <rect x="-160" y="69.5" width="320" height="12" fill="#a9aaa8"/>
  <path d="M-160 75.5H160" stroke="#f3f0e2" stroke-width=".7" stroke-dasharray="5 4"/>
  <path d="M0 72V22M-55 22H66M66 22V4" fill="none" stroke="#b9b9b5" stroke-width="10.5" stroke-linejoin="round"/>
  <rect x="-88" y="-17" width="64" height="48" rx="2" fill="#b9b9b5"/>
  <path d="${stallLines(-5)}${stallLines(-31)}" stroke="#f3f0e2" stroke-width=".5"/>
  <rect x="34" y="-2" width="56" height="28" rx="2" fill="#c4c4c0"/>
  <rect x="45.2" y="-26.8" width="42" height="26" fill="rgba(0,0,0,.18)"/>
  <rect x="44" y="-28" width="42" height="26" fill="#7f95a8"/>
  <path d="M51-28v26M58-28v26M65-28v26M72-28v26M79-28v26" stroke="#748b9e" stroke-width=".4"/>
  <path d="M44-15H86" stroke="#6b8194"/>
  <path d="M49-2h10M61-2h10M73-2h10" stroke="#e9ecee" stroke-width="1.6"/>
  ${TREES.map(tree).join("")}
  <rect x="-7" y="-7" width="14" height="14" rx="2" fill="#5f6a74"/>
  <circle r="5.2" fill="none" stroke="#f3f0e2" stroke-width=".7"/>
  <path d="M-1.8-2.6v5.2M1.8-2.6v5.2M-1.8 0h3.6" stroke="#f3f0e2" stroke-width=".9"/>
  <path d="M-94 66V-66H94V66H7M-7 66H-94" fill="none" stroke="#6f6a5c" stroke-width="1.1"/>
  <path d="M-94 66V-66H94V66H7M-7 66H-94" fill="none" stroke="#6f6a5c" stroke-width="2.4" stroke-dasharray=".7 6"/>`;


/** Night footage: dark, except where the drone's lamp shines. */
export const nightLight = `
  <radialGradient id="night" cx=".5" cy=".5" r=".62">
    <stop offset=".12" stop-color="#0b1230" stop-opacity=".08"/>
    <stop offset=".62" stop-color="#0b1230" stop-opacity=".58"/>
    <stop offset="1" stop-color="#070c22" stop-opacity=".84"/>
  </radialGradient>`;
