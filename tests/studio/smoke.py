"""Run browser smoke checks against simulated or live Home Assistant."""

import argparse

from browser import TOOLS, live_credentials, live_studio, mock_studio, sync_playwright
from checks import check_simulated_workflows
from checks.localization import check_german_ui
from checks.navigation import check_tabs


WIDTHS = (360, 718, 1280)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Check the installed HA panel using .env.")
    parser.add_argument("--channel", default="msedge", help="Browser channel (default: msedge).")
    parser.add_argument("--screenshots", action="store_true", help="Save simulated layout screenshots.")
    args = parser.parse_args()
    if args.live and args.screenshots:
        parser.error("--screenshots is available with simulated data.")
    credentials = live_credentials() if args.live else None
    screenshots = TOOLS / "screenshots"
    if args.screenshots:
        screenshots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=args.channel)
        try:
            for width in (1280,) if args.live else WIDTHS:
                page = browser.new_page(viewport={"width": width, "height": 900})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                stage = "opening the panel and signing in"
                try:
                    studio = live_studio(page, credentials) if args.live else mock_studio(page)
                    stage = "checking the six tabs and their data"

                    def capture(name):
                        slug = name.lower().replace(" ", "-")
                        page.screenshot(path=str(screenshots / f"{width}-{slug}.png"),
                                        animations="disabled")

                    screenshot = capture if args.screenshots else None
                    check_tabs(studio, screenshot)
                    if not args.live:
                        check_simulated_workflows(page, studio, width, screenshot)
                    if errors:
                        raise AssertionError("\n".join(errors))
                except Exception:
                    if args.live:
                        raise SystemExit(
                            f"Live smoke check failed while {stage}. Check the base URL, login, administrator "
                            "access, and integration installation. Login must work without MFA."
                        ) from None
                    raise
                finally:
                    page.context.close()
                print(f"PASS {'live' if args.live else 'simulated'} Studio at {width}px")
            if not args.live:
                check_german_ui(browser, screenshots if args.screenshots else None)
                print("PASS German Studio at 360px")
        finally:
            browser.close()



if __name__ == "__main__":
    main()
