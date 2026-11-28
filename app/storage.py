"""Store and fetch WAV files in MongoDB using GridFS.

GridFS splits each file into small chunks, so audio of any length fits
(a normal MongoDB document is limited to 16 MB).
Collections created: <bucket>.files (metadata) and <bucket>.chunks (audio bytes).
"""
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from gridfs import AsyncGridFSBucket
from gridfs.errors import NoFile


class AudioStore:
    def __init__(self, bucket: AsyncGridFSBucket):
        self.bucket = bucket

    async def save(self, data: bytes, filename: str, metadata: dict[str, Any]) -> tuple[ObjectId, datetime]:
        created_at = datetime.now(timezone.utc)
        file_id = await self.bucket.upload_from_stream(
            filename, data,
            metadata={**metadata, "content_type": "audio/wav", "created_at": created_at})
        return file_id, created_at

    async def get(self, audio_id: str) -> tuple[bytes, dict[str, Any]] | None:
        oid = _oid(audio_id)
        if oid is None:
            return None
        try:
            stream = await self.bucket.open_download_stream(oid)
        except NoFile:
            return None
        data = await stream.read()
        return data, {"filename": stream.filename, "length": stream.length,
                      "upload_date": stream.upload_date, **(stream.metadata or {})}

    async def delete(self, audio_id: str) -> bool:
        oid = _oid(audio_id)
        if oid is None:
            return False
        try:
            await self.bucket.delete(oid)
            return True
        except NoFile:
            return False


def _oid(value: str) -> ObjectId | None:
    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        return None
