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
          if (value.length > 150 || !/^[\p{L}\p{N}_@.+-]+$/u.test(value)) {
            return 'Use up to 150 letters, numbers, and @ . + - _ characters.';
          }
          return '';
        }
      },
      {
        id: 'id_email',
        validate: value => {
          if (!value.trim()) return '';
          return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value.trim())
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
      const describedBy = input.getAttribute('aria-describedby');
      input.setAttribute('aria-describedby', [describedBy, feedback.id].filter(Boolean).join(' '));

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


  document.querySelectorAll('input[type="password"]').forEach(input => {
    if (input.dataset.passwordToggle === 'ready') return;
    input.dataset.passwordToggle = 'ready';

    const wrapper = document.createElement('div');
    wrapper.className = 'password-field';
    input.parentNode.insertBefore(wrapper, input);
    wrapper.appendChild(input);

    const toggle = document.createElement('button');
    toggle.className = 'password-toggle';
    toggle.type = 'button';
    toggle.textContent = 'Show';
    toggle.setAttribute('aria-label', 'Show password');
    toggle.setAttribute('aria-pressed', 'false');
    wrapper.appendChild(toggle);

    toggle.addEventListener('click', () => {
      const reveal = input.type === 'password';
      input.type = reveal ? 'text' : 'password';
      toggle.textContent = reveal ? 'Hide' : 'Show';
      toggle.setAttribute('aria-label', reveal ? 'Hide password' : 'Show password');
      toggle.setAttribute('aria-pressed', String(reveal));
    });
  });

  const confirmDialog = document.createElement('dialog');
  confirmDialog.className = 'confirm-dialog';
  confirmDialog.setAttribute('aria-labelledby', 'confirm-dialog-title');
  confirmDialog.innerHTML = '<h2 id="confirm-dialog-title">Are you sure?</h2><p></p><div class="confirm-actions"><button class="confirm-cancel" type="button">Cancel</button><button class="confirm-accept" type="button">Continue</button></div>';
  document.body.appendChild(confirmDialog);
  const confirmCopy = confirmDialog.querySelector('p');
  const confirmCancel = confirmDialog.querySelector('.confirm-cancel');
  const confirmAccept = confirmDialog.querySelector('.confirm-accept');
  let pendingForm = null;
  document.querySelectorAll('form[data-confirm]').forEach(form => {
    form.addEventListener('submit', event => {
      if (form.dataset.confirmed === 'true') {
        delete form.dataset.confirmed;
        return;
      }
      event.preventDefault();
      if (typeof confirmDialog.showModal !== 'function') {
        if (window.confirm(form.dataset.confirm)) form.requestSubmit();
        return;
      }
      pendingForm = form;
      confirmCopy.textContent = form.dataset.confirm;
      confirmAccept.textContent = form.dataset.confirmAction || 'Continue';
      confirmAccept.classList.toggle('danger-action', form.dataset.confirmTone === 'danger');
      confirmDialog.showModal();
      confirmCancel.focus();
    });
  });
  confirmDialog.addEventListener('cancel', () => { pendingForm = null; });
  const closeConfirmation = () => {
    confirmDialog.close();
    pendingForm = null;
  };
  confirmCancel.addEventListener('click', closeConfirmation);
  confirmAccept.addEventListener('click', () => {
    const form = pendingForm;
    closeConfirmation();
    if (form) {
      form.dataset.confirmed = 'true';
      form.requestSubmit();
    }
  });

  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const finePointer = window.matchMedia('(hover: hover) and (pointer: fine)').matches;
  if (!reduceMotion && finePointer) {
    const trail = [];
    const trailSize = 7;
    let pointerX = -100;
    let pointerY = -100;
    let animationFrame = 0;
    const positions = Array.from({ length: trailSize }, () => ({ x: -100, y: -100 }));

    for (let index = 0; index < trailSize; index += 1) {
      const dot = document.createElement('span');
      dot.className = 'cursor-trail-dot';
      dot.setAttribute('aria-hidden', 'true');
      document.body.appendChild(dot);
      trail.push(dot);
    }

    const animateTrail = () => {
      let moving = false;
      positions.forEach((position, index) => {
        const target = index === 0 ? { x: pointerX, y: pointerY } : positions[index - 1];
        const easing = index === 0 ? 0.38 : 0.32;
        position.x += (target.x - position.x) * easing;
        position.y += (target.y - position.y) * easing;
        const progress = index / trailSize;
        trail[index].style.transform = 'translate3d('
          + (position.x - 3) + 'px, ' + (position.y - 3) + 'px, 0) scale('
          + (1 - progress * 0.62) + ')';
        if (Math.abs(target.x - position.x) > 0.4 || Math.abs(target.y - position.y) > 0.4) {
          moving = true;
        }
      });
      if (moving) animationFrame = window.requestAnimationFrame(animateTrail);
      else animationFrame = 0;
    };

    document.addEventListener('pointermove', event => {
      pointerX = event.clientX;
      pointerY = event.clientY;
      trail.forEach(dot => dot.classList.remove('is-hidden'));
      if (!animationFrame) animationFrame = window.requestAnimationFrame(animateTrail);
    }, { passive: true });
    document.addEventListener('pointerleave', () => {
      trail.forEach(dot => dot.classList.add('is-hidden'));
    });
  }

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


  document.querySelectorAll('[data-countdown]').forEach(countdown => {
    const target = new Date(countdown.dataset.countdown).getTime();
    if (!Number.isFinite(target)) return;
    const fields = {
      days: countdown.querySelector('[data-days]'),
      hours: countdown.querySelector('[data-hours]'),
      minutes: countdown.querySelector('[data-minutes]'),
      seconds: countdown.querySelector('[data-seconds]')
    };
    let interval;
    const pad = value => String(value).padStart(2, '0');
    const update = () => {
      const remaining = target - Date.now();
      if (remaining <= 0) {
        Object.values(fields).forEach(field => { if (field) field.textContent = '00'; });
        window.clearInterval(interval);
        const key = 'dear-future-countdown-' + window.location.pathname;
        let shouldRefresh = false;
        try {
          const lastRefresh = Number(window.sessionStorage.getItem(key) || 0);
          shouldRefresh = Date.now() - lastRefresh > 5000;
          if (shouldRefresh) window.sessionStorage.setItem(key, String(Date.now()));
        } catch (error) {
          shouldRefresh = false;
        }
        if (shouldRefresh) {
          window.location.reload();
        } else {
          const notice = document.createElement('span');
          notice.className = 'countdown-note';
          notice.textContent = 'Opening time reached. Refresh to check whether this capsule is ready.';
          countdown.appendChild(notice);
        }
        return;
      }
      const total = Math.floor(remaining / 1000);
      if (fields.days) fields.days.textContent = pad(Math.floor(total / 86400));
      if (fields.hours) fields.hours.textContent = pad(Math.floor((total % 86400) / 3600));
      if (fields.minutes) fields.minutes.textContent = pad(Math.floor((total % 3600) / 60));
      if (fields.seconds) fields.seconds.textContent = pad(total % 60);
    };
    update();
    interval = window.setInterval(update, 1000);
  });

  document.querySelectorAll('[data-local-schedule-time]').forEach(node => {
    const input = document.getElementById('id_opens_at');
    const zoneInput = document.getElementById('id_timezone_name');
    const form = input?.closest('form');
    if (!input || !zoneInput || !form) return;
    const localZone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Kolkata';
    zoneInput.value = localZone;
    const updateLocalSchedule = () => {
      if (!input.value) { node.textContent = 'Your local opening time will appear here.'; return; }
      const [datePart, timePart] = input.value.split('T');
      const [year, month, day] = datePart.split('-').map(Number);
      const [hour, minute] = timePart.split(':').map(Number);
      const openingTime = new Date(year, month - 1, day, hour, minute);
      node.textContent = Number.isFinite(openingTime.getTime())
        ? 'Your local opening time: ' + new Intl.DateTimeFormat(undefined, { year: 'numeric', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZoneName: 'short' }).format(openingTime)
        : 'Your local opening time will appear here.';
    };
    form.addEventListener('submit', () => { zoneInput.value = localZone; });
    input.addEventListener('input', updateLocalSchedule);
    updateLocalSchedule();
  });

  document.querySelectorAll('[data-local-opening-time]').forEach(node => {
    const openingTime = new Date(node.dataset.openingTime);
    if (!Number.isFinite(openingTime.getTime())) {
      node.hidden = true;
      return;
    }
    const localTime = new Intl.DateTimeFormat(undefined, {
      weekday: 'short',
      year: 'numeric',
      month: 'short',
      day: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
      timeZoneName: 'short'
    }).format(openingTime);
    node.textContent = 'Your local time: ' + localTime;
  });

  const capsuleReveal = document.querySelector('[data-capsule-reveal]');
  if (capsuleReveal) {
    const trigger = capsuleReveal.querySelector('.reveal-trigger');
    const envelope = capsuleReveal.querySelector('.reveal-envelope-art');
    const prompt = capsuleReveal.querySelector('.reveal-prompt');
    const content = document.querySelector('[data-reveal-content]');
    if (trigger && envelope && prompt && content) {
      trigger.addEventListener('click', () => {
        if (trigger.disabled) return;
        envelope.classList.add('is-open');
        trigger.setAttribute('aria-expanded', 'true');
        trigger.disabled = true;
        prompt.textContent = 'Your letter is open';
        content.hidden = false;
        content.classList.add('is-visible');
        content.setAttribute('tabindex', '-1');
        content.focus({ preventScroll: true });
        content.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'start' });
      });
    }
  }

  const memoryForm = document.querySelector('[data-memory-form]');
  if (memoryForm) {
    const kind = memoryForm.querySelector('#id_kind');
    const help = memoryForm.querySelector('[data-memory-help]');
    const fields = {
      body: memoryForm.querySelector('#id_body'),
      url: memoryForm.querySelector('#id_url'),
      file: memoryForm.querySelector('#id_file')
    };
    const helpText = {
      letter: 'Write the letter you want your future self to read.',
      note: 'Add a short note or thought.',
      link: 'Save a link you want to revisit.',
      photo: 'JPG, PNG or WEBP. Maximum 5 MB.',
      audio: 'MP3, M4A, WAV or OGG. Maximum 5 MB. Add a transcript in the text field.',
      video: 'MP4, MOV or WEBM. Maximum 25 MB. Add captions or a transcript in the text field.'
    };
    const updateMemoryFields = () => {
      const value = kind.value;
      Object.entries(fields).forEach(([name, input]) => {
        if (!input) return;
        const row = input.closest('p');
        if (!row) return;
        const visible = name === 'body' ? ['letter', 'note', 'audio', 'video'].includes(value)
          : name === 'url' ? value === 'link'
          : ['photo', 'audio', 'video'].includes(value);
        const hasError = Boolean(row.querySelector('.errorlist'));
        row.hidden = !visible && !hasError;
        input.disabled = !visible;
        if (!visible) input.value = '';
        if (name === 'body') {
          const label = row.querySelector('label');
          if (label) label.textContent = ['audio', 'video'].includes(value) ? 'Transcript or captions' : 'Body';
        }
      });
      if (help) help.textContent = helpText[value] || '';
    };
    kind.addEventListener('change', updateMemoryFields);
    updateMemoryFields();

    memoryForm.addEventListener('submit', event => {
      const file = fields.file?.files?.[0];
      const limits = { photo: 5 * 1024 * 1024, audio: 5 * 1024 * 1024, video: 25 * 1024 * 1024 };
      if (file && file.size > limits[kind.value]) {
        event.preventDefault();
        fields.file.setCustomValidity('This file exceeds the ' + (limits[kind.value] / (1024 * 1024)) + ' MB limit.');
        fields.file.reportValidity();
        fields.file.addEventListener('change', () => fields.file.setCustomValidity(''), { once: true });
        return;
      }
      if (memoryForm.dataset.submitting === 'true') { event.preventDefault(); return; }
      memoryForm.dataset.submitting = 'true';
      const submit = memoryForm.querySelector('button[type="submit"]');
      if (submit) { submit.disabled = true; submit.textContent = 'Saving…'; }
    });
  }

  document.querySelectorAll('form[data-submit-state]').forEach(form => {
    form.addEventListener('submit', event => {
      if (form.dataset.submitting === 'true') { event.preventDefault(); return; }
      if (!form.reportValidity()) { event.preventDefault(); return; }
      form.dataset.submitting = 'true';
      const submit = form.querySelector('button[type="submit"]');
      if (submit) { submit.disabled = true; submit.textContent = form.dataset.savingLabel || 'Saving…'; }
    });
  });

  document.querySelectorAll('.mobile-nav').forEach(menu => {
    const summary = menu.querySelector('summary');
    document.addEventListener('keydown', event => {
      if (event.key === 'Escape' && menu.open) { menu.open = false; summary?.focus(); }
    });
    document.addEventListener('pointerdown', event => {
      if (menu.open && !menu.contains(event.target)) menu.open = false;
    });
  });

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

  if (!reduceMotion && !window.matchMedia('(max-width: 700px)').matches) {
    const loadScript = src => new Promise(resolve => {
      const script = document.createElement('script');
      script.src = src;
      script.onload = resolve;
      script.onerror = resolve;
      document.head.appendChild(script);
    });

    loadScript('https://cdn.jsdelivr.net/npm/three@0.134.0/build/three.min.js')
      .then(() => loadScript('https://cdn.jsdelivr.net/npm/vanta@0.5.24/dist/vanta.fog.min.js'))
      .then(() => {
        if (!window.VANTA || !window.VANTA.FOG || !window.THREE) return;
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
      });
  }
});
