from datetime import datetime, timezone
from typing import Type, Union
from uuid import uuid4

import pytest
from nucliadb_models.filters import CatalogFilterExpression, Label
from nucliadb_models.resource import KnowledgeBoxObj
from nucliadb_models.search import CatalogRequest
from nucliadb_sdk import NucliaDB
from nucliadb_sdk.tests.fixtures import NucliaFixture

from nuclia.sdk.memory import (
    AsyncNucliaMemory,
    NucliaMemory,
    ResourceNotFoundError,
)
from nuclia.tests.utils import maybe_async_iterate, maybe_await


@pytest.mark.asyncio
@pytest.mark.parametrize("memory_klass", [NucliaMemory, AsyncNucliaMemory])
async def test_memory_against_local_nucliadb(
    nucliadb: NucliaFixture,
    sdk: NucliaDB,
    kb: KnowledgeBoxObj,
    memory_klass: Type[Union[NucliaMemory, AsyncNucliaMemory]],
):
    """Every memory method must honour an explicit `url`, not the default KB."""
    url = f"{nucliadb.url}/v1/kb/{kb.uuid}"
    memory = memory_klass()

    resource_id = await maybe_await(
        memory.create_resource(title="Vacation Policy", slug="vacation", url=url)
    )
    resource = await maybe_await(memory.get_resource(resource="vacation", url=url))
    assert resource.id == resource_id
    await maybe_await(memory.update_resource("vacation", title="PTO Policy", url=url))
    resource = await maybe_await(memory.get_resource(resource="vacation", url=url))
    assert resource.title == "PTO Policy"

    session_id = f"session-{uuid4().hex[:8]}"
    timestamp = datetime(2024, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    await maybe_await(
        memory.remember(
            text="Prefers concise answers.",
            session_id=session_id,
            entry_id="entry-1",
            timestamp=timestamp,
            resource_labels=["agents/memory"],
            url=url,
        )
    )
    entries = [
        entry
        async for entry in maybe_async_iterate(
            memory.entries(session_id=session_id, url=url)
        )
    ]
    assert [(entry.id, entry.timestamp) for entry in entries] == [
        ("entry-1", timestamp)
    ]

    labelled = sdk.catalog(
        kbid=kb.uuid,
        content=CatalogRequest(
            filter_expression=CatalogFilterExpression(
                resource=Label(labelset="agents", label="memory")
            )
        ),
    )
    assert [r.slug for r in labelled.resources.values()] == [
        f"memory-global-entries-{session_id}"
    ]

    await maybe_await(memory.forget_entries(session_id=session_id, url=url))
    assert await maybe_await(memory.list_sessions(url=url)) == []

    await maybe_await(memory.delete_resource("vacation", confirm=True, url=url))
    with pytest.raises(ResourceNotFoundError):
        await maybe_await(memory.get_resource(resource="vacation", url=url))
