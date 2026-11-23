import json
from pathlib import Path
import anthropic
from . import config

ROOT = Path(__file__).parent.parent
EXAMPLES_DIR = ROOT / "config" / "examples"

CONTENT_RULES = """
CONTENT RULES (enforce these strictly):
- No fake emergencies: no intruders, injuries, hospitals, fires, floods, accidents with people hurt.
- Police and SWAT pranks ARE allowed (e.g. a SWAT team or police outside the house). Keep them clearly a prank: nobody is hurt, arrested on camera, or shot at, and no weapon is aimed at a person.
- No real celebrities or real named public figures.
- Never mention any AI image app other than NinjaChat.
- Keep it light and playful. No slurs, sexual content, or bullying.
- Family-friendly. No real threats, no crying over injuries, nothing that reads as abuse.
"""

SCRIPT_SCHEMA = """
Each option must be valid JSON with these exact fields:
{
  "hook": "Pranking my [person] the [thing] [did X] ([context] 😭)",
  "messages": [
    {"sender": "me" | "them", "text": "...", "image": null | 1, "sfx": null | "vine_boom" | "sad_violin" | "crowd_gasp" | "record_scratch" | "dramatic_dun" | "laugh_track"}
  ],
  "image_prompts": ["one prompt for the single NinjaChat image"],
  "caption": "short funny caption",
  "hashtags": ["#ad", "#ninjachat", "#prank", ...]
}

Do NOT include contact_name here. Contact name + emoji are generated in a later step from this finished chat.

SOURCE PHOTO:
The user uploads their own source photo. image_prompts must edit THAT real photo.
- HOME PROJECT pranks: source is the space BEFORE the work. Prompt adds the fake result.
- GIFT PRANKS: source is the REAL item. Prompt replaces it with the fake item.
  Example: truck in driveway → "replace this truck with a white Toyota Prius with a red bow"
- TATTOO/HAIR/BODY: source is the clean body part. Prompt adds the fake change.
Never write a prompt that assumes the fake outcome is already in the photo.
"""

HOOK_PATTERN = (
    'Hook pattern: "Pranking my [person] the [thing/worker] [did something wrong] ([context] 😭)"\n'
    "One key word in ALL CAPS. Examples:\n"
    '- "Pranking my dad the pool is SMALLER than expected (he paid for 20 feet 😭)"\n'
    '- "Pranking my dad the painter picked the WRONG colour (he wanted white 😭💀)"\n'
    '- "Pranking my dad the window guy went TOO FAR (he\'s losing it 😭)"\n'
    "Bold white sans-serif, thick black outline, centered, ~3 lines, sits around 45-55% frame height."
)

