"""Gmail API provider — read-only (list labels, list messages, get message)."""

from __future__ import annotations

import base64
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from mcp_gmail.models import GmailLabel, GmailMessage, GmailMessageRef

try:
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
except ImportError as e:
    raise ImportError(
        "Gmail dependencies are not installed. "
        "Run: pip install google-api-python-client google-auth-oauthlib google-auth-httplib2"
    ) from e

# Read-only scope — no send, delete, or modify
_SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]


def _decode_body(data: Optional[str]) -> Optional[str]:
    """Decode base64url-encoded body data to UTF-8 string."""
    if not data:
        return None
    try:
        decoded = base64.urlsafe_b64decode(data.encode("ASCII"))
        return decoded.decode("utf-8", errors="replace")
    except Exception:
        return None


def _get_header(headers: list[dict], name: str) -> Optional[str]:
    """Get a header value by name (case-insensitive)."""
    name_lower = name.lower()
    for h in headers:
        if (h.get("name") or "").lower() == name_lower:
            return h.get("value")
    return None


def _extract_bodies(payload: dict) -> tuple[Optional[str], Optional[str]]:
    """Extract plain and HTML body from a message payload. Returns (plain, html)."""
    plain: Optional[str] = None
    html: Optional[str] = None

    def collect_from_part(part: dict) -> None:
        nonlocal plain, html
        mime = (part.get("mimeType") or "").lower()
        body = part.get("body") or {}
        data = body.get("data")
        if data:
            decoded = _decode_body(data)
            if decoded:
                if mime == "text/plain":
                    plain = decoded
                elif mime == "text/html":
                    html = decoded
        for sub in part.get("parts") or []:
            collect_from_part(sub)

    # Top-level body (simple message)
    top_body = payload.get("body") or {}
    if top_body.get("data"):
        decoded = _decode_body(top_body.get("data"))
        if decoded:
            mime = (payload.get("mimeType") or "text/plain").lower()
            if "html" in mime:
                html = decoded
            else:
                plain = decoded
        return plain, html

    # Multipart
    for part in payload.get("parts") or []:
        collect_from_part(part)

    return plain, html


def _message_from_api(msg: dict) -> GmailMessage:
    """Build GmailMessage from Gmail API message resource."""
    payload = msg.get("payload") or {}
    headers = payload.get("headers") or []

    subject = _get_header(headers, "Subject")
    from_addr = _get_header(headers, "From")
    to_raw = _get_header(headers, "To")
    cc_raw = _get_header(headers, "Cc")
    date_header = _get_header(headers, "Date")

    to_addresses = [a.strip() for a in (to_raw or "").split(",") if a.strip()]
    cc_addresses = [a.strip() for a in (cc_raw or "").split(",") if a.strip()]

    internal_date_ms = msg.get("internalDate")
    internal_date: Optional[datetime] = None
    if internal_date_ms:
        try:
            internal_date = datetime.fromtimestamp(
                int(internal_date_ms) / 1000.0, tz=timezone.utc
            )
        except (TypeError, ValueError):
            pass

    body_plain, body_html = _extract_bodies(payload)

    return GmailMessage(
        id=msg["id"],
        thread_id=msg["threadId"],
        label_ids=msg.get("labelIds") or [],
        snippet=msg.get("snippet"),
        internal_date=internal_date,
        subject=subject,
        from_address=from_addr,
        to_addresses=to_addresses,
        cc_addresses=cc_addresses,
        date_header=date_header,
        body_plain=body_plain,
        body_html=body_html,
    )


class GmailProvider:
    """Gmail API backend — read-only."""

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        token_file: str = "tokens/gmail_token.json",
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._token_file = Path(token_file)
        self._service = self._authenticate()

    def _authenticate(self):
        creds: Optional[Credentials] = None

        if self._token_file.exists():
            creds = Credentials.from_authorized_user_file(str(self._token_file), _SCOPES)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                client_config = {
                    "installed": {
                        "client_id": self._client_id,
                        "client_secret": self._client_secret,
                        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                        "token_uri": "https://oauth2.googleapis.com/token",
                        "redirect_uris": ["urn:ietf:wg:oauth:2.0:oob", "http://localhost"],
                    }
                }
                flow = InstalledAppFlow.from_client_config(client_config, _SCOPES)
                creds = flow.run_local_server(port=0)

            self._token_file.parent.mkdir(parents=True, exist_ok=True)
            self._token_file.write_text(creds.to_json())

        return build("gmail", "v1", credentials=creds)

    def list_labels(self) -> list[GmailLabel]:
        """Return all labels for the authenticated user."""
        result = self._service.users().labels().list(userId="me").execute()
        labels = []
        for item in result.get("labels", []):
            labels.append(
                GmailLabel(
                    id=item["id"],
                    name=item.get("name", ""),
                    type=item.get("type", "user"),
                    message_list_visibility=item.get("messageListVisibility"),
                    message_count_total=item.get("messagesTotal"),
                    message_count_unread=item.get("messagesUnread"),
                )
            )
        return labels

    def list_messages(
        self,
        label_ids: Optional[list[str]] = None,
        query: Optional[str] = None,
        max_results: int = 50,
        page_token: Optional[str] = None,
    ) -> tuple[list[GmailMessageRef], Optional[str]]:
        """List message IDs and refs. Returns (refs, next_page_token)."""
        kwargs: dict = {
            "userId": "me",
            "maxResults": min(max_results, 500),
        }
        if label_ids:
            kwargs["labelIds"] = label_ids
        if query:
            kwargs["q"] = query
        if page_token:
            kwargs["pageToken"] = page_token

        result = self._service.users().messages().list(**kwargs).execute()
        refs = []
        for m in result.get("messages", []):
            # list() only returns id and threadId; we could batch get with format=metadata for snippet/labels
            refs.append(
                GmailMessageRef(
                    id=m["id"],
                    thread_id=m["threadId"],
                    label_ids=[],  # not in list response unless we request metadata
                    snippet=None,
                    internal_date=None,
                )
            )
        next_token = result.get("nextPageToken")
        return refs, next_token

    def get_message(self, message_id: str) -> GmailMessage:
        """Fetch a single message by ID with full payload (headers + body)."""
        msg = (
            self._service.users()
            .messages()
            .get(userId="me", id=message_id, format="full")
            .execute()
        )
        return _message_from_api(msg)
