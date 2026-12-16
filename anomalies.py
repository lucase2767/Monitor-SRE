"""Incident detection for the host page.

Network and RAM are scored per minute with Isolation Forest (one model each), and flagged
minutes that sit close together are merged into a single event. The forest only proposes
candidates: an event is kept when its size clears a plain threshold, which removes most of
the noise on a quiet host. Container restarts, OOM kills and repeated error lines from the
container logs are added to the same table.

The thresholds were tuned on three days of real data from the target server, which included
two 16 MB/s traffic spikes and two short connection drops.
"""
import json
import re
import subprocess
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

NET_CONTAMINATION = 0.01  # About 44 candidate minutes in a 72 h window.
RAM_CONTAMINATION = 0.005
RAM_MIN_SWING = 5.0  # Percentage points in 5 min; smaller shifts are just a new baseline.
RAM_CRITICAL = 95.0
SPIKE_RATIO = 3  # Keep peaks above 3x the baseline and drops below a third of it.
BASELINE_MINUTES = 60  # Rolling median that defines the normal level.
MERGE_GAP = pd.Timedelta('5min')
LOG_TAIL = 2000  # Lines per container; some logs have millions of lines.
DOCKER_TIMEOUT = 20
BOOT_GRACE = timedelta(minutes=10)  # Starts right after host boot are not restarts.
LOG_LEVEL = re.compile(r'\b(ERROR|FATAL|CRITICAL|SEVERE|PANIC|OutOfMemoryError|Exception)\b')
STAMP = re.compile(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}')  # Prefix added by docker logs --timestamps.
ANSI = re.compile(r'\x1b\[[0-9;]*[A-Za-z]')
COLUMNS = ['Início (UTC)', 'Fim (UTC)', 'Origem', 'Tipo', 'Detalhe']


def per_minute(df):
    cols = {'net_rx_bytes_sec': ['max', 'median'], 'net_tx_bytes_sec': 'max', 'memory_percent': 'mean'}
    m = df.set_index('timestamp').resample('1min').agg(cols).dropna()
    m.columns = ['rx', 'rxmed', 'tx', 'mem']
    return m


def flag(features, contamination):
    model = IsolationForest(n_estimators=200, contamination=contamination, random_state=42)
    return pd.Series(model.fit_predict(features) == -1, index=features.index)


def groups(mask):
    """Merge flagged minutes closer than MERGE_GAP into (start, end) pairs."""
    idx = mask[mask].index
    if idx.empty:
        return []
    ids = (idx.to_series().diff() > MERGE_GAP).cumsum()
    return [(g.min(), g.max()) for _, g in idx.to_series().groupby(ids.values)]


def fmt_bps(value):
    for unit in ('B/s', 'KB/s', 'MB/s'):
        if value < 1000:
            return f'{value:.0f} {unit}'
        value /= 1000
    return f'{value:.1f} GB/s'


def net_events(m):
    logs = np.log1p(m[['rx', 'tx', 'rxmed']])
    rel = logs - logs.rolling(BASELINE_MINUTES, min_periods=10).median()
    feats = pd.concat([logs[['rx', 'tx']], rel[['rx', 'tx']].add_prefix('r_')], axis=1).dropna()
    if len(feats) < BASELINE_MINUTES:
        return []
    base = m[['rx', 'tx']].rolling(BASELINE_MINUTES, min_periods=10).median()
    out = []
    for start, end in groups(flag(feats, NET_CONTAMINATION)):
        win, ref = m.loc[start:end], base.loc[start]
        if win['rx'].max() > SPIKE_RATIO * ref['rx'] or win['tx'].max() > SPIKE_RATIO * ref['tx']:
            kind = 'Pico de tráfego'
            det = (f"RX até {fmt_bps(win['rx'].max())}, TX até {fmt_bps(win['tx'].max())}"
                   f" (normal ~{fmt_bps(ref['rx'])} / {fmt_bps(ref['tx'])})")
        elif win['rx'].min() < ref['rx'] / SPIKE_RATIO:
            kind = 'Queda de tráfego (possível perda de conexão)'
            det = f"RX caiu para {fmt_bps(win['rx'].min())} (normal ~{fmt_bps(ref['rx'])})"
        else:
            continue
        out.append([start, end + pd.Timedelta('1min'), 'Rede (host)', kind, det])
    return out


