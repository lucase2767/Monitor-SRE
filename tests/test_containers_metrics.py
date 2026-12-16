"""Docker CLI parsing and container CSV storage, exercised without a live Docker daemon."""
import tempfile
import unittest
from pathlib import Path

import containers_metrics as cm

STATS_LINE = ('{"BlockIO":"802MB / 1.35GB","CPUPerc":"3.43%","ID":"96cdbff7e784","MemPerc":"51.36%",'
              '"MemUsage":"3.625GiB / 7.06GiB","Name":"web","NetIO":"397kB / 50.9kB","PIDs":"110"}')
PS_LINES = ('{"Names":"web","State":"running","Image":"nginx:alpine"}\n'
            '{"Names":"old-job","State":"exited","Image":"alpine"}')


class ParseSizeTests(unittest.TestCase):
    def test_decimal_and_binary_units(self):
        self.assertEqual(cm.parse_size('397kB'), 397_000)
        self.assertEqual(cm.parse_size('3.625GiB'), 3.625 * 1024 ** 3)
        self.assertEqual(cm.parse_size('0B'), 0)

    def test_unknown_unit_is_rejected(self):
        with self.assertRaises(ValueError):
            cm.parse_size('12 furlongs')


class ParseDockerTests(unittest.TestCase):
    def test_stats_are_mapped_to_container_name(self):
        stats = cm.parse_stats(STATS_LINE + '\n')['web']
        self.assertEqual(stats['cpu_percent'], 3.43)
        self.assertEqual(stats['mem_percent'], 51.36)
        self.assertEqual(stats['mem_limit_bytes'], 7.06 * 1024 ** 3)
        self.assertEqual(stats['net_rx_bytes'], 397_000)
        self.assertEqual(stats['pids'], 110)

    def test_states_include_stopped_containers(self):
        self.assertEqual(cm.parse_states(PS_LINES), {'web': 'running', 'old-job': 'exited'})


class ContainerStorageTests(unittest.TestCase):
    def test_running_container_round_trips_with_stored_metrics(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'containers.csv'
            row = {'timestamp': '2026-01-01T00:00:00+00:00', 'name': 'web', 'state': 'running',
                   **{field: 2.5 for field in cm.METRIC_FIELDS}}
            cm.append_container_rows(path, [row])
            loaded = cm.load_container_rows(path)
            self.assertEqual(loaded[0]['name'], 'web')
            self.assertEqual(loaded[0]['cpu_percent'], 2.5)

    def test_window_keeps_newest_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'containers.csv'
            rows = [{'timestamp': f'2026-01-01T00:00:0{i}+00:00', 'name': 'a', 'state': 'running',
                     **{field: float(i) for field in cm.METRIC_FIELDS}} for i in range(5)]
            cm.append_container_rows(path, rows, max_rows=2)
            self.assertEqual([row['cpu_percent'] for row in cm.load_container_rows(path)], [3.0, 4.0])

    def test_stopped_containers_are_hidden_from_loaded_history(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'containers.csv'
            running = {'timestamp': '2026-01-01T00:00:00+00:00', 'name': 'web', 'state': 'running',
                       **{field: 1.0 for field in cm.METRIC_FIELDS}}
            exited = {'timestamp': '2026-01-01T00:00:00+00:00', 'name': 'old', 'state': 'exited',
                      **{field: None for field in cm.METRIC_FIELDS}}
            cm.append_container_rows(path, [running, exited])
            self.assertEqual([row['name'] for row in cm.load_container_rows(path)], ['web'])


if __name__ == '__main__':
    unittest.main()
