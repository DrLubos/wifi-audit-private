"""Sign-in (app/v2/auth.py, app/v2/routes): password hashes, tokens, the login
body, the same-origin check, and that no route forgets the session. Standard
library only."""

import glob
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.v2 import auth  # noqa: E402

ROUTES = os.path.join(os.path.dirname(__file__), "..", "app", "v2", "routes")


class Passwords(unittest.TestCase):
    def test_round_trip_and_salt(self):
        a, b = auth.hash_password("correct horse"), auth.hash_password("correct horse")
        self.assertNotEqual(a, b)
        self.assertNotIn("correct", a)
        self.assertTrue(auth.verify_password("correct horse", a))
        self.assertFalse(auth.verify_password("correct horsf", a))

    def test_unknown_user_and_broken_hash_are_never_right(self):
        self.assertFalse(auth.verify_password("x", None))
        self.assertFalse(auth.verify_password("", None))
        self.assertFalse(auth.verify_password("x", "x"))
        self.assertFalse(auth.verify_password("x", "scrypt$16384$8$1$00$"))

    def test_new_password(self):
        self.assertIsNone(auth.password_problem("0123456789"))
        for bad in (None, 5, "", "short", "x" * 201, "0123456789\0", "0123456789\ud800"):
            self.assertIsNotNone(auth.password_problem(bad), repr(bad))

    def test_default_user_of_the_schema(self):
        # TODO(lubos): goes with the default password
        path = os.path.join(os.path.dirname(__file__), "..", "..", "schema.sql")
        if not os.path.exists(path):              # the api image has only api/
            self.skipTest("schema.sql not here")
        with open(path, encoding="utf-8") as f:
            name, stored = re.search(r"SELECT 1, '(\w+)', '(scrypt\$[^']+)'", f.read()).groups()
        self.assertTrue(auth.verify_password(name, stored))


class Login(unittest.TestCase):
    def test_credentials(self):
        self.assertEqual(auth.credentials({"username": " lubos ", "password": " p "}), ("lubos", " p "))
        for bad in ({}, {"username": "x"}, {"username": "", "password": "p"}, {"username": "x", "password": ""},
                    {"username": 1, "password": "p"}, {"username": "x", "password": ["p"]},
                    {"username": "x" * 65, "password": "p"}, {"username": "x", "password": "p" * 201},
                    {"username": "x\0", "password": "p"}, {"username": "x", "password": "\udfff"}):
            self.assertIsNone(auth.credentials(bad), repr(bad))

    def test_tokens(self):
        t = auth.new_token()
        self.assertGreaterEqual(len(t), 43)
        self.assertNotEqual(t, auth.new_token())
        self.assertEqual(len(auth.token_hash(t)), 32)
        self.assertEqual(len(auth.token_hash("\udcff")), 32)       # a garbage cookie is only an unknown one

    def test_same_origin(self):
        host = "34-42-184-97.sslip.io"
        self.assertTrue(auth.same_origin("https://" + host, host))
        self.assertTrue(auth.same_origin("http://localhost:5173", "localhost:5173"))
        self.assertTrue(auth.same_origin(None, host))
        for other in ("https://1-2-3-4.sslip.io", "https://%s.evil.example" % host, "null", "http://[", "https://%s:8443" % host):
            self.assertFalse(auth.same_origin(other, host), other)
        self.assertFalse(auth.same_origin("https://" + host, None))


class Routes(unittest.TestCase):
    def test_every_route_needs_a_session_and_every_write_a_password(self):
        seen = 0
        for path in glob.glob(os.path.join(ROUTES, "*.py")):
            with open(path, encoding="utf-8") as f:
                src = f.read()
            for m in re.finditer(r"@router\.(get|post|put|patch|delete)\((.*?)\)\ndef (\w+)\((.*?)\):\n", src, re.S):
                method, deco, name, args = m.groups()
                seen += 1
                if (os.path.basename(path), name) in (("auth.py", "login"), ("auth.py", "logout")):
                    continue
                with self.subTest(route="%s.%s" % (os.path.basename(path), name)):
                    if method == "get":
                        self.assertRegex(deco + args, r"deps\.(get_account|get_session|require_write)")
                    else:
                        self.assertIn("deps.require_write", deco + args)
        self.assertGreater(seen, 35)


if __name__ == "__main__":
    unittest.main()
