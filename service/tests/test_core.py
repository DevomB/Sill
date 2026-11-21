"""The envelope: what a request must be, what comes back, and what a refusal leaves behind."""

from __future__ import annotations

import contextlib
import io
import json

from support import NOW, StoreCase, problems, vectors

from sill import VERSION, core


class Hello(StoreCase):
    def test_the_vectors_exchanges(self):
        for exchange in vectors("service")["exchanges"]:
            with self.subTest(exchange["name"]):
                response = self.send(json.dumps(exchange["request"]))
                expected = exchange["response"]
                self.assertEqual(response["id"], expected["id"])
                if expected["ok"]:
                    self.assertEqual(response["result"], {**expected["result"], "service": VERSION})
                    self.assertEqual(problems(response["result"], "envelope.json#/$defs/hello"), [])
                else:
                    self.assertEqual(response["error"], expected["error"])

    def test_what_hello_refuses(self):
        for params in ({}, {"client": "shelf"}, {"contract": 1}, {"client": "", "contract": 1},
                       {"client": "x" * 41, "contract": 1}, {"client": 7, "contract": 1},
                       {"client": "shelf", "contract": "1"}, {"client": "shelf", "contract": 1.0},
                       {"client": "shelf", "contract": True}, {"client": "shelf", "contract": 1, "extra": 0}):
            with self.subTest(params=params):
                self.assertEqual(self.refusal("service.hello", params)["code"], "invalid_params")
        for contract in (0, 2, -1, 10 ** 20):
            error = self.refusal("service.hello", {"client": "shelf", "contract": contract})
            self.assertEqual(error["code"], "unsupported_version")
            self.assertEqual(error["detail"], {"speaks": [1]})

    def test_the_profile_is_the_one_the_service_runs_as(self):
        self.assertEqual(self.result("service.hello", {"client": "app", "contract": 1})["profile"], "dev-a")


