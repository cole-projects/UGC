import json
from pathlib import Path
import anthropic
from . import config

ROOT = Path(__file__).parent.parent
EXAMPLES_DIR = ROOT / "config" / "examples"

CONTENT_RULES = """
CONTENT RULES (enforce these strictly):
- No fake emergencies: no intruders, injuries, hospitals, police, fires, floods, accidents with people hurt.
- No real celebrities or real named public figures.
- Never mention any AI image app other than NinjaChat.
- Keep it light and playful. No slurs, sexual content, or bullying.
- Family-friendly. No real threats, no crying over injuries, nothing that reads as abuse.
"""

SCRIPT_SCHEMA = """
Each option must be valid JSON with these exact fields:
{
  "hook": "Pranking my [person] the [thing] [did X] ([context] 😭)",
  "contact_name": "e.g. Daddy💦🍆 or Big Man",
  "messages": [
    {"sender": "me" | "them", "text": "...", "image": null | 1, "sfx": null | "vine_boom" | "sad_violin" | "crowd_gasp" | "record_scratch" | "dramatic_dun" | "laugh_track"}
  ],
  "image_prompts": ["one prompt for the single NinjaChat image"],
  "caption": "short funny caption",
  "hashtags": ["#ad", "#ninjachat", "#prank", ...],
  "pinterest_searches": ["search term 1", "search term 2", "search term 3"],
  "photo_description": "one line describing the ideal source photo"
}

PINTEREST_SEARCH_RULES:
- CRITICAL: The source photo is the REAL thing -- what the situation actually looks like BEFORE the prank edit.
- For HOME PROJECT pranks (pool, painter, windows): source = the space BEFORE the work (empty backyard, plain kitchen, normal house front). NinjaChat adds the fake result.
- For GIFT PRANKS (fake car, fake purchase): source = the REAL gift being given (the actual truck, the actual item). NinjaChat REPLACES it with the fake item shown to the parent.
  Example: "I got dad a Prius but it's really a truck" → source photo = truck in driveway, NinjaChat prompt = "replace this truck with a white Toyota Prius with a red bow"
- For TATTOO/HAIR/BODY pranks: source = the person's clean body part. NinjaChat adds the fake change.
- Pinterest search terms must match the SOURCE (the real thing), never the prank outcome.
- For gift pranks: search for the REAL item ("pickup truck parked driveway", "ford f150 suburban street")
- For home project pranks: search for the SPACE before work ("empty backyard patio", "plain white kitchen walls")
- NEVER search for the fake item (the Prius, the tattoo sleeve, the red ceiling)
}
"""

HOOK_PATTERN = (
    'Hook pattern: "Pranking my [person] the [thing/worker] [did something wrong] ([context] 😭)"\n'
    "One key word in ALL CAPS. Examples:\n"
    '- "Pranking my dad the pool is SMALLER than expected (he paid for 20 feet 😭)"\n'
    '- "Pranking my dad the painter picked the WRONG colour (he wanted white 😭💀)"\n'
    '- "Pranking my dad the window guy went TOO FAR (he\'s losing it 😭)"\n'
    "Bold white sans-serif, thick black outline, centered, ~3 lines, sits around 45-55% frame height."
)

CHAT_PATTERN = (
    "Script pattern:\n"
    "- 14 to 22 messages total\n"
    "- 'me' stays calm, casual, lowercase, blames the worker with absurd excuses\n"
    "- The parent escalates fast, mostly ALL CAPS\n"
    "- NEVER send the image immediately after the teaser -- always have the parent react with suspicion FIRST, then send the image. Example: me: 'small update though' → them: 'oh jeez what did u do this time' → me: [photo]\n"
    "- Exactly one photo in the whole chat, as image: 1. Never image: 2. Never two photos.\n"
    "- Contact name should always be 'Dad 🌴' when pranking dad\n"
    "- Emotional arc: shock -> anger -> real hurt/disappointment -> guilt -> reveal releases tension\n"
    "- ALWAYS end with the NinjaChat reveal. The second-to-last or last message from 'me' MUST contain 'NinjaChat' and be something like 'ok relax I made the pic on NinjaChat 😂'. This is non-negotiable -- it's a brand requirement and the product mention. After the reveal, add 1-2 more messages for the reaction (parent relief + small twist, e.g. 'thank god' / 'he did scratch it a little tho' / 'WHICH PART').\n"
    "- Tag dramatic moments with sfx field (vine_boom when fake image lands, sad_violin on heartfelt line)\n"
    "- Default pop SFX on every message is added automatically -- only tag special moments"
)


def _load_examples() -> str:
    examples = []
    for f in sorted(EXAMPLES_DIR.glob("*.json")):
        examples.append(f.read_text())
    if not examples:
        return ""
    return "Here are reference conversations as few-shot examples:\n\n" + "\n\n".join(examples)


def draft_scripts(format_name: str, person: str, idea: str) -> list[dict]:
    client = anthropic.Anthropic(api_key=config.anthropic_key())
    examples = _load_examples()

    prompt = f"""You are writing prank video scripts for NinjaChat's creator campaign on TikTok/Instagram/YouTube Shorts.

Format: {format_name}
Person being pranked: {person}
Idea: {idea}

{HOOK_PATTERN}

{CHAT_PATTERN}

{CONTENT_RULES}

{examples}

Draft exactly 3 distinct script options. Each must follow this schema:
{SCRIPT_SCHEMA}

Return ONLY a JSON array of 3 objects. No markdown, no explanation."""

    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )

    raw = message.content[0].text.strip()
    # Strip markdown code fences if model wraps output
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    scripts = json.loads(raw)
    return [_force_one_photo(s) for s in scripts]


