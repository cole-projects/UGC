# NinjaChat UGC Video Pipeline

Local CLI that turns a one-line brief into a ready-to-post 9:16 prank video.

## Setup

### 1. Install system dependencies
```bash
brew install ffmpeg
pip3 install -r requirements.txt
python3 -m playwright install chromium
```

### 2. Create your .env file
```bash
cp .env.example .env
```
Edit `.env` and fill in:
- `ANTHROPIC_API_KEY` — from console.anthropic.com
- `BRAVE_API_KEY` — from brave.com/search/api (2k free searches/month)
  OR `SERPAPI_KEY` — from serpapi.com (paid)

### 3. First-time login (not needed — NinjaChat is manual)
NinjaChat is an iPhone app. You edit photos on your phone and AirDrop them to your Mac.
The pipeline pauses and tells you exactly what to do at that step.

---

## Usage

### Make a single video
```bash
python3 -m pipeline new --person dad --idea "pool is way smaller than he paid for"
python3 -m pipeline new --format crashed_car --person dad --idea "son crashed dad's car"
python3 -m pipeline new --person mom --idea "painter painted the kitchen ceiling red" --photo ~/Desktop/kitchen.jpg
```

### Batch from CSV
```bash
python3 -m pipeline batch briefs.csv
```

CSV columns: `format, person, idea, source_photo` (source_photo is optional)

### Explore the simulator (Milestone 1)
```bash
python3 -m pipeline explore
```

---

## How a job runs

1. **Claude drafts 3 scripts** -- you pick one (or regenerate)
2. **Pinterest photo search** -- pipeline shows a grid, you pick a number
3. **NinjaChat step (manual)** -- pipeline pauses, tells you the prompts, you edit on iPhone and AirDrop
4. **Simulator recording** -- Playwright automates the iMessage simulator, records the chat
5. **FFmpeg assembly** -- assembles hook + app demo + chat into final.mp4
6. **Post package** -- captions for TikTok, Instagram, YouTube printed and saved to `jobs/<id>/post/`

---

## Job folder layout
```
jobs/<job_id>/
  meta.json          # script, choices, file paths
  source.jpg         # Pinterest source photo
  image1.png         # NinjaChat result (you drop this in)
  image2.png         # optional second image
  app_demo.mp4       # optional: phone screen recording of you using NinjaChat
  chat.mp4           # simulator recording
  segments/          # intermediate FFmpeg segments
  checks/            # quality check frames
  post/
    final.mp4
    captions.md
```

---

## Adding SFX

Download royalty-free CC0 sounds and place in `assets/sfx/`. Log each file's source and license in `assets/sfx/LICENSES.md`.

Suggested sources: Pixabay, Freesound (CC0 filter).

Required files (filenames match `config/defaults.yaml`):
- `pop.mp3` — message pop/ding
- `whoosh.mp3` — segment transition
- `vine_boom.mp3` — big reveal
- `record_scratch.mp3`
- `dramatic_dun.mp3`
- `crowd_gasp.mp3`
- `sad_violin.mp3`
- `laugh_track.mp3`
