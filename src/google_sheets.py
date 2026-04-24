"""
Google Sheets integration helper.

Keep Credentials.json outside GitHub. The repository .gitignore excludes it.
"""

from pathlib import Path


def validate_google_credentials_path(credentials_path: str) -> str:
    path = Path(credentials_path)
    if not path.exists():
        raise FileNotFoundError(
            f"Google credentials file not found: {path}. "
            "Upload Credentials.json to the server and update the path."
        )
    return str(path)
