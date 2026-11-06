"""
Stage 3: Chat simulator recording via Playwright.
Site: https://project-fcz9u.vercel.app/v1 (FakeChat V1)

Records the chat playback using Playwright's built-in video recording.
Runs headless so it works from a background thread on macOS.
"""
import asyncio
import subprocess
import time
from pathlib import Path
from playwright.async_api import async_playwright, Page
from . import selectors as sel

VIEWPORT_W = 1400
VIEWPORT_H = 900


async def record_chat(
    job_dir: Path,
    contact_name: str,
    messages: list[dict],
    image_paths: list[Path],
    speed: float = 1.3,
) -> tuple[Path, list[dict]]:
    output = job_dir / "chat.mp4"
    raw_dir = job_dir / "_raw_video"
    # Clear old recordings so we always use the freshest one
    if raw_dir.exists():
        for old in raw_dir.glob("*.webm"):
            old.unlink(missing_ok=True)
    raw_dir.mkdir(exist_ok=True)

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            viewport={"width": VIEWPORT_W, "height": VIEWPORT_H},
            record_video_dir=str(raw_dir),
            record_video_size={"width": VIEWPORT_W, "height": VIEWPORT_H},
        )
        page = await context.new_page()

        print("  Opening FakeChat simulator...")
        await page.goto(sel.SIMULATOR_URL, wait_until="networkidle")
        await page.wait_for_timeout(2000)

        # Dismiss welcome modal -- wait up to 5s for it to appear
        try:
            await page.wait_for_selector(sel.SIMULATOR["get_started_button"], timeout=5000)
            await page.click(sel.SIMULATOR["get_started_button"])
            await page.wait_for_timeout(800)
            print("  Dismissed welcome modal.")
        except Exception:
            print("  No modal found -- continuing.")

        # Set light mode
        try:
            await page.click(sel.SIMULATOR["light_mode_button"])
            await page.wait_for_timeout(300)
        except Exception:
            pass

        # Set contact name
        try:
            await page.fill(sel.SIMULATOR["contact_name_input"], contact_name)
            await page.wait_for_timeout(300)
            print(f"  Set contact name: {contact_name}")
        except Exception as e:
            print(f"  WARNING: Could not set contact name: {e}")

        # Set speed -- click+drag the slider to target value
        try:
            await page.evaluate(f"""() => {{
                const el = document.querySelector('input[type="range"]');
                if (!el) return;
                const min = parseFloat(el.min) || 0.5;
                const max = parseFloat(el.max) || 3.0;
                const target = Math.min(Math.max({speed}, min), max);
                const nativeInputValueSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
                nativeInputValueSetter.call(el, target);
                el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                el.dispatchEvent(new Event('change', {{ bubbles: true }}));
            }}""")
            await page.wait_for_timeout(300)
        except Exception:
            pass

        # Upload images
        for i, img_path in enumerate(image_paths):
            if img_path.exists():
                try:
                    await _upload_image(page, img_path, i)
                    print(f"  Uploaded image {i+1}")
                except Exception as e:
                    print(f"  WARNING: Image {i+1} upload failed: {e}")

        # Enter conversation script
        script_text = messages_to_script(messages)
        try:
            await page.fill(sel.SIMULATOR["script_textarea"], script_text)
            await page.wait_for_timeout(500)
            print(f"  Entered script ({len(messages)} messages)")
        except Exception as e:
            print(f"  WARNING: Could not enter script: {e}")

        # Screenshot for debugging
        await page.screenshot(path=str(job_dir / "simulator_preplay.png"))

        # Click Play
        try:
            await page.click(sel.SIMULATOR["play_button"])
            print("  Playback started.")
        except Exception as e:
            print(f"  WARNING: Play button failed: {e}")
            # Try Start Preview as fallback
            try:
                await page.click(sel.SIMULATOR["start_preview_button"])
            except Exception:
                pass

        # Use slowest possible speed (0.5x) as worst-case to guarantee all messages finish.
        # User trims/speeds up the final video anyway so recording long is fine.
        worst_case_speed = 3.5  # seconds per message at slowest realistic setting
        tail_buffer = 12.0
        wait_ms = int((COUNTDOWN_SECONDS + len(messages) * worst_case_speed + tail_buffer) * 1000)
        print(f"  Waiting {wait_ms/1000:.1f}s worst-case for {len(messages)} messages...")
        await page.wait_for_timeout(wait_ms)

        await context.close()
        await browser.close()

    # Convert webm to mp4 with proper crop (sync call -- we're done with async now)
    raw_webm = _find_latest_webm(raw_dir)
    if raw_webm:
        print(f"  Converting recording to chat.mp4...")
        _crop_and_convert(raw_webm, output)
        if not output.exists() or output.stat().st_size < 10000:
            raise RuntimeError(f"Chat video is missing or empty after conversion. Raw webm: {raw_webm.stat().st_size // 1024}KB")
        print(f"  chat.mp4: {output.stat().st_size // 1024}KB")
    else:
        raise RuntimeError("No video recording found -- Playwright did not capture anything. Check that FakeChat loaded correctly.")

    timings = _estimate_sfx_timings(messages, speed)
    return output, timings


