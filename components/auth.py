# components/auth.py
"""Google OpenID Connect authentication and email allowlist authorization gate.

Uses Streamlit's native ``st.login()``, ``st.user``, and ``st.logout()`` APIs
backed by ``.streamlit/secrets.toml`` (or the deployment secrets manager).

Security model (fail-closed):
1. Missing/incomplete/placeholder auth configuration blocks access and calls ``st.stop()``.
2. Unauthenticated visitors see a login screen and cannot access DB, crawl, or report data.
3. Authenticated Google users must have ``email_verified is True`` AND their normalized
   email must exist in ``st.secrets["access"]["allowed_emails"]``.
4. Secrets (``client_secret``, ``cookie_secret``) are never logged or rendered.
"""

from __future__ import annotations

import importlib.util
import logging
from collections.abc import Mapping
from typing import Any

import streamlit as st

logger = logging.getLogger(__name__)

REQUIRED_AUTH_KEYS = (
    "redirect_uri",
    "cookie_secret",
    "client_id",
    "client_secret",
    "server_metadata_url",
)

PLACEHOLDER_MARKERS = (
    "YOUR_GOOGLE_CLIENT_ID",
    "YOUR_GOOGLE_CLIENT_SECRET",
    "GENERATE_A_LONG_RANDOM_SECRET",
    "YOUR-DEPLOYED-DOMAIN",
    "your-email@gmail.com",
    "replace-with",
)


def _is_placeholder(value: str) -> bool:
    lowered = value.strip().lower()
    return any(marker.lower() in lowered for marker in PLACEHOLDER_MARKERS)


def is_authlib_installed() -> bool:
    """Return True if ``authlib`` (required by Streamlit OIDC auth) is installed."""
    return importlib.util.find_spec("authlib") is not None


def _safe_load_secrets() -> tuple[Mapping[str, Any] | None, str | None]:
    """Read ``st.secrets`` safely without exposing tracebacks or secret values."""
    try:
        # Force materialization of secrets so missing secrets.toml is caught cleanly.
        _ = list(st.secrets.keys())
        return st.secrets, None
    except Exception as error:
        logger.warning("Streamlit secrets unavailable for authentication: %s", type(error).__name__)
        return None, (
            "No `.streamlit/secrets.toml` file (or deployment secrets) was found."
        )


def get_allowed_emails(secrets: Mapping[str, Any]) -> set[str]:
    """Extract normalized lowercase emails from ``secrets['access']['allowed_emails']``."""
    access_section = secrets.get("access") if isinstance(secrets, Mapping) else None
    if not isinstance(access_section, Mapping):
        return set()

    raw_emails = access_section.get("allowed_emails")
    if not isinstance(raw_emails, (list, tuple, set)):
        return set()

    allowed: set[str] = set()
    for entry in raw_emails:
        if not isinstance(entry, str):
            continue
        cleaned = entry.strip().lower()
        if cleaned and "@" in cleaned and not _is_placeholder(cleaned):
            allowed.add(cleaned)
    return allowed


def is_auth_config_valid(secrets: Mapping[str, Any] | None) -> tuple[bool, list[str]]:
    """Validate required OIDC ``[auth]`` settings and ``[access].allowed_emails``."""
    if not secrets or not isinstance(secrets, Mapping):
        return False, ["Missing `.streamlit/secrets.toml` configuration."]

    problems: list[str] = []

    auth_section = secrets.get("auth")
    if not isinstance(auth_section, Mapping):
        problems.append("Missing `[auth]` section.")
    else:
        for key in REQUIRED_AUTH_KEYS:
            raw_val = auth_section.get(key)
            val = raw_val.strip() if isinstance(raw_val, str) else ""
            if not val:
                problems.append(f"Missing `[auth].{key}`.")
            elif _is_placeholder(val):
                problems.append(f"`[auth].{key}` still contains a placeholder value.")

        redirect_uri = str(auth_section.get("redirect_uri", "")).strip()
        if redirect_uri and not _is_placeholder(redirect_uri):
            valid_scheme = redirect_uri.startswith(("http://", "https://"))
            if not valid_scheme or not redirect_uri.endswith("/oauth2callback"):
                problems.append(
                    "`[auth].redirect_uri` must use http(s):// and end with `/oauth2callback`."
                )

    allowed_emails = get_allowed_emails(secrets)
    if not allowed_emails:
        problems.append(
            "Missing or empty `[access].allowed_emails` list (no real approved email addresses found)."
        )

    return len(problems) == 0, problems


