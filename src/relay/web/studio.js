/* Pointer-light adaptation of React Bits SpotlightCard, David Haz (2026).
 * https://reactbits.dev/components/spotlight-card
 * MIT + Commons Clause; full notice: licenses/react-bits-LICENSE.txt.
 * Simplified for this buildless workspace; no ambient animation or React runtime. */
'use strict';
if (!matchMedia('(prefers-reduced-motion: reduce)').matches && matchMedia('(pointer: fine)').matches) {
  document.querySelectorAll('.spotlight').forEach(card => {
    card.addEventListener('pointermove', event => {
      const rect = card.getBoundingClientRect();
      card.style.setProperty('--light-x', `${event.clientX - rect.left}px`);
      card.style.setProperty('--light-y', `${event.clientY - rect.top}px`);
    }, { passive: true });
  });
}
