const API = "/api";

const KIND_LABELS = {
  parent_of: "est le parent de",
  child_of: "est l'enfant de",
  grandparent_of: "est le grand-père/la grand-mère de",
  grandchild_of: "est le petit-fils/la petite-fille de",
  siblings: "frère/sœur de",
  spouses: "en couple avec",
  aunt_uncle_of: "oncle/tante de",
  nephew_niece_of: "neveu/nièce de",
  cousins: "cousin(e) de",
  sibling_in_law: "beau-frère/belle-sœur de",
  parent_in_law_of: "est le beau-père/la belle-mère de",
  child_in_law_of: "est le beau-fils/la belle-fille de",
  friends: "ami(e) de",
  frequent_companion: "compagnon fréquent de",
};

let selectedPersonId = null;
let selectedOtherPersonId = null;

async function api(path, opts) {
  const res = await fetch(API + path, opts);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

function debounce(fn, delay) {
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), delay);
  };
}

// --- Search (dropdown, left panel) ---

const personSelect = document.getElementById("person-select");

async function populatePersonSelect() {
  const people = await api("/people");
  for (const p of people) {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = p.name;
    personSelect.appendChild(opt);
  }
}

personSelect.addEventListener("change", () => {
  if (!personSelect.value) return;
  const name = personSelect.options[personSelect.selectedIndex].textContent;
  selectPerson(personSelect.value, name);
});

// --- Person detail (middle panel) ---

async function selectPerson(id, name) {
  selectedPersonId = id;
  personSelect.value = id;
  document.getElementById("person-empty").classList.add("hidden");
  document.getElementById("person-detail").classList.remove("hidden");
  document.getElementById("person-name").textContent = name;

  const person = await api(`/people/${id}`);
  const meta = [];
  if (!person.birth_date && person.birth_year_estimate) meta.push(`né(e) vers ${person.birth_year_estimate}`);
  if (person.gender) meta.push(person.gender === "male" ? "garçon" : "fille");
  meta.push(`${person.photo_count} photo(s)`);
  document.getElementById("person-meta").textContent = meta.join(" · ");
  document.getElementById("birth-date-input").value = person.birth_date || "";
  document.getElementById("birth-date-status").textContent = "";

  await renderPersonPhotos();
  await renderRelations();
  await renderVisualHintsRaw();
}

document.getElementById("birth-date-save").addEventListener("click", async () => {
  const statusEl = document.getElementById("birth-date-status");
  const value = document.getElementById("birth-date-input").value || null;
  try {
    await api(`/people/${selectedPersonId}/birth-date`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ birth_date: value }),
    });
    statusEl.textContent = "Enregistré.";
    const person = await api(`/people/${selectedPersonId}`);
    const meta = [];
    if (!person.birth_date && person.birth_year_estimate) meta.push(`né(e) vers ${person.birth_year_estimate}`);
    if (person.gender) meta.push(person.gender === "male" ? "garçon" : "fille");
    meta.push(`${person.photo_count} photo(s)`);
    document.getElementById("person-meta").textContent = meta.join(" · ");
  } catch (e) {
    statusEl.textContent = "Erreur : " + e.message;
  }
});

async function renderPersonPhotos() {
  const photosEl = document.getElementById("person-photos");
  const assetIds = await api(`/people/${selectedPersonId}/photos`);
  photosEl.innerHTML = "";
  if (!assetIds.length) {
    photosEl.innerHTML = '<div class="no-photos">Aucune photo trouvée.</div>';
    return;
  }
  for (const assetId of assetIds) {
    const img = document.createElement("img");
    img.src = `${API}/assets/${assetId}/thumbnail`;
    img.loading = "lazy";
    photosEl.appendChild(img);
  }
}

populatePersonSelect();

async function renderRelations() {
  const relations = await api(`/people/${selectedPersonId}/relations`);
  const body = document.getElementById("relations-body");
  body.innerHTML = "";
  for (const r of relations) {
    const tr = document.createElement("tr");

    const kindTd = document.createElement("td");
    const select = document.createElement("select");
    select.className = "kind-select";
    for (const [value, label] of Object.entries(KIND_LABELS)) {
      const opt = document.createElement("option");
      opt.value = value;
      opt.textContent = label;
      if (value === r.kind) opt.selected = true;
      select.appendChild(opt);
    }
    kindTd.appendChild(select);

    const nameTd = document.createElement("td");
    nameTd.textContent = r.other_name;

    const sourceTd = document.createElement("td");
    sourceTd.innerHTML = `<span class="badge ${r.source}">${r.source}</span>`;

    const confidenceTd = document.createElement("td");
    confidenceTd.textContent = r.confidence != null ? r.confidence.toFixed(2) : "-";

    const actionsTd = document.createElement("td");
    actionsTd.className = "row-actions";

    const confirmBtn = document.createElement("button");
    confirmBtn.className = "link-btn confirm";
    confirmBtn.textContent = "confirmer";
    confirmBtn.onclick = async () => {
      await api("/relations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ person_a_id: selectedPersonId, person_b_id: r.other_id, kind: select.value }),
      });
      await renderRelations();
    };
    // Already verified as-is: nothing to confirm. Re-show the button if the
    // user picks a different kind in the dropdown (a correction to save).
    confirmBtn.classList.toggle("hidden", r.source === "verified");
    select.addEventListener("change", () => {
      confirmBtn.classList.toggle("hidden", r.source === "verified" && select.value === r.kind);
    });

    const deleteBtn = document.createElement("button");
    deleteBtn.className = "link-btn delete";
    deleteBtn.textContent = "supprimer";
    deleteBtn.onclick = async () => {
      await api(`/relations/${selectedPersonId}/${r.other_id}`, { method: "DELETE" });
      await renderRelations();
    };
    actionsTd.append(confirmBtn, deleteBtn);

    tr.append(kindTd, nameTd, sourceTd, confidenceTd, actionsTd);
    body.appendChild(tr);
  }
}

