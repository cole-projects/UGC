# All site selectors in one place -- update here when a site changes.
# Verified via Milestone 1 exploration of https://project-fcz9u.vercel.app/v1

SIMULATOR_URL = "https://project-fcz9u.vercel.app/v1"

SIMULATOR = {
    # Welcome modal -- must dismiss first
    "get_started_button": "button:has-text('Get Started')",

    # Left panel controls
    "contact_name_input": "input[placeholder='Enter contact name']",
    "script_textarea": "textarea",
    "add_image_button": "button:has-text('Add image')",
    "speed_slider": "input[type='range']",
    "light_mode_button": "button:has-text('Light')",
    "dark_mode_button": "button:has-text('Dark')",
    "device_size_select": "select",

    # Playback
    "play_button": "button:has-text('Play')",
    "start_preview_button": "button:has-text('Start Preview')",

    # Export (screenshot only -- video is recorded externally)
    "photo_export_button": "button:has-text('Photo')",

    # Phone preview region (right panel) -- approximate, used for cropping
    # Playwright records full viewport; FFmpeg crops to this region
    "preview_panel_selector": "div.phone-preview, div[class*='phone'], div[class*='preview']",
}

# NinjaChat is manual -- no selectors needed.
NINJACHAT = {
    "note": "NinjaChat is an iPhone app. Cole edits images manually and AirDrops to Mac."
}
