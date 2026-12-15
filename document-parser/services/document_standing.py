"""What documents are now, for the citations made of them earlier (#493):
the current analysis of each, and the last edit saved on it.

Implements `DocumentStandingReader` over what the library already knows:
which analysis is current (`CurrentAnalysisReader`) and the saved edits
(`AnalysisEditRepository`). Four queries at most, whatever the number of
documents; nothing of a document is loaded.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from domain.proof import DocumentStanding

if TYPE_CHECKING:
    from collections.abc import Sequence

    from domain.ports import AnalysisEditRepository, CurrentAnalysisReader


class DocumentStandingService:
    def __init__(
        self, *, current_analysis: CurrentAnalysisReader, edits: AnalysisEditRepository
    ) -> None:
        self._current = current_analysis
        self._edits = edits

    async def read_standings(self, document_ids: Sequence[str]) -> dict[str, DocumentStanding]:
        current = await self._current.find_current_parse_ids(sorted(set(document_ids)))
        sequences = await self._edits.find_last_sequences(sorted(set(current.values())))
        return {
            document_id: DocumentStanding(analysis_id, sequences.get(analysis_id, 0))
            for document_id, analysis_id in current.items()
        }
