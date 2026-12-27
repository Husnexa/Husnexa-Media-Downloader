// Runs inside YouTube's own page, the only place the player can be asked which sizes a video has.
document.addEventListener('husnexa-ask-qualities', () => {
  const player = location.pathname.startsWith('/shorts/')
    ? [...document.querySelectorAll('#shorts-player')].find((one) => one.clientWidth > 0)
    : document.querySelector('#movie_player');
  const levels = player?.getAvailableQualityLevels?.() || [];
  document.documentElement.dataset.husnexaQualities = levels.join(',');

  // Caption languages: the ones the video has, then those YouTube can translate them into.
  const text = (name) => name?.simpleText || (name?.runs || []).map((run) => run.text).join('');
  const captions = player?.getPlayerResponse?.()?.captions?.playerCaptionsTracklistRenderer || {};
  const own = (captions.captionTracks || []).map((track) => ({ code: track.languageCode, name: text(track.name) }));
  const translated = own.length ? (captions.translationLanguages || [])
    .filter((language) => !own.some((track) => track.code === language.languageCode))
    .map((language) => ({ code: language.languageCode, name: `${text(language.languageName)} (auto translated)` })) : [];
  document.documentElement.dataset.husnexaCaptions = JSON.stringify([...own, ...translated]);
});
