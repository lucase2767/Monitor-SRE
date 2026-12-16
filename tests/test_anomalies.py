"""Incident detection: Isolation Forest events on host telemetry and docker log grouping."""
import unittest

import numpy as np
import pandas as pd

import anomalies as an


def _host(minutes=3000, seed=1):
    rng = np.random.default_rng(seed)
    ts = pd.date_range('2026-12-14T00:00:00Z', periods=minutes, freq='1min', tz='UTC')
    rx = rng.lognormal(np.log(150e3), 0.3, minutes)
    tx = rng.lognormal(np.log(110e3), 0.3, minutes)
    mem = 80 + rng.normal(0, 0.3, minutes)
    return pd.DataFrame({'timestamp': ts, 'net_rx_bytes_sec': rx, 'net_tx_bytes_sec': tx, 'memory_percent': mem})


class HostEventTests(unittest.TestCase):
    def test_spike_outage_and_ram_drop_are_found_and_named(self):
        df = _host()
        df.loc[1000:1001, 'net_rx_bytes_sec'] = 16e6
        df.loc[2000:2008, ['net_rx_bytes_sec', 'net_tx_bytes_sec']] = 500.0
        df.loc[2500:, 'memory_percent'] -= 20
        rows = an.host_events(df)
        near = lambda r, i: abs(r[0] - df['timestamp'][i]) <= pd.Timedelta('2min')
        self.assertTrue(any(near(r, 1000) and r[3] == 'Pico de tráfego' for r in rows), rows)
        self.assertTrue(any(near(r, 2000) and r[3].startswith('Queda de tráfego') for r in rows), rows)
        ram = [r for r in rows if r[2] == 'RAM (host)']
        self.assertTrue(any(r[3].startswith('Queda brusca de RAM') for r in ram), ram)

    def test_quiet_host_produces_few_events(self):
        self.assertLessEqual(len(an.host_events(_host())), 5, 'IF candidates must pass the 3x magnitude check')

    def test_short_window_is_skipped(self):
        self.assertEqual(an.host_events(_host(30)), [])


class LogGroupTests(unittest.TestCase):
    def test_tty_lines_inherit_the_entry_timestamp_and_are_grouped(self):
        text = ('2026-12-16T21:44:06.422842580Z >....\r[18:44:06] [Server thread/INFO]: ok\n'
                '\x1b[K\x1b[1;31m[18:44:07] [Server thread/ERROR] [mod/]: bad AABB 12\n'
                '2026-12-16T21:44:09.000000000Z \x1b[1;31m[18:44:09] [Server thread/ERROR] [mod/]: bad AABB 99\n'
                '2026-12-16T21:44:10.000000000Z 0 errors found\n')
        groups = an.log_groups(text)
        self.assertEqual(len(groups), 1)
        first, last, count, msg = groups[0]
        self.assertEqual(count, 2)
        self.assertEqual(msg, '[Server thread/ERROR] [mod/]: bad AABB #')
        self.assertLess(first, last)

    def test_lines_before_any_timestamp_are_ignored(self):
        self.assertEqual(an.log_groups('ERROR without stamp\n'), [])


class TableTests(unittest.TestCase):
    def test_newest_first_and_formatted(self):
        t0, t1 = pd.Timestamp('2026-12-15T05:28Z'), pd.Timestamp('2026-12-16T05:25Z')
        tab = an.table([[t0, t0, 'Rede (host)', 'a', ''], [t1, t1, 'Rede (host)', 'b', '']])
        self.assertEqual(list(tab['Tipo']), ['b', 'a'])
        self.assertEqual(tab['Início (UTC)'][0], '16/12 05:25')

    def test_empty(self):
        self.assertTrue(an.table([]).empty)


if __name__ == '__main__':
    unittest.main()
