"""Semeia as políticas de compliance no PostgreSQL e no Qdrant (dev local)."""
import asyncio

from app.db import repository
from app.rag import vector_store
from app.rag.policy_docs import POLICY_RULES


async def main() -> None:
    await repository.ensure_schema()
    vector_store.ensure_collection()
    n = await repository.seed_rules(POLICY_RULES)
    vector_store.add_policy_rules(POLICY_RULES)
    print(f"{n} regras de compliance indexadas")


if __name__ == "__main__":
    asyncio.run(main())