CHAT_PATTERN = """
Prioritize believable human texting and escalation over quantity of jokes.

You are generating short fake text-message prank scripts for social media videos.
The conversation must feel believable, funny, escalating, and human — not AI-written.

STYLE RULES

1. Keep the script concise.
   - Aim for roughly 22–30 total message lines unless told otherwise.
   - Do not make the prank drag on.
   - Every line should either build suspense, escalate the situation, add a joke, or move toward the reveal.

2. Make the setup feel normal first.
   - Start with an ordinary question or update.
   - Do not immediately jump to the absurd part.
   - Let the recipient slowly realize something is wrong.

3. Build real suspense before the photo. This is mandatory — short teases are not enough.
   - Hold photo1 until the recipient has pulled it out of the sender.
   - Pattern: ordinary update → vague understatement → they push → you dodge again → they ask how bad / how many / what happened → you still don't send it → they demand the pic → THEN photo1.
   - Aim for about 8–14 messages before photo1, NOT 4–6. The goal is to build suspense, not pack in jokes.
   - The sender must not volunteer the photo. Make them ask more than once ("send me a pic" / "send it").
   - One last dodge before sending is good: "youre gonna freak out" / "kind of" / "i stopped counting".
   - Good understatements: "mostly" / "kind of" / "it got a little bigger than i planned" / "not exactly" / "i told like two people"
   - Do NOT constantly use phrases like "small update", "quick update", "minor situation"
   - Vary wording naturally between scripts.
   - After the photo, first reaction is them looking at it ("is that our street" / "what am i looking at"), not an immediate ALL CAPS scream.

4. Heighten the prank in stages.
   - Escalation should feel like: normal → concerning → absurd → peak panic → reveal.
   - Add one new complication at a time.
   - Do not start at maximum chaos.

5. Use specific funny details.
   - Prefer one memorable, specific reaction over generic yelling.
   - Example: "i do not care if the foam is biodegradable" is better than "THIS IS TERRIBLE"
   - Specificity makes the prank funnier and more believable.

6. Use caps sparingly.
   - Most messages should be lowercase or normal text.
   - Use ALL CAPS only for 1–3 peak reaction lines, NOT every single message.
   - Caps should feel earned by escalation.
   - Do not make the recipient scream in every message.

7. Make the recipient sound like a real person.
   - Reactions should be conversational, not perfectly written.
   - They can use: "what??" / "are you serious" / "please tell me you didn’t" / "why would you do that"
   - Avoid overly polished dialogue.
   - Avoid repeating the exact same reaction structure in every script.

8. Make the sender slightly too calm.
   - The sender being casual while the recipient panics is part of the humor.
   - Use mild understatement and dry responses.
   - Do not overdo jokes before the recipient believes the prank.

9. Use comedy escalation principles.
   - Heighten the consequences gradually.
   - Use incongruity: a ridiculous situation treated somewhat seriously.
   - Use callbacks when possible.
   - A late callback after the reveal can make the ending stronger.

10. Delay the reveal until peak tension.
    - Reveal only after the recipient has fully bought into the situation.
    - Usually reveal after they demand an action, phone number, explanation, or solution.
    - Example: "give me his number right now" then "ok ok i made the pic on NinjaChat 😂"

11. After the reveal, keep 2–4 short lines.
    - Recipient reacts.
    - Sender confirms everything is fine.
    - Optional callback joke at the very end.

12. Avoid repetitive AI-style wording.
    Do not repeatedly use: "small update", "quick update", "so basically", "apparently" in every script,
    "technically", "situation" over and over, excessive emojis, excessive caps,
    overly clean grammar, or exposition-heavy explanations.

13. Keep roles consistent.
    - "me" is the prank sender.
    - "them" is the person being pranked.
    - Never accidentally swap who is witnessing the event.

14. Exactly one photo in the whole chat.
    - Put it on its own message with image: 1 and text "" (this is the photo1 line).
    - Never image: 2. Never two photos.
    - Who sends it depends on who is sending the prank image, usually "me".

15. Favor realism over maximum absurdity.
    - The prank should feel believable for at least several messages.
    - The image can be ridiculous, but the explanation should initially sound plausible.

16. Keep one continuous cause. Do not switch topics mid-script.
    - Pick ONE place and ONE problem that leads to the photo.
    - Every line before photo1 must still be about that same problem.
    - Bad: open on "gutter guy / drains" then suddenly "garage situation" with no bridge.
    - Good: gutters → drains backed up → water went into the garage → then the flooded garage photo.
    - Or skip gutters entirely and open on the garage if that is what the photo shows.
    - Never introduce a second unrelated premise just to sound casual.
    - The opening line should still make sense after the photo drops.

17. Use the final AI image as the source of truth for the script.
    - Before writing the conversation, inspect the generated prank image and use its visible details to shape the story.
    - The script should explain what is actually shown in the image instead of forcing a generic scenario onto it.
    - Pull specific visual details from the image into the dialogue when useful:
      - what object is damaged, oversized, misplaced, burning, floating, etc.
      - where it is located
      - how severe it looks
      - any unusual visual detail the recipient would realistically react to
    - The recipient’s reactions should match what they can actually see.
    - Do not invent major details that contradict the image.
    - If the image is more absurd than expected, adjust the explanation and escalation around that image.
    - If the image is subtle, make the script more believable and less exaggerated.
    - The final script should feel like it was written specifically for that exact image, not from a reusable template.
    - If rule 16 and rule 17 conflict, the image wins: rewrite the setup so the cause matches the photo.

NINJACHAT REVEAL (brand, required):
- The reveal from "me" MUST contain "NinjaChat", usually like "ok ok i made the pic on NinjaChat 😂"
- Put it near peak tension, not as an early punchline.
- Then 2–4 short lines: recipient reacts, sender confirms it's fine, optional callback.

SFX:
- Tag only special moments (vine_boom when the fake image lands, sad_violin on a heartfelt line, dramatic_dun / laugh_track sparingly).
- Default pop SFX is added automatically — do not tag every line.

CONTACT NAME:
- Do not invent or include a contact_name in this pass. That comes after the script is chosen/written.

FINAL QUALITY CHECK (do this silently, then rewrite internally if needed):
- Does the setup sound natural?
- Did I hold photo1 until they asked for it more than once?
- Are there enough understatement / dodge lines before the photo, or did I send it too early?
- Does the escalation happen gradually?
- Are caps used sparingly?
- Is there at least one specific funny line?
- Does the reveal happen near peak tension?
- Is there a callback or strong final line?
- Did I avoid "small update" unless it is genuinely the best wording?
- Does this sound like real texting rather than an AI-written skit?
- Did I prioritize believable human texting and escalation over packing in extra jokes?
- Is there one continuous cause from the first line to the photo, or did I jump topics (gutters → garage)?
- If an image was attached: do the reactions match what is actually visible? Did I invent anything that contradicts it?
"""


