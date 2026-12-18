// The two illustrations share one animation clock and motion control.
function mountLandscape(scene, compact = false) {
  const paper = scene.querySelector('canvas:first-child').getContext('2d');
  const lights = scene.querySelector('canvas:last-child').getContext('2d');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const {sin, cos, PI} = Math;
  let width, height, mobile, seed, drone, wires, beacons;
  let paused = reduced.matches, clock = 0, last = 0, frame;
  let pointer, storm = false, stars, drops;
  let steer = 0;
  const resize = new ResizeObserver(draw);
  resize.observe(scene);
  // Office intake reuses only the static landscape, never the demo controls.
  if (compact) return resize;
  const motion = document.querySelector('#motion');
  const grid = scene.parentElement;
  const field = document.querySelector('#field');
  const hero = field.parentElement;
  const visible = new Set();

  // A repeatable distribution keeps the terrain stable through a resize.
  function random() {
    seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
    return seed / 4294967296;
  }

  function line(ctx, a, b, weight, opacity) {
    ctx.lineWidth = weight;
    ctx.globalAlpha = opacity;
    ctx.beginPath();
    ctx.moveTo(...a);
    ctx.lineTo(...b);
    ctx.stroke();
  }

  function glow(ctx, x, y, radius, color) {
    const halo = ctx.createRadialGradient(x, y, 0, x, y, radius);
    halo.addColorStop(0, color);
    halo.addColorStop(1, color.slice(0,7) + '00');
    ctx.save();
    ctx.globalAlpha *= .82;
    ctx.fillStyle = halo;
    ctx.fillRect(x - radius, y - radius, radius * 2, radius * 2);
    ctx.restore();
  }

  // A bundle of current lines splits into two lobes and rejoins at the edges.
  // Cache the filaments; only the points of light travel on every frame.
  const flux = document.querySelector('#flux').getContext('2d');
  const particles = document.querySelector('#particles').getContext('2d');
  let w, h, rx, ry, center, paths, sparks, hover;
  function drawField() {
    w = field.clientWidth;
    h = field.clientHeight;
    // Render the glow below display resolution; the small moving lights stay crisp.
    for (const ctx of [flux, particles]) {
      const scale = ctx === flux ? Math.min(.85, 1600 / w) : Math.min(devicePixelRatio, 1.5);
      ctx.canvas.width = w * scale;
      ctx.canvas.height = h * scale;
      ctx.scale(scale, scale);
    }
    const portrait = w < 1.15 * h || w <= 740;
    center = h * (portrait ? .52 : .5);
    rx = portrait ? Math.max(w * .73, 295) : Math.min(w * .33, h * .54);
    ry = h * (portrait ? .406 : .488);
    seed = 722;
    const extent = w / (2 * rx);
    // Sample the envelope once. Each strand has its own phase and offset.
    const segments = Math.ceil(w / 9);
    const envelope = Array.from({length: segments + 1}, (_, i) => {
      const x = (i / segments * 2 - 1) * extent;
      const edge = Math.abs(x);
      const bend = Math.exp(-.56 * edge ** 2.45 - .18 * edge ** 6);
      const spread = .09 + .04 * bend + .18 * Math.exp(-((edge - 1.02) ** 2) * 7);
      return {x, bend, spread};
    });
    function strand(side, offset) {
      const phase = 2 * PI * random();
      const frequency = 4 + 5 * random();
      return envelope.map(({x, bend, spread}) => {
        const ripple = .09*sin(frequency*x + phase) + .045*sin(14*x - phase);
        return center + side * ry * (bend + spread * (offset + ripple));
      });
    }
    function stroke(points, weight, color, opacity) {
      flux.beginPath();
      for (let i = 0; i <= segments; i++) flux.lineTo(i * w / segments, points[i]);
      flux.strokeStyle = color;
      flux.globalAlpha = opacity;
      flux.lineWidth = weight;
      flux.stroke();
    }
    flux.globalCompositeOperation = 'lighter';
    paths = [];
    for (const side of [-1, 1]) {
      // Broad light scattering behind a fine, hot core.
      for (let i = 0; i < 38; i++) {
        const offset = (random() + random() + random() - 1.5) * 1.8;
        stroke(strand(side, offset), ry * (.13 + random()*.27), '#6521ed', .035);
      }
      for (let i = 0; i < 320; i++) {
        const offset = (random() + random() - 1) * (i % 6 ? 1.2 : 2.4);
        const path = strand(side, offset);
        const fine = i % 3 === 0;
        const color = Math.abs(offset) < .42 ? '#dfc6ff' : '#8952fb';
        stroke(path, fine ? .7 : 2 + random()*4, color, fine ? .235 : .055);
        if (fine) paths.push(path);
      }
    }
    flux.globalCompositeOperation = 'source-over';
    flux.globalAlpha = 1;
    // Fine film grain breaks up the smooth glow at high pixel densities.
    for (let i = 0; i < w*h*.015; i++) {
      flux.fillStyle = i % 2 ? '#09021f20' : '#e4caff0c';
      flux.fillRect(random()*w, random()*h, 1, 1);
    }
    sparks = Array.from({length: Math.floor(w*3.3)}, () => ({
      path: paths[Math.floor(random()*paths.length)], start: random(),
      speed: (.025 + random()*.068) * (random() < .5 ? 1 : -1),
      size: random() ** 3, drift: random() * 2 * PI,
    }));
    animateField();
  }

  function animateField() {
    const time = clock / 1000;
    particles.clearRect(0,0,w,h);
    particles.save();
    particles.globalCompositeOperation = 'lighter';
    particles.fillStyle = storm ? '#e5deff' : '#dcc5ff';
    const speed = storm ? 2.4 : 1;
    for (const spark of sparks) {
      const {path, start, size, drift} = spark;
      const u = (start + time*speed*spark.speed % 1 + 1) % 1;
      const p = u * (path.length - 1);
      const i = Math.floor(p);
      let x = u*w;
      let y = path[i] + (p-i)*(path[i+1] - path[i]) + 4*sin(time + drift);
      if (hover && !paused) {
        const dx = x-hover[0], dy = y-hover[1];
        const force = Math.max(0, 1 - (dx*dx+dy*dy)/27000);
        x += dx*force*.45;
        y += dy*force*.45;
      }
      particles.globalAlpha = .18 + .36*size + .15*sin(time*2 + drift);
      particles.fillRect(x, y, .55 + size*1.9, .45 + size);
    }
    particles.globalAlpha = 1;
    if (hover && !paused) glow(particles, ...hover, 165, '#c097ff45');
    for (let i = 0; i < 8; i++) {
      const path = paths[Math.floor(i * paths.length / 8)];
      const u = (time*.094*speed + i*.127) % 1;
      const index = Math.floor(u*(path.length-1));
      const y = path[index] + (path[index+1]-path[index])*(u*(path.length-1)-index);
      glow(particles, u*w, y, ry*.3, storm ? '#9773ff87' : '#b788ff30');
    }
    particles.restore();
  }

  const stages = [
    ['grid inspections', 'Inspect photo'],
    ['risk assessment', 'Rank risk'],
    ['outage planning', 'Plan repairs'],
    ['crew dispatch', 'Call dispatch'],
  ];
  const stage = document.querySelector('#stage');
  const word = stage.querySelector('span');
  const dust = stage.querySelector('canvas').getContext('2d', {willReadFrequently: true});
  const trace = document.querySelector('#trace');
  let stageIndex = 0, elapsed = 0;
  let flecks = [];

  // Sample the actual typeset word once, then settle the points into the letters.
  function scatter() {
    const style = getComputedStyle(word);
    const canvas = dust.canvas;
    canvas.width = canvas.clientWidth;
    canvas.height = canvas.clientHeight;
    dust.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
    dust.letterSpacing = style.letterSpacing;
    dust.fillStyle = style.color;
    dust.textAlign = 'center';
    dust.textBaseline = 'middle';
    dust.fillText(word.textContent, canvas.width/2, canvas.height/2);
    const {data} = dust.getImageData(0, 0, canvas.width, canvas.height);
    flecks = [];
    for (let y = 0; y < canvas.height; y += 2) {
      for (let x = 0; x < canvas.width; x += 2) {
        if (data[(y*canvas.width + x)*4 + 3] > 90) {
          flecks.push([x, y, random() - .5, random() - .5]);
        }
      }
    }
    settle();
  }

  function settle() {
    const progress = Math.min(1, elapsed/860);
    const opacity = Math.max(0, 2*progress - 1);
    word.style.opacity = opacity;
    dust.clearRect(0,0,dust.canvas.width,dust.canvas.height);
    if (progress === 1) {
      flecks = [];
      return;
    }
    const distance = (1-progress) ** 3 * 70;
    dust.globalAlpha = 1-opacity;
    for (const [x, y, dx, dy] of flecks) {
      dust.fillRect(x + dx*distance, y + dy*distance, 1.6, 1.6);
    }
  }
  function nextStage() {
    elapsed = 0;
    stageIndex = (stageIndex + 1) % stages.length;
    const [name, action] = stages[stageIndex];
    word.textContent = name;
    trace.querySelector('span').textContent = `0${stageIndex+1} / 04 \u00a0 ${action}`;
    if (!paused) scatter();
  }
  trace.onclick = nextStage;

  function sky() {
    paper.globalAlpha = 1;
    const dusk = paper.createLinearGradient(0, 0, 0, height);
    dusk.addColorStop(0, '#060509');
    dusk.addColorStop(.3, '#090710');
    dusk.addColorStop(.52, '#110d22');
    dusk.addColorStop(.72, storm ? '#523c9c' : '#512697');
    dusk.addColorStop(.88, '#1a0c38');
    dusk.addColorStop(1, '#060509');
    paper.fillStyle = dusk;
    paper.fillRect(0, 0, width, height);
    paper.save();
    paper.scale(1, .5);
    glow(paper, width*.5, height*1.48, height*.64, '#a665ff87');
    glow(paper, width*.06, height*1.25, height*.56, '#6816d778');
    glow(paper, width*.93, height*1.23, height*.66, '#5221c466');
    paper.restore();
    stars = [];
    paper.fillStyle = '#e3d1ff';
    for (let i = 0; i < width * height / 770; i++) {
      const x = random() * width, y = random() * height;
      const central = Math.abs(x / width - .5) < .21 && y < height * .57;
      paper.globalAlpha = (.09 + random() ** 3 * .81) * (central ? .28 : 1);
      const r = .5 + random() ** 4 * 1.3;
      paper.fillRect(x, y, r, r);
      if (!central && y < height * .6 && random() < .07) stars.push([x,y]);
    }
    drops = Array.from({length: Math.round(width / 4)}, () => [random()*width, random()*height, random()]);
  }

  // Keep the production skyline's striped sun behind the violet ridges.
  function horizon() {
    const x = width / 2, y = height * .716;
    const radius = Math.min(height * .079, width * .105);
    paper.save();
    paper.globalAlpha = storm ? .35 : .9;
    glow(paper, x, y, radius * 2.4, '#bc74ffb0');
    paper.beginPath();
    paper.arc(x, y, radius, 0, 2 * PI);
    paper.clip();
    const sun = paper.createLinearGradient(0, y-radius, 0, y);
    sun.addColorStop(0, '#f4dcff');
    sun.addColorStop(1, '#aa5aff');
    paper.fillStyle = sun;
    paper.fillRect(x-radius, y-radius, 2*radius, .42*radius);
    for (let i = 0; i < 14; i++) {
      paper.fillRect(x-radius, y-radius*.58 + 5*i, 2*radius, 4.6-i*.18);
    }
    paper.restore();
  }

  // Distant ridges and lights, then a silk-like mesh sampled in perspective.
  function terrain() {
    const depth = Math.min(width * .52, height);
    for (let layer = 0; layer < 4; layer++) {
      const phase = layer * 5.3;
      const y0 = height * (.682 + layer * .025);
      let noise = 0;
      paper.fillStyle = ['#36205e88','#29194eaa','#1f103cce','#100921'][layer];
      paper.globalAlpha = 1;
      paper.beginPath();
      paper.moveTo(0,height);
      for (let x = 0; x <= width; x++) {
        const u = x / width;
        noise = noise * .94 + (random()-.5) * 2.2;
        const curve = sin(19*u+phase)*.018 + cos(37*u-phase)*.01 + .004*sin(121*u+phase);
        paper.lineTo(x,y0 + depth * (curve - .31*(u-.5)**2) + noise);
      }
      paper.lineTo(width,height);
      paper.fill();
      paper.fillStyle = '#f2d6ff';
      for (let j = 0; j < width / 2; j++) {
        const x = random()*width;
        const y = y0 + 25 + 8*sin(x*.015+phase) + random()**2 * 20;
        paper.globalAlpha = .1 + random()**3 * .77;
        paper.fillRect(x,y,random()*1.9+.5,1.2);
      }
    }
    const mesh = paper.createLinearGradient(0, height*.66, 0, height);
    mesh.addColorStop(0, '#dec3ff');
    mesh.addColorStop(.3, '#ba84ff');
    mesh.addColorStop(.72, '#833aff');
    mesh.addColorStop(1, '#6232e200');
    paper.strokeStyle = paper.fillStyle = mesh;
    paper.globalCompositeOperation = 'lighter';
    const pitch = mobile ? 3 : 4.1;
    const rows = mobile ? 90 : 128;
    for (let row = 0; row < rows; row++) {
      const t = row / rows;
      const step = pitch * (1 + t * t * 1.9);
      paper.beginPath();
      for (let x = width / 2 - Math.ceil((width/2 + 12) / step) * step; x < width + step + 12; x += step) {
        const u = x / width;
        const folds = .061*sin(u*12 + 7*t) + .038*cos(21*u - 5*t) + .019*sin(32*u + 6*t);
        const y = height * (.759 + t*.26 + .063*t*t) + depth * (folds - .19*(u-.5)**2);
        const xx = x + 10 * sin(u*11 + t * 4);
        paper.lineTo(xx,y);
        const size = .85 + 1.2*t;
        paper.globalAlpha = (.32 + .28*cos(u*11 - 5*t)) * (.56 + .44*random()) + .13;
        paper.fillRect(xx,y,size,size);
      }
      paper.lineWidth = .6;
      paper.globalAlpha = .16 + .09 * sin(t * 19);
      paper.stroke();
    }
    paper.globalCompositeOperation = 'source-over';
    paper.globalAlpha = 1;
    const fade = paper.createLinearGradient(0,height*.8,0,height);
    fade.addColorStop(0,'#06050900');
    fade.addColorStop(.72,'#060509b5');
    fade.addColorStop(1,'#060509');
    paper.fillStyle = fade;
    paper.fillRect(0,0,width,height);
  }

  // Project four tapered legs and their bracing, then add the three crossarms.
  function pylon(x, base, h, side, brightness) {
    const top = base - h;
    const weight = Math.max(.62, h / 320);
    const point = (u, v, z = 0) => [x + h * (u + side * z * .38), top + h * (v + .055 * side * u + .08 * z)];
    const beam = (a, b, w = 1, opacity = 1) => {
      line(paper, a, b, w * weight, opacity * brightness);
    };
    const ends = [point(0, 0)];
    const levels = [
      [0,.002], [.084,.021], [.14,.024], [.2,.026], [.28,.028], [.35,.03],
      [.43,.033], [.49,.036], [.56,.048], [.66,.067], [.77,.089], [.89,.116], [1,.145]
    ];
    const corners = levels.map(([y, radius]) =>
      [[-1,-1], [1,-1], [1,1], [-1,1]].map(([u,z]) => point(u * radius,y,z * radius)));
    for (let n = 1; n < corners.length; n++) {
      const high = corners[n-1], low = corners[n];
      for (let k = 0; k < 4; k++) {
        const next = (k + 1) % 4, tone = k === 2 ? 1 : k === 0 ? .37 : .63;
        beam(high[k], low[k], 1.3, tone);
        beam(low[k], low[next], .8, tone);
        beam(high[k], low[next], .72, tone);
        beam(low[k], high[next], .72, tone);
        if (n >= 8 && k !== 0) {
          const mid = [(low[k][0]+low[next][0])/2, (low[k][1]+low[next][1])/2];
          beam(high[k], mid, .48, tone * .85);
          beam(high[next], mid, .48, tone * .85);
        }
      }
    }
    for (const [i, reach] of [.192,.246,.212].entries()) {
      const y = .14 + i * .145;
      for (const sign of [-1, 1]) {
        const tip = point(sign * reach, y);
        for (const z of [-.026, .026]) {
          const root = point(0, y, z);
          beam(root, tip, 1.2);
          beam(point(0, y - .085, z), tip, .86);
        }
        for (let j = 0; j < 6; j++) {
          const u = j / 6, v = (j + 1) / 6;
          const truss = (p, up) => point(sign * reach * p, y - (up ? .085 * (1-p) : 0));
          beam(truss(u, true), truss(v, false), .72);
          beam(truss(v, true), truss(u, false), .62, .75);
        }
        const end = point(sign * reach, y + .074);
        beam(tip, end, 1);
        for (let j = 1; j < 10; j++) {
          const offset = h * .007;
          const at = [tip[0], tip[1] + h * .007 * j];
          beam([at[0]-offset,at[1]], [at[0]+offset,at[1]], 1.45);
        }
        ends.push(end);
      }
    }
    beacons.push(ends[0]);
    return ends;
  }

  // Quadratic sag for each suspended conductor, shared with the moving pulses.
  function cable(a, b, sag, strength, pulse) {
    const at = t => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t + 4 * sag * t * (1-t)];
    paper.globalAlpha = strength;
    paper.lineWidth = .55 + strength * .65;
    paper.beginPath();
    paper.moveTo(...a);
    paper.quadraticCurveTo((a[0]+b[0])/2, (a[1]+b[1])/2 + 2*sag, ...b);
    paper.stroke();
    if (pulse) wires.push(at);
  }

  function span(side, position, base, size, count) {
    const x = width * position;
    const h = height * size;
    const tower = pylon(x, height * base, h, side, .94);
    tower.forEach((end, i) => {
      const edge = [x + side * width * .42, end[1] - h * (1.3 + (i%2) * .45 - .055*i)];
      cable(end, edge, h * .28, .72, i === 3);
    });
    let prev = tower;
    for (let n = 1; n <= count; n++) {
      const distance = 1 - .46 ** n;
      const next = pylon(x + (width * .5 - x) * distance, height * (base - .065 * distance),
        h * .38 ** n, side, .72 - n * .12);
      prev.forEach((p, i) => cable(p, next[i], h * .13 * .42 ** (n-1), .75 / n, n === 1 && i === 2));
      prev = next;
    }
    return tower;
  }

  function draw() {
    width = scene.clientWidth;
    height = scene.clientHeight;
    if (!width || !height) return;
    mobile = width <= 740;
    const scale = Math.min(devicePixelRatio, 2);
    for (const ctx of [paper, lights]) {
      ctx.canvas.width = width * scale;
      ctx.canvas.height = height * scale;
      ctx.scale(scale, scale);
    }
    seed = 412;
    beacons = [];
    wires = [];
    sky();
    horizon();
    terrain();
    const steel = paper.createLinearGradient(0, height * .37, 0, height * .89);
    steel.addColorStop(0, '#e2d5ff');
    steel.addColorStop(.42, '#ae8aff');
    steel.addColorStop(.77, '#ad7cff');
    steel.addColorStop(1, '#9566ff00');
    paper.strokeStyle = steel;
    if (compact) {
      span(1, .785, .912, .77, 2);
      span(-1, .285, .85, .36, 1);
      drone = [.56 * width, .31 * height, Math.min(.94, width / 830)];
      animate();
      return;
    }
    const factor = Math.min(1, width / height * .72);
    let left, right;
    if (mobile) {
      left = span(-1, .17, .88, .295, 1);
      right = span(1, .845, .86, .23, 1);
      drone = [.72 * width, .563 * height, .57];
    } else {
      left = span(-1, .145, .868, .586 * factor, 3);
      right = span(1, .86, .84, .424 * factor, 3);
      drone = [.794 * width, (.84 - .58 * factor) * height, Math.min(1.28, width / 1250)];
    }
    const markers = [left[2], right[3], beacons[1]];
    document.querySelectorAll('.pin').forEach((pin,i) => {
      pin.style.setProperty('--x', markers[i][0] + 'px');
      pin.style.setProperty('--y', markers[i][1] + 'px');
    });
    animate();
  }

  function aircraft(t) {
    const [x,y,scale] = drone;
    const ctx = lights;
    const target = pointer ? (pointer[0] / width - .5) * 2 : 0;
    if (!paused) steer += (target - steer) * .08;
    ctx.save();
    ctx.translate(x + scale * (12 * sin(.57*t) + 28 * steer), y + 6 * sin(1.4*t));
    ctx.scale(scale, scale);
    ctx.rotate(.06 * sin(.78*t) - .09 + steer * .15);
    ctx.strokeStyle = '#e4daff';
    ctx.fillStyle = '#f0ebff';
    for (const s of [-1,1]) {
      for (const k of [-1,1]) {
        const a = [s * (23 + k * 6), -7 + k * 3];
        line(ctx, [s*6,0], a, 3, k > 0 ? .95 : .6);
        ctx.fillRect(a[0]-2,a[1]-5,4,6);
        const r = 11 + 3 * cos(34*t + k);
        line(ctx, [a[0]-r,a[1]-5], [a[0]+r,a[1]-5], 1.5, .8);
      }
      line(ctx, [s*7,0], [s*11,9], 1.6, .95);
      ctx.fillRect(s*29-2, -4, 4, 3);
    }
    ctx.fillRect(-10,-5,20,9);
    ctx.fillRect(-4,5,8,5);
    ctx.fillStyle = '#252527';
    ctx.fillRect(-2,6,4,3);
    const sweep = 78 + 37 * sin(1.05*t) + steer * 74;
    const cone = ctx.createLinearGradient(0, 10, sweep, 135);
    cone.addColorStop(0, '#d0adff9c');
    cone.addColorStop(.42, '#9651ff5c');
    cone.addColorStop(1, '#8c42ff00');
    ctx.fillStyle = cone;
    ctx.beginPath();
    ctx.moveTo(0, 10);
    ctx.lineTo(sweep - 38, 150);
    ctx.lineTo(sweep + 38, 135);
    ctx.fill();
    ctx.fillStyle = '#be81ff';
    ctx.fillRect(-31, -4, 4, 3);
    glow(ctx,-29,-3,18,'#ad5bffee');
    glow(ctx,0,9,13,'#dbcaffbb');
    ctx.restore();
  }

  function animate() {
    const t = clock / 1000;
    lights.clearRect(0,0,width,height);
    lights.strokeStyle = '#bc95ff';
    if (pointer && !paused) glow(lights, ...pointer, 230, '#9c67ff32');
    lights.fillStyle = '#e4daff';
    stars.forEach(([x,y],i) => {
      lights.globalAlpha = .45 + .42*sin(t*1.5 + i);
      const distance = pointer && !paused ? Math.hypot(x-pointer[0], y-pointer[1]) : Infinity;
      if (distance < 130) {
        line(lights, [x,y], pointer, .6, .45 * (1 - distance/130));
        lights.globalAlpha = .9;
      }
      const r = i % 6 ? 1 : 3;
      lights.fillRect(x-r,y,2*r,.85);
      lights.fillRect(x,y-r,.85,2*r);
    });
    if (storm) {
      lights.strokeStyle = '#ccbaff';
      drops.forEach(([x,y,s]) => {
        const v = (y + t * (230 + 90*s)) % height;
        const u = (x - v*.35 + width) % width;
        line(lights,[u,v],[u-6*s,v+17*s],.8,.1 + .25*s);
      });
      lights.globalAlpha = .55 + .25 * cos(t*2);
      glow(lights, width*.12,height*.33,height*.6,'#9688ff72');
    }
    lights.globalAlpha = 1;
    beacons.forEach(([x,y], i) => {
      const r = i % (mobile ? 2 : 4) ? 1.5 : 3;
      glow(lights,x,y, r * (9 + 2 * sin(t*3+i)), '#813bffbd');
      glow(lights,x,y, r * 3, '#dbadffff');
      lights.fillStyle = '#fff';
      lights.beginPath();
      lights.arc(x,y,r,0,2*PI);
      lights.fill();
    });
    lights.strokeStyle = '#f4e5ff';
    wires.forEach((at,i) => {
      const p = (t * .14 + .21 + i * .37) % 1;
      for (let j = 0; j < 18; j++) {
        const a = p - j * .004;
        if (a > 0) line(lights, at(a), at(a+.005), 1.65, 1 - j/18);
      }
      lights.globalAlpha = 1;
      glow(lights,...at(p),14,'#af69ffde');
    });
    aircraft(t);
  }

  function tick(now) {
    if (now - last >= 32) {
      const delta = Math.min(64, now - last);
      clock += delta;
      last = now;
      if (visible.has(hero)) {
        animateField();
        elapsed += delta;
        if (flecks.length) settle();
        if (elapsed >= 4000) nextStage();
      }
      if (visible.has(scene)) animate();
    }
    frame = requestAnimationFrame(tick);
  }

  function update() {
    cancelAnimationFrame(frame);
    motion.querySelector('use').setAttribute('href', paused ? '#play' : '#pause');
    const label = paused ? 'Play animation' : 'Pause animation';
    motion.setAttribute('aria-label', label);
    motion.querySelector('span').textContent = label;
    grid.classList.toggle('paused', paused);
    if (paused && flecks.length) {
      elapsed = 860;
      settle();
    }
    if (visible.size && !paused && !document.querySelector('#viewer').open) frame = requestAnimationFrame(tick);
  }

  motion.onclick = () => { paused = !paused; update(); };
  new MutationObserver(update).observe(document.querySelector('#viewer'), {attributeFilter: ['open']});
  grid.addEventListener('forecast', event => {
    storm = event.detail.storm;
    draw();
    animateField();
  });
  reduced.onchange = () => { paused = reduced.matches; update(); };
  grid.onpointermove = e => { pointer = [e.clientX, e.clientY - grid.getBoundingClientRect().top]; };
  grid.onpointerleave = () => { pointer = null; };
  hero.onpointermove = e => { hover = [e.clientX, e.clientY - hero.getBoundingClientRect().top]; };
  hero.onpointerleave = () => { hover = null; };
  new ResizeObserver(drawField).observe(field);
  const observer = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (entry.isIntersecting) visible.add(entry.target);
      else visible.delete(entry.target);
    }
    update();
  });
  observer.observe(scene);
  observer.observe(hero);
}

if (document.querySelector('#scene')) mountLandscape(document.querySelector('#scene'));
