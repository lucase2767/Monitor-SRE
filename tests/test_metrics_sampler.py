"""Single-writer contract for the real host telemetry sampler."""
import tempfile
import unittest
from pathlib import Path

from host_metrics import single_writer


class SamplerLockTests(unittest.TestCase):
    def test_second_sampler_cannot_hold_the_same_output_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'host_metrics.csv'
            with single_writer(output):
                with self.assertRaisesRegex(RuntimeError, 'already running'):
                    with single_writer(output):
                        self.fail('concurrent sampler acquired lock')
            with single_writer(output):
                pass


if __name__ == '__main__':
    unittest.main()
