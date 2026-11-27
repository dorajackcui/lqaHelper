import unittest
from concurrent.futures import ThreadPoolExecutor

from lqa.preview import PreviewRequests


class ThumbnailClicks(unittest.TestCase):
    def test_only_one_tab_claims_each_click(self):
        router = PreviewRequests()
        self.assertIsNone(router.next(0))
        with ThreadPoolExecutor() as pool:
            result = pool.submit(router.open, "first")
            click = router.next(1)
            self.assertEqual(click["shot"], "first")
            self.assertTrue(router.claim(click["sequence"]))
            self.assertFalse(router.claim(click["sequence"]))
            self.assertEqual(result.result(1), "focus")
        self.assertIsNone(router.next(0))

    def test_closed_workbench_launches_once_and_receives_latest_click(self):
        router = PreviewRequests()
        self.assertEqual(router.open("first", 0), "launch")
        old = router.next(0)
        self.assertEqual(router.open("second", 0), "queued")
        self.assertFalse(router.claim(old["sequence"]))
        latest = router.next(0)
        self.assertEqual(latest["shot"], "second")
        self.assertEqual(router.unclaimed(0), "second")
        self.assertTrue(router.claim(latest["sequence"]))
        self.assertIsNone(router.unclaimed(0))
        self.assertEqual(router.open("after-close", 0), "launch")

    def test_superseded_click_does_not_launch_a_browser(self):
        router = PreviewRequests()
        with ThreadPoolExecutor() as pool:
            older = pool.submit(router.open, "old")
            self.assertEqual(router.next(1)["shot"], "old")
            self.assertEqual(router.open("new", 0), "launch")
            self.assertEqual(older.result(1), "queued")
