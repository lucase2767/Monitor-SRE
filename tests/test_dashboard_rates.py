"""Stopped containers have empty counters; the rate helper must still produce numeric columns."""
import unittest

import pandas as pd

from dashboard import CHART_POINTS, add_net_rates, bucket


def _series(n, start='2026-01-01T00:00:00Z'):
    ts = pd.date_range(start, periods=n, freq='5s', tz='UTC')
    return pd.DataFrame({'timestamp': ts, 'net_rx_bytes_sec': range(n), 'cpu_percent': [10.0] * n, 'name': 'x'})


class BucketTests(unittest.TestCase):
    def test_long_series_is_capped_and_numeric_only(self):
        result = bucket(_series(51840))
        self.assertLessEqual(len(result), CHART_POINTS + 1)
        self.assertNotIn('name', result)
        self.assertEqual(result['cpu_percent'].iloc[0], 10.0)

    def test_network_keeps_the_bin_peak(self):
        df = _series(17280)
        df.loc[1000, 'net_rx_bytes_sec'] = 9e9
        self.assertEqual(bucket(df)['net_rx_bytes_sec'].max(), 9e9)

    def test_bins_do_not_shift_when_new_samples_arrive(self):
        """The old thin() re-sampled different rows every tick, so peaks moved between redraws."""
        df = _series(17280)
        before = bucket(df.iloc[:-12]).iloc[:-2]
        after = bucket(df).iloc[:len(before)]
        pd.testing.assert_frame_equal(before.reset_index(drop=True), after.reset_index(drop=True))

    def test_short_series_is_unchanged(self):
        df = _series(10)
        self.assertIs(bucket(df), df)


class NetRateTests(unittest.TestCase):
    def test_rates_from_cumulative_counters_and_empty_stopped_rows(self):
        df = pd.DataFrame({
            'timestamp': pd.to_datetime(['2026-01-01T00:00:00Z', '2026-01-01T00:00:05Z', '2026-01-01T00:00:10Z'], utc=True),
            'net_rx_bytes': [1000.0, 6000.0, None],
            'net_tx_bytes': [None, None, None],
        })
        result = add_net_rates(df)
        self.assertEqual(result['net_rx_rate'].iloc[1], 1000.0)
        self.assertTrue(pd.isna(result['net_rx_rate'].iloc[2]))
        self.assertTrue(result['net_tx_rate'].isna().all())

    def test_counter_reset_is_not_reported_as_negative_traffic(self):
        df = pd.DataFrame({
            'timestamp': pd.to_datetime(['2026-01-01T00:00:00Z', '2026-01-01T00:00:05Z'], utc=True),
            'net_rx_bytes': [9000.0, 100.0],
            'net_tx_bytes': [0.0, 0.0],
        })
        self.assertEqual(add_net_rates(df)['net_rx_rate'].iloc[1], 0.0)


if __name__ == '__main__':
    unittest.main()
