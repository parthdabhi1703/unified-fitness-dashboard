"""Unit tests for Google OIDC authentication and allowlist authorization gate."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from components.auth import (
    evaluate_user_access,
    get_allowed_emails,
    is_auth_config_valid,
)

VALID_SECRETS = {
    "auth": {
        "redirect_uri": "http://localhost:8501/oauth2callback",
        "cookie_secret": "a" * 40,
        "client_id": "123456.apps.googleusercontent.com",
        "client_secret": "GOCSPX-real-test-secret-value",
        "server_metadata_url": "https://accounts.google.com/.well-known/openid-configuration",
    },
    "access": {
        "allowed_emails": ["Owner@Example.com", "  analyst@example.com  "],
    },
}


class FakeUser(SimpleNamespace):
    """Minimal stand-in for Streamlit's ``st.user`` proxy object."""

    def get(self, key, default=None):
        return getattr(self, key, default)


class TestAuthConfigValidation(unittest.TestCase):
    def test_valid_config_passes(self):
        valid, problems = is_auth_config_valid(VALID_SECRETS)
        self.assertTrue(valid)
        self.assertEqual(problems, [])

    def test_missing_secrets_fails_closed(self):
        valid, problems = is_auth_config_valid(None)
        self.assertFalse(valid)
        self.assertTrue(len(problems) > 0)

    def test_placeholder_values_rejected(self):
        bad = {
            "auth": {
                **VALID_SECRETS["auth"],
                "client_id": "YOUR_GOOGLE_CLIENT_ID",
                "cookie_secret": "GENERATE_A_LONG_RANDOM_SECRET",
            },
            "access": {"allowed_emails": ["your-email@gmail.com"]},
        }
        valid, problems = is_auth_config_valid(bad)
        self.assertFalse(valid)
        self.assertGreaterEqual(len(problems), 3)

    def test_invalid_redirect_uri_rejected(self):
        bad = {
            "auth": {
                **VALID_SECRETS["auth"],
                "redirect_uri": "http://localhost:8501/login",
            },
            "access": VALID_SECRETS["access"],
        }
        valid, problems = is_auth_config_valid(bad)
        self.assertFalse(valid)
        self.assertTrue(any("redirect_uri" in p for p in problems))

    def test_get_allowed_emails_normalizes_and_skips_placeholders(self):
        emails = get_allowed_emails({
            "access": {
                "allowed_emails": [
                    "  Admin@Example.com ",
                    "",
                    "your-email@gmail.com",
                    "not-an-email",
                ]
            }
        })
        self.assertEqual(emails, {"admin@example.com"})


class TestEvaluateUserAccess(unittest.TestCase):
    def setUp(self):
        self.allowlist = {"owner@example.com", "analyst@example.com"}

    def test_unauthenticated_user_denied(self):
        user = FakeUser(is_logged_in=False)
        ok, reason, email = evaluate_user_access(user, self.allowlist)
        self.assertFalse(ok)
        self.assertEqual(reason, "not_logged_in")
        self.assertEqual(email, "")

    def test_authorized_verified_user_allowed_case_insensitive(self):
        user = FakeUser(
            is_logged_in=True,
            email="  OWNER@Example.COM ",
            email_verified=True,
        )
        ok, reason, email = evaluate_user_access(user, self.allowlist)
        self.assertTrue(ok)
        self.assertEqual(reason, "authorized")
        self.assertEqual(email, "owner@example.com")

    def test_unauthorized_verified_user_denied(self):
        user = FakeUser(
            is_logged_in=True,
            email="stranger@example.com",
            email_verified=True,
        )
        ok, reason, email = evaluate_user_access(user, self.allowlist)
        self.assertFalse(ok)
        self.assertEqual(reason, "not_allowlisted")
        self.assertEqual(email, "stranger@example.com")

    def test_unverified_email_denied_strictly(self):
        for bad_verified in (False, None, "false", "true", 1, 0):
            user = FakeUser(
                is_logged_in=True,
                email="owner@example.com",
                email_verified=bad_verified,
            )
            ok, reason, _ = evaluate_user_access(user, self.allowlist)
            self.assertFalse(ok, f"Should deny email_verified={bad_verified!r}")
            self.assertEqual(reason, "email_not_verified")

    def test_missing_email_denied(self):
        user = FakeUser(is_logged_in=True, email="", email_verified=True)
        ok, reason, _ = evaluate_user_access(user, self.allowlist)
        self.assertFalse(ok)
        self.assertEqual(reason, "missing_email")

    def test_empty_allowlist_denied(self):
        user = FakeUser(
            is_logged_in=True,
            email="owner@example.com",
            email_verified=True,
        )
        ok, reason, _ = evaluate_user_access(user, set())
        self.assertFalse(ok)
        self.assertEqual(reason, "empty_allowlist")


