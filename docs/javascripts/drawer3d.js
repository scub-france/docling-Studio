/* MCP illustration: an archive drawer. A question comes in, the agent goes
   through the tabs, two pages come out with the passage highlighted, and the
   answer gives their numbers. Drawn by scene3d.js. */
(() => {
  const PAGES = 12
  const CITED = [3, 8] // pages 4 and 9

  // The texture, laid out on 1024 units and drawn at half size.
  function print() {
    const sheet = document.createElement("canvas")
    sheet.width = sheet.height = 512
    const c = sheet.getContext("2d")
    c.scale(0.5, 0.5)
    c.fillStyle = "#fffdf8"
    c.fillRect(0, 0, 1024, 1024)
    c.textBaseline = "middle"

    // A page: 512 x 496.
    c.fillStyle = "#18181b"
    c.fillRect(40, 44, 230, 26)
    c.fillStyle = "#77777f"
    for (let i = 0; i < 9; i++) c.fillRect(40, 108 + i * 40, i % 4 === 3 ? 250 : 432, 13)

    const mono = (px) => `700 ${px}px 'IBM Plex Mono', Menlo, Consolas, monospace`
    const sans = (px) => `700 ${px}px Inter, Helvetica, Arial, sans-serif`
    c.textAlign = "center"

    // The tabs: 128 x 64 each, 8 per row, from y = 512.
    c.font = mono(50)
    for (let i = 0; i < PAGES; i++) {
      const x = (i % 8) * 128
      const y = 512 + Math.floor(i / 8) * 64
      c.fillStyle = CITED.includes(i) ? "#f97316" : "#e4e4e7"
      c.fillRect(x, y, 128, 64)
      c.fillStyle = CITED.includes(i) ? "#ffffff" : "#18181b"
      c.fillText(i + 1, x + 64, y + 35)
    }

    // The plate on the drawer: 256 x 96 at (0, 704).
    c.fillStyle = "#18181b"
    c.font = mono(72)
    c.fillText("MCP", 128, 756)

    // The question, 512 x 160 at (512, 0), and the answer, 512 x 256 at (512, 192).
    c.font = sans(62)
    c.fillText("Growth?", 768, 84)
    c.font = sans(120)
    c.fillText("+42%", 768, 284)
    c.fillStyle = "#c2410c"
    c.font = mono(50)
    c.fillText("p. 4, p. 9", 768, 390)
    return sheet
  }

  const fragment = `
uniform float up[${PAGES}];
uniform float marker, question, answer;

const vec3 INK = vec3(.08);
const vec3 ORANGE = vec3(.976, .451, .086);
const vec3 SHEET = vec3(.64, .62, .014);
const vec3 TAB = vec3(.12, .06, .014);

vec3 print_(vec2 px) { return texture2D(sheet, vec2(px.x, 1024. - px.y) / 1024.).rgb; }

// Closest hit so far, and its color.
float t = 1e3;
vec3 color = vec3(0.);
float grain;

bool hit(vec3 o, vec3 rd, vec3 b, out vec3 p, out vec3 n) {
  float d = hitBox(o, rd, b, n);
  if (d >= t) return false;
  t = d;
  p = o + rd * d;
  return true;
}
float edge(vec3 p, vec3 b, vec3 n) {
  vec3 e = b - abs(p) + abs(n) * 9.;
  return min(e.x, min(e.y, e.z));
}
// A painted metal panel with inked edges.
bool panel(vec3 o, vec3 rd, vec3 b, vec3 paint) {
  vec3 p, n;
  if (!hit(o, rd, b, p, n)) return false;
  float light = n.y > .5 ? 1.1 : abs(n.z) > .5 ? .96 : .66;
  color = paint * (light + (grain < .5 ? .05 : -.05));
  if (edge(p, b, n) < .016) color = mix(INK, vec3(.25, .10, .02), dark);
  return true;
}

// A speech bubble, flat on the screen. px: its top left corner in the sheet.
void bubble(vec2 uv, vec2 center, vec2 b, float open, vec2 px, vec2 size_, float tail, inout vec4 c) {
  if (open < .05) return;
  vec2 tip = center + vec2(tail, -b.y);
  for (int k = 0; k < 2; k++) {
    vec2 q = (uv - tip - (k == 0 ? vec2(.028, -.028) : vec2(0.))) / open + tip - center;
    vec2 e = b - abs(q);
    vec2 w = q - vec2(tail, -b.y);
    bool body = min(e.x, e.y) > 0. && max(e.x, e.y) > .02 && e.x + e.y > .04;
    bool point = w.y <= .02 && w.y > -.13 && abs(w.x) < (.13 + w.y) * .55;
    if (!body && !point) continue;
    c = vec4(INK, 1.);
    if (k == 0) continue;
    bool inBody = min(e.x, e.y) > .018 && e.x + e.y > .065;
    bool inPoint = w.y <= .02 && w.y > -.09 && abs(w.x) < (.09 + w.y) * .55;
    if (inBody) c.rgb = print_(px + (vec2(q.x, -q.y) / b * .5 + .5) * size_);
    else if (inPoint) c.rgb = vec3(1., .99, .97);
  }
}

void main() {
  vec2 uv = screen();
  vec3 ro, rd, p, n;
  camera(uv + vec2(.16, 0.), 3.45, ro, rd); // to the left, next to the answer
  ro.y += .12;
  grain = bayer(gl_FragCoord.xy);

  // The drawer: bottom, sides, back, front, plate and handle.
  panel(ro - vec3(0., -.78, 0.), rd, vec3(.78, .03, 1.36), ORANGE * .55);
  panel(ro - vec3(-.78, -.46, 0.), rd, vec3(.03, .35, 1.36), ORANGE);
  panel(ro - vec3(.78, -.46, 0.), rd, vec3(.03, .35, 1.36), ORANGE);
  panel(ro - vec3(0., -.46, -1.36), rd, vec3(.81, .35, .03), ORANGE);
  panel(ro - vec3(0., -.42, 1.38), rd, vec3(.88, .44, .04), ORANGE);
  panel(ro - vec3(0., -.66, 1.47), rd, vec3(.24, .045, .06), vec3(.30));
  vec3 plate = vec3(.32, .12, .015);
  if (hit(ro - vec3(0., -.32, 1.43), rd, plate, p, n)) {
    color = n.z > .5 ? print_(vec2(0., 704.) + (vec2(p.x, -p.y) / plate.xy * .5 + .5) * vec2(256., 96.)) : INK;
    if (edge(p, plate, n) < .014) color = INK;
  }

  for (int i = 0; i < ${PAGES}; i++) {
    float f = float(i);
    vec3 o = ro - vec3(0., -.12 + up[i], 1.14 - f * .205);
    bool cited = i == ${CITED[0]} || i == ${CITED[1]};
    if (hit(o, rd, SHEET, p, n)) {
      color = vec3(1., .99, .97);
      if (n.z > .5) {
        color = print_((vec2(p.x, -p.y) / SHEET.xy * .5 + .5) * vec2(512., 496.));
        if (cited && abs(p.y - .20) < .105 && p.x > -.57 && p.x < mix(-.57, .57, marker)) color *= vec3(1., .66, .25);
      }
      // Darker down in the drawer.
      if (p.y + up[i] < .05 + grain * .35) color *= .80;
      if (edge(p, SHEET, n) < .012 || abs(n.z) < .5) color = mix(INK, vec3(.5), dark);
    }
    o -= vec3(-.46 + mod(f, 4.) * .305, SHEET.y + TAB.y, 0.);
    if (hit(o, rd, TAB, p, n)) {
      vec2 cell = vec2(mod(f, 8.) * 128., 512. + floor(f / 8.) * 64.);
      color = n.z > .5 ? print_(cell + (vec2(p.x, -p.y) / TAB.xy * .5 + .5) * vec2(128., 64.)) : vec3(.6);
      if (edge(p, TAB, n) < .010) color = mix(INK, vec3(.5), dark);
    }
  }

  vec4 c = t < 1e2 ? vec4(color, 1.) : vec4(0.);
  bubble(uv, vec2(-.74, .74), vec2(.34, .11), question, vec2(512., 0.), vec2(512., 160.), -.18, c);
  bubble(uv, vec2(.74, .68), vec2(.36, .18), answer, vec2(512., 192.), vec2(512., 256.), -.12, c);
  gl_FragColor = c;
}`

  const ramp = (s, from, seconds) => Math.min(Math.max((s - from) / seconds, 0), 1)
  const smooth = (x) => x * x * (3 - 2 * x)
  // Overshoots a little, then settles.
  const spring = (x) => 1 + 2.7 * (x - 1) ** 3 + 1.7 * (x - 1) ** 2

  scene3d({
    id: "drawer3d",
    fallback: "images/drawer3d.png",
    loop: 10,
    stillAt: 6.5,
    yaw: 0.55,
    pitch: 0.42,
    sheet: print,
    fragment,
    update(gl, at, s) {
      const close = 1 - smooth(ramp(s, 9, 0.6))
      const up = Array.from({ length: PAGES }, (_, i) => {
        // Going through the tabs, front to back.
        const flick = Math.sin(Math.PI * ramp(s, 1 + i * 0.12, 0.36)) * 0.13
        const turn = CITED.indexOf(i)
        return turn < 0 ? flick : flick + spring(ramp(s, 2.9 + turn * 0.5, 0.6)) * (0.62 + turn * 0.22) * close
      })
      gl.uniform1fv(at("up"), up)
      gl.uniform1f(at("marker"), smooth(ramp(s, 4, 0.8)) * close)
      gl.uniform1f(at("question"), spring(ramp(s, 0.3, 0.4)) * close)
      gl.uniform1f(at("answer"), spring(ramp(s, 4.9, 0.4)) * close)
    },
  })
})()
