Markdown · ninjachat_claude_code_prompt.md

# Build: NinjaChat Prank Video Pipeline

## Context

I'm a creator in the NinjaChat brand campaign. I make faceless, vertical "prank" videos for TikTok, Instagram Reels and YouTube Shorts, up to 3 a day on each platform. I want a local pipeline that turns a short brief into a finished, ready-to-post video. I upload the videos myself. Do NOT build anything that posts to social platforms.

The brand requires that images come from NinjaChat (their AI image editor) and that the chat comes from their iMessage simulator. Do not replace either with your own renderer or image generator.

- Chat simulator: [https://project-fcz9u.vercel.app/v1](https://project-fcz9u.vercel.app/v1) (accepts `me:` / `them:` scripts, contact name, image messages, speed, light/dark mode, device size, animated playback)
- NinjaChat: the brand's web app. I'll give you the URL and log in myself.

## The target video (measured from 3 viral reference videos)

All three references are 43 to 47 seconds long, 9:16, with one continuous background music track. Each has the same three segments:

| Segment | Time | What's on screen |
| --- | --- | --- |
| 1. Hook | 0 to \~4 s | The AI-edited photo full screen (the reference cuts quickly between the "before" and "after" images), with the hook text on top |
| 2. App demo | \~4 to \~9 s | Screen recording of the AI app: the original photo, the prompt being typed (e.g. "add a really tiny pool to the patio"), then the "Generating" loader |
| 3. Chat | \~9 s to end | The iMessage conversation playing out |

Details to match:

- **Hook text:** bold white sans-serif with a thick black outline, centered horizontally, sitting around the middle of the frame (roughly 45 to 55% of the height), wrapped to 3 lines. Pattern: "Pranking my \[person\] the \[thing/worker\] \[did something wrong\] (\[context\] 😭)", with one key word in ALL CAPS. Real examples: "Pranking my dad the pool is SMALLER than expected (he paid for 20 feet 😭)", "Pranking my dad the painter picked the WRONG colour (he wanted white 😭💀)", "Pranking my dad the window guy went TOO FAR (he's losing it 😭)".
- **Chat look:** LIGHT mode (white background, blue sent bubbles, grey received bubbles). The chat panel sits at the TOP of a black 9:16 frame and grows downward as messages arrive. The contact header (round avatar photo, name like "Daddy💦🍆" or "Big Man", video-call icon) shows at the start, then scrolls away; later only the last \~5 to 8 messages are visible. The panel is about the full frame width with a small margin.
- **Pacing:** roughly 1.5 to 2.5 seconds per message, 14 to 22 messages total.
- **Audio:** one trending music track running the whole video, no voiceover.
- The references end with TikTok's own download watermark. That's added by TikTok, so do NOT recreate it.

## Script pattern (from the references)

- **Format:** a home project or purchase "gone wrong," where "me" is texting the parent who paid for it. Examples: the pool came out tiny, the painter painted the ceiling red, the window guy installed 41 windows instead of 4.
- **Roles:** "me" stays calm, casual and lowercase, and blames the worker with absurd excuses ("he said walls are out of style", "he says white is boring", "Zeus says it's worth every penny"). The parent escalates fast, mostly in ALL CAPS ("I PAID FOR FOUR", "WHO READS A POOL IN INCHES").
- **Images:** the first AI image is sent within the first 3 to 4 messages. A second image mid-conversation that makes it worse (e.g. the dog sitting in the tiny pool) works well, so allow 1 or 2 images.
- **Emotion:** don't keep it purely jokey. Give the conversation an emotional arc that hooks viewers: shock, then anger, then real hurt or disappointment ("I trusted you with that car", "your grandpa gave me that car", "I'm not even mad, I'm just sad"), a beat where "me" seems genuinely guilty, then the reveal releases the tension. One or two heartfelt lines land better than constant yelling. Keep it family-friendly, with no real threats, crying over injuries or anything that reads as abuse.
- **Ending:** either a punchline reaction from the parent ("OF COURSE HE DID"), or a reveal plus a twist: "ok relax I made the pic on NinjaChat 😂" / "thank god" / "he did break one tho" / "WHICH ONE" / "the bathroom 😅". The reveal ending doubles as the product mention, so prefer it.

## Workflow for every video (in this order)

1. **Pick the plot.** Decide what the prank is about, e.g. "son crashed dad's car."
2. **Grab a source photo from Pinterest that fits the plot.** The plot decides the photo: a car prank needs a normal-looking car in a driveway, a pool prank needs an empty backyard patio, a painter prank needs a plain kitchen. It should look like an ordinary phone photo (driveway, street, backyard), not a glossy ad or stock shot, so the prank feels real.
3. **Edit it in NinjaChat** to create the fake: e.g. "make this car look damaged, dented front bumper, cracked headlight."
4. **Build the chat** in the simulator, with the edited image sent as a message, and lots of back and forth as the other person reacts.

**Example (car):** the video opens on the normal car from Pinterest, transitions to the NinjaChat version where it looks wrecked, then cuts to the son texting his dad. The son sends the damaged photo and says he crashed the car, and the dad reacts in a long, escalating back and forth.

## Stack

- Python 3.11+
- Playwright (Python) for both websites
- FFmpeg for assembly
- Anthropic API (Claude) for drafting scripts, key read from `.env` as `ANTHROPIC_API_KEY`
- A simple CLI (Typer or argparse). No web UI for now.

## Pipeline stages

### 1. Brief to scripts (Claude drafts, I approve)

Input: `python -m pipeline new --format home_project --person dad --idea "pool is way smaller than he paid for"`

Call Claude to draft **3 options**, using the script pattern above and the three reference conversations as few-shot examples (store them in `config/examples/`). Each option has:

- `hook`: following the hook pattern above
- `contact_name`: e.g. "Daddy💦🍆", "Big Man"
- `messages`: a list of `{sender: "me" | "them", text, image: null | 1 | 2, sfx: null | "<effect name>"}`, 14 to 22 messages
- `image_prompts`: 1 or 2 instructions for NinjaChat, e.g. "add a really tiny pool to the patio", then "put the dog sitting in the pool"
- `caption`: short and funny, e.g. "the opps got me 😭"
- `hashtags`: always include `#ad` and `#ninjachat`, plus 3 to 5 relevant tags like `#prank #goviral`
- `pinterest_searches`: 3 search terms for finding a source photo that fits the plot, e.g. "black sedan parked in driveway", "car on street phone photo"
- `photo_description`: one line describing the ideal source photo, e.g. "an ordinary black sedan in a suburban driveway, shot on a phone, whole car visible from the side"

### 1b. Source photo from Pinterest (pipeline finds options, I pick)

The brand has confirmed creators can download and use Pinterest images for this.

- After I approve a script, run each of the `pinterest_searches` through a web image search API restricted to `site:pinterest.com` (use Brave Search API or SerpAPI, key in `.env`; explore which works best and tell me). Don't log into Pinterest or crawl its pages with Playwright, since that's against Pinterest's terms and could get my account flagged.
- Collect 8 to 12 candidate pins. Drop duplicates, anything under 720 px on the short side, anything that's obviously a stock photo, ad, render or has a watermark, and anything that doesn't match `photo_description`. If you can, use Claude's vision to rank them on "looks like an ordinary phone photo of the right subject, whole subject visible."
- Show them to me as a numbered contact sheet: write `jobs/<job_id>/photo_options.html` with thumbnails, numbers and pin links, open it in my browser, and print the numbered pin links in the terminal too.
- I reply with a number (or "more" for another batch, or a new search term). Download that one image at full size to `jobs/<job_id>/source.jpg` and show it to me to confirm.
- I can still skip all of this with `--photo path` or by dropping my own `source.jpg` in the folder.
- Optional: if I also drop `pinterest_clip.mp4` (a phone screen recording of me finding the photo), use it at the start of segment 2.

Save the options to `jobs/<job_id>/scripts.json`, print them clearly, and let me pick one, edit it, or regenerate. Nothing moves on until I approve.

Supported formats (in a config file so I can add more): home project gone wrong (default, this is what the references use), fake crashed car (son texts dad that he crashed dad's car; source photo is a normal car, NinjaChat makes it look damaged; dad escalates, son keeps making it worse with calm excuses, ends with the "I made it on NinjaChat 😂" reveal plus a small twist), fake new phone, fake tattoo, fake hair change, fat pet, fake wrecked or towed car, gaming hype (GTA 6 / Lucia), fake girlfriend or boyfriend, fake broken phone, fake flex purchase.

**Content rules (enforce in the drafting prompt and with a check before approval):**

- No fake emergencies: no intruders, injuries, hospitals, police, fires, floods, accidents with people hurt, or anything that could cause real panic. Reject the brief and say why.
- No real celebrities or real named public figures in scripts or image prompts.
- Never mention any AI image app other than NinjaChat.
- Keep it light and playful. No slurs, sexual content or bullying.

### 2. NinjaChat images + app demo clip (browser automation)

- Use a **persistent Playwright browser profile** (`.browser_profile/`, gitignored). On first run, open a visible browser and pause so I can log in by hand. Never store or type my password, and never put credentials in code or config.
- Input: my source photo from `jobs/<job_id>/source.jpg` (or a path I pass in), plus `image_prompts` from the approved script.
- For each prompt: upload the photo, type the prompt, wait for the result, download it to `jobs/<job_id>/image1.png` (and `image2.png`). For image 2, start from image 1.
- **Record the app demo** for segment 2: record the first generation with Playwright's video recording, typing the prompt at a human pace (about 80 ms per character) so it reads well on screen. Save the raw clip as `jobs/<job_id>/app_demo_raw.webm`. If the web version looks too different from a phone, tell me, and I'll screen-record on my phone and drop `app_demo.mp4` in the job folder instead.
- Show me each image and let me accept it, retry, or retry with an edited prompt.
- **Fallback:** if any step fails (selector changed, timeout, CAPTCHA, login expired), stop automating, tell me exactly what happened, and let me drop the images and demo clip into the job folder by hand so the pipeline can continue. Never try to get around a CAPTCHA or bot check.

### 3. Chat simulator recording (browser automation)

- Open the simulator. Set the contact name, the script (converted to its `me:` / `them:` format), the image(s) in the right message slots, **light mode**, and a playback speed from config (default tuned so messages land about every 2 seconds).
- Use an avatar image from `assets/avatars/` if the simulator supports one.
- Start playback and record until the last message lands, plus about 1.5 seconds. Use whichever is cleanest after you explore the site: Playwright video recording, or frame capture. Crop to the chat area only (header plus messages, no browser chrome).
- Output `jobs/<job_id>/chat.mp4`.

### 4. Assembly (FFmpeg)

- Final output: always exactly **1080x1920** (9:16 vertical, social media standard), H.264, 30 fps, yuv420p, AAC audio, `jobs/<job_id>/final.mp4`. Every segment is scaled and cropped to fill 1080x1920 with no black bars, except segment 3, which intentionally sits on black.
- **Segment 1 (hook, \~4 s):** the source photo (the normal, untouched Pinterest image) and the AI image(s) full frame, so the viewer sees the before and then the NinjaChat after, scaled to cover 9:16, cutting between them about every second, ending on the AI image. Hook text burned in, styled as described above.
- **Segment 2 (app demo, \~5 s):** the demo clip, scaled to cover 9:16, trimmed to the typing plus loading part.
- **Segment 3 (chat):** the chat recording placed at the top of a black 1080x1920 frame, full width with a \~40 px margin each side, top-anchored.
- All segment lengths configurable in `config/defaults.yaml`.
- **No music.** I add the trending sound myself in-app after posting, so never add a music track.
- **Sound effects (CapCut style):** add dramatic SFX at key moments so the video works even before music. Use a small royalty-free library in `assets/sfx/` (e.g. from Pixabay or Freesound with CC0 licenses; download them during setup and log the source and license of each in `assets/sfx/LICENSES.md`). Include at least: message pop/ding, whoosh (segment transitions), vine boom (big reveal of the fake image), record scratch, dramatic dun-dun, crowd gasp, sad violin sting, and a laugh track for the reveal.
- The script drafter tags dramatic moments with an optional `sfx` field on each message (e.g. `"sfx": "vine_boom"` when the damaged car photo lands, `"sad_violin"` on "I trusted you"). Use the simulator's message timings (log when each message appears during recording) to place each effect exactly when its bubble shows. Add a soft pop on every message by default, plus a whoosh at each segment cut.
- Mix SFX at a level that leaves room for music added later (peak around -6 dB, pops quieter), and keep a clean AAC audio track so the platforms accept it.
- Target 40 to 50 seconds. Warn me if under 30 or over 60.

### 5. Ready-to-post package

In `jobs/<job_id>/post/`:

- `final.mp4`
- `captions.md` with a caption + hashtags block for each of TikTok, Instagram and YouTube Shorts (YouTube also gets a title under 100 characters), every one including `#ad`
- A reminder line at the top: "Turn on the paid partnership / branded content toggle when posting."
- When the job finishes, also print each platform's caption + hashtags in the terminal as one copy-ready block, so I can paste it straight in when I post manually.

### 6. Batch mode

`python -m pipeline batch briefs.csv` takes a CSV of briefs (`format, person, idea, source_photo`), drafts scripts for all of them, lets me approve them one by one, then runs stages 2 to 5 for each approved job. Keep a `jobs/status.json` so I can resume after a crash without redoing finished stages.

## Build order (stop and check in with me after each milestone)

1. **Explore both sites first.** Open the simulator and NinjaChat with Playwright in a visible browser, map the controls and selectors, and check whether the simulator has a built-in export or recording feature, avatar upload, and multiple image slots. Write what you find to `docs/site_notes.md` and summarize it for me before writing pipeline code. If anything here conflicts with how the sites actually work, tell me and propose a fix instead of guessing.
2. Script drafting + approval (stage 1).
3. Simulator recording (stage 3), tested with a hardcoded script and a placeholder image.
4. Assembly + post package (stages 4 and 5), tested with placeholder clips for segments 1 and 2.
5. NinjaChat automation and app demo recording (stage 2) with the manual fallback.
6. Batch mode and resume.

## Quality checks (run automatically at the end of every job)

- `ffprobe` confirms exactly 1080x1920, 30 fps, duration in range, and an audio stream with the sound effects.
- Pull frames at 1 s, 6 s, the middle and the last second to `jobs/<job_id>/checks/` and confirm: hook text visible at 1 s, app demo at 6 s, chat bubbles in the middle, last message visible at the end.
- Flag anything off instead of silently shipping it.

## Project hygiene

- Folder layout: `pipeline/` (code), `config/` (formats, defaults, examples), `assets/` (avatars, default music), `jobs/` (gitignored), `docs/`.
- `README.md` with setup steps (install, `playwright install chromium`, FFmpeg, `.env`), first-time login, and example commands.
- Clear logging for every stage, and readable error messages rather than raw stack traces.
- Keep selectors in one file so they're easy to update when a site changes.

## Reference conversations (put these in `config/examples/`)

**Pool (contact "Daddy💦🍆", 2 images):** them: did the pool guys finish / them: remember I paid for the BIG one. 20 feet / me: They just left! It's... cozy 😅 / me: \[image 1: tiny pool\] / them: WHERE IS THE REST OF IT / me: That's all of it / them: THAT IS A HOT TUB FOR ONE PERSON / me: He said 20 feet was a typo. He read it as 20 inches / them: WHO READS A POOL IN INCHES / me: He did put in a ladder tho 🪜 / them: YOU COULD STEP IN WITH ONE LEG / me: Wait / me: \[image 2: dog sitting in the pool\] / them: IS THAT ZEUS / me: He jumped in before the water was even full / me: He won't come out. He growled at the ladder / them: THAT POOL COST 18 THOUSAND DOLLARS / me: Zeus says it's worth every penny / them: ZEUS DOESN'T HAVE A JOB / me: He says he'll pay you in tennis balls / them: I DON'T WANT TENNIS BALLS / me: He already buried them in the deep end / them: OF COURSE HE DID

**Painter (contact "Yes Daddy💦🍆", 1 image):** them: Is the painter there yet? / me: ya he started an hour ago / them: Good. He said the whole ceiling would be done today / me: the whole ceiling? / them: That's what he told me / me: I'd be shocked / them: What makes you say that / me: \[image: red ceiling\] / them: WHY IS IT RED / me: he said you picked cherry / them: I PICKED WHITE / them: THE CEILING IS MEANT TO BE WHITE / me: he says white is boring / them: I DONT PAY HIM FOR HIS OPINION / me: he says it makes the kitchen feel cosy / them: IT LOOKS LIKE A BUTCHERS SHOP / them: I dont have the money to pay for his dreams of being an artist / me: hes already halfway across / them: TELL HIM TO STOP / them: THE KITCHEN IS GOING TO LOOK LIKE A FIRE TRUCK / me: ok ok / me: he said one more coat

**Windows (contact "Big Man", 1 image, reveal ending):** me: Dad the window guy finished early / them: good. did he swap the 4 old ones / me: \[image: house covered in windows\] / them: WHERE DID ALL THOSE WINDOWS COME FROM / me: He said the house was crying out for light / them: THE HOUSE WAS NOT CRYING / me: He counted. It's 41 windows now / them: I PAID FOR FOUR / me: He said the other 37 are a gift 🎁 / them: NOBODY GIFTS 37 WINDOWS / me: He also took out the wall in your office / me: The one your TV was on / them: WHERE IS MY TV / me: In a window now. The neighbours can watch the game too / them: TELL HIM TO PUT MY WALL BACK / me: He said walls are out of style / me: Mrs Jenkins already waved at me while I was making toast 😂 / them: BUY CURTAINS. ALL OF THEM / me: Ok relax I made the pic on NinjaChat 😂 / me: It's still 4 windows / them: thank god / me: He did break one tho / them: WHICH ONE / me: The bathroom 😅