// AstroGuide — carrusel de tarjetas de una leccion
(function () {
  const track = document.getElementById('lessonCards');
  if (!track) return;

  const cards = Array.from(track.querySelectorAll('.flip'));
  const prev = document.getElementById('carPrev');
  const next = document.getElementById('carNext');
  const dotsWrap = document.getElementById('carDots');
  const posEl = document.getElementById('carPos');
  let i = 0;

  cards.forEach(function (_, idx) {
    const d = document.createElement('button');
    d.type = 'button';
    d.className = 'car-dot';
    d.setAttribute('aria-label', 'Tarjeta ' + (idx + 1));
    d.addEventListener('click', function () { go(idx); });
    dotsWrap.appendChild(d);
  });

  function render() {
    cards.forEach(function (c, idx) {
      c.hidden = idx !== i;
      if (idx !== i && window.setCardFace) window.setCardFace(c, false, false);
    });
    Array.from(dotsWrap.children).forEach(function (d, idx) {
      d.classList.toggle('on', idx === i);
      d.setAttribute('aria-current', idx === i ? 'step' : 'false');
    });
    posEl.textContent = i + 1;
    prev.disabled = i === 0;
    next.disabled = i === cards.length - 1;
  }

  function go(n) {
    const focused = document.activeElement;
    const focusCard = track.contains(focused);
    i = Math.max(0, Math.min(cards.length - 1, n));
    render();
    if (focusCard || focused === prev && prev.disabled || focused === next && next.disabled) {
      cards[i].querySelector('.flip-toggle').focus({preventScroll: true});
    }
  }

  prev.addEventListener('click', function () { go(i - 1); });
  next.addEventListener('click', function () { go(i + 1); });
  document.addEventListener('keydown', function (e) {
    if (!e.target.closest('.lesson-carousel') || e.target.matches('input, textarea, select')) return;
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') e.preventDefault();
    if (e.key === 'ArrowLeft') go(i - 1);
    else if (e.key === 'ArrowRight') go(i + 1);
  });

  render();
})();
