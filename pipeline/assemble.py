"""
Stage 4: FFmpeg video assembly.
Output: 1080x1920, H.264, 30fps, yuv420p, AAC, with SFX.
"""
import subprocess
import json
from pathlib import Path
from . import config as cfg

W, H = 1080, 1920
FPS = 30
CHAT_MARGIN = 40


def assemble(
    job_dir: Path,
    source_photo: Path,
    ai_images: list[Path],
    chat_video: Path,
    hook_text: str,
    sfx_timings: list[dict],  # [{"time": 0.0, "sfx": "vine_boom"}, ...]
    defaults: dict,
) -> Path:
    output = job_dir / "post" / "final.mp4"
    seg_dir = job_dir / "segments"
    seg_dir.mkdir(exist_ok=True)

    hook_dur = defaults["segments"]["hook_duration"]
    demo_dur = defaults["segments"]["app_demo_duration"]

    # Segment 1: Hook (source photo -> AI image with hook text)
    hook_seg = _build_hook(seg_dir, source_photo, ai_images, hook_text, hook_dur, defaults)

    # Segment 2: App demo (manual fallback -- use placeholder if not present)
    demo_seg = _get_demo(job_dir, seg_dir, demo_dur)

    # Segment 3: Chat (top-anchored on black 1080x1920)
    chat_seg = _build_chat_segment(seg_dir, chat_video)

    # Concatenate all segments
    _concat([hook_seg, demo_seg, chat_seg], output, sfx_timings, job_dir, defaults)

    duration = _probe_duration(output)
    _check_output(output, job_dir, duration, defaults)

    return output


def _build_hook(seg_dir: Path, source: Path, ai_images: list[Path], hook_text: str, duration: float, defaults: dict) -> Path:
    out = seg_dir / "hook.mp4"
    cut = defaults["segments"]["before_after_cut"]
    images = [source] + ai_images
    n = len(images)
    each = max(cut, duration / n)

    # Use Pillow to burn hook text onto each image (avoids FFmpeg drawtext/libfreetype dependency)
    stamped = []
    for i, img_path in enumerate(images):
        stamped_path = seg_dir / f"hook_frame_{i}.png"
        _stamp_hook_text(img_path, stamped_path, hook_text, defaults)
        stamped.append(stamped_path)

    # Build video from stamped images
    inputs = []
    filter_parts = []
    for i, img in enumerate(stamped):
        inputs += ["-loop", "1", "-t", str(each), "-i", str(img)]
        filter_parts.append(
            f"[{i}:v]scale={W}:{H}:force_original_aspect_ratio=increase,"
            f"crop={W}:{H},setsar=1,setpts=PTS-STARTPTS[v{i}];"
        )

    concat_inputs = "".join(f"[v{i}]" for i in range(n))
    filter_parts.append(f"{concat_inputs}concat=n={n}:v=1:a=0[vout]")

    filter_str = "".join(filter_parts)
    cmd = inputs + [
        "-filter_complex", filter_str,
        "-map", "[vout]",
        "-t", str(duration),
        "-r", str(FPS),
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-y", str(out),
    ]
    _run_ffmpeg(cmd)
    return out


def _hook_font(font_size: int):
    from PIL import ImageFont

    root = Path(__file__).parent.parent
    for font_path in [
        root / "assets" / "fonts" / "Inter-Bold.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        Path("/Library/Fonts/Arial Bold.ttf"),
        Path("/System/Library/Fonts/Helvetica.ttc"),
    ]:
        try:
            return ImageFont.truetype(str(font_path), font_size)
        except Exception:
            continue
    raise RuntimeError("No hook font found. Add assets/fonts/Inter-Bold.ttf")


