import os
import re
import json
import shutil
import requests
import webbrowser
from pathlib import Path
from . import config

ROOT = Path(__file__).parent.parent
ASSETS_DIR = ROOT / "assets"


def search_pinterest(search_terms: list[str], photo_description: str, job_dir: Path) -> list[dict]:
    """Search for Pinterest images using Brave or SerpAPI. Returns list of candidate dicts."""
    provider, key = config.search_key()
    candidates = []

    for term in search_terms:
        query = f"site:pinterest.com {term}"
        results = _run_search(provider, key, query)
        candidates.extend(results)

    # Deduplicate by URL
    seen = set()
    unique = []
    for c in candidates:
        if c["url"] not in seen:
            seen.add(c["url"])
            unique.append(c)

    # Filter out obvious stock/watermarked images (basic heuristic)
    filtered = [c for c in unique if _looks_usable(c)]

    print(f"Found {len(filtered)} candidate images after filtering.")
    return filtered[:12]


def _run_search(provider: str, key: str, query: str) -> list[dict]:
    if provider == "brave":
        return _brave_image_search(key, query)
    else:
        return _serpapi_image_search(key, query)


def _brave_image_search(key: str, query: str) -> list[dict]:
    url = "https://api.search.brave.com/res/v1/images/search"
    headers = {"Accept": "application/json", "X-Subscription-Token": key}
    params = {"q": query, "count": 10, "search_lang": "en"}
    resp = requests.get(url, headers=headers, params=params, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    results = []
    for item in data.get("results", []):
        results.append({
            "url": item.get("url", ""),
            "thumbnail": item.get("thumbnail", {}).get("src", ""),
            "title": item.get("title", ""),
            "source": item.get("source", ""),
            "width": item.get("properties", {}).get("width", 0),
            "height": item.get("properties", {}).get("height", 0),
        })
    return results


def _serpapi_image_search(key: str, query: str) -> list[dict]:
    url = "https://serpapi.com/search"
    params = {"engine": "google_images", "q": query, "api_key": key, "num": 10}
    resp = requests.get(url, params=params, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    results = []
    for item in data.get("images_results", []):
        results.append({
            "url": item.get("original", ""),
            "thumbnail": item.get("thumbnail", ""),
            "title": item.get("title", ""),
            "source": item.get("source", "pinterest.com"),
            "width": item.get("original_width", 0),
            "height": item.get("original_height", 0),
        })
    return results


def _looks_usable(candidate: dict) -> bool:
    url = candidate.get("url", "").lower()
    title = candidate.get("title", "").lower()
    w = candidate.get("width", 0)
    h = candidate.get("height", 0)

    # Drop if too small
    if w and h and min(w, h) < 720:
        return False

    # Drop obvious stock/ad indicators
    bad_words = ["shutterstock", "gettyimages", "istockphoto", "alamy", "dreamstime", "depositphotos"]
    if any(b in url or b in title for b in bad_words):
        return False

    return True


def write_contact_sheet(candidates: list[dict], job_dir: Path) -> Path:
    html_path = job_dir / "photo_options.html"
    rows = ""
    for i, c in enumerate(candidates, 1):
        thumb = c.get("thumbnail") or c.get("url")
        rows += f"""
        <div class="card">
            <div class="num">{i}</div>
            <img src="{thumb}" alt="{c.get('title','')}" onerror="this.style.display='none'">
            <div class="caption">{c.get('title','')[:60]}</div>
            <div class="link"><a href="{c['url']}" target="_blank">Open pin</a></div>
        </div>"""

    html = f"""<!DOCTYPE html>
<html>
<head>
<style>
  body {{ font-family: sans-serif; background: #111; color: #eee; }}
  h2 {{ padding: 20px; }}
  .grid {{ display: flex; flex-wrap: wrap; gap: 16px; padding: 20px; }}
  .card {{ width: 200px; background: #222; border-radius: 8px; padding: 10px; }}
  .num {{ font-size: 24px; font-weight: bold; color: #f90; }}
  img {{ width: 100%; height: 150px; object-fit: cover; border-radius: 4px; margin: 8px 0; }}
  .caption {{ font-size: 12px; color: #aaa; margin-bottom: 4px; }}
  .link a {{ color: #6af; }}
</style>
</head>
<body>
<h2>Photo Options -- type a number to pick</h2>
<div class="grid">{rows}</div>
</body>
</html>"""

    html_path.write_text(html)
    return html_path


def pick_photo(candidates: list[dict], job_dir: Path) -> Path:
    """Show contact sheet, prompt Cole to pick, download the chosen image."""
    html_path = write_contact_sheet(candidates, job_dir)
    webbrowser.open(f"file://{html_path}")

    print("\nPin links:")
    for i, c in enumerate(candidates, 1):
        print(f"  {i}. {c['url']}")

    while True:
        choice = input("\nEnter number to select (or 'skip' to use your own source.jpg): ").strip()
        if choice.lower() == "skip":
            src = job_dir / "source.jpg"
            if not src.exists():
                print("Drop your source.jpg into the job folder, then press Enter.")
                input()
            return src

        if not choice.isdigit() or not (1 <= int(choice) <= len(candidates)):
            print(f"Enter a number between 1 and {len(candidates)}.")
            continue

        selected = candidates[int(choice) - 1]
        dest = job_dir / "source.jpg"
        print(f"\nDownloading: {selected['url']}")
        _download_image(selected["url"], dest)
        print(f"Saved to {dest}")
        confirm = input("Use this photo? (y/n): ").strip().lower()
        if confirm == "y":
            return dest
        print("Ok, pick another.")


def _download_image(url: str, dest: Path):
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        "Referer": "https://www.pinterest.com/",
    }
    resp = requests.get(url, headers=headers, stream=True, timeout=20)
    resp.raise_for_status()

    # Write to temp first, validate it's actually an image
    tmp = dest.with_suffix(".tmp")
    with open(tmp, "wb") as f:
        shutil.copyfileobj(resp.raw, f)

    try:
        from PIL import Image
        with Image.open(tmp) as im:
            im.verify()
        # Convert to JPEG (NinjaChat on iPhone requires JPEG, not WebP/PNG)
        with Image.open(tmp) as im:
            rgb = im.convert("RGB")
            rgb.save(dest, "JPEG", quality=92)
        tmp.unlink(missing_ok=True)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise ValueError(f"Downloaded file from {url} is not a valid image. Pinterest may have blocked the request -- use 'Skip' and drop your own photo.")
