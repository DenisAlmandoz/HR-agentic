import asyncio
from pathlib import Path

from backend.core.config import get_settings
from vector_database.embeddings import build_embeddings
from vector_database.factory import build_vector_store
from vector_database.ingestion.documents import load_policy_documents
from vector_database.ingestion.pipeline import IngestionPipeline

from rel_database.repositories.policy import PolicyRepository
from rel_database.seeds.seed import seed_database
from rel_database.session import Database

DOCS_DIR = Path(__file__).resolve().parents[2] / "docs" / "policies"


async def main() -> None:
    settings = get_settings()
    database = Database(settings)
    vector_store = build_vector_store(settings, build_embeddings(settings))
    async with database.session() as session:
        employees = await seed_database(session, settings.seed_employee_count)
        repository = PolicyRepository(session)
        await repository.delete_all()
        await session.commit()

        vector_store.reset()
        pipeline = IngestionPipeline(session, repository, vector_store, settings)
        indexed = 0
        for document in load_policy_documents(DOCS_DIR):
            result = await pipeline.ingest(document.to_ingest_request(), "seed")
            indexed += result.chunks
        print(f"employees={employees} indexed_policy_chunks={indexed}")
    await database.dispose()


if __name__ == "__main__":
    asyncio.run(main())
