"""Statement `page`, beyond the acceptance suite: the page is installable, and it carries the
mockup's palette and type (spec/api.md, "The page"; the mockup's boards)."""

import json
import re
import unittest
from urllib.parse import urljoin, urlsplit

from st import Server

PALETTE = ["#0B5D6B", "#F2F4F0", "#14211C", "#D9DED8", "#4A5852", "#DDEDEE", "#FBEBD5", "#8A4B0A", "#A3271C"]
TYPE = ["Space Grotesk", "Inter"]


class PageDesignTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = Server()
        cls.addClassCleanup(cls.srv.close)
        cls.srv.start()
        r = cls.srv.get("/")
        if r.status != 200:
            raise AssertionError("GET / answered %s" % r.status)
        cls.page = r.text
        cls.sources = [cls.page]
        refs = re.findall(r"""<script[^>]*\ssrc\s*=\s*["']([^"']+)["']""", cls.page, flags=re.I)
        refs += [m.group(1) for m in re.finditer(r"""<link[^>]*\shref\s*=\s*["']([^"']+)["'][^>]*>""", cls.page, flags=re.I)
                 if re.search(r"""rel\s*=\s*["']?stylesheet""", m.group(0), flags=re.I)]
        for ref in refs:
            got = cls.fetch(ref)
            if got is not None:
                cls.sources.append(got.text)
        cls.raw = "\n".join(cls.sources)

    @classmethod
    def fetch(cls, ref):
        """A file of this server that the page refers to, or None when it lives elsewhere."""
        parts = urlsplit(urljoin("http://127.0.0.1:%d/" % cls.srv.port, ref))
        if parts.hostname != "127.0.0.1" or parts.port != cls.srv.port:
            return None
        r = cls.srv.get(parts.path + ("?" + parts.query if parts.query else ""))
        if r.status != 200:
            raise AssertionError("the page refers to %s, which answered %s" % (ref, r.status))
        return r

    def test_the_page_is_installable(self):
        link = None
        for m in re.finditer(r"<link[^>]*>", self.page, flags=re.I):
            if re.search(r"""rel\s*=\s*["']?manifest""", m.group(0), flags=re.I):
                link = re.search(r"""href\s*=\s*["']([^"']+)["']""", m.group(0), flags=re.I)
        self.assertIsNotNone(link, 'the page has no <link rel="manifest" href="...">')
        r = self.fetch(link.group(1))
        self.assertIsNotNone(r, "the manifest must be served by this server")
        try:
            manifest = json.loads(r.text)
        except ValueError:
            self.fail("the manifest is not JSON: %r" % r.text[:200])
        self.assertTrue((manifest.get("name") or manifest.get("short_name") or "").strip(), "the manifest names the app")
        self.assertEqual(manifest.get("display"), "standalone")
        self.assertTrue(manifest.get("start_url"), "the manifest has a start_url")
        icons = manifest.get("icons") or []
        self.assertTrue(icons, "the manifest lists an icon")
        base = urljoin("http://127.0.0.1:%d/" % self.srv.port, link.group(1))
        for icon in icons:
            got = self.fetch(urljoin(base, icon["src"]))
            self.assertIsNotNone(got, "the icon %s must be served by this server" % icon["src"])
            self.assertTrue(got.body, "the icon %s is empty" % icon["src"])

    def test_the_palette_of_the_mockup(self):
        lower = self.raw.lower()
        missing = [c for c in PALETTE if c.lower() not in lower]
        self.assertEqual(missing, [], "colours of the mockup that the page does not use: %s" % ", ".join(missing))

    def test_the_type_of_the_mockup(self):
        missing = [f for f in TYPE if f not in self.raw]
        self.assertEqual(missing, [], "typefaces of the mockup that the page does not name: %s" % ", ".join(missing))


if __name__ == "__main__":
    unittest.main()
