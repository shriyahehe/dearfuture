document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('form[data-confirm]').forEach(form => {
    form.addEventListener('submit', event => {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });

  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const finePointer = window.matchMedia('(hover: hover) and (pointer: fine)').matches;
  const cards = document.querySelectorAll('.card');

  if (!reduceMotion && finePointer) {
    cards.forEach(card => {
      card.addEventListener('pointermove', event => {
        const rect = card.getBoundingClientRect();
        const x = (event.clientX - rect.left) / rect.width - 0.5;
        const y = (event.clientY - rect.top) / rect.height - 0.5;
        card.style.transform = 'perspective(850px) rotateX(' + (-y * 4) + 'deg) rotateY(' + (x * 5) + 'deg) translateY(-4px)';
      });
      card.addEventListener('pointerleave', () => { card.style.transform = ''; });
    });
  }

  const landing = document.querySelector('[data-landing]');
  if (!landing || reduceMotion || !window.gsap) return;

  const { gsap } = window;
  if (window.ScrollTrigger) gsap.registerPlugin(ScrollTrigger);

  const intro = gsap.timeline({ defaults: { ease: 'power3.out' } });
  intro.from('.hero-eyebrow', { y: 18, opacity: 0, duration: 0.65 })
    .from('.hero-title', { y: 44, opacity: 0, duration: 0.9 }, '-=0.35')
    .from('.hero-lead', { y: 24, opacity: 0, duration: 0.7 }, '-=0.48')
    .from('.hero-actions > *', { y: 16, opacity: 0, stagger: 0.12, duration: 0.55 }, '-=0.35')
    .from('.hero-art .envelope-hero', { y: 65, rotate: -14, scale: 0.82, opacity: 0, duration: 1.15 }, '-=0.9')
    .from('.float-note, .hero-art .star', { scale: 0.5, opacity: 0, stagger: 0.12, duration: 0.5 }, '-=0.65');

  if (window.ScrollTrigger) {
    gsap.utils.toArray('.ritual-card').forEach((card, index) => {
      gsap.from(card, {
        y: 70, opacity: 0, rotate: index === 1 ? 0 : (index === 0 ? -2 : 2), duration: 0.85, ease: 'power3.out',
        scrollTrigger: { trigger: card, start: 'top 82%', once: true }
      });
    });
    gsap.from('.manifesto-top > *', {
      y: 34, opacity: 0, stagger: 0.15, duration: 0.8,
      scrollTrigger: { trigger: '.manifesto-top', start: 'top 82%', once: true }
    });
    gsap.from('.polaroid-one', {
      x: -85, y: 55, rotate: -25, opacity: 0, duration: 1.1, ease: 'back.out(1.4)',
      scrollTrigger: { trigger: '.future-section', start: 'top 70%', once: true }
    });
    gsap.from('.polaroid-two', {
      x: 90, y: 70, rotate: 28, opacity: 0, duration: 1.1, delay: 0.12, ease: 'back.out(1.4)',
      scrollTrigger: { trigger: '.future-section', start: 'top 70%', once: true }
    });
    gsap.from('.future-copy > *', {
      x: 45, opacity: 0, stagger: 0.14, duration: 0.8,
      scrollTrigger: { trigger: '.future-copy', start: 'top 78%', once: true }
    });
    gsap.from('.closing-section > *:not(.closing-envelope)', {
      y: 32, opacity: 0, stagger: 0.12, duration: 0.8,
      scrollTrigger: { trigger: '.closing-section', start: 'top 78%', once: true }
    });
  }

  if (window.VANTA && window.VANTA.FOG && window.THREE && !window.matchMedia('(max-width: 700px)').matches) {
    try {
      const effect = window.VANTA.FOG({
        el: '#vanta-scene', THREE: window.THREE,
        mouseControls: true, touchControls: false, gyroControls: false,
        minHeight: 200, minWidth: 200, highlightColor: 0xff9b9b,
        midtoneColor: 0x7868e6, lowlightColor: 0x17132f,
        baseColor: 0x17132f, blurFactor: 0.55, speed: 0.65, zoom: 0.75
      });
      window.addEventListener('pagehide', () => effect.destroy(), { once: true });
    } catch (error) {
      document.querySelector('#vanta-scene')?.remove();
    }
  }
});
