"""Bundle AuraFit web assets into Android APK offline www/ folder cleanly."""

from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import db  # noqa: E402

WWW_DIR = ROOT / "mobile" / "android" / "app" / "src" / "main" / "assets" / "www"


def main() -> None:
    if WWW_DIR.exists():
        shutil.rmtree(WWW_DIR)
    WWW_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copytree(ROOT / "static", WWW_DIR / "static")

    # Save curated foods JS bundle so offline Android search & logging has all curated Indian & international foods
    curated_js = f"window.AURAFIT_CURATED_FOODS = {json.dumps(db.CURATED_FOODS, ensure_ascii=False)};\n"
    (WWW_DIR / "curated-foods.js").write_text(curated_js, encoding="utf-8")

    # Copy offline API shim
    shutil.copy2(
        ROOT / "mobile" / "android" / "app" / "src" / "main" / "assets" / "local-api-shim.js",
        WWW_DIR / "local-api-shim.js",
    )

    # Rewrite templates/index.html asset paths to relative ./ paths + inject offline scripts + server switcher button
    html = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    html = html.replace('href="/manifest.json"', 'href="./static/manifest.json"')
    html = html.replace('href="/static/', 'href="./static/')
    html = html.replace('src="/static/', 'src="./static/')
    html = html.replace('href="/privacy"', 'href="./privacy.html"')
    html = re.sub(r"\?v=\d+", "", html)
    # Remove Google Fonts preconnect/link in offline bundle so zero offline network lag
    html = re.sub(r'<link[^>]+fonts\.(?:googleapis|gstatic)\.com[^>]*>\s*', "", html)
    html = html.replace(
        '<script src="./static/js/app.js" defer></script>',
        '<script src="./curated-foods.js" defer></script>\n'
        '  <script src="./local-api-shim.js" defer></script>\n'
        '  <script src="./static/js/app.js" defer></script>',
    )
    html = html.replace(
        '<button type="button" id="pwa-install-btn" class="btn btn-primary btn-xs">Install Mobile App (PWA)</button>',
        '<button type="button" id="switch-server-apk-btn" class="btn btn-primary btn-xs" onclick="window.AuraFitNative && AuraFitNative.openServerSetup()">Switch / Connect Sync Server</button>',
    )
    (WWW_DIR / "index.html").write_text(html, encoding="utf-8")

    # Bundle Privacy Policy page cleanly for offline Android access
    priv_src = ROOT / "templates" / "privacy.html"
    if priv_src.exists():
        priv_html = priv_src.read_text(encoding="utf-8").replace('href="/static/', 'href="./static/').replace('href="/"', 'href="./index.html"')
        (WWW_DIR / "privacy.html").write_text(priv_html, encoding="utf-8")
    print(f"Prepared Android www assets in {WWW_DIR} ({len(db.CURATED_FOODS)} curated foods)")


if __name__ == "__main__":
    main()
