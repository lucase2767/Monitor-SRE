"""Journal parsing and the data sources read by the dashboard."""
import unittest
from pathlib import Path
from unittest.mock import patch

import sre_monitor as monitor


class MonitorDataTests(unittest.TestCase):
    def test_journal_parser_only_accepts_error_priority_and_bounds_messages(self):
        lines = '\n'.join([
            '{"PRIORITY":"3","MESSAGE":"disk failed\\nmore", "SYSLOG_IDENTIFIER":"kernel","__REALTIME_TIMESTAMP":"1760000000000000"}',
            '{"PRIORITY":"6","MESSAGE":"info","SYSLOG_IDENTIFIER":"foo"}',
            '{"PRIORITY":"2","MESSAGE":"critical","_SYSTEMD_UNIT":"docker.service"}',
            'not json',
        ])
        rows = monitor.parse_journal(lines)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['source'], 'kernel')
        self.assertEqual(rows[0]['message'], 'disk failed more')
        self.assertEqual(rows[1]['source'], 'docker.service')
        self.assertIn('timestamp', rows[0])

    def test_journal_failure_is_unknown_not_zero_errors(self):
        with patch.object(monitor.subprocess, 'run', side_effect=FileNotFoundError()):
            events, error = monitor.read_journal()
        self.assertIsNone(events)
        self.assertTrue(error)

    def test_dashboard_reads_only_real_monitor_data(self):
        source = Path('dashboard.py').read_text(encoding='utf-8')
        self.assertIn('read_host_metrics', source)
        self.assertIn('read_journal()', source)
        self.assertNotIn('access_detected', source)
        self.assertNotIn('Modo demonstração', source)


if __name__ == '__main__':
    unittest.main()
