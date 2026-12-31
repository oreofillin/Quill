"""Keep README.md honest: its numbers and links must match the code.

These figures are written by hand, so they drift silently (the line counts
had gone stale when this was added). A failing test here just means
"update the README"."""

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def readme():
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
        return f.read()


def count_tests(suite):
    if isinstance(suite, unittest.TestCase):
        return 1
    return sum(count_tests(t) for t in suite)


class ReadmeTests(unittest.TestCase):
    def test_test_count(self):
        suite = unittest.defaultTestLoader.discover(
            os.path.join(ROOT, "tests"), top_level_dir=ROOT)
        actual = count_tests(suite)
        claimed = [int(n) for n in re.findall(r"\b(\d+) tests\b", readme())]
        self.assertTrue(claimed, "README no longer states a test count")
        self.assertEqual(set(claimed), {actual},
                         f"README says {claimed} tests; there are {actual}")

    def test_file_line_counts(self):
        rows = re.findall(r"\| \[`([\w.]+\.py)`\]\(\1\) \|[^|]*\| ~(\d+) \|", readme())
        self.assertGreaterEqual(len(rows), 10)
        for name, approx in rows:
            with self.subTest(file=name):
                with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                    lines = sum(1 for _ in f)
                # "~" means rounded: allow 15% drift before it's misleading.
                self.assertLessEqual(abs(lines - int(approx)), max(15, int(approx) * 0.15),
                                     f"{name} has {lines} lines; README says ~{approx}")

    def test_local_links_exist(self):
        for target in set(re.findall(r"\]\(([^)#:]+)(?:#[^)]*)?\)", readme())):
            with self.subTest(link=target):
                self.assertTrue(os.path.exists(os.path.join(ROOT, target)),
                                f"README links to missing {target}")


if __name__ == "__main__":
    unittest.main()
