"""Exercise the published HTML under a Pages project prefix."""

import csv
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
        page.route("**/campaigns.json", lambda route: route.fulfill(status=503))
        page.goto(url + "?campaign=asced-paired#results")
        campaign_retry = page.locator("#campaigns").get_by_role("button", name="Retry loading campaigns")
        expect(campaign_retry).to_be_visible()
        page.unroute("**/campaigns.json")
        campaign_retry.click()
        expect(page.locator("#campaign-select")).to_have_value("asced-paired")
        expect(page.locator(".campaign-detail svg").first).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        with page.expect_download() as download:
            page.locator(".campaign-detail").get_by_role("button", name="Download table as CSV").click()
        target = output / "comparison.csv"
        download.value.save_as(target)
        with target.open(newline="") as stream:
            assert len(list(csv.DictReader(stream))) == 28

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
        figure3 = page.locator("[data-figure=tinelli-figure-3]")
        additional = figure3.locator("[data-group=additional]")
        expect(additional).not_to_be_checked()
        expect(figure3.locator("tbody tr")).to_have_count(56)
        width50 = page.locator("[data-figure=tinelli-width50]")
        has_width50 = width50.count() == 1
        d5 = page.locator("[data-figure=tinelli-d5-width50]")
        has_d5 = d5.count() == 1
        additional.check()
        expect(figure3.locator("tbody tr")).to_have_count(168 if has_width50 or has_d5 else 88)
        k256 = figure3.locator("tbody tr").filter(has_text="K=256")
        expect(k256).to_have_count(14 if has_width50 or has_d5 else 4)
        expect(k256.first).to_contain_text("Block failure rate")
        expect(k256.first).to_contain_text("sweeps")
        additional.uncheck()
        if has_width50:
            expect(width50.locator("tbody tr")).to_have_count(112)
            expect(width50.locator("tbody tr").filter(has_text="K=256")).to_have_count(14)
            expect(width50).to_contain_text("50 logical errors")
        if has_d5:
            expect(d5.locator("tbody tr")).to_have_count(80)
            k256_logical = d5.locator("tbody tr").filter(has_text="K=256")
            expect(k256_logical).to_have_count(10)
            assert all(int(row.locator("td").nth(5).inner_text().replace(",", "")) >= 50 for row in k256_logical.all())
            expect(d5).to_contain_text("50 logical errors")
        widths = page.locator("[data-figure=tinelli-bb72-ten]")
        expect(widths.locator("tbody tr")).to_have_count(32)
        expect(widths.locator(".curve-group[data-decoder=tinelli-bb72-ten-k256][data-visible=true] .point")).to_have_count(4)
        reports = page.get_by_role("navigation", name="Supplemental results").get_by_role("link")
        expect(reports).to_have_count(3)
        assert all(page.request.get(link.get_attribute("href")).ok for link in reports.all())
        paired = page.locator("[data-figure=tinelli-bp-core-holdout]")
        expect(paired.locator("tbody tr")).to_have_count(14)
        expect(paired.locator(".error-bar")).to_have_count(28)
        expect(paired.locator("tbody tr").first).to_contain_text("27,298,560")
        expect(paired.locator("tbody tr").first).to_contain_text("101,933")
        paired.get_by_role("combobox", name="Metric for plot", exact=False).select_option("logical_rate")
        expect(paired.get_by_role("columnheader", name="Logical error reduction")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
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
    print("Mobile Pages path, lazy loading, retries, campaign CSV, builder and Tinelli width curves verified.")
