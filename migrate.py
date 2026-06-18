#!/usr/bin/env python3
"""Bulk OVH Mail Migrator - Creates migrations from a CSV file via the OMM API."""

import argparse
import csv
import json
import logging
import os
import sys
import time
from datetime import datetime
from typing import Optional

import requests
from dotenv import load_dotenv

BASE_URL = "https://api.omm.ovhcloud.com"
RESULTS_FILE = "migration_results.csv"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)


class AuthError(Exception):
    pass


class OMMClient:
    def __init__(self, project_id: str, password: str):
        self.project_id = project_id
        self.password = password
        self.access_token: Optional[str] = None
        self.refresh_token: Optional[str] = None
        self.session = requests.Session()
        self.session.headers.update({"Content-Type": "application/json"})

    def login(self) -> None:
        resp = self.session.post(
            f"{BASE_URL}/v3/Auth/Login",
            json={"ProjectId": self.project_id, "Password": self.password},
        )
        if resp.status_code != 200:
            raise AuthError(f"Login failed ({resp.status_code}): {resp.text}")
        data = resp.json()
        self.access_token = data["AccessToken"]
        self.refresh_token = data["RefreshToken"]
        self.session.headers["Authorization"] = f"Bearer {self.access_token}"
        log.info("Authenticated as project %s", self.project_id)

    def _refresh(self) -> None:
        resp = self.session.post(
            f"{BASE_URL}/v3/Auth/Refresh",
            json={"ProjectId": self.project_id, "RefreshToken": self.refresh_token},
        )
        if resp.status_code != 200:
            raise AuthError("Token refresh failed, re-authenticating...")
        data = resp.json()
        self.access_token = data["AccessToken"]
        self.refresh_token = data["RefreshToken"]
        self.session.headers["Authorization"] = f"Bearer {self.access_token}"

    def _request(self, method: str, path: str, **kwargs) -> requests.Response:
        resp = self.session.request(method, f"{BASE_URL}{path}", **kwargs)
        if resp.status_code == 401:
            log.info("Token expired, refreshing...")
            try:
                self._refresh()
            except AuthError:
                self.login()
            resp = self.session.request(method, f"{BASE_URL}{path}", **kwargs)
        return resp

    def get_providers(self) -> dict:
        resp = self._request("GET", "/v3/Migration/Providers")
        resp.raise_for_status()
        return resp.json()

    def create_migration(self, payload: dict) -> dict:
        resp = self._request("POST", "/v3/Migration", json=payload)
        if resp.status_code != 200:
            error = resp.json() if resp.content else {"Message": resp.text}
            raise RuntimeError(f"API error {resp.status_code}: {error.get('Message', resp.text)}")
        return resp.json()

    def get_migration_status(self, migration_id: str) -> dict:
        resp = self._request("GET", "/v3/Migration/Status", params={"MigrationUniqueId": migration_id})
        resp.raise_for_status()
        return resp.json()


def _bool(value: str, default: bool = True) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in ("true", "1", "yes", "oui")


def build_migration_payload(row: dict) -> dict:
    source = {
        "ServerType": row["src_type"].strip(),
        "ServerUrl": row.get("src_url", "").strip() or None,
        "Mail": row["src_mail"].strip(),
        "AdminMail": row.get("src_admin", "").strip() or None,
        "Password": row["src_password"].strip(),
    }
    destination = {
        "ServerType": row["dst_type"].strip(),
        "ServerUrl": row.get("dst_url", "").strip() or None,
        "Mail": row["dst_mail"].strip(),
        "AdminMail": row.get("dst_admin", "").strip() or None,
        "Password": row["dst_password"].strip(),
    }
    planned_date = row.get("planned_date", "").strip() or None

    return {
        "Source": source,
        "Destination": destination,
        "PlannedDate": planned_date,
        "MigrateMail": _bool(row.get("migrate_mail"), default=True),
        "MigrateFolder": _bool(row.get("migrate_mail"), default=True),  # tied to mail
        "MigrateContact": _bool(row.get("migrate_contacts"), default=True),
        "MigrateContactGroup": _bool(row.get("migrate_contacts"), default=True),
        "MigrateCalendar": _bool(row.get("migrate_calendar"), default=True),
        "MigrateTask": _bool(row.get("migrate_tasks"), default=False),
        "MigrateInboxRules": _bool(row.get("migrate_rules"), default=False),
        "MigrateOofSettings": _bool(row.get("migrate_oof"), default=False),
    }


