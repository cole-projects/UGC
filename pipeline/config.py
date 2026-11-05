import os
import yaml
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).parent.parent
load_dotenv(ROOT / ".env")

def load_yaml(path: Path) -> dict:
    with open(path) as f:
        return yaml.safe_load(f)

def defaults() -> dict:
    return load_yaml(ROOT / "config" / "defaults.yaml")

def formats() -> dict:
    return load_yaml(ROOT / "config" / "formats.yaml")["formats"]

def anthropic_key() -> str:
    key = os.getenv("ANTHROPIC_API_KEY")
    if not key:
        raise RuntimeError("ANTHROPIC_API_KEY not set in .env")
    return key

def search_key() -> tuple[str, str]:
    """Returns (provider, key). Prefers Brave, falls back to SerpAPI."""
    brave = os.getenv("BRAVE_API_KEY")
    if brave:
        return "brave", brave
    serp = os.getenv("SERPAPI_KEY")
    if serp:
        return "serpapi", serp
    raise RuntimeError("No search API key found. Set BRAVE_API_KEY or SERPAPI_KEY in .env")
