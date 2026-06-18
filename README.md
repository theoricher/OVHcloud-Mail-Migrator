# OVH Mail Migrator - CSV Automation

Python script to bulk-create email migrations via the [OVH Mail Migrator API](https://api.omm.ovhcloud.com/swagger/index.html).

## Requirements

- Python 3.12+
- An OMM project created at [api.omm.ovhcloud.com](https://api.omm.ovhcloud.com/swagger/index.html) (`POST /v3/Auth/Register`)

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Configuration

```bash
cp .env.example .env
```

Fill in your credentials in `.env`:

```env
OMM_PROJECT_ID=your_project_id
OMM_PASSWORD=your_password
```

## Usage

### 1. Prepare the CSV

Copy the template and fill in the accounts to migrate:

```bash
cp migrations.csv.example migrations.csv
```

#### CSV columns

| Column | Required | Description |
|---|---|---|
| `src_type` | ✓ | Source server type (`Imap`, `Exchange`, `Zimbra`, `Office365`…) |
| `src_url` | - | Source server URL (leave empty for auto based on provider) |
| `src_mail` | ✓ | Source email address |
| `src_admin` | - | Admin email (Exchange/Office365 only) |
| `src_password` | ✓ | Source account password |
| `dst_type` | ✓ | Destination server type |
| `dst_url` | - | Destination server URL |
| `dst_mail` | ✓ | Destination email address |
| `dst_admin` | - | Destination admin email |
| `dst_password` | ✓ | Destination account password |
| `planned_date` | - | Scheduled date in ISO 8601 format e.g. `2025-02-01T06:00:00` (empty = immediate) |
| `migrate_mail` | - | Migrate emails (default: `true`) |
| `migrate_contacts` | - | Migrate contacts (default: `true`) |
| `migrate_calendar` | - | Migrate calendar (default: `true`) |
| `migrate_tasks` | - | Migrate tasks (default: `false`) |
| `migrate_rules` | - | Migrate inbox rules (default: `false`) |
| `migrate_oof` | - | Migrate out-of-office settings (default: `false`) |

Lines starting with `#` are ignored.

### 2. Dry run (no API calls)

```bash
python migrate.py migrate migrations.csv --dry-run
```

### 3. Run the migrations

```bash
python migrate.py migrate migrations.csv
```

A 0.5s delay is applied between each API call. To change it:

```bash
python migrate.py migrate migrations.csv --delay 1.0
```

### 4. Check results

A `migration_results.csv` file is generated after execution:

| Field | Description |
|---|---|
| `row` | Row number in the source CSV |
| `src_mail` / `dst_mail` | Source and destination accounts |
| `status` | `created`, `error`, or `dry-run` |
| `migration_id` | OMM unique migration ID |
| `error` | Error message if applicable |

## Available commands

```bash
# List all available server types
python migrate.py providers

# General help
python migrate.py --help
python migrate.py migrate --help
```

## Supported server types

| Type | Description |
|---|---|
| `Imap` | Generic IMAP server |
| `Exchange` | Microsoft Exchange |
| `ExchangeImpersonation` | Exchange with admin impersonation |
| `Office365` | Microsoft 365 |
| `Zimbra` | Zimbra (e.g. OVH Mail Pro) |
| `Bluemind` | BlueMind |
| `Pop` | POP3 server |
| `Roundcube` | Roundcube Webmail |

Full list: `python migrate.py providers`

## Project structure

```
OVHMailMigrator/
├── migrate.py              # Main script
├── migrations.csv          # Your migrations file
├── migrations.csv.example  # Commented CSV template
├── migration_results.csv   # Results generated after execution
├── requirements.txt
└── .env.example            # Credentials template
```