def evaluate_user_access(
    user_info: Any,
    allowed_emails: set[str],
) -> tuple[bool, str, str]:
    """Evaluate whether a Streamlit user object is authenticated and authorized.

    Returns:
        ``(is_authorized, reason_code, normalized_email)``
    """
    is_logged_in = bool(getattr(user_info, "is_logged_in", False))
    if not is_logged_in and isinstance(user_info, Mapping):
        is_logged_in = bool(user_info.get("is_logged_in", False))

    if not is_logged_in:
        return False, "not_logged_in", ""

    raw_email = None
    email_verified = None
    if hasattr(user_info, "get"):
        raw_email = user_info.get("email")
        email_verified = user_info.get("email_verified")

    email = str(raw_email).strip().lower() if isinstance(raw_email, str) else ""
    if not email:
        return False, "missing_email", ""

    # Strict boolean check prevents truthy non-bool strings (e.g. "false") from passing.
    if email_verified is not True:
        return False, "email_not_verified", email

    normalized_allowlist = {e.strip().lower() for e in allowed_emails if e.strip()}
    if not normalized_allowlist:
        return False, "empty_allowlist", email

    if email not in normalized_allowlist:
        return False, "not_allowlisted", email

    return True, "authorized", email


def _handle_logout() -> None:
    """Clear sensitive cached session data and terminate Streamlit OIDC session."""
    for key in ("crawl_results",):
        st.session_state.pop(key, None)
    st.logout()


def _render_centered_notice(
    title: str,
    subtitle: str,
    body_fn: Any,
) -> None:
    """Render a clean, centered dark-theme card for auth screens."""
    _, center, _ = st.columns([1, 2, 1])
    with center:
        st.markdown("")
        st.markdown(f"# {title}")
        st.subheader(subtitle)
        st.divider()
        body_fn()


def require_authentication(app_name: str) -> str:
    """Protect the entire Streamlit app behind Google OAuth + email allowlist.

    Calls ``st.stop()`` for unconfigured, unauthenticated, unverified, or
    unauthorized sessions. Returns the verified, authorized email address on success.
    """
    secrets, load_error = _safe_load_secrets()
    config_valid, problems = is_auth_config_valid(secrets)

    if not config_valid:
        def _render_setup() -> None:
            st.error("Authentication is not configured. Access is locked by default (fail-closed).")
            if load_error:
                st.info(load_error)
            for problem in problems:
                st.markdown(f"- {problem}")
            st.markdown(
                "Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml`, "
                "add your Google OAuth credentials and approved email addresses, and restart Streamlit. "
                "See `docs/AUTHENTICATION.md` for full setup instructions."
            )

        _render_centered_notice(f"🔐 {app_name}", "Authentication Setup Required", _render_setup)
        st.stop()

    allowed_emails = get_allowed_emails(secrets)  # type: ignore[arg-type]

    is_logged_in = bool(getattr(st.user, "is_logged_in", False))
    if not is_logged_in:
        def _render_login() -> None:
            st.info(
                "This analytics dashboard is private. "
                "Please sign in with an authorized Google account to continue."
            )
            if not is_authlib_installed():
                st.warning(
                    "Missing dependency `authlib`. Install it with:\n\n"
                    "`pip install \"streamlit[auth]\"`"
                )
            else:
                st.button(
                    "Continue with Google",
                    on_click=st.login,
                    type="primary",
                    use_container_width=True,
                )
            st.caption("Only verified, explicitly approved email addresses are granted access.")

        _render_centered_notice(f"🔐 {app_name}", "Private Analytics Dashboard", _render_login)
        st.stop()

    authorized, reason, user_email = evaluate_user_access(st.user, allowed_emails)

    if not authorized:
        logger.warning(
            "Dashboard access denied | reason=%s | email=%s",
            reason,
            user_email or "unknown",
        )

        def _render_denied() -> None:
            if reason == "email_not_verified":
                st.error(
                    "Access denied: your Google account email address is not verified."
                )
            elif reason == "missing_email":
                st.error(
                    "Access denied: no email address was provided by the identity provider."
                )
            else:
                st.error(
                    "Access denied. Your account is not authorized to view this dashboard."
                )
            if user_email:
                st.caption(f"Signed in as: `{user_email}`")
            st.button(
                "Sign out",
                on_click=_handle_logout,
                use_container_width=True,
            )

        _render_centered_notice(f"⛔ {app_name}", "Access Denied", _render_denied)
        st.stop()

    return user_email


def render_sidebar_auth_controls(user_email: str) -> None:
    """Display the authenticated user badge and logout control in the sidebar."""
    st.sidebar.success(f"Logged in:\n{user_email}")
    st.sidebar.button(
        "Logout",
        on_click=_handle_logout,
        use_container_width=True,
    )
    st.sidebar.divider()
