# Authentication & Authorization Guide

**Unified Fitness Dashboard** protects all analytics, crawl history, SEO audit results, database statistics, and exports behind **Google OpenID Connect (OIDC)** authentication with an explicit **email allowlist**.

## Architecture

```mermaid
flowchart TD
    Visitor["Visitor opens app URL"] --> Gate["components/auth.py<br/>require_authentication()"]
    Gate --> ConfigCheck{"Valid secrets.toml<br/>& allowlist?"}
    ConfigCheck -- No --> Setup["Setup Required Screen<br/>st.stop() (fail-closed)"]
    ConfigCheck -- Yes --> LoggedIn{"st.user.is_logged_in?"}
    LoggedIn -- No --> Login["Login Screen<br/>Continue with Google"]
    LoggedIn -- Yes --> Verify{"email_verified is True<br/>AND email in allowlist?"}
    Verify -- No --> Denied["Access Denied Screen<br/>Sign out + st.stop()"]
    Verify -- Yes --> App["Dashboard Renders<br/>+ Sidebar Logout"]
```

## Security Guarantees
- **Fail-closed by default**: Missing `.streamlit/secrets.toml`, placeholder values, or an empty allowlist block all access before SQLite, crawling, or session state loads.
- **Strict verification**: Requires both `email_verified is True` (strict boolean) and case-insensitive membership in `[access].allowed_emails`.
- **No hardcoded credentials**: Secrets live exclusively in `.streamlit/secrets.toml` (git-ignored) or your host's secrets manager.
- **Clean logout**: Clicking **Logout** clears cached `crawl_results` from `st.session_state` before invoking `st.logout()`.
- **No secret logging**: Only denial reason and email are logged; `client_secret` and `cookie_secret` are never logged or rendered.

## 1. Install Authentication Dependencies
Streamlit `1.59.2` already includes `st.login()`, `st.user`, and `st.logout()`. OIDC support requires `Authlib`:

```bash
pip install "streamlit[auth]>=1.42"
```
*(Or simply `pip install -r requirements.txt`.)*

> **Version note:** Streamlit's native `st.login()` / `st.user` / `st.logout()` APIs work on Streamlit `1.42+` (verified in this project against `1.59.2`) once `Authlib` is installed.

## 2. Configure Google Cloud OAuth 2.0
1. Open the [Google Cloud Console](https://console.cloud.google.com/).
2. Create or select a Google Cloud project.
3. Open **Google Auth Platform** (or **APIs & Services → OAuth consent screen**) and configure your app name, support email, and audience (use *Testing* with explicit test users, or *External* as needed).
4. Create an **OAuth Client ID** of type **Web application**.
5. Add **Authorized redirect URIs**:
   - **Local development:** `http://localhost:8501/oauth2callback`
   - **Production deployment:** `https://YOUR-DEPLOYED-DOMAIN/oauth2callback`
6. Copy the generated **Client ID** and **Client Secret**.

Official reference: [Streamlit Google Authentication Tutorial](https://docs.streamlit.io/develop/tutorials/authentication/google).

## 3. Configure Secrets

### Local Development
Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and fill in your real values:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

```toml
[auth]
redirect_uri = "http://localhost:8501/oauth2callback"
cookie_secret = "PASTE_GENERATED_RANDOM_SECRET"
client_id = "YOUR_REAL_CLIENT_ID.apps.googleusercontent.com"
client_secret = "YOUR_REAL_CLIENT_SECRET"
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"

[access]
allowed_emails = [
    "parth@example.com",
]
```

> **Never commit `.streamlit/secrets.toml`.** It is already ignored in `.gitignore`.

### Production Deployment (Separate Redirect URI)
Configure secrets in your hosting platform's Secrets Manager using your **production** URL:
- **Streamlit Community Cloud:** App Settings → Secrets → paste TOML with `redirect_uri = "https://<your-app>.streamlit.app/oauth2callback"`.
- **Render / VPS:** Mount or inject `.streamlit/secrets.toml` with `redirect_uri = "https://<your-domain>/oauth2callback"` over HTTPS.

## 4. Verification Status (Important)
| Check | Status | Notes |
| --- | --- | --- |
| Auth gate logic & fail-closed config validation | **Unit-tested** | Verified in `tests/test_auth.py` (missing secrets, placeholders, bad redirect URI, empty allowlist). |
| Login screen, Access Denied screen, unverified email, Logout sidebar | **Unit-tested** | Verified via Streamlit `AppTest` with mocked `st.user`. |
| All 6 dashboard pages for authorized user | **Unit-tested** | Verified with zero exceptions. |
| **Live Google OAuth callback (local)** | **Pending user credentials** | Requires installing `Authlib` and adding real Google Cloud Client ID/Secret in `.streamlit/secrets.toml`. |
| **Live Google OAuth callback (deployed)** | **Pending deployment** | Must be verified after deploying with the production `/oauth2callback` URI registered in Google Cloud. |

## 5. Troubleshooting
- **`Missing dependency authlib`**: Run `pip install "streamlit[auth]"`.
- **`redirect_uri_mismatch` from Google**: Ensure the exact URI (scheme, host, port, `/oauth2callback`) in `.streamlit/secrets.toml` matches Google Cloud Console.
- **`Access denied` even after signing in**: Verify the email address is in `[access].allowed_emails` (case-insensitive) and that Google reports `email_verified = true`.
- **Session not persisting on deploy**: Confirm `cookie_secret` is constant across restarts and HTTPS is enabled for production redirect URIs.
