(function () {
  const player = document.getElementById('cosmic-player');
  const shell = document.getElementById('cf-player');
  if (!player || !shell) return;

  const nextPanel = document.getElementById('cf-next');
  const autoplayToggle = document.getElementById('cf-autoplay-toggle');
  const introButton = document.getElementById('cf-skip-intro');
  const recapButton = document.getElementById('cf-skip-recap');
  const countdownLabel = document.getElementById('cf-next-countdown');
  const preferenceKey = `cosmicflix:autoplay-next:${shell.dataset.userId || 'user'}`;
  let autoplayEnabled = true;
  let countdownTimer;
  let secondsLeft = 10;

  try {
    const preference = window.localStorage.getItem(preferenceKey);
    if (preference === 'false') autoplayEnabled = false;
  } catch (error) {
    // Keep the default enabled when browser storage is unavailable.
  }

  function updateAutoplayToggle() {
    if (!autoplayToggle) return;
    autoplayToggle.textContent = autoplayEnabled ? 'Autoplay On' : 'Autoplay Off';
    autoplayToggle.setAttribute('aria-pressed', String(autoplayEnabled));
    autoplayToggle.title = autoplayEnabled ? 'Turn off autoplay next' : 'Turn on autoplay next';
  }

  function stopCountdown() {
    window.clearInterval(countdownTimer);
    countdownTimer = undefined;
  }

  function goToNextEpisode() {
    if (nextPanel) window.location.assign(nextPanel.dataset.nextUrl);
  }

  function startCountdown() {
    if (!nextPanel || !autoplayEnabled) return;
    stopCountdown();
    secondsLeft = 10;
    countdownLabel.innerHTML = `Starting in <strong>${secondsLeft}</strong> seconds`;
    countdownTimer = window.setInterval(function () {
      secondsLeft -= 1;
      if (secondsLeft <= 0) {
        stopCountdown();
        goToNextEpisode();
        return;
      }
      countdownLabel.innerHTML = `Starting in <strong>${secondsLeft}</strong> seconds`;
    }, 1000);
  }

  function showNextEpisode() {
    if (!nextPanel) return;
    stopCountdown();
    nextPanel.hidden = false;
    shell.classList.remove('controls-hidden');
    if (autoplayEnabled) {
      startCountdown();
    } else {
      countdownLabel.textContent = 'Autoplay is off';
    }
  }

  function readRange(startName, endName) {
    const startValue = Number.parseFloat(player.dataset[startName]);
    const endValue = Number.parseFloat(player.dataset[endName]);
    if (!Number.isFinite(startValue) || !Number.isFinite(endValue)
        || startValue < 0 || endValue <= startValue
        || !Number.isFinite(player.duration) || endValue > player.duration) {
      return null;
    }
    return { start: startValue, end: endValue };
  }

  function updateSkipButtons() {
    const now = player.currentTime;
    const intro = readRange('introStart', 'introEnd');
    const recap = readRange('recapStart', 'recapEnd');
    const showIntro = Boolean(intro && now >= intro.start && now < intro.end);
    const showRecap = Boolean(!showIntro && recap && now >= recap.start && now < recap.end);
    introButton.hidden = !showIntro;
    recapButton.hidden = !showRecap;
  }

  function skipTo(button, range) {
    const validRange = readRange(`${range}Start`, `${range}End`);
    if (validRange) player.currentTime = validRange.end;
    button.hidden = true;
  }

  introButton.addEventListener('click', function () { skipTo(introButton, 'intro'); });
  recapButton.addEventListener('click', function () { skipTo(recapButton, 'recap'); });
  player.addEventListener('timeupdate', updateSkipButtons);
  player.addEventListener('seeked', updateSkipButtons);
  player.addEventListener('loadedmetadata', updateSkipButtons);
  player.addEventListener('ended', showNextEpisode);
  player.addEventListener('play', function () {
    if (nextPanel && !nextPanel.hidden) {
      stopCountdown();
      nextPanel.hidden = true;
    }
  });

  if (autoplayToggle) {
    autoplayToggle.addEventListener('click', function () {
      autoplayEnabled = !autoplayEnabled;
      updateAutoplayToggle();
      try {
        window.localStorage.setItem(preferenceKey, String(autoplayEnabled));
      } catch (error) {
        // The current-page preference still works without persistent storage.
      }
      if (nextPanel && !nextPanel.hidden) {
        if (autoplayEnabled) startCountdown();
        else {
          stopCountdown();
          countdownLabel.textContent = 'Autoplay is off';
        }
      }
    });
  }

  if (nextPanel) {
    nextPanel.querySelector('[data-next-play]').addEventListener('click', goToNextEpisode);
    nextPanel.querySelector('[data-next-cancel]').addEventListener('click', function () {
      stopCountdown();
      nextPanel.hidden = true;
    });
  }

  updateAutoplayToggle();
  updateSkipButtons();
})();
