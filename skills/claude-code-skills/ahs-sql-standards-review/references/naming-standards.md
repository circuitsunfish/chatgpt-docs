# Naming Standards (AHS SQL Server Environment Standards v4.0, §7.1)

Exceptions are case-by-case for legacy systems (§7.1 intro) — otherwise no-exception enforcement.

## General rules (§7.1.1) — apply to every object name
1. **Acronyms uppercase** (AHS, CIO, DAIL, DCF, DVHA, DMH, DOC, VDH, SSN, CDC, etc.), preceded/followed by underscores unless at the start/end of the name. Exceptions: schema names, Windows service account names.
2. **Singular nouns** — `CustomerAddress` not `CustomerAddresses`.
3. **No spaces** anywhere — object names, files, folders.
4. **Hyphens** only for real-life entity names (e.g. a login `mary-jo.jones`).
5. **Underscores** only when needed for clarity around acronyms (`Collect_SQL_JobActivity`).
6. **No special characters** (`$ # !` etc.).
7. **No abbreviations** — spoken, descriptive names (`FirstName` not `FName`). Exception: interoperable components with name-length limits.
8. **Pascal case** throughout (`ThisIsPascalCase`).
9. **Common prefixes** for objects in the same class, so they sort together; cascade prefixes for hierarchical groupings (e.g. `FatherCity`, `FatherState`, `MotherCity`, `MotherState`).
10. **Observe case sensitivity** even though SQL Server is forgiving — important for non-Microsoft interop.
11. **No reserved keywords** (database, select, insert, etc.) as names. Exception: Global Administration inventory construct.
12. **Never fully-qualify** `Server.Database.Schema.Object` in object names or code references — omit server/database so code survives a restore to a different server/database.

## SQL Server names (§7.1.2)
Format (10 chars): `AHS` + `SQL` + purpose(`D`=OLTP, `W`=OLAP, `I`=integration, `A`=analysis, `R`=reporting, `M`=master data) + `NN` (01-99) + env(`D`/`T`/`P`).
Example: `AHSSQLD01D`.

## Power BI Data Gateway server names (§7.1.3)
`AHS` + `PBI` + `GW` + env(`T`/`P` only — no dev). Example: `AHSPBIGWP`.

## Windows service accounts (§7.1.4-7.1.5)
Server-centric: `ahs.sql.` + purpose(`d`,`g`,`i`,`a`,`r`,`m`) + `NN` + env(`d`/`t`/`p`), e.g. `ahs.sql.d01d`.
Application-centric (uses underscores, not dots, because schemas derive from the namespace): `ahs_sql_[product]_[programdomain]`, e.g. `ahs_sql_gis_epht`.

## Security group names (§7.1.6-7.1.8)
- Server admin: `SQL_Admins_[SERVERNAME]`, `SQL_Managers_...`, `SQL_Stewards_...`, `SQL_SSIS_Admins_...`, `SQL_SSAS_Admins_...`, `SQL_SSRS_ContentManagers_...`
- PBI gateway admin: `PBI_Admins_[SERVERNAME]`
- Database role: `SQL_[DatabaseRole|SchemaName]_[SERVERNAME]_[DatabaseName]`, e.g. `SQL_DB_Owners_AHSSQLD02D_dbSPHINX`

## SQL login names (§7.1.9)
`[DatabaseName]_[Role|Function]`. Allowed functions: `DBO`, `SSIS`, `SSAS`, `SSRS`, `BO`. Roles are free-form app-centric (User, Admin, Reader). Example: `dbGlobalAdmin_DBO`, `CRS_User`.

## User-defined server roles (§7.1.10)
`ga_[rolename]`, e.g. `ga_sysmanager`.

## Database / warehouse names (§7.1.11)
- AHS-developed DB: `db` prefix lowercase, e.g. `dbDatabaseName`.
- AHS-developed warehouse: `wh` prefix lowercase, e.g. `whWarehouseName`.
- Same name across dev/test/prod.
- Vendor DB/warehouse: product name or short acronym.
- Prod copies on dev/test servers: `_PROD` suffix, e.g. `dbSPHINX_PROD`.

