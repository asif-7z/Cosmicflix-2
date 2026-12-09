(function () {
  document.querySelectorAll('[data-progress-remove]').forEach(function (form) {
    form.addEventListener('submit', async function (event) {
      event.preventDefault();
      const token = form.querySelector('[name="csrfmiddlewaretoken"]').value;
      try {
        const response = await fetch(form.action, {
          method: 'DELETE',
          credentials: 'same-origin',
          headers: { 'X-CSRFToken': token },
        });
        if (response.ok) form.closest('[data-progress-card]').remove();
      } catch (error) {
        console.warn('Could not remove this item from Continue Watching.', error);
      }
    });
  });
})();
