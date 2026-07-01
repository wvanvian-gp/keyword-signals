"""Snowflake sink — lands each source table into a database.schema.

Auth mirrors the pattern used elsewhere in these projects: a named entry in
``~/.snowflake/connections.toml`` (account, user, role, warehouse) plus a
password and a TOTP MFA passcode supplied via env (SNOWFLAKE_PASSWORD /
SNOWFLAKE_PASSCODE) or an interactive prompt. A single connection is reused for
the whole run so MFA is approved once.

Tables are created automatically from the DataFrame (``write_pandas`` with
``auto_create_table``). ``write_mode: replace`` (default) rebuilds the table each
run; ``append`` adds rows (a ``run_id`` column is always present for dedup).

Defaults target Haleon (``TENANT_HALEON.KEYWORD_SIGNALS``) but database, schema,
warehouse, and connection name are all configurable.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, Optional

from .base import Sink

DEFAULTS = {
    "connection": "haleon",
    "database": "TENANT_HALEON",
    "schema": "KEYWORD_SIGNALS",
    "warehouse": None,          # None => use session/first available (see ensure_warehouse)
    "write_mode": "replace",    # "replace" | "append"
    "table_prefix": "SIGNALS_",
}


class SnowflakeSink(Sink):
    type = "snowflake"

    def __init__(self, options: Dict[str, Any], run_id: str):
        super().__init__(options, run_id)
        self.cfg = {**DEFAULTS, **(options or {})}
        self.conn = None

    # ---- connection ----
    def _connect(self):
        import getpass
        import snowflake.connector

        kwargs: Dict[str, Any] = {"connection_name": self.cfg["connection"]}
        pwd = os.environ.get("SNOWFLAKE_PASSWORD")
        if not pwd and sys.stdin.isatty():
            pwd = getpass.getpass("Snowflake password: ")
        if pwd:
            kwargs["password"] = pwd
        passcode = os.environ.get("SNOWFLAKE_PASSCODE")
        if not passcode and sys.stdin.isatty():
            passcode = input("Snowflake MFA passcode (6-digit TOTP): ").strip()
        if passcode:
            kwargs["passcode"] = passcode
            kwargs["authenticator"] = "snowflake"
        return snowflake.connector.connect(**kwargs)

    def _ensure_warehouse(self, cur) -> None:
        if self.cfg.get("warehouse"):
            cur.execute(f'USE WAREHOUSE "{self.cfg["warehouse"]}"')
            return
        cur.execute("SELECT CURRENT_WAREHOUSE()")
        if cur.fetchone()[0]:
            return
        cur.execute("SHOW WAREHOUSES")
        for row in cur.fetchall():
            try:
                cur.execute(f'USE WAREHOUSE "{row[0]}"')
                self.log.info("using warehouse %s", row[0])
                return
            except Exception:  # noqa: BLE001
                continue
        raise RuntimeError("no usable warehouse — set sink.snowflake.warehouse")

    def open(self) -> None:
        self.conn = self._connect()
        cur = self.conn.cursor()
        try:
            try:
                cur.execute("USE SECONDARY ROLES ALL")
            except Exception:  # noqa: BLE001
                pass
            self._ensure_warehouse(cur)
            cur.execute(f"USE DATABASE {self.cfg['database']}")
            cur.execute(f"CREATE SCHEMA IF NOT EXISTS {self.cfg['database']}.{self.cfg['schema']}")
            cur.execute(f"USE SCHEMA {self.cfg['database']}.{self.cfg['schema']}")
        finally:
            cur.close()

    # ---- write ----
    def _clean(self, df):
        import json as _json
        out = df.copy()
        # Snowflake columns are upper-cased by convention; JSON-encode nested cells.
        for col in out.columns:
            if out[col].apply(lambda v: isinstance(v, (list, dict))).any():
                out[col] = out[col].apply(
                    lambda v: _json.dumps(v, default=str) if isinstance(v, (list, dict)) else v)
        out.columns = [str(c).upper() for c in out.columns]
        return out

    def write_table(self, table: str, df) -> int:
        if df is None or len(df) == 0:
            self.log.info("table=%s empty — nothing written", table)
            return 0
        from snowflake.connector.pandas_tools import write_pandas

        name = f"{self.cfg['table_prefix']}{table}".upper()
        out = self._clean(df)
        overwrite = self.cfg["write_mode"] == "replace"
        success, _, nrows, _ = write_pandas(
            self.conn, out, name,
            database=self.cfg["database"], schema=self.cfg["schema"],
            auto_create_table=True, overwrite=overwrite, quote_identifiers=False,
        )
        if not success:
            raise RuntimeError(f"write_pandas failed for {name}")
        self.log.info("table=%s wrote %d rows -> %s.%s.%s (%s)",
                      table, nrows, self.cfg["database"], self.cfg["schema"], name, self.cfg["write_mode"])
        return nrows

    def close(self) -> None:
        if self.conn:
            self.conn.close()
            self.conn = None
