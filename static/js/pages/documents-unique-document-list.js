/* Page script for templates/documents/unique_document_list.html (moved out of the template so the
 * Content Security Policy can forbid inline scripts). */
(function () {
  var PORR_PAGE = document.currentScript ? document.currentScript.dataset : {};
(function () {
  const dropdowns = document.querySelectorAll('[data-unique-dropdown]');
  function refresh(dropdown) {
    const options = Array.from(dropdown.querySelectorAll('[data-unique-option]'));
    const checked = options.filter(input => input.checked);
    const all = dropdown.querySelector('[data-unique-select-all]');
    if (all) {
      all.checked = options.length > 0 && checked.length === options.length;
      all.indeterminate = checked.length > 0 && checked.length < options.length;
    }
    const text = dropdown.querySelector('.selection-text');
    const placeholder = dropdown.dataset.placeholder || 'Select';
    if (!checked.length) text.textContent = placeholder;
    else if (checked.length === 1) {
      const label = checked[0].closest('label');
      text.textContent = label ? label.querySelector('span')?.textContent.trim() || checked[0].value : checked[0].value;
    } else text.textContent = checked.length + ' selected';
  }
  dropdowns.forEach(dropdown => {
    const toggle = dropdown.querySelector('.unique-multi-toggle');
    const all = dropdown.querySelector('[data-unique-select-all]');
    const options = Array.from(dropdown.querySelectorAll('[data-unique-option]'));
    toggle.addEventListener('click', () => {
      const open = dropdown.classList.toggle('open');
      toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
      dropdowns.forEach(other => {
        if (other !== dropdown) {
          other.classList.remove('open');
          other.querySelector('.unique-multi-toggle').setAttribute('aria-expanded', 'false');
        }
      });
    });
    if (all) all.addEventListener('change', () => {
      options.forEach(input => { input.checked = all.checked; });
      refresh(dropdown);
    });
    options.forEach(input => input.addEventListener('change', () => refresh(dropdown)));
    refresh(dropdown);
  });
  document.addEventListener('click', event => {
    dropdowns.forEach(dropdown => {
      if (!dropdown.contains(event.target)) {
        dropdown.classList.remove('open');
        dropdown.querySelector('.unique-multi-toggle').setAttribute('aria-expanded', 'false');
      }
    });
  });
})();
})();
