#!/usr/bin/env python3
"""Preflight environment checker for travel-footprint-map (Python stdlib only)."""

import json
import os
import platform
import shutil
import sys
import urllib.request


def find_browser():
    """Find a local Chromium-based browser (Chrome, Edge, Chromium, Brave)."""
    for env_key in ("TRAVEL_MAP_BROWSER", "CHROME_PATH", "BROWSER_PATH"):
        p = os.environ.get(env_key)
        if p and os.path.isfile(p):
            return p

    system = platform.system()
    candidates = []
    if system == "Windows":
        local_app = os.environ.get("LOCALAPPDATA", "")
        pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
        pf86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
        candidates = [
            os.path.join(pf, r"Google\Chrome\Application\chrome.exe"),
            os.path.join(pf86, r"Google\Chrome\Application\chrome.exe"),
            os.path.join(local_app, r"Google\Chrome\Application\chrome.exe"),
            os.path.join(pf86, r"Microsoft\Edge\Application\msedge.exe"),
            os.path.join(pf, r"Microsoft\Edge\Application\msedge.exe"),
            os.path.join(pf, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
        ]
    elif system == "Darwin":
        candidates = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
        ]
    else:
        for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser"):
            found = shutil.which(name)
            if found:
                candidates.append(found)

    for c in candidates:
        if c and os.path.isfile(c):
            return c

    # Also check Playwright cache if user happens to have it
    home = os.path.expanduser("~")
    pw_dirs = [
        os.path.join(home, "AppData", "Local", "ms-playwright"),
        os.path.join(home, ".cache", "ms-playwright"),
        os.path.join(home, "Library", "Caches", "ms-playwright"),
    ]
    for d in pw_dirs:
        if os.path.isdir(d):
            for root, _, files in os.walk(d):
                for fn in ("chrome.exe", "chrome", "headless_shell", "headless_shell.exe"):
                    if fn in files:
                        return os.path.join(root, fn)
    return None


def check_url(url, timeout=6):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "LvTu-TravelFootprintMap/3.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return {"ok": resp.status < 400, "status": resp.status}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def main():
    check_net = "--network" in sys.argv
    browser = find_browser()
    result = {
        "python": sys.version.split()[0],
        "python_ok": sys.version_info >= (3, 8),
        "platform": platform.system(),
        "browser": browser,
        "browser_ok": browser is not None,
    }
    if check_net:
        result["network"] = {
            "openfreemap": check_url("https://tiles.openfreemap.org/planet"),
            "osrm": check_url("https://router.project-osrm.org/route/v1/driving/2.3522,48.8566;2.3622,48.8666?overview=false"),
            "signal_eu_rail": check_url("https://signal.eu.org/osm/eu/route/v1/train/8.5402,47.3779;8.3102,47.0502?overview=false"),
            "sbb_live_rail": check_url("https://transport.opendata.ch/v1/locations?query=Zurich"),
        }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["python_ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
