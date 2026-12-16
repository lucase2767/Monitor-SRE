"""Monitor SRE: host and container dashboard built on Streamlit.

Each page is a single `run_every` fragment holding both cards and charts. Splitting them into
separate timers triggers streamlit#18180 (the page goes blank intermittently), so the refresh
rate is tuned through the data caches instead. Charts are plain Vega-Lite (native charts and
Altair); Plotly is not used.
"""
import os
import platform
import socket
import subprocess
import time
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import anomalies
import fragment_queue_fix
from host_metrics import DEFAULT_CADENCE
from sre_monitor import read_container_metrics, read_host_metrics, read_journal

fragment_queue_fix.apply()  # streamlit#18180: fragment reruns can blank the page.

STAT_REFRESH = f'{DEFAULT_CADENCE}s'
CHART_TTL = 30  # Seconds; cards refresh every tick, chart data less often.
CHART_POINTS = 600  # 72 h at 5 s is ~52k samples, far too many to redraw every tick.
PERIODS = {'1 h': 1, '6 h': 6, '24 h': 24, '72 h': 72}
LABELS = {'cpu_percent': 'CPU', 'memory_percent': 'RAM', 'disk_percent': 'Disco', 'net_rx_bytes_sec': 'RX',
          'net_tx_bytes_sec': 'TX', 'net_rx_rate': 'RX', 'net_tx_rate': 'TX'}
NET_CAP_MB = 2  # Fixed y axis, otherwise the scale jumps on every redraw.
INCIDENT_TTL = 60  # Detection takes ~1.5 s, so it runs at most once a minute.
WINDOW_HOURS = 72  # Same window kept on disk by host_metrics.MAX_ROWS.
UBUNTU = {'orange': '#E95420', 'aubergine': '#AF7AA1', 'warm_grey': '#AEA79F'}
st.set_page_config(page_title='Monitor SRE', layout='wide', page_icon=':material/monitoring:')

STYLE = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Ubuntu:wght@400;500&display=swap');
.block-container {padding-top: 4.5rem;  /* clears the 3.75rem fixed header */}
.wordmark {font-family:'Ubuntu', sans-serif; font-size:1.45rem; font-weight:500; letter-spacing:0.32em; color:var(--text-color);}
.wm-sub {font-size:0.74rem; opacity:0.6; margin-top:-0.2rem;}
.nav-h {font-size:0.68rem; font-weight:600; letter-spacing:0.12em; text-transform:uppercase; color:#AEA79F;
    margin:0.9rem 0 0.2rem 0.2rem;}
