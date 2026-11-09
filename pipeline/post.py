"""Stage 5: Ready-to-post package."""
from pathlib import Path
import shutil


PARTNERSHIP_REMINDER = "REMINDER: Turn on the paid partnership / branded content toggle when posting.\n\n"


def build_package(job_dir: Path, script: dict, brief: dict | None = None):
    post_dir = job_dir / "post"
    post_dir.mkdir(exist_ok=True)

    from . import draft
    fresh = draft.captions_for_final(script, brief)
    script["caption"] = fresh["caption"]
    script["hashtags"] = fresh["hashtags"]

    hook = script.get("hook") or ""
    caption = script["caption"]
    hashtags = " ".join(script["hashtags"])

    tiktok = f"{caption}\n\n{hashtags}"
    instagram = f"{caption}\n\n{hashtags}"
    youtube_title = _make_youtube_title(hook)
    youtube = f"{youtube_title}\n\n{caption}\n\n{hashtags}"

    captions_md = f"""{PARTNERSHIP_REMINDER}
## TikTok

{tiktok}

---

## Instagram Reels

{instagram}

---

## YouTube Shorts

**Title:** {youtube_title}

{caption}

{hashtags}
"""

    (post_dir / "captions.md").write_text(captions_md)

    print("\n" + "=" * 60)
    print("READY TO POST")
    print("=" * 60)
    print(PARTNERSHIP_REMINDER)
    print("-- TikTok / Instagram --")
    print(tiktok)
    print("\n-- YouTube Shorts --")
    print(f"Title: {youtube_title}")
    print(youtube)
    print(f"\nFiles in: {post_dir}")


def _make_youtube_title(hook: str) -> str:
    title = hook.rstrip("😭💀😅😂")
    if len(title) > 95:
        title = title[:92] + "..."
    return title
