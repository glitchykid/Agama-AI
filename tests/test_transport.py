from threading import Event
import unittest
from unittest.mock import patch
from uuid import uuid4

from addon.agama_ai import transport


class TransportTests(unittest.TestCase):
    def test_submit_retry_reuses_body_and_id(self):
        item = {"job_id": uuid4().hex, "mode": "live", "prompt": "A table", "inspection": []}
        pending = {"job_id": item["job_id"], "status": "planning"}
        complete = {**pending, "status": "completed"}
        with patch.object(transport, "exchange", side_effect=[OSError(), pending, complete]) as wire:
            reply = transport.run(item, "pair", 8765, Event())
        self.assertEqual(reply, complete)
        first, retry, poll = wire.call_args_list
        self.assertEqual(first.args, retry.args)
        self.assertEqual(poll.args[2:4], ("GET", "/v1/jobs/" + item["job_id"]))

    def test_cancellation_reaches_server_and_discards_result(self):
        item = {"job_id": uuid4().hex}
        stopped = Event()

        def respond(port, token, method, path, body=None):
            if method == "POST":
                stopped.set()
            return {"job_id": item["job_id"], "status": "planning"}

        with patch.object(transport, "exchange", side_effect=respond) as wire:
            with self.assertRaisesRegex(transport.NetworkError, "Cancelled"):
                transport.run(item, "pair", 8765, stopped)
        self.assertEqual([call.args[2] for call in wire.call_args_list], ["POST", "DELETE"])
