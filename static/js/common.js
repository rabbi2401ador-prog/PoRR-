/*
 * Behaviour shared by every page. Replaces inline event handlers (onclick=,
 * onsubmit=, javascript: links), which the Content Security Policy blocks.
 *
 *   <form data-confirm="Are you sure?">     -> asks before submitting
 *   <a href="#" data-alert="Message">        -> shows a message
 *   <a href="#" data-history-back>           -> goes back one page
 */
(function () {
  "use strict";

  document.addEventListener("submit", function (event) {
    var form = event.target;
    var message = form && form.getAttribute && form.getAttribute("data-confirm");
    if (message && !window.confirm(message)) {
      event.preventDefault();
    }
  }, true);

  document.addEventListener("click", function (event) {
    var link = event.target.closest ? event.target.closest("[data-alert], [data-history-back]") : null;
    if (!link) {
      return;
    }
    event.preventDefault();
    if (link.hasAttribute("data-history-back")) {
      window.history.back();
    } else {
      window.alert(link.getAttribute("data-alert"));
    }
  });
})();
