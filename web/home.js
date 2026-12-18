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
  function updateHeader() {
    $('header').classList.toggle('solid', scrollY > 30);
  }
  window.addEventListener('scroll', updateHeader, {passive: true});
  updateHeader();
  const activeSection = new IntersectionObserver(entries => {
    for (const entry of entries) {
      const link = $(`nav a[href="#${entry.target.id}"]`);
      if (!link) continue;
      if (entry.isIntersecting) link.setAttribute('aria-current', 'location');
      else link.removeAttribute('aria-current');
    }
  }, {threshold:.45});
  document.querySelectorAll('main section').forEach(section => activeSection.observe(section));

  // Keep old dashboard bookmarks working without taking over the homepage anchors.
  if (/^#(overview|inspections|orders|reports|calls)(\/|$)/.test(location.hash)) {
    location.replace('/office.html' + location.hash);
    return;
  }

  // A local example, independent of the office API and any active field session.
  const samples = [
    {
      file: 'glass-missing-cap', tower: 'T-001', title: 'Broken insulator',
      reason: 'A gap interrupts the row of glass discs on the right. A damaged string can lose insulation strength.',
      box: [65, 25], severity: 5, age: 38
    },
    {
      file: 'shackle-rust', tower: 'T-004', title: 'Shackle corrosion',
      reason: 'Rust covers both arms of the fitting. Check for metal loss where the shackle carries the load.',
      box: [37, 46], severity: 4, age: 33
    },
    {
      file: 'grip-bird-nest', tower: 'T-003', title: 'Possible bird’s nest',
      reason: 'Twigs sit above the cable grip. At 54% confidence, this image goes to a person for review, outside the West line repair plan.',
      box: [38, 25], severity: 2, age: 24, review: true
    }
  ];
  let selected;
  const gust = $('#gust');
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
    $('#wind-alert').textContent = speed > 50 ? 'Weather hold · Gusts exceed 50 km/h.' :
      'Below the gust alert threshold. Site clearance still required.';
    const priority = review ? 'Review within 1 day' : `Repair target: ${risk >= 75 ? '1 day' : '3 days'}`;
    $('#breakdown').textContent = `${priority}. ${review ? 'Review minimum' : `Severity ${severity}/5`}: ${base} points. Tower age (${age} years): +5. Previous repair: +2. Wind: +${wind}.`;
  }
  gust.oninput = rank;

  function inspect(sample) {
    selected = sample;
    $('#evidence').src = `/samples/insplad-${sample.file}.jpg`;
    $('#evidence').alt = sample.reason;
    $('#evidence').style.objectPosition = sample.review ? '50% 0%' : '50% 40%';
    $('.box').style.left = sample.box[0] + '%';
    $('.box').style.top = sample.box[1] + '%';
    $('#tower').textContent = sample.tower + (sample.review ? ' · Human review' : ' · West line');
    $('#defect').textContent = sample.title;
    $('#reason').textContent = sample.reason;
    [...$('#samples').children].forEach((button, i) => {
      button.setAttribute('aria-pressed', samples[i] === sample);
    });
    rank();
  }
  for (const sample of samples) {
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
  document.querySelectorAll('.probe').forEach(probe => {
    probe.onclick = () => {
      inspect(samples[Number(probe.dataset.sample)]);
      showStep(steps[0], false);
      $('.photo').classList.add('scanning');
    };
  });
  $('.actions .primary').onclick = () => {
    showStep(steps[0], false);
    $('.photo').classList.add('scanning');
  };
  $('#to-risk').onclick = () => { showStep(steps[1]); gust.focus({preventScroll:true}); };
  $('#to-plan').onclick = () => { showStep(steps[2]); $('#plan a').focus({preventScroll:true}); };

  const audio = $('#recording');
  const toggle = $('#toggle');
  const wave = $('#wave');
  const transcript = document.querySelectorAll('.transcript p');
  const timestamps = [0, 6.27, 9.63, 15.18];
  transcript.forEach((line,i) => {
    line.tabIndex = 0;
    line.setAttribute('role','button');
    line.setAttribute('aria-label',`Play from ${Math.floor(timestamps[i])} seconds: ${line.textContent}`);
    line.onclick = () => {
      audio.currentTime = timestamps[i];
      play();
    };
    line.onkeydown = event => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        line.click();
      }
    };
  });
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
  $('#listen').onclick = play;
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
    $('#plan dd:last-child').textContent = approved ? 'Thursday · 07:00–11:00' : 'Pending approval';
    $('#approve').hidden = approved;
    $('#reset').hidden = !approved;
    $('#download').hidden = !approved;
    if (approved) {
      const lines = Array.from(document.querySelectorAll('#plan dt'), dt => `${dt.textContent}: ${dt.nextElementSibling.textContent}`);
      const pack = ['Elostirion · Simulated work pack · West line', ...lines, $('#plan p').textContent];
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
