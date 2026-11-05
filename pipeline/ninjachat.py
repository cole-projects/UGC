from pathlib import Path


def manual_step(job_dir: Path, image_prompts: list[str], source_photo: Path):
    """Pause the pipeline and guide Cole through the manual NinjaChat step."""
    print("\n" + "=" * 60)
    print("NINJACHAT STEP (manual -- do this on your iPhone)")
    print("=" * 60)
    print(f"\nSource photo: {source_photo}")
    print("\nImage prompts:")
    for i, prompt in enumerate(image_prompts, 1):
        print(f"  {i}. {prompt}")

    print("\nSteps:")
    print("  1. Open NinjaChat on your iPhone")
    print("  2. Load the source photo above")
    print("  3. Type prompt 1, generate, save the result")
    if len(image_prompts) > 1:
        print("  4. Load the result from step 3 as your new photo")
        print("  5. Type prompt 2, generate, save the result")

    print("\nDrop your files into the job folder:")
    for i in range(1, len(image_prompts) + 1):
        required = "(required)" if i == 1 else "(optional)"
        print(f"  {job_dir}/image{i}.png  {required}")

    print("\nTip: AirDrop from iPhone -> Mac, then drag into the folder above.")
    print("     Or save to iCloud Photos and download on Mac.")

    input("\nPress Enter when you've dropped the files in...")

    # Verify files exist
    missing = []
    image1 = job_dir / "image1.png"
    if not image1.exists():
        # Also accept .jpg
        image1_jpg = job_dir / "image1.jpg"
        if image1_jpg.exists():
            image1_jpg.rename(image1)
        else:
            missing.append("image1.png")

    if missing:
        print(f"\nStill missing: {', '.join(missing)}")
        print("Drop the file(s) in, then press Enter.")
        input()

    images = []
    for i in range(1, len(image_prompts) + 1):
        p = job_dir / f"image{i}.png"
        if p.exists():
            images.append(p)

    print(f"\nFound {len(images)} image(s). Continuing...")
    return images
