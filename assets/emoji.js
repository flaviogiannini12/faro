// FARO is an academic, non-commercial prototype. Apple glyphs are sourced
// from emoji-datasource-apple via its documented CDN, with native fallback.
(() => {
  const base = 'https://cdn.jsdelivr.net/npm/emoji-datasource-apple@16.0.0/img/apple/64/';
  window.faroAppleEmoji = (container, glyph) => {
    container.textContent = glyph;
    const sequence = Array.from(glyph, c => c.codePointAt(0).toString(16)).join('-');
    const withoutVariation = sequence.replace(/-fe0f/g, '');
    const candidates = [...new Set([sequence, withoutVariation])];
    const img = new Image(64, 64);
    img.alt = '';
    img.className = 'apple-emoji';
    img.decoding = 'async';
    img.referrerPolicy = 'no-referrer';
    let index = 0;
    img.onload = () => container.replaceChildren(img);
    img.onerror = () => {
      if (++index < candidates.length) img.src = base + candidates[index] + '.png';
    };
    img.src = base + candidates[0] + '.png';
    return container;
  };
})();
