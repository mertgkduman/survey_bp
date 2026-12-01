"""Check the static release without a decoder installation or HPC storage."""

import json
from html.parser import HTMLParser
from pathlib import Path
import unittest
from urllib.parse import unquote, urlsplit

from bp_registry.research.campaign_summaries import build_campaign_summaries


ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "web" / "research"


class PageReferences(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.links = []
        self.assets = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if "id" in attributes:
            self.ids.append(attributes["id"])
        if tag == "a" and "href" in attributes:
            self.links.append(attributes["href"])
        if tag == "script" and "src" in attributes:
            self.assets.append(attributes["src"])
        if tag == "link" and attributes.get("rel") == "stylesheet":
            self.assets.append(attributes["href"])


class WorkbenchRelease(unittest.TestCase):
    def test_public_campaigns_equal_reviewed_sources(self):
        bundle = json.loads((SITE / "campaigns.json").read_text())
        self.assertEqual(bundle, build_campaign_summaries(ROOT),
                         "Regenerate web/research/campaigns.json with the research build.")
        ids = [study["id"] for study in bundle["studies"]]
        self.assertTrue(ids)
        self.assertEqual(len(ids), len(set(ids)))
        for study in bundle["studies"]:
            with self.subTest(study=study["id"]):
                self.assertTrue((ROOT / study["report"]).is_file(), study["report"])
                self.assertTrue(study["rows"])

    def test_project_subpath_assets_anchors_and_request_template(self):
        page = PageReferences()
        page.feed((SITE / "index.html").read_text())
        self.assertEqual(len(page.ids), len(set(page.ids)), "Duplicate HTML id")
        for url in page.assets + page.links:
            with self.subTest(url=url):
                target = urlsplit(url)
                if target.scheme or target.netloc:
                    continue
                if target.path:
                    self.assertFalse(target.path.startswith("/"), "Drops the Pages project prefix")
                    self.assertTrue((SITE / unquote(target.path)).exists())
                elif target.fragment:
                    self.assertIn(unquote(target.fragment), page.ids)
        template = "experiment-request.yml"
        self.assertTrue((ROOT / ".github" / "ISSUE_TEMPLATE" / template).is_file())
        self.assertIn(f"https://github.com/mertgkduman/survey_bp/issues/new?template={template}",
                      page.links)
        self.assertIn("https://mertgkduman.github.io/", page.links)
        self.assertFalse((SITE / "v1").exists(), "The archived interface must stay off Pages")
        self.assertFalse(any(urlsplit(link).path.startswith("v1/") for link in page.links))
