"""Playwright setup and connection to simulated or live Home Assistant."""

import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / ".studio-tests"
sys.path.insert(0, str(TOOLS / "packages"))
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(TOOLS / "browsers"))

from dotenv import dotenv_values
from playwright.sync_api import expect, sync_playwright


ASSETS = ROOT / "custom_components" / "album_card_studio" / "www"
ORIGIN = "http://studio.test"
FRAME = (Path(__file__).parent / "fixtures/home_assistant.html").read_text(encoding="utf-8")


def mock_studio(page, language="en"):
    def serve(route):
        path = urlsplit(route.request.url).path
        if path == "/":
            route.fulfill(content_type="text/html; charset=utf-8", body=FRAME)
        elif path in ("/studio.html", "/studio-i18n.js", "/icon.svg"):
            route.fulfill(path=str(ASSETS / path[1:]))
        else:
            route.abort()

    page.route("**/*", serve)
    page.goto(f"{ORIGIN}/?lang={language}")
    return page.frame_locator('iframe[title="Album Card Studio"]')


def live_credentials():
    config = dotenv_values(ROOT / ".env", interpolate=False)
    values = [config.get(key) for key in ("HA_URL", "HA_USERNAME", "HA_PASSWORD")]
    if not all(values):
        raise SystemExit("Fill HA_URL, HA_USERNAME and HA_PASSWORD in the root .env.")
    try:
        url = urlsplit(values[0])
        valid = url.scheme in ("http", "https") and url.hostname and not (
            url.username or url.password or url.query or url.fragment
        )
    except ValueError:
        valid = False
    if not valid:
        raise SystemExit("HA_URL must be the Home Assistant base URL.")
    return values


def live_studio(page, credentials):
    url, username, password = credentials
    base_url = url.rstrip("/")
    panel_url = base_url + "/album-card-studio"
    try:
        response = page.goto(base_url + "/")
    except Exception as error:
        network_code = re.search(r"net::ERR_[A-Z_]+", str(error))
        reason = network_code.group() if network_code else type(error).__name__
        raise SystemExit(f"Could not open Home Assistant ({reason}).") from None
    if response and not response.ok:
        raise SystemExit(f"Home Assistant returned HTTP {response.status}.")
    panel = 'iframe[title="Album Card Studio"]'
    dashboard = page.locator("home-assistant")
    auth = page.locator("ha-auth-flow")
    user_field = auth.locator(
        'input[name="username"], :is(ha-auth-form-string, ha-form-string) input:not([type="password"])'
    ).first
    step = "waiting for the login form or Home Assistant dashboard"
    try:
        user_field.or_(dashboard).first.wait_for(timeout=15000)
        if user_field.is_visible():
            step = "filling the login form"
            user_field.fill(username)
            password_field = auth.locator('input[type="password"]')
            password_field.fill(password)
            step = "submitting the login form"
            auth.locator('.action ha-button, button[type="submit"], ha-button[type="submit"]').first.click()
            step = "waiting for Home Assistant to finish signing in"
            dashboard.wait_for(timeout=15000)
        step = "opening /album-card-studio from the signed-in dashboard"
        page.goto(panel_url)
        step = "waiting for the Home Assistant account and panel list"
        page.wait_for_function(
            """() => {
                const hass = document.querySelector('home-assistant')?.hass;
                return Boolean(hass?.user && hass?.panels);
            }""",
            timeout=15000,
        )
        panel_access = dashboard.evaluate(
            """element => ({
                admin: element.hass.user.is_admin,
                listed: Object.hasOwn(element.hass.panels, 'album-card-studio'),
                onRoute: ['/album-card-studio', '/album-card-studio/'].includes(location.pathname),
            })"""
        )
        if not panel_access["admin"]:
            raise SystemExit("Home Assistant signed in successfully. The test account lacks Studio administrator access.")
        if not panel_access["listed"]:
            raise SystemExit("Home Assistant signed in as an administrator, but its panel list does not include Album Studio.")
        if not panel_access["onRoute"]:
            raise SystemExit("Home Assistant redirected away from /album-card-studio after sign-in.")
        step = "waiting for the Studio iframe at /album-card-studio"
        page.locator(panel).wait_for(timeout=15000)
    except Exception:
        raise SystemExit(
            f"The live run stopped while {step}. "
            "Check the test account, authentication provider, and integration installation."
        ) from None
    return page.frame_locator(panel)