def _wrap_hook_lines(text: str, font, draw, max_width: int) -> list[str]:
    words = (text or "").split()
    if not words:
        return [""]
    lines, current = [], words[0]
    for word in words[1:]:
        trial = f"{current} {word}"
        bbox = draw.textbbox((0, 0), trial, font=font)
        if bbox[2] - bbox[0] <= max_width:
            current = trial
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def _stamp_hook_text(src: Path, dest: Path, hook_text: str, defaults: dict, crop_position: str = "center"):
    """Render hook text with a bundled bold font so Linux and macOS look the same."""
    from PIL import Image, ImageDraw, ImageFont

    img = Image.open(src).convert("RGB")
    src_w, src_h = img.size
    scale = max(W / src_w, H / src_h)
    new_w, new_h = int(src_w * scale), int(src_h * scale)
    img = img.resize((new_w, new_h), Image.LANCZOS)

    left = (new_w - W) // 2
    if crop_position == "bottom":
        top = new_h - H
    elif crop_position == "top":
        top = 0
    else:
        top = (new_h - H) // 2
    top = max(0, min(top, new_h - H))
    img = img.crop((left, top, left + W, top + H))

    font_size = defaults["hook_text"]["font_size"]
    outline_w = defaults["hook_text"]["outline_width"]
    font = _hook_font(font_size)
    draw = ImageDraw.Draw(img)
    max_width = W - 120
    lines = _wrap_hook_lines(hook_text, font, draw, max_width)
    line_h = font_size + 18
    y = int(H * 0.48) - (line_h * len(lines)) // 2

    def _draw_line(target, line, y_pos):
        bbox = ImageDraw.Draw(target).textbbox((0, 0), line, font=font)
        x = int((W - (bbox[2] - bbox[0])) // 2)
        ImageDraw.Draw(target).text(
            (x, y_pos),
            line,
            font=font,
            fill="white",
            stroke_width=outline_w,
            stroke_fill="black",
        )

    try:
        from pilmoji import Pilmoji
        with Pilmoji(img) as pilmoji:
            y_pos = y
            for line in lines:
                bbox = draw.textbbox((0, 0), line, font=font)
                x = int((W - (bbox[2] - bbox[0])) // 2)
                pilmoji.text(
                    (x, y_pos),
                    line,
                    fill="white",
                    font=font,
                    stroke_width=outline_w,
                    stroke_fill="black",
                )
                y_pos += line_h
    except Exception:
        for line in lines:
            _draw_line(img, line, y)
            y += line_h

    img.save(dest)


def _get_demo(job_dir: Path, seg_dir: Path, duration: float) -> Path:
    out = seg_dir / "demo.mp4"
    raw = job_dir / "app_demo.mp4"
    raw_webm = job_dir / "app_demo_raw.webm"
    src = raw if raw.exists() else (raw_webm if raw_webm.exists() else None)

    if src is None:
        print("No app demo clip -- using black placeholder for segment 2.")
        _black_segment(out, duration)
        return out

    # Use full recording duration (not the fixed default)
    actual_dur = _probe_duration(src)
    print(f"  App demo recording found: {src.name} ({actual_dur:.1f}s)")

    cmd = [
        "-i", str(src),
        "-vf", (
            f"scale={W}:{H}:force_original_aspect_ratio=increase,"
            f"crop={W}:{H},setsar=1"
        ),
        "-r", str(FPS),
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-an",
        "-y", str(out),
    ]
    _run_ffmpeg(cmd)
    return out


def _build_chat_segment(seg_dir: Path, chat_video: Path) -> Path:
    out = seg_dir / "chat.mp4"
    if not chat_video.exists():
        print(f"Chat video not found at {chat_video} -- using placeholder.")
        _black_segment(out, 30.0)
        return out

    # Place chat at top of 1080x1920 black frame with margin
    chat_w = W - (CHAT_MARGIN * 2)
    cmd = [
        "-i", str(chat_video),
        "-vf", (
            f"scale={chat_w}:-2,"
            f"pad={W}:{H}:{CHAT_MARGIN}:0:black"
        ),
        "-r", str(FPS),
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-y", str(out),
    ]
    _run_ffmpeg(cmd)
    return out


def _concat(segments: list[Path], output: Path, sfx_timings: list[dict], job_dir: Path, defaults: dict):
    list_file = job_dir / "segments" / "concat.txt"
    with open(list_file, "w") as f:
        for seg in segments:
            # Use absolute path to avoid ffmpeg path confusion
            abs_seg = seg.resolve()
            f.write(f"file '{abs_seg}'\n")

    # First pass: concat video
    temp = output.parent / "temp_nosfx.mp4"
    cmd = [
        "-f", "concat",
        "-safe", "0",
        "-i", str(list_file),
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-an",   # no audio
        "-y", str(temp),
    ]
    _run_ffmpeg(cmd)

    # No audio -- you add music in TikTok/Instagram after posting
    import shutil
    shutil.move(str(temp), str(output))


def _mix_sfx(video: Path, output: Path, sfx_timings: list[dict], defaults: dict):
    ROOT = Path(__file__).parent.parent
    sfx_dir = ROOT / "assets" / "sfx"
    sfx_map = defaults.get("sfx", {})
    peak_db = sfx_map.get("peak_db", -6)
    pop_db = sfx_map.get("pop_db", -12)

    # Check if video has an audio stream
    probe = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_streams", str(video)],
        capture_output=True, text=True, check=True,
    )
    streams = json.loads(probe.stdout).get("streams", [])
    has_audio = any(s["codec_type"] == "audio" for s in streams)
    duration = _probe_duration(video)

    # Collect valid SFX inputs
    sfx_entries = []
    for timing in sfx_timings:
        sfx_name = timing.get("sfx", "pop")
        t = timing.get("time", 0.0)
        filename = sfx_map.get(sfx_name) or sfx_map.get("message_pop")
        sfx_path = sfx_dir / filename if filename else None
        if sfx_path and sfx_path.exists():
            vol = pop_db if sfx_name == "pop" else peak_db
            sfx_entries.append({"path": sfx_path, "time": t, "vol": vol})

    if not sfx_entries:
        # No SFX -- just add silent audio if needed and copy
        if has_audio:
            cmd = ["-i", str(video), "-c", "copy", "-y", str(output)]
        else:
            cmd = ["-i", str(video),
                   "-f", "lavfi", "-i", f"anullsrc=r=44100:cl=stereo",
                   "-c:v", "copy", "-c:a", "aac", "-shortest", "-y", str(output)]
        _run_ffmpeg(cmd)
        return

    # Build filter: silent base + SFX layers
    inputs = ["-i", str(video)]
    filter_parts = []

    # Base audio: use video's audio if it has one, otherwise generate silence
    if has_audio:
        filter_parts.append(f"[0:a]aformat=sample_rates=44100:channel_layouts=stereo[base];")
        next_idx = 1
    else:
        filter_parts.append(f"anullsrc=r=44100:cl=stereo,atrim=duration={duration}[base];")
        next_idx = 1

    mix_labels = ["[base]"]
    for i, sfx in enumerate(sfx_entries):
        idx = next_idx + i
        inputs += ["-i", str(sfx["path"])]
        label = f"sfx{idx}"
        delay_ms = int(sfx["time"] * 1000)
        filter_parts.append(
            f"[{idx}:a]adelay={delay_ms}|{delay_ms},volume={sfx['vol']}dB,apad=whole_dur={duration}[{label}];"
        )
        mix_labels.append(f"[{label}]")

    n = len(mix_labels)
    filter_parts.append(
        f"{''.join(mix_labels)}amix=inputs={n}:duration=first:dropout_transition=0[aout]"
    )

    filter_str = "".join(filter_parts)
    cmd = inputs + [
        "-filter_complex", filter_str,
        "-map", "0:v",
        "-map", "[aout]",
        "-c:v", "copy",
        "-c:a", "aac",
        "-y", str(output),
    ]
    _run_ffmpeg(cmd)


def _black_segment(out: Path, duration: float):
    cmd = [
        "-f", "lavfi", "-i", f"color=c=black:s={W}x{H}:r={FPS}",
        "-t", str(duration),
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-y", str(out),
    ]
    _run_ffmpeg(cmd)


def _probe_duration(path: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(json.loads(result.stdout)["format"]["duration"])


def _check_output(output: Path, job_dir: Path, duration: float, defaults: dict):
    checks_dir = job_dir / "checks"
    checks_dir.mkdir(exist_ok=True)
    target = defaults["target"]

    print(f"\nQuality check: duration={duration:.1f}s")
    if duration < target["warn_below"]:
        print(f"WARNING: video is {duration:.1f}s -- under {target['warn_below']}s minimum")
    elif duration > target["warn_above"]:
        print(f"WARNING: video is {duration:.1f}s -- over {target['warn_above']}s maximum")
    else:
        print(f"Duration OK ({target['min_duration']}-{target['max_duration']}s range)")

    # Pull check frames
    for label, ts in [("1s", 1), ("6s", 6), ("mid", int(duration / 2)), ("end", int(duration - 1))]:
        frame_out = checks_dir / f"frame_{label}.jpg"
        _run_ffmpeg([
            "-ss", str(ts), "-i", str(output),
            "-frames:v", "1", "-y", str(frame_out),
        ])

    # Verify resolution and fps with ffprobe
    result = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_streams", str(output)],
        capture_output=True, text=True, check=True,
    )
    streams = json.loads(result.stdout).get("streams", [])
    video = next((s for s in streams if s["codec_type"] == "video"), None)
    audio = next((s for s in streams if s["codec_type"] == "audio"), None)

    if video:
        w, h = video.get("width"), video.get("height")
        if w != W or h != H:
            print(f"WARNING: resolution is {w}x{h}, expected {W}x{H}")
        else:
            print(f"Resolution OK: {w}x{h}")
    # No audio expected -- music is added in-app after posting

    print(f"Check frames saved to {checks_dir}/")


def _run_ffmpeg(args: list):
    cmd = ["ffmpeg"] + args
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg error:\n{result.stderr[-2000:]}")
