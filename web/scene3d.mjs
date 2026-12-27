// The route on the relief, drawn with three.js: only loaded when the 3D view is first opened. It knows nothing
// of the plan: it draws the lines, colours and heights it is given, and only when something changed.
import { BufferAttribute, BufferGeometry, Color, ColorManagement, DoubleSide, Group, Line2, LinearSRGBColorSpace, LineGeometry, LineMaterial, Mesh, MeshBasicMaterial, PerspectiveCamera, Scene, ShaderMaterial, Vector3, WebGLRenderer } from './vendor/three.mjs';
import { cameraAt, cameraLines, CRAFT } from './camera.mjs';

ColorManagement.enabled = false; // the page's own colours, as they are

const RAD = Math.PI / 180, M_LAT = 111132, FT = 3.28084;
const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
/** Contour lines this far apart, in metres, for ground this uneven. */
const contour = (range) => [20, 50, 100, 200, 500, 1000].find((m) => range / m <= 16) ?? 2000;

/** Metres east, up and south of the middle of the ground, for a flat drawing. */
function frame(ground) {
  const lat0 = ground.lat + ((ground.rows - 1) * ground.lat_step) / 2, lon0 = ground.lon + ((ground.cols - 1) * ground.lon_step) / 2, mLon = M_LAT * Math.cos(lat0 * RAD);
  const near = (lon) => lon - 360 * Math.round((lon - lon0) / 360); // a route across the 180° line stays in one piece
  return { x: (lon) => (near(lon) - lon0) * mLon, z: (lat) => (lat0 - lat) * M_LAT };
}

/** Lit from the north-west, as on a chart: what is shown without the sun. */
const CHART = { up: [-0.6, 0.75, -0.6], sun: [0.5, 0.5, 0.5], shade: [0.62, 0.62, 0.62], least: -0.35 };
const LIT = `uniform vec3 up,sun,shade,fogc;uniform float least,fog;
  vec3 lit(vec3 c,vec3 n){return c*min(shade+sun*max(dot(normalize(n),normalize(up)),least),vec3(1.22));}
  vec3 far(vec3 c,float d){return mix(c,fogc,1.-exp(-d*fog));}`;
const FAR = 45000; // how far the clouds go on in a camera's picture, in metres

/** A small high-winged aircraft, as large as a real one: x right, y up, z ahead, in metres. */
function craftShape() {
  const { wingspanM: w, lengthM: l, noseM: nose } = CRAFT, tail = nose - l, v = [];
  // Between two four-cornered rings [x, low, high, z], and closed at both ends.
  const hull = (a, b) => {
    const ring = ([x, lo, hi, z]) => [[-x, lo, z], [x, lo, z], [x, hi, z], [-x, hi, z]], p = ring(a), q = ring(b), face = (...c) => v.push(...c[0], ...c[1], ...c[2], ...c[0], ...c[2], ...c[3]);
    for (let i = 0; i < 4; i++) { const j = (i + 1) % 4; face(p[i], q[i], q[j], p[j]); }
    face(...p);
    face(...q);
  };
  hull([0.3, -0.35, 0.2, nose], [0.55, -0.6, 0.35, nose - 1.4]);
  hull([0.55, -0.6, 0.35, nose - 1.4], [0.55, -0.6, 0.95, nose - 2.2]);
  hull([0.55, -0.6, 0.95, nose - 2.2], [0.5, -0.5, 0.85, nose - 4.2]);
  hull([0.5, -0.5, 0.85, nose - 4.2], [0.1, 0, 0.3, tail]);
  hull([w / 2, 0.92, 1.06, nose - 1.9], [w / 2, 0.95, 1, nose - 3.4]); // the wing
  hull([1.7, 0.15, 0.25, tail + 1.1], [1.7, 0.17, 0.2, tail]); // the tailplane
  hull([0.05, 0.2, 0.5, tail + 1.6], [0.04, 0.2, 1.7, tail]); // the fin
  hull([1.3, -1.2, -0.75, nose - 2.4], [1.3, -1.2, -0.75, nose - 2.45]); // the legs
  const g = new BufferGeometry();
  g.setAttribute('position', new BufferAttribute(new Float32Array(v), 3));
  g.computeVertexNormals();
  return g;
}