.inf {font-size:0.74rem; line-height:1.55; opacity:0.75;}
.inf b {font-weight:500; color:#AEA79F;}
div[data-testid="stMetric"] {background: rgba(174,167,159,0.06); border: 1px solid rgba(174,167,159,0.28);
    border-radius: 10px; padding: 0.8rem 1rem;}
div[data-testid="stMetricValue"] {font-size: 1.8rem;}
div[data-testid="stSidebar"] {border-right: 1px solid rgba(174,167,159,0.25);}
div[data-testid="stSidebar"] hr {margin-top: 0.6rem; margin-bottom: 0.6rem;}
div[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"] {border-radius: 8px; border-left: 3px solid transparent;}
div[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"]:hover {border-left-color: #E95420;}
</style>
"""


def fmt_pct(value):
    return '—' if pd.isna(value) else f'{value:.1f}%'


def fmt_rate(value):
    if pd.isna(value):
        return '—'
    for unit in ('B/s', 'KiB/s', 'MiB/s'):
        if abs(value) < 1024:
            return f'{value:.1f} {unit}'
        value /= 1024
    return f'{value:.1f} GiB/s'


def fmt_mib(value):
    return '—' if pd.isna(value) else f'{value / 2 ** 20:.0f} MiB'


def add_net_rates(df):
    seconds = df['timestamp'].diff().dt.total_seconds()
    for direction in ('rx', 'tx'):
        counter = pd.to_numeric(df[f'net_{direction}_bytes'], errors='coerce')
        df[f'net_{direction}_rate'] = counter.diff().clip(lower=0) / seconds
    return df


def bucket(df, limit=CHART_POINTS):
    """Downsample into fixed time bins aligned to the epoch.

    Because the bins do not move when new samples arrive, old points and peaks look the same
    on every redraw. Network columns keep the bin maximum so short spikes survive; the rest
    use the mean.
    """
    if len(df) <= limit:
        return df
    span = (df['timestamp'].iloc[-1] - df['timestamp'].iloc[0]).total_seconds()
    sec = max(DEFAULT_CADENCE, -(-int(span) // limit))
    sec = -(-sec // 60) * 60 if sec > 60 else sec
    num = df.set_index('timestamp').select_dtypes('number')
    agg = {c: 'max' if c.startswith('net_') else 'mean' for c in num.columns}
    return num.resample(f'{sec}s', origin='epoch').agg(agg).dropna(how='all').reset_index()


@st.cache_data(ttl=60, show_spinner=False)
def sys_inf():
    """Host facts for the sidebar, read from /proc and /etc/os-release."""
    osr = dict(line.split('=', 1) for line in Path('/etc/os-release').read_text().splitlines() if '=' in line)
    upt = int(float(Path('/proc/uptime').read_text().split()[0]))
    mem = next(int(line.split()[1]) for line in Path('/proc/meminfo').read_text().splitlines() if line.startswith('MemTotal'))
    return {'host': socket.gethostname(), 'os': osr.get('PRETTY_NAME', 'Linux').strip('"'),
            'kernel': platform.release(), 'cpus': os.cpu_count(), 'ram': mem / 2 ** 20,
            'up': f'{upt // 86400}d {upt % 86400 // 3600}h {upt % 3600 // 60}min'}


def sidebar(groups):
    """Wordmark, grouped page links and a short host summary at the bottom."""
    try:
        inf = sys_inf()
    except OSError:
        inf = None
    st.markdown('<div class="wordmark">MONITOR</div>', unsafe_allow_html=True)
    if inf:
        st.markdown(f'<div class="wm-sub">{inf["host"]} · {inf["os"]}</div>', unsafe_allow_html=True)
    st.divider()
    for title, pgs in groups.items():
        st.markdown(f'<div class="nav-h">{title}</div>', unsafe_allow_html=True)
        for pg in pgs:
            st.page_link(pg)
    st.divider()
    if inf:
        st.markdown(f'<div class="inf"><b>Ativo há</b> {inf["up"]}<br><b>Kernel</b> {inf["kernel"]}<br>'
                    f'<b>Recursos</b> {inf["cpus"]} CPUs · {inf["ram"]:.1f} GiB RAM<br>'
                    f'<b>Janela</b> {WINDOW_HOURS} h · cards {DEFAULT_CADENCE} s · gráficos {CHART_TTL} s<br>'
                    f'<b>Atualizado</b> {time.strftime("%H:%M:%S")}</div>', unsafe_allow_html=True)


@st.cache_data(ttl=4, show_spinner=False)
def host_frame():
    rows = read_host_metrics()
    if not rows:
        return None
    df = pd.DataFrame(rows)
    df['timestamp'] = pd.to_datetime(df['timestamp'], utc=True)
    return df


@st.cache_data(ttl=4, show_spinner=False)
def container_table():
    rows = read_container_metrics()
    if not rows:
        return None
    df = pd.DataFrame(rows)
    df['timestamp'] = pd.to_datetime(df['timestamp'], utc=True)
    return df


def container_frame(name):
    df = container_table()
    if df is None:
        return None
    rows = df[df['name'] == name]
    if rows.empty:
        return None
    return add_net_rates(rows.copy())


@st.cache_data(ttl=CHART_TTL, show_spinner=False)
def container_chart_frame(name):
    df = container_frame(name)
    return None if df is None else bucket(df)


def palette_for(columns):
    """Ubuntu colors, repeated if there are more columns than colors."""
    order = [UBUNTU['orange'], UBUNTU['aubergine'], UBUNTU['warm_grey']]
    return [order[i % len(order)] for i in range(len(columns))]


def chart(df, columns, title):
    st.caption(title)
    st.line_chart(df.set_index('timestamp')[columns], color=palette_for(columns), height=280)


def zchart(df, columns, title, key, cap, unit, scale=1):
    """Line chart with a fixed 0-cap y axis. Scroll zooms and drag pans the time axis."""
    st.caption(f'{title} · escala fixa até {cap} {unit} · role para dar zoom, arraste para mover, duplo clique volta')
    data = df[['timestamp', *columns]].rename(columns=LABELS).melt('timestamp', var_name='série', value_name='valor')
    data['valor'] = data['valor'] / scale
    names = [LABELS.get(c, c) for c in columns]
    zoom = alt.selection_interval(bind='scales', encodings=['x'])
    line = alt.Chart(data).mark_line(clip=True).encode(
        x=alt.X('timestamp:T', title=None),
        y=alt.Y('valor:Q', title=unit, scale=alt.Scale(domain=[0, cap], clamp=True)),
        color=alt.Color('série:N', scale=alt.Scale(domain=names, range=palette_for(columns)),
                        legend=alt.Legend(orient='bottom', title=None))).add_params(zoom).properties(height=280)
    st.altair_chart(line, width='stretch', key=key)


def net_chart(df, columns, title, key):
    zchart(df, columns, title, key, NET_CAP_MB, 'MB/s', 1e6)


def period(key):
    return st.segmented_control('Período', list(PERIODS), default='72 h', key=key,
                                label_visibility='collapsed') or '72 h'


@st.cache_data(ttl=CHART_TTL, show_spinner=False)
def host_win_frame(hours):
    """Last `hours` of host data, binned again so short periods keep more detail."""
    df = host_frame()
    if df is None:
        return None
    return bucket(df[df['timestamp'] >= df['timestamp'].iloc[-1] - pd.Timedelta(hours=hours)])


@st.cache_data(ttl=INCIDENT_TTL, show_spinner=False)
def incidents():
    """Incident table plus a warning when Docker could not be queried."""
    rows, warn = [], None
    df = host_frame()
    if df is not None:
        rows += anomalies.host_events(df)
    try:
        rows += anomalies.container_events(WINDOW_HOURS)
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as exc:
        warn = f'Sinais de contêiner indisponíveis: {exc}'
    return anomalies.table(rows), warn


def incident_section():
    st.markdown('##### Incidentes detectados')
    st.caption(f'Isolation Forest sobre rede e RAM do host (por minuto, últimas {WINDOW_HOURS} h) + reinícios, '
               f'OOM e erros recentes nos logs dos contêineres · recalculado a cada {INCIDENT_TTL} s · UTC')
    tab, warn = incidents()
    if warn:
        st.warning(warn)
    if tab.empty:
        st.info('Nenhum incidente encontrado na janela.')
        return
    st.dataframe(tab, hide_index=True, height=min(420, 38 + 35 * len(tab)), width='stretch', key='incidents')


@st.fragment(run_every=STAT_REFRESH)
def host_tab():
    watch_cts()
    df = host_frame()
    if df is None:
        st.info('Aquecimento: aguardando amostras reais. Verifique o coletor (`sampler.py`).')
        return
    latest = df.iloc[-1]
    a, b, c, d = st.columns(4)
    a.metric('CPU', f"{latest['cpu_percent']:.1f}%")
    b.metric('RAM', f"{latest['memory_percent']:.1f}%")
    c.metric('Disco /', f"{latest['disk_percent']:.1f}%")
    d.metric('Carga 1 min', f"{latest['load1']:.2f}")
    st.caption(f"Última amostra: {latest['timestamp']:%Y-%m-%d %H:%M:%S} · processos: {int(latest['process_count'])}"
               f' · cards a cada {DEFAULT_CADENCE} s, dados dos gráficos a cada {CHART_TTL} s · UTC')
    left, right = st.columns(2)
    with left:
        per = period('use_per')
        zchart(host_win_frame(PERIODS[per]), ['cpu_percent', 'memory_percent', 'disk_percent'],
               f'Utilização do host · {per}', 'use-host', 100, '%')
    with right:
        per = period('net_per')
        net_chart(host_win_frame(PERIODS[per]), ['net_rx_bytes_sec', 'net_tx_bytes_sec'],
                  f'Taxa de rede (exceto loopback) · {per}', 'net-host')
    incident_section()


def container_names():
    df = container_table()
    if df is None:
        return []
    latest = df['timestamp'].max()
    return sorted(df.loc[df['timestamp'] == latest, 'name'].unique())


def watch_cts():
    """Rerun the whole app when the set of running containers changes.

    Only the page fragments rerun on a timer, so the sidebar would otherwise keep the old
    list. The change has to show up on two ticks in a row, which keeps a single bad Docker
    read from making the menu flicker.
    """
    cur = container_names()
    if cur == st.session_state.get('cts', cur):
        st.session_state.pop('pend', None)
        return
    if st.session_state.get('pend') != cur:
        st.session_state['pend'] = cur
        return
    old = set(st.session_state['cts'])
    st.session_state['chg'] = (sorted(set(cur) - old), sorted(old - set(cur)))
    st.rerun(scope='app')


@st.fragment(run_every=STAT_REFRESH)
def container_tab(name):
    watch_cts()
    df = container_frame(name)
    if df is None:
        st.info(f'Sem amostras do contêiner {name}. Verifique o coletor (sampler.py) e o acesso ao Docker.')
        return
    latest = df.iloc[-1]
    a, b, c, d = st.columns(4)
    a.metric('CPU', fmt_pct(latest['cpu_percent']))
    b.metric('Memória', fmt_pct(latest['mem_percent']), f"{fmt_mib(latest['mem_usage_bytes'])} usados")
    c.metric('Rede RX', fmt_rate(latest['net_rx_rate']), f"TX {fmt_rate(latest['net_tx_rate'])}", delta_color='off')
    d.metric('Processos (PIDs)', '—' if pd.isna(latest['pids']) else int(latest['pids']))
    st.caption(f"Última amostra: {latest['timestamp']} · estado: {latest['state']} · UTC")
    plot = container_chart_frame(name)
    if plot is None:
        return
    left, right = st.columns(2)
    with left:
        chart(plot, ['cpu_percent', 'mem_percent'], f'{name}: CPU e memória')
    with right:
        net_chart(plot, ['net_rx_rate', 'net_tx_rate'], f'{name}: taxa de rede', key=f'net-{name}')


def system_section():
    with st.expander('Erros recentes do journal'):
        events, error = read_journal()
        if error:
            st.warning('Journal indisponível; estado desconhecido (não significa zero erros).')
        elif events:
            st.dataframe(pd.DataFrame(events), width='stretch')
        else:
            st.info('Nenhum erro retornado no recorte recente do journal.')


def host_page():
    host_tab()
    system_section()


def container_page(name):
    return st.Page(lambda: container_tab(name), title=name, icon=':material/deployed_code:', url_path=f'c-{name}')


def main():
    st.markdown(STYLE, unsafe_allow_html=True)
    groups = {'Sistema': [st.Page(host_page, title='Host', icon=':material/dns:', url_path='host', default=True)]}
    names = container_names()
    st.session_state['cts'] = names
    st.session_state.pop('pend', None)
    new, gone = st.session_state.pop('chg', ([], []))
    for name in new:
        st.toast(f'Novo contêiner detectado: {name}', icon=':material/add_circle:')
    for name in gone:
        st.toast(f'Contêiner parado ou removido: {name}', icon=':material/remove_circle:')
    cts = [container_page(name) for name in names]
    if cts:
        groups[f'Contêineres · {len(cts)} ativos'] = cts
    nav = st.navigation(groups, position='hidden')
    with st.sidebar:
        sidebar(groups)
    nav.run()


if __name__ == '__main__':
    main()
