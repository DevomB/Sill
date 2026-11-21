"""The schemas and the running service give one verdict on a request.

`contract/schema/envelope.json` and `contract/schema/methods.json` say what a request may be;
the service decides what it reads. Here each of many requests, well formed and not, is put to
both, and the two must agree: a request the schema refuses and the service reads is a hole in
the service, and a request the schema allows and the service refuses is a hole in the schema or
in `contract/check.py`, which the Rust client's tests rely on.

Evidence for acceptance row A24.
"""
from __future__ import annotations

import json
import unittest

import harness as h

check = h.check

VALUES = [
    None, True, False, 0, 1, -1, 3, 8, 100, 101, 1.0, 1.5, 2**53, 2**53 + 1,
    "", " ", "a", "x" * 40, "x" * 41, "x" * 64, "x" * 65, "x" * 100, "x" * 101, "x" * 200, "x" * 201,
    "a\nb", "a\u0000b", "a b", "a b", "é", "é", "kept", "all", "more", "less", "topic", "subject",
    "source", "difficulty", "too_basic", "too_advanced", "learning", "everything",
    "a_qa000001", "s_qa000001", "f_0123456789abcdef", "a_", "a_QA0001", "A_qa000001", "abcd_qa000001",
    "a_qa00", "a_" + "0" * 40, "a_" + "0" * 41, [], {}, ["a"], {"a": 1},
    "\U0001f600" * 40, "\U0001f600" * 41, "\U0001f600" * 200, "\U0001f600" * 201,
]

# Where the service may refuse what the schema allows, because the answer depends on what the
# service holds or on the file system and no schema can say it.
STATE = {
    ("library.list", "cursor"): "only a cursor the service gave is read",
    ("settings.set", "changes"): "the settings schema, not the params schema, says what a change may be",
    ("data.export", "directory"): "the directory has to exist, take a file and lie outside Sill's data",
    ("data.reset", "directory"): "as for data.export, and it goes with everything only",
    ("data.reset", "confirm"): "confirm repeats the scope",
    ("data.reset", "scope"): "confirm repeats the scope",
}


