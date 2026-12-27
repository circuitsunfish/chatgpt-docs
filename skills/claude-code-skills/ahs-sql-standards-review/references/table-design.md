# Table/View/Routine Design Standards (§7.3.1-7.3.6, §7.3.8-7.3.10)

Exceptions are case-by-case for legacy systems (§7.3 intro) — otherwise no-exception enforcement.

## General data standards (§7.3.1) — spot-check these against the script's intent
- Data retention never exceeds Federal/State statute or program need; archive when operational relevance expires.
- OLTP = normalized; OLAP = denormalized fact/dimension.
- PK/FK constraints enforced physically.
- Data types fit (not exceed) the real scope of the data.
- No SQL embedded in applications/reports/middleware.
- Stored procedures maintain all OLTP data access; stored procedures serve all reports.
- Stored procedures are always called in the same order across callers (deadlock avoidance).
- Views serve all OLAP ad hoc query access.
- Empty/whitespace strings never stored.
- Queries are sargable; set-based over cursor-based.
- OLAP data is read-only.
- No hardcoding.
- Role-based, least-privilege access only.
- Regular backups, index/stat maintenance, integrity checks.
- ETL runs off-peak.
- No app-side looping that the SQL engine could do set-based.
- No duplicate datasets maintained across multiple databases.
- Separate, isolated, parallel dev/test/prod platforms.

## Database normalization (§7.3.2)
OLTP tables must hit **3NF** minimum:
1. No duplicate columns in the same table
2. No NULLs
3. Separate tables per group of related data, each with a unique PK
4. Subsets of data applying to multiple rows moved to their own table
5. Relationships enforced via FK constraints
6. No columns independent of the PK
7. No multi-valued dependencies

Mnemonic: *"Every non-key attribute must provide a fact about the key, the whole key, and nothing but the key."*

## Table design (§7.3.3)
- **Column data types** (§7.3.3.1): fit, don't exceed — `TINYINT` not `INT`/`BIGINT` for small ranges, `VARCHAR(10)` not `VARCHAR(50)`/`VARCHAR(MAX)` for short text. Call this out explicitly in a Database Architecture Document at design time.
- **Primary keys** (§7.3.3.2): every table has one, in the first ordinal position (no non-key columns interleaved before/among key columns). Exception: user-defined table types where data isn't persisted and no natural key exists (identity columns don't work there either).
- **Foreign keys** (§7.3.3.3): enforced as physical constraints, not just logical/documented relationships.
- **Insert/Last Update columns** (§7.3.3.4): every AHS-developed table has these four non-NULLable columns:

  | Column | Type | Default |
  |---|---|---|
  | `InsertUser` | `VARCHAR(50)` | `SUSER_SNAME()` |
  | `InsertDate` | `DATETIME` | `GETDATE()` |
  | `LastUpdateUser` | `VARCHAR(50)` | `SUSER_SNAME()` via UPDATE trigger |
  | `LastUpdateDate` | `DATETIME` | `GETDATE()` via UPDATE trigger |

  `LastUpdate*` columns (and trigger) may be omitted only when a documented business rule prohibits ever updating that table (rare) — DBA makes the final call.

- **Table trigger design** (§7.3.3.5):
  - Never on OLAP tables.
  - Use the AHS table trigger template.
  - **Max 3 triggers per table.**
  - History triggers fire last (`sp_settriggerorder`, used cautiously).
  - The first/only trigger's first statement after signature+header must be:
    ```sql
    IF NOT EXISTS (SELECT 1 FROM deleted)
        AND NOT EXISTS (SELECT 1 FROM inserted) RETURN;
    ```
  - **Last Update trigger**: required on all AHS OLTP tables to maintain `LastUpdateUser`/`LastUpdateDate`, named `Update[TableName]LastUpdate`.
- **Indexes** (§7.3.3.6): beyond the PK index, add covering indexes based on actual `WHERE`-clause usage; reassess as query patterns evolve.

