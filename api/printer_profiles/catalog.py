"""Discover manufacturer directories and their declarative model profiles."""
from pathlib import Path
import portable as p

PROFILE_DIR = Path(__file__).with_name("profiles")

def profiles():
    entries = []
    for folder in sorted(PROFILE_DIR.iterdir()):
        if not folder.is_dir() or folder.is_symlink():
            continue
        manufacturer = p.read(folder / "manufacturer.json")
        models = [p.read(path) for path in sorted((folder / "models").glob("*.json"))]
        # Stable order for the existing model selector (Pro before Plus).
        models.sort(key=lambda model: (not bool(model.get("z_max")), model.get("z_max", {}).get("lte", float("inf")), model["id"]))
        entries.append({"manufacturer": manufacturer, "models": models})
    for entry in entries:
        entry["models"].append({"id":"other","name":"Other model"})
    entries.append({"manufacturer":{"id":"other","name":"Other"},"models":[{"id":"other","name":"Other model"}]})
    return entries

def valid(selection, entries):
    return isinstance(selection, dict) and any(
        selection == {"manufacturer": profile["manufacturer"]["id"], "model": model["id"]}
        for profile in entries for model in profile["models"])