class Params(h.Case):
    def base(self) -> dict:
        """A well-formed call of each method. None changes a held article, so the store stays as filled."""
        export = self.world.scratch.path / "exports"
        export.mkdir(exist_ok=True)
        return {
            "service.hello": {"client": "qa", "contract": 1},
            "shelf.get": {},
            "shelf.commit": {"selection_id": "s_qa000009", "asked": True},
            "shelf.mark_seen": {"selection_id": "s_qa000009"},
            "shelf.different": {},
            "selection.get": {"id": "s_qa000001"},
            "article.get": {"id": "a_qa000001"},
            "article.set": {"id": "a_qa000009", "kept": True, "hidden": False},
            "article.reading": {"id": "a_qa000009", "opened": True, "reached_end": True},
            "feedback.add": {"article_id": "a_qa000009", "direction": "less", "scope": "difficulty", "detail": "too_basic"},
            "feedback.undo": {"feedback_id": "f_00000000000000aa"},
            "library.list": {"view": "all", "query": "body", "limit": 10, "cursor": None},
            "settings.get": {},
            "settings.set": {"changes": {}},
            "data.clear": {},
            "data.export": {"directory": str(export)},
            "data.reset": {"scope": "learning", "confirm": "learning"},
        }

    def fill(self) -> None:
        documents = [h.article(n) for n in range(1, 6)]
        self.put(*documents)
        self.show("s_qa000001", documents[:3], committed_at=h.NOW)
        self.show("s_qa000002", documents[3:], place="pending")

    def verdicts(self, method: str, params, differences: list, key: str | None = None) -> None:
        allowed = check.errors(params, check.PARAMS_SCHEMA[method]) == []
        answer = self.raw.ask(method, params)
        code = None if answer["ok"] else answer["error"]["code"]
        said = json.dumps(params, ensure_ascii=True)[:160]
        if code == "internal":
            differences.append(f"{method} {said}: the service answers internal")
        elif allowed and code == "invalid_params" and (method, key) not in STATE:
            differences.append(f"{method} {said}: the schema allows it, the service refuses it "
                               f"({answer['error']['message']})")
        elif not allowed and code != "invalid_params":
            differences.append(f"{method} {said}: the schema refuses it, the service reads it ({code or 'ok'})")

    def test_every_method_gives_the_schemas_verdict_on_its_params(self):
        self.fill()
        base = self.base()
        self.assertEqual(set(check.PARAMS_SCHEMA) - set(base), set(), "methods this check has no call for")
        differences: list[str] = []
        cases = 0
        for method in check.PARAMS_SCHEMA:
            params = base[method]
            self.assertEqual(check.errors(params, check.PARAMS_SCHEMA[method]), [], method)
            trials = [(None, params), (None, dict(params, x=1))]
            for key in params:
                trials.append((key, {name: value for name, value in params.items() if name != key}))
                trials += [(key, dict(params, **{key: value})) for value in VALUES]
            for key in check.PARAMS_SCHEMA[method].get("properties", {}):
                if key not in params:
                    trials += [(key, dict(params, **{key: value})) for value in VALUES]
            for key, trial in trials:
                self.verdicts(method, trial, differences, key)
            cases += len(trials)
        for direction in ("more", "less", "More", ""):
            for scope in ("topic", "subject", "source", "difficulty", "x"):
                for detail in ("absent", None, "too_basic", "too_advanced", "x"):
                    params = {"article_id": "a_qa000009", "direction": direction, "scope": scope}
                    if detail != "absent":
                        params["detail"] = detail
                    self.verdicts("feedback.add", params, differences)
                    cases += 1
        self.assertGreater(cases, 1000)
        self.assertEqual(differences, [], f"{len(differences)} of {cases} requests")

    def test_the_envelope_gives_the_schemas_verdict(self):
        """Every key of a request, with values of each JSON type, read by the schema and by the service."""
        good = {"v": 1, "id": 7, "method": "shelf.get", "params": {}}
        values = {
            "v": [1, 1.0, True, "1", 2, 0, -1, None, [1], {}],
            "id": [None, 0, 1, -1, 2**53, -(2**53), 2**53 + 1, -(2**53) - 1, 1.0, 1.5, True, False, "", "a",
                   "x" * 64, "x" * 65, "\U0001f600" * 64, "\U0001f600" * 65, [], {}, [1], {"a": 1}],
            "method": ["shelf.get", "Shelf.Get", "shelf", "shelf.get.more", "shelf.Get", ".get", "shelf.", "shelf get",
                       "shelf.get\n", "shelf.ge1", "", "a.b", "a" * 31 + "." + "b" * 32, "a" * 32 + "." + "b" * 32,
                       "a" * 40 + "." + "b" * 30, None, 1, True, [], {}],
            "params": [{}, [], None, "x", 1, True, 1.5],
        }
        trials = [dict(good, **{key: value}) for key in good for value in values[key]]
        trials += [{name: value for name, value in good.items() if name != key} for key in good]
        trials += [dict(good, extra=1), dict(good, event="changed"), dict(good, ok=True), dict(good, rev=1), {}]
        differences = []
        for request in trials:
            allowed = check.errors(request, {"$ref": "envelope.json#/$defs/request"}) == []
            text = json.dumps(request, ensure_ascii=False)
            answer = json.loads(self.raw.text(text))
            self.assertEqual(check.errors(answer, {"$ref": "envelope.json#/$defs/response"}), [], text[:120])
            code = None if answer["ok"] else answer["error"]["code"]
            refused = code in ("invalid_params", "unsupported_version")
            if code == "internal":
                differences.append(f"{text[:120]}: the service answers internal")
            elif allowed and refused:
                differences.append(f"{text[:120]}: the schema allows it, the service refuses it ({code})")
            elif not allowed and not refused:
                differences.append(f"{text[:120]}: the schema refuses it, the service reads it ({code or 'ok'})")
            if not refused and "id" in request:
                self.assertEqual(answer["id"], request["id"], text[:120])
                self.assertIs(type(answer["id"]), type(request["id"]), text[:120])
        self.assertEqual(differences, [], f"{len(differences)} of {len(trials)} requests")

    def test_a_refused_request_changes_nothing_and_is_not_announced(self):
        self.fill()
        mark = len(self.raw.hear())
        before = (self.raw.rev(), self.raw.result("shelf.get"), self.raw.result("settings.get"),
                  self.raw.result("library.list", {"view": "all", "limit": 50}))
        refused = [
            ("article.set", {"id": "a_qa000001", "kept": True, "hidden": "yes"}),
            ("article.set", {"id": "a_qa000001", "kept": True, "extra": 1}),
            ("article.reading", {"id": "a_qa000001", "opened": True, "reached_end": False}),
            ("feedback.add", {"article_id": "a_qa000001", "direction": "more", "scope": "topic", "detail": "too_basic"}),
            ("shelf.commit", {"selection_id": "s_qa000002", "asked": "yes"}),
            ("shelf.mark_seen", {"selection_id": "s_qa000001", "extra": True}),
            ("settings.set", {"changes": {"updates": {"articles": 5, "interval_hours": 5}}}),
            ("settings.set", {"changes": {"updates": {"articles": 5}, "nothing": {}}}),
            ("data.reset", {"scope": "learning", "confirm": "everything"}),
            ("data.reset", {"scope": "everything", "confirm": "everything"}),
            ("data.reset", {"scope": "learning", "confirm": "learning", "directory": "/"}),
            ("data.clear", {"all": True}),
        ]
        for method, params in refused:
            with self.subTest(method=method, params=params):
                self.assertEqual(self.raw.error(method, params)["code"], "invalid_params")
        after = (self.raw.rev(), self.raw.result("shelf.get"), self.raw.result("settings.get"),
                 self.raw.result("library.list", {"view": "all", "limit": 50}))
        self.assertEqual(after, before)
        self.assertEqual(self.raw.heard_since(mark), [])


if __name__ == "__main__":
    unittest.main()
