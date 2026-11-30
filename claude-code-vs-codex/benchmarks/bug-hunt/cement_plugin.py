"""pytest plugin for cement.py: record fixture mismatches instead of failing on them.

Loaded with `-p cement_plugin` (this folder on PYTHONPATH) and CEMENT_RECORD=<file.jsonl>. Inside a titled
subTest, a failing assertEqual between two strings (expected fixture SQL vs actual output) is written to the
record file and does not raise, so the test goes on to its execution check.
"""

import contextlib
import json
import os
import threading
import unittest

_state = threading.local()
_subtest, _assert_equal = unittest.TestCase.subTest, unittest.TestCase.assertEqual


@contextlib.contextmanager
def subTest(self, msg=None, **params):  # noqa: N802 - unittest's name
    previous, _state.title = getattr(_state, "title", None), msg
    try:
        with _subtest(self, msg, **params):
            yield
    finally:
        _state.title = previous


def assertEqual(self, first, second, msg=None):  # noqa: N802
    title = getattr(_state, "title", None)
    if title and isinstance(first, str) and isinstance(second, str) and first != second:
        with open(os.environ["CEMENT_RECORD"], "a") as f:
            f.write(json.dumps({"test": self.id(), "title": title, "expected": first, "actual": second}) + "\n")
        return None
    return _assert_equal(self, first, second, msg)


unittest.TestCase.subTest = subTest
unittest.TestCase.assertEqual = assertEqual
