"""LinkedIn OpenID Connect (OIDC) client helpers using Python requests."""

from urllib.parse import urlencode

from django.conf import settings
import requests

LINKEDIN_AUTH_URL = "https://www.linkedin.com/oauth/v2/authorization"
LINKEDIN_TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
LINKEDIN_USERINFO_URL = "https://api.linkedin.com/v2/userinfo"
LINKEDIN_OIDC_SCOPES = "openid profile email"
REQUEST_TIMEOUT_SECONDS = 10


class LinkedInOAuthError(Exception):
    """Raised when LinkedIn OAuth or UserInfo retrieval fails safely."""


def is_linkedin_configured():
    """Return True when both LINKEDIN_CLIENT_ID and LINKEDIN_CLIENT_SECRET are set."""
    return bool(
        (getattr(settings, "LINKEDIN_CLIENT_ID", "") or "").strip()
        and (getattr(settings, "LINKEDIN_CLIENT_SECRET", "") or "").strip()
    )


def get_linkedin_redirect_uri(request, fallback_url):
    """Return configured LINKEDIN_REDIRECT_URI or build an absolute callback URI."""
    configured = (getattr(settings, "LINKEDIN_REDIRECT_URI", "") or "").strip()
    if configured:
        return configured
    return request.build_absolute_uri(fallback_url)


def build_linkedin_authorization_url(redirect_uri, state):
    """Build LinkedIn OIDC 3-legged authorization URL."""
    params = {
        "response_type": "code",
        "client_id": settings.LINKEDIN_CLIENT_ID,
        "redirect_uri": redirect_uri,
        "state": state,
        "scope": LINKEDIN_OIDC_SCOPES,
    }
    return f"{LINKEDIN_AUTH_URL}?{urlencode(params)}"


def exchange_code_for_token(code, redirect_uri):
    """Exchange OAuth authorization code for a LinkedIn access token."""
    try:
        response = requests.post(
            LINKEDIN_TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
                "client_id": settings.LINKEDIN_CLIENT_ID,
                "client_secret": settings.LINKEDIN_CLIENT_SECRET,
            },
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
    except requests.RequestException as exc:
        raise LinkedInOAuthError("Could not reach LinkedIn token endpoint.") from exc

    if response.status_code != 200:
        raise LinkedInOAuthError("LinkedIn rejected the authorization code exchange.")

    try:
        payload = response.json()
    except ValueError as exc:
        raise LinkedInOAuthError("Invalid JSON response from LinkedIn token endpoint.") from exc

    access_token = (payload.get("access_token") or "").strip()
    if not access_token:
        raise LinkedInOAuthError("LinkedIn token response did not include an access token.")
    return access_token


def fetch_linkedin_userinfo(access_token):
    """Fetch LinkedIn OIDC member identity claims from /v2/userinfo."""
    try:
        response = requests.get(
            LINKEDIN_USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
    except requests.RequestException as exc:
        raise LinkedInOAuthError("Could not reach LinkedIn UserInfo endpoint.") from exc

    if response.status_code != 200:
        raise LinkedInOAuthError("LinkedIn UserInfo request failed.")

    try:
        payload = response.json()
    except ValueError as exc:
        raise LinkedInOAuthError("Invalid JSON response from LinkedIn UserInfo endpoint.") from exc

    member_id = (payload.get("sub") or "").strip()
    if not member_id:
        raise LinkedInOAuthError("LinkedIn profile did not include a member identifier.")

    return {
        "sub": member_id,
        "name": (payload.get("name") or "").strip(),
        "email": (payload.get("email") or "").strip().lower(),
        "email_verified": bool(payload.get("email_verified")),
    }
