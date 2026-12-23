"""Record live moving browser and terminal MP4 demos against Zitadel OIDC + MCP.

Produces two continuous 1920x1080 30fps H.264 (yuv420p) videos against a real
running Docling Studio + Zitadel v2.65.0 Compose stack:
  1. `zitadel-browser-live.mp4` — uncut Playwright browser walkthrough:
     OIDC PKCE redirect -> Zitadel login -> Alice Admin header ->
     23-page sample PDF rendering & smooth scroll -> Settings ->
     MCP Server OAuth 2.1 + expanded Claude Desktop & Claude Code snippets ->
     Sign out.
  2. `zitadel-terminal-live.mp4` — continuous dark macOS-style terminal session
     executing live HTTP / PKCE / CLI / MCP RBAC commands against the running
     stack (never printing raw JWT signatures or Zitadel PATs).

Usage:
  uv run --with playwright python3 scripts/zitadel/record_live_videos.py \\
    --output-dir ./demo-videos --studio-url http://localhost:3080
"""

from __future__ import annotations

import argparse
import html
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

# Allow importing sibling verification helpers without installing a package.
_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from verify_live_zitadel import (
    DEFAULT_PASSWORD,
    DEFAULT_STUDIO_URL,
    MCP_INIT_BODY,
    _extract_claim_summary,
    _parse_mcp_response,
    decode_jwt_payload,
    http_request,
    pkce_login_zitadel,
    run_cli_check,
)

DEFAULT_CHROME_REL_PATH = (
    Path("Library")
    / "Caches"
    / "ms-playwright"
    / "chromium-1255"
    / "chrome-mac-arm64"
    / "Google Chrome for Testing.app"
    / "Contents"
    / "MacOS"
    / "Google Chrome for Testing"
)

VIEWPORT = {"width": 1920, "height": 1080}
# The IdP shown in the terminal banner; matches docker-compose.zitadel.yml.
ZITADEL_URL = (
    os.environ.get("ZITADEL_URL", "").strip()
    or f"http://zitadel.localhost:{os.environ.get('ZITADEL_PORT', '').strip() or '8085'}"
).rstrip("/")

# Injected into every page in the browser recording context so cursor glide
# and click ripples stay crisp and legible at 30fps without obscuring UI.
CURSOR_INIT_SCRIPT = r"""
(() => {
  const CURSOR_ID = "__docling_demo_cursor__";
  const STYLE_ID = "__docling_demo_cursor_style__";

  function ensureCursor() {
    if (!document.documentElement) return null;
    if (!document.getElementById(STYLE_ID)) {
      const style = document.createElement("style");
      style.id = STYLE_ID;
      style.textContent = `
        #${CURSOR_ID} {
          position: fixed;
          top: 0;
          left: 0;
          width: 28px;
          height: 28px;
          pointer-events: none;
          z-index: 2147483647;
          transform: translate3d(-100px, -100px, 0);
          filter: drop-shadow(0 2px 4px rgba(15, 23, 42, 0.45));
          transition: opacity 120ms ease;
        }
        .__docling_demo_ripple__ {
          position: fixed;
          width: 18px;
          height: 18px;
          margin-left: -9px;
          margin-top: -9px;
          border-radius: 999px;
          border: 3px solid #f97316;
          background: rgba(249, 115, 22, 0.22);
          pointer-events: none;
          z-index: 2147483646;
          transform: scale(0.35);
          opacity: 0.95;
          transition: transform 360ms cubic-bezier(0.22, 1, 0.36, 1), opacity 360ms ease-out;
        }
      `;
      (document.head || document.documentElement).appendChild(style);
    }

    let cursor = document.getElementById(CURSOR_ID);
    if (!cursor) {
      cursor = document.createElement("div");
      cursor.id = CURSOR_ID;
      cursor.innerHTML = `
        <svg width="28" height="28" viewBox="0 0 28 28" fill="none" xmlns="http://www.w3.org/2000/svg">
          <path
            d="M4.5 2.5L23.2 14.1L14.3 15.8L10.4 24.1L4.5 2.5Z"
            fill="#0f172a"
            stroke="#ffffff"
            stroke-width="2"
            stroke-linejoin="round"
          />
        </svg>
      `;
      document.documentElement.appendChild(cursor);
    }
    return cursor;
  }

  let lastX = -100;
  let lastY = -100;

  window.addEventListener(
    "mousemove",
    (ev) => {
      lastX = ev.clientX;
      lastY = ev.clientY;
      const el = ensureCursor();
      if (el) {
        el.style.transform = `translate3d(${lastX - 3}px, ${lastY - 2}px, 0)`;
      }
    },
    { passive: true, capture: true },
  );

  window.addEventListener(
    "mousedown",
    (ev) => {
      const x = ev.clientX || lastX;
      const y = ev.clientY || lastY;
      ensureCursor();
      const ripple = document.createElement("div");
      ripple.className = "__docling_demo_ripple__";
      ripple.style.left = `${x}px`;
      ripple.style.top = `${y}px`;
      document.documentElement.appendChild(ripple);
      requestAnimationFrame(() => {
        ripple.style.transform = "scale(2.8)";
        ripple.style.opacity = "0";
      });
      setTimeout(() => ripple.remove(), 420);
    },
    { passive: true, capture: true },
  );

  document.addEventListener("DOMContentLoaded", () => {
    const el = ensureCursor();
    if (el && lastX >= 0) {
      el.style.transform = `translate3d(${lastX - 3}px, ${lastY - 2}px, 0)`;
    }
  });
})();
"""

