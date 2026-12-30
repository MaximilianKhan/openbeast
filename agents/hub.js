"use strict";
const el = (id) => document.getElementById(id),
  esc = (x) =>
    String(x).replace(/[&<>"']/g, (a) => "&#" + a.charCodeAt(0) + ";");
const num = (a, unit) => (a == null ? "—" : a + unit);
const name = (n) => (n === "beast" ? "RTX 5090" : n);
const stamp = (n) => new Date(n * 1000).toLocaleString();
const tone = (r) => (r.state === "ok" ? "ok" : "bad");
const line = (a, b, c = "") =>
  '<div class="line"><span>' +
  esc(a) +
  '</span><span class="' +
  c +
  '">' +
  esc(b) +
  "</span></div>";
let data,
  request = 0,
  received = 0,
  alerts = false,
  notified = "",
  hidden = new Set();
function chart() {
  if (!data) return;
  const k = el("metric").value,
    range = +el("range").value * 60;
  const units = { watts: "W", temp: "°C", busy: "" },
    unit = units[k] ?? "%";
  const sets = Object.entries(data.history)
    .map(([n, points]) => [n, points.filter((p) => p[1][k] != null)])
    .filter((s) => s[1].length);
  const colors = matchMedia("(prefers-color-scheme: light)").matches
    ? ["#086f45", "#3558ac", "#ad3b08", "#91349e", "#864923", "#206472"]
    : ["#72ff8d", "#79baff", "#ffc781", "#e4a2ff", "#ff8787", "#59ece0"];
  const w = Math.max(220, el("chart").clientWidth),
    max = Math.max(
      unit === "%" ? 100 : 1,
      ...sets.map(([n, p]) => Math.max(...p.map((x) => x[1][k]))),
    );
  let svg =
    '<svg viewBox="0 0 ' +
    w +
    ' 185" role="img" aria-label="History by machine">';
  for (let j = 0; j < 5; j++) {
    let y = 13 + j * 38;
    svg +=
      '<path stroke="var(--line)" d="M46 ' +
      y +
      "H" +
      w +
      '"/><text x="0" y="' +
      (y + 4) +
      '" fill="var(--sub)">' +
      Math.round(((max * (4 - j)) / 4) * 10) / 10 +
      unit +
      "</text>";
  }
  sets.forEach(([n, points], i) => {
    if (hidden.has(n)) return;
    let path = "",
      prev = 0,
      x,
      y;
    for (const [t, m] of points) {
      x = 46 + (w - 50) * (1 - (data.now - t) / range);
      y = 165 - (152 * m[k]) / max;
      path += (t - prev > 100 ? "M" : "L") + x + " " + y;
      prev = t;
    }
    svg +=
      '<path d="' +
      path +
      '" fill="none" stroke="' +
      colors[i % colors.length] +
      '" stroke-width="2"/><circle cx="' +
      x +
      '" cy="' +
      y +
      '" r="3" fill="' +
      colors[i % colors.length] +
      '"/>';
  });
  el("chart").innerHTML =
    svg +
    '<path id="cursor" stroke="var(--sub)" stroke-dasharray="3 5"/></svg><output></output>';
  const out = el("chart").querySelector("output");
  out.textContent = sets.length
    ? "← " +
      range / 3600 +
      "h · Move over the chart for sample values. Gaps indicate missing data."
    : "Waiting for samples";
  el("chart").querySelector("svg").onpointermove = (e) => {
    const x = Math.min(
      w - 4,
      Math.max(46, e.clientX - e.currentTarget.getBoundingClientRect().left),
    );
    el("cursor").setAttribute("d", "M" + x + " 13V165");
    const t = data.now - range * (1 - (x - 46) / (w - 50));
    out.textContent =
      new Date(t * 1000).toLocaleTimeString() +
      " · " +
      sets
        .filter(([n]) => !hidden.has(n))
        .map(([n, p]) => {
          const point = p.reduce((a, b) =>
            Math.abs(b[0] - t) < Math.abs(a[0] - t) ? b : a,
          );
          return (
            name(n) +
            " " +
            (Math.abs(t - point[0]) < 46 ? point[1][k] + unit : "—")
          );
        })
        .join(" · ");
  };
  el("legend").innerHTML = sets
    .map(
      ([n], i) =>
        '<button aria-pressed="' +
        !hidden.has(n) +
        '"><svg width="14" height="9" viewBox="0 0 12 9"><circle cx="6" cy="4" r="4" fill="' +
        colors[i % colors.length] +
        '"/></svg>' +
        esc(name(n)) +
        "</button>",
    )
    .join("");
  Array.from(el("legend").children).forEach(
    (b, i) =>
      (b.onclick = () => {
        let n = sets[i][0];
        if (hidden.has(n)) hidden.delete(n);
        else hidden.add(n);
        chart();
      }),
  );
}
function render() {
  const rows = data.rows,
    failed = rows.filter((r) => r.state !== "ok"),
    by = (k) => rows.filter((r) => r.kind === k);
  const issue = failed
    .map(
      (r) => r.name + " · " + r.state + (r.reason ? " (" + r.reason + ")" : ""),
    )
    .join(" / ");
  el("summary").innerHTML =
    '<div class="notice ' +
    (failed.length ? "bad" : "ok") +
    '"><b>' +
    (rows.length - failed.length) +
    " / " +
    rows.length +
    " checks healthy</b><span>" +
    esc(issue || "All checks passing") +
    "</span></div>";
  if (alerts && issue !== notified && Notification.permission === "granted") {
    try {
      new Notification("beast-hub", { body: issue || "All checks recovered" });
    } catch {
      alerts = false;
      el("alerts").textContent = "Alerts unavailable";
    }
  }
  notified = issue;
  const streams = rows.filter((r) => r.kind === "slot").reverse();
  el("streams").innerHTML = streams
    .map((r) => {
      let m = (r.info || "").match(/^v[23]  (\d+)\/(\d+) busy  (.*)$/);
      if (!m) return line(r.name, r.state, tone(r));
      return (
        '<div class="row"><b>' +
        esc(r.name) +
        '</b><strong class="ok">' +
        m[1] +
        " / " +
        m[2] +
        '</strong><div class="muted">' +
        esc(m[3]) +
        '</div><div class="rails">' +
        Array.from(
          { length: Math.min(64, +m[2]) },
          (_, j) => '<i class="' + (j < +m[1] ? "used" : "") + '"></i>',
        ).join("") +
        "</div></div>"
      );
    })
    .join("");
  const links = rows.filter((r) => r.kind === "link");
  el("lanes").textContent =
    links.length === 4 && links.every((r) => r.state === "ok")
      ? "8 / 8 lanes verified"
      : "Verification incomplete";
  let ring = '<svg viewBox="0 0 360 165" role="img" aria-label="Spark ring">';
  const pts = [
    [65, 25],
    [295, 25],
    [295, 140],
    [65, 140],
  ];
  pts.forEach(([x, y], i) => {
    let [a, b] = pts[(i + 1) % 4],
      r = links.find(
        (l) =>
          l.name === "spark-" + (i + 1) + " / spark-" + (((i + 1) % 4) + 1),
      );
    ring +=
      '<path stroke="var(--' +
      (r?.state === "ok" ? "green" : "amber") +
      ')" stroke-width="2" d="M' +
      x +
      " " +
      y +
      "L" +
      a +
      " " +
      b +
      '"/><rect x="' +
      ((x + a) / 2 - 21) +
      '" y="' +
      ((y + b) / 2 - 11) +
      '" width="42" height="22" fill="var(--panel)"/><text x="' +
      (x + a) / 2 +
      '" y="' +
      ((y + b) / 2 + 4) +
      '" text-anchor="middle" fill="currentColor">' +
      (r?.lanes ?? "?") +
      "/2</text>";
  });
  pts.forEach(([x, y], i) => {
    ring +=
      '<rect x="' +
      (x - 49) +
      '" y="' +
      (y - 20) +
      '" width="98" height="40" rx="6" fill="var(--bg)" stroke="var(--line)"/><text fill="currentColor" x="' +
      x +
      '" y="' +
      (y + 4) +
      '" text-anchor="middle">Spark ' +
      (i + 1) +
      "</text>";
  });
  el("ring").innerHTML = ring + "</svg>";
  el("machines").innerHTML =
    rows
      .filter((r) => ["mini", "cluster"].includes(r.kind))
      .map((r) => {
        const fields = [
          ["CPU", r.cpu, "%"],
          ["RAM", r.ram, "%"],
          ["GPU", r.gpu, "%"],
          [
            r.swap != null ? "Swap" : r.unified ? "Unified" : "VRAM",
            r.swap ?? r.mem,
            r.swap != null ? " GiB" : "%",
          ],
          [
            "Disk free",
            r.name === "Mac mini"
              ? rows.find((v) => v.name === "Internal")?.free
              : r.free,
            " GB",
          ],
          ["GPU temp", r.temp, "°C"],
          ["Power", r.watts, " W"],
        ];
        return (
          '<div class="machine"><b class="' +
          tone(r) +
          '">' +
          esc(name(r.name)) +
          (r.state === "ok" ? "" : " · " + esc(r.state)) +
          "</b>" +
          fields
            .map(
              ([l, v, u]) =>
                "<span><small>" + l + "</small>" + esc(num(v, u)) + "</span>",
            )
            .join("") +
          "</div>"
        );
      })
      .join("") +
    "<p>Unified memory is shared with the GPU. Mac RAM includes compressed memory.</p>";
  el("volumes").innerHTML = by("volume")
    .map((r) =>
      line(
        r.name,
        r.free != null ? r.free + " GB · " + r.disk + "% used" : r.state,
        tone(r),
      ),
    )
    .join("");
  el("backups").innerHTML = by("backup")
    .map((r) =>
      line(
        r.name + " · " + r.state,
        r.success ? stamp(r.success) : "No reading",
        tone(r),
      ),
    )
    .join("");
  el("jobs").innerHTML = rows
    .filter((r) => ["service", "transport"].includes(r.kind))
    .map((r) =>
      line(r.name, r.state === "ok" ? r.info || "running" : r.state, tone(r)),
    )
    .join("");
  el("past").innerHTML =
    data.events
      .map((e) =>
        line(
          stamp(e.at),
          e.name +
            " · " +
            (e.state === "ok" ? "recovered" : e.state) +
            (e.ack ? " · acknowledged" : ""),
        ),
      )
      .join("") || "No transitions recorded";
  chart();
}
function freshness() {
  if (!data) return;
  const age = Math.round(
    data.now -
      Math.min(...data.rows.map((r) => r.at)) +
      (Date.now() - received) / 1000,
  );
  el("last").textContent = "MAC MINI  /  Sample age " + age + "s";
  if (age > 150 || age < 0 || !data.rows.length) {
    document.body.classList.add("expired");
    el("warning").textContent = "Stale readings. Check the collector.";
    el("summary").textContent = "Live status unknown";
  }
}
async function refresh() {
  const id = ++request;
  try {
    const response = await fetch("/api/" + el("range").value, {
      signal: AbortSignal.timeout(8000),
    });
    if (!response.ok) throw Error();
    const value = await response.json();
    if (id !== request) return;
    data = value;
    received = Date.now();
    document.body.classList.remove("expired");
    el("warning").textContent = "";
    render();
    freshness();
  } catch {
    if (id === request) {
      el("warning").textContent =
        "Hub unavailable. Any readings below are from the last connection.";
      el("summary").textContent = "Live status unknown";
      document.body.classList.add("expired");
    }
  }
}
el("alerts").onclick = async () => {
  if (
    !("Notification" in window) ||
    typeof Notification.requestPermission !== "function" ||
    (await Notification.requestPermission()) !== "granted"
  ) {
    el("alerts").textContent = "Alerts unavailable";
    return;
  }
  alerts = !alerts;
  el("alerts").textContent = alerts ? "Alerts on · this tab" : "Enable alerts";
  el("alerts").setAttribute("aria-pressed", alerts);
};
el("metric").onchange = chart;
el("range").onchange = refresh;
el("reload").onclick = refresh;
addEventListener("resize", chart);
setInterval(refresh, 15000);
setInterval(freshness, 1000);
refresh();