async function renderVisualHintsRaw() {
  const hints = await api(`/people/${selectedPersonId}/visual-hints`);
  const el = document.getElementById("visual-hints-raw");
  if (!hints.length) {
    el.textContent = "Aucun indice visuel enregistré pour l'instant.";
    return;
  }
  el.innerHTML = hints
    .map((h) => `<div>${h.other_name} — ${h.relation_type} (${h.photo_count} photo(s))</div>`)
    .join("");
}

// --- Add relation form ---

const otherSearchInput = document.getElementById("other-person-search");
const otherResults = document.getElementById("other-person-results");

otherSearchInput.addEventListener("input", debounce(async () => {
  const q = otherSearchInput.value.trim();
  if (!q) { otherResults.innerHTML = ""; return; }
  const people = await api(`/people?q=${encodeURIComponent(q)}`);
  otherResults.innerHTML = "";
  for (const p of people) {
    if (p.id === selectedPersonId) continue;
    const li = document.createElement("li");
    li.textContent = p.name;
    li.onclick = () => {
      selectedOtherPersonId = p.id;
      document.getElementById("other-person-id").value = p.id;
      document.getElementById("other-person-selected").textContent = `Sélectionné : ${p.name}`;
      otherResults.innerHTML = "";
      otherSearchInput.value = "";
    };
    otherResults.appendChild(li);
  }
}, 250));

document.getElementById("add-relation-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!selectedOtherPersonId) {
    alert("Choisissez d'abord l'autre personne.");
    return;
  }
  const kind = document.getElementById("relation-kind").value;
  await api("/relations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ person_a_id: selectedPersonId, person_b_id: selectedOtherPersonId, kind }),
  });
  selectedOtherPersonId = null;
  document.getElementById("other-person-selected").textContent = "";
  await renderRelations();
  await renderInsights();
});

// --- Global insights (right panel) ---

async function renderInsights() {
  const [contradictions, hints] = await Promise.all([
    api("/insights/contradictions"),
    api("/insights/visual-hints"),
  ]);

  const cList = document.getElementById("contradictions-list");
  cList.innerHTML = "";
  if (!contradictions.length) {
    cList.innerHTML = '<div class="insight-card">Aucune contradiction détectée.</div>';
  }
  for (const c of contradictions) {
    const card = document.createElement("div");
    card.className = "insight-card";
    card.innerHTML = `
      <div><strong>${c.name_a}</strong> et <strong>${c.name_b}</strong> classés "${c.relation_type}",
      mais tous deux parents de <strong>${c.shared_child_name}</strong> — probablement un couple.</div>
      <button>Marquer comme couple</button>
    `;
    card.querySelector("button").onclick = async () => {
      await api("/relations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ person_a_id: c.id_a, person_b_id: c.id_b, kind: "spouses" }),
      });
      await renderInsights();
      if (selectedPersonId) await renderRelations();
    };
    cList.appendChild(card);
  }

  const hList = document.getElementById("visual-hints-list");
  hList.innerHTML = "";
  if (!hints.length) {
    hList.innerHTML = '<div class="insight-card">Aucun indice visuel fort pour l\'instant.</div>';
  }
  const kindMap = { couple: "spouses", parent_enfant: "parent_of", fratrie: "siblings", oncle_tante: "aunt_uncle_of", amis: "friends" };
  for (const h of hints) {
    const card = document.createElement("div");
    card.className = "insight-card";
    card.innerHTML = `
      <div><strong>${h.name_a}</strong> et <strong>${h.name_b}</strong> :
      "${h.relation_type}" observé sur ${h.agreement_count}/${h.photo_count} photos.</div>
      <button>Confirmer</button>
    `;
    const kind = kindMap[h.relation_type];
    if (kind) {
      card.querySelector("button").onclick = async () => {
        await api("/relations", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ person_a_id: h.id_a, person_b_id: h.id_b, kind }),
        });
        await renderInsights();
        if (selectedPersonId) await renderRelations();
      };
    } else {
      card.querySelector("button").remove();
    }
    hList.appendChild(card);
  }
}

// --- Reprocess trigger ---

document.getElementById("reprocess-btn").addEventListener("click", async () => {
  const statusEl = document.getElementById("reprocess-status");
  try {
    const res = await api("/reprocess/trigger", { method: "POST" });
    statusEl.textContent = res.status === "triggered" ? "Déclenché..." : "Déjà en cours...";
    pollStatus();
  } catch (e) {
    statusEl.textContent = "Erreur : " + e.message;
  }
});

async function pollStatus() {
  const statusEl = document.getElementById("reprocess-status");
  try {
    const res = await api("/reprocess/status");
    statusEl.textContent = res.running ? "En cours..." : "Terminé.";
    if (res.running) setTimeout(pollStatus, 5000);
  } catch (e) {
    statusEl.textContent = "Statut inconnu";
  }
}

renderInsights();

// --- Logout button ---
const logoutBtn = document.getElementById("logout-btn");
logoutBtn.addEventListener("click", () => {
  // Use OAuth end-session endpoint with post_logout_redirect_uri
  const logoutUrl = new URL("https://sso.caronboulme.fr/application/o/familly-tree/end-session/");
  logoutUrl.searchParams.set("post_logout_redirect_uri", `${window.location.origin}/logged-out`);
  window.location.href = logoutUrl.toString();
});
