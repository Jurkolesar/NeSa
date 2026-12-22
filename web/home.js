(() => {
  const $ = selector => document.querySelector(selector);
  const menu = $('#menu');
  const closeMenu = () => menu.setAttribute('aria-expanded', 'false');
  menu.onclick = () => menu.setAttribute('aria-expanded', menu.getAttribute('aria-expanded') !== 'true');
  document.addEventListener('click', e => {
    if (!menu.contains(e.target)) closeMenu();
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && menu.getAttribute('aria-expanded') === 'true') {
      closeMenu();
      menu.focus();
    }
  });
  const sections = Array.from(document.querySelectorAll('nav a'), link => ({
    link, section: $(link.hash)
  }));
  let activeLink;
  function updateHeader() {
    const next = sections.find(({section}) => {
      const {top, bottom} = section.getBoundingClientRect();
      return top <= innerHeight * .4 && bottom > innerHeight * .4;
    })?.link;
    if (next !== activeLink) {
      activeLink?.removeAttribute('aria-current');
      next?.setAttribute('aria-current', 'location');
      activeLink = next;
    }
  }
  window.addEventListener('scroll', updateHeader, {passive: true});
  window.addEventListener('resize', updateHeader);
  updateHeader();

  // Keep old dashboard bookmarks working without taking over the homepage anchors.
  if (/^#(overview|inspections|orders|reports|calls)(\/|$)/.test(location.hash)) {
    location.replace('/office.html' + location.hash);
    return;
  }

  const panoramas = document.querySelectorAll('.panorama');
  const exploreSlide = $('#explore-slide');
  const hero = $('.hero');
  const intro = $('.intro');
  const headline = Array.from(intro.querySelectorAll('h1 span'));
  const progress = $('.counter i');
  const motionEnabled = () => !document.body.classList.contains('paused');
  document.addEventListener('motionchange', event => {
    if (event.detail.paused) {
      document.querySelectorAll('.enter').forEach(element => element.classList.remove('enter'));
    }
  });
  const inView = new IntersectionObserver(entries => {
    for (const {target, intersectionRatio} of entries) {
      if (target === hero) {
        hero.classList.toggle('offscreen', intersectionRatio < .04);
      } else if (intersectionRatio >= .04) {
        target.classList.toggle('enter', motionEnabled());
        inView.unobserve(target);
      }
    }
  }, {threshold: .04});
  inView.observe(hero);
  inView.observe(intro);
  for (const {section} of sections) inView.observe(section);
  const slides = [
    {
      heading: headline.map(line => line.textContent), description: $('.intro p').textContent,
      link: exploreSlide.hash, action: exploreSlide.textContent
    },
    {
      heading: ['Weather', 'risk'], description: 'See how a change in wind speed can move a repair up the queue or put it on hold.',
      link: '#demo', action: 'Compare risk'
    },
    {
      heading: ['Voice', 'dispatch'], description: 'Hear a voice agent negotiate an outage window for two repairs on the same line.',
      link: '#voice', action: 'Hear a call'
    }
  ];
  let slide = 0;
  function changeSlide(delta, automatic = false) {
    intro.setAttribute('aria-live', automatic ? 'off' : 'polite');
    progress.getAnimations().forEach(animation => { animation.currentTime = 0; });
    slide = (slide + delta + slides.length) % slides.length;
    panoramas.forEach((image, i) => {
      image.inert = i !== slide;
      image.setAttribute('aria-hidden', i !== slide);
    });
    const {heading, description, link, action} = slides[slide];
    // Restart the reveal in the same paint as the new headline.
    intro.classList.remove('enter');
    void intro.offsetWidth;
    intro.classList.toggle('enter', motionEnabled());
    headline.forEach((line, index) => { line.textContent = heading[index]; });
    $('.intro p').textContent = description;
    exploreSlide.href = link;
    exploreSlide.querySelector('span').textContent = action;
    $('#number').textContent = String(slide + 1).padStart(2, '0');
  }
  progress.addEventListener('animationend', () => changeSlide(1, true));
  $('#back').onclick = () => changeSlide(-1);
  $('#forward').onclick = () => changeSlide(1);
  hero.onkeydown = event => {
    if (event.key === 'ArrowRight') changeSlide(1);
    if (event.key === 'ArrowLeft') changeSlide(-1);
  };
  const repeat = $('.ticker ul').cloneNode(true);
  repeat.setAttribute('aria-hidden', 'true');
  $('.ticker').append(repeat);

  // A local example, independent of the office API and any active field session.
  const samples = [
    {
      file: 'glass-missing-cap', tower: 'T-001', title: 'Broken insulator',
      reason: 'A gap interrupts the row of glass discs on the right. A damaged string can lose insulation strength.',
      box: [65, 25], focus: [65, 33], severity: 5, age: 38
    },
    {
      file: 'shackle-rust', tower: 'T-004', title: 'Shackle corrosion',
      reason: 'Rust covers both arms of the fitting. Check for metal loss where the shackle carries the load.',
      box: [37, 46], focus: [37, 46], severity: 4, age: 33
    },
    {
      file: 'grip-bird-nest', tower: 'T-003', title: 'Possible bird’s nest',
      reason: 'Twigs sit above the cable grip. At 54% confidence, this image goes to a person for review, outside the West line repair plan.',
      box: [38, 25], focus: [38, 14], severity: 2, age: 24, review: true
    }
  ];
  let selected;
  const gust = $('#gust');
  const forecast = $('#forecast');
  const presets = document.querySelectorAll('.presets button');
  function rank() {
    // Same thresholds as vision/rank.py for these fixtures: one prior repair,
    // age 20–39, dry conditions and no icing.
    const {severity, age, review, title} = selected;
    const speed = gust.valueAsNumber;
    const wind = speed > 50 ? 15 : speed > 30 ? 5 : 0;
    const base = review ? 40 : 15 * severity;
    const risk = base + 5 + 2 + wind;
    $('#risk-defect').textContent = title;
    $('#score').value = `${risk} / 100`;
    $('.meter div').style.width = risk + '%';
    $('#speed').textContent = `${speed} km/h`;
    const storm = speed > 50;
    $('#wind-alert').textContent = storm ? 'Weather hold · Gusts exceed 50 km/h.' :
      'Within the gust threshold. Site clearance still required.';
    if (storm !== (forecast.getAttribute('aria-pressed') === 'true')) {
      forecast.setAttribute('aria-pressed', storm);
      forecast.querySelector('span').textContent = storm ? 'Clear storm' : 'Simulate storm';
      $('#grid').dispatchEvent(new CustomEvent('forecast', {detail: {storm}}));
    }
    presets.forEach(button => button.setAttribute('aria-pressed', Number(button.dataset.gust) === speed));
    const priority = review ? 'Review within 1 day' : `Repair target: ${risk >= 75 ? '1 day' : '3 days'}`;
    $('#breakdown').textContent = `${priority}. ${review ? 'Review minimum' : `Severity ${severity}/5`}: ${base} points. Tower age (${age} years): +5. Previous repair: +2. Wind: +${wind}.`;
  }
  gust.oninput = rank;
  for (const preset of presets) {
    preset.onclick = () => {
      gust.value = preset.dataset.gust;
      rank();
    };
  }
  forecast.onclick = () => {
    gust.value = gust.valueAsNumber > 50 ? 20 : 75;
    rank();
  };

  function inspect(sample) {
    selected = sample;
    $('#evidence').src = `/samples/insplad-${sample.file}.jpg`;
    $('#evidence').alt = sample.reason;
    $('#evidence').style.objectPosition = sample.review ? '50% 0%' : '50% 40%';
    $('.photo .box').style.left = sample.box[0] + '%';
    $('.photo .box').style.top = sample.box[1] + '%';
    $('#tower').textContent = sample.tower + (sample.review ? ' · Human review' : ' · West line');
    $('#defect').textContent = sample.title;
    $('#reason').textContent = sample.reason;
    [...$('#samples').children].forEach((button, i) => {
      button.setAttribute('aria-pressed', samples[i] === sample);
    });
    rank();
  }
  const viewer = $('#viewer');
  const detail = $('#detail');
  function zoom(on) {
    detail.setAttribute('aria-pressed', on);
    detail.setAttribute('aria-label', on ? 'Show full photo' : 'Zoom into finding');
  }
  function openFinding(sample) {
    inspect(sample);
    const [x, y] = sample.focus;
    zoom(false);
    $('#detail img').src = $('#evidence').src;
    $('#detail img').alt = sample.reason;
    detail.style.setProperty('--x', x + '%');
    detail.style.setProperty('--y', y + '%');
    $('#frame').textContent = `${sample.tower} / Drone inspection`;
    $('#finding').textContent = sample.title;
    $('#observation').textContent = sample.reason;
    $('#reading').textContent = sample.review ? 'Human review' : `Risk ${$('#score').value}`;
    if (!viewer.open) viewer.showModal();
  }
  function cycle(direction) {
    const index = samples.indexOf(selected);
    openFinding(samples[(index + direction + samples.length) % samples.length]);
  }
  detail.onclick = () => zoom(detail.getAttribute('aria-pressed') !== 'true');
  $('#previous').onclick = () => cycle(-1);
  $('#following').onclick = () => cycle(1);
  $('#dismiss').onclick = () => viewer.close();
  viewer.onclick = event => {
    if (event.target === viewer) viewer.close();
  };
  viewer.onkeydown = event => {
    if (event.key === 'ArrowRight') cycle(1);
    if (event.key === 'ArrowLeft') cycle(-1);
  };
  $('#explore').onclick = () => {
    viewer.close();
    showStep(steps[1], false);
    gust.focus({preventScroll:true});
  };
  $('.photo').onclick = () => openFinding(selected);
  $('.target').onclick = () => openFinding(samples[0]);
  for (const sample of samples) {
    const pin = document.createElement('button');
    pin.className = 'pin';
    pin.setAttribute('aria-label', `Inspect ${sample.tower}: ${sample.title}`);
    pin.setAttribute('aria-haspopup', 'dialog');
    pin.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M12 5v14"/></svg>
      <span><img src="/samples/insplad-${sample.file}.jpg" alt="">${sample.tower} · ${sample.title}</span>`;
    pin.onclick = () => openFinding(sample);
    $('.pins').append(pin);
    const button = document.createElement('button');
    const thumb = new Image();
    thumb.src = `/samples/insplad-${sample.file}.jpg`;
    thumb.alt = sample.title;
    button.append(thumb);
    button.onclick = () => {
      inspect(sample);
      $('.photo').classList.add('scanning');
    };
    $('#samples').append(button);
  }
  inspect(samples[0]);
  $('.photo').onanimationend = () => $('.photo').classList.remove('scanning');

  const steps = document.querySelectorAll('.steps button');
  function showStep(active, scroll = true) {
    steps.forEach(button => {
      button.setAttribute('aria-expanded', button === active);
      document.getElementById(button.getAttribute('aria-controls')).hidden = button !== active;
    });
    if (scroll && (matchMedia('(max-width:740px)').matches || $('#demo').getBoundingClientRect().top < 80)) {
      $('#demo').scrollIntoView({block: 'start'});
    }
  }
  steps.forEach(button => button.onclick = () => showStep(button));
  $('#to-risk').onclick = () => { showStep(steps[1]); gust.focus({preventScroll:true}); };
  $('#to-plan').onclick = () => { showStep(steps[2]); $('#plan a').focus({preventScroll:true}); };

  const options = document.querySelectorAll('.schedule-bar button');
  function compare(separate) {
    $('.schedule').classList.toggle('separate', separate);
    options[0].setAttribute('aria-pressed', !separate);
    options[1].setAttribute('aria-pressed', separate);
    $('.schedule p').textContent = separate
      ? 'Two windows of 2½ hours each. Repeating setup adds an hour.'
      : 'One 4-hour window. Both jobs share setup and clearance.';
    $('#plan h3').textContent = separate ? 'Two repairs, two outages' : 'Two repairs, one outage';
    $('#crew').textContent = separate ? 'West 01 · 5 hours' : 'West 01 · 4 hours';
    $('#slot').textContent = separate ? 'Comparison only' : $('#approve').hidden ? 'Thursday · 07:00–11:00' : 'Pending approval';
    $('#plan a').textContent = separate ? 'Use bundled plan ↓' : 'Review outage call ↓';
  }
  options.forEach((button, i) => button.onclick = () => compare(i === 1));
  $('#plan a').onclick = () => compare(false);

  const audio = $('#recording');
  const toggle = $('#toggle');
  const wave = $('#wave');
  const transcript = document.querySelectorAll('.transcript button');
  const timestamps = [0, 6.27, 9.63, 15.18];
  transcript.forEach((line, i) => {
    line.title = 'Play from this line';
    line.setAttribute('aria-label', `Play from ${Math.floor(timestamps[i])} seconds: ${line.textContent}`);
    line.onclick = () => {
      audio.currentTime = timestamps[i];
      play();
    };
  });
  $('#rate').onclick = () => {
    audio.playbackRate = audio.playbackRate === 2 ? 1 : audio.playbackRate + .5;
    $('#rate').textContent = audio.playbackRate + '×';
  };
  function syncPlayer() {
    if (!Number.isFinite(audio.duration)) return;
    const seconds = Math.round(audio.currentTime || audio.duration);
    $('#duration').textContent = `0:${String(seconds).padStart(2, '0')}`;
    wave.value = audio.currentTime / audio.duration * 100;
    $('.waveform').style.setProperty('--played', wave.value + '%');
    transcript.forEach((line, i) => {
      const current = audio.currentTime >= timestamps[i] && audio.currentTime < (timestamps[i+1] ?? audio.duration);
      line.classList.toggle('current', current);
    });
  }
  function syncToggle() {
    toggle.setAttribute('aria-label', audio.paused ? 'Play call' : 'Pause call');
    toggle.querySelector('use').setAttribute('href', audio.paused ? '#play' : '#pause');
  }
  async function play() {
    try {
      await audio.play();
      $('#audio-error').hidden = true;
    } catch (error) {
      if (error.name !== 'AbortError') $('#audio-error').hidden = false;
    }
  }
  exploreSlide.onclick = () => {
    if (exploreSlide.hash === '#demo') showStep(steps[1], false);
    if (exploreSlide.hash === '#voice') play();
  };
  toggle.onclick = () => audio.paused ? play() : audio.pause();
  audio.onplay = audio.onpause = syncToggle;
  audio.onloadedmetadata = audio.ontimeupdate = syncPlayer;
  wave.oninput = () => {
    if (Number.isFinite(audio.duration)) audio.currentTime = wave.valueAsNumber * audio.duration / 100;
    else {
      audio.currentTime = wave.valueAsNumber * 18 / 100;
      play();
    }
  };
  syncPlayer();

  function setBooking(approved) {
    $('#booking h3').textContent = approved ? 'Demo booking approved' : 'Thursday · 07:00–11:00';
    $('#booking p').textContent = approved
      ? 'Crew West 01 scheduled for Thursday, 07:00–11:00. One simulated outage covers both repairs.'
      : 'West line · T-001 and T-004 · Crew West 01';
    $('#approve').hidden = approved;
    compare(false);
    $('#reset').hidden = !approved;
    $('#download').hidden = !approved;
    if (approved) {
      const lines = Array.from(document.querySelectorAll('#plan dt'), dt => `${dt.textContent}: ${dt.nextElementSibling.textContent}`);
      const pack = ['Elostirion · Simulated work pack · West line', ...lines, $('#plan > p').textContent];
      $('#download').href = 'data:text/plain;charset=utf-8,' + encodeURIComponent(pack.join('\n'));
    } else {
      $('#download').removeAttribute('href');
    }
    $(approved ? '#download' : '#approve').focus({preventScroll: true});
  }
  $('#approve').onclick = () => setBooking(true);
  $('#reset').onclick = () => {
    audio.pause();
    audio.currentTime = 0;
    gust.value = gust.defaultValue;
    inspect(samples[0]);
    showStep(steps[0], false);
    setBooking(false);
  };
})();
