"""Exercise the published HTML under a Pages project prefix."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[2]


def check_release(url, output):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844})
        errors = []
        requests = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda request: requests.append(request.url))
        page.goto(url + "#getting-started")
        expect(page.locator("#getting-started")).to_be_visible()
        assert not any(path.endswith(("catalog.json", "campaigns.json")) for path in requests)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        page.route("**/catalog.json", lambda route: route.fulfill(status=503))
        page.locator('[data-nav="results"]').click()
        expect(page.locator("#campaigns")).to_have_count(0)
        expect(page.get_by_text("Audited evidence", exact=True)).to_have_count(0)
        expect(page.locator("#results-load-status").get_by_role("button", name="Retry")).to_be_visible()
        assert not any(path.endswith("campaigns.json") for path in requests)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        page.unroute("**/catalog.json")
        page.locator("#results-load-status").get_by_role("button", name="Retry").click()
        expect(page.locator("#paper-options")).to_be_visible(timeout=30000)
        page.locator('[data-nav="builder"]').click()
        expect(page.locator("#builder-form")).to_be_visible()
        algorithm = page.locator("#algorithm-content")
        page.locator("#build-memory-affine_prior").select_option("on")
        expect(algorithm).to_contain_text("Uniform posterior memory")
        page.locator("#build-memory-affine_prior").hover()
        expect(algorithm.locator(".is-highlighted")).to_contain_text("Uniform posterior memory")
        algorithm.get_by_text("Uniform posterior memory", exact=False).hover()
        assert "is-algorithm-linked" in page.locator("label:has(#build-memory-affine_prior)").get_attribute("class")
        page.locator("#build-memory-affine_prior").select_option("off")
        expect(algorithm).not_to_contain_text("Uniform posterior memory")
        page.locator("#numerical-controls").evaluate("(node) => node.open = true")
        page.locator("#build-damping").fill("0.25")
        expect(algorithm.locator(".is-highlighted")).to_contain_text("d = 0.25")
        expect(page.locator("#algorithm-highlight")).to_contain_text("Editing damping")
        page.locator("#build-variant").select_option("guided_decimation")
        page.locator("#decimation-controls").evaluate("node => node.open = true")
        expect(page.get_by_label("BP iterations per round", exact=True)).to_be_visible()
        expect(algorithm).to_contain_text("For up to 10 BP iterations")
        page.locator("#validate-spec").click()
        expect(page.locator("#request-results")).to_be_enabled()
        page.goto(url + "?paper=tinelli-2611-26395-v1#results")
        expect(page.locator("#select-paper")).to_have_value("tinelli-2611-26395-v1", timeout=30000)
        expect(page.locator("[data-figure=tinelli-figure-3] .paper-star")).to_have_count(54)
        assert page.request.get(url + "v1/index.html").status == 404
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        scratch = Path(directory)
        (scratch / "survey_bp").symlink_to(ROOT, target_is_directory=True)
        handler = partial(SimpleHTTPRequestHandler, directory=scratch)
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            Thread(target=server.serve_forever, daemon=True).start()
            try:
                check_release(f"http://127.0.0.1:{server.server_port}/survey_bp/web/research/", scratch)
            finally:
                server.shutdown()
    print("Mobile Pages path, lazy loading, catalog retry and builder verified.")
