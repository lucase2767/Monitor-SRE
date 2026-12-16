"""watch_cts must rerun the app only after a container set change is seen twice."""
import unittest
from pathlib import Path


class _Rerun(Exception):
    pass


class _St:
    def __init__(self):
        self.session_state = {}

    def rerun(self, scope):
        raise _Rerun(scope)


def _load(names):
    source = Path('dashboard.py').read_text(encoding='utf-8')
    body = source[source.index('def watch_cts'):source.index('@st.fragment(run_every=STAT_REFRESH)\ndef container_tab')]
    st = _St()
    ns = {'st': st, 'container_names': lambda: list(names)}
    exec(body, ns)
    return st, ns['watch_cts']


class WatchContainersTests(unittest.TestCase):
    def test_unchanged_set_does_nothing(self):
        st, watch = _load(['a', 'b'])
        st.session_state['cts'] = ['a', 'b']
        watch()
        self.assertNotIn('chg', st.session_state)

    def test_new_container_reruns_on_the_second_tick(self):
        st, watch = _load(['a', 'b', 'c'])
        st.session_state['cts'] = ['a', 'b']
        watch()
        self.assertEqual(st.session_state['pend'], ['a', 'b', 'c'])
        with self.assertRaises(_Rerun) as ctx:
            watch()
        self.assertEqual(ctx.exception.args[0], 'app')
        self.assertEqual(st.session_state['chg'], (['c'], []))

    def test_single_flaky_read_is_ignored(self):
        names = ['a']
        st, watch = _load(names)
        st.session_state['cts'] = ['a', 'b']
        watch()
        names.extend(['b'])
        watch()
        self.assertNotIn('pend', st.session_state)
        self.assertNotIn('chg', st.session_state)

    def test_removed_container_is_reported(self):
        st, watch = _load(['a'])
        st.session_state['cts'] = ['a', 'b']
        watch()
        with self.assertRaises(_Rerun):
            watch()
        self.assertEqual(st.session_state['chg'], ([], ['b']))


if __name__ == '__main__':
    unittest.main()