def _load_examples() -> str:
    examples = []
    for f in sorted(EXAMPLES_DIR.glob("*.json")):
        examples.append(f.read_text())
    if not examples:
        return ""
    return (
        "Here are reference conversations. Match this texting style "
        "(normal start, long suspense before the photo, recipient has to ask for the pic, "
        "sparse caps, NinjaChat reveal at peak tension), not joke-count:\n\n" + "\n\n".join(examples)
    )


IDEA_SCHEMA = """
Each option must be valid JSON with these exact fields:
{
  "hook": "Pranking my [person] the [thing] [did X] ([context] 😭)",
  "premise": "one or two sentences: the prank angle and what the NinjaChat photo should show",
  "image_prompts": ["one prompt for the single NinjaChat image"]
}

Do NOT write a text-message conversation. Do NOT include a messages array.
Do NOT include contact_name or emojis for a contact. Those are generated later from the finished script.
The full chat is written later, after the user uploads the real NinjaChat photo.
"""


def draft_scripts(format_name: str, person: str, idea: str) -> list[dict]:
    """First Claude pass: 3 idea options only. No full chat yet."""
    client = anthropic.Anthropic(api_key=config.anthropic_key())

    prompt = f"""You are pitching prank video ideas for NinjaChat's creator campaign on TikTok/Instagram/YouTube Shorts.

Format: {format_name}
Person being pranked: {person}
Idea: {idea}

{HOOK_PATTERN}

{CONTENT_RULES}

SOURCE PHOTO / IMAGE PROMPTS:
The user uploads a real source photo. image_prompts must edit THAT photo.
- HOME PROJECT: source is the space BEFORE the work. Prompt adds the fake result.
- GIFT PRANKS: source is the REAL item. Prompt replaces it with the fake item.
- TATTOO/HAIR/BODY: source is the clean body part. Prompt adds the fake change.

This is ONLY the idea pass. Write 3 distinct directions the video could go.
Do not write any iMessage lines. Do not invent a contact name or contact emoji.
The full script comes after the NinjaChat photo exists; contact name comes after that.

Each option must follow this schema:
{IDEA_SCHEMA}

Return ONLY a JSON array of 3 objects. No markdown, no explanation."""

    ideas = None
    last_err = None
    raw = ""
    for attempt in (1, 2):
        message = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=2048,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = "".join(getattr(b, "text", "") for b in message.content)
        try:
            ideas = _parse_model_json(raw)
            if isinstance(ideas, dict):
                ideas = ideas.get("ideas") or ideas.get("options") or [ideas]
            if not isinstance(ideas, list) or not ideas or not all(isinstance(i, dict) for i in ideas):
                raise ValueError("expected a list of ideas")
            break
        except ValueError as e:  # json.JSONDecodeError is a ValueError
            last_err = e
            print(
                f"draft_scripts attempt {attempt}: unreadable reply ({e}; stop={message.stop_reason}): {raw[:300]!r}",
                flush=True,
            )
            ideas = None
    if ideas is None:
        reason = _decline_reason(raw)
        if reason:
            # Claude answered in words instead of ideas: it declined this idea.
            raise RuntimeError(
                f"Claude wouldn't write this idea: \"{reason}\" "
                "Reword the idea (or pick a different one) and start a new video."
            ) from last_err
        raise RuntimeError(
            "Claude's ideas came back in a form the app couldn't read, twice. "
            "Try again, or reword the idea."
        ) from last_err
    out = []
    for s in ideas:
        s.pop("contact_name", None)
        s["messages"] = []
        s["caption"] = s.get("caption") or ""
        s["hashtags"] = s.get("hashtags") or ["#ad", "#ninjachat"]
        out.append(_force_one_photo(s))
    return out