class Envelope(StoreCase):
    def refused(self, text: str, code: str, rid=None) -> dict:
        before = self.store.rev()
        response = self.send(text)
        self.assertFalse(response["ok"], text[:80])
        self.assertEqual(response["error"]["code"], code, text[:80])
        self.assertEqual(response["id"], rid)
        self.assertNotIn("rev", response)
        self.assertEqual(self.store.rev(), before)
        self.assertEqual(self.events, [])
        return response["error"]

    def test_text_that_is_not_one_json_object(self):
        for text in ("", " ", "not json", "{", '{"v":1', "[]", "3", "null", '"shelf.get"', "true",
                     '{"v":1,"method":"shelf.get"} {"v":1,"method":"shelf.get"}',
                     '{"v":1,"method":"shelf.get"}x', "{'v':1,'method':'shelf.get'}",
                     '{"v":1,"method":"shelf.get",}', "﻿{}", "\x00"):
            with self.subTest(text=text):
                self.refused(text, "invalid_params")

    def test_json_that_two_readers_could_read_differently(self):
        for text in ('{"v":1,"method":"shelf.get","method":"settings.get"}',
                     '{"v":1,"v":1,"method":"shelf.get"}',
                     '{"v":1,"method":"settings.set","params":{"changes":{},"changes":{"general":{"shelf_edge":"left"}}}}',
                     '{"v":1,"method":"shelf.get","params":{"a":NaN}}',
                     '{"v":1,"method":"shelf.get","params":{"a":Infinity}}',
                     '{"v":1,"method":"shelf.get","params":{"a":-Infinity}}',
                     '{"v":1,"method":"shelf.get","params":{"a":1e999}}',
                     '{"v":1,"method":"shelf.get","params":{"a":"\\ud83d"}}',
                     '{"v":1,"method":"shelf.get","id":"\\udc00"}'):
            with self.subTest(text=text):
                self.refused(text, "invalid_params")

    def test_nesting_too_deep_to_read_is_refused_and_the_service_goes_on(self):
        for opener, closer in (("[", "]"), ('{"a":', "}")):
            deep = '{"v":1,"method":"shelf.get","params":{"a":' + opener * 30000 + "1" + closer * 30000 + "}}"
            self.assertLess(len(deep), core.MAX_REQUEST_BYTES * 3)
            self.send(deep[:10])            # still answering
            response = self.send(deep)
            self.assertFalse(response["ok"])
            self.assertIn(response["error"]["code"], ("invalid_params", "too_large"))
        self.result("shelf.get")

    def test_the_size_of_a_request(self):
        def request(padding: int) -> str:
            return '{"v":1,"id":1,"method":"service.hello","params":{"client":"a","contract":1}}' + " " * padding

        exact = request(core.MAX_REQUEST_BYTES - len(request(0)))
        self.assertEqual(len(exact), core.MAX_REQUEST_BYTES)
        self.assertTrue(self.send(exact)["ok"])
        self.refused(exact + " ", "too_large")
        # Counted in bytes: these are under the limit in characters and over it in UTF-8.
        wide = '{"v":1,"method":"shelf.get","params":{"a":"' + "é" * 40000 + '"}}'
        self.assertLess(len(wide), core.MAX_REQUEST_BYTES)
        self.refused(wide, "too_large")
        self.refused("x" * 5_000_000, "too_large")

    def test_the_version(self):
        for text in ('{"method":"shelf.get"}', '{"v":2,"method":"shelf.get"}', '{"v":0,"method":"shelf.get"}',
                     '{"v":"1","method":"shelf.get"}', '{"v":1.0,"method":"shelf.get"}',
                     '{"v":true,"method":"shelf.get"}', '{"v":null,"method":"shelf.get"}',
                     '{"v":[1],"method":"shelf.get"}'):
            with self.subTest(text=text):
                error = self.refused(text, "unsupported_version")
                self.assertEqual(error["detail"], {"speaks": [1]})

    def test_the_method(self):
        for method in (None, 3, "", "shelf", "shelf.", ".get", "Shelf.get", "shelf.get.more", "shelf get",
                       "shelf.get\n", "shelf.get2", "shelf/get", "x" * 40 + "." + "y" * 40, ["shelf.get"]):
            with self.subTest(method=method):
                self.refused(json.dumps({"v": 1, "id": 5, "method": method}), "invalid_params", rid=5)
        self.refused('{"v":1,"id":5}', "invalid_params", rid=5)

    def test_a_method_the_service_does_not_have(self):
        vector = next(ex for ex in vectors("errors")["exchanges"]
                      if ex["response"]["error"]["code"] == "unknown_method")
        response = self.send(json.dumps(vector["request"]))
        self.assertEqual(response, vector["response"])
        # The two methods that wait for sources and model CLIs are refused the same way until they exist.
        for method in ("update.request", "models.check", "a" * 31 + "." + "b" * 32):
            error = self.refused(json.dumps({"v": 1, "id": "q", "method": method}), "unknown_method", rid="q")
            self.assertLessEqual(len(error["message"]), 300)

    def test_params_and_other_keys(self):
        for params in ("[]", "null", '"x"', "3", "true"):
            self.refused('{"v":1,"id":1,"method":"shelf.get","params":%s}' % params, "invalid_params", rid=1)
        for extra in ('"jsonrpc":"2.0"', '"token":"x"', '"V":1', '"Params":{}', '"":0'):
            self.refused('{"v":1,"id":1,"method":"shelf.get",%s}' % extra, "invalid_params", rid=1)
        self.assertTrue(self.send('{"v":1,"method":"shelf.get"}')["ok"])
        self.assertTrue(self.send('{"v":1,"id":null,"method":"shelf.get","params":{}}')["ok"])

    def test_the_id_comes_back_as_it_was_sent(self):
        for rid in (0, 1, -1, 2 ** 53, -(2 ** 53), "", "a", "x" * 64, "né 📉", None):
            with self.subTest(rid=rid):
                response = self.ask("shelf.get", rid=rid)
                self.assertTrue(response["ok"])
                self.assertIs(type(response["id"]), type(rid))

    def test_an_id_the_contract_does_not_allow_is_answered_with_none(self):
        for rid in ("x" * 65, 2 ** 53 + 1, -(2 ** 53) - 1, 10 ** 400, 1.5, 1.0, True, False, [], {}, [1], {"a": 1}):
            with self.subTest(rid=rid):
                self.refused(json.dumps({"v": 1, "id": rid, "method": "shelf.get"}), "invalid_params")
        # However large the id, the answer to a shelf call stays inside its bound.
        long_id = json.dumps({"v": 1, "id": "x" * 60000, "method": "shelf.get"})
        self.assertLess(len(self.service.call(long_id)[0]), 1000)

    def test_an_answer_over_its_size_is_refused_as_a_defect(self):
        self.addCleanup(setattr, core, "SMALL_RESPONSE_BYTES", core.SMALL_RESPONSE_BYTES)
        core.SMALL_RESPONSE_BYTES = 200
        log = io.StringIO()
        with contextlib.redirect_stderr(log):
            response = self.ask("shelf.get")
        self.assertEqual(response["error"]["code"], "too_large")
        self.assertIn("shelf.get", log.getvalue())
        # A method outside the shelf's bound is not held to it.
        self.assertTrue(self.ask("settings.get")["ok"])

    def test_every_answer_is_one_line_of_valid_json_inside_the_bound(self):
        for text in ('{"v":1,"id":1,"method":"shelf.get"}', '{"v":1,"id":1,"method":"settings.get"}',
                     "not json", '{"v":1,"id":"line\\nbreak","method":"shelf.get"}'):
            answer, _ = self.service.call(text)
            self.assertNotIn("\n", answer)
            self.assertLess(len(answer.encode()), core.SMALL_RESPONSE_BYTES)
            json.loads(answer)


