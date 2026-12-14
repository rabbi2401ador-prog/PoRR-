/* Page script for templates/documents/document_form.html (moved out of the template so the
 * Content Security Policy can forbid inline scripts). */
(function () {
  var PORR_PAGE = document.currentScript ? document.currentScript.dataset : {};
document.addEventListener("DOMContentLoaded", function () {
  const company = document.getElementById("id_company");
  const criteria = document.getElementById("id_criteria");
  const validityMode = document.getElementById("id_validity_mode");
  const validityWrap = document.getElementById("field-wrap-validity_date");
  const search = document.getElementById("departmentSearch");
  const box = document.getElementById("departmentOptions");
  const selectedBox = document.getElementById("selectedDepartments");
  const hidden = document.getElementById("id_departments");
  const message = document.getElementById("departmentMessage");
  const endpoint = PORR_PAGE.departmentsUrl;
  const isUorm = PORR_PAGE.userRole === "UORM";
  const ownDepartment = (PORR_PAGE.ownDepartment || "");
  let departments = [];
  let selected = new Set(Array.from(hidden.options).filter(o => o.selected).map(o => o.value));
  let firstLoad = true;

  document.querySelectorAll("#document-form input, #document-form select, #document-form textarea").forEach(el => {
    if (el.type !== "hidden" && el.type !== "file") el.classList.add(el.tagName === "SELECT" ? "form-select" : "form-control");
  });
  function sync() {
    Array.from(hidden.options).forEach(o => o.selected = selected.has(o.value));
    renderSelected();
  }
  function renderSelected() {
    selectedBox.replaceChildren();
    departments.filter(d => selected.has(String(d.id))).forEach(d => {
      const chip = document.createElement("span");
      chip.className = "badge rounded-pill text-bg-primary py-2 px-3";
      chip.textContent = d.name + " ×";
      if (!(isUorm && criteria.value === "ONE_OFF")) {
        chip.style.cursor = "pointer";
        chip.title = "Click to remove";
        chip.addEventListener("click", () => { selected.delete(String(d.id)); sync(); renderOptions(); });
      }
      selectedBox.appendChild(chip);
    });
  }
  function renderOptions() {
    const term = (search.value || "").trim().toLowerCase();
    box.replaceChildren();
    const matches = departments.filter(d => d.name.toLowerCase().includes(term) || (d.code || "").toLowerCase().includes(term));
    if (!matches.length) {
      const empty = document.createElement("div");
      empty.className = "small text-secondary p-2";
      empty.textContent = departments.length ? "No matching department found." : "No departments available for this company.";
      box.appendChild(empty); return;
    }
    matches.forEach(d => {
      const id = String(d.id);
      const label = document.createElement("label");
      label.className = "d-flex align-items-center gap-2 p-2 rounded";
      label.style.cursor = "pointer";
      const cb = document.createElement("input");
      cb.type = "checkbox"; cb.className = "form-check-input m-0";
      cb.checked = selected.has(id);
      const oneOffUormLock = isUorm && criteria.value === "ONE_OFF";
      cb.disabled = oneOffUormLock || (!cb.checked && criteria.value === "ONE_OFF" && selected.size >= 1);
      const name = document.createElement("span");
      name.className = "small"; name.textContent = d.name + (d.code ? " (" + d.code + ")" : "");
      cb.addEventListener("change", () => {
        if (cb.checked) {
          if (criteria.value === "ONE_OFF" && selected.size >= 1) { cb.checked = false; return; }
          selected.add(id);
        } else selected.delete(id);
        sync(); renderOptions();
      });
      label.append(cb, name); box.appendChild(label);
    });
  }
  async function loadDepartments() {
    const companyId = company ? company.value : "";
    const preserved = firstLoad ? new Set(selected) : new Set();
    departments = []; selected.clear(); hidden.replaceChildren();
    box.textContent = "Loading departments…"; message.textContent = "";
    if (!companyId) { box.textContent = "Select a company to load departments."; return; }
    try {
      const response = await fetch(endpoint + "?company_id=" + encodeURIComponent(companyId), {
        credentials: "same-origin", headers: {"X-Requested-With":"XMLHttpRequest"}
      });
      if (!response.ok) throw new Error("Department request failed (" + response.status + ").");
      const data = await response.json(); departments = data.departments || [];
      departments.forEach(d => {
        const option = document.createElement("option"); option.value = String(d.id); option.textContent = d.name;
        hidden.appendChild(option);
      });
      if (isUorm && criteria.value === "ONE_OFF" && ownDepartment) selected.add(String(ownDepartment));
      else preserved.forEach(id => { if (departments.some(d => String(d.id) === id)) selected.add(id); });
      firstLoad = false;
      if (criteria.value === "ONE_OFF" && selected.size > 1) selected = new Set([selected.values().next().value]);
      sync(); renderOptions();
      if (!departments.length) message.textContent = "No departments are configured for this company.";
    } catch (e) { box.textContent = "Could not load departments."; message.textContent = e.message; }
  }
  function criteriaChanged() {
    if (criteria.value === "ONE_OFF") {
      if (isUorm && ownDepartment) selected = new Set([String(ownDepartment)]);
      else if (selected.size > 1) selected = new Set([selected.values().next().value]);
    }
    sync(); renderOptions();
  }
  function validityChanged() {
    const manualMode = validityMode && validityMode.value === "MANUAL";
    if (validityWrap) validityWrap.classList.toggle("d-none", !manualMode);
  }
  if (company) company.addEventListener("change", () => { firstLoad = false; loadDepartments(); });
  if (search) search.addEventListener("input", renderOptions);
  if (criteria) criteria.addEventListener("change", criteriaChanged);
  if (validityMode) { validityMode.addEventListener("change", validityChanged); validityChanged(); }
  if (company && company.value) loadDepartments();
});
})();
