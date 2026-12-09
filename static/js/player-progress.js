(function () {
  const player = document.getElementById('cosmic-player');
  if (!player) return;

  const endpoint = player.dataset.progressUrl;
  let revision = Number.parseInt(player.dataset.revision || '0', 10);
  let lastSentAt = 0;
  let savePending = false;
  let forceSaveQueued = false;

  function csrfToken() {
    const cookie = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    if (cookie) return decodeURIComponent(cookie[1]);
    const field = document.querySelector('input[name="csrfmiddlewaretoken"]');
    return field ? field.value : '';
  }

  function savedPosition() {
    const position = Number(player.dataset.position || 0);
    const duration = Number(player.dataset.duration || 0);
    if (duration > 0 && position >= duration * 0.95 && position >= duration - 30) return 0;
    return position;
  }

  player.addEventListener('loadedmetadata', function () {
    const position = savedPosition();
    if (position > 0 && Number.isFinite(player.duration) && position < player.duration) {
      player.currentTime = position;
    }
  }, { once: true });

  async function saveProgress(force) {
    if (savePending) {
      if (force) forceSaveQueued = true;
      return;
    }
    if (!Number.isFinite(player.duration) || player.duration <= 0) return;
    const now = Date.now();
    if (!force && now - lastSentAt < 9000) return;

    savePending = true;
    lastSentAt = now;
    const payload = JSON.stringify({
      position: Math.max(0, Math.min(player.currentTime, player.duration)),
      duration: player.duration,
      revision: revision,
    });

    try {
      const response = await fetch(endpoint, {
        method: 'POST',
        credentials: 'same-origin',
        keepalive: force,
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': csrfToken(),
        },
        body: payload,
      });
      if (response.status === 409) {
        const current = await response.json();
        if (Number.isInteger(current.revision)) revision = current.revision;
      } else if (response.ok) {
        const saved = await response.json();
        if (Number.isInteger(saved.revision)) revision = saved.revision;
      } else {
        console.warn('Could not save playback progress.');
      }
    } catch (error) {
      console.warn('Could not save playback progress.', error);
    } finally {
      savePending = false;
      if (forceSaveQueued) {
        forceSaveQueued = false;
        saveProgress(true);
      }
    }
  }

  window.setInterval(function () { saveProgress(false); }, 12000);
  player.addEventListener('pause', function () { saveProgress(true); });
  player.addEventListener('ended', function () { saveProgress(true); });
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'hidden') saveProgress(true);
  });
  window.addEventListener('pagehide', function () { saveProgress(true); });
})();
