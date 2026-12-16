"""Host telemetry read straight from /proc, stored in a bounded CSV window."""
import csv
import fcntl
import math
import os
import shutil
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

DATA_DIR = Path(os.environ.get('MONITOR_DATA_DIR') or Path(__file__).resolve().parent)
DATA_FILE = DATA_DIR / 'host_metrics.csv'
FEATURES = ('cpu_percent', 'memory_percent', 'disk_percent', 'net_rx_bytes_sec',
            'net_tx_bytes_sec', 'process_count', 'load1')
COLUMNS = ('timestamp', *FEATURES, 'disk_total_bytes')
DEFAULT_CADENCE = 5  # Seconds between samples; the dashboard refreshes at the same pace.
MAX_ROWS = 51840  # 72 h at the default cadence.


def cpu_percent(before, after):
    def counters(line):
        values = [int(x) for x in line.split()[1:]]
        return sum(values), values[3] + (values[4] if len(values) > 4 else 0)
    total_a, idle_a = counters(before)
    total_b, idle_b = counters(after)
    delta = total_b - total_a
    return max(0.0, min(100.0, 100 * (1 - (idle_b - idle_a) / delta))) if delta > 0 else None


def memory_percent(text):
    fields = {parts[0].rstrip(':'): int(parts[1]) for line in text.splitlines()
              if (parts := line.split()) and len(parts) >= 2 and parts[1].isdigit()}
    total = fields.get('MemTotal', 0)
    available = fields.get('MemAvailable')
    return 100 * (total - available) / total if total and available is not None else None


def network_bytes(text):
    receive = transmit = 0
    for line in text.splitlines():
        if ':' not in line:
            continue
        interface, values = line.split(':', 1)
        if interface.strip() == 'lo':
            continue
        parts = values.split()
        if len(parts) >= 16:
            receive += int(parts[0])
            transmit += int(parts[8])
    return receive, transmit


def _read(path):
    return Path(path).read_text(encoding='utf-8')


def collect_sample(interval=0.2):
    """Read the kernel counters twice, `interval` seconds apart, and turn them into rates."""
    start = time.monotonic()
    cpu_before = _read('/proc/stat').splitlines()[0]
    net_before = network_bytes(_read('/proc/net/dev'))
    time.sleep(interval)
    elapsed = max(time.monotonic() - start, 0.001)
    cpu_after = _read('/proc/stat').splitlines()[0]
    net_after = network_bytes(_read('/proc/net/dev'))
    disk = shutil.disk_usage('/')
    processes = sum(entry.name.isdigit() for entry in os.scandir('/proc'))
    cpu = cpu_percent(cpu_before, cpu_after)
    if cpu is None:
        raise ValueError('CPU counter interval was unavailable')
    memory = memory_percent(_read('/proc/meminfo'))
    if memory is None:
        raise ValueError('Memory counters were unavailable')
    return {
        'timestamp': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'cpu_percent': round(cpu, 3),
        'memory_percent': round(memory, 3),
        'disk_percent': round(100 * disk.used / disk.total, 3),
        'net_rx_bytes_sec': round(max(0, net_after[0] - net_before[0]) / elapsed, 3),
        'net_tx_bytes_sec': round(max(0, net_after[1] - net_before[1]) / elapsed, 3),
        'process_count': processes,
        'load1': os.getloadavg()[0],
        'disk_total_bytes': disk.total,
    }


def append_rows(path, columns, rows, max_rows):
    """Append rows to a CSV and trim it to the newest `max_rows` with an atomic replace."""
    if max_rows < 1:
        raise ValueError('max_rows must be positive')
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    exists = path.exists() and path.stat().st_size > 0
    with path.open('a', newline='', encoding='utf-8') as output:
        writer = csv.DictWriter(output, fieldnames=columns, extrasaction='ignore')
        if not exists:
            writer.writeheader()
        writer.writerows(rows)
    with path.open(newline='', encoding='utf-8') as source:
        kept = list(csv.DictReader(source))
    if len(kept) > max_rows:
        tmp = path.with_suffix('.tmp')
        with tmp.open('w', newline='', encoding='utf-8') as output:
            writer = csv.DictWriter(output, fieldnames=columns, extrasaction='ignore')
            writer.writeheader()
            writer.writerows(kept[-max_rows:])
        os.replace(tmp, path)


def append_sample(path, row, max_rows=MAX_ROWS):
    if not all(field in row and row[field] is not None for field in COLUMNS):
        raise ValueError('A complete host metrics observation is required')
    append_rows(path, COLUMNS, [row], max_rows)


def load_samples(path=DATA_FILE):
    path = Path(path)
    if not path.exists():
        return []
    with path.open(newline='', encoding='utf-8') as source:
        reader = csv.DictReader(source)
        if not set(COLUMNS).issubset(reader.fieldnames or []):
            return []
        rows = []
        for row in reader:
            try:
                datetime.fromisoformat(row['timestamp'])
                parsed = {field: float(row[field]) for field in FEATURES}
                if not all(math.isfinite(value) for value in parsed.values()):
                    continue
                rows.append({'timestamp': row['timestamp'], **parsed,
                             'disk_total_bytes': float(row['disk_total_bytes'])})
            except (ValueError, TypeError, KeyError):
                continue
        return rows


@contextmanager
def single_writer(path):
    """Advisory lock so only one sampler writes to a given file."""
    lock_path = Path(str(path) + '.lock')
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError('sampler already running for this output') from exc
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
