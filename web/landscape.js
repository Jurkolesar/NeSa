// The landscape stays on one canvas. Only the drone, signals and pointer light repaint.
function mountLandscape(scene, compact = false) {
  const paper = scene.querySelector('canvas:first-child').getContext('2d');
  const lights = scene.querySelector('canvas:last-child').getContext('2d');
  const motion = document.querySelector('#motion');
  const probes = document.querySelectorAll('.probe');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const {sin, cos, PI} = Math;
  let width, height, mobile, seed, drone, wires, beacons;
  let visible = true, paused = reduced.matches, clock = 0, last = 0, frame;
  let pointer;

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
    halo.addColorStop(1, 'transparent');
    ctx.fillStyle = halo;
    ctx.fillRect(x - radius, y - radius, radius * 2, radius * 2);
  }

  function sky() {
    paper.globalAlpha = 1;
    const dusk = paper.createLinearGradient(0,0,0,height);
    dusk.addColorStop(0,'#070b10');
    dusk.addColorStop(.42,'#0a1019');
    dusk.addColorStop(.65,'#1e2c3b');
    dusk.addColorStop(.775,'#785049');
    dusk.addColorStop(1,'#080c12');
    paper.fillStyle = dusk;
    paper.fillRect(0, 0, width, height);
    paper.fillStyle = '#d3e5ff';
    for (let i = 0; i < width * height / 3100; i++) {
      const x = random() * width, y = random() * height;
      if (Math.abs(x / width - .5) < .23 && y < height * .57) continue;
      paper.globalAlpha = .1 + random() ** 3 * .56;
      const r = .6 + random() * .9;
      paper.fillRect(x, y, r, r);
      if (random() < .04) {
        paper.fillRect(x - 2, y, 5, .8);
        paper.fillRect(x, y - 2, .8, 5);
      }
    }
  }

  function horizon() {
    paper.globalAlpha = 1;
    const y = height * .748;
    const r = Math.min(height*.081, width*.115);
    paper.save();
    paper.translate(width/2,y);
    paper.scale(2.6,1);
    glow(paper,0,0,r*4.3,'#fc632b75');
    glow(paper,0,0,r*2.1,'#ff9827bb');
    paper.restore();
    glow(paper,width/2,y,r*1.65,'#ffa55c');
    paper.save();
    paper.beginPath();
    paper.arc(width/2,y,r,0,2*PI);
    paper.clip();
    const sun = paper.createLinearGradient(0,y-r,0,y);
    sun.addColorStop(0,'#fff1b8');
    sun.addColorStop(1,'#ff762c');
    paper.fillStyle = sun;
    paper.fillRect(width/2-r,y-r,2*r,r*.42);
    for (let i=0; i<20; i++) {
      paper.fillRect(width/2-r,y-r*.58+5*i,2*r,4.6-i*.18);
    }
    paper.restore();

    // Folded silhouettes and scattered lights along the valley floor.
    for (let layer=0; layer<5; layer++) {
      const outline = new Path2D();
      outline.moveTo(0,height);
      for (let x=0;x<=width;x++) {
        const u = x / width;
        const v = u + layer * .37;
        const slope = Math.pow(Math.abs(u-.5)*2,1.3);
        const crest = y + height * (.019*layer - .022 - slope * (.13-layer*.016)
          + (.4+slope) * (.025*sin(v*14)+.02*cos(v*27)+.009*sin(v*67)
          + .004*cos(v*123)+.002*sin(v*302))) + random()*2;
        outline.lineTo(x,crest);
      }
      outline.lineTo(width,height);
      outline.closePath();
      paper.fillStyle = ['#392f3b68','#302c39aa','#1a2535d4','#15202eea','#0b121c'][layer];
      paper.fill(outline);
      if (layer === 2) {
        paper.fillStyle = '#ffd9a7';
        for (let i=0;i<440;i++) {
          const x = random()*width;
          paper.globalAlpha = random()*.85;
          paper.fillRect(x,y+random()*height*.056+sin(x*.022)*4,random()*2,1);
        }
        paper.globalAlpha = 1;
      }
    }
  }

  // Perspective rows of sampling points. Each ridge hides the mesh behind it.
  function terrain() {
    const rows = mobile ? 106 : 136;
    const depth = Math.min(width * .36, height * .44);
    const crest = new Float32Array(Math.ceil(width) + 1).fill(height);
    const mist = paper.createLinearGradient(0, height * .53, 0, height);
    mist.addColorStop(0, 'transparent');
    mist.addColorStop(.53, '#bec8d409');
    mist.addColorStop(1, 'transparent');
    paper.globalAlpha = 1;
    paper.fillStyle = mist;
    paper.fillRect(0, 0, width, height);
    paper.fillStyle = '#c2d9eb';
    for (let x = 0; x < width; x += 3) {
      const u = x / width;
      const ridge = height * .765 + depth * (.07 * cos(19*u) + .028 * sin(45*u)
        + .015 * sin(97*u) + .009 * cos(162*u) - .29 * Math.abs(u - .5));
      for (let y = ridge; y < height; y += 3) {
        paper.globalAlpha = (.05 + .35 * random()) * Math.max(0, 1 - (y - ridge) / (.2 * height));
        paper.fillRect(x, Math.round(y), 1.3, 1.3);
      }
    }
    for (let j = rows; j >= 0; j--) {
      const t = j / rows;
      const spacing = (mobile ? 2.8 : 3.4) + 4.8 * t * t;
      const center = width / 2 + 16 * sin(8*t);
      for (let col = -Math.floor(center / spacing); col * spacing <= width - center; col++) {
        const x = col * spacing + center;
        const u = x / width;
        const wave = .21 * cos(9 * u + 6 * t) + .18 * sin(14 * u - 7 * t)
          + .08 * cos(22 * u + 10 * t) + .04 * sin(38 * u + 8 * t)
          + .026 * sin(53 * u - 9 * t) + .012 * sin(89 * u + 6 * t);
        const y = height * (.80 + .29 * t + .12 * t * t) +
          depth * (wave * (.52 + t * .48) - .21 * Math.abs(u - .5));
        const px = Math.round(x);
        if (y > crest[px]) continue;
        // Fill the interval between samples so the ridge is continuous.
        for (let k = 0; k < spacing && px + k < crest.length; k++) crest[px + k] = Math.min(crest[px + k], y);
        const shade = .69 + .21 * cos(19 * u - t * 8) + .15 * sin(45 * u + 11 * t);
        const fade = Math.min(1, Math.max(0, (height - y) / (.15 * height)));
        paper.globalAlpha = (.47 + .53 * t) * shade * (.6 + .4 * random()) * fade;
        const size = 1.25 + t * 1.15;
        paper.fillRect(x, y, size, size);
      }
    }
  }

  // Project four tapered legs and their bracing, then add the three crossarms.
  function pylon(x, base, h, side, brightness) {
    const top = base - h;
    const weight = Math.max(.55, h / 340);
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
    const tower = pylon(x, height * base, h, side, .88);
    tower.forEach((end, i) => {
      const edge = [x + side * width * .42, end[1] - h * (1.3 + (i%2) * .45 - .055*i)];
      cable(end, edge, h * .28, .59, i === 3);
    });
    let prev = tower;
    for (let n = 1; n <= count; n++) {
      const distance = 1 - .46 ** n;
      const next = pylon(x + (width * .5 - x) * distance, height * (base - .065 * distance),
        h * .38 ** n, side, .72 - n * .12);
      prev.forEach((p, i) => cable(p, next[i], h * .13 * .42 ** (n-1), .57 / n, n === 1 && i === 2));
      prev = next;
    }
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
    const steel = paper.createLinearGradient(0, height * .63, 0, height * .88);
    steel.addColorStop(0, '#ebebed');
    steel.addColorStop(.55, '#ebebedb0');
    steel.addColorStop(1, '#ebebed00');
    paper.strokeStyle = steel;
    const factor = Math.min(1, width / height * .72);
    if (compact) {
      span(1, .785, .912, .77, 2);
      span(-1, .285, .85, .36, 1);
      drone = [.56 * width, .31 * height, Math.min(.94, width / 830)];
    } else if (mobile) {
      span(-1, .16, .91, .265, 1);
      span(1, .845, .89, .20, 1);
      drone = [.58 * width, .594 * height, .57];
    } else {
      span(-1, .149, .875, .586 * factor, 3);
      span(1, .858, .825, .394 * factor, 3);
      drone = [.765 * width, (.79 - .51 * factor) * height, Math.min(1.28, width / 1250)];
    }
    probes.forEach((probe,i) => {
      const [x,y] = beacons[i * (mobile ? 2 : 4)];
      probe.style.setProperty('--x', `${x}px`);
      probe.style.setProperty('--y', `${y}px`);
    });
    animate();
  }

  function aircraft(t) {
    const [x,y,scale] = drone;
    const ctx = lights;
    ctx.save();
    ctx.translate(x + 12 * sin(.57*t), y + 6 * sin(1.4*t));
    ctx.scale(scale, scale);
    ctx.rotate(.06 * sin(.78*t) - .09);
    ctx.strokeStyle = '#f6f6f4';
    ctx.fillStyle = '#efefed';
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
    const sweep = 70 + 25 * sin(1.05*t);
    const cone = ctx.createLinearGradient(0, 10, sweep, 135);
    cone.addColorStop(0, '#ff743633');
    cone.addColorStop(1, '#ff672200');
    ctx.fillStyle = cone;
    ctx.beginPath();
    ctx.moveTo(0, 10);
    ctx.lineTo(sweep - 38, 150);
    ctx.lineTo(sweep + 38, 135);
    ctx.fill();
    ctx.fillStyle = '#ff622c';
    ctx.fillRect(-31, -4, 4, 3);
    glow(ctx,-29,-3,14,'#ff622caa');
    ctx.restore();
  }

  function animate() {
    const t = clock / 1000;
    lights.clearRect(0,0,width,height);
    if (pointer && !paused) glow(lights, ...pointer, 160, '#ffffff0e');
    beacons.forEach(([x,y], i) => {
      const r = i % (mobile ? 2 : 4) ? 1.5 : 3;
      glow(lights,x,y, r * (6 + 2 * sin(t*3+i)), '#ff4f0b99');
      lights.fillStyle = '#ff632b';
      lights.beginPath();
      lights.arc(x,y,r,0,2*PI);
      lights.fill();
    });
    lights.strokeStyle = '#ff753d';
    wires.forEach((at,i) => {
      const p = (t * .14 + .21 + i * .37) % 1;
      for (let j = 0; j < 18; j++) {
        const a = p - j * .004;
        if (a > 0) line(lights, at(a), at(a+.005), 1.65, 1 - j/18);
      }
      lights.globalAlpha = 1;
      glow(lights,...at(p),9,'#ff6b3588');
    });
    aircraft(t);
  }

  function tick(now) {
    if (now - last >= 32) {
      clock += Math.min(64, now - last);
      last = now;
      animate();
    }
    frame = requestAnimationFrame(tick);
  }

  function update() {
    cancelAnimationFrame(frame);
    motion.querySelector('use').setAttribute('href', paused ? '#play' : '#pause');
    const label = paused ? 'Play animation' : 'Pause animation';
    motion.setAttribute('aria-label', label);
    motion.querySelector('span').textContent = label;
    if (visible && !paused) frame = requestAnimationFrame(tick);
  }

  const observer = new ResizeObserver(draw);
  observer.observe(scene);
  // The office reuses the artwork, without demo interactions or a running animation.
  if (compact) return observer;
  motion.onclick = () => { paused = !paused; update(); };
  reduced.onchange = () => { paused = reduced.matches; update(); };
  scene.parentElement.onpointermove = e => { pointer = [e.clientX, e.clientY + scrollY]; };
  scene.parentElement.onpointerleave = () => { pointer = null; };
  new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; update(); }).observe(scene);
}

if (document.querySelector('#scene')) mountLandscape(document.querySelector('#scene'));
