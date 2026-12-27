// Runs inside YouTube's own page, the only place the player can be asked which sizes a video has.
document.addEventListener('husnexa-ask-qualities', () => {
  const player = location.pathname.startsWith('/shorts/')
    ? [...document.querySelectorAll('#shorts-player')].find((one) => one.clientWidth > 0)
    : document.querySelector('#movie_player');
  const levels = player?.getAvailableQualityLevels?.() || [];
  document.documentElement.dataset.husnexaQualities = levels.join(',');
});
