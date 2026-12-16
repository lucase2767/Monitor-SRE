"""Container view builder: timestamps must be datetimes before rates are computed."""
import unittest
from unittest.mock import patch

import dashboard


class ContainerFrameTests(unittest.TestCase):
    def test_builds_datetime_index_and_rates_for_one_container(self):
        rows = [
            {'timestamp': '2026-01-01T00:00:00+00:00', 'name': 'web', 'state': 'running', 'net_rx_bytes': 0.0, 'net_tx_bytes': 0.0},
            {'timestamp': '2026-01-01T00:00:05+00:00', 'name': 'web', 'state': 'running', 'net_rx_bytes': 500.0, 'net_tx_bytes': 0.0},
            {'timestamp': '2026-01-01T00:00:05+00:00', 'name': 'db', 'state': 'running', 'net_rx_bytes': 1.0, 'net_tx_bytes': 1.0},
        ]
        with patch.object(dashboard, 'read_container_metrics', return_value=rows):
            df = dashboard.container_frame('web')
        self.assertEqual(len(df), 2)
        self.assertEqual(df['net_rx_rate'].iloc[1], 100.0)

    def test_unknown_container_returns_none(self):
        with patch.object(dashboard, 'read_container_metrics', return_value=[]):
            self.assertIsNone(dashboard.container_frame('missing'))


if __name__ == '__main__':
    unittest.main()
