"""CLI entry point: python -m pipeline <command>"""
import json
import asyncio
import typer
from pathlib import Path
from typing import Optional

from . import config as cfg
from . import jobs
from . import draft
from . import ninjachat
from . import simulator
from . import assemble
from . import post

app = typer.Typer(help="NinjaChat UGC video pipeline")
ROOT = Path(__file__).parent.parent


@app.command()
def new(
    format: str = typer.Option("home_project", help="Format name from config/formats.yaml"),
    person: str = typer.Option(..., help="Who is being pranked, e.g. 'dad'"),
    idea: str = typer.Option(..., help="The prank idea"),
    photo_path: Optional[Path] = typer.Option(None, help="Use this image as source photo"),
):
    """Create a new video job from a brief."""
    job_id = jobs.new_job("Cole")
    job_d = jobs.job_dir(job_id)
    print(f"\nJob ID: {job_id}")
    print(f"Job folder: {job_d}\n")

    defaults = cfg.defaults()

    # Stage 1: Draft scripts
    if not jobs.is_done(job_id, "scripts"):
        jobs.mark(job_id, "scripts", "in_progress")
        print("Drafting 3 idea options with Claude...\n")
        scripts = draft.draft_scripts(format, person, idea)
        draft.print_scripts(scripts)

        scripts_path = job_d / "scripts.json"
        scripts_path.write_text(json.dumps(scripts, indent=2, ensure_ascii=False))

        while True:
            choice = input("\nPick an idea (1/2/3), 'r' to regenerate, or 'q' to quit: ").strip().lower()
            if choice == "q":
                raise typer.Exit()
            if choice == "r":
                print("\nRegenerating...\n")
                scripts = draft.draft_scripts(format, person, idea)
                draft.print_scripts(scripts)
                scripts_path.write_text(json.dumps(scripts, indent=2, ensure_ascii=False))
                continue
            if choice in ("1", "2", "3"):
                chosen = scripts[int(choice) - 1]
                chosen["messages"] = []
                break
            print("Enter 1, 2, 3, r, or q.")

        jobs.save_job_meta(job_id, {"script": chosen, "format": format, "person": person, "idea": idea})
        jobs.mark(job_id, "scripts", "done")
        print(f"\nScript saved.")
    else:
        chosen = jobs.load_job_meta(job_id)["script"]

    # Stage 1b: Source photo
    if not jobs.is_done(job_id, "source_photo"):
        jobs.mark(job_id, "source_photo", "in_progress")
        if photo_path:
            src = job_d / "source.jpg"
            import shutil
            shutil.copy(photo_path, src)
            print(f"Using provided photo: {src}")
        else:
            manual_src = job_d / "source.jpg"
            if manual_src.exists():
                print(f"Found existing source.jpg: {manual_src}")
                src = manual_src
            else:
                print("Drop your source.jpg in the job folder.")
                input("Press Enter when ready...")
                src = job_d / "source.jpg"

        jobs.save_job_meta(job_id, {**jobs.load_job_meta(job_id), "source_photo": str(src)})
        jobs.mark(job_id, "source_photo", "done")

    # Stage 2: NinjaChat (manual)
    if not jobs.is_done(job_id, "ninjachat"):
        jobs.mark(job_id, "ninjachat", "in_progress")
        meta = jobs.load_job_meta(job_id)
        src = Path(meta.get("source_photo", job_d / "source.jpg"))
        ai_images = ninjachat.manual_step(job_d, chosen.get("image_prompts", []), src)
        jobs.save_job_meta(job_id, {**meta, "ai_images": [str(p) for p in ai_images]})
        jobs.mark(job_id, "ninjachat", "done")
    else:
        meta = jobs.load_job_meta(job_id)
        ai_images = [Path(p) for p in meta.get("ai_images", [])]
        src = Path(meta.get("source_photo", job_d / "source.jpg"))

    # Rewrite chat from the actual NinjaChat image
    prank_img = next((p for p in (ai_images or []) if p.exists()), None)
    if prank_img:
        fp = draft.image_fingerprint(prank_img)
        meta = jobs.load_job_meta(job_id)
        if fp and fp != meta.get("script_grounded_image"):
            print("\nRewriting script from the NinjaChat image...")
            try:
                chosen = draft.rewrite_script_from_image(
                    chosen,
                    prank_img,
                    src if src.exists() else None,
                    {"format": format, "person": person, "idea": idea},
                )
                jobs.save_job_meta(job_id, {
                    **jobs.load_job_meta(job_id),
                    "script": chosen,
                    "script_grounded_image": fp,
                    "contact_from_script": False,
                })
            except Exception as e:
                print(f"Could not rewrite from image ({e}). Using the draft script.")

    if chosen.get("messages") and not (chosen.get("contact_name") or "").strip():
        print("\nNaming the contact from this script...")
        try:
            chosen["contact_name"] = draft.generate_contact_name(
                chosen,
                {"format": format, "person": person, "idea": idea},
            )
            jobs.save_job_meta(job_id, {
                **jobs.load_job_meta(job_id),
                "script": chosen,
                "contact_from_script": True,
            })
            print(f"Contact: {chosen['contact_name']}")
        except Exception as e:
            print(f"Could not invent a contact name ({e}).")
            raise

    # Stage 3: Chat simulator recording
    if not jobs.is_done(job_id, "chat"):
        jobs.mark(job_id, "chat", "in_progress")
        print("\nRecording chat simulator...")
        chat_video, timings = asyncio.run(simulator.record_chat(
            job_d,
            chosen.get("contact_name") or "Contact",

            simulator.one_photo_messages(chosen["messages"]),
            simulator.chat_image_paths(src, ai_images, chosen["messages"]),
            speed=defaults["chat"]["playback_speed"],
        ))
        meta = jobs.load_job_meta(job_id)
        jobs.save_job_meta(job_id, {**meta, "sfx_timings": timings})
        jobs.mark(job_id, "chat", "done")
    else:
        chat_video = job_d / "chat.mp4"
        meta = jobs.load_job_meta(job_id)
        timings = meta.get("sfx_timings", [])

    # Stage 4: Assembly
    if not jobs.is_done(job_id, "assemble"):
        jobs.mark(job_id, "assemble", "in_progress")
        print("\nAssembling video with FFmpeg...")
        meta = jobs.load_job_meta(job_id)
        src = Path(meta.get("source_photo", job_d / "source.jpg"))
        ai_images = [Path(p) for p in meta.get("ai_images", [])]
        final = assemble.assemble(
            job_d, src, ai_images, chat_video,
            chosen["hook"], timings, defaults,
        )
        print(f"\nFinal video: {final}")
        jobs.mark(job_id, "assemble", "done")

    # Stage 5: Post package
    if not jobs.is_done(job_id, "post"):
        jobs.mark(job_id, "post", "in_progress")
        meta = jobs.load_job_meta(job_id)
        final_script = meta.get("script") or chosen
        post.build_package(job_d, final_script, brief=meta.get("brief"))
        jobs.save_job_meta(job_id, {**jobs.load_job_meta(job_id), "script": final_script})
        jobs.mark(job_id, "post", "done")

    print(f"\nDone! Job {job_id} complete.")


