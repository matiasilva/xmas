// Realtime glow of one reverse-mount LED through the FR4, for the simulator.
//
// Two halves:
//  - Transport (here, raw WebGL2 on three's context). Photons leave the LED
//    die at the bottom of the slot, random-walk through the laminate and
//    leave what they carry in a 64 x 64 x 16 grid round the LED. It does not
//    depend on the camera, so it only reruns when a parameter changes.
//  - Display (index.html). A shader looks through that grid along each view
//    ray. All the LEDs are alike, so they share the one grid.
//
// The model follows tools/render_glow.py: an even scattering and absorbing
// slab, light leaving through the bare ring on the front, copper reflecting
// outside the ring, white solder mask behind the ring, and the LED's own body
// closing the middle of the slot at the back. As there, the die shines both
// up and down, so half its light reaches the slot by way of the white body.
//
// Units are mm, in the LED's own frame: x across the arm (the slot's long
// axis), y along the arm, z from the back face (0) to the front (H).

export const G = 3.4;            // the grid spans -G..G in x and y
export const H = 1.51;           // laminate thickness, as in KiCad's 3D model
const NX = 64, NZ = 16, TILES = 4, ATLAS = NX * TILES;
const VOXEL = (2 * G / NX) ** 2 * (H / NZ);          // mm^3
const SIDE = 512;                // SIDE x SIDE photons in flight
const STEPS_PER_FRAME = 8, STEPS_TOTAL = 320;

// Geometry shared by the transport and the display shaders.
export const GEOMETRY = `
const float H = ${H};
const float G = ${G.toFixed(1)};
const float SLOT_C = 0.55, SLOT_R = 1.05;      // stadium: 3.2 x 2.1 mm
const float BODY = 0.8;                        // the LED body covers the slot's back for |x| < BODY
const float CHIP = 0.35, DIE_Z = 0.06;
const vec3 PAD = vec3(0.7, 0.61, 0.0);          // gold pads, as KiCad's 3D model colours them: they soak up blue
const float FLOOR_AREA = ${(2 * G / NX) ** 2};  // one grid cell on the LED body, mm^2
const float VOXEL = ${VOXEL};
bool inSlot(vec2 p){ return length(vec2(max(abs(p.x) - SLOT_C, 0.0), p.y)) < SLOT_R; }
// nearest crossing of the stadium outline along p + t d, t > 0; 1e9 if none
float slotHit(vec2 p, vec2 d){
  float best = 1e9;
  if (abs(d.y) > 1e-7) for (int i = 0; i < 2; i++) {
    float t = ((i == 0 ? SLOT_R : -SLOT_R) - p.y) / d.y;
    if (t > 1e-5 && t < best && abs(p.x + t * d.x) <= SLOT_C) best = t;
  }
  float a = dot(d, d);
  if (a > 1e-12) for (int i = 0; i < 2; i++) {
    float cx = i == 0 ? SLOT_C : -SLOT_C;
    vec2 q = p - vec2(cx, 0.0);
    float b = dot(q, d), c = dot(q, q) - SLOT_R * SLOT_R, disc = b * b - a * c;
    if (disc > 0.0) {
      float s = sqrt(disc);
      for (int k = 0; k < 2; k++) {
        float t = (-b + (k == 0 ? -s : s)) / a;
        float x = p.x + t * d.x;
        if (t > 1e-5 && t < best && (i == 0 ? x >= SLOT_C : x <= -SLOT_C)) best = t;
      }
    }
  }
  return best;
}`;

const VS_QUAD = `#version 300 es
void main(){ vec2 p = vec2(gl_VertexID & 1, gl_VertexID >> 1) * 4.0 - 1.0; gl_Position = vec4(p, 0, 1); }`;

