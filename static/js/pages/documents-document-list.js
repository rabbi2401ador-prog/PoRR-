/* Page script for templates/documents/document_list.html (moved out of the template so the
 * Content Security Policy can forbid inline scripts). */
(function () {
  var PORR_PAGE = document.currentScript ? document.currentScript.dataset : {};
    (function () {
      const form = document.getElementById("documentRegisterFilters");
      if (!form) return;
      const teamErm = (PORR_PAGE.teamErm === "true");
      if (teamErm) {
        const dropdowns = Array.from(form.querySelectorAll("[data-filter-dropdown]"));
        const companyBoxes = Array.from(form.querySelectorAll("[data-company-checkbox]"));
        const departmentRows = Array.from(form.querySelectorAll("[data-department-option]"));
        const departmentBoxes = Array.from(form.querySelectorAll("[data-department-checkbox]"));
        function updateSummary(name) {
          const box = form.querySelector(`[data-filter-dropdown="${name}"]`);
          if (!box) return;
          const checked = Array.from(box.querySelectorAll('input[type="checkbox"]:checked'));
          const summary = box.querySelector(`[data-filter-summary="${name}"]`);
          const total = box.querySelectorAll('input[type="checkbox"]').length;
          if (!checked.length) summary.textContent = name === "company" ? "Select companies" : name === "department" ? "Select departments" : "Select statuses";
          else if (checked.length === total) summary.textContent = `All ${name === "company" ? "companies" : name === "department" ? "departments" : "statuses"} selected`;
          else summary.textContent = `${checked.length} selected`;
        }
        function syncDepartments() {
          const selected = companyBoxes.filter(x => x.checked).map(x => x.value);
          departmentRows.forEach(row => {
            const visible = selected.length === 0 || selected.includes(row.dataset.companyId);
            row.hidden = !visible;
            const checkbox = row.querySelector("input");
            checkbox.disabled = !visible;
            if (!visible) checkbox.checked = false;
          });
          updateSummary("department");
        }
        companyBoxes.forEach(box => box.addEventListener("change", () => { syncDepartments(); updateSummary("company"); }));
        departmentBoxes.forEach(box => box.addEventListener("change", () => updateSummary("department")));
        form.querySelectorAll('[data-status-checkbox]').forEach(box => box.addEventListener("change", () => updateSummary("status")));
        dropdowns.forEach(dropdown => {
          const trigger = dropdown.querySelector(".filter-dropdown-trigger");
          trigger.addEventListener("click", () => {
            const willOpen = !dropdown.classList.contains("is-open");
            dropdowns.forEach(item => { item.classList.remove("is-open"); item.querySelector(".filter-dropdown-trigger").setAttribute("aria-expanded", "false"); });
            if (willOpen) { dropdown.classList.add("is-open"); trigger.setAttribute("aria-expanded", "true"); }
          });
        });
        form.querySelectorAll("[data-select-all]").forEach(button => button.addEventListener("click", () => {
          const name = button.dataset.selectAll;
          const dropdown = form.querySelector(`[data-filter-dropdown="${name}"]`);
          dropdown.querySelectorAll('input[type="checkbox"]:not(:disabled)').forEach(box => { if (!box.closest("label").hidden) box.checked = true; });
          if (name === "company") syncDepartments();
          updateSummary(name);
        }));
        form.querySelectorAll("[data-clear]").forEach(button => button.addEventListener("click", () => {
          const name = button.dataset.clear;
          const dropdown = form.querySelector(`[data-filter-dropdown="${name}"]`);
          dropdown.querySelectorAll('input[type="checkbox"]').forEach(box => box.checked = false);
          if (name === "company") syncDepartments();
          updateSummary(name);
        }));
        document.addEventListener("click", event => {
          if (!event.target.closest("[data-filter-dropdown]")) dropdowns.forEach(item => { item.classList.remove("is-open"); item.querySelector(".filter-dropdown-trigger").setAttribute("aria-expanded", "false"); });
        });
        syncDepartments();
        ["company", "department", "status"].forEach(updateSummary);
      } else {
        const companySelect = document.getElementById("registerCompany");
        const departmentSelect = document.getElementById("registerDepartment");
        if (companySelect && departmentSelect) companySelect.addEventListener("change", function () { departmentSelect.value = ""; form.submit(); });
      }
    })();
  
})();
