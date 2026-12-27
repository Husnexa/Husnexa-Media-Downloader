// Adds a hover download button to YouTube's video player. The button can be dragged anywhere on it.
(() => {
  const VIDEO_ID = /^[\w-]{11}$/;
  // YouTube's names for the sizes of a video, as page.js reports them.
  const HEIGHTS = {
    highres: 4320, hd2160: 2160, hd1440: 1440, hd1080: 1080, hd720: 720,
    large: 480, medium: 360, small: 240, tiny: 144
  };
  const USUAL = ['hd1080', 'hd720', 'large', 'medium'];  // offered when the player doesn't say
  const NAMES = { 4320: '8K', 2160: '4K', 1440: '2K' };
  const STYLES = `
    :host { position: fixed; z-index: 2019; opacity: 0; pointer-events: none;
      transition: opacity 0.15s; font: 500 13px Roboto, Arial, sans-serif; }
    :host(.visible), :host(.open) { opacity: 1; pointer-events: auto; }
    button { font: inherit; color: #fff; border: 0; cursor: pointer; }
    .main { display: flex; align-items: center; gap: 6px; padding: 7px 12px; border-radius: 18px;
      white-space: nowrap; background: rgba(15, 23, 42, 0.92); box-shadow: 0 2px 8px rgba(0, 0, 0, 0.4);
      cursor: grab; touch-action: none; user-select: none; }
    .main:hover, .main:focus-visible { background: rgba(8, 145, 178, 0.95); }
    :host(.dragging) .main { cursor: grabbing; }
    .menu { display: none; position: absolute; top: 100%; margin-top: 4px; right: 0; min-width: 140px;
      padding: 4px; border-radius: 10px; background: rgba(15, 23, 42, 0.97);
      box-shadow: 0 4px 16px rgba(0, 0, 0, 0.5); }
    :host(.open) .menu { display: block; }
    :host(.open.upward) .menu { top: auto; bottom: 100%; margin: 0 0 4px; }
    :host(.open.leftward) .menu { right: auto; left: 0; }
    .menu { overflow-y: auto; overscroll-behavior: contain; }
    .menu button { display: block; width: 100%; white-space: nowrap; padding: 8px 10px; border-radius: 7px; text-align: left;
      background: transparent; }
    .menu button:hover, .menu button:focus-visible { background: rgba(8, 145, 178, 0.75); }
  `;

  let host = null;
  let mainButton = null;
  let resetTimer = null;
  let dragged = false;

  function currentVideoId() {
    const url = new URL(location.href);
    const shorts = url.pathname.match(/^\/shorts\/([\w-]{11})/);
    const id = shorts ? shorts[1] : url.searchParams.get('v');
    return VIDEO_ID.test(id || '') ? id : null;
  }

  function currentTitle() {
    return document.title.replace(/^\(\d+\)\s*/, '').replace(/\s*-\s*YouTube$/, '');
  }

  function showStatus(text, seconds) {
    clearTimeout(resetTimer);
    mainButton.textContent = text;
    mainButton.title = text;
    place();
    if (seconds) {
      resetTimer = setTimeout(() => {
        mainButton.textContent = '⬇ Download';
        mainButton.title = 'Download with Husnexa Media Downloader';
        place();
      }, seconds * 1000);
    }
  }

  function request(option) {
    host.classList.remove('open');
    const videoId = currentVideoId();
    if (!videoId) return;
    showStatus('Sending...');
    const message = {
      type: 'download', videoId, title: currentTitle(), mediaType: option.mediaType, quality: option.quality
    };
    chrome.runtime.sendMessage(message, (reply) => {
      if (chrome.runtime.lastError) {
        showStatus('Reload this page and try again', 6);
      } else if (reply && reply.error) {
        showStatus(reply.error, 8);
      } else {
        showStatus('Added to app ✓', 3);
      }
    });
  }

  // The list is made each time the menu opens, from the sizes this video really has.
  function menuOptions() {
    document.dispatchEvent(new CustomEvent('husnexa-ask-qualities'));  // page.js answers at once
    let levels = (document.documentElement.dataset.husnexaQualities || '').split(',').filter((name) => HEIGHTS[name]);
    if (!levels.length) levels = USUAL;
    const sizes = [...new Set(levels.map((name) => HEIGHTS[name]))].sort((a, b) => b - a);
    return [
      { label: 'Best quality', mediaType: 'video', quality: 'best' },
      ...sizes.map((size) => ({
        label: NAMES[size] ? `${size}p (${NAMES[size]})` : `${size}p`, mediaType: 'video', quality: String(size)
      })),
      { label: 'MP3 audio', mediaType: 'audio', quality: 'MP3' },
      { label: 'Transcript ▸', languages: true }
    ];
  }

  // The second page of the menu: which language the transcript should be in.
  function languageOptions() {
    let list = [];
    try {
      list = JSON.parse(document.documentElement.dataset.husnexaCaptions || '[]');
    } catch (error) { /* offer the spoken language only */ }
    let last = null;
    try {
      last = localStorage.getItem('husnexaTranscript');
    } catch (error) { /* storage can be turned off */ }
    list.sort((a, b) => (b.code === last) - (a.code === last));
    return [
      { label: 'Spoken language', mediaType: 'transcript', quality: 'TXT' },
      ...list.map((language) => ({
        label: language.name, mediaType: 'transcript', quality: `TXT:${language.code}`
      }))
    ];
  }

  function fillMenu(menu, options = menuOptions()) {
    menu.replaceChildren(...options.map((option) => {
      const item = document.createElement('button');
      item.type = 'button';
      item.textContent = option.label;
      item.setAttribute('role', 'menuitem');
      item.addEventListener('click', () => {
        if (!option.languages) {
          if (option.mediaType === 'transcript') {
            try {
              localStorage.setItem('husnexaTranscript', option.quality.split(':')[1] || '');
            } catch (error) { /* storage can be turned off */ }
          }
          request(option);
          return;
        }
        fillMenu(menu, languageOptions());
        menu.scrollTop = 0;
      });
      return item;
    }));
  }

  function buildButton() {
    const element = document.createElement('div');
    element.id = 'fsmd-download';
    const shadow = element.attachShadow({ mode: 'open' });
    const style = document.createElement('style');
    style.textContent = STYLES;
    const main = document.createElement('button');
    main.className = 'main';
    main.type = 'button';
    main.textContent = '⬇ Download';
    main.title = 'Download with Husnexa Media Downloader. Drag to move.';
    main.setAttribute('aria-haspopup', 'menu');
    const menu = document.createElement('div');
    menu.className = 'menu';
    menu.setAttribute('role', 'menu');
    main.addEventListener('click', () => {
      if (dragged) {
        dragged = false;
        return;
      }
      if (!element.classList.contains('open')) fillMenu(menu);
      const box = element.getBoundingClientRect();
      const below = window.innerHeight - box.bottom - 16;
      const above = box.top - 16;
      const upward = below < menu.childElementCount * 34 + 8 && above > below;
      menu.style.maxHeight = `${upward ? above : below}px`;
      element.classList.toggle('upward', upward);
      element.classList.toggle('leftward', box.right < 160);
      element.classList.toggle('open');
    });
    main.addEventListener('pointerdown', (event) => startDrag(event, element));
    // Keep clicks and key presses from pausing the video behind the button.
    ['click', 'dblclick', 'mousedown', 'mouseup', 'keydown', 'keyup', 'wheel'].forEach((name) => {
      element.addEventListener(name, (event) => event.stopPropagation());
    });
    shadow.append(style, main, menu);
    mainButton = main;
    return element;
  }

  function activePlayer() {
    if (!location.pathname.startsWith('/shorts/')) return document.querySelector('#movie_player');
    return [...document.querySelectorAll('#shorts-player')].find((player) => player.clientWidth > 0);
  }

  function pageKind() {
    return location.pathname.startsWith('/shorts/') ? 'shorts' : 'watch';
  }

  // The chosen spot, as a share of the free room inside the player, so it holds at any player size.
  function savedSpot() {
    try {
      const spot = JSON.parse(localStorage.getItem(`husnexaButton-${pageKind()}`));
      if (spot && Number.isFinite(spot.x) && Number.isFinite(spot.y)) return spot;
    } catch (error) { /* fall back to the corner */ }
    return null;
  }

  const clamp = (value, low, high) => Math.min(Math.max(value, low), Math.max(low, high));

  function place() {
    const player = activePlayer();
    if (!player || !host || !host.isConnected) return;
    const box = player.getBoundingClientRect();
    const width = host.offsetWidth;
    const height = host.offsetHeight;
    const spot = savedSpot();
    // Shorts have their own buttons along the top edge, so start below them.
    const left = spot ? box.left + spot.x * (box.width - width) : box.right - width - 12;
    const top = spot ? box.top + spot.y * (box.height - height) : box.top + (pageKind() === 'shorts' ? 72 : 12);
    host.style.left = `${clamp(left, box.left, box.right - width)}px`;
    host.style.top = `${clamp(top, box.top, box.bottom - height)}px`;
  }

  function startDrag(event, element) {
    const player = activePlayer();
    if (event.button !== 0 || !player) return;
    dragged = false;
    const start = element.getBoundingClientRect();
    const move = (now) => {
      const dx = now.clientX - event.clientX;
      const dy = now.clientY - event.clientY;
      if (!dragged && Math.hypot(dx, dy) < 5) return;  // a click with a shaky hand is still a click
      dragged = true;
      element.classList.add('dragging');
      element.classList.remove('open');
      const box = player.getBoundingClientRect();
      const x = clamp((start.left + dx - box.left) / (box.width - start.width || 1), 0, 1);
      const y = clamp((start.top + dy - box.top) / (box.height - start.height || 1), 0, 1);
      try {
        localStorage.setItem(`husnexaButton-${pageKind()}`, JSON.stringify({ x, y }));
      } catch (error) { /* storage can be turned off */ }
      place();
    };
    const stop = () => {
      element.classList.remove('dragging');
      window.removeEventListener('pointermove', move, true);
      window.removeEventListener('pointerup', stop, true);
      window.removeEventListener('pointercancel', stop, true);
    };
    // Listen on the window so the drag survives the button moving under the mouse, and stop the
    // browser from starting a text selection instead.
    event.preventDefault();
    window.addEventListener('pointermove', move, true);
    window.addEventListener('pointerup', stop, true);
    window.addEventListener('pointercancel', stop, true);
  }

  // The button sits above the page rather than inside the player: YouTube draws its own layers
  // over the player (on Shorts especially), which hid the button and closed its menu.
  function attach() {
    const player = activePlayer();
    if (!player || !currentVideoId()) {
      if (host) host.remove();
      return;
    }
    if (!host) host = buildButton();
    const layer = document.fullscreenElement || document.body;
    if (!layer) return;
    if (host.parentElement !== layer) layer.appendChild(host);
    place();
  }

  // Shown while the mouse is over the video or the button. An open menu stays until it is used.
  function track(event) {
    if (!host || !host.isConnected) return;
    const player = activePlayer();
    if (!player) return;
    place();
    const box = player.getBoundingClientRect();
    const overVideo = event.clientX >= box.left && event.clientX <= box.right
      && event.clientY >= box.top && event.clientY <= box.bottom;
    host.classList.toggle('visible', overVideo || event.composedPath().includes(host));
  }

  document.addEventListener('mousemove', track, true);
  document.addEventListener('pointerdown', (event) => {
    if (host && !event.composedPath().includes(host)) host.classList.remove('open');
  }, true);
  document.addEventListener('keydown', (event) => {
    if (host && event.key === 'Escape') host.classList.remove('open');
  }, true);
  document.addEventListener('mouseleave', () => host && host.classList.remove('visible'));
  document.addEventListener('scroll', place, true);
  window.addEventListener('resize', place);
  document.addEventListener('fullscreenchange', attach);

  // YouTube swaps pages without reloading, and the player can arrive after the page does.
  const refresh = () => {
    if (host) host.classList.remove('open');
    attach();
  };
  document.addEventListener('yt-navigate-finish', refresh);
  document.addEventListener('yt-page-data-updated', attach);
  new MutationObserver(() => {
    if (!host || !host.isConnected) attach();
  }).observe(document.documentElement, { childList: true, subtree: true });
  attach();
})();