TERMINAL_HTML = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=1920, height=1080" />
    <style>
      :root {
        --bg: #070b14;
        --win: #0d1322;
        --bar: #161f33;
        --border: rgba(148, 163, 184, 0.22);
        --text: #e2e8f0;
        --muted: #64748b;
        --prompt-user: #38bdf8;
        --prompt-path: #fb923c;
        --cmd: #f8fafc;
        --green: #4ade80;
        --amber: #fbbf24;
        --red: #f87171;
        --cyan: #38bdf8;
        --purple: #c084fc;
        --dim: #94a3b8;
      }
      * {
        box-sizing: border-box;
        margin: 0;
        padding: 0;
      }
      html,
      body {
        width: 1920px;
        height: 1080px;
        overflow: hidden;
        background: radial-gradient(circle at 18% 12%, #172554 0%, #070b14 55%, #050810 100%);
        font-family: "JetBrains Mono", "SF Mono", "Menlo", "Monaco", monospace;
        display: flex;
        align-items: center;
        justify-content: center;
        padding: 40px 52px;
      }
      .window {
        width: 100%;
        height: 100%;
        background: var(--win);
        border: 1px solid var(--border);
        border-radius: 18px;
        box-shadow: 0 32px 90px rgba(0, 0, 0, 0.65);
        display: flex;
        flex-direction: column;
        overflow: hidden;
      }
      .titlebar {
        height: 52px;
        background: var(--bar);
        border-bottom: 1px solid var(--border);
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 0 22px;
        flex-shrink: 0;
      }
      .lights {
        display: flex;
        gap: 10px;
        align-items: center;
      }
      .dot {
        width: 14px;
        height: 14px;
        border-radius: 999px;
      }
      .dot.red { background: #ef4444; }
      .dot.yellow { background: #f59e0b; }
      .dot.green { background: #22c55e; }
      .title {
        color: #cbd5e1;
        font-size: 16px;
        font-weight: 600;
        letter-spacing: 0.01em;
      }
      .badge {
        font-size: 13px;
        font-weight: 600;
        color: #fdba74;
        background: rgba(249, 115, 22, 0.14);
        border: 1px solid rgba(249, 115, 22, 0.4);
        padding: 4px 12px;
        border-radius: 999px;
      }
      #screen {
        flex: 1;
        padding: 26px 32px 44px;
        overflow-y: auto;
        font-size: 20px;
        line-height: 1.48;
        color: var(--text);
        white-space: pre-wrap;
        word-break: break-word;
        scrollbar-width: none;
      }
      #screen::-webkit-scrollbar {
        display: none;
      }
      .line {
        min-height: 1.48em;
      }
      .prompt-user { color: var(--prompt-user); font-weight: 700; }
      .prompt-path { color: var(--prompt-path); font-weight: 700; }
      .prompt-sym { color: var(--muted); }
      .cmd-text { color: var(--cmd); font-weight: 600; }
      .c-green { color: var(--green); }
      .c-amber { color: var(--amber); }
      .c-red { color: var(--red); }
      .c-cyan { color: var(--cyan); }
      .c-purple { color: var(--purple); }
      .c-dim { color: var(--dim); }
      .c-bold { font-weight: 700; }
      .section-hdr {
        color: #38bdf8;
        font-weight: 700;
        margin-top: 10px;
      }
      .cursor {
        display: inline-block;
        width: 11px;
        height: 1.12em;
        vertical-align: -0.18em;
        background: #fb923c;
        margin-left: 2px;
        animation: blink 0.9s steps(1, end) infinite;
      }
      @keyframes blink {
        0%, 55% { opacity: 1; }
        56%, 100% { opacity: 0; }
      }
    </style>
  </head>
  <body>
    <div class="window">
      <div class="titlebar">
        <div class="lights">
          <span class="dot red"></span>
          <span class="dot yellow"></span>
          <span class="dot green"></span>
        </div>
        <div class="title">docling-studio &mdash; zsh &mdash; live Zitadel v2.65.0</div>
        <div class="badge">LIVE OIDC + MCP OAuth 2.1</div>
      </div>
      <div id="screen"></div>
    </div>
    <script>
      const screen = document.getElementById("screen");
      let activeCmdSpan = null;
      let activeCursor = null;

      function scrollBottom() {
        screen.scrollTop = screen.scrollHeight;
      }

      window.__term = {
        appendHtmlLine(htmlText, cls = "") {
          const div = document.createElement("div");
          div.className = cls ? `line ${cls}` : "line";
          div.innerHTML = htmlText;
          screen.appendChild(div);
          scrollBottom();
        },
        startPrompt() {
          if (activeCursor) activeCursor.remove();
          const div = document.createElement("div");
          div.className = "line";
          div.innerHTML =
            '<span class="prompt-user">demo@studio</span>' +
            '<span class="prompt-sym">:</span>' +
            '<span class="prompt-path">~/docling-studio</span>' +
            '<span class="prompt-sym">$ </span>';
          activeCmdSpan = document.createElement("span");
          activeCmdSpan.className = "cmd-text";
          activeCursor = document.createElement("span");
          activeCursor.className = "cursor";
          div.appendChild(activeCmdSpan);
          div.appendChild(activeCursor);
          screen.appendChild(div);
          scrollBottom();
        },
        appendCmdText(chunk) {
          if (activeCmdSpan) {
            activeCmdSpan.textContent += chunk;
            scrollBottom();
          }
        },
        finishCommand() {
          if (activeCursor) {
            activeCursor.remove();
            activeCursor = null;
          }
          activeCmdSpan = null;
        },
      };
    </script>
  </body>
</html>
"""


def _resolve_chrome_executable(explicit_path: str | None) -> str | None:
    if explicit_path:
        path = Path(explicit_path)
        if path.is_file():
            return str(path)
        raise FileNotFoundError(f"Specified --chrome-path not found: {explicit_path}")
    default = Path.home() / DEFAULT_CHROME_REL_PATH
    return str(default) if default.is_file() else None


def _transcode_webm_to_mp4(webm_path: Path, mp4_path: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required on PATH to transcode recordings to MP4")
    mp4_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(webm_path),
        "-vf",
        "fps=30,scale=1920:1080:flags=lanczos",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-preset",
        "slow",
        "-crf",
        "18",
        "-movflags",
        "+faststart",
        str(mp4_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"ffmpeg transcode failed ({proc.returncode}): {proc.stderr[-800:]}"
        )


def _ease_in_out_cubic(t: float) -> float:
    return 4 * t * t * t if t < 0.5 else 1 - ((-2 * t + 2) ** 3) / 2


class SmoothPointer:
    """Tracks cursor position across navigations and glides smoothly at 30fps."""

    def __init__(
        self, page: Any, start_x: float = 960.0, start_y: float = 540.0
    ) -> None:
        self.page = page
        self.x = start_x
        self.y = start_y

    def move_to(
        self, target_x: float, target_y: float, *, duration_ms: int = 380
    ) -> None:
        steps = max(14, int(duration_ms / 18))
        step_ms = max(12, int(duration_ms / steps))
        start_x, start_y = self.x, self.y
        for idx in range(1, steps + 1):
            frac = _ease_in_out_cubic(idx / steps)
            nx = start_x + (target_x - start_x) * frac
            ny = start_y + (target_y - start_y) * frac
            self.page.mouse.move(nx, ny)
            self.page.wait_for_timeout(step_ms)
        self.x = target_x
        self.y = target_y

    def move_and_click(
        self,
        locator: Any,
        *,
        duration_ms: int = 400,
        pause_before_click_ms: int = 150,
        wait_after_ms: int = 350,
    ) -> None:
        locator.wait_for(state="visible", timeout=20_000)
        locator.scroll_into_view_if_needed(timeout=10_000)
        self.page.wait_for_timeout(120)
        box = locator.bounding_box()
        if not box:
            raise RuntimeError("Could not obtain bounding box for target locator")
        cx = box["x"] + box["width"] / 2.0
        cy = box["y"] + box["height"] / 2.0
        self.move_to(cx, cy, duration_ms=duration_ms)
        self.page.wait_for_timeout(pause_before_click_ms)
        self.page.mouse.down()
        self.page.wait_for_timeout(70)
        self.page.mouse.up()
        if wait_after_ms > 0:
            self.page.wait_for_timeout(wait_after_ms)


def _smooth_wheel_scroll(
    page: Any,
    pointer: SmoothPointer,
    *,
    x: float,
    y: float,
    total_delta_y: int,
    steps: int = 40,
    step_wait_ms: int = 90,
) -> None:
    pointer.move_to(x, y, duration_ms=320)
    per_step = total_delta_y / steps
    for _ in range(steps):
        page.mouse.wheel(0, per_step)
        page.wait_for_timeout(step_wait_ms)


def _fetch_auth_config(studio_url: str) -> dict[str, Any]:
    status, _, body = http_request("GET", f"{studio_url}/api/auth/config")
    if status != 200:
        raise RuntimeError(f"GET /api/auth/config returned HTTP {status}: {body}")
    data = json.loads(body)
    if data.get("mode") != "oidc":
        raise RuntimeError(f"Expected auth mode 'oidc', got {data.get('mode')!r}")
    return data


def _reset_demo_library(studio_url: str) -> None:
    """Remove leftover demo documents so the Home screen shows the 'Open sample' hero."""
    try:
        cfg = _fetch_auth_config(studio_url)
        tokens = pkce_login_zitadel(
            issuer_url=str(cfg["issuerUrl"]).rstrip("/"),
            client_id=str(cfg["clientId"]),
            redirect_uri=f"{studio_url}/auth/callback",
            scopes=list(cfg.get("scopes") or []),
            username="alice@docling.localhost",
            password=DEFAULT_PASSWORD,
        )
        headers = {"Authorization": f"Bearer {tokens['access_token']}"}
        status, _, body = http_request(
            "GET", f"{studio_url}/api/documents", headers=headers
        )
        if status != 200:
            return
        docs = json.loads(body)
        if isinstance(docs, dict):
            docs = docs.get("documents") or docs.get("items") or []
        for doc in docs:
            doc_id = doc.get("id") or doc.get("document_id")
            if doc_id:
                http_request(
                    "DELETE",
                    f"{studio_url}/api/documents/{doc_id}",
                    headers=headers,
                )
    except (OSError, RuntimeError, ValueError, KeyError):
        # Best-effort reset; the browser flow also handles pre-populated libraries.
        return


def record_browser_video(
    *,
    studio_url: str,
    output_mp4: Path,
    chrome_path: str | None,
) -> Path:
    """Record the continuous uncut browser walkthrough against live Zitadel."""
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    from playwright.sync_api import sync_playwright

    _reset_demo_library(studio_url)

    with tempfile.TemporaryDirectory(prefix="zitadel-browser-") as tmp:
        tmp_dir = Path(tmp)
        with sync_playwright() as p:
            launch_kwargs: dict[str, Any] = {"headless": True}
            if chrome_path:
                launch_kwargs["executable_path"] = chrome_path
            browser = p.chromium.launch(**launch_kwargs)
            context = browser.new_context(
                viewport=VIEWPORT,
                record_video_dir=str(tmp_dir),
                record_video_size=VIEWPORT,
                locale="en-US",
            )
            context.add_init_script(CURSOR_INIT_SCRIPT)
            page = context.new_page()
            pointer = SmoothPointer(page, start_x=960.0, start_y=520.0)

            # 1. Navigate to Docling Studio -> click Sign in (or wait for redirect) -> Zitadel PKCE
            page.goto(f"{studio_url}/", wait_until="domcontentloaded")
            signin_btn = page.locator('[data-e2e="auth-signin-btn"]')
            login_input = page.locator('input[name="loginName"]')
            try:
                signin_btn.wait_for(state="visible", timeout=8_000)
                page.wait_for_timeout(900)
                pointer.move_and_click(signin_btn, duration_ms=420, wait_after_ms=250)
            except PlaywrightTimeoutError:
                print(
                    "[record] Sign-in button not shown; continuing on IdP redirect.",
                    flush=True,
                )

            login_input.wait_for(state="visible", timeout=30_000)
            page.wait_for_timeout(1100)

            # 2. Enter Alice's login name on Zitadel and click Next
            pointer.move_and_click(login_input, duration_ms=420, wait_after_ms=160)
            page.keyboard.type("alice@docling.localhost", delay=65)
            page.wait_for_timeout(260)
            next_btn = page.locator('#submit-button, button[type="submit"]').first
            pointer.move_and_click(next_btn, duration_ms=360, wait_after_ms=250)

            # 3. Enter password (masked by Zitadel) and submit
            pw_input = page.locator('input[name="password"]')
            pw_input.wait_for(state="visible", timeout=20_000)
            page.wait_for_timeout(350)
            pointer.move_and_click(pw_input, duration_ms=360, wait_after_ms=150)
            page.keyboard.type(DEFAULT_PASSWORD, delay=55)
            page.wait_for_timeout(240)
            pw_next = page.locator('#submit-button, button[type="submit"]').first
            pointer.move_and_click(pw_next, duration_ms=360, wait_after_ms=250)

            # 4. Watch real /auth/callback redirect -> authenticated Alice Admin header
            user_badge = page.locator('[data-e2e="auth-user-name"]')
            user_badge.wait_for(state="visible", timeout=30_000)
            page.wait_for_function(
                """() => {
                  const el = document.querySelector('[data-e2e="auth-user-name"]');
                  return Boolean(el && el.textContent && el.textContent.trim().length > 0);
                }""",
                timeout=15_000,
            )
            page.wait_for_timeout(1500)

            # 5. Open the 23-page sample PDF and smoothly scroll through pages 1-3
            sample_btn = page.locator('[data-e2e="home-sample"]')
            try:
                sample_btn.wait_for(state="visible", timeout=6_000)
                pointer.move_and_click(
                    sample_btn.first, duration_ms=420, wait_after_ms=300
                )
            except PlaywrightTimeoutError:
                alt_sample = page.locator(
                    '[data-e2e="sample-open"], [data-e2e="home-stack"], [data-e2e="doc-item"]'
                ).first
                pointer.move_and_click(alt_sample, duration_ms=420, wait_after_ms=300)

            # Wait for PDF.js to render page 1 canvas with real Bearer-fetched PDF bytes
            page.wait_for_selector('[data-e2e="pdf-page-canvas"]', timeout=30_000)
            page.wait_for_function(
                """() => {
                  const c = document.querySelector('[data-e2e="pdf-page-canvas"]');
                  return Boolean(c && c.width > 100 && c.height > 100);
                }""",
                timeout=30_000,
            )
            page.wait_for_timeout(1400)

            # Hover directly over the rendered PDF canvas and smoothly scroll through pages 1-3
            canvas = page.locator('[data-e2e="pdf-page-canvas"]').first
            canvas_box = canvas.bounding_box()
            stage_cx = (
                canvas_box["x"] + canvas_box["width"] / 2.0 if canvas_box else 960.0
            )
            stage_cy = (
                min(canvas_box["y"] + canvas_box["height"] / 2.0, 620.0)
                if canvas_box
                else 540.0
            )
            _smooth_wheel_scroll(
                page,
                pointer,
                x=stage_cx,
                y=stage_cy,
                total_delta_y=2950,
                steps=44,
                step_wait_ms=95,
            )
            page.wait_for_timeout(1100)

            # 6. Navigate to Settings -> switch to English if needed -> MCP OAuth 2.1
            settings_nav = page.locator('[data-e2e="nav-settings"]')
            pointer.move_and_click(settings_nav, duration_ms=420, wait_after_ms=400)
            page.locator('[data-e2e="settings-panel"]').wait_for(
                state="visible", timeout=15_000
            )
            page.wait_for_timeout(450)

            lang_en = page.locator('[data-e2e="lang-en"]')
            if (
                lang_en.count() > 0
                and lang_en.first.get_attribute("aria-pressed") != "true"
            ):
                pointer.move_and_click(
                    lang_en.first, duration_ms=360, wait_after_ms=550
                )

            # Wait for MCP section to finish loading OIDC metadata
            mcp_auth = page.locator('[data-e2e="mcp-config-auth-mode"]')
            mcp_auth.wait_for(state="visible", timeout=15_000)

            # Smoothly scroll main pane down to frame MCP Server + OAuth 2.1 (OIDC)
            _smooth_wheel_scroll(
                page,
                pointer,
                x=1040.0,
                y=540.0,
                total_delta_y=520,
                steps=16,
                step_wait_ms=55,
            )
            page.wait_for_timeout(950)

            # Expand "Connect Claude Desktop" and "Connect Claude Code" accordions
            mcp_summaries = page.locator(
                '[data-e2e="mcp-config-section"] summary.sub-summary'
            )
            if mcp_summaries.count() >= 1:
                pointer.move_and_click(
                    mcp_summaries.nth(0), duration_ms=380, wait_after_ms=400
                )
                _smooth_wheel_scroll(
                    page,
                    pointer,
                    x=1040.0,
                    y=560.0,
                    total_delta_y=260,
                    steps=10,
                    step_wait_ms=50,
                )
                page.wait_for_timeout(1000)

            if mcp_summaries.count() >= 2:
                pointer.move_and_click(
                    mcp_summaries.nth(1), duration_ms=380, wait_after_ms=400
                )
                _smooth_wheel_scroll(
                    page,
                    pointer,
                    x=1040.0,
                    y=600.0,
                    total_delta_y=220,
                    steps=10,
                    step_wait_ms=50,
                )
                page.wait_for_timeout(1350)

            # 7. Sign out from the top-right header and hold on the clean transition
            signout_btn = page.locator('[data-e2e="auth-signout-btn"]')
            pointer.move_and_click(signout_btn, duration_ms=460, wait_after_ms=1900)

            video = page.video
            context.close()
            browser.close()
            if video is None:
                raise RuntimeError("Playwright did not produce a browser video file")
            webm_path = Path(video.path())
            _transcode_webm_to_mp4(webm_path, output_mp4)
            return output_mp4


def _escape(text: str) -> str:
    return html.escape(text, quote=False)


def _format_json_lines(obj: Any) -> list[str]:
    raw = json.dumps(obj, indent=2)
    styled: list[str] = []
    for line in raw.splitlines():
        esc = _escape(line)
        if '": ' in esc:
            key_part, val_part = esc.split('": ', 1)
            styled.append(f'<span class="c-cyan">{key_part}"</span>: {val_part}')
        else:
            styled.append(esc)
    return styled


def _highlight_http_status(status_line: str) -> str:
    esc = _escape(status_line)
    if " 200 " in status_line:
        return f'<span class="c-green c-bold">{esc}</span>'
    if " 401 " in status_line:
        return f'<span class="c-amber c-bold">{esc}</span>'
    if " 403 " in status_line:
        return f'<span class="c-red c-bold">{esc}</span>'
    return esc


def _type_command(page: Any, command: str, *, char_delay_ms: int = 24) -> None:
    page.evaluate("() => window.__term.startPrompt()")
    page.wait_for_timeout(160)
    # Emit in 1-2 character bursts so typing looks crisp and energetic at 30fps.
    idx = 0
    while idx < len(command):
        chunk = command[idx : idx + 2]
        page.evaluate("(c) => window.__term.appendCmdText(c)", chunk)
        page.wait_for_timeout(char_delay_ms * len(chunk))
        idx += len(chunk)
    page.wait_for_timeout(200)
    page.evaluate("() => window.__term.finishCommand()")


def _stream_lines(page: Any, lines: list[str], *, line_delay_ms: int = 55) -> None:
    for line in lines:
        page.evaluate("(h) => window.__term.appendHtmlLine(h)", line)
        page.wait_for_timeout(line_delay_ms)


def _format_http_headers(
    status: int,
    reason: str,
    headers: dict[str, str],
    interesting_keys: tuple[str, ...],
) -> list[str]:
    out = [_highlight_http_status(f"HTTP/1.1 {status} {reason}")]
    for key in interesting_keys:
        if key in headers:
            out.append(
                f'<span class="c-dim">{_escape(key)}:</span> {_escape(headers[key])}'
            )
    return out


def record_terminal_video(
    *,
    studio_url: str,
    output_mp4: Path,
    chrome_path: str | None,
) -> Path:
    """Record a continuous live terminal session executing real OIDC + MCP checks."""
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory(prefix="zitadel-terminal-") as tmp:
        tmp_dir = Path(tmp)
        with sync_playwright() as p:
            launch_kwargs: dict[str, Any] = {"headless": True}
            if chrome_path:
                launch_kwargs["executable_path"] = chrome_path
            browser = p.chromium.launch(**launch_kwargs)
            context = browser.new_context(
                viewport=VIEWPORT,
                record_video_dir=str(tmp_dir),
                record_video_size=VIEWPORT,
            )
            page = context.new_page()
            page.set_content(TERMINAL_HTML, wait_until="domcontentloaded")
            page.wait_for_timeout(550)

            _stream_lines(
                page,
                [
                    '<span class="c-cyan c-bold">Docling Studio &times; Zitadel v2.65.0 &mdash; Live OIDC + OAuth 2.1 MCP Session</span>',
                    f'<span class="c-dim">Studio: {_escape(studio_url)}  |  IdP: {_escape(ZITADEL_URL)}  |  Zero mocks</span>',
                    "",
                ],
                line_delay_ms=80,
            )
            page.wait_for_timeout(350)

            # 1. Unauthenticated GET /api/documents -> 401 + Bearer
            _type_command(page, f"curl -i {studio_url}/api/documents")
            status, headers, body = http_request("GET", f"{studio_url}/api/documents")
            if status != 401:
                raise RuntimeError(f"Expected 401 on /api/documents, got {status}")
            lines = _format_http_headers(
                status,
                "Unauthorized",
                headers,
                ("www-authenticate", "content-type"),
            )
            lines.append(_escape(body.strip()))
            lines.append("")
            _stream_lines(page, lines, line_delay_ms=65)
            page.wait_for_timeout(500)

            # 2. Public OIDC discovery: GET /api/auth/config | jq
            _type_command(page, f"curl -s {studio_url}/api/auth/config | jq")
            auth_config = _fetch_auth_config(studio_url)
            issuer_url = str(auth_config["issuerUrl"]).rstrip("/")
            client_id = str(auth_config["clientId"])
            scopes = list(auth_config.get("scopes") or [])
            _stream_lines(
                page, _format_json_lines(auth_config) + [""], line_delay_ms=42
            )
            page.wait_for_timeout(550)

            # 3. Unauthenticated POST /mcp -> 401 + RFC 9728 resource_metadata
            _type_command(page, f"curl -i -X POST {studio_url}/mcp")
            mcp_status, mcp_headers, _ = http_request(
                "POST",
                f"{studio_url}/mcp",
                headers={"Accept": "application/json, text/event-stream"},
                json_body=MCP_INIT_BODY,
            )
            if mcp_status != 401:
                raise RuntimeError(f"Expected 401 on POST /mcp, got {mcp_status}")
            _stream_lines(
                page,
                _format_http_headers(
                    mcp_status,
                    "Unauthorized",
                    mcp_headers,
                    ("www-authenticate", "content-type"),
                )
                + [""],
                line_delay_ms=65,
            )
            page.wait_for_timeout(500)

            # 4. RFC 9728 protected-resource metadata
            _type_command(
                page,
                f"curl -s {studio_url}/.well-known/oauth-protected-resource/mcp | jq",
            )
            prm_status, _, prm_body = http_request(
                "GET", f"{studio_url}/.well-known/oauth-protected-resource/mcp"
            )
            if prm_status != 200:
                raise RuntimeError(
                    f"Expected 200 on RFC 9728 metadata, got {prm_status}"
                )
            prm_json = json.loads(prm_body)
            _stream_lines(page, _format_json_lines(prm_json) + [""], line_delay_ms=42)
            page.wait_for_timeout(550)

            # 5. Live Authorization Code + PKCE (S256) login against Zitadel for Alice & Bob
            _type_command(
                page,
                "zitadel-pkce-login --users alice@docling.localhost,bob@docling.localhost --redact-sig",
            )
            redirect_uri = f"{studio_url}/auth/callback"
            alice_tokens = pkce_login_zitadel(
                issuer_url=issuer_url,
                client_id=client_id,
                redirect_uri=redirect_uri,
                scopes=scopes,
                username="alice@docling.localhost",
                password=DEFAULT_PASSWORD,
            )
            alice_jwt = str(alice_tokens["access_token"])
            alice_summary = _extract_claim_summary(decode_jwt_payload(alice_jwt))

            bob_tokens = pkce_login_zitadel(
                issuer_url=issuer_url,
                client_id=client_id,
                redirect_uri=redirect_uri,
                scopes=scopes,
                username="bob@docling.localhost",
                password=DEFAULT_PASSWORD,
            )
            bob_jwt = str(bob_tokens["access_token"])
            bob_summary = _extract_claim_summary(decode_jwt_payload(bob_jwt))

            _stream_lines(
                page,
                [
                    (
                        '<span class="c-green c-bold">✓ Alice PKCE (S256) JWT issued</span> '
                        '<span class="c-dim">(sig=&lt;redacted&gt;)</span>  '
                        f'sub=<span class="c-cyan">{_escape(str(alice_summary["sub"]))}</span>  '
                        f'roles=<span class="c-purple">{_escape(json.dumps(alice_summary["roles"]))}</span>'
                    ),
                    (
                        '<span class="c-green c-bold">✓ Bob   PKCE (S256) JWT issued</span> '
                        '<span class="c-dim">(sig=&lt;redacted&gt;)</span>  '
                        f'sub=<span class="c-cyan">{_escape(str(bob_summary["sub"]))}</span>  '
                        f'roles=<span class="c-purple">{_escape(json.dumps(bob_summary["roles"]))}</span>'
                    ),
                    "",
                ],
                line_delay_ms=90,
            )
            page.wait_for_timeout(550)

            # 6. CLI login with Alice's Zitadel JWT (never showing raw token)
            _type_command(
                page,
                f'docling-studio login --studio-url {studio_url} --studio-token "$ALICE_JWT" --no-browser',
            )
            cli_ok, cli_out = run_cli_check(studio_url, alice_jwt)
            if not cli_ok:
                raise RuntimeError(f"CLI login failed: {cli_out}")
            cli_lines = [
                f'<span class="c-green">{_escape(line)}</span>'
                for line in cli_out.splitlines()
                if line.strip()
            ]
            _stream_lines(page, cli_lines + [""], line_delay_ms=70)
            page.wait_for_timeout(550)

            # 7. Authenticated GET /api/auth/me with Alice's JWT
            _type_command(
                page,
                f'curl -s -H "Authorization: Bearer $ALICE_JWT" {studio_url}/api/auth/me | jq',
            )
            me_status, _, me_body = http_request(
                "GET",
                f"{studio_url}/api/auth/me",
                headers={"Authorization": f"Bearer {alice_jwt}"},
            )
            if me_status != 200:
                raise RuntimeError(f"Expected 200 on /api/auth/me, got {me_status}")
            me_json = json.loads(me_body)
            _stream_lines(
                page,
                [_highlight_http_status("HTTP/1.1 200 OK")]
                + _format_json_lines(me_json)
                + [""],
                line_delay_ms=45,
            )
            page.wait_for_timeout(550)

            # 8. Live MCP RBAC: Bob [viewer] -> 403 insufficient_scope vs Alice [mcp] -> 200 OK
            mcp_accept = {"Accept": "application/json, text/event-stream"}
            _type_command(
                page,
                f'curl -i -X POST -H "Authorization: Bearer $BOB_JWT" {studio_url}/mcp',
            )
            bob_status, bob_headers, _ = http_request(
                "POST",
                f"{studio_url}/mcp",
                headers={**mcp_accept, "Authorization": f"Bearer {bob_jwt}"},
                json_body=MCP_INIT_BODY,
            )
            if bob_status != 403:
                raise RuntimeError(f"Expected 403 for Bob on /mcp, got {bob_status}")
            _stream_lines(
                page,
                _format_http_headers(
                    bob_status,
                    "Forbidden",
                    bob_headers,
                    ("www-authenticate",),
                )
                + [""],
                line_delay_ms=70,
            )
            page.wait_for_timeout(450)

            _type_command(
                page,
                f'curl -i -X POST -H "Authorization: Bearer $ALICE_JWT" {studio_url}/mcp',
            )
            alice_status, alice_headers, alice_body = http_request(
                "POST",
                f"{studio_url}/mcp",
                headers={**mcp_accept, "Authorization": f"Bearer {alice_jwt}"},
                json_body=MCP_INIT_BODY,
            )
            if alice_status != 200:
                raise RuntimeError(
                    f"Expected 200 for Alice on /mcp, got {alice_status}"
                )
            mcp_result = _parse_mcp_response(alice_body).get("result") or {}
            compact_mcp = {
                "protocolVersion": mcp_result.get("protocolVersion"),
                "serverInfo": mcp_result.get("serverInfo"),
            }
            _stream_lines(
                page,
                _format_http_headers(
                    alice_status,
                    "OK",
                    alice_headers,
                    ("content-type",),
                )
                + _format_json_lines(compact_mcp)
                + [
                    "",
                    '<span class="c-green c-bold">ALL LIVE ZITADEL OIDC + MCP OAUTH 2.1 CHECKS PASSED</span>',
                ],
                line_delay_ms=55,
            )
            page.wait_for_timeout(2000)

            video = page.video
            context.close()
            browser.close()
            if video is None:
                raise RuntimeError("Playwright did not produce a terminal video file")
            webm_path = Path(video.path())
            _transcode_webm_to_mp4(webm_path, output_mp4)
            return output_mp4


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Record real moving browser and terminal MP4 videos against live Zitadel."
    )
    parser.add_argument(
        "--output-dir",
        required=True,
        help="Destination directory for zitadel-browser-live.mp4 and zitadel-terminal-live.mp4",
    )
    parser.add_argument(
        "--studio-url",
        default=DEFAULT_STUDIO_URL,
        help=f"Docling Studio base URL (default: {DEFAULT_STUDIO_URL})",
    )
    parser.add_argument(
        "--only",
        choices=("all", "browser", "terminal"),
        default="all",
        help="Record only browser, only terminal, or both (default: all)",
    )
    parser.add_argument(
        "--chrome-path",
        default=os.environ.get("PLAYWRIGHT_CHROME_PATH"),
        help="Optional path to Chrome/Chromium executable (defaults to cached Chrome for Testing)",
    )
    args = parser.parse_args()

    out_dir = Path(args.output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    studio_url = args.studio_url.rstrip("/")
    chrome_path = _resolve_chrome_executable(args.chrome_path)

    if args.only in ("all", "browser"):
        browser_mp4 = out_dir / "zitadel-browser-live.mp4"
        print(f"[record] Recording browser video -> {browser_mp4}", flush=True)
        record_browser_video(
            studio_url=studio_url,
            output_mp4=browser_mp4,
            chrome_path=chrome_path,
        )
        print(f"[record] Done: {browser_mp4}", flush=True)

    if args.only in ("all", "terminal"):
        terminal_mp4 = out_dir / "zitadel-terminal-live.mp4"
        print(f"[record] Recording terminal video -> {terminal_mp4}", flush=True)
        record_terminal_video(
            studio_url=studio_url,
            output_mp4=terminal_mp4,
            chrome_path=chrome_path,
        )
        print(f"[record] Done: {terminal_mp4}", flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
