#!/usr/bin/env python3
"""Launch the NinjaChat pipeline web UI."""
import webbrowser, threading, time, uvicorn

def open_browser():
    time.sleep(1.2)
    webbrowser.open("http://localhost:8000")

threading.Thread(target=open_browser, daemon=True).start()
uvicorn.run("web.app:app", host="0.0.0.0", port=8000, reload=False)
