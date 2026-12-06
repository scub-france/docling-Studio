/* Small engine shared by the site's 3D illustrations (page3d.js, drawer3d.js).
   A scene is one ray-traced WebGL fragment shader, drawn in big pixels with
   ordered dithering. No dependency. Drag to turn it, click to replay it.

   scene3d({
     id,        // id of the <canvas>; nothing happens on pages without it
     fallback,  // still image shown without WebGL, relative to docs/
     loop,      // seconds
     stillAt,   // the second shown when the visitor asked for reduced motion
     yaw, pitch,
     sheet,     // () => canvas, the texture
     fragment,  // GLSL after the prelude below
     setup,     // (gl, at) => set constant uniforms
     update,    // (gl, at, second) => set animated uniforms
   }) */
window.scene3d = (() => {
  const root = new URL("../", document.currentScript.src)
  const FRAME_MS = 1000 / 30

  const vertex = "attribute vec2 p; void main() { gl_Position = vec4(p, 0., 1.); }"
  const prelude = `
precision highp float;
uniform vec2 size, turn;
uniform float dark;
uniform sampler2D sheet;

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
// Screen position, about -1 to 1 on the shorter side.
vec2 screen() {
  vec2 uv = (2. * gl_FragCoord.xy - size) / size.y;
  return size.x < size.y * 1.1 ? uv * size.y * 1.1 / size.x : uv;
}
void camera(vec2 uv, float zoom, out vec3 ro, out vec3 rd) {
  ro = vec3(0., 0., 7.);
  rd = normalize(vec3(uv, -zoom));
  mat2 rx = rot(turn.y), ry = rot(turn.x);
  ro.yz = rx * ro.yz; rd.yz = rx * rd.yz;
  ro.xz = ry * ro.xz; rd.xz = ry * rd.xz;
  rd += vec3(1e-5);
}
`

  return function scene3d(scene) {
    const canvas = document.getElementById(scene.id)
    if (!canvas) return
    const fallBack = () => {
      canvas.style.background = `url(${new URL(scene.fallback, root)}) center / contain no-repeat`
    }
    const gl = canvas.getContext("webgl")
    if (!gl) return fallBack()

    const program = gl.createProgram()
    for (const [type, source] of [
      [gl.VERTEX_SHADER, vertex],
      [gl.FRAGMENT_SHADER, prelude + scene.fragment],
    ]) {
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

    const locations = {}
    const at = (name) => (locations[name] ??= gl.getUniformLocation(program, name))
    scene.setup?.(gl, at)

    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture())
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true)
    function upload() {
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, scene.sheet())
      // No mipmaps, so no seams at the edges of the boxes.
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

    function draw() {
      const ratio = devicePixelRatio || 1
      const pixel = Math.floor(Math.max(1, 1.5 * ratio)) / ratio // CSS pixels per drawn pixel
      const width = Math.round(canvas.clientWidth / pixel)
      const height = Math.round(canvas.clientHeight / pixel)
      if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width
        canvas.height = height
      }
      const sway = still.matches ? 0 : Math.sin(clock * 0.6) * 0.16
      gl.viewport(0, 0, width, height)
      gl.uniform2f(at("size"), width, height)
      gl.uniform2f(at("turn"), scene.yaw + spin + sway, scene.pitch + tilt)
      gl.uniform1f(at("dark"), document.body.dataset.mdColorScheme === "slate" ? 1 : 0)
      scene.update(gl, at, still.matches ? scene.stillAt : clock % scene.loop)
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
  }
})()
