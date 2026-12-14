/* Page script for templates/dashboard/reports.html (moved out of the template so the
 * Content Security Policy can forbid inline scripts). */
(function () {
  var PORR_PAGE = document.currentScript ? document.currentScript.dataset : {};
document.addEventListener("DOMContentLoaded", function () {
  const dropdowns = Array.from(document.querySelectorAll("[data-dropdown]"));

  function getOptionCheckboxes(dropdown) {
    return Array.from(dropdown.querySelectorAll('input[type="checkbox"]'))
      .filter(cb => !cb.hasAttribute("data-select-all"));
  }

  function updateSelectAllState(dropdown) {
    const selectAll = dropdown.querySelector('input[data-select-all]');
    if (!selectAll) return;
    const options = getOptionCheckboxes(dropdown).filter(cb => !cb.closest("label").classList.contains("is-hidden"));
    const checkedCount = options.filter(cb => cb.checked).length;
    selectAll.checked = options.length > 0 && checkedCount === options.length;
    selectAll.indeterminate = checkedCount > 0 && checkedCount < options.length;
  }

  function updateLabel(dropdown) {
    const checked = getOptionCheckboxes(dropdown).filter(cb => cb.checked);
    const label = dropdown.querySelector(".selection-text");
    if (!label) return;
    const placeholder = dropdown.dataset.placeholder || "Select options";
    if (!checked.length) {
      label.textContent = placeholder;
    } else if (checked.length === 1) {
      const text = checked[0].closest("label").querySelector("span").textContent.trim();
      label.textContent = text;
    } else {
      label.textContent = checked.length + " selected";
    }
    updateSelectAllState(dropdown);
  }

  function closeAll(except) {
    dropdowns.forEach(dropdown => {
      if (dropdown !== except) {
        dropdown.classList.remove("open");
        dropdown.querySelector(".multi-dropdown-toggle").setAttribute("aria-expanded", "false");
      }
    });
  }

  dropdowns.forEach(dropdown => {
    const button = dropdown.querySelector(".multi-dropdown-toggle");
    const optionCheckboxes = getOptionCheckboxes(dropdown);
    const fieldName = optionCheckboxes.length ? optionCheckboxes[0].name : "";
    dropdown.dataset.placeholder = dropdown.dataset.placeholder || (
      fieldName === "company" ? "Select companies" :
      fieldName === "department" ? "Select departments" :
      fieldName === "report_type" ? "Select Report type" :
      fieldName === "document_type" ? "Select categories" : "Select statuses"
    );

    button.addEventListener("click", function () {
      const willOpen = !dropdown.classList.contains("open");
      closeAll(dropdown);
      dropdown.classList.toggle("open", willOpen);
      button.setAttribute("aria-expanded", String(willOpen));
    });

    const selectAll = dropdown.querySelector('input[data-select-all]');
    if (selectAll) {
      selectAll.addEventListener("change", function () {
        getOptionCheckboxes(dropdown)
          .filter(cb => !cb.closest("label").classList.contains("is-hidden"))
          .forEach(cb => { cb.checked = selectAll.checked; });
        updateLabel(dropdown);
        if (fieldName === "company") filterDepartmentOptions();
      });
    }

    optionCheckboxes.forEach(cb => cb.addEventListener("change", function () {
      updateLabel(dropdown);
      if (cb.name === "company") filterDepartmentOptions();
    }));

    updateLabel(dropdown);
  });

  function filterDepartmentOptions() {
    const selectedCompanies = new Set(Array.from(document.querySelectorAll('input[name="company"]:checked')).map(x => x.value));
    document.querySelectorAll("[data-department-option]").forEach(option => {
      const visible = selectedCompanies.size === 0 || selectedCompanies.has(option.dataset.companyId);
      option.classList.toggle("is-hidden", !visible);
      const cb = option.querySelector('input[type="checkbox"]');
      if (!visible) cb.checked = false;
    });
    const deptDropdown = document.querySelector('input[name="department"]')?.closest("[data-dropdown]");
    if (deptDropdown) updateLabel(deptDropdown);
  }

  if (document.querySelector('input[name="company"]')) filterDepartmentOptions();
  document.addEventListener("click", function (event) {
    if (!event.target.closest("[data-dropdown]")) closeAll(null);
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") closeAll(null);
  });
});
})();
