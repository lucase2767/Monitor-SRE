import csv
import tempfile
import unittest
from pathlib import Path

import host_metrics as hm


class HostMetricsTests(unittest.TestCase):
    def test_proc_parsers_use_actual_counters(self):
        self.assertAlmostEqual(hm.cpu_percent('cpu 10 0 10 80 0 0 0', 'cpu 30 0 30 100 0 0 0'), 100 * 40 / 60)
        self.assertIsNone(hm.cpu_percent('cpu 1 0 1 8', 'cpu 1 0 1 8'))
        self.assertEqual(hm.memory_percent('MemTotal: 1000 kB\nMemFree: 10 kB\nMemAvailable: 250 kB\n'), 75.0)
        self.assertEqual(hm.network_bytes('Inter-| Receive | Transmit\n lo: 10 0 0 0 0 0 0 0 20 0 0 0 0 0 0 0\n eth0: 100 0 0 0 0 0 0 0 200 0 0 0 0 0 0 0\n'), (100, 200))

    def test_collection_reads_live_host_not_demo_files(self):
        row = hm.collect_sample(interval=0.02)
        self.assertGreaterEqual(row['cpu_percent'], 0)
        self.assertLessEqual(row['memory_percent'], 100)
        self.assertGreater(row['disk_total_bytes'], 0)
        self.assertGreater(row['process_count'], 0)
        self.assertIn('T', row['timestamp'])

    def test_append_and_bounded_rotation_preserves_recent_timestamped_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'host_metrics.csv'
            for i in range(5):
                hm.append_sample(path, {'timestamp': f'2026-01-01T00:0{i}:00+00:00',
                                        **{field: i for field in hm.COLUMNS if field != 'timestamp'}}, max_rows=3)
            rows = hm.load_samples(path)
            self.assertEqual(len(rows), 3)
            self.assertEqual([r['cpu_percent'] for r in rows], [2.0, 3.0, 4.0])
            with path.open() as source:
                self.assertEqual(len(list(csv.DictReader(source))), 3)


if __name__ == '__main__':
    unittest.main()