## View design (§7.3.4)
A view's `SELECT` must reference only tables, never other views (no cascading/joining views). Be cautious with data type conversions / complex calculations inside views — if heavy conversion is needed, question whether the base table's data types are even correct.

## Stored procedure / UDF design (§7.3.5)
- "Core procedures": one INSERT/GET/UPDATE/DELETE proc per user table where applicable.
- Business-process-specific procs/UDFs may marshal multiple core procedures to reduce app↔DB round trips.
- Dynamic SQL avoided unless necessary (see code-style.md §7.3.7.11).
- **Input parameter checking** (§7.3.5.1): every input parameter mapped to a non-NULLable column is proactively checked for existence/validity (reduces SQL injection surface). Empty/whitespace strings throw 50001/50002; 50003 for other failure scenarios.

## SQL/Database Mail (§7.3.6)
- Recipient must be a distribution group, even for a single person.
- From address: `DoNotReply@vermont.gov`.
- SMTP server: `relay.vermont.gov`.
- If the subject line is controllable, format: `[ENVIRONMENT] [SERVERNAME] [RoutineName]`, e.g. `PRODUCTION AHSSQLD07P CalculateServiceCost`.

## ETL design (§7.3.8) — when reviewing SSIS/.NET ETL scripts
- Minimal SQL Server resource use, max code reuse; no performance impact on neighbors/network.
- Built only in AHS-supported tooling (SSIS, .NET executables).
- All connection points (source/dest DBs, SMTP, file/FTP servers) externalized to config — never requires a recompile to re-point.
- Runs end-to-end, isolated, in dev/test/prod independently.
- **Pre-runtime**: poll for data existence first; don't run against nothing. Staging tables truncated (not deleted) before load; PK/FK temporarily disabled/dropped if needed for truncation speed.
- **During runtime**: set-based transforms only; OLAP aggregations/calculations happen here, pre-computed; PK/FK may be temporarily disabled for load performance; all data validated (SRT codes, length, format); anomalies logged, not thrown as SQL errors — bad records get skipped, not fatal.
- **Post-runtime**: staging truncated again; PK/FK re-enabled/recreated; source flat files moved to an environment-specific archive folder with `SourceFileName_yyyy-mm-dd_hh-mm-ss.[ext]` stamp; logs use the same stamp format; notifications sent if applicable.

## SSIS package standards (§7.3.9-7.3.10)
- Built from the approved AHS SSIS Package Template (via BIDS).
- All connection strings and email To/From/CC/BCC/Subject/Message externalized to `.dtsConfig` XML — except non-trusted connection strings (username/password), which go in a package-level variable, not the config file.
- Config files live in `C:\SSIS-Config\[AHS|AHSCO|DAIL|DCF|DMH|DOC|DVHA|VDH]\...` mirroring the package's install folder.
- Package-level email event required to catch all package errors (pre-wired in the template).
- Installed under the SSIS server's department folder (`SSIS_Packages\[Dept]\...`); sub-folder per use case/task when multiple packages share an objective.

## SSRS report standards (§7.3.1 duplicate heading in source / report install-config)
- Installed under the department's folder on the report server; sub-folder per use case/task when needed.
- Data source name == target database name; data source lives in the same folder as the report (one folder per report).

## Database Audit standard (§7.4)
- DBA-created constructs only.
- Results land in `\\ahs\ahssoft\Backup\SQL\_AUDIT\[Server]\[Database]\` ("target directory"); retained ≤ 1 year (prefer less); ideally surfaced in-app for program managers.
- Results older than 1 year get zipped to `\\ahs\ahssoft\Backup\SQL\_Archives\_AUDIT\[Server]\[Database]\` ("archive directory"); retained only to the statutory limit, then deleted.
- Each audit needs an accompanying maintenance routine (e.g. SSIS package) to manage both directories.
- Audit and maintenance-routine names follow the standard naming rules (see naming-standards.md).
