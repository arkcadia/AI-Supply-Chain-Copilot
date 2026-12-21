"""Persistent SQLAlchemy LangGraph checkpointer (PostgreSQL + SQLite, zero extra dependencies)."""

from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator, Iterator, Sequence
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
)
from sqlalchemy import Column, MetaData, String, Table, Text, and_, desc, select
from sqlalchemy.engine import Engine

_cp_metadata = MetaData()

checkpoints_table = Table(
    "langgraph_checkpoints",
    _cp_metadata,
    Column("thread_id", String, primary_key=True),
    Column("checkpoint_ns", String, primary_key=True, default=""),
    Column("checkpoint_id", String, primary_key=True),
    Column("parent_checkpoint_id", String, nullable=True),
    Column("checkpoint_type", String, nullable=False),
    Column("checkpoint_blob", Text, nullable=False),
    Column("metadata_type", String, nullable=False),
    Column("metadata_blob", Text, nullable=False),
)

writes_table = Table(
    "langgraph_checkpoint_writes",
    _cp_metadata,
    Column("thread_id", String, primary_key=True),
    Column("checkpoint_ns", String, primary_key=True, default=""),
    Column("checkpoint_id", String, primary_key=True),
    Column("task_id", String, primary_key=True),
    Column("idx", String, primary_key=True),
    Column("channel", String, nullable=False),
    Column("value_type", String, nullable=False),
    Column("value_blob", Text, nullable=False),
)


