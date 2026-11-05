#!/usr/bin/env python3
"""Launch the NinjaChat pipeline web UI."""
import os
import uvicorn

port = int(os.environ.get("PORT", "8000"))

if not os.environ.get("RAILWAY_ENVIRONMENT"):
    import threading, time, webbrowser

    def open_browser():
        time.sleep(1.2)
        webbrowser.open(f"http://localhost:{port}")

    threading.Thread(target=open_browser, daemon=True).start()

uvicorn.run("web.app:app", host="0.0.0.0", port=port, reload=False)
