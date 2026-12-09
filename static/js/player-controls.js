(function () {
  const player = document.getElementById('cosmic-player');
  const shell = document.getElementById('cf-player');
  if (!player || !shell) return;

  const timeline = document.getElementById('cf-timeline');
  const currentTime = document.getElementById('cf-current');
  const durationTime = document.getElementById('cf-duration');
  const volume = document.getElementById('cf-volume');
  const speed = document.getElementById('cf-speed');
  const loading = document.getElementById('cf-loading');
  const error = document.getElementById('cf-error');
  const pipButton = shell.querySelector('[data-action="pip"]');
  const playButtons = shell.querySelectorAll('[data-action="play"]');
  let hideTimer;
  let seeking = false;

  function controlsHaveFocus() {
    const active = document.activeElement;
    return shell.querySelector('.cf-controls').contains(active)
      || shell.querySelector('.cf-center-controls').contains(active);
  }

  function formatTime(seconds) {
    if (!Number.isFinite(seconds) || seconds < 0) return '0:00';
    const total = Math.floor(seconds);
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const remainder = String(total % 60).padStart(2, '0');
    return hours ? `${hours}:${String(minutes).padStart(2, '0')}:${remainder}` : `${minutes}:${remainder}`;
  }

  function syncPlayButtons() {
    const playing = !player.paused && !player.ended;
    playButtons.forEach(function (button) {
      button.textContent = playing ? 'Pause' : 'Play';
      button.setAttribute('aria-label', playing ? 'Pause' : 'Play');
      button.title = playing ? 'Pause' : 'Play';
    });
  }

  function syncMuteButton() {
    const button = shell.querySelector('[data-action="mute"]');
    const muted = player.muted || player.volume === 0;
    button.textContent = muted ? 'Unmute' : 'Mute';
    button.setAttribute('aria-label', muted ? 'Unmute' : 'Mute');
    button.title = muted ? 'Unmute' : 'Mute';
    volume.value = muted ? '0' : String(player.volume);
  }

  function updateTimeline() {
    const duration = player.duration;
    const validDuration = Number.isFinite(duration) && duration > 0;
    if (!validDuration) {
      timeline.disabled = true;
      durationTime.textContent = '0:00';
      return;
    }

    timeline.disabled = false;
    durationTime.textContent = formatTime(duration);
    if (!seeking) {
      const fraction = Math.min(1, Math.max(0, player.currentTime / duration));
      timeline.value = String(Math.round(fraction * Number(timeline.max)));
      currentTime.textContent = formatTime(player.currentTime);
      const percent = fraction * 100;
      timeline.style.background = `linear-gradient(to right, #e50914 ${percent}%, rgb(255 255 255 / 38%) ${percent}%)`;
    }
  }

  function showControls() {
    shell.classList.remove('controls-hidden');
    window.clearTimeout(hideTimer);
    if (!player.paused && !player.ended) {
      hideTimer = window.setTimeout(function () {
        if (!controlsHaveFocus()) shell.classList.add('controls-hidden');
      }, 2600);
    }
  }

  function playOrPause() {
    if (player.paused || player.ended) {
      player.play().catch(function () {
        error.hidden = false;
      });
    } else {
      player.pause();
    }
  }

  function seekBy(seconds) {
    if (!Number.isFinite(player.duration)) return;
    player.currentTime = Math.min(player.duration, Math.max(0, player.currentTime + seconds));
    updateTimeline();
  }

  playButtons.forEach(function (button) { button.addEventListener('click', playOrPause); });
  shell.querySelector('[data-action="back"]').addEventListener('click', function () { seekBy(-10); });
  shell.querySelector('[data-action="forward"]').addEventListener('click', function () { seekBy(10); });
  shell.querySelector('[data-action="mute"]').addEventListener('click', function () {
    player.muted = !player.muted;
    syncMuteButton();
  });

  timeline.addEventListener('input', function () {
    seeking = true;
    const position = Number(timeline.value) / Number(timeline.max) * player.duration;
    currentTime.textContent = formatTime(position);
    const percent = Number(timeline.value) / Number(timeline.max) * 100;
    timeline.style.background = `linear-gradient(to right, #e50914 ${percent}%, rgb(255 255 255 / 38%) ${percent}%)`;
  });
  timeline.addEventListener('change', function () {
    player.currentTime = Number(timeline.value) / Number(timeline.max) * player.duration;
    seeking = false;
    updateTimeline();
  });

  volume.addEventListener('input', function () {
    player.volume = Number(volume.value);
    player.muted = player.volume === 0;
    syncMuteButton();
  });
  speed.addEventListener('change', function () {
    player.playbackRate = Number(speed.value);
  });

  shell.querySelector('[data-action="fullscreen"]').addEventListener('click', function () {
    if (document.fullscreenElement) {
      document.exitFullscreen();
    } else if (shell.requestFullscreen) {
      shell.requestFullscreen().catch(function () {});
    } else if (player.webkitEnterFullscreen) {
      player.webkitEnterFullscreen();
    }
  });

  const supportsPip = document.pictureInPictureEnabled && !player.disablePictureInPicture;
  pipButton.hidden = !supportsPip;
  pipButton.addEventListener('click', async function () {
    try {
      if (document.pictureInPictureElement) {
        await document.exitPictureInPicture();
      } else if (player.requestPictureInPicture) {
        await player.requestPictureInPicture();
      }
    } catch (pipError) {
      console.warn('Picture in picture is unavailable.', pipError);
    }
  });

  player.addEventListener('click', function () {
    playOrPause();
  });
  player.addEventListener('play', syncPlayButtons);
  player.addEventListener('pause', syncPlayButtons);
  player.addEventListener('ended', syncPlayButtons);
  player.addEventListener('timeupdate', updateTimeline);
  player.addEventListener('durationchange', updateTimeline);
  player.addEventListener('loadedmetadata', updateTimeline);
  player.addEventListener('volumechange', syncMuteButton);
  player.addEventListener('waiting', function () { loading.hidden = false; });
  player.addEventListener('seeking', function () { loading.hidden = false; });
  player.addEventListener('canplay', function () { loading.hidden = true; error.hidden = true; });
  player.addEventListener('playing', function () { loading.hidden = true; error.hidden = true; showControls(); });
  player.addEventListener('seeked', function () { loading.hidden = true; });
  player.addEventListener('error', function () { loading.hidden = true; error.hidden = false; });
  player.addEventListener('stalled', function () { if (!player.paused) loading.hidden = false; });

  shell.addEventListener('pointermove', showControls);
  shell.addEventListener('touchstart', showControls, { passive: true });
  shell.addEventListener('focusin', showControls);
  shell.addEventListener('focusout', function () { window.setTimeout(showControls, 0); });
  document.addEventListener('fullscreenchange', function () {
    const button = shell.querySelector('[data-action="fullscreen"]');
    const fullscreen = document.fullscreenElement === shell;
    button.textContent = fullscreen ? 'Exit fullscreen' : 'Fullscreen';
    button.setAttribute('aria-label', fullscreen ? 'Exit fullscreen' : 'Enter fullscreen');
  });

  document.addEventListener('keydown', function (event) {
    const target = event.target;
    if (target.closest('input, textarea, select, button, a, summary, [contenteditable="true"]')) return;

    const key = event.key.toLowerCase();
    if (event.code === 'Space' || key === ' ') {
      event.preventDefault();
      playOrPause();
    } else if (key === 'arrowleft') {
      event.preventDefault();
      seekBy(-10);
    } else if (key === 'arrowright') {
      event.preventDefault();
      seekBy(10);
    } else if (key === 'f') {
      event.preventDefault();
      shell.querySelector('[data-action="fullscreen"]').click();
    } else if (key === 'm') {
      event.preventDefault();
      shell.querySelector('[data-action="mute"]').click();
    } else if (key === 'arrowup' || key === 'arrowdown') {
      event.preventDefault();
      player.muted = false;
      player.volume = Math.min(1, Math.max(0, player.volume + (key === 'arrowup' ? 0.05 : -0.05)));
      syncMuteButton();
    }
    showControls();
  });

  syncPlayButtons();
  syncMuteButton();
  updateTimeline();
  player.controls = false;
  if (player.readyState < 3) loading.hidden = false;
})();
