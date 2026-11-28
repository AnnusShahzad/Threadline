"""Investigation use cases: create, list, read, rename, and delete."""

from __future__ import annotations

from threadline.domain import Investigation
from threadline.storage.database import Database
from threadline.storage.investigation_repository import InvestigationRepository


class InvestigationService:
    """Give the API one place to manage investigations."""

    def __init__(self, database: Database) -> None:
        self._investigations = InvestigationRepository(database)

    async def create(self, title: str) -> Investigation:
        """Create one investigation."""
        return await self._investigations.create(title)

    async def list(self) -> list[Investigation]:
        """List every investigation."""
        return await self._investigations.list()

    async def get(self, investigation_id: str) -> Investigation:
        """Return one investigation."""
        return await self._investigations.get(investigation_id)

    async def rename(self, investigation_id: str, title: str) -> Investigation:
        """Rename one investigation."""
        return await self._investigations.rename(investigation_id, title)

    async def delete(self, investigation_id: str) -> None:
        """Delete one investigation and its graph."""
        await self._investigations.delete(investigation_id)