export class Scene3D {
  /** `moved` is called after each drawing, to put the names where their places are now. */
  constructor(canvas, moved) {
    this.renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true }); // throws where there is no WebGL
    this.renderer.outputColorSpace = LinearSRGBColorSpace;
    this.canvas = canvas;
    this.moved = moved;
    this.scene = new Scene();
    this.world = new Group(); // stretched upwards when heights are shown larger
    this.land = new Group();
    this.route = new Group();
    this.film = new Group(); // a shot: the aircraft, and its camera's path around it
    this.air = new Group(); // clouds
    this.live = new Group(); // the path really flown
    this.world.add(this.land, this.air, this.route, this.film, this.live);
    const three = () => ({ value: new Vector3() }), one = (value) => ({ value });
    this.lamp = { up: three(), sun: three(), shade: three(), fogc: three(), least: one(0), fog: one(0) }; // shared by all that is lit
    this.dome = this.skyDome();
    this.scene.add(this.dome);
    this.lens = new PerspectiveCamera(45, 16 / 9, 1, 2e5);
    this.pane = null; // the element over which the camera's own picture is drawn
    this.scene.add(this.world);
    this.camera = new PerspectiveCamera(35, 1, 10, 1e6);
    this.look = { x: 0, y: 0, z: 0, az: 0, el: 38, dist: 30000 }; // az: the way the camera looks, from north
    this.w = this.h = 1;
    this.points = [];
    this.frame = 0;
  }

  close() {
    cancelAnimationFrame(this.frame);
    this.closed = true;
    this.empty(this.land);
    this.empty(this.route);
    for (const g of [this.film, this.air, this.live]) this.empty(g);
    this.dome.geometry.dispose();
    this.dome.material.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
  }

  empty(group) {
    for (const o of [...group.children]) { group.remove(o); o.geometry.dispose(); o.material.dispose(); }
  }

  size(w, h) {
    if (!w || !h || (w === this.w && h === this.h)) return;
    this.w = w;
    this.h = h;
    this.renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.draw();
  }

  draw() {
    if (this.closed || this.frame) return;
    this.frame = requestAnimationFrame(() => {
      this.frame = 0;
      this.place();
      this.shine(this.sunny && this.weather, false);
      this.renderer.render(this.scene, this.camera);
      this.picture();
      this.moved();
    });
  }

  // The sky -----------------------------------------------------------------------------------------
  /**
   * `weather`: {light, clouds: [{bottom, top, cover, density}], haze} with the light of sky.mjs, or null when the sun is not known.
   * `sunny`: whether the whole view is shown in that light, with the clouds. A shot's own picture always is.
   */
  setSky(weather, sunny) {
    this.empty(this.air);
    this.weather = weather;
    this.sunny = sunny;
    for (const c of weather && this.ground ? weather.clouds : []) {
      const { xs, zs } = this.ground, n = 8, cell = clamp((c.top - c.bottom) * 2.5, 900, 3500), at = 0.5 + 0.13 * Math.log(clamp(c.cover, 0.01, 0.985) / (1 - clamp(c.cover, 0.01, 0.985))) * -0.62;
      for (let i = 0; i < n; i++) {
        const h = (i + 0.5) / n, y = c.bottom + (c.top - c.bottom) * h, g = new BufferGeometry(), R = 4 * FAR;
        g.setAttribute('position', new BufferAttribute(new Float32Array([-R, y, -R, R, y, -R, R, y, R, -R, y, R]), 3));
        g.setIndex([0, 2, 1, 0, 3, 2]);
        const uniforms = { ...this.lamp, edge: this.edge ??= { value: 0 }, seen: this.seen ??= { value: 1 }, box: { value: [xs[0], zs.at(-1), xs.at(-1), zs[0]] }, mid: this.mid ??= { value: new Vector3() },
          cell: { value: cell }, at: { value: at + 0.13 * Math.pow(Math.abs(h - 0.3) * 1.4, 2) }, h: { value: h }, thick: { value: 0.5 * Math.min(1, c.density) }, grey: { value: 1 - 0.4 * c.cover * c.cover } };
        const m = new Mesh(g, new ShaderMaterial({ uniforms, side: DoubleSide, transparent: true, depthWrite: false,
          vertexShader: 'varying vec2 vP;varying float vD;void main(){vP=position.xz;vec4 e=modelViewMatrix*vec4(position,1.);vD=length(e.xyz);gl_Position=projectionMatrix*e;}',
          fragmentShader: `varying vec2 vP;varying float vD;uniform vec4 box;uniform vec3 mid;uniform float edge,seen,cell,at,h,thick,grey;${LIT}
            float r(vec2 p){p=mod(p,289.);return fract(sin(dot(p,vec2(12.9898,78.233)))*43758.5453);}
            float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(r(i),r(i+vec2(1,0)),f.x),mix(r(i+vec2(0,1)),r(i+vec2(1,1)),f.x),f.y);}
            void main(){float k;if(edge>.5){if(vP.x<box.x||vP.y<box.y||vP.x>box.z||vP.y>box.w)discard;k=1.;}else k=1.-smoothstep(${(FAR * 0.5).toFixed(1)},${FAR.toFixed(1)},distance(vP,mid.xz));
            vec2 p=vP/cell+40.;float v=n(p)*.5+n(p*2.1+7.)*.27+n(p*4.3+3.)*.15+n(p*9.1)*.08;
            float a=smoothstep(at,at+.09,v)*thick*seen*k;if(a<.004)discard;
            vec3 c=vec3(1.)*(shade*(1.1+.35*h)+sun*(.3+.5*h)*.6)*mix(grey,1.,h);gl_FragColor=vec4(min(far(c,vD),vec3(1.)),a);}` }));
        m.high = y;
        m.renderOrder = 1; // under the route, which is always seen
        m.frustumCulled = false;
        this.air.add(m);
      }
    }
    this.draw();
  }

  /** Sets the light for what is drawn next: the sun's, or the chart's. `real` is for a camera's picture. */
  shine(weather, real) {
    const l = weather?.light ?? CHART, u = this.lamp;
    u.up.value.set(...l.up);
    u.sun.value.set(...(weather && !real ? l.sun.map((v) => v * 0.75) : l.sun)); // the colours of the heights stay clear
    u.shade.value.set(...(weather && !real ? l.shade.map((v) => Math.max(v, 0.42)) : l.shade)); // the route's ground can be read at night too
    u.least.value = weather ? 0 : CHART.least;
    u.fog.value = weather && real ? clamp(weather.haze ?? 1, 0.3, 20) / 70000 : 0;
    if (weather) u.fogc.value.set(...l.rim);
    this.air.visible = !!weather;
    this.dome.visible = !!weather && real;
    if (!weather) return;
    if (this.edge) { this.edge.value = real ? 0 : 1; this.seen.value = real ? 1 : 0.55 - 0.3 * Math.max(0, ...weather.clouds.map((c) => c.cover)) ** 2; }
    if (real) { this.mid?.value.copy(this.lens.position); const d = this.dome.material.uniforms; d.top.value.set(...l.top); d.shine.value.set(...l.shine); }
    const eye = real ? this.lens.position.y : this.camera.position.y / this.world.scale.y; // the farthest cloud first
    for (const m of this.air.children) m.renderOrder = 1 + 0.9 / (1 + Math.abs(m.high - eye) / 1000);
  }

  skyDome() {
    const g = new BufferGeometry();
    g.setAttribute('position', new BufferAttribute(new Float32Array([-1, -1, -1, 1, -1, -1, 1, 1, -1, -1, 1, -1, -1, -1, 1, 1, -1, 1, 1, 1, 1, -1, 1, 1]), 3));
    g.setIndex([0, 1, 2, 0, 2, 3, 4, 6, 5, 4, 7, 6, 0, 4, 5, 0, 5, 1, 3, 2, 6, 3, 6, 7, 0, 3, 7, 0, 7, 4, 1, 5, 6, 1, 6, 2]);
    const m = new Mesh(g, new ShaderMaterial({ side: DoubleSide, depthWrite: false, depthTest: false, uniforms: { up: this.lamp.up, fogc: this.lamp.fogc, top: { value: new Vector3() }, shine: { value: new Vector3() } },
      vertexShader: 'varying vec3 vP;void main(){vP=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position*100.,1.);}',
      fragmentShader: `varying vec3 vP;uniform vec3 up,fogc,top,shine;void main(){vec3 d=normalize(vP);float m=max(dot(d,normalize(up)),0.);
        vec3 c=mix(fogc,top,pow(clamp(d.y*1.4,0.,1.),.6))+shine*(pow(m,12.)*.16+pow(m,400.)*.35);if(d.y>-.01)c=mix(c,vec3(1.,.98,.92),smoothstep(.99985,.99993,m)*step(.01,shine.x));gl_FragColor=vec4(min(c,vec3(1.)),1.);}` }));
    m.renderOrder = -1;
    m.frustumCulled = false;
    m.visible = false;
    return m;
  }

  // The aircraft now, and the path it flew ----------------------------------------------------------
  /** `path`: [[lat, lon, alt_ft]], the last one where the aircraft is while `flying`. */
  setFlown(path, flying, colors) {
    this.empty(this.live);
    const f = this.at, pts = path.map(([lat, lon, alt]) => { const x = f.x(lon), z = f.z(lat); return [x, Math.max(alt / FT, this.heightAt(x, z) + 5), z]; });
    if (pts.length > 1) this.line(pts, colors.ink, 3, false, 2, this.live);
    const was = this.plane;
    this.plane = flying && pts.length ? new Vector3(...pts.at(-1)) : null;
    if (this.following && this.plane && was) { this.look.x += this.plane.x - was.x; this.look.y += (this.plane.y - was.y) * this.world.scale.y; this.look.z += this.plane.z - was.z; }
    this.draw();
  }

  follow(on) {
    this.following = on;
    if (!on || !this.plane) return;
    this.left = 0;
    this.atShot = false;
    this.turned = true;
    Object.assign(this.look, { x: this.plane.x, y: this.plane.y * this.world.scale.y, z: this.plane.z, el: 28, dist: 6000 });
    this.draw();
  }

  // A shot ------------------------------------------------------------------------------------------
  /** `film`: {shot, take, t0, t1} as camera.mjs wants it, or null. After setRoute, whose path it follows. */
  setShot(film, colors) {
    this.empty(this.film);
    this.view = null;
    this.shot = film && this.path?.length ? { ...film, path: this.path, ground: (x, z) => this.heightAt(x, z) } : null;
    if (!this.shot) { this.atShot = false; return this.draw(); }
    this.sky = new Color(colors.page); // behind the picture while the sun is not known
    this.ways = cameraLines(this.shot).map((l) => l.map(([x, y, z]) => [-x, y, z])); // three.js has x on the other side
    for (const l of this.ways) this.line(l, colors.ink, 4, false, 5, this.film);
    this.craft = new Mesh(craftShape(), new ShaderMaterial({ side: DoubleSide,
      uniforms: this.lamp,
      vertexShader: 'varying vec3 vN;void main(){vN=mat3(modelMatrix)*normal;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
      fragmentShader: `varying vec3 vN;${LIT}void main(){gl_FragColor=vec4(lit(vec3(.93,.94,.95),vN),1.);}` }));
    this.film.add(this.craft);
    this.moment(this.u ?? 0);
  }

  /** The shot at this moment of it, from 0 to 1. */
  moment(u) {
    this.u = u;
    if (!this.shot) return;
    const was = this.film.position.clone();
    this.view = cameraAt(this.shot, u);
    const { at, way } = this.flown(u);
    this.film.position.set(...at);
    this.film.rotation.y = Math.atan2(way[0], way[1]);
    if (this.atShot && !this.still) { this.look.x += at[0] - was.x; this.look.y += (at[1] - was.y) * this.world.scale.y; this.look.z += at[2] - was.z; } // the view goes along
    this.draw();
  }

  /** The aircraft at this moment of the shot. */
  flown(u) { return cameraAt({ ...this.shot, shot: { head: {} } }, u).craft; }

  /** About what the shot's camera sees, where `pane` is on the page: true heights, without the route. */
  picture() {
    if (!this.pane || !this.view || !this.ground) return;
    const c = this.canvas.getBoundingClientRect(), p = this.pane.getBoundingClientRect(), x = p.left - c.left, y = c.bottom - p.bottom, r = this.renderer, tall = this.world.scale.y;
    if (p.width < 2) return;
    this.lens.aspect = p.width / p.height;
    this.lens.position.set(...this.view.eye);
    this.lens.lookAt(...this.view.to);
    this.lens.updateProjectionMatrix();
    const lines = this.film.children.filter((o) => o !== this.craft);
    for (const o of [this.route, this.live, ...lines]) o.visible = false;
    this.shine(this.weather, true);
    this.dome.position.copy(this.lens.position);
    this.craft.visible = !this.view.inside;
    this.world.scale.y = 1;
    r.setScissorTest(true);
    r.setScissor(x, y, p.width, p.height);
    r.setViewport(x, y, p.width, p.height);
    r.setClearColor(this.sky, 1);
    r.render(this.scene, this.lens);
    r.setClearColor(0, 0);
    r.setViewport(0, 0, this.w, this.h);
    r.setScissorTest(false);
    this.world.scale.y = tall;
    this.craft.visible = true;
    for (const o of [this.route, this.live, ...lines]) o.visible = true;
  }

  /** Close to the aircraft and its camera, a little from behind. `left`: the pixels at the left edge that are covered. */
  fitShot(left = 0) {
    if (!this.shot) return;
    const { at, way: [e, s] } = this.flown(this.u), take = this.shot.take, parts = this.shot.shot.head ? [] : take.shots;
    this.still = parts.length > 0 && parts.every((p) => p.kind === 'fixed'); // a camera standing still: the aircraft passes it
    this.film.updateMatrixWorld();
    const pts = this.still ? Array.from({ length: 9 }, (_, i) => cameraAt(this.shot, i / 8)).flatMap((v) => [new Vector3(...v.eye), new Vector3(...v.craft.at)])
      : [...this.ways.flat(), [12, 0, 0], [-12, 0, 0], [0, 3, 8], [0, -3, -12]].map((p) => { const [x, y, z] = p; return new Vector3(at[0] + s * x + e * z, at[1] + y, at[2] - e * x + s * z); });
    this.fit((Math.atan2(e, -s) / RAD - 40 + 360) % 360, 28, pts, 30, left);
    this.turned = this.atShot = true;
    this.draw();
  }

  // The ground --------------------------------------------------------------------------------------
  /** `ground` as the server sends it; nothing is drawn below `floor`, in metres. */
  setGround(ground, floor, colors) {
    this.empty(this.land);
    const { rows, cols } = ground, f = frame(ground);
    const xs = Array.from({ length: cols }, (_, c) => f.x(ground.lon + c * ground.lon_step)), zs = Array.from({ length: rows }, (_, r) => f.z(ground.lat + r * ground.lat_step));
    const ys = Float32Array.from(ground.heights, (y) => Math.max(y, floor));
    let lo = Infinity, hi = -Infinity;
    for (const y of ys) { lo = Math.min(lo, y); hi = Math.max(hi, y); }
    this.ground = { rows, cols, xs, zs, ys, lo, hi };
    this.at = f;
    const pos = new Float32Array(rows * cols * 3), index = [];
    for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) pos.set([xs[c], ys[r * cols + c], zs[r]], (r * cols + c) * 3);
    for (let r = 0; r < rows - 1; r++) for (let c = 0; c < cols - 1; c++) { const a = r * cols + c, b = a + cols; index.push(a, a + 1, b, a + 1, b + 1, b); }
    const g = new BufferGeometry();
    g.setAttribute('position', new BufferAttribute(pos, 3));
    g.setIndex(index);
    g.computeVertexNormals();
    this.land.add(new Mesh(g, new ShaderMaterial({
      side: DoubleSide, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1,
      uniforms: { ...this.lamp, low: { value: new Color(colors.low) }, mid: { value: new Color(colors.mid) }, high: { value: new Color(colors.high) }, ink: { value: new Color(colors.ink) },
        a: { value: hi - lo > 180 ? lo + (hi - lo) * 0.35 : 1e9 }, b: { value: hi - lo > 180 ? lo + (hi - lo) * 0.7 : 1e9 }, gap: { value: contour(hi - lo) } },
      vertexShader: 'varying float vY,vD;varying vec3 vN;void main(){vY=position.y;vN=normal;vec4 e=modelViewMatrix*vec4(position,1.);vD=length(e.xyz);gl_Position=projectionMatrix*e;}',
      // Green, ochre and brown as on the timeline, with contour lines.
      fragmentShader: `varying float vY,vD;varying vec3 vN;${LIT}uniform vec3 low,mid,high,ink;uniform float a,b,gap;
        void main(){float w=(b-a)*.12;vec3 c=mix(mix(low,mid,smoothstep(a-w,a+w,vY)),high,smoothstep(b-w,b+w,vY));
        c=lit(c,vN);
        float s=vY/gap,d=fwidth(s),k=abs(fract(s-.5)-.5)/max(d,1e-5);c=mix(c,ink,(1.-smoothstep(.4,1.3,k))*.28*(1.-smoothstep(.25,.6,d)));
        gl_FragColor=vec4(far(c,vD),1.);}` })));
    // The cut edges, down to one level, so that it reads as a piece of ground.
    const base = lo - Math.max(60, (hi - lo) * 0.06), wall = [], skirt = [];
    const rim = [...xs.map((_, c) => [0, c]), ...zs.map((_, r) => [r, cols - 1]), ...xs.map((_, c) => [rows - 1, cols - 1 - c]), ...zs.map((_, r) => [rows - 1 - r, 0])];
    rim.forEach(([r, c], i) => { wall.push(xs[c], ys[r * cols + c], zs[r], xs[c], base, zs[r]); if (i) skirt.push(2 * i - 2, 2 * i - 1, 2 * i, 2 * i, 2 * i - 1, 2 * i + 1); });
    const s = new BufferGeometry();
    s.setAttribute('position', new BufferAttribute(new Float32Array(wall), 3));
    s.setIndex(skirt);
    this.land.add(new Mesh(s, new MeshBasicMaterial({ color: new Color(colors.line), side: DoubleSide })));
    this.draw();
  }

  /** The height of the drawn ground there, in metres. */
  heightAt(x, z) {
    const { rows, cols, xs, zs, ys } = this.ground;
    const c = clamp(((x - xs[0]) / (xs[cols - 1] - xs[0])) * (cols - 1), 0, cols - 1.001), r = clamp(((z - zs[0]) / (zs[rows - 1] - zs[0])) * (rows - 1), 0, rows - 1.001);
    const i = Math.floor(r), j = Math.floor(c), u = c - j, v = r - i, y = (a, b) => ys[a * cols + b];
    return (y(i, j) * (1 - u) + y(i, j + 1) * u) * (1 - v) + (y(i + 1, j) * (1 - u) + y(i + 1, j + 1) * u) * v;
  }

  // The route ---------------------------------------------------------------------------------------
  /**
   * `samples` of the path; `low`: [{from, to, sure}] in seconds, the stretches too close to the ground;
   * `runways`; `marks`: [{lat, lon, alt_ft}], the places that get a name.
   */
  setRoute({ samples, low, runways, marks }, colors) {
    this.empty(this.route);
    const f = this.at, point = (s) => [f.x(s.lon), s.alt_ft / FT, f.z(s.lat)];
    const mix = (a, b, k) => ({ lat: a.lat + (b.lat - a.lat) * k, lon: a.lon + (b.lon - a.lon) * k, alt_ft: a.alt_ft + (b.alt_ft - a.alt_ft) * k,
      ground_ft: a.ground_ft === null || b.ground_ft === null ? null : a.ground_ft + (b.ground_ft - a.ground_ft) * k });
    const when = (t) => { const i = clamp(samples.findIndex((s) => s.t >= t), 1, samples.length - 1), a = samples[i - 1], b = samples[i]; return mix(a, b, b.t > a.t ? clamp((t - a.t) / (b.t - a.t), 0, 1) : 0); };
    const part = (from, to) => [when(from), ...samples.filter((s) => s.t > from && s.t < to), when(to)];
    // Under the path, a curtain to the ground below it: its height is that of the plan's own points, closer together than the relief's.
    const curtain = (pts, color, opacity) => {
      const v = [], n = [];
      pts.forEach((s, i) => {
        const [x, y, z] = point(s);
        v.push(x, y, z, x, (s.ground_ft ?? s.alt_ft) / FT, z);
        if (i) n.push(2 * i - 2, 2 * i - 1, 2 * i, 2 * i, 2 * i - 1, 2 * i + 1);
      });
      const g = new BufferGeometry();
      g.setAttribute('position', new BufferAttribute(new Float32Array(v), 3));
      g.setIndex(n);
      const m = new Mesh(g, new MeshBasicMaterial({ color: new Color(color), transparent: true, opacity, side: DoubleSide, depthWrite: false }));
      m.curtain = true;
      this.route.add(m);
    };
    if (samples.length > 1) {
      curtain(samples, colors.mag, 0.2);
      this.line(samples.map(point), colors.mag, 3.5);
      for (const k of low) { const pts = part(k.from, k.to); if (k.sure) curtain(pts, colors.bad, 0.4); this.line(pts.map(point), colors.bad, k.sure ? 7 : 5, !k.sure, 1); }
    }
    for (const k of runways) {
      const pts = Array.from({ length: 7 }, (_, i) => { const x = f.x(k.a[1]) + ((f.x(k.b[1]) - f.x(k.a[1])) * i) / 6, z = f.z(k.a[0]) + ((f.z(k.b[0]) - f.z(k.a[0])) * i) / 6; return [x, this.heightAt(x, z) + 12, z]; });
      this.line(pts, colors.ink, 6, k.guess);
    }
    this.path = samples.map((s) => { const [x, y, z] = point(s); return { t: s.t, x, y, z }; });
    this.points = marks.map((m) => new Vector3(...point(m)));
    this.box = samples.length ? samples.map((s) => new Vector3(...point(s))) : this.points;
    this.draw();
  }

  /** From behind and above the path at this moment, looking where it goes. */
  along(t) {
    if (!this.path?.length) return;
    const at = (s) => { const i = clamp(this.path.findIndex((p) => p.t >= s), 0, this.path.length - 1); return this.path[i < 0 ? this.path.length - 1 : i]; };
    const here = at(t), a = at(Math.max(0, t - 40)), b = at(t + 40);
    this.left = 0;
    Object.assign(this.look, { x: here.x, y: here.y * this.world.scale.y, z: here.z, el: 16, dist: 5000 });
    if (a.x !== b.x || a.z !== b.z) this.look.az = (Math.atan2(b.x - a.x, a.z - b.z) / RAD + 360) % 360;
    this.turned = true;
    this.atShot = this.following = false;
    this.draw();
  }

  /** The camera as it was left. */
  back(look) {
    Object.assign(this.look, look);
    this.turned = true;
    this.draw();
  }

  /** A line of the same width at any distance. Behind a mountain it shows through, faint. */
  line(points, color, width, dashed = false, order = 0, group = this.route) {
    if (points.length < 2) return;
    const span = Math.hypot(...[0, 1, 2].map((k) => points.at(-1)[k] - points[0][k]));
    for (const behind of [true, false]) {
      const g = new LineGeometry();
      g.setPositions(points.flat());
      const m = new LineMaterial({ color: new Color(color), linewidth: width, transparent: true, opacity: behind ? 0.4 : 1, depthTest: !behind, depthWrite: !behind, dashed, dashSize: span / (order ? 14 : 5), gapSize: span / (order ? 20 : 8) });
      const l = new Line2(g, m);
      if (dashed) l.computeLineDistances();
      l.renderOrder = order + (behind ? 2 : 4);
      group.add(l);
    }
  }

  // The camera --------------------------------------------------------------------------------------
  tall(k) {
    this.look.y *= k / this.world.scale.y;
    this.world.scale.y = k;
    this.draw();
  }

  place() {
    const k = this.look, c = this.camera, el = k.el * RAD, az = k.az * RAD;
    const out = Math.cos(el) * k.dist;
    c.position.set(k.x - Math.sin(az) * out, k.y + Math.sin(el) * k.dist, k.z + Math.cos(az) * out);
    if (this.ground) c.position.y = Math.max(c.position.y, this.heightAt(c.position.x, c.position.z) * this.world.scale.y + Math.min(80, k.dist * 0.05)); // never under the ground
    c.near = Math.max(1, k.dist / 200);
    c.far = k.dist * 20 + 2e5;
    c.up.set(Math.sin(az), 0.0001 + Math.cos(el), -Math.cos(az)).normalize(); // north stays up, straight from above too
    c.lookAt(k.x, k.y, k.z);
    if (this.left) c.setViewOffset(this.w, this.h, -this.left / 2, 0, this.w, this.h); else c.clearViewOffset(); // the middle of what is free
    c.updateProjectionMatrix();
    c.updateMatrixWorld();
    for (const o of this.route.children) if (o.curtain) o.visible = !this.atShot;
    for (const o of [...this.route.children, ...this.film.children, ...this.live.children]) o.material.resolution?.set(this.w, this.h);
  }

  /** Where places are on the canvas now, in pixels; null behind the camera. */
  spots() {
    return this.points.map((p) => this.spot(p));
  }

  spot(p) {
    const q = p.clone();
    q.y *= this.world.scale.y;
    q.project(this.camera);
    return q.z > 1 || q.z < -1 ? null : { x: ((q.x + 1) / 2) * this.w, y: ((1 - q.y) / 2) * this.h };
  }

  /** Where the shot's camera and the aircraft are on the canvas now. */
  filmSpots() {
    return this.view ? { eye: this.spot(new Vector3(...this.view.eye)), craft: this.spot(new Vector3(...this.view.craft.at)), inside: this.view.inside } : null;
  }

  /** The whole route, from this direction and height. */
  fit(az = 0, el = this.h > this.w * 0.8 ? 50 : 38, box = this.box, least = 500, left = 0) {
    if (!box?.length) return;
    const up = this.world.scale.y, lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
    const pts = box.map((p) => new Vector3(p.x, p.y * up, p.z));
    for (const p of pts) [p.x, p.y, p.z].forEach((v, i) => { lo[i] = Math.min(lo[i], v); hi[i] = Math.max(hi[i], v); });
    Object.assign(this.look, { x: (lo[0] + hi[0]) / 2, y: (lo[1] + hi[1]) / 2, z: (lo[2] + hi[2]) / 2, az, el });
    this.left = left;
    const side = left / this.w, room = left ? 1 - 70 / this.w - side : Math.min(0.8, 1 - 110 / this.w), high = Math.min(0.8, 1 - (left ? 60 : 90) / this.h), v = new Vector3();
    const inside = () => { this.place(); return pts.every((p) => { v.copy(p).project(this.camera); return v.z < 1 && Math.abs(v.x - side) < room && Math.abs(v.y) < high; }); };
    let a = least, b = 5e7; // the nearest distance that shows it all
    for (let i = 0; i < 24; i++) { const mid = Math.sqrt(a * b); this.look.dist = mid; if (inside()) b = mid; else a = mid; }
    this.look.dist = b;
    this.turned = this.atShot = this.following = false;
    this.draw();
  }

  turn(dx, dy) {
    this.turned = true;
    this.look.az = (((this.look.az + dx) % 360) + 360) % 360;
    this.look.el = clamp(this.look.el + dy, 5, 90);
    this.draw();
  }

  /** Slides the ground by this many pixels. */
  slide(dx, dy) {
    this.following = false;
    this.turned = true;
    const m = (2 * this.look.dist * Math.tan((this.camera.fov / 2) * RAD)) / this.h, az = this.look.az * RAD, far = (dy * m) / Math.max(Math.sin(this.look.el * RAD), 0.35);
    this.look.x += -dx * m * Math.cos(az) + far * Math.sin(az);
    this.look.z += -dx * m * Math.sin(az) - far * Math.cos(az);
    if (this.ground) { const { xs, zs } = this.ground; this.look.x = clamp(this.look.x, xs[0], xs.at(-1)); this.look.z = clamp(this.look.z, zs.at(-1), zs[0]); }
    this.draw();
  }

  zoom(k) {
    this.turned = true;
    this.look.dist = clamp(this.look.dist * k, this.shot ? 30 : 400, 5e7);
    this.draw();
  }
}