def _decline_reason(raw: str) -> str:
    """Claude's own short reason when it replied in prose (declined) instead of JSON."""
    text = " ".join((raw or "").split())
    if not text or text.lstrip().startswith(("[", "{", "```")):
        return ""
    import re
    sentences = re.split(r"(?<=[.!?])\s+", text)
    reason = " ".join(sentences[:2]).strip()
    if len(reason) > 260:
        reason = reason[:257].rstrip() + "..."
    return reason


def _parse_model_json(raw: str):
    """JSON from a model reply, tolerating code fences and a sentence before or after it."""
    text = (raw or "").strip()
    if "```" in text:
        parts = text.split("```")
        if len(parts) >= 3:
            text = parts[1]
            if text.lstrip().lower().startswith("json"):
                text = text.lstrip()[4:]
    text = text.strip()
    try:
        return json.loads(text)
    except ValueError:
        pass
    starts = [i for i in (text.find("["), text.find("{")) if i != -1]
    if not starts:
        raise ValueError("no JSON in the reply")
    start = min(starts)
    end = text.rfind("]" if text[start] == "[" else "}")
    if end <= start:
        raise ValueError("reply JSON is cut off")
    return json.loads(text[start : end + 1])


def image_fingerprint(path: Path | None) -> str:
    if not path or not Path(path).exists():
        return ""
    st = Path(path).stat()
    return f"{Path(path).name}:{st.st_size}:{st.st_mtime_ns}"


def _vision_block(path: Path) -> dict:
    import base64
    import io
    from PIL import Image

    img = Image.open(path)
    if img.mode != "RGB":
        img = img.convert("RGB")
    img.thumbnail((1568, 1568))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85, optimize=True)
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": "image/jpeg",
            "data": base64.b64encode(buf.getvalue()).decode("ascii"),
        },
    }


def rewrite_script_from_image(
    script: dict,
    prank_image: Path,
    source_image: Path | None = None,
    brief: dict | None = None,
) -> dict:
    """First (and only) full-script pass: write the chat from the NinjaChat photo."""
    brief = brief or {}
    client = anthropic.Anthropic(api_key=config.anthropic_key())
    examples = _load_examples()
    content = [
        {
            "type": "text",
            "text": "This is the FINAL NinjaChat prank image. It is the source of truth. Inspect it before writing any messages.",
        },
        _vision_block(prank_image),
    ]
    if source_image and Path(source_image).exists():
        content.extend([
            {
                "type": "text",
                "text": "This is the original source photo before the prank edit. Use it only to see what changed.",
            },
            _vision_block(source_image),
        ])

    content.append({
        "type": "text",
        "text": f"""Write the full prank text-message script now. There is no earlier chat draft to reuse.

Person being pranked: {brief.get("person") or "them"}
User's original idea: {brief.get("idea") or ""}
Chosen direction / hook: {script.get("hook") or ""}
Premise: {script.get("premise") or ""}
Image prompt used: {"; ".join(script.get("image_prompts") or [])}

{HOOK_PATTERN}

{CHAT_PATTERN}

{CONTENT_RULES}

{examples}

This is the first time the conversation is written. Look at the prank image and write the chat about what is actually in that photo. Do not invent a generic script and paste the image into it.
Do not include contact_name — that is generated after this chat exists.

Return ONLY one JSON object matching this schema:
{SCRIPT_SCHEMA}

Keep image_prompts as {json.dumps(script.get("image_prompts") or [])}.
The messages array is the script. No markdown, no explanation.""",
    })

    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=8192,
        messages=[{"role": "user", "content": content}],
    )
    updated = _parse_model_json(message.content[0].text)
    if not isinstance(updated, dict) or not updated.get("messages"):
        raise ValueError("Claude did not return a full script from the photo")
    updated["image_prompts"] = script.get("image_prompts") or updated.get("image_prompts") or []
    updated.pop("contact_name", None)
    if script.get("hook") and not updated.get("hook"):
        updated["hook"] = script["hook"]
    return _force_one_photo(updated)