// One step of every photon: from where it last scattered to where it next
// does. The alpha of its position says what it is doing: 0 spent (a new one
// starts at the die), 1 scattering in the laminate, 2 landed on the LED body.
const FS_STEP = `#version 300 es
precision highp float; precision highp int; precision highp sampler2D;
uniform sampler2D uPos, uW;
uniform uint uFrame;
uniform float uSs, uRing, uCu;
uniform vec3 uSa;
layout(location=0) out vec4 oPos;
layout(location=1) out vec4 oW;
${GEOMETRY}
uint st;
float rnd(){ st = st * 747796405u + 2891336453u; uint w = ((st >> ((st >> 28u) + 4u)) ^ st) * 277803737u; w = (w >> 22u) ^ w; return (float(w >> 8) + 0.5) / 16777216.0; }
uint hash(uint x){ x ^= x >> 16; x *= 0x7feb352du; x ^= x >> 15; x *= 0x846ca68bu; x ^= x >> 16; return x; }
vec3 cosHemi(){ float u = rnd(), v = rnd() * 6.2831853, r = sqrt(u); return vec3(r * cos(v), r * sin(v), sqrt(1.0 - u)); }
void main(){
  ivec2 px = ivec2(gl_FragCoord.xy);
  st = hash(uint(px.x) + 4096u * uint(px.y) + hash(uFrame) * 7919u);
  vec4 s0 = texelFetch(uPos, px, 0), s1 = texelFetch(uW, px, 0);
  vec3 p = s0.xyz, w = s1.rgb, d;
  bool air = false; float spawned = 0.0;
  if (s0.w < 0.5) {                      // emit from the die: half up the slot, half down onto the LED body
    p = vec3((rnd() - 0.5) * CHIP, (rnd() - 0.5) * CHIP, DIE_Z);
    d = cosHemi(); if (rnd() < 0.5) d.z = -d.z;
    w = vec3(1.0); air = true; spawned = 1.0;
  } else if (s0.w > 1.5) {               // off the LED body, which is white
    d = cosHemi(); w *= 0.8; air = true;
  } else {                               // isotropic scatter
    float z = 1.0 - 2.0 * rnd(), a = rnd() * 6.2831853, r = sqrt(max(0.0, 1.0 - z * z));
    d = vec3(r * cos(a), r * sin(a), z);
  }
  float state = 0.0;
  for (int i = 0; i < 12; i++) {
    float tz = d.z > 0.0 ? (H - p.z) / d.z : (d.z < 0.0 ? -p.z / d.z : 1e9);
    float ts = slotHit(p.xy, d.xy);
    if (air) {
      if (tz < ts) {
        if (d.z > 0.0) break;            // out of the front of the slot
        p += d * tz;
        if (abs(p.x) > BODY) break;      // out of the back, past the LED body
        p.z = 1e-4; state = 2.0; break;
      }
      p += d * (ts + 1e-4); air = false;
    } else {
      float s = -log(rnd()) / uSs;
      float t = min(s, min(tz, ts));
      w *= exp(-uSa * t);
      if (s <= tz && s <= ts) { p += d * s; state = 1.0; break; }
      if (ts < tz) { p += d * (ts + 1e-4); air = true; continue; }
      p += d * tz;
      float r = length(p.xy);
      if (d.z > 0.0) {                   // front face
        if (r < uRing) break;            // bare laminate: out it goes
        d.z = -d.z; w *= uCu; p.z = H - 1e-4;
      } else if (abs(p.x) < 0.8 && abs(p.y) > 1.3 && abs(p.y) < 2.3) {
        d.z = -d.z; w *= PAD; p.z = 1e-4;   // back face, one of the LED's two pads
      } else if (r < uRing + 0.2) {      // back face, white mask over bare laminate
        d = cosHemi(); w *= 0.85; p.z = 1e-4;
      } else {                           // back face, copper
        d.z = -d.z; w *= uCu; p.z = 1e-4;
      }
    }
  }
  if (max(w.r, max(w.g, w.b)) < 1e-3 || dot(p.xy, p.xy) > 144.0) state = 0.0;
  oPos = vec4(p, state);
  oW = vec4(w, spawned);
}`;

