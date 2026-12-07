# Playwright integration

The internal fixture adapter launches a fresh Chromium context, opens its fixed form, fills verified identity and the reviewed screening answer, attaches the exact approved files, and clicks the known submit control only after the backend commits the attempt. The receipt is verified against the fixture's independent stored execution and uploaded file hashes. Review sessions use a separate browser context and deny all POST requests.

See the [Playwright Python documentation](https://playwright.dev/python/).
