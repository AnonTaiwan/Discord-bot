import logging
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import MediaFileUpload, build

logger = logging.getLogger(__name__)


def get_detailed_token_info(client_id: str, client_secret: str, refresh_token: str) -> Credentials:
    """Build and refresh Google OAuth2 credentials for Google Drive uploads."""
    info = {
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": refresh_token,
        "token_uri": "https://oauth2.googleapis.com/token",
    }

    creds = Credentials.from_authorized_user_info(info)

    if not creds.valid and creds.refresh_token:
        logger.info("Refreshing Google Drive OAuth token...")
        creds.refresh(Request())

    return creds


def upload_to_drive(file_path, folder_id: str, creds: Credentials, name: str | None = None):
    """Upload a local file into the specified Google Drive / Shared Drive folder."""
    service = build("drive", "v3", credentials=creds)

    path = Path(file_path)
    ext = "".join(path.suffixes)
    stem = path.stem if name is None else name

    file_metadata = {
        "name": f"{stem}{ext}",
        "parents": [folder_id],
    }

    media = MediaFileUpload(
        str(path),
        resumable=True,
    )

    return (
        service.files()
        .create(
            body=file_metadata,
            media_body=media,
            supportsAllDrives=True,
            fields="id, webViewLink",
        )
        .execute()
    )
