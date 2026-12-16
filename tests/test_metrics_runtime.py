"""Sampler is an independent process; the dashboard must only read observations."""
import ast
import unittest
from pathlib import Path
from unittest.mock import patch

import host_metrics as hm


class CollectorTests(unittest.TestCase):
    def test_dashboard_does_not_launch_a_writer_per_session(self):
        tree = ast.parse(Path('dashboard.py').read_text(encoding='utf-8'))
        calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
        self.assertFalse(any(isinstance(call.func, ast.Name) and
                             call.func.id in ('run_sampler', 'ensure_sampler', 'collect_sample')
                             for call in calls))
        self.assertTrue(any(isinstance(call.func, ast.Name) and
                            call.func.id == 'read_host_metrics' for call in calls))

    def test_sample_collection_rejects_unavailable_cpu_counter(self):
        with patch.object(hm, 'cpu_percent', return_value=None):
            with self.assertRaises(ValueError):
                hm.collect_sample(interval=0)


if __name__ == '__main__':
    unittest.main()