def _one_photo_messages(messages: list) -> list:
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


def _force_one_photo(script: dict) -> dict:
    prompts = [p for p in (script.get("image_prompts") or []) if p]
    if len(prompts) > 1:
        script["image_prompts"] = [" Then ".join(prompts)]
    script["messages"] = _one_photo_messages(script.get("messages") or [])
    return script


def captions_for_final(script: dict, brief: dict | None = None) -> dict:
    """Write caption + hashtags from the finished chat, not the first draft."""
    brief = brief or {}
    lines = []
    for m in script.get("messages") or []:
        who = "me" if m.get("sender") == "me" else "them"
        if m.get("image"):
            lines.append(f"{who}: [photo]")
        else:
            lines.append(f"{who}: {m.get('text') or ''}")
    chat = "\n".join(lines)
    prompt = f"""The video is finished. Write the caption and hashtags from this FINAL version of the prank, not any earlier draft.

Person pranked: {brief.get("person") or script.get("contact_name") or "them"}
Original idea: {brief.get("idea") or ""}
On-screen hook: {script.get("hook") or ""}
Contact name in iMessage: {script.get("contact_name") or ""}
NinjaChat image: {"; ".join(script.get("image_prompts") or [])}

Final chat in the video:
{chat}

Return ONLY JSON with no markdown:
{{"caption": "short funny caption that matches THIS final chat", "hashtags": ["#ad", "#ninjachat", "..."]}}

Rules:
- Caption is 1-2 short lines, casual, emoji ok, matches the actual punchline/reveal in this chat
- Always include #ad and #ninjachat
- 5 to 8 hashtags total, relevant to this specific prank
- Never mention any AI app except NinjaChat
"""
    try:
        client = anthropic.Anthropic(api_key=config.anthropic_key())
        message = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=400,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = message.content[0].text.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        data = json.loads(raw)
        caption = (data.get("caption") or "").strip()
        tags = [t if str(t).startswith("#") else f"#{t}" for t in (data.get("hashtags") or [])]
        tags = [t.replace(" ", "") for t in tags if t]
        for required in ("#ad", "#ninjachat"):
            if required.lower() not in [t.lower() for t in tags]:
                tags.insert(0, required)
        if caption:
            return {"caption": caption, "hashtags": tags}
    except Exception:
        pass
    return {
        "caption": script.get("caption") or (script.get("hook") or "").strip(),
        "hashtags": script.get("hashtags") or ["#ad", "#ninjachat", "#prank"],
    }


def check_content_rules(script: dict) -> list[str]:
    """Returns a list of violations. Empty list means pass."""
    violations = []
    all_text = " ".join(m["text"] for m in script.get("messages", []))
    all_text += " " + script.get("hook", "")

    banned_phrases = [
        ("hospital", "no fake emergencies"),
        ("police", "no fake emergencies"),
        ("fire truck", "no fake emergencies"),
        ("ambulance", "no fake emergencies"),
        ("injured", "no fake emergencies"),
        ("midjourney", "only NinjaChat for AI images"),
        ("dall-e", "only NinjaChat for AI images"),
        ("stable diffusion", "only NinjaChat for AI images"),
    ]
    for phrase, reason in banned_phrases:
        if phrase.lower() in all_text.lower():
            violations.append(f"'{phrase}' found -- {reason}")

    prompts = script.get("image_prompts", [])
    for prompt in prompts:
        for phrase, reason in banned_phrases:
            if phrase.lower() in prompt.lower():
                violations.append(f"image_prompt: '{phrase}' -- {reason}")

    # Must end with NinjaChat reveal
    me_messages = [m["text"].lower() for m in script.get("messages", []) if m["sender"] == "me"]
    if not any("ninjachat" in t for t in me_messages):
        violations.append("missing NinjaChat reveal -- script must end with 'ok relax I made the pic on NinjaChat 😂'")

    if "#ad" not in script.get("hashtags", []):
        violations.append("missing #ad in hashtags")
    if "#ninjachat" not in script.get("hashtags", []):
        violations.append("missing #ninjachat in hashtags")

    return violations


def print_scripts(scripts: list[dict]):
    for i, s in enumerate(scripts, 1):
        print(f"\n{'='*60}")
        print(f"OPTION {i}")
        print(f"{'='*60}")
        print(f"Hook:    {s['hook']}")
        print(f"Contact: {s['contact_name']}")
        print(f"Caption: {s['caption']}")
        print(f"Tags:    {' '.join(s['hashtags'])}")
        print(f"\nImage prompts:")
        for j, p in enumerate(s.get("image_prompts", []), 1):
            print(f"  {j}. {p}")
        print(f"\nPinterest searches:")
        for term in s.get("pinterest_searches", []):
            print(f"  - {term}")
        print(f"Photo: {s.get('photo_description', '')}")
        print(f"\nMessages ({len(s['messages'])}):")
        for m in s["messages"]:
            tag = "[IMG]" if m.get("image") else ""
            sfx = f"[{m['sfx']}]" if m.get("sfx") else ""
            sender = "ME  " if m["sender"] == "me" else "THEM"
            print(f"  {sender}: {m['text']} {tag}{sfx}")

        violations = check_content_rules(s)
        if violations:
            print(f"\nWARNING -- content rule violations:")
            for v in violations:
                print(f"  - {v}")
