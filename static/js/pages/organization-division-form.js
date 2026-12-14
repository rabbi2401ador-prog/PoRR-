/* Page script for templates/organization/division_form.html (moved out of the template so the
 * Content Security Policy can forbid inline scripts). */
(function () {
  var PORR_PAGE = document.currentScript ? document.currentScript.dataset : {};
(function () {
  const company = document.getElementById('id_company');
  if (company) {
    company.addEventListener('change', function () {
      const url = new URL(window.location.href);
      url.searchParams.set('company', company.value);
      window.location.href = url.toString();
    });
  }

  const search = document.getElementById('departmentSearch');
  const options = Array.from(document.querySelectorAll('.department-option'));
  const count = document.getElementById('selectedDepartmentCount');

  function updateCount() {
    const checked = document.querySelectorAll('#departmentChecklist input[type="checkbox"]:checked').length;
    if (count) count.textContent = checked + ' selected';
  }

  if (search) {
    search.addEventListener('input', function () {
      const term = search.value.trim().toLowerCase();
      options.forEach(function (option) {
        const text = option.getAttribute('data-search') || option.textContent.toLowerCase();
        option.classList.toggle('is-hidden', !text.includes(term));
      });
    });
  }

  document.querySelectorAll('#departmentChecklist input[type="checkbox"]').forEach(function (box) {
    box.addEventListener('change', updateCount);
  });
  updateCount();
})();
})();