class Defects(StoreCase):
    """A fault inside Sill is `internal`: nothing stored, nothing of the request or the fault shown."""

    SECRET = "s3cret-from-the-request"

    def test_a_handler_that_fails_stores_nothing_and_says_nothing(self):
        def broken(params):
            self.store.db.execute("update meta set value = 'changed' where key = 'created_at'")
            self.store.touch("settings")
            raise RuntimeError(f"failed while holding {params['note']} at /home/someone/private")

        self.service.methods["shelf.get"] = broken
        log = io.StringIO()
        with contextlib.redirect_stderr(log):
            error = self.refusal("shelf.get", {"note": self.SECRET})
        self.assertEqual(error, {"code": "internal", "message": "Sill could not answer."})
        created = self.store.db.execute("select value from meta where key = 'created_at'").fetchone()[0]
        self.assertEqual(created, NOW)
        self.assertIn("RuntimeError", log.getvalue())
        self.assertNotIn(self.SECRET, log.getvalue())
        self.assertNotIn("/home/someone", log.getvalue())
        # The service answers the next call.
        del self.service.methods["shelf.get"]
        self.service.methods["shelf.get"] = self.service.shelf_get
        self.result("shelf.get")

    def test_a_refusal_writes_no_log_line_and_repeats_nothing_it_was_sent(self):
        log = io.StringIO()
        with contextlib.redirect_stderr(log):
            answers = [self.service.call(text)[0] for text in (
                self.SECRET,
                json.dumps({"v": 1, "id": 1, "method": "settings.set", "params": {"changes": {
                    "general": {"shortcut": self.SECRET + " "}, self.SECRET: {}}}}),
                json.dumps({"v": 1, "id": 1, "method": "settings.set", "params": {self.SECRET: 1}}),
                json.dumps({"v": 1, "id": 1, "method": "shelf.get", self.SECRET: 1}),
                json.dumps({"v": 1, "id": 1, "method": "service.hello",
                            "params": {"client": self.SECRET * 3, "contract": 1}}),
            )]
        self.assertEqual(log.getvalue(), "")
        for answer in answers:
            self.assertNotIn(self.SECRET, answer)


class DevMethods(StoreCase):
    def test_a_service_not_started_for_development_has_no_dev_method(self):
        for method in ("dev.set_clock", "dev.put_article", "dev.put_selection", "dev.run_housekeeping"):
            error = self.refusal(method, {"now": None})
            self.assertEqual(error["code"], "unknown_method")
        self.assertFalse(any(name.startswith("dev.") for name in self.service.methods))


class DevClock(StoreCase):
    dev = True

    def test_the_clock_is_set_and_returned_to_the_real_one(self):
        self.assertEqual(self.result("dev.set_clock", {"now": "2031-03-04T23:30:00Z"}), {})
        self.assertEqual(self.clock.stamp(), "2031-03-04T23:30:00Z")
        self.assertEqual(self.result("shelf.get")["status"]["calls"]["day"], self.clock.local_day())
        self.assertEqual(self.result("dev.set_clock", {"now": None}), {})
        self.assertNotEqual(self.clock.stamp()[:4], "2031")
        self.assertEqual(self.store.rev(), 0)
        self.assertEqual(self.events, [])

    def test_what_it_refuses(self):
        for params in ({}, {"now": "tomorrow"}, {"now": 0}, {"now": "2031-03-04"}, {"now": "2031-13-40T00:00:00Z"},
                       {"now": "2031-03-04T23:30:00+01:00"}, {"now": None, "also": 1}, {"now": ["2031-03-04T23:30:00Z"]}):
            with self.subTest(params=params):
                self.assertEqual(self.refusal("dev.set_clock", params)["code"], "invalid_params")
        self.assertEqual(self.clock.stamp(), NOW)


if __name__ == "__main__":
    import unittest
    unittest.main()
