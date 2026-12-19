document.addEventListener('DOMContentLoaded', () => {
  // Signup fields get immediate format feedback. Account-existence checks stay
  // server-side to avoid exposing registered usernames or email addresses.
  const signup = document.querySelector('[data-signup-form]');
  if (signup) {
    const checks = [
      {
        id: 'id_username',
        validate: value => {
          if (!value.trim()) return '';
          if (value.length > 150 || !/^[\\p{L}\\p{N}_@.+-]+$/u.test(value)) {
            return 'Use up to 150 letters, numbers, and @ . + - _ characters.';
          }
          return '';
        }
      },
      {
        id: 'id_email',
        validate: value => {
          if (!value.trim()) return '';
          return /^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$/.test(value.trim())
            ? ''
            : 'Enter a valid email address.';
        }
      }
    ];

    checks.forEach(check => {
      const input = document.getElementById(check.id);
      if (!input) return;
      const feedback = document.createElement('small');
      feedback.className = 'signup-feedback';
      feedback.setAttribute('aria-live', 'polite');
      feedback.id = check.id + '-feedback';
      input.insertAdjacentElement('afterend', feedback);
      input.setAttribute('aria-describedby', feedback.id);

      const validate = () => {
        const message = check.validate(input.value);
        feedback.textContent = message;
        feedback.hidden = !message;
        input.setAttribute('aria-invalid', message ? 'true' : 'false');
        return !message;
      };
      input.addEventListener('input', validate);
      input.addEventListener('blur', validate);
    });

    signup.addEventListener('submit', event => {
      const valid = checks.every(check => {
        const input = document.getElementById(check.id);
        return !input || !check.validate(input.value);
      });
      if (!valid) {
        event.preventDefault();
        signup.querySelector('[aria-invalid="true"]')?.focus();
      }
    });
  }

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
  if (!landing) return;

  const envelope = landing.querySelector('.envelope-hero');
  if (envelope) {
    const toggleEnvelope = () => {
      const isOpen = envelope.classList.toggle('is-open');
      envelope.setAttribute('aria-expanded', String(isOpen));
      envelope.setAttribute('aria-label', isOpen ? 'Close the letter' : 'Open the letter');
    };
    envelope.addEventListener('click', toggleEnvelope);
    envelope.addEventListener('keydown', event => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        toggleEnvelope();
      }
    });
  }

  if (reduceMotion) return;

  landing.querySelectorAll('.manifesto-top, .ritual-card, .future-art, .future-copy > *, .closing-section > *:not(.closing-envelope)').forEach(node => {
    node.setAttribute('data-reveal', '');
  });
  document.documentElement.classList.add('motion-ready');

  if ('IntersectionObserver' in window) {
    const observer = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-visible');
          observer.unobserve(entry.target);
        }
      });
    }, { threshold: 0.14, rootMargin: '0px 0px -35px 0px' });
    landing.querySelectorAll('[data-reveal]').forEach(node => observer.observe(node));
  } else {
    landing.querySelectorAll('[data-reveal]').forEach(node => node.classList.add('is-visible'));
  }

  if (window.gsap && window.ScrollTrigger) {
    try {
      window.gsap.registerPlugin(window.ScrollTrigger);
      window.gsap.from('.scroll-cue', { opacity: 0, y: 12, delay: 1, duration: .7 });
    } catch (error) {
      console.warn('Optional GSAP enhancement unavailable:', error);
    }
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
      console.warn('Optional Vanta background unavailable:', error);
    }
  }
});
