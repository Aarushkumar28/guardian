"""Drafts and immutable strategy versions on the existing paper-account database."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pydantic import ValidationError

from guardian_api.backtest import ExecutionConfig, StrategyRule
from guardian_api.custom_rules import CustomConfig, CustomRule
from guardian_api.desk import DeskError
from guardian_api.market_data import MarketStore, integrity
from guardian_api.marketplace import backtestable
from guardian_api.paper_storage import ACCOUNT_ID, PaperStore, dump
from guardian_api.strategy_registry import resolve


def saved_custom(db: sqlite3.Connection, strategy_id: str, version: str) -> dict[str, Any]:
    row = db.execute(
        """SELECT p.body FROM paper_definitions p JOIN custom_drafts d ON d.id=p.id
           WHERE p.id=? AND p.version=? AND d.account_id=?""",
        (strategy_id, version, ACCOUNT_ID),
    ).fetchone()
    if row is None:
        raise DeskError(404, "custom_version_not_found")
    definition: dict[str, Any] = json.loads(row["body"])
    return definition


def saved_rule(
    db: sqlite3.Connection,
    strategy_id: str,
    version: str | None,
    values: dict[str, Any],
) -> tuple[StrategyRule, ExecutionConfig]:
    if strategy_id.startswith("custom-"):
        if version is None:
            raise DeskError(422, "custom_version_required")
        definition = saved_custom(db, strategy_id, version)
        config = CustomConfig.model_validate(definition["configuration"])
        rule = CustomRule(strategy_id, version, config)
        # The immutable rule and cost policy come from the definition. The account supplies capital.
        execution = ExecutionConfig.model_validate(
            {
                **config.execution.model_dump(),
                "initial_capital": values.get("initial_capital", config.execution.initial_capital),
            }
        )
        return rule, execution
    marketplace_rule, marketplace_config, _ = resolve(strategy_id, values)
    if version is not None and marketplace_rule.spec.strategy_version != version:
        raise DeskError(409, "paper_strategy_version_unavailable")
    return marketplace_rule, marketplace_config


def validate_configuration(market: MarketStore, data: dict[str, Any]) -> dict[str, Any]:
    try:
        config = CustomConfig.model_validate(data)
    except ValidationError as exc:
        return {
            "valid": False,
            "errors": [
                {"field": ".".join(map(str, error["loc"])) or "rules", "message": error["msg"]}
                for error in exc.errors(
                    include_url=False, include_context=False, include_input=False
                )
            ],
        }
    rule = CustomRule("validation", "draft", config)
    datasets = [
        item
        for item in market.datasets(config.instrument, config.timeframe)
        if backtestable(item) and item["observations"] > rule.spec.warmup_bars
    ]
    if not datasets:
        return {
            "valid": False,
            "errors": [
                {
                    "field": "instrument",
                    "message": "Import a complete dataset with more closes than the warm-up.",
                }
            ],
        }
    return {
        "valid": True,
        "errors": [],
        "warmup_bars": rule.spec.warmup_bars,
        "dataset_ids": [item["id"] for item in datasets],
        "rules": {"entry": rule.spec.entry, "exit": rule.spec.exit},
    }


class CustomStore:
    def __init__(self, store: PaperStore, market: MarketStore) -> None:
        self.store, self.market = store, market

    @staticmethod
    def _draft(db: sqlite3.Connection, key: str) -> sqlite3.Row:
        row: sqlite3.Row | None = db.execute(
            "SELECT * FROM custom_drafts WHERE id=? AND account_id=?",
            (key, ACCOUNT_ID),
        ).fetchone()
        if row is None:
            raise DeskError(404, "custom_draft_not_found")
        return row

    def save(self, data: dict[str, Any], key: str | None = None) -> dict[str, Any]:
        try:
            encoded = dump(data)
        except (TypeError, ValueError) as exc:
            raise DeskError(422, "invalid_draft_values") from exc
        if len(encoded.encode()) > 16_384:
            raise DeskError(422, "draft_too_large")
        now = datetime.now(UTC).isoformat()
        with self.store.open(write=True) as db:
            if key is None:
                key = f"custom-{uuid4().hex}"
                db.execute(
                    "INSERT INTO custom_drafts VALUES (?,?,?,?,?)",
                    (key, ACCOUNT_ID, encoded, now, now),
                )
            else:
                self._draft(db, key)
                db.execute(
                    "UPDATE custom_drafts SET body=?,updated_at=? WHERE id=?",
                    (encoded, now, key),
                )
        return self.detail(key)

    def list(self) -> list[dict[str, Any]]:
        with self.store.open() as db:
            keys = [
                row["id"]
                for row in db.execute(
                    "SELECT id FROM custom_drafts WHERE account_id=? ORDER BY created_at,id",
                    (ACCOUNT_ID,),
                )
            ]
        return [self.detail(key) for key in keys]

    def detail(self, key: str) -> dict[str, Any]:
        with self.store.open() as db:
            draft = self._draft(db, key)
            versions = [
                json.loads(row["body"])
                for row in db.execute(
                    "SELECT body FROM paper_definitions WHERE id=? ORDER BY rowid DESC",
                    (key,),
                )
            ]
        return {
            "strategy_id": key,
            "draft": json.loads(draft["body"]),
            "versions": versions,
            "created_at": draft["created_at"],
            "updated_at": draft["updated_at"],
            "owner": ACCOUNT_ID,
        }

    def publish(self, key: str) -> dict[str, Any]:
        with self.store.open(write=True) as db:
            draft = self._draft(db, key)
            data = json.loads(draft["body"])
            validation = validate_configuration(self.market, data)
            if not validation["valid"]:
                return validation
            config = CustomConfig.model_validate(data)
            canonical = config.model_dump(mode="json")
            digest = integrity(canonical)
            versions = [
                json.loads(row["body"])
                for row in db.execute(
                    "SELECT body FROM paper_definitions WHERE id=? ORDER BY rowid DESC",
                    (key,),
                )
            ]
            current = next(
                (item for item in versions if item["configuration_hash"] == digest), None
            )
            if current is None:
                version = str(len(versions) + 1)
                rule = CustomRule(key, version, config)
                current = {
                    **asdict(rule.spec),
                    "source_type": "CUSTOM",
                    "owner": ACCOUNT_ID,
                    "configuration": canonical,
                    "configuration_hash": digest,
                    "validation_status": "validated",
                    "created_at": datetime.now(UTC).isoformat(),
                    "instrument_ids": [config.instrument],
                    "supported_intervals": [config.timeframe],
                    "execution_mode": "historical_paper_replay",
                    "parameter_schema": CustomConfig.model_json_schema(),
                }
                db.execute(
                    "INSERT INTO paper_definitions VALUES (?,?,?)", (key, version, dump(current))
                )
            return {**validation, "definition": current}
