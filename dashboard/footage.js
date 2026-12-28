// Shows real footage: pictures with a box around each person and vehicle, and their marks on the map.

const LENGTHS = { car: 4.6, van: 5.4, truck: 11, bus: 12, bicycle: 1.8, motorbike: 2.2 }; // metres

/** One frame of the video, with a box and a name for everything the detector found. */
export const photo = (frame, folder) =>
  `<img src="${folder}/frames/${frame.image}" alt="" loading="lazy" decoding="async" />${boxes(frame.objects)}`;

const early = new Map();

/** Fetch pictures before they are shown, so that the video plays without gaps. */
export function fetchEarly(frames, folder) {
  for (const { image } of frames) {
    if (!image || early.has(image)) continue;
    early.set(image, Object.assign(new Image(), { src: `${folder}/frames/${image}` }));
  }
}

/** The boxes to lay over a picture. Their sides are parts of the picture, from 0 to 1. */
export function boxes(objects, height = 90) {
  const shapes = objects.map(({ kind, label, box: [left, top, right, bottom] }) => {
    const [x, y, width] = [left * 160, top * height, (right - left) * 160];
    const name = y > 5 ? y - 1.4 : y + 4.4; // above the box, or inside it at the edge of the picture
    const side = left > 0.75 ? `x="${x + width}" text-anchor="end"` : `x="${x}"`;
    return `<g class="tag ${kind}"><rect x="${x}" y="${y}" width="${width}" height="${(bottom - top) * height}" rx=".6"/>
      <text ${side} y="${name}">${safe(label)}</text></g>`;
  });
  return `<svg viewBox="0 0 160 ${height}" aria-hidden="true">${shapes.join("")}</svg>`;
}

/** A person or vehicle on the map: a dot, or a frame as large as the vehicle. */
export function mark(card, [x, y], unit, upright) {
  if (card.kind === "person") return `<circle class="mark person" cx="${x}" cy="${y}" r="${0.75 * unit}"/>`;
  const [long, wide] = [(LENGTHS[card.type] ?? LENGTHS.car) * unit, 2.2 * unit];
  const [width, height] = upright ? [wide, long] : [long, wide];
  return `<rect class="mark" x="${x - width / 2}" y="${y - height / 2}" width="${width}" height="${height}" rx="2.5"/>`;
}

const safe = (text) => text.replace(/[&<>"]/g, (character) => `&#${character.charCodeAt(0)};`);
