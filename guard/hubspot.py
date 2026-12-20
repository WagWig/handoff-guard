"""Read one synthetic contact from a verified HubSpot developer test account."""

import argparse
from contextlib import closing
from getpass import GetPassWarning, getpass
from http.client import HTTPException, HTTPSConnection
import json
import os
import sys
from urllib.parse import quote
import warnings


EMAIL = "hg-009@example.invalid"
ACCOUNT_PATH = "/account-info/v3/details"
CONTACT_PATH = (f"/crm/objects/2026-09/contacts/{quote(EMAIL, safe='')}"
                "?idProperty=email&properties=email,lifecyclestage&archived=false")
MAX_RESPONSE = 64 * 1024


class HubSpotError(Exception):
    """A user-facing error with no response payload or credential details."""


def _get(path, token):
    # No redirects. This host is the only place that receives the bearer token.
    try:
        with closing(HTTPSConnection("api.hubapi.com", timeout=8)) as conn:
            conn.request("GET", path, headers={"Authorization": f"Bearer {token}"})
            response = conn.getresponse()
            if response.status != 200:
                if response.status in (401, 403):
                    raise HubSpotError("Access denied. Check the test credential and scopes.")
                if response.status == 429:
                    raise HubSpotError("HubSpot rate limit reached. Retry later.")
                if response.status == 404 and path == CONTACT_PATH:
                    raise HubSpotError("The synthetic contact was not found.")
                raise HubSpotError("HubSpot declined the request.")
            body = response.read(MAX_RESPONSE + 1)
            if len(body) > MAX_RESPONSE:
                raise HubSpotError("HubSpot response exceeded the size limit.")
            document = json.loads(body)
    except (HTTPException, OSError):
        raise HubSpotError("Could not reach HubSpot safely. Retry later.") from None
    except (ValueError, RecursionError):
        raise HubSpotError("Invalid HubSpot response.") from None
    if not isinstance(document, dict):
        raise HubSpotError("Expected an object from HubSpot.")
    return document


def read_stage(portal_id: int, token: str) -> str:
    """Verify account type and identity before a single read by synthetic email."""
    if type(portal_id) is not int or portal_id < 1:
        raise HubSpotError("A positive integer test portal ID is required.")
    if (not isinstance(token, str) or not token or not token.isascii()
            or not token.isprintable() or " " in token):
        raise HubSpotError("A valid test credential is required.")

    account = _get(ACCOUNT_PATH, token)
    if (account.get("accountType") != "DEVELOPER_TEST"
            or type(account.get("portalId")) is not int
            or account["portalId"] != portal_id):
        raise HubSpotError("Expected developer test account could not be verified. No contact read.")

    contact = _get(CONTACT_PATH, token)
    props = contact.get("properties")
    if (contact.get("archived") is not False or not isinstance(props, dict)
            or props.get("email") != EMAIL):
        raise HubSpotError("Could not verify the active synthetic contact.")
    stage = props.get("lifecyclestage")
    if stage not in ("lead", "opportunity", "customer"):
        raise HubSpotError("Lifecycle stage is missing or unsupported for this example.")
    return stage


def _credential():
    if "HANDOFF_HUBSPOT_TOKEN" in os.environ:
        return os.environ["HANDOFF_HUBSPOT_TOKEN"]
    # Abort instead of falling back to an echoed password prompt.
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        try:
            return getpass("HubSpot test credential (hidden): ")
        except (EOFError, OSError, GetPassWarning):
            raise HubSpotError("Use an interactive terminal or HANDOFF_HUBSPOT_TOKEN.") from None


def main():
    from .verification import check

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--portal-id", type=int, required=True, help="Expected developer test account ID")
    args = cli.parse_args()
    if args.portal_id < 1:
        cli.error("Expected a positive test account ID.")
    try:
        stage = read_stage(args.portal_id, _credential())
    except HubSpotError as error:
        print(f"Verification unavailable. {error}", file=sys.stderr)
        return 1
    print(json.dumps(check("HubSpot", stage), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
