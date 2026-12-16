"""Data access used by the dashboard: metric CSVs and recent journal errors."""
import json
import subprocess
from datetime import datetime, timezone

from containers_metrics import load_container_rows
from host_metrics import load_samples


def read_host_metrics():
    return load_samples()


def read_container_metrics():
    return load_container_rows()


def parse_journal(text):
    """Keep error-level entries (priority 0-3) from `journalctl -o json` output."""
    rows = []
    for line in text.splitlines():
        try:
            entry = json.loads(line)
            priority = int(entry.get('PRIORITY', 99))
            if priority > 3 or priority < 0:
                continue
            micros = int(entry.get('__REALTIME_TIMESTAMP', 0))
            timestamp = datetime.fromtimestamp(micros / 1_000_000, tz=timezone.utc).isoformat() if micros else ''
            message = ' '.join(str(entry.get('MESSAGE', '')).split())[:300]
            rows.append({'timestamp': timestamp,
                         'source': str(entry.get('SYSLOG_IDENTIFIER') or entry.get('_SYSTEMD_UNIT') or 'journal')[:80],
                         'priority': priority, 'message': message})
        except (ValueError, TypeError, OverflowError, AttributeError):
            continue
    return rows


def read_journal():
    try:
        result = subprocess.run(['journalctl', '--no-pager', '-o', 'json', '-p', '0..3', '-n', '30'],
                                capture_output=True, text=True, timeout=3, check=True)
        return parse_journal(result.stdout), None
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        return None, str(exc) or type(exc).__name__
