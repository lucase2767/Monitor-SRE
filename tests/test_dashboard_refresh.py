"""Structural checks on dashboard.py: refresh timers, caches, charts and navigation."""
import ast
import re
import unittest
from pathlib import Path


def _calls(node):
    return {call.func.id for call in ast.walk(node) if isinstance(call, ast.Call) and isinstance(call.func, ast.Name)}


def _run_every(function):
    for decorator in function.decorator_list:
        if isinstance(decorator, ast.Call) and getattr(decorator.func, 'attr', '') == 'fragment':
            for keyword in decorator.keywords:
                if keyword.arg == 'run_every':
                    return keyword.value
    return None


class DashboardContractTests(unittest.TestCase):
    def setUp(self):
        self.source = Path('dashboard.py').read_text(encoding='utf-8')
        tree = ast.parse(self.source)
        self.functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
        self.constants = {target.id: node.value.value for node in tree.body if isinstance(node, ast.Assign)
                          for target in node.targets if isinstance(node.value, ast.Constant)}

    def test_exactly_one_timer_per_tab(self):
        fragments = [name for name, node in self.functions.items() if _run_every(node)]
        self.assertEqual(sorted(fragments), ['container_tab', 'host_tab'])
        for name in fragments:
            self.assertEqual(_run_every(self.functions[name]).id, 'STAT_REFRESH', name)

    def test_no_plotly(self):
        self.assertNotIn('plotly', self.source)
        self.assertIn('st.line_chart', self.source)

    def test_chart_data_is_cached_for_thirty_seconds(self):
        self.assertEqual(self.constants['CHART_TTL'], 30)
        for name in ('host_win_frame', 'container_chart_frame'):
            decorators = self.functions[name].decorator_list
            self.assertTrue(any(isinstance(d, ast.Call) and getattr(d.func, 'attr', '') == 'cache_data'
                                for d in decorators), name)

    def test_fragments_read_the_right_sources(self):
        self.assertIn('host_frame', _calls(self.functions['host_tab']))
        self.assertIn('host_win_frame', _calls(self.functions['host_tab']))
        self.assertIn('read_host_metrics', _calls(self.functions['host_frame']))
        self.assertIn('container_frame', _calls(self.functions['container_tab']))
        self.assertIn('container_chart_frame', _calls(self.functions['container_tab']))
        self.assertIn('container_table', _calls(self.functions['container_frame']))
        self.assertIn('read_container_metrics', _calls(self.functions['container_table']))

    def test_slider_and_demo_mode_stay_removed(self):
        for removed in ('detect_anomalies', 'slider', 'toggle', 'access_detected', 'host_model'):
            self.assertNotIn(removed, self.source, removed)

    def test_incident_table_is_cached_and_rendered_on_the_host_page(self):
        self.assertIn('incident_section', _calls(self.functions['host_tab']))
        decorators = self.functions['incidents'].decorator_list
        self.assertTrue(any(isinstance(d, ast.Call) and getattr(d.func, 'attr', '') == 'cache_data' for d in decorators))

    def test_network_charts_use_a_fixed_two_megabyte_axis(self):
        self.assertEqual(self.constants['NET_CAP_MB'], 2)
        self.assertIn('domain=[0, cap]', self.source)
        self.assertIn('NET_CAP_MB', ast.dump(self.functions['net_chart']))
        self.assertIn('net_chart', _calls(self.functions['host_tab']))
        self.assertIn('net_chart', _calls(self.functions['container_tab']))

    def test_network_chart_zooms_on_time_and_offers_periods(self):
        self.assertIn("bind='scales', encodings=['x']", self.source)
        self.assertIn('host_win_frame', _calls(self.functions['host_tab']))
        self.assertEqual(sum(isinstance(n, ast.Call) and getattr(n.func, 'id', '') == 'period'
                             for n in ast.walk(self.functions['host_tab'])), 2, 'usage and network charts')
        self.assertIn('zchart', _calls(self.functions['host_tab']), 'usage chart shares the zoomable chart')
        decorators = self.functions['host_win_frame'].decorator_list
        self.assertTrue(any(isinstance(d, ast.Call) and getattr(d.func, 'attr', '') == 'cache_data' for d in decorators))

    def test_no_remote_shell_or_channel_modes(self):
        for removed in ('components.iframe', 'terminal_tab', 'MONITOR_MODE', 'TERMINAL_PORT'):
            self.assertNotIn(removed, self.source, removed)

    def test_navigation_is_sidebar_based_and_wordmark_replaces_the_title(self):
        self.assertNotIn('st.tabs', self.source)
        self.assertIn('st.sidebar', self.source)
        self.assertIn("position='hidden'", self.source, 'sidebar renders its own grouped page links')
        self.assertIn('st.page_link', self.source)
        self.assertIn('>MONITOR<', self.source)
        self.assertNotIn('Monitor SRE · host', self.source)
        self.assertIn('#E95420', self.source, 'Ubuntu orange must appear in the accents')

    def test_chart_palette_matches_column_count(self):
        source = Path('dashboard.py').read_text(encoding='utf-8')
        namespace = {}
        exec(source[source.index('UBUNTU = {'):source.index('st.set_page_config')], namespace)
        exec(source[source.index('def palette_for'):source.index('def chart(')], namespace)
        palette_for = namespace['palette_for']
        self.assertEqual(len(palette_for(['a', 'b'])), 2)
        self.assertEqual(len(palette_for(['a', 'b', 'c'])), 3)
        self.assertEqual(palette_for(['a', 'b'])[0], '#E95420')
        self.assertEqual(palette_for(['a', 'b', 'c', 'd'])[3], '#E95420')

    def test_content_clears_the_fixed_header(self):
        pad = re.search(r'\.block-container \{padding-top: ([\d.]+)rem', self.source)
        self.assertIsNotNone(pad)
        self.assertGreater(float(pad.group(1)), 3.75, 'header is 3.75rem; less padding cuts the page top')

    def test_fragment_queue_guard_is_applied_at_import(self):
        self.assertIn('fragment_queue_fix.apply()', self.source)


if __name__ == '__main__':
    unittest.main()
