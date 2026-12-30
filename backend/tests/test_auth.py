import unittest
from unittest.mock import patch

try:
    import mongomock
except ImportError:  # only the sign-in tests need it
    mongomock = None

from app import auth


@unittest.skipUnless(mongomock, "mongomock is not installed")
class AuthTests(unittest.TestCase):
    def setUp(self):
        database = mongomock.MongoClient().db
        for item in (patch.object(auth, "_db", lambda: database),
                     patch.object(auth.settings, "admin_username", "admin"),
                     patch.object(auth.settings, "admin_password", "test-password")):
            item.start()
            self.addCleanup(item.stop)
        self.db = database

    def test_admin_is_created_and_nothing_readable_is_stored(self):
        result = auth.login("Admin", "test-password")
        self.assertEqual(result["user"]["role"], "admin")
        self.assertNotIn("test-password", str(list(self.db.users.find())))
        self.assertNotIn(result["token"], str(list(self.db.sessions.find())))
        self.assertEqual(auth.user_for_token(result["token"])["username"], "admin")
        auth.logout(result["token"])
        self.assertIsNone(auth.user_for_token(result["token"]))

    def test_wrong_passwords_are_recorded_and_then_locked(self):
        for _ in range(auth.MAX_FAILURES):
            with self.assertRaises(auth.AuthError):
                auth.login("admin", "nope", "1.2.3.4")
        with self.assertRaises(auth.AuthError) as raised:
            auth.login("admin", "test-password")
        self.assertEqual(raised.exception.status, 429)
        self.assertEqual(sum(not r["success"] for r in auth.login_history()), auth.MAX_FAILURES + 1)

    def test_disabling_a_user_signs_them_out(self):
        auth.login("admin", "test-password")
        auth.add_user("ravi", "long-enough", "user")
        token = auth.login("ravi", "long-enough")["token"]
        auth.update_user("admin", "ravi", active=False)
        self.assertIsNone(auth.user_for_token(token))
        with self.assertRaises(auth.AuthError):
            auth.login("ravi", "long-enough")

    def test_admin_cannot_lock_themselves_out(self):
        auth.login("admin", "test-password")
        with self.assertRaises(auth.AuthError):
            auth.update_user("admin", "admin", role="user")
        with self.assertRaises(auth.AuthError):
            auth.add_user("x2y", "short", "user")

    def test_no_password_in_settings_means_no_account(self):
        with patch.object(auth.settings, "admin_password", ""):
            with self.assertRaises(auth.AuthError) as raised:
                auth.login("admin", "anything")
        self.assertEqual(raised.exception.status, 503)


if __name__ == "__main__":
    unittest.main()
