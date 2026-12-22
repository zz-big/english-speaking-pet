"""The page itself, app.js in the system's own browser view, out of sight. The checks are in page_checks.py: the
toolkit needs a process of its own."""
import subprocess
import sys
import unittest
from pathlib import Path


@unittest.skipUnless(sys.platform == "darwin", "elsewhere the page is tried by hand")
class InTheBrowserView(unittest.TestCase):
    def test_what_the_page_does_by_itself(self):
        ran = subprocess.run([sys.executable, Path(__file__).with_name("page_checks.py")], capture_output=True,
                             text=True, timeout=90)
        self.assertEqual(ran.returncode, 0, ran.stderr + ran.stdout)