// Each photon adds what it carries to the grid cell it is in. Light on the
// LED body goes in the alpha of the bottom layer. The first 64 texels' alpha
// counts photons emitted; no light can land there.
const VS_DEPOSIT = `#version 300 es
precision highp float; precision highp int; precision highp sampler2D;
uniform sampler2D uPos, uW;
uniform int uSide, uCount;
uniform float uSs;
out vec4 vColor;
${GEOMETRY}
void main(){
  int id = gl_VertexID; bool counter = id >= uCount; if (counter) id -= uCount;
  ivec2 px = ivec2(id % uSide, id / uSide);
  vec4 s0 = texelFetch(uPos, px, 0), s1 = texelFetch(uW, px, 0);
  gl_PointSize = 1.0; gl_Position = vec4(2.0, 2.0, 2.0, 1.0); vColor = vec4(0.0);
  if (counter) {
    if (s1.a > 0.5) { gl_Position = vec4((vec2(float(id % 64) + 0.5, 0.5) / float(${ATLAS})) * 2.0 - 1.0, 0.0, 1.0); vColor = vec4(0.0, 0.0, 0.0, 1.0); }
    return;
  }
  if (s0.w < 0.5) return;
  vec3 v = vec3((s0.xy + G) / (2.0 * G), s0.z / H) * vec3(${NX}.0, ${NX}.0, ${NZ}.0);
  if (any(lessThan(v, vec3(0.0))) || any(greaterThanEqual(v, vec3(${NX}.0, ${NX}.0, ${NZ}.0)))) return;
  ivec3 c = ivec3(v);
  vec2 texel = vec2(c.xy) + vec2(c.z % ${TILES}, c.z / ${TILES}) * ${NX}.0 + 0.5;
  gl_Position = vec4(texel / float(${ATLAS}) * 2.0 - 1.0, 0.0, 1.0);
  vColor = s0.w > 1.5 ? vec4(0.0, 0.0, 0.0, s1.b) : vec4(s1.rgb / uSs, 0.0);
}`;
const FS_DEPOSIT = `#version 300 es
precision highp float; in vec4 vColor; out vec4 o; void main(){ o = vColor; }`;

// The sums, per photon emitted, one layer of the 3D texture at a time: rgb is
// fluence per mm^3 of laminate, alpha the light landing per mm^2 of LED body.
const FS_RESOLVE = `#version 300 es
precision highp float; precision highp sampler2D;
uniform sampler2D uAtlas; uniform int uLayer; out vec4 o;
${GEOMETRY}
void main(){
  float n = 0.0; for (int i = 0; i < 64; i++) n += texelFetch(uAtlas, ivec2(i, 0), 0).a;   // spread out: one float32 stops counting at 2^24
  n = max(n, 1.0);
  ivec2 t = ivec2(gl_FragCoord.xy) + ivec2(uLayer % ${TILES}, uLayer / ${TILES}) * ${NX};
  vec4 sum = texelFetch(uAtlas, t, 0);
  o = vec4(sum.rgb / (n * VOXEL), sum.a / (n * FLOOR_AREA));
}`;

// What the display shader needs to read the grid; see index.html.
export const SAMPLE = `
// fluence in the laminate at p
vec3 fluence(sampler3D grid, vec3 p){ return texture(grid, vec3((p.xy + G) / (2.0 * G), p.z / H)).rgb; }
// blue light landing on the LED body at p.xy
float onBody(sampler3D grid, vec2 p){ return texture(grid, vec3((p + G) / (2.0 * G), 0.5 / ${NZ}.0)).a; }
`;

