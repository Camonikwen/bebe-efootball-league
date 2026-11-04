const $ = (id) => document.getElementById(id);

function flash(msg, type = "") {
  $("flash").innerHTML = msg ? `<div class="banner ${type}">${msg}</div>` : "";
}

async function api(path, opts = {}) {
  const res = await fetch(path, {
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || "Request failed");
  return data;
}

async function load() {
  try {
    const data = await api("/api/admin/overview");
    $("loginCard").classList.add("hidden");
    $("desk").classList.remove("hidden");
    render(data);
  } catch {
    $("loginCard").classList.remove("hidden");
    $("desk").classList.add("hidden");
  }
}

function render(data) {
  const s = data.stats;
  $("stats").innerHTML = [
    ["Players", s.players],
    ["In queue", s.queued],
    ["Open matches", s.open_matches],
    ["Complaints", s.open_complaints],
  ]
    .map(([k, v]) => `<div class="stat"><b>${v}</b><span>${k}</span></div>`)
    .join("");

  $("queue").innerHTML = data.queue.length
    ? data.queue
        .map(
          (p) =>
            `<div class="tiny" style="padding:6px 0;border-bottom:1px solid var(--line)">
              @${p.x_handle} · ${p.division} · ${p.rating} · ${p.platform}
            </div>`
        )
        .join("")
    : `<p class="muted">Empty.</p>`;

  $("live").innerHTML = data.live.length
    ? data.live.map(matchCard).join("")
    : `<p class="muted">No open matches.</p>`;

  $("complaints").innerHTML = data.complaints.length
    ? data.complaints.map(complaintCard).join("")
    : `<p class="muted">No open complaints.</p>`;

  $("recent").innerHTML = `<table>
    <thead><tr><th>#</th><th>Fixture</th><th>Score</th><th>Status</th></tr></thead>
    <tbody>
      ${data.recent
        .map(
          (m) => `<tr>
            <td>${m.id}</td>
            <td>@${m.player_a.x_handle} vs @${m.player_b.x_handle}</td>
            <td>${m.score_a ?? "-"}-${m.score_b ?? "-"}</td>
            <td>${m.status}</td>
          </tr>`
        )
        .join("")}
    </tbody>
  </table>`;

  bindAdmin();
}

function matchCard(m) {
  return `<div class="match-box" style="margin-bottom:10px">
    <div class="row">
      <span class="pill live">${m.status}</span>
      <span class="pill">#${m.id}</span>
      ${m.room_code ? `<span class="pill">Room ${m.room_code}</span>` : ""}
    </div>
    <p><b>@${m.player_a.x_handle}</b> ${m.score_a ?? "-"} — ${m.score_b ?? "-"} <b>@${m.player_b.x_handle}</b></p>
    ${m.screenshot ? `<img class="shot" src="/uploads/${m.screenshot}" alt="shot">` : ""}
    <div class="row" style="margin-top:8px">
      <button class="btn gold" data-force="${m.id}">Force confirm</button>
      <button class="btn mint" data-win="${m.id}:${m.player_a.id}">Forfeit to A</button>
      <button class="btn mint" data-win="${m.id}:${m.player_b.id}">Forfeit to B</button>
      <button class="btn danger" data-void="${m.id}">Void</button>
    </div>
  </div>`;
}

function complaintCard(c) {
  const m = c.match;
  return `<div class="match-box" style="margin-bottom:10px">
    <div class="row"><span class="pill gold">Complaint #${c.id}</span><span class="pill">Match #${c.match_id}</span></div>
    <p class="tiny">From @${c.x_handle} (${c.ign})</p>
    <p>${escapeHtml(c.body)}</p>
    ${c.screenshot ? `<img class="shot" src="/uploads/${c.screenshot}" alt="evidence">` : ""}
    <p class="tiny">Fixture: @${m.player_a.x_handle} vs @${m.player_b.x_handle} · ${m.status} · ${m.score_a ?? "-"}-${m.score_b ?? "-"}</p>
    <label>Admin note</label>
    <input id="note-${c.id}" placeholder="What you decided" />
    <div class="row" style="margin-top:8px">
      <button class="btn ghost" data-res="${c.id}:dismiss">Dismiss</button>
      <button class="btn gold" data-res="${c.id}:force-confirm">Keep submitted score</button>
      <button class="btn danger" data-res="${c.id}:void">Void match</button>
      <button class="btn mint" data-res="${c.id}:forfeit_a">Give match to A</button>
      <button class="btn mint" data-res="${c.id}:forfeit_b">Give match to B</button>
    </div>
  </div>`;
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}

function bindAdmin() {
  document.querySelectorAll("[data-force]").forEach((btn) => {
    btn.onclick = () => act("/api/admin/force-confirm", { match_id: Number(btn.dataset.force) });
  });
  document.querySelectorAll("[data-void]").forEach((btn) => {
    btn.onclick = () => act("/api/admin/void", { match_id: Number(btn.dataset.void) });
  });
  document.querySelectorAll("[data-win]").forEach((btn) => {
    const [match_id, winner_id] = btn.dataset.win.split(":").map(Number);
    btn.onclick = () => act("/api/admin/forfeit", { match_id, winner_id });
  });
  document.querySelectorAll("[data-res]").forEach((btn) => {
    btn.onclick = () => {
      const [id, action] = btn.dataset.res.split(":");
      const note = document.getElementById(`note-${id}`)?.value || "";
      act("/api/admin/resolve", { complaint_id: Number(id), action, note });
    };
  });
}

async function act(path, body) {
  try {
    await api(path, { method: "POST", body: JSON.stringify(body) });
    flash("Updated.", "ok");
    load();
  } catch (e) {
    flash(e.message, "err");
  }
}

$("adminLoginBtn").onclick = async () => {
  try {
    await api("/api/admin/login", { method: "POST", body: JSON.stringify({ pin: $("adminPin").value }) });
    flash("Desk open.", "ok");
    load();
  } catch (e) {
    flash(e.message, "err");
  }
};

$("refreshBtn").onclick = load;
load();
setInterval(load, 10000);