def _plain_person_label(person: str) -> str:
    """Brief person → plain contact text only (e.g. dad → Dad). No scenario words."""
    raw = (person or "").strip() or "Contact"
    return raw[:1].upper() + raw[1:] if raw else "Contact"


def _emojis_only(text: str) -> str:
    """Keep trailing emoji / symbol characters; drop letters and scenario words."""
    import re
    # Emoji + common pictographic / modifier ranges (plus a few symbols people save in contacts)
    parts = re.findall(
        r"[\U0001F300-\U0001FAFF\U00002700-\U000027BF\U0001F1E0-\U0001F1FF"
        r"\U00002600-\U000026FF\U0000FE0F\U0000200D]+",
        text or "",
    )
    return "".join(parts)[:8]


def generate_contact_name(script: dict, brief: dict | None = None) -> str:
    """Contact text = plain brief person; only emoji reflects the finished script."""
    brief = brief or {}
    person = (brief.get("person") or "").strip() or "them"
    base = _plain_person_label(person)
    lines = []
    for m in script.get("messages") or []:
        who = "me" if m.get("sender") == "me" else "them"
        if m.get("image"):
            lines.append(f"{who}: photo1")
        else:
            lines.append(f"{who}: {m.get('text') or ''}")
    chat = "\n".join(lines)
    prompt = f"""Pick emoji(s) for this iMessage contact. The display name text is FIXED.

Fixed contact text (do not change, do not add words before/after it): {base}
Hook: {script.get("hook") or ""}
Premise: {script.get("premise") or ""}

Finished chat:
{chat}

Return ONLY a JSON object: {{"emojis": "..."}}

Rules:
- the contact name stays exactly base, never invent labels like dragon dad, pool dad, daddy, or big man. Do not combine scenario words with the same. Scenario flavor goes only in emoji.
- Fixed contact text value is: {base}
- "emojis" = 1–2 emoji characters that fit THIS script's context (or "" if none fit).
- No hardcoded person→emoji map (no default dad→palm tree).
- No letters, no words, no markdown, no explanation — only emoji characters in the value (or empty)."""

    client = anthropic.Anthropic(api_key=config.anthropic_key())
    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=40,
        messages=[{"role": "user", "content": prompt}],
    )
    data = _parse_model_json(message.content[0].text)
    raw = ""
    if isinstance(data, dict):
        raw = (data.get("emojis") or data.get("contact_name") or "").strip()
    elif isinstance(data, str):
        raw = data.strip()
    emoji = _emojis_only(raw)
    return f"{base}{emoji}" if emoji else base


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
    all_text = " ".join((m.get("text") or "") for m in script.get("messages", []))
    all_text += " " + (script.get("hook") or "")
    all_text += " " + (script.get("premise") or "")

    banned_phrases = [
        ("hospital", "no fake emergencies"),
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

    if script.get("messages"):
        me_messages = [m.get("text", "").lower() for m in script.get("messages", []) if m.get("sender") == "me"]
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
        print(f"Hook:    {s.get('hook', '')}")
        print(f"Contact: {s.get('contact_name', '')}")
        if s.get("premise"):
            print(f"Premise: {s['premise']}")
        if s.get("caption"):
            print(f"Caption: {s['caption']}")
        if s.get("hashtags"):
            print(f"Tags:    {' '.join(s['hashtags'])}")
        print(f"\nImage prompts:")
        for j, p in enumerate(s.get("image_prompts", []), 1):
            print(f"  {j}. {p}")
        messages = s.get("messages") or []
        if messages:
            print(f"\nMessages ({len(messages)}):")
            for m in messages:
                tag = "[IMG]" if m.get("image") else ""
                sfx = f"[{m['sfx']}]" if m.get("sfx") else ""
                sender = "ME  " if m.get("sender") == "me" else "THEM"
                print(f"  {sender}: {m.get('text', '')} {tag}{sfx}")

        violations = check_content_rules(s)
        if violations:
            print(f"\nWARNING -- content rule violations:")
            for v in violations:
                print(f"  - {v}")