def ram_events(m):
    swing = m['mem'].diff(5)
    feats = pd.concat([m['mem'], swing.rename('swing')], axis=1).dropna()
    if len(feats) < BASELINE_MINUTES:
        return []
    out = []
    for start, end in groups(flag(feats, RAM_CONTAMINATION)):
        win = swing.loc[start:end]
        low, high = win.min(), win.max()
        peak = m['mem'].loc[start:end].max()
        if low <= -RAM_MIN_SWING:
            kind, det = 'Queda brusca de RAM (processo encerrado: crash ou reinício?)', f'{low:+.1f} p.p. em 5 min'
        elif high >= RAM_MIN_SWING:
            kind, det = 'Alta brusca de RAM', f'{high:+.1f} p.p. em 5 min, pico {peak:.1f}%'
        elif peak >= RAM_CRITICAL:
            kind, det = 'RAM crítica', f'pico {peak:.1f}%'
        else:
            continue
        out.append([start, end + pd.Timedelta('1min'), 'RAM (host)', kind, det])
    return out


def host_events(df):
    m = per_minute(df)
    return net_events(m) + ram_events(m)


def docker(*args, both=False):
    """Run the docker CLI; container logs arrive on both streams, so both are returned."""
    res = subprocess.run(['docker', *args], capture_output=True, text=True, timeout=DOCKER_TIMEOUT,
                         encoding='utf-8', errors='replace')
    if res.returncode:
        raise RuntimeError(res.stderr.strip() or f'docker {args[0]} falhou')
    return res.stdout + res.stderr if both else res.stdout


def boot_time():
    with open('/proc/stat') as fh:
        sec = next(int(line.split()[1]) for line in fh if line.startswith('btime'))
    return datetime.fromtimestamp(sec, timezone.utc)


def parse_time(text):
    return pd.Timestamp(text[:26].rstrip('Z') + '+00:00') if text else None


def normalize(msg):
    """Group repeated log lines: drop timestamps, numbers and hex ids."""
    msg = ANSI.sub('', msg).split('\r')[-1]
    msg = re.sub(r'^\S*\d{2}:\d{2}:\d{2}\S*\s*', '', msg)
    return re.sub(r'0x[0-9a-f]+|\d+(\.\d+)?', '#', msg).strip()[:160]


def log_groups(text, top=3):
    """Top repeated error lines; lines inside a multi-line entry inherit the entry timestamp."""
    hits, stamp = {}, None
    for line in text.split('\n'):
        head, _, rest = line.partition(' ')
        if STAMP.match(head):
            stamp, line = head, rest
        if stamp is None or not LOG_LEVEL.search(line):
            continue
        key = normalize(line)
        first, _, count = hits.get(key, (stamp, stamp, 0))
        hits[key] = (first, stamp, count + 1)
    ranked = sorted(hits.items(), key=lambda kv: kv[1][2], reverse=True)[:top]
    return [(parse_time(f), parse_time(l), n, key) for key, (f, l, n) in ranked]


def container_events(hours):
    """Restarts, OOM kills and grouped error lines from the running containers."""
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    ids = docker('ps', '-q').split()
    if not ids:
        return []
    boot = boot_time()
    out = []
    for info in json.loads(docker('inspect', *ids)):
        name, state = info['Name'].lstrip('/'), info['State']
        started = parse_time(state.get('StartedAt'))
        if state.get('OOMKilled'):
            out.append([started, started, name, 'Encerrado por falta de memória (OOM)', 'reiniciado depois'])
        if started and started > since and started - boot > BOOT_GRACE:
            det = f"reinícios automáticos: {info.get('RestartCount', 0)}"
            out.append([started, started, name, 'Contêiner reiniciado', det])
        logs = docker('logs', '--since', since.strftime('%Y-%m-%dT%H:%M:%S'), '--tail', str(LOG_TAIL),
                      '--timestamps', name, both=True)
        for first, last, count, msg in log_groups(logs):
            out.append([first, last, name, f'Erro no log ({count}x)', msg])
    return out


def table(rows):
    df = pd.DataFrame(rows, columns=COLUMNS)
    if df.empty:
        return df
    for col in COLUMNS[:2]:
        df[col] = pd.to_datetime(df[col], utc=True)
    df = df.sort_values('Início (UTC)', ascending=False)
    for col in COLUMNS[:2]:
        df[col] = df[col].dt.strftime('%d/%m %H:%M')
    return df.reset_index(drop=True)
