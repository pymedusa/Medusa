"""Safety checks for public cross-provider banner enrichment, without external requests."""
import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

from benchmark_banners import banner_dimensions, checked_url, retry_delay, verified_banners


def jpeg_header(width, height):
    """Build a tiny JPEG header fixture for dimension checks without real artwork."""
    return b'\xff\xd8\xff\xc0\x00\x08\x08' + height.to_bytes(2, 'big') + width.to_bytes(2, 'big') + b'\x01\xff\xd9'


class BannerEnrichmentTests(unittest.TestCase):
    """Require correct source identity, gallery classification, dimensions and network scope."""

    def test_requires_correct_series_identity_and_explicit_banner_gallery(self):
        """Never use a poster or artwork from the wrong series page."""
        page = """<strong>TheTVDB.com Series ID</strong><span>81500</span>
          <a rel="artwork_posters" href="https://artworks.thetvdb.com/banners/posters/81500.jpg">poster</a>
          <a rel="artwork_banners" href="https://artworks.thetvdb.com/banners/graphical/81500-g.jpg">banner</a>"""
        self.assertEqual(verified_banners(page, 81500),
                         ['https://artworks.thetvdb.com/banners/graphical/81500-g.jpg'])
        with self.assertRaisesRegex(ValueError, 'identity'):
            verified_banners(page, 76290)
        self.assertEqual(verified_banners(page.replace('artwork_banners', 'artwork_backgrounds'), 81500), [])

    def test_rejects_portraits_backgrounds_and_accepts_real_large_banners(self):
        """Allow large originals without stretching poster or background dimensions."""
        self.assertEqual(banner_dimensions(jpeg_header(758, 140)), (758, 140))
        self.assertEqual(banner_dimensions(jpeg_header(1280, 237)), (1280, 237))
        for width, height in ((210, 295), (1920, 1080), (758, 20)):
            with self.assertRaises(ValueError):
                banner_dimensions(jpeg_header(width, height))
        with self.assertRaises(ValueError):
            banner_dimensions(b'not a JPEG')

    def test_disallows_credentials_unrelated_hosts_and_non_https_redirects(self):
        """Requests stay on the public provider and never carry authentication."""
        for url in ('https://evil.example/banner.jpg', 'http://artworks.thetvdb.com/image.jpg',
                    'https://user:password@www.thetvdb.com/series/chowder',
                    'https://www.thetvdb.com/series/chowder?token=secret',
                    'https://www.thetvdb.com:8443/series/chowder'):
            with self.assertRaises(ValueError):
                checked_url(url)
        checked_url('https://www.thetvdb.com/dereferrer/series/81500')

    def test_honors_retry_after_without_capping_the_requested_wait(self):
        """Both server delay formats must prevent an early retry."""
        self.assertEqual(retry_delay('120', 0), 120)
        self.assertEqual(retry_delay('invalid', 2), 8)
        future = datetime.now(timezone.utc) + timedelta(seconds=120)
        self.assertGreater(retry_delay(format_datetime(future), 0), 118)


if __name__ == '__main__':
    unittest.main()
