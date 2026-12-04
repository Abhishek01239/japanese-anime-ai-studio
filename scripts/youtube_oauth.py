"""Create a YouTube OAuth sign-in link and exchange the returned code.

Usage:
  YOUTUBE_CLIENT_ID=... python scripts/youtube_oauth.py --print-url
  YOUTUBE_CLIENT_ID=... YOUTUBE_CLIENT_SECRET=... \
    python scripts/youtube_oauth.py --exchange-code CODE

Sign in with the Google account that owns the YouTube channel. Store the
resulting refresh token as the GitHub Secret YOUTUBE_REFRESH_TOKEN (or store
client_id/client_secret/refresh_token together as YOUTUBE_TOKEN_JSON).
Never paste tokens into chat.
"""
from __future__ import annotations

import argparse
import os
import urllib.parse

import requests

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/youtube.upload"
DEFAULT_REDIRECT = "http://localhost:8765/oauth2callback"


def build_auth_url(client_id: str, redirect_uri: str = DEFAULT_REDIRECT) -> str:
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
    }
    return AUTH_URL + "?" + urllib.parse.urlencode(params)


def exchange_code(client_id: str, client_secret: str, code: str,
                  redirect_uri: str = DEFAULT_REDIRECT) -> dict:
    r = requests.post(TOKEN_URL, data={
        "client_id": client_id,
        "client_secret": client_secret,
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri,
    }, timeout=30)
    r.raise_for_status()
    return r.json()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--print-url", action="store_true")
    parser.add_argument("--exchange-code", default="")
    parser.add_argument("--redirect-uri", default=DEFAULT_REDIRECT)
    args = parser.parse_args()
    client_id = os.environ.get("YOUTUBE_CLIENT_ID", "")
    if not client_id:
        raise SystemExit("Set YOUTUBE_CLIENT_ID first (GitHub Secret or local env).")
    if args.print_url:
        print(build_auth_url(client_id, args.redirect_uri))
        return 0
    if args.exchange_code:
        client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "")
        if not client_secret:
            raise SystemExit("Set YOUTUBE_CLIENT_SECRET first (GitHub Secret or local env).")
        data = exchange_code(client_id, client_secret, args.exchange_code, args.redirect_uri)
        refresh = data.get("refresh_token")
        if not refresh:
            raise SystemExit("Google did not return a refresh token; re-run with prompt=consent sign-in.")
        print("Set GitHub Secret YOUTUBE_REFRESH_TOKEN to:")
        print(refresh)
        return 0
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
