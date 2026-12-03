/* Home page centerpiece: a PDF page in 3D. A beam scans it and each element
   lifts off with its label. One ray-traced WebGL shader, drawn in big pixels
   with ordered dithering. No dependency. Drag to turn it, click to scan again. */
(() => {
  const canvas = document.querySelector("#page3d")
  if (!canvas) return
  const image = new URL("../images/page3d.png", document.currentScript.src)
  const fallBack = () => (canvas.style.background = `url(${image}) center / contain no-repeat`)
  const gl = canvas.getContext("webgl")
  if (!gl) return fallBack()

  const FRAME_MS = 1000 / 30
  const LOOP_S = 10
  const YAW = 0.5
  const PITCH = 0.2
  // Colors are the app's (frontend/src/shared/elementColors.ts).
  // at: center x, center y, half width, half height, on a 1.5 x 2 page.
  // lift grows down the page, so that no element hides the label of the next.
  const ELEMENTS = [
    { label: "title", color: "#EF4444", at: [0, 0.79, 0.62, 0.11], lift: 0.16 },
    { label: "text", color: "#3B82F6", at: [0, 0.5, 0.62, 0.13], lift: 0.27 },
    { label: "picture", color: "#22C55E", at: [-0.325, 0.06, 0.295, 0.26], lift: 0.38 },
    { label: "list", color: "#06B6D4", at: [0.325, 0.06, 0.295, 0.26], lift: 0.46 },
    { label: "formula", color: "#EC4899", at: [0, -0.32, 0.62, 0.07], lift: 0.56 },
    { label: "table", color: "#8B5CF6", at: [0, -0.68, 0.62, 0.24], lift: 0.68 },
  ]
  const N = ELEMENTS.length

  // The printed page (left three quarters) and the labels (right quarter), laid
  // out on 1024 units and drawn at half size: no mipmaps, so no seams at the edges.
  function print() {
    const sheet = document.createElement("canvas")
    sheet.width = sheet.height = 512
    const c = sheet.getContext("2d")
    c.scale(0.5, 0.5)
    const box = ([x, y, w, h]) => [(x - w + 0.75) * 512, (1 - y - h) * 512, w * 1024, h * 1024]
    c.fillStyle = "#fffdf8"
    c.fillRect(0, 0, 1024, 1024)
    const lines = (x, y, w, count, step, last = 0.6) => {
      c.fillStyle = "#77777f"
      for (let i = 0; i < count; i++) c.fillRect(x, y + i * step, i === count - 1 ? w * last : w, 11)
    }

    let [x, y, w, h] = box(ELEMENTS[0].at)
    c.fillStyle = "#18181b"
    c.font = "800 78px Inter, Helvetica, Arial, sans-serif"
    c.textBaseline = "middle"
    c.fillText("Report", x + 24, y + h / 2 + 4, w - 48)

    ;[x, y, w, h] = box(ELEMENTS[1].at)
    lines(x + 24, y + 24, w - 48, 4, 26)

    ;[x, y, w, h] = box(ELEMENTS[2].at)
    c.fillStyle = "#e8f7ee"
    c.fillRect(x, y, w, h)
    ;[0.3, 0.48, 0.4, 0.66, 0.8].forEach((v, i) => {
      c.fillStyle = i === 4 ? "#f97316" : "#3f3f46"
      c.fillRect(x + 32 + i * 50, y + h - 28 - v * 200, 34, v * 200)
    })

    ;[x, y, w, h] = box(ELEMENTS[3].at)
    for (let i = 0; i < 5; i++) {
      c.fillStyle = "#18181b"
      c.fillRect(x + 24, y + 26 + i * 47, 18, 18)
      lines(x + 60, y + 30 + i * 47, w - 84, 1, 0, [1, 0.7, 0.9, 0.6, 0.8][i])
    }

    ;[x, y, w, h] = box(ELEMENTS[4].at)
    c.fillStyle = "#18181b"
    c.font = "italic 700 50px Georgia, 'Times New Roman', serif"
    c.fillText("y = a x² + b", x + 24, y + h / 2 + 2)

    ;[x, y, w, h] = box(ELEMENTS[5].at)
    c.fillStyle = "#3f3f46"
    c.fillRect(x + 20, y + 20, w - 40, 44)
    for (let row = 0; row < 5; row++) {
      for (let col = 0; col < 4; col++) {
        c.fillStyle = row ? "#77777f" : "#ffffff"
        c.fillRect(x + 36 + col * 148, y + 36 + row * 41, col ? 62 : 96, 12)
      }
      if (row) c.fillRect(x + 20, y + 62 + row * 41, w - 40, 3)
    }

    c.textAlign = "center"
    c.font = "700 46px 'IBM Plex Mono', Menlo, Consolas, monospace"
    ELEMENTS.forEach(({ label, color }, i) => {
      c.fillStyle = color
      c.fillRect(768, i * 64, 256, 64)
      c.fillStyle = "#ffffff"
      c.fillText(label, 896, i * 64 + 34, 236)
    })
    return sheet
  }

  const vertex = "attribute vec2 p; void main() { gl_Position = vec4(p, 0., 1.); }"
  const fragment = `
precision highp float;
uniform vec2 size, turn;
uniform float beam, dark;
uniform vec4 at[${N}];
uniform vec3 tint[${N}];
uniform float lift[${N}], up[${N}];
uniform sampler2D sheet;

const vec2 PAGE = vec2(.75, 1.);
const vec2 TAG = vec2(.24, .06);
mat2 rot(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }
float bayer2(vec2 a) { a = floor(a); return fract(a.x / 2. + a.y * a.y * .75); }
float bayer(vec2 a) { return bayer2(a * .25) * .0625 + bayer2(a * .5) * .25 + bayer2(a); }

// Distance along the ray to a box, 1e3 on a miss. n: the face it enters by.
float hitBox(vec3 ro, vec3 rd, vec3 b, out vec3 n) {
  vec3 m = 1. / rd, k = abs(m) * b, a = -m * ro - k, z = -m * ro + k;
  float near = max(max(a.x, a.y), a.z), far = min(min(z.x, z.y), z.z);
  n = -sign(rd) * step(a.yzx, a.xyz) * step(a.zxy, a.xyz);
  return near > far || near < 0. ? 1e3 : near;
}
vec3 ink(vec2 q) { return texture2D(sheet, vec2((q.x + .75) * .5, q.y * .5 + .5)).rgb; }

void main() {
  vec2 uv = (2. * gl_FragCoord.xy - size) / size.y;
  if (size.x < size.y * 1.1) uv *= size.y * 1.1 / size.x;
  vec3 ro = vec3(0., 0., 7.), rd = normalize(vec3(uv, -5.2));
  mat2 rx = rot(turn.y), ry = rot(turn.x);
  ro.yz = rx * ro.yz; rd.yz = rx * rd.yz;
  ro.xz = ry * ro.xz; rd.xz = ry * rd.xz;
  rd += vec3(1e-5);
  ro += vec3(-.02, .03, .22); // turn around the middle of the opened page

  float grain = bayer(gl_FragCoord.xy), t = 1e3, d;
  vec3 c = vec3(0.), n;
  vec3 light = normalize(vec3(-.35, .55, 1.));

  // The page, and two more under it.
  for (int i = 0; i < 3; i++) {
    float f = float(i);
    vec3 o = ro - vec3(.035 * f, -.03 * f, -.07 * f);
    d = hitBox(o, rd, vec3(PAGE, .012), n);
    if (d >= t) continue;
    t = d;
    vec3 p = o + rd * d;
    c = vec3(1., .99, .97);
    vec2 edge = PAGE - abs(p.xy);
    if (abs(n.z) < .5) c = vec3(.45);
    else if (min(edge.x, edge.y) < .011) c = mix(vec3(.1), vec3(.62), dark);
    else if (i == 0 && n.z > 0.) {
      c = ink(p.xy);
      for (int j = 0; j < ${N}; j++) {
        vec2 q = p.xy - at[j].xy, e = at[j].zw - abs(q);
        if (min(e.x, e.y) > 0. && up[j] > .01) {
          // What is left on the page once the element has gone.
          c = mix(c, vec3(1., .99, .97), .9);
          bool dash = fract((q.x + q.y) * 9.) < .55;
          if (min(e.x, e.y) < .014 && dash) c = tint[j];
        }
      }
      for (int j = 0; j < ${N}; j++) {
        // Dithered shadow of the elements above.
        float z = up[j] * lift[j];
        vec2 e = at[j].zw - abs(p.xy + light.xy / light.z * z - at[j].xy);
        if (z > .02 && min(e.x, e.y) > 0. && grain < .42) c = min(c, vec3(.66, .66, .72));
      }
      float glow = p.y - beam;
      if (abs(glow) < .012) c = vec3(1., .42, .05);
      else if (glow > 0. && glow < .30 && grain > glow / .30 + .25) c = mix(c, vec3(1., .62, .25), .75);
    } else if (i > 0 && grain < .2) c *= .86;
  }

  for (int i = 0; i < ${N}; i++) {
    if (up[i] < .01) continue;
    vec3 o = ro - vec3(at[i].xy, .02 + up[i] * lift[i]);
    d = hitBox(o, rd, vec3(at[i].zw, .016), n);
    if (d < t) {
      t = d;
      vec2 q = (o + rd * d).xy, e = at[i].zw - abs(q);
      if (abs(n.z) < .5) c = tint[i] * .62;
      else if (n.z < 0.) c = grain < .5 ? tint[i] : tint[i] * .8;
      else {
        c = ink(q + at[i].xy);
        c = mix(c, tint[i], .07);
        if (min(e.x, e.y) < .022) c = tint[i];
      }
    }
    // Its label, on top of its right corner: the print starts on the left.
    o -= vec3(at[i].z - TAG.x, at[i].w + TAG.y, 0.);
    d = hitBox(o, rd, vec3(TAG, .016), n);
    if (d < t && up[i] > .6) {
      t = d;
      vec2 q = (o + rd * d).xy / TAG * .5 + .5;
      q = clamp(q, .06, .94);
      c = tint[i] * (abs(n.z) < .5 ? .62 : 1.);
      if (n.z > 0.) c = texture2D(sheet, vec2(.75 + q.x * .25, 1. - (float(i) + 1. - q.y) / 16.)).rgb;
    }
  }
  gl_FragColor = t < 1e2 ? vec4(c, 1.) : vec4(0.);
}`

  const program = gl.createProgram()
  for (const [type, source] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
    const shader = gl.createShader(type)
    gl.shaderSource(shader, source)
    gl.compileShader(shader)
    gl.attachShader(program, shader)
  }
  gl.bindAttribLocation(program, 0, "p")
  gl.linkProgram(program)
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    gl.getAttachedShaders(program).forEach((s) => console.error(gl.getShaderInfoLog(s)))
    return fallBack()
  }
  gl.useProgram(program)
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer())
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW)
  gl.enableVertexAttribArray(0)
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0)
  const at = (name) => gl.getUniformLocation(program, name)
  const uniform = { size: at("size"), turn: at("turn"), beam: at("beam"), dark: at("dark"), up: at("up") }
  const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
  gl.uniform4fv(at("at"), ELEMENTS.flatMap((e) => e.at))
  gl.uniform3fv(at("tint"), ELEMENTS.flatMap((e) => rgb(e.color)))
  gl.uniform1fv(at("lift"), ELEMENTS.map((e) => e.lift))

  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture())
  gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true)
  function upload() {
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, print())
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR)
  }
  upload()

  const still = matchMedia("(prefers-reduced-motion: reduce)")
  let visible = true
  let running = false
  let last = 0
  let clock = 0
  let spin = 0
  let velocity = 0
  let tilt = 0
  let drag = null

  // The beam goes down the page from 0.5 s to 3.5 s.
  const beamAt = (s) => 1.1 - ((s - 0.5) / 3) * 2.2
  function raised(i, s) {
    const start = 0.5 + ((1.1 - ELEMENTS[i].at[1]) / 2.2) * 3
    const x = Math.min(Math.max((s - start) / 0.55, 0), 1) - 1
    const out = 1 + 2.7 * x ** 3 + 1.7 * x ** 2 // overshoots a little, then settles
    const back = Math.min(Math.max((s - 8.6 - i * 0.08) / 0.5, 0), 1)
    return out * (1 - back * back * (3 - 2 * back))
  }

  function draw() {
    const ratio = devicePixelRatio || 1
    const pixel = Math.floor(Math.max(1, 1.5 * ratio)) / ratio // CSS pixels per drawn pixel
    const width = Math.round(canvas.clientWidth / pixel)
    const height = Math.round(canvas.clientHeight / pixel)
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width
      canvas.height = height
    }
    const s = still.matches ? 6 : clock % LOOP_S
    const sway = still.matches ? 0 : Math.sin(clock * 0.6) * 0.16
    gl.viewport(0, 0, width, height)
    gl.uniform2f(uniform.size, width, height)
    gl.uniform2f(uniform.turn, YAW + spin + sway, PITCH + tilt)
    gl.uniform1f(uniform.beam, beamAt(s))
    gl.uniform1f(uniform.dark, document.body.dataset.mdColorScheme === "slate" ? 1 : 0)
    gl.uniform1fv(uniform.up, ELEMENTS.map((_, i) => raised(i, s)))
    gl.drawArrays(gl.TRIANGLES, 0, 3)
  }

  function frame(now) {
    running = visible && !still.matches
    if (!running) return
    requestAnimationFrame(frame)
    if (now - last < FRAME_MS - 2) return
    clock += Math.min(now - last, 100) / 1000
    last = now
    if (!drag) {
      spin += velocity
      velocity *= 0.94
      // Settle back to the nearest front view.
      spin += (Math.round(spin / (2 * Math.PI)) * 2 * Math.PI - spin) * 0.03
      tilt *= 0.95
    }
    draw()
  }
  function play() {
    draw()
    if (running || still.matches) return
    running = true
    requestAnimationFrame(frame)
  }

  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting
    if (visible) play()
  }).observe(canvas)
  new ResizeObserver(draw).observe(canvas)
  new MutationObserver(draw).observe(document.body, { attributeFilter: ["data-md-color-scheme"] })
  still.addEventListener("change", play)
  document.fonts.load("700 46px 'IBM Plex Mono'").then(() => {
    upload()
    draw()
  })

  canvas.addEventListener("pointerdown", (event) => {
    canvas.setPointerCapture(event.pointerId)
    drag = { x: event.clientX, y: event.clientY, moved: 0 }
  })
  canvas.addEventListener("pointermove", (event) => {
    if (!drag) return
    const dx = event.clientX - drag.x
    const dy = event.clientY - drag.y
    velocity = dx * 0.01
    spin += velocity
    tilt = Math.max(-0.7, Math.min(0.7, tilt + dy * 0.006))
    drag = { x: event.clientX, y: event.clientY, moved: drag.moved + Math.abs(dx) + Math.abs(dy) }
    if (still.matches) draw()
  })
  canvas.addEventListener("pointerup", () => {
    if (drag && drag.moved < 5) clock = 0.3
    drag = null
  })
  canvas.addEventListener("pointercancel", () => (drag = null))

  play()
})()