def _b64_encode(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _b64_decode(data: str) -> bytes:
    return base64.b64decode(data.encode("ascii"))


class SQLAlchemyCheckpointSaver(BaseCheckpointSaver):
    """Cross-dialect persistent LangGraph checkpointer backed by PostgreSQL or SQLite."""

    def __init__(self, engine: Engine) -> None:
        super().__init__()
        self.engine = engine
        _cp_metadata.create_all(self.engine)

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        del new_versions
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = str(config["configurable"].get("checkpoint_ns", ""))
        checkpoint_id = str(checkpoint["id"])
        parent_id = config["configurable"].get("checkpoint_id")

        cp_type, cp_bytes = self.serde.dumps_typed(checkpoint)
        meta_type, meta_bytes = self.serde.dumps_typed(metadata)

        row = {
            "thread_id": thread_id,
            "checkpoint_ns": checkpoint_ns,
            "checkpoint_id": checkpoint_id,
            "parent_checkpoint_id": str(parent_id) if parent_id else None,
            "checkpoint_type": cp_type,
            "checkpoint_blob": _b64_encode(cp_bytes),
            "metadata_type": meta_type,
            "metadata_blob": _b64_encode(meta_bytes),
        }

        with self.engine.begin() as conn:
            conn.execute(
                checkpoints_table.delete().where(
                    and_(
                        checkpoints_table.c.thread_id == thread_id,
                        checkpoints_table.c.checkpoint_ns == checkpoint_ns,
                        checkpoints_table.c.checkpoint_id == checkpoint_id,
                    )
                )
            )
            conn.execute(checkpoints_table.insert().values(**row))

        return {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint_id,
            }
        }

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        del task_path
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = str(config["configurable"].get("checkpoint_ns", ""))
        checkpoint_id = str(config["configurable"]["checkpoint_id"])

        with self.engine.begin() as conn:
            for idx, (channel, value) in enumerate(writes):
                val_type, val_bytes = self.serde.dumps_typed(value)
                idx_str = str(idx)
                conn.execute(
                    writes_table.delete().where(
                        and_(
                            writes_table.c.thread_id == thread_id,
                            writes_table.c.checkpoint_ns == checkpoint_ns,
                            writes_table.c.checkpoint_id == checkpoint_id,
                            writes_table.c.task_id == task_id,
                            writes_table.c.idx == idx_str,
                        )
                    )
                )
                conn.execute(
                    writes_table.insert().values(
                        thread_id=thread_id,
                        checkpoint_ns=checkpoint_ns,
                        checkpoint_id=checkpoint_id,
                        task_id=task_id,
                        idx=idx_str,
                        channel=channel,
                        value_type=val_type,
                        value_blob=_b64_encode(val_bytes),
                    )
                )

    def _load_pending_writes(
        self,
        thread_id: str,
        checkpoint_ns: str,
        checkpoint_id: str,
    ) -> list[tuple[str, str, Any]]:
        stmt = select(writes_table).where(
            and_(
                writes_table.c.thread_id == thread_id,
                writes_table.c.checkpoint_ns == checkpoint_ns,
                writes_table.c.checkpoint_id == checkpoint_id,
            )
        )
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).mappings().all()

        pending: list[tuple[str, str, Any]] = []
        for r in rows:
            val = self.serde.loads_typed((str(r["value_type"]), _b64_decode(str(r["value_blob"]))))
            pending.append((str(r["task_id"]), str(r["channel"]), val))
        return pending

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = str(config["configurable"].get("checkpoint_ns", ""))
        checkpoint_id = config["configurable"].get("checkpoint_id")

        stmt = select(checkpoints_table).where(
            and_(
                checkpoints_table.c.thread_id == thread_id,
                checkpoints_table.c.checkpoint_ns == checkpoint_ns,
            )
        )
        if checkpoint_id:
            stmt = stmt.where(checkpoints_table.c.checkpoint_id == str(checkpoint_id))
        else:
            stmt = stmt.order_by(desc(checkpoints_table.c.checkpoint_id)).limit(1)

        with self.engine.connect() as conn:
            row = conn.execute(stmt).mappings().first()

        if row is None:
            return None

        cp_id = str(row["checkpoint_id"])
        checkpoint = self.serde.loads_typed(
            (str(row["checkpoint_type"]), _b64_decode(str(row["checkpoint_blob"])))
        )
        metadata = self.serde.loads_typed(
            (str(row["metadata_type"]), _b64_decode(str(row["metadata_blob"])))
        )
        parent_id = row["parent_checkpoint_id"]
        parent_config: RunnableConfig | None = (
            {
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": str(parent_id),
                }
            }
            if parent_id
            else None
        )
        pending_writes = self._load_pending_writes(thread_id, checkpoint_ns, cp_id)
        return CheckpointTuple(
            config={
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": cp_id,
                }
            },
            checkpoint=checkpoint,
            metadata=metadata,
            parent_config=parent_config,
            pending_writes=pending_writes,
        )

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        del filter, before
        stmt = select(checkpoints_table).order_by(desc(checkpoints_table.c.checkpoint_id))
        if config and "configurable" in config and "thread_id" in config["configurable"]:
            stmt = stmt.where(
                checkpoints_table.c.thread_id == str(config["configurable"]["thread_id"])
            )
        if limit is not None:
            stmt = stmt.limit(limit)

        with self.engine.connect() as conn:
            rows = conn.execute(stmt).mappings().all()

        for row in rows:
            cp_tuple = self.get_tuple(
                {
                    "configurable": {
                        "thread_id": str(row["thread_id"]),
                        "checkpoint_ns": str(row["checkpoint_ns"]),
                        "checkpoint_id": str(row["checkpoint_id"]),
                    }
                }
            )
            if cp_tuple is not None:
                yield cp_tuple

    # Async wrappers required by compiled.ainvoke / compiled.astream
    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        return self.get_tuple(config)

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        return self.put(config, checkpoint, metadata, new_versions)

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        self.put_writes(config, writes, task_id, task_path=task_path)

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        for item in self.list(config, filter=filter, before=before, limit=limit):
            yield item


def dump_interrupt_payload(payload: Any) -> dict[str, Any]:
    """Normalize LangGraph interrupt values into a JSON-serializable dict."""
    if isinstance(payload, dict):
        return payload
    try:
        return json.loads(json.dumps(payload, default=str))
    except Exception:
        return {"detail": str(payload)}