async def _upload_image(page: Page, img_path: Path, slot_index: int):
    add_buttons = page.locator(sel.SIMULATOR["add_image_button"])
    count = await add_buttons.count()
    async with page.expect_file_chooser(timeout=8000) as fc_info:
        btn = add_buttons.nth(slot_index) if count > slot_index else add_buttons.last
        await btn.click()
    file_chooser = await fc_info.value
    await file_chooser.set_files(str(img_path))
    await page.wait_for_timeout(1200)


def _estimate_sfx_timings(messages: list[dict], speed: float) -> list[dict]:
    timings = []
    t = 0.0
    for msg in messages:
        timings.append({"time": t, "sfx": "pop"})
        if msg.get("sfx"):
            timings.append({"time": t, "sfx": msg["sfx"]})
        t += speed
    return timings


def _find_latest_webm(directory: Path) -> Path | None:
    if not directory.exists():
        return None
    webms = sorted(directory.glob("*.webm"), key=lambda f: f.stat().st_mtime, reverse=True)
    return webms[0] if webms else None


COUNTDOWN_SECONDS = 5  # FakeChat 5-4-3-2-1 countdown exactly

# iPhone preview in FakeChat viewport (1400x900).
# Wider phone view with full header visible: x=680 (shifted left slightly), w=440, full height 900
PHONE_X = 680
PHONE_W = 440
PHONE_Y = 0
PHONE_H = 900


def _crop_and_convert(src: Path, dest: Path):
    """
    Crop tightly to the phone preview, scale to fill 1080x1920.
    Trims the countdown from the start.
    """
    crop_x = PHONE_X
    crop_y = PHONE_Y
    crop_w = PHONE_W
    crop_h = PHONE_H

    cmd = [
        "ffmpeg", "-y",
        "-ss", str(COUNTDOWN_SECONDS),   # skip countdown
        "-i", str(src),
        "-vf", (
            f"crop={crop_w}:{crop_h}:{crop_x}:{crop_y},"
            f"scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920:(in_w-1080)/2:(in_h-1920)/2"  # center crop to final size
        ),
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-an",
        "-r", "30",
        str(dest),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg crop failed:\n{result.stderr[-1500:]}")


def one_photo_messages(messages: list[dict]) -> list[dict]:
    """Keep at most one photo in the chat, always as photo1."""
    last_photo_i = None
    for i, m in enumerate(messages or []):
        if m.get("image"):
            last_photo_i = i
    out = []
    for i, m in enumerate(messages or []):
        msg = dict(m)
        if msg.get("image"):
            if i != last_photo_i:
                continue
            msg["image"] = 1
        out.append(msg)
    return out


def chat_image_paths(source: Path, ai_images: list[Path], messages: list[dict] | None = None) -> list[Path]:
    """FakeChat gets one photo: the NinjaChat result."""
    for p in ai_images or []:
        if p.exists():
            return [p]
    return []


def messages_to_script(messages: list[dict]) -> str:
    lines = []
    for m in messages:
        prefix = "me:" if m["sender"] == "me" else "them:"
        if m.get("image"):
            lines.append(f"{prefix} photo{m['image']}")
        else:
            lines.append(f"{prefix} {m['text']}")
    return "\n".join(lines)