@app.command()
def batch(
    csv_file: Path = typer.Argument(..., help="CSV with columns: format, person, idea, source_photo"),
):
    """Run multiple jobs from a CSV file."""
    import csv

    with open(csv_file) as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    print(f"Found {len(rows)} briefs in {csv_file}")

    for i, row in enumerate(rows, 1):
        print(f"\n{'='*60}")
        print(f"Brief {i}/{len(rows)}: {row.get('idea','')}")
        print("=" * 60)

        photo_path = Path(row["source_photo"]) if row.get("source_photo") else None
        try:
            new(
                format=row.get("format", "home_project"),
                person=row.get("person", "dad"),
                idea=row.get("idea", ""),
                photo_path=photo_path,
            )
        except Exception as e:
            print(f"ERROR on brief {i}: {e}")
            cont = input("Continue to next brief? (y/n): ").strip().lower()
            if cont != "y":
                break


@app.command()
def explore():
    """Milestone 1: Open the simulator in a visible browser to map selectors."""
    import asyncio
    from playwright.async_api import async_playwright

    async def _explore():
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=False)
            page = await browser.new_page()
            print(f"\nOpening simulator: {simulator.sel.SIMULATOR_URL}")
            await page.goto(simulator.sel.SIMULATOR_URL)
            print("\nBrowser is open. Explore the site, note selectors, then close the browser.")
            print("Update pipeline/selectors.py with what you find.")
            await page.wait_for_event("close", timeout=0)
            await browser.close()

    asyncio.run(_explore())


if __name__ == "__main__":
    app()
