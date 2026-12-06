/* Optional, synthesized interaction sounds. No network or autoplay. */
(function () {
  'use strict';
  let enabled = false, volume = 0.25, context, last = 0;
  const voices = new Set();
  try {
    const saved = JSON.parse(localStorage.getItem('astro-audio') || 'null');
    if (saved) {
      enabled = saved.enabled === true;
      if (typeof saved.volume === 'number' && Number.isFinite(saved.volume)) volume = Math.max(0, Math.min(1, saved.volume));
    }
  } catch (_) { /* Storage can be unavailable. */ }
  const supported = !!(window.AudioContext || window.webkitAudioContext);
  function sync() {
    const button = document.getElementById('audioToggle');
    button.disabled = !supported;
    button.textContent = enabled ? 'Silenciar sonidos' : 'Activar sonidos';
    button.setAttribute('aria-pressed', String(enabled));
    document.getElementById('audioVolume').value = Math.round(volume * 100);
    document.getElementById('audioLevel').textContent = Math.round(volume * 100) + ' %';
    document.getElementById('audioStatus').textContent = !supported ? 'Tu navegador no admite estos sonidos.' : enabled && volume > 0 ? 'Sonidos activados.' : 'Sonidos desactivados.';
    try { localStorage.setItem('astro-audio', JSON.stringify({enabled: enabled, volume: volume})); } catch (_) {}
  }
  function silence() {
    voices.forEach(function (voice) { try { voice.stop(); } catch (_) {} });
    voices.clear();
  }
  function unlock(event) {
    if (!event.isTrusted || !enabled || !supported) return;
    try {
      if (!context) context = new (window.AudioContext || window.webkitAudioContext)();
      if (context.state === 'suspended') context.resume().catch(function () {});
    } catch (_) { /* Audio must never block an action. */ }
  }
  function play(kind) {
    if (!enabled || !volume || !context || context.state !== 'running' || document.hidden || (window.speechSynthesis && window.speechSynthesis.speaking)) return;
    const now = context.currentTime;
    if (kind !== 'complete' && now - last < 0.055) return;
    last = now;
    try {
      const notes = kind === 'complete' ? [440, 554.37, 659.25] : [kind === 'flip' ? 330 : 520];
      notes.forEach(function (frequency, index) {
        const oscillator = context.createOscillator(), gain = context.createGain();
        const start = now + index * 0.075, duration = kind === 'complete' ? 0.16 : 0.055;
        oscillator.type = 'sine'; oscillator.frequency.value = frequency;
        gain.gain.setValueAtTime(0, start);
        gain.gain.linearRampToValueAtTime(volume * 0.10, start + 0.008);
        gain.gain.exponentialRampToValueAtTime(0.0001, start + duration);
        oscillator.connect(gain); gain.connect(context.destination);
        voices.add(oscillator);
        oscillator.onended = function () { voices.delete(oscillator); oscillator.disconnect(); gain.disconnect(); };
        oscillator.start(start); oscillator.stop(start + duration + 0.01);
      });
    } catch (_) { /* Unsupported or interrupted audio is harmless. */ }
  }
  window.AstroAudio = {play: play};
  document.getElementById('audioToggle').addEventListener('click', function (event) {
    enabled = !enabled;
    if (!enabled) silence();
    unlock(event); sync();
  });
  document.getElementById('audioVolume').addEventListener('input', function (event) {
    volume = Number(event.target.value) / 100;
    silence(); unlock(event); sync();
  });
  document.addEventListener('pointerdown', unlock, {passive: true});
  document.addEventListener('keydown', unlock);
  document.addEventListener('visibilitychange', function () { if (document.hidden) silence(); });
  document.addEventListener('click', function (event) {
    if (!event.isTrusted || event.target.closest('.audio-controls, .tts-btn')) return;
    const target = event.target.closest('button, a.btn');
    if (target && !target.disabled) play(target.classList.contains('flip-toggle') ? 'flip' : 'click');
  });
  sync();
})();
