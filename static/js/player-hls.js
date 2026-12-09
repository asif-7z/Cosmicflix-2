(function () {
  const player = document.getElementById('cosmic-player');
  const qualitySelect = document.getElementById('cf-quality');
  if (!player || !qualitySelect || !player.dataset.hlsUrl) return;

  const masterUrl = player.dataset.hlsUrl;
  let hlsClient = null;
  let playbackMode = 'mp4';

  function currentPosition() {
    return Number.isFinite(player.currentTime) && player.currentTime > 0
      ? player.currentTime
      : Number(player.dataset.position || 0);
  }

  function restoreAfterSourceChange(position, shouldPlay) {
    player.addEventListener('loadedmetadata', function () {
      if (Number.isFinite(player.duration) && position > 0) {
        player.currentTime = Math.min(position, Math.max(0, player.duration - 0.25));
      }
      if (shouldPlay) player.play().catch(function () {});
    }, { once: true });
  }

  function fallBackToMp4() {
    if (playbackMode === 'mp4') return;
    const position = currentPosition();
    const shouldPlay = !player.paused;
    playbackMode = 'mp4';
    qualitySelect.hidden = true;
    if (hlsClient) {
      hlsClient.destroy();
      hlsClient = null;
    }
    player.pause();
    restoreAfterSourceChange(position, shouldPlay);
    player.removeAttribute('src');
    player.load();
  }

  function switchNativeSource(url) {
    if (player.currentSrc === new URL(url, window.location.href).href) return;
    const position = currentPosition();
    const shouldPlay = !player.paused;
    player.pause();
    restoreAfterSourceChange(position, shouldPlay);
    player.src = url;
    player.load();
  }

  function useNativeHls() {
    playbackMode = 'native';
    const position = currentPosition();
    restoreAfterSourceChange(position, player.autoplay || !player.paused);
    player.addEventListener('error', fallBackToMp4);
    player.src = masterUrl;
    player.load();
    qualitySelect.hidden = false;
  }

  function useHlsJs() {
    const script = document.createElement('script');
    script.src = 'https://cdn.jsdelivr.net/npm/hls.js@1.7.4/dist/hls.min.js';
    script.async = true;
    script.onload = function () {
      if (!window.Hls || !window.Hls.isSupported()) return;
      playbackMode = 'hlsjs';
      const position = currentPosition();
      const shouldPlay = player.autoplay || !player.paused;
      hlsClient = new window.Hls({ capLevelToPlayerSize: true });
      hlsClient.attachMedia(player);
      hlsClient.on(window.Hls.Events.MEDIA_ATTACHED, function () {
        hlsClient.loadSource(masterUrl);
      });

      hlsClient.on(window.Hls.Events.MANIFEST_PARSED, function () {
        qualitySelect.replaceChildren();
        const automatic = document.createElement('option');
        automatic.value = 'auto';
        automatic.textContent = 'Auto';
        qualitySelect.append(automatic);

        hlsClient.levels.forEach(function (level, index) {
          const option = document.createElement('option');
          option.value = String(index);
          option.textContent = level.height ? String(level.height) + 'p' : 'Level ' + (index + 1);
          qualitySelect.append(option);
        });
        qualitySelect.value = 'auto';
        qualitySelect.hidden = false;
        hlsClient.currentLevel = -1;
        restoreAfterSourceChange(position, shouldPlay);
      });

      hlsClient.on(window.Hls.Events.ERROR, function (_event, data) {
        if (data.fatal) fallBackToMp4();
      });
    };
    script.onerror = function () {
      console.warn('HLS playback library could not be loaded; using the MP4 source.');
    };
    document.head.append(script);
  }

  qualitySelect.addEventListener('change', function () {
    if (playbackMode === 'native') {
      const option = qualitySelect.selectedOptions[0];
      if (option && option.dataset.nativeUrl) switchNativeSource(option.dataset.nativeUrl);
    } else if (playbackMode === 'hlsjs' && hlsClient) {
      hlsClient.currentLevel = qualitySelect.value === 'auto'
        ? -1 : Number.parseInt(qualitySelect.value, 10);
    }
  });

  if (player.canPlayType('application/vnd.apple.mpegurl')) useNativeHls();
  else useHlsJs();
})();