export function createGlow(renderer) {
  const gl = renderer.getContext();
  if (!(gl instanceof WebGL2RenderingContext)) return null;
  for (const name of ['EXT_color_buffer_float', 'EXT_float_blend'])
    if (!gl.getExtension(name)) return null;

  function shader(type, source) {
    const s = gl.createShader(type);
    gl.shaderSource(s, source);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
    return s;
  }
  function program(vs, fs) {
    const p = gl.createProgram();
    gl.attachShader(p, shader(gl.VERTEX_SHADER, vs));
    gl.attachShader(p, shader(gl.FRAGMENT_SHADER, fs));
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
    const u = {};
    for (let i = 0, n = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i < n; i++) {
      const name = gl.getActiveUniform(p, i).name;
      u[name] = gl.getUniformLocation(p, name);
    }
    return { p, u };
  }
  function texture2d(w, h) {
    const t = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, t);
    gl.texStorage2D(gl.TEXTURE_2D, 1, gl.RGBA32F, w, h);
    for (const k of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, k, gl.NEAREST);
    for (const k of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, k, gl.CLAMP_TO_EDGE);
    return t;
  }
  function bind(unit, target, texture, location) {
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(target, texture);
    gl.uniform1i(location, unit);
  }

  const step = program(VS_QUAD, FS_STEP), deposit = program(VS_DEPOSIT, FS_DEPOSIT),
        resolve = program(VS_QUAD, FS_RESOLVE);
  const vao = gl.createVertexArray();
  const atlas = texture2d(ATLAS, ATLAS), atlasFbo = gl.createFramebuffer();
  gl.bindFramebuffer(gl.FRAMEBUFFER, atlasFbo);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, atlas, 0);

  const grid = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_3D, grid);
  gl.texStorage3D(gl.TEXTURE_3D, 1, gl.RGBA16F, NX, NX, NZ);
  for (const k of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_3D, k, gl.LINEAR);
  for (const k of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T, gl.TEXTURE_WRAP_R]) gl.texParameteri(gl.TEXTURE_3D, k, gl.CLAMP_TO_EDGE);
  const gridFbo = gl.createFramebuffer();

  const photons = [0, 1].map(() => {
    const pos = texture2d(SIDE, SIDE), w = texture2d(SIDE, SIDE), fbo = gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, pos, 0);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT1, gl.TEXTURE_2D, w, 0);
    gl.drawBuffers([gl.COLOR_ATTACHMENT0, gl.COLOR_ATTACHMENT1]);
    return { pos, w, fbo };
  });

  const params = { scatter: 1.5, absorb: [0.04, 0.05, 0.12], ring: 2.5, copper: 0.5 };
  let done = 0, frameNo = 0, stale = true;

  function begin() {                 // three leaves its own state behind
    gl.bindVertexArray(vao);
    gl.disable(gl.DEPTH_TEST);
    gl.disable(gl.CULL_FACE);
    gl.disable(gl.SCISSOR_TEST);
    gl.disable(gl.STENCIL_TEST);
    gl.colorMask(true, true, true, true);
    gl.clearColor(0, 0, 0, 0);
  }
  function clear() {
    for (const s of photons) { gl.bindFramebuffer(gl.FRAMEBUFFER, s.fbo); gl.clear(gl.COLOR_BUFFER_BIT); }
    gl.bindFramebuffer(gl.FRAMEBUFFER, atlasFbo);
    gl.clear(gl.COLOR_BUFFER_BIT);
  }
  function walk() {
    const [from, to] = photons;
    frameNo++;
    gl.disable(gl.BLEND);
    gl.bindFramebuffer(gl.FRAMEBUFFER, to.fbo);
    gl.viewport(0, 0, SIDE, SIDE);
    gl.useProgram(step.p);
    bind(0, gl.TEXTURE_2D, from.pos, step.u.uPos);
    bind(1, gl.TEXTURE_2D, from.w, step.u.uW);
    gl.uniform1ui(step.u.uFrame, frameNo);
    gl.uniform1f(step.u.uSs, params.scatter);
    gl.uniform3fv(step.u.uSa, params.absorb);
    gl.uniform1f(step.u.uRing, params.ring);
    gl.uniform1f(step.u.uCu, params.copper);
    gl.drawArrays(gl.TRIANGLES, 0, 3);

    gl.bindFramebuffer(gl.FRAMEBUFFER, atlasFbo);
    gl.viewport(0, 0, ATLAS, ATLAS);
    gl.enable(gl.BLEND);
    gl.blendEquation(gl.FUNC_ADD);
    gl.blendFunc(gl.ONE, gl.ONE);
    gl.useProgram(deposit.p);
    bind(0, gl.TEXTURE_2D, to.pos, deposit.u.uPos);
    bind(1, gl.TEXTURE_2D, to.w, deposit.u.uW);
    gl.uniform1i(deposit.u.uSide, SIDE);
    gl.uniform1i(deposit.u.uCount, SIDE * SIDE);
    gl.uniform1f(deposit.u.uSs, params.scatter);
    gl.drawArrays(gl.POINTS, 0, 2 * SIDE * SIDE);
    gl.disable(gl.BLEND);
    photons.reverse();
  }
  function toGrid() {
    gl.bindFramebuffer(gl.FRAMEBUFFER, gridFbo);
    gl.viewport(0, 0, NX, NX);
    gl.useProgram(resolve.p);
    bind(0, gl.TEXTURE_2D, atlas, resolve.u.uAtlas);
    for (let z = 0; z < NZ; z++) {
      gl.framebufferTextureLayer(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, grid, 0, z);
      gl.uniform1i(resolve.u.uLayer, z);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    }
  }

  return {
    grid,                            // the WebGL 3D texture
    params,
    /** Call after changing params: the light is worked out afresh. */
    restart() { stale = true; },
    /** Call once a frame, before three renders. True while still refining. */
    update() {
      if (!stale && done >= STEPS_TOTAL) return false;
      begin();
      if (stale) { clear(); done = 0; stale = false; }
      for (let i = 0; i < STEPS_PER_FRAME; i++) walk();
      done += STEPS_PER_FRAME;
      toGrid();
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      renderer.resetState();
      return true;
    },
  };
}
