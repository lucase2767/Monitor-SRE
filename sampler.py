"""Sampler process: host and container metrics on the same cadence."""
import argparse
import sys
import time
from pathlib import Path

import containers_metrics as cm
import host_metrics as hm

MIN_CADENCE = 2


def sample_cycle(host_path, container_path):
    hm.append_sample(host_path, hm.collect_sample())
    try:
        cm.append_container_rows(container_path, cm.collect_containers())
    except cm.DockerUnavailable as exc:
        print(f'containers indisponiveis: {exc}', file=sys.stderr, flush=True)


def run(host_path, container_path, cadence):
    with hm.single_writer(host_path):
        while True:
            started = time.monotonic()
            sample_cycle(host_path, container_path)
            time.sleep(max(0, cadence - (time.monotonic() - started)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--once', action='store_true')
    parser.add_argument('--host-output', type=Path, default=hm.DATA_FILE)
    parser.add_argument('--container-output', type=Path, default=cm.CONTAINER_DATA_FILE)
    parser.add_argument('--cadence', type=int, default=hm.DEFAULT_CADENCE)
    args = parser.parse_args()
    if args.once:
        sample_cycle(args.host_output, args.container_output)
    else:
        run(args.host_output, args.container_output, max(MIN_CADENCE, args.cadence))
