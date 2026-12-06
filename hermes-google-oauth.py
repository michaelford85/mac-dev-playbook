#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["google-auth-oauthlib>=1.2.2"]
# ///
"""Produce one Google credential file for Lucius's read-only mail and calendar.

Run this on a machine with a browser, once per account. The `lucius` account on
the Mac mini has no GUI session, so the consent cannot happen there, and the
Google Workspace MCP server's own `start_google_auth` tool is disabled for that
reason. This script does the consent instead and writes exactly the file that
server's credential store expects, so nothing about the OAuth dance has to
happen inside the agent's account.

    uv run hermes-google-oauth.py

It asks for the client id and secret on the terminal rather than taking them as
arguments, so they stay out of shell history, and it prints nothing secret. The
file it writes holds a REFRESH TOKEN: put it straight into the Lucius 1Password
item and delete the local copy. Ansible places it on the mini from there (see
roles/hermes_host/tasks/google.yml), once, and never enforces its content,
because the server rewrites it on every access-token refresh.

The scopes below must stay identical to what the server asks for with
`--tools gmail calendar --read-only`, which is its TOOL_READONLY_SCOPES_MAP plus
BASE_SCOPES. If they drift, the server sees a credential whose grant does not
match what it wants and starts an auth flow that cannot complete.

Nothing here is specific to this repo's hosts, and no address or secret is
stored in this file: it is safe in a public repo.
"""

from __future__ import annotations

import getpass
import json
import os
import sys
import urllib.parse
import urllib.request

from google_auth_oauthlib.flow import InstalledAppFlow

# openid, email and profile are the server's BASE_SCOPES; it needs them to learn
# which account consented, which is what the credential file is named after.
SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/calendar.readonly",
]

USERINFO_URL = "https://www.googleapis.com/oauth2/v3/userinfo"


def authenticated_email(access_token: str) -> str:
    """Ask Google which account just consented.

    The id_token carries the same answer, but verifying one needs another
    dependency; one authenticated GET does not. Naming the file after whatever
    the operator typed would be the real risk here: the server looks the file up
    by the address its own userinfo call returns, so the name has to come from
    Google rather than from a prompt.
    """
    request = urllib.request.Request(
        USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
        payload = json.load(response)
    email = payload.get("email")
    if not email:
        sys.exit("Google's userinfo response carried no email address. Stopping.")
    return str(email)


def main() -> None:
    print(__doc__.strip().splitlines()[0])
    print()
    print("Scopes this will request, and nothing else:")
    for scope in SCOPES:
        print(f"  {scope}")
    print()
    print("Publish the OAuth consent screen to Production BEFORE running this.")
    print("A refresh token minted while the app is in Testing expires in 7 days.")
    print()

    client_id = input("OAuth client id: ").strip()
    client_secret = getpass.getpass("OAuth client secret (not echoed): ").strip()
    if not client_id or not client_secret:
        sys.exit("Both the client id and the client secret are required.")

    client_config = {
        "installed": {
            "client_id": client_id,
            "client_secret": client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
        }
    }

    flow = InstalledAppFlow.from_client_config(client_config, scopes=SCOPES)
    # A loopback redirect on an ephemeral port, which is why the client is a
    # Desktop app type: those accept any localhost port with no registered URI.
    # prompt="consent" forces a refresh token even on a re-run for an account
    # that has consented before, which is otherwise the quiet way to end up with
    # a credential file that cannot refresh.
    credentials = flow.run_local_server(port=0, prompt="consent")

    if not credentials.refresh_token:
        sys.exit(
            "Google returned no refresh token, so this credential would stop "
            "working within the hour. Revoke the app's access for this account "
            "at https://myaccount.google.com/permissions and run this again."
        )

    email = authenticated_email(credentials.token)

    # Exactly the seven fields, and the order, that the server's
    # auth/credential_store.py writes. Matching it means the first file we place
    # is indistinguishable from one the server wrote itself.
    payload = {
        "token": credentials.token,
        "refresh_token": credentials.refresh_token,
        "token_uri": credentials.token_uri,
        "client_id": credentials.client_id,
        "client_secret": credentials.client_secret,
        "scopes": credentials.scopes,
        "expiry": credentials.expiry.isoformat() if credentials.expiry else None,
    }

    path = f"{email}.json"
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        json.dump(payload, out, indent=2)

    granted = set(credentials.scopes or [])
    unexpected = granted - set(SCOPES)

    print()
    print(f"Wrote {path} (mode 0600) for {email}.")
    if unexpected:
        print("Google granted scopes that were not asked for, which is worth a look:")
        for scope in sorted(unexpected):
            print(f"  {scope}")
    missing = set(SCOPES) - granted
    if missing:
        print("These were asked for and NOT granted, so some of the brief will fail:")
        for scope in sorted(missing):
            print(f"  {scope}")
    print()
    print("Next: paste the whole file into the Lucius 1Password item, as")
    print("  google_credentials_personal   (the personal Gmail account)")
    print("  google_credentials_workspace  (the mford.io account)")
    print("then delete the local copy. It contains a refresh token.")


if __name__ == "__main__":
    main()
