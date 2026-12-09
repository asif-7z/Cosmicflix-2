(function () {
  const player = document.getElementById('cosmic-player');
  const shell = document.getElementById('cf-player');
  const subtitleSelect = document.getElementById('cf-subtitles');
  const sizeSelect = document.getElementById('cf-subtitle-size');
  if (!player || !shell || !subtitleSelect || !sizeSelect) return;

  const trackElements = Array.from(player.querySelectorAll('track[kind="subtitles"]'));
  if (!trackElements.length) return;

  const userId = shell.dataset.userId || 'user';
  const trackPreferenceKey = `cosmicflix:subtitle-track:${userId}`;
  const sizePreferenceKey = `cosmicflix:subtitle-size:${userId}`;
  const defaultSelection = subtitleSelect.value;

  function readPreference(key) {
    try {
      return window.localStorage.getItem(key);
    } catch (error) {
      return null;
    }
  }

  function writePreference(key, value) {
    try {
      window.localStorage.setItem(key, value);
    } catch (error) {
      // Player settings continue to work for this page without storage.
    }
  }

  function applySubtitleChoice(persist) {
    const selectedId = subtitleSelect.value;
    trackElements.forEach(function (element) {
      try {
        element.track.mode = selectedId !== 'off'
          && element.dataset.subtitleId === selectedId ? 'showing' : 'disabled';
      } catch (error) {
        const option = subtitleSelect.querySelector(`option[value="${element.dataset.subtitleId}"]`);
        if (option) option.disabled = true;
      }
    });
    if (persist) writePreference(trackPreferenceKey, selectedId);
  }

  function applySize(size, persist) {
    const validSize = ['small', 'medium', 'large'].includes(size) ? size : 'medium';
    sizeSelect.value = validSize;
    shell.classList.remove('captions-small', 'captions-medium', 'captions-large');
    shell.classList.add(`captions-${validSize}`);
    if (persist) writePreference(sizePreferenceKey, validSize);
  }

  const savedTrack = readPreference(trackPreferenceKey);
  const hasSavedTrack = Array.from(subtitleSelect.options).some(function (option) {
    return option.value === savedTrack && !option.disabled;
  });
  subtitleSelect.value = hasSavedTrack ? savedTrack : defaultSelection;
  applySubtitleChoice(false);
  applySize(readPreference(sizePreferenceKey) || 'medium', false);

  subtitleSelect.addEventListener('change', function () { applySubtitleChoice(true); });
  sizeSelect.addEventListener('change', function () { applySize(sizeSelect.value, true); });

  trackElements.forEach(function (element) {
    element.addEventListener('error', function () {
      const option = subtitleSelect.querySelector(`option[value="${element.dataset.subtitleId}"]`);
      if (option) option.disabled = true;
      if (subtitleSelect.value === element.dataset.subtitleId) {
        subtitleSelect.value = 'off';
        applySubtitleChoice(true);
      }
    });
  });
})();
