/* Page script for templates/accounts/create_user.html (moved out of the template so the
 * Content Security Policy can forbid inline scripts). */
(function () {
  var PORR_PAGE = document.currentScript ? document.currentScript.dataset : {};
(function () {
  const companySelect = document.getElementById("id_company");
  const departmentSelect = document.getElementById("id_department");
  const roleSelect = document.getElementById("id_role");
  const note = document.getElementById("division-head-note");

  document.querySelectorAll("#id_company, #id_department, #id_role").forEach((el) => {
    el.classList.add("form-select");
    el.style.width = "100%";
    el.style.minWidth = "0";
  });
  document.querySelectorAll("input").forEach((el) => {
    if (el.type !== "hidden" && el.type !== "checkbox") el.classList.add("form-control");
  });

  const updateRoleNote = () => {
    if (note && roleSelect) {
      note.classList.toggle("d-none", roleSelect.value !== "DIVISION_HEAD");
    }
  };

  async function loadDepartments(preserveValue) {
    if (!companySelect || !departmentSelect) return;
    const previous = preserveValue || departmentSelect.value;
    departmentSelect.innerHTML = '<option value="">---------</option>';
    if (!companySelect.value) return;

    try {
      const url = PORR_PAGE.departmentsUrl + "?company_id=" + encodeURIComponent(companySelect.value);
      const response = await fetch(url, {
        method: "GET",
        headers: {"X-Requested-With": "XMLHttpRequest"}
      });
      if (!response.ok) {
        console.error("Department request failed:", response.status);
        return;
      }
      const data = await response.json();
      data.departments.forEach((item) => {
        const option = document.createElement("option");
        option.value = item.id;
        option.textContent = item.name;
        if (String(item.id) === String(previous)) option.selected = true;
        departmentSelect.appendChild(option);
      });
    } catch (error) {
      console.error("Unable to load departments:", error);
    }
  }

  if (companySelect && departmentSelect) {
    companySelect.addEventListener("change", () => loadDepartments(""));
    if (companySelect.value) loadDepartments(departmentSelect.value);
  }
  if (roleSelect) {
    roleSelect.addEventListener("change", updateRoleNote);
    updateRoleNote();
  }
})();
})();
