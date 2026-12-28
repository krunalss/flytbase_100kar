// The property memory chart: one row per vehicle or person, one bar per visit.

const ROW = 34; // as high as a name in the list beside it
const AXIS = 30;
const BAR = 14;
const HOUR = 3_600_000;
const STEPS = [10_000, 30_000, 60_000, 300_000, 900_000, HOUR, 3 * HOUR, 6 * HOUR, 12 * HOUR, 24 * HOUR];

/** Times have no time zone, so read them as they are written. */
export const when = (text) => Date.parse(`${text}Z`);
const clock = (moment, seconds) => new Date(moment).toISOString().slice(11, seconds ? 19 : 16);
export const dayName = (moment) =>
  new Date(moment).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });

/**
 * rows: [{ bars: [{ from, to, until, plain, text, pick }], marks: [{ at, icon, text, pick }] }]
 * Returns the chart and a function that moves the line for the current frame.
 */
export function memoryChart({ rows, from, to, night, width, tip }) {
  const height = AXIS + rows.length * ROW + 6;
  const x = (moment) => 18 + ((moment - from) / (to - from)) * (width - 30);
  const inside = (moment) => Math.min(Math.max(moment, from), to);
  const chart = svg("svg", { width, height, viewBox: `0 0 ${width} ${height}`, role: "group" });
  chart.setAttribute("aria-label", "Visits over time");

  for (const [start, end] of nights(from, to, night)) {
    const band = { x: x(inside(start)), y: AXIS, width: x(inside(end)) - x(inside(start)), height };
    chart.append(svg("rect", { class: "night", ...band }));
  }
  const marks = ticks(from, to, width / 74);
  const seconds = marks[1] - marks[0] < 60_000;
  for (const moment of marks) {
    const midnight = moment % (24 * HOUR) === 0;
    chart.append(svg("line", { class: "grid", x1: x(moment), x2: x(moment), y1: AXIS, y2: height }));
    if (moment === to) continue; // the next day begins here, and it is not on the chart
    const label = midnight ? dayName(moment) : clock(moment, seconds);
    const anchor = x(moment) > width - 30 ? "end" : "middle";
    chart.append(svg("text", { x: x(moment), y: 18, "text-anchor": anchor }, label));
  }

  rows.forEach((row, i) => {
    const middle = AXIS + i * ROW + ROW / 2;
    const line = svg("g", { class: "row" });
    let free = 0; // where the next mark can go without covering the one before
    for (const bar of row.bars) {
      const [start, end] = [x(inside(bar.from)), x(inside(bar.to))];
      const long = Math.max(end - start, 8);
      if (bar.until > bar.to) {
        const rest = Math.max(x(inside(bar.until)) - start, long);
        line.append(svg("rect", { class: "rest", x: start, y: middle - BAR / 2, width: rest, height: BAR, rx: 4 }));
      }
      const shape = { x: start, y: middle - BAR / 2, width: long, height: BAR, rx: 4 };
      line.append(target(svg("rect", { class: bar.plain ? "bar plain" : "bar", ...shape }), bar, tip));
    }
    for (const mark of row.marks) {
      const left = Math.max(x(mark.at) + 10, free);
      free = left + 20;
      const place = svg("g", { transform: `translate(${left} ${middle - 9})` });
      place.innerHTML = mark.icon;
      line.append(target(place, mark, tip));
    }
    chart.append(line);
  });

  const now = svg("line", { class: "now", y1: AXIS - 4, y2: height });
  chart.append(now);
  return {
    chart,
    moveTo(moment) {
      now.setAttribute("x1", x(inside(moment)));
      now.setAttribute("x2", x(inside(moment)));
      return x(inside(moment));
    },
  };
}

/** A shape that explains itself on hover or focus, and opens its frame on a click. */
function target(shape, { text, at, from, pick }, tip) {
  shape.classList.add("target");
  shape.dataset.time = at ?? from;
  shape.setAttribute("role", "button");
  shape.setAttribute("tabindex", "0");
  shape.setAttribute("aria-label", text);
  tip(shape, text);
  shape.addEventListener("click", pick);
  shape.addEventListener("keydown", (event) => event.key === "Enter" && pick());
  return shape;
}

function ticks(from, to, most) {
  const step = STEPS.find((size) => (to - from) / size <= most) ?? STEPS.at(-1);
  const first = Math.ceil(from / step) * step;
  return Array.from({ length: Math.floor((to - first) / step) + 1 }, (_, i) => first + i * step);
}

function nights(from, to, [start, end]) {
  const minutes = (text) => (Number(text.slice(0, 2)) * 60 + Number(text.slice(3))) * 60_000;
  const length = (minutes(end) - minutes(start) + 24 * HOUR) % (24 * HOUR);
  const found = [];
  for (let day = Math.floor(from / (24 * HOUR)) - 1; day * 24 * HOUR < to; day++) {
    const dusk = day * 24 * HOUR + minutes(start);
    if (dusk < to && dusk + length > from) found.push([dusk, dusk + length]);
  }
  return found;
}

function svg(tag, attributes = {}, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  if (text !== undefined) node.textContent = text;
  return node;
}
