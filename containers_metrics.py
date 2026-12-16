"""Per-container metrics collected through the local Docker CLI."""
import csv
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from host_metrics import DATA_DIR, append_rows

CONTAINER_DATA_FILE = DATA_DIR / 'container_metrics.csv'
METRIC_FIELDS = ('cpu_percent', 'mem_usage_bytes', 'mem_limit_bytes', 'mem_percent',
                 'net_rx_bytes', 'net_tx_bytes', 'block_read_bytes', 'block_write_bytes', 'pids')
COLUMNS = ('timestamp', 'name', 'state', *METRIC_FIELDS)
MAX_ROWS = 20000  # Roughly 6 hours for four containers at the 5-second cadence.
DOCKER_TIMEOUT = 15  # Seconds; `docker stats --no-stream` alone takes about 3 s.
_UNIT_BYTES = {'B': 1, 'kB': 1000, 'KB': 1000, 'KiB': 1024, 'MB': 1000 ** 2, 'MiB': 1024 ** 2,
               'GB': 1000 ** 3, 'GiB': 1024 ** 3, 'TB': 1000 ** 4, 'TiB': 1024 ** 4}


class DockerUnavailable(RuntimeError):
    """Docker CLI is missing, not permitted for this user, or returned an error."""


def parse_size(text):
    match = re.fullmatch(r'\s*([\d.]+)\s*([A-Za-z]+)\s*', text)
    if not match or match.group(2) not in _UNIT_BYTES:
        raise ValueError(f'unrecognized size: {text!r}')
    return float(match.group(1)) * _UNIT_BYTES[match.group(2)]


def parse_pair(text):
    left, right = text.split('/', 1)
    return parse_size(left), parse_size(right)


def parse_states(text):
    """Map container name to state from `docker ps --format '{{json .}}'`."""
    return {entry['Names']: entry['State'].lower()
            for entry in (json.loads(line) for line in text.splitlines() if line.strip())}


def parse_stats(text):
    """Map container name to resource metrics from `docker stats --no-stream`."""
    stats = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        entry = json.loads(line)
        mem_usage, mem_limit = parse_pair(entry['MemUsage'])
        net_rx, net_tx = parse_pair(entry['NetIO'])
        block_read, block_write = parse_pair(entry['BlockIO'])
        stats[entry['Name']] = {
            'cpu_percent': float(entry['CPUPerc'].rstrip('%')),
            'mem_usage_bytes': mem_usage,
            'mem_limit_bytes': mem_limit,
            'mem_percent': float(entry['MemPerc'].rstrip('%')),
            'net_rx_bytes': net_rx,
            'net_tx_bytes': net_tx,
            'block_read_bytes': block_read,
            'block_write_bytes': block_write,
            'pids': int(entry['PIDs']),
        }
    return stats


def _docker(args):
    try:
        result = subprocess.run(['docker', *args], capture_output=True, text=True,
                                timeout=DOCKER_TIMEOUT, check=True)
    except subprocess.CalledProcessError as exc:
        raise DockerUnavailable(exc.stderr.strip() or f'docker exited with {exc.returncode}') from exc
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DockerUnavailable(str(exc) or type(exc).__name__) from exc
    return result.stdout


def collect_containers():
    """One row per running container; stopped ones are not recorded."""
    states = parse_states(_docker(['ps', '--filter', 'status=running', '--format', '{{json .}}']))
    stats = parse_stats(_docker(['stats', '--no-stream', '--format', '{{json .}}']))
    timestamp = datetime.now(timezone.utc).isoformat(timespec='seconds')
    return [{'timestamp': timestamp, 'name': name, 'state': state,
             **{field: stats.get(name, {}).get(field) for field in METRIC_FIELDS}}
            for name, state in sorted(states.items())]


def append_container_rows(path, rows, max_rows=MAX_ROWS):
    append_rows(path, COLUMNS, rows, max_rows)


def load_container_rows(path=CONTAINER_DATA_FILE):
    """Load the stored rows, skipping malformed lines and non-running states."""
    path = Path(path)
    if not path.exists():
        return []
    with path.open(newline='', encoding='utf-8') as source:
        reader = csv.DictReader(source)
        if not set(COLUMNS).issubset(reader.fieldnames or []):
            return []
        rows = []
        for raw in reader:
            try:
                datetime.fromisoformat(raw['timestamp'])
                if raw['state'] != 'running':
                    continue
                row = {'timestamp': raw['timestamp'], 'name': raw['name'], 'state': raw['state']}
                row.update({field: float(raw[field]) if raw[field] else None for field in METRIC_FIELDS})
            except (ValueError, TypeError, KeyError):
                continue
            rows.append(row)
        return rows

