"""
Milestone 1: Explore the iMessage simulator and extract selectors.
Saves a screenshot and full element map to docs/site_notes.md
"""
import asyncio
import json
from pathlib import Path
from playwright.async_api import async_playwright

SIMULATOR_URL = "https://project-fcz9u.vercel.app/v1"
OUT_DIR = Path(__file__).parent / "docs"
OUT_DIR.mkdir(exist_ok=True)


async def explore():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False, slow_mo=500)
        context = await browser.new_context(viewport={"width": 1400, "height": 900})
        page = await context.new_page()

        print(f"Opening {SIMULATOR_URL}...")
        await page.goto(SIMULATOR_URL, wait_until="networkidle")
        await page.wait_for_timeout(2000)

        # Screenshot of initial state
        await page.screenshot(path=str(OUT_DIR / "simulator_initial.png"), full_page=True)
        print("Screenshot saved: docs/simulator_initial.png")

        # Extract all interactive elements
        elements = await page.evaluate("""() => {
            const results = [];
            const selectors = [
                'input', 'textarea', 'button', 'select',
                '[contenteditable]', '[role="button"]',
                '[role="textbox"]', '[role="switch"]',
                'label', '[class*="toggle"]', '[class*="mode"]',
                '[class*="speed"]', '[class*="play"]',
                '[class*="contact"]', '[class*="name"]',
                '[class*="script"]', '[class*="message"]',
                '[class*="image"]', '[class*="upload"]',
                '[class*="avatar"]', '[class*="dark"]',
                '[class*="light"]', '[class*="record"]',
                '[class*="export"]', '[class*="download"]'
            ];
            const seen = new Set();
            selectors.forEach(sel => {
                document.querySelectorAll(sel).forEach(el => {
                    if (seen.has(el)) return;
                    seen.add(el);
                    const rect = el.getBoundingClientRect();
                    if (rect.width === 0 && rect.height === 0) return;
                    results.push({
                        tag: el.tagName.toLowerCase(),
                        type: el.type || null,
                        id: el.id || null,
                        name: el.name || null,
                        placeholder: el.placeholder || null,
                        className: el.className || null,
                        textContent: (el.textContent || '').trim().slice(0, 80),
                        ariaLabel: el.getAttribute('aria-label'),
                        role: el.getAttribute('role'),
                        x: Math.round(rect.x),
                        y: Math.round(rect.y),
                        w: Math.round(rect.width),
                        h: Math.round(rect.height),
                    });
                });
            });
            return results;
        }""")

        print(f"\nFound {len(elements)} interactive elements on initial load.")

        # Try scrolling / looking for hidden panels
        await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        await page.wait_for_timeout(1000)
        await page.screenshot(path=str(OUT_DIR / "simulator_scrolled.png"), full_page=True)

        # Get page title and URL
        title = await page.title()
        url = page.url

        # Look for any iframes
        frames = page.frames
        frame_urls = [f.url for f in frames if f.url != url]

        # Get all text visible on the page (labels, headings)
        page_text = await page.evaluate("""() => {
            return Array.from(document.querySelectorAll('h1,h2,h3,h4,label,p,span'))
                .map(el => el.textContent.trim())
                .filter(t => t.length > 1 && t.length < 200)
                .slice(0, 60);
        }""")

        # Check for export/download button
        export_els = await page.query_selector_all('[class*="export"],[class*="download"],[class*="record"]')
        export_info = []
        for el in export_els:
            txt = await el.text_content()
            cls = await el.get_attribute("class")
            export_info.append({"text": txt, "class": cls})

        await browser.close()

        # Write site notes
        notes = f"""# Simulator Site Notes

URL: {url}
Title: {title}

## Frames
{json.dumps(frame_urls, indent=2)}

## Page Text (labels, headings)
{chr(10).join(f'- {t}' for t in page_text if t)}

## Export/Download/Record Elements
{json.dumps(export_info, indent=2)}

## All Interactive Elements ({len(elements)} total)

```json
{json.dumps(elements, indent=2)}
```
"""
        notes_path = OUT_DIR / "site_notes.md"
        notes_path.write_text(notes)
        print(f"\nSite notes saved to {notes_path}")

        # Print summary to terminal
        print("\n=== ELEMENT SUMMARY ===")
        for el in elements:
            label = (
                el.get("placeholder") or
                el.get("ariaLabel") or
                el.get("textContent") or
                el.get("className", "")[:40]
            )
            print(f"  <{el['tag']}> id={el['id']} type={el['type']} | {label[:60]}")

        print(f"\nScreenshots: docs/simulator_initial.png, docs/simulator_scrolled.png")
        return elements, page_text


if __name__ == "__main__":
    asyncio.run(explore())
