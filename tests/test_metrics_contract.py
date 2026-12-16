"""Storage contract for the host metrics CSV."""
import csv
import tempfile
import unittest
from pathlib import Path

import host_metrics as hm


class MetricsContractTests(unittest.TestCase):
    def test_append_rejects_partial_samples(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'metrics.csv'
            with self.assertRaises(ValueError):
                hm.append_sample(path, {'timestamp': '2026-01-01T00:00:00+00:00', 'cpu_percent': 5})
            self.assertFalse(path.exists())

    def test_empty_history_does_not_import_synthetic_access_logs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'access_detected.csv').write_text('timestamp,is_anomaly\n2026-01-01,1\n')
            self.assertEqual(hm.load_samples(root / 'host_metrics.csv'), [])

    def test_complete_sample_round_trips_without_extra_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'metrics.csv'
            sample = {'timestamp': '2026-01-01T00:00:00+00:00', **{field: 1.5 for field in hm.COLUMNS if field != 'timestamp'}}
            hm.append_sample(path, sample)
            self.assertEqual(hm.load_samples(path)[0]['timestamp'], sample['timestamp'])
            with path.open() as source:
                self.assertEqual(set(next(csv.DictReader(source)).keys()), set(hm.COLUMNS))


if __name__ == '__main__':
    unittest.main()