def load_csv(path: str) -> list[dict]:
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(filter(lambda line: not line.startswith("#"), f))
        for row in reader:
            rows.append(row)
    return rows


def write_results(results: list[dict]) -> None:
    if not results:
        return
    fieldnames = list(results[0].keys())
    with open(RESULTS_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)
    log.info("Results saved to %s", RESULTS_FILE)


def cmd_list_providers(client: OMMClient) -> None:
    providers = client.get_providers()
    print("\n--- Source providers ---")
    for p in providers.get("Sources", []):
        print(f"  {p['UniqueName']:<30} {p['DisplayName']}")
    print("\n--- Destination providers ---")
    for p in providers.get("Destinations", []):
        print(f"  {p['UniqueName']:<30} {p['DisplayName']}")
    print()


def cmd_migrate(client: OMMClient, args: argparse.Namespace) -> None:
    rows = load_csv(args.csv)
    log.info("Loaded %d migration(s) from %s", len(rows), args.csv)

    results = []
    ok = err = 0

    for i, row in enumerate(rows, 1):
        src = row.get("src_mail", "?")
        dst = row.get("dst_mail", "?")
        log.info("[%d/%d] %s → %s", i, len(rows), src, dst)

        result = {
            "row": i,
            "src_mail": src,
            "dst_mail": dst,
            "status": "",
            "migration_id": "",
            "error": "",
        }

        if args.dry_run:
            payload = build_migration_payload(row)
            result["status"] = "dry-run"
            result["error"] = json.dumps(payload, ensure_ascii=False)
            log.info("  [DRY-RUN] payload: %s", json.dumps(payload))
        else:
            try:
                payload = build_migration_payload(row)
                resp = client.create_migration(payload)
                migration_id = resp.get("MigrationUniqueId", "")
                log.info("  Created migration ID: %s", migration_id)
                result["status"] = "created"
                result["migration_id"] = migration_id
                ok += 1
            except (RuntimeError, KeyError, ValueError) as e:
                log.error("  Failed: %s", e)
                result["status"] = "error"
                result["error"] = str(e)
                err += 1

        results.append(result)

        if i < len(rows) and args.delay > 0:
            time.sleep(args.delay)

    write_results(results)
    if not args.dry_run:
        log.info("Done: %d created, %d failed (total: %d)", ok, err, len(rows))


def main() -> None:
    load_dotenv()

    parser = argparse.ArgumentParser(
        description="Bulk-create OVH Mail Migrator migrations from a CSV file."
    )
    parser.add_argument(
        "--project-id",
        default=os.getenv("OMM_PROJECT_ID"),
        help="OMM project ID (or set OMM_PROJECT_ID env var)",
    )
    parser.add_argument(
        "--password",
        default=os.getenv("OMM_PASSWORD"),
        help="OMM project password (or set OMM_PASSWORD env var)",
    )

    sub = parser.add_subparsers(dest="command")

    # migrate command
    p_migrate = sub.add_parser("migrate", help="Create migrations from a CSV file")
    p_migrate.add_argument("csv", help="Path to the CSV file")
    p_migrate.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse CSV and show payloads without calling the API",
    )
    p_migrate.add_argument(
        "--delay",
        type=float,
        default=0.5,
        metavar="SECONDS",
        help="Delay between API calls (default: 0.5s)",
    )

    # providers command
    sub.add_parser("providers", help="List available source/destination providers")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(0)

    if not args.project_id or not args.password:
        parser.error(
            "OMM_PROJECT_ID and OMM_PASSWORD must be set (via .env or --project-id/--password)"
        )

    client = OMMClient(args.project_id, args.password)

    if args.command == "providers":
        client.login()
        cmd_list_providers(client)
    elif args.command == "migrate":
        if not args.dry_run:
            client.login()
        cmd_migrate(client, args)


if __name__ == "__main__":
    main()
