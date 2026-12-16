"""Reproduction of streamlit#18180 and proof that the guard keeps the full run's deltas.

Mirrors the minimal reproduction from the upstream issue: a completed full-app run is still
queued when a `run_every` fragment rerun triggers a fragment-scoped clear.
"""
import unittest

from streamlit.proto.ForwardMsg_pb2 import ForwardMsg
from streamlit.runtime.forward_msg_queue import ForwardMsgQueue

import fragment_queue_fix


def _delta(path, fragment='', block=False):
    message = ForwardMsg()
    message.metadata.delta_path[:] = path
    if fragment:
        message.delta.fragment_id = fragment
    if block:
        message.delta.add_block.vertical.SetInParent()
    else:
        message.delta.new_element.text.body = 'x'
    return message


def _new_session():
    message = ForwardMsg()
    message.new_session.SetInParent()
    return message


def _finished(status=ForwardMsg.FINISHED_SUCCESSFULLY):
    message = ForwardMsg()
    message.script_finished = status
    return message


def _full_run_queue():
    queue = ForwardMsgQueue()
    queue.enqueue(_new_session())
    queue.enqueue(_delta([0, 0]))
    queue.enqueue(_delta([0, 1], fragment='A', block=True))
    queue.enqueue(_delta([0, 1, 0], fragment='A'))
    queue.enqueue(_delta([0, 2], fragment='B', block=True))
    queue.enqueue(_delta([0, 2, 0], fragment='B'))
    queue.enqueue(_finished())
    return queue


def _fragment_deltas(queue):
    return [m for m in queue._queue if m.WhichOneof('type') == 'delta' and m.delta.fragment_id]


class FragmentClearGuardTests(unittest.TestCase):
    def setUp(self):
        fragment_queue_fix.apply()

    def test_guard_is_applied_once(self):
        self.assertTrue(getattr(ForwardMsgQueue, fragment_queue_fix._FLAG, False))
        self.assertFalse(fragment_queue_fix.apply())

    def test_finished_full_run_keeps_its_fragment_deltas(self):
        queue = _full_run_queue()
        before = len(queue)
        queue.clear(retain_lifecycle_msgs=True, fragment_ids_this_run=['A', 'B'])
        self.assertEqual(len(queue), before, 'the queued full run must survive a fragment clear')
        self.assertEqual(len(_fragment_deltas(queue)), 4)
        finishes = [m for m in queue._queue if m.WhichOneof('type') == 'script_finished']
        self.assertEqual(finishes[0].script_finished, ForwardMsg.FINISHED_SUCCESSFULLY)

    def test_messages_after_the_finished_run_are_still_filtered(self):
        queue = _full_run_queue()
        queue.enqueue(_delta([0, 3], fragment='A', block=True))
        queue.clear(retain_lifecycle_msgs=True, fragment_ids_this_run=['A'])
        paths = [tuple(m.metadata.delta_path) for m in _fragment_deltas(queue)]
        self.assertIn((0, 1), paths, 'the completed run keeps its deltas')
        self.assertNotIn((0, 3), paths, 'deltas queued after that run are still cleared')

    def test_full_app_clear_behaviour_is_unchanged(self):
        queue = _full_run_queue()
        queue.clear(retain_lifecycle_msgs=True, fragment_ids_this_run=None)
        self.assertEqual(_fragment_deltas(queue), [])
        finishes = [m for m in queue._queue if m.WhichOneof('type') == 'script_finished']
        self.assertEqual(finishes[0].script_finished, ForwardMsg.FINISHED_EARLY_FOR_RERUN)

    def test_non_lifecycle_clear_empties_the_queue(self):
        queue = _full_run_queue()
        queue.clear()
        self.assertEqual(len(queue), 0)


class DashboardAppliesGuardTests(unittest.TestCase):
    def test_dashboard_applies_the_guard_before_rendering(self):
        from pathlib import Path
        source = Path('dashboard.py').read_text(encoding='utf-8')
        self.assertIn('fragment_queue_fix', source)
        self.assertIn('fragment_queue_fix.apply()', source)


if __name__ == '__main__':
    unittest.main()