## Schema names (§7.1.12)
Non-dbo schemas: short, single, lowercase word/acronym (`core`, `diagnostic`, `stage`, `vr`).

## Table / view names (§7.1.13)
- **OLTP**: name must clearly be an Entity (`Person`), Act/Event (`Appointment`), Relationship (`PersonAppointment`), or attribute/code lookup (`CodeValue`).
- **OLAP**: `F_` fact, `D_` dimension, `J_` junk dimension, `S_` staging, followed by a meaningful name, e.g. `F_Service`, `D_Person`, `J_Ethnicity`, `S_PersonSearch`.

## Column names (§7.1.14)
- No table-name prefix repetition (`FirstName` not `PersonFirstName` inside `Person`).
- No embedded data type in the name.
- No `PK`/`FK`/`PFK` prefixes.
- FK columns must be named identically to the PK column they reference.
- Suffixes (lowercase, mandatory):
  - `_uid` — identity-property column (never used for SRT/lookup codes — use actual codes instead, for portability)
  - `_id` — identifier column without the identity property
  - `_seq` — sequence column
  - `_cd` — SRT/lookup code column

## Index names (§7.1.15)
`[TT]_[TableViewName]_[ColumnName]` where TT = `PK` (clustered PK), `UX` (unique non-clustered), `IX` (non-unique non-clustered). Example: `PK_Person_Person_uid`, `IX_Service_ProviderNameServiceArea`.

## Stored procedure / UDF / trigger / SSIS / job names (§7.1.16)
- If the routine touches one table, use that table's name (`GetPerson`, `InsertAddress`). If multiple, use a clear composite name (`InsertPersonEducation`).
- **Must start with a verb** from the approved prefix table (partial list — see PDF Figure 1 for the full 30+ entry table):
  `Activate, Alter, Audit, Backout, Backup, Calculate, Check, Concatenate, Configure, Consume, Convert, Copy, Create, Delete, Disable, Drop, Enable, Expire, Export, Extract, Get, Grant, Import, Index, Insert, Load, Merge, Move, Pad, Parse, Raise, Revoke, Shrink, Split, Synchronize, Transform, Truncate, Update, Validate, Zip`.
  **NEVER**: `proc`/`proc_`, `sp`/`sp_`, `usp`/`usp_`, `xp`/`xp_` as a prefix.
- **SSIS packages & jobs only**: Agency/Department acronym goes directly after the verb: `AHS, AHSCO, DAIL, DCF, DMH, DOC, DVHA, VDH`. Example: `Load_AHS_Payroll`, `Export_DOC_MonthlyInmateSubmission`.
- **Reporting stored procedures**: `Get...` + `_rpt` suffix, e.g. `GetServiceSummary_rpt`. Optionally housed in a `report` schema.
- **Routine versioning**: side-by-side backwards-compatible versions get `_vN` suffix, e.g. `GetPerson` and `GetPerson_v2`.

## Parameter / variable names (§7.1.17)
If mapped 1:1 to a column, use the column's name (`@FirstName`). Otherwise, highly descriptive. Never let a parameter's programmatically-morphed value make its name a misnomer — create a separate parameter/variable instead.

## Constraint / key names (§7.1.18-7.1.19)
- Constraints: `CK_` (check), `DF_` (default) + column name(s).
- Keys: `PK_` (primary), `FK_` (foreign) + column name(s).

## Application / database role names (§7.1.20)
App short name/acronym alone if only one role; else acronym + descriptive suffix, e.g. `EBRS_Administrator`, `MMIS_CaseViewer`.

## Source file version names (§7.1.21)
`[ObjectName][_vN.N].sql`. Original file has no suffix (assumed v1.0): `GetMyData.sql` → `GetMyData_v1.1.sql` → ... → `GetMyData_v2.0.sql`. All versions must live under source control or the AHS script library.

## Data Services document version names (§7.1.22)
`[ProjectName_][UseCase/TaskName]_[DocumentAcronym][_vN.N].docx`.