class TestAppAuthGateUI(unittest.TestCase):
    def test_app_blocks_when_secrets_missing(self):
        with patch("components.auth._safe_load_secrets", return_value=(None, "Missing secrets")):
            at = AppTest.from_file("app.py", default_timeout=20)
            at.run()
            self.assertFalse(at.exception)
            self.assertTrue(any("Authentication is not configured" in e.value for e in at.error))
            self.assertEqual(len(at.radio), 0)

    def test_app_shows_login_screen_when_logged_out(self):
        logged_out = FakeUser(is_logged_in=False)
        with (
            patch("components.auth._safe_load_secrets", return_value=(VALID_SECRETS, None)),
            patch("components.auth.is_authlib_installed", return_value=True),
            patch("components.auth.st.user", logged_out),
        ):
            at = AppTest.from_file("app.py", default_timeout=20)
            at.run()
            self.assertFalse(at.exception)
            self.assertTrue(any(b.label == "Continue with Google" for b in at.button))
            self.assertEqual(len(at.radio), 0)

    def test_app_denies_unauthorized_user_with_signout(self):
        unauthorized = FakeUser(
            is_logged_in=True,
            email="intruder@example.com",
            email_verified=True,
        )
        with (
            patch("components.auth._safe_load_secrets", return_value=(VALID_SECRETS, None)),
            patch("components.auth.st.user", unauthorized),
        ):
            at = AppTest.from_file("app.py", default_timeout=20)
            at.run()
            self.assertFalse(at.exception)
            self.assertTrue(any("Access denied" in e.value for e in at.error))
            self.assertTrue(any(b.label == "Sign out" for b in at.button))
            self.assertEqual(len(at.radio), 0)

    def test_app_denies_unverified_email(self):
        unverified = FakeUser(
            is_logged_in=True,
            email="owner@example.com",
            email_verified=False,
        )
        with (
            patch("components.auth._safe_load_secrets", return_value=(VALID_SECRETS, None)),
            patch("components.auth.st.user", unverified),
        ):
            at = AppTest.from_file("app.py", default_timeout=20)
            at.run()
            self.assertFalse(at.exception)
            self.assertTrue(any("not verified" in e.value for e in at.error))
            self.assertEqual(len(at.radio), 0)

    def test_app_grants_authorized_user_all_pages_and_logout_button(self):
        authorized = FakeUser(
            is_logged_in=True,
            email="owner@example.com",
            email_verified=True,
        )
        with (
            patch("components.auth._safe_load_secrets", return_value=(VALID_SECRETS, None)),
            patch("components.auth.st.user", authorized),
        ):
            for nav in [
                "Overview",
                "Website Analytics",
                "Instagram Analytics",
                "SEO Audit",
                "Brand Comparison",
                "Reports",
            ]:
                at = AppTest.from_file("app.py", default_timeout=20)
                at.run()
                at.radio[0].set_value(nav).run()
                self.assertFalse(at.exception, f"Exception on {nav}: {at.exception}")
                self.assertTrue(any(b.label == "Logout" for b in at.sidebar.button))
                self.assertTrue(
                    any("owner@example.com" in s.value for s in at.sidebar.success)
                )


if __name__ == "__main__":
    unittest.main()
