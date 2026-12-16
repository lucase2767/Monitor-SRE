"""Guard against streamlit#18180: a fragment-run clear drops a finished full run's deltas.

When a `run_every` fragment rerun starts while a completed full-app run is still queued,
`ForwardMsgQueue.clear` removes that run's fragment deltas but keeps its
`FINISHED_SUCCESSFULLY`. The browser then prunes the tree and the page goes blank
("Cannot set a node at a delta path"). Confirmed upstream, still open on Streamlit 1.68.

This applies the workaround described in the issue: on a fragment-run clear, everything up
to and including the last `FINISHED_SUCCESSFULLY` is kept untouched, and the normal filter
is applied only to the messages that follow it. Full-app clears are left unchanged.

Remove this module once the upstream fix ships.
"""
from streamlit.proto.ForwardMsg_pb2 import ForwardMsg
from streamlit.runtime.forward_msg_queue import ForwardMsgQueue

_FLAG = '_monitor_sre_fragment_clear_guard'


def last_successful_finish(messages):
    """Index of the last queued full-run `FINISHED_SUCCESSFULLY`, or None."""
    found = None
    for index, message in enumerate(messages):
        if (message.WhichOneof('type') == 'script_finished'
                and message.script_finished == ForwardMsg.FINISHED_SUCCESSFULLY):
            found = index
    return found


def guarded_clear(original):
    def clear(self, retain_lifecycle_msgs=False, fragment_ids_this_run=None):
        if retain_lifecycle_msgs and fragment_ids_this_run is not None:
            cut = last_successful_finish(self._queue)
            if cut is not None:
                head, tail = self._queue[:cut + 1], self._queue[cut + 1:]
                self._queue = tail
                original(self, retain_lifecycle_msgs, fragment_ids_this_run)
                self._queue = head + self._queue
                self._delta_index_map = {}
                return
        return original(self, retain_lifecycle_msgs, fragment_ids_this_run)
    return clear


def apply():
    """Patch ForwardMsgQueue.clear once; returns True when this call applied it."""
    if getattr(ForwardMsgQueue, _FLAG, False):
        return False
    ForwardMsgQueue.clear = guarded_clear(ForwardMsgQueue.clear)
    setattr(ForwardMsgQueue, _FLAG, True)
    return True
