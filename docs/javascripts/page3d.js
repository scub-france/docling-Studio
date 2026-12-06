/* Home page centerpiece: a PDF page in 3D. A beam scans it and each element
   lifts off with its label. Drawn by scene3d.js. */
(() => {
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

  const fragment = `
uniform float beam;
uniform vec4 at[${N}];
uniform vec3 tint[${N}];
uniform float lift[${N}], up[${N}];

const vec2 PAGE = vec2(.75, 1.);
const vec2 TAG = vec2(.24, .06);
vec3 ink(vec2 q) { return texture2D(sheet, vec2((q.x + .75) * .5, q.y * .5 + .5)).rgb; }

void main() {
  vec3 ro, rd;
  camera(screen(), 5.2, ro, rd);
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

  // The beam goes down the page from 0.5 s to 3.5 s.
  const beamAt = (s) => 1.1 - ((s - 0.5) / 3) * 2.2
  function raised(i, s) {
    const start = 0.5 + ((1.1 - ELEMENTS[i].at[1]) / 2.2) * 3
    const x = Math.min(Math.max((s - start) / 0.55, 0), 1) - 1
    const out = 1 + 2.7 * x ** 3 + 1.7 * x ** 2 // overshoots a little, then settles
    const back = Math.min(Math.max((s - 8.6 - i * 0.08) / 0.5, 0), 1)
    return out * (1 - back * back * (3 - 2 * back))
  }

  const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
  scene3d({
    id: "page3d",
    fallback: "images/page3d.png",
    loop: 10,
    stillAt: 6,
    yaw: 0.5,
    pitch: 0.2,
    sheet: print,
    fragment,
    setup(gl, at) {
      gl.uniform4fv(at("at"), ELEMENTS.flatMap((e) => e.at))
      gl.uniform3fv(at("tint"), ELEMENTS.flatMap((e) => rgb(e.color)))
      gl.uniform1fv(at("lift"), ELEMENTS.map((e) => e.lift))
    },
    update(gl, at, s) {
      gl.uniform1f(at("beam"), beamAt(s))
      gl.uniform1fv(at("up"), ELEMENTS.map((_, i) => raised(i, s)))
    },
  })
})()
