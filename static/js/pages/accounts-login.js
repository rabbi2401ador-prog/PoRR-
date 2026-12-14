/* Page script for templates/accounts/login.html (moved out of the template so the
 * Content Security Policy can forbid inline scripts). */
(function () {
  var PORR_PAGE = document.currentScript ? document.currentScript.dataset : {};
document.querySelectorAll('#id_cif_number,#id_password').forEach(el => { el.classList.add('form-control','login-input'); });
const toggle = document.getElementById('togglePassword');
const password = document.getElementById('id_password');
toggle.addEventListener('click', () => {
  const show = password.type === 'password';
  password.type = show ? 'text' : 'password';
  toggle.textContent = show ? 'Hide' : 'Show';
  toggle.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
});
})();
