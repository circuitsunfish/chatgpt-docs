# Code Header, Template & Formatting Standards (§7.3.7)

All SQL code must use the latest AHS SQL templates (AHS Data Services web portal). This file captures the shape of that template and the formatting rules a reviewer can check mechanically.

## Code headers (§7.3.7.1)
- Positioned **directly after** the object's signature — never before it.
- Must include (as a structured comment block):
  - Object-type banner + **Template version** (e.g. `Stored Procedure (Template version: 1.6)`)
  - `NAME:` — the object name
  - `SOURCE FILE:` — versioned filename, e.g. `GetPerson_v1.2.sql`
  - `REQUIRED PARAMETERS:` — list
  - `PURPOSE:` — plain description
  - `DATA TABLES:` — tables touched
  - `RETURN VALUES:` — e.g. `0 = Success`, `1 = Processing error occurred`
  - `ERROR NUMBERS:` — run-time range (21-50000) plus which AHS-defined numbers (50001/50002/50003/etc.) are thrown and why
  - `TEST SCRIPT:` — versioned test script filename
  - `CHANGE LOG` — table of `NAME | DATE | CONTROL# | ACTION`, delimited by `===...===` banner lines

Example skeleton:
```sql
CREATE PROCEDURE dbo.GetPerson
    @Person_uid AS BIGINT = NULL,
    @Role_cd    AS VARCHAR(20) = NULL,
    @DebugMode  AS BIT = 0 -- Do not delete.
AS
/***************************************************************************
                              Agency of Human Services
                         Stored Procedure (Template version: 1.6)
****************************************************************************
NAME:                   GetPerson
SOURCE FILE:            GetPerson_v1.2.sql
REQUIRED PARAMETERS:    @Person_uid
                        @Role_cd
PURPOSE:                Retrieves data from the Person table based on the
                        applicable role code.
DATA TABLES:            Person
                        Role
RETURN VALUES:          0 = Success
                        1 = Processing error occurred
ERROR NUMBERS:          21 - 50000 = Run-time error (SQL Server generated)
                        50001 = Required parameter not supplied error
                        50002 = Parameter invalid error
                        50003 = Data/Schema integrity error
TEST SCRIPT:            GetPersonTest_v1.2.sql
=========================== CHANGE LOG ====================================
NAME            DATE        CONTROL#    ACTION
=============================================================================
Kevin Stapleton 04/30/2004  9374        Created procedure.
=============================================================================
*/
```
- Change log entries must be **explicit, not vague** — name what was actually added/changed, not "updated procedure."
- Every edit to the object requires a new change log row, every time.

## Comments (§7.3.7.2)
- Add comments for clarity — assume someone else will debug this code.
- **BEGIN/END comment rule**: if the block between `BEGIN`/`END` spans more than 10 lines, or the structure is branched/nested with multiple `BEGIN`/`END` pairs, put a trailing comment right after each `END` naming the condition it closes, e.g.:
```sql
IF @MyVariable <> 0
BEGIN
    ...
END --@MyVariable <> 0
```

## Keywords, methods, data types (§7.3.7.3-7.3.7.4)
- SQL keywords/methods: **UPPERCASE** — `SELECT, INSERT, UPDATE, DELETE, FROM, WHERE, IS, IF, NOT, EXISTS, IN, NULL, AND, OR, CHARINDEX(), SUBSTRING(), DATEADD(), LEN(), RTRIM(), LTRIM()`, etc.
- Data types: **UPPERCASE** — `CHAR, VARCHAR, INT, TEXT, BIT, DATETIME`, etc.

## No SELECT * (§7.3.7.5)
Wild-card `*` is never allowed in a `SELECT`, even when every column is wanted — name them explicitly (performance).

## Formatting (§7.3.7.6)
- If a statement fits on one line without running off-screen, keep it on one line:
  `IF EXISTS (SELECT 1 FROM dbo.Customers)` — not split across multiple lines.
- If it doesn't fit, use line breaks + indentation + column alignment:
```sql
SELECT FirstName, MiddleName, LastName, Suffix,
       StreetAddress1, StreetAddress2, City, State, Zip
FROM   dbo.Person
WHERE  User_uid = @User_uid;
```
- Align multi-variable `DECLARE` blocks by type/column:
```sql
DECLARE @FirstName  VARCHAR(25),
        @MiddleName VARCHAR(25),
        @LastName   VARCHAR(25),
        @Age        TINYINT;
```
- Nested `IF`/routine calls get the same indentation treatment.

## Constants / soft-coding (§7.3.7.7)
- Declare and set constants at the top of the object.
- Soft-code (store in a codeset/config, reference via constant) anything that: (a) you don't control (vendor codesets), or (b) could plausibly change. Hard literals are only OK for values that will essentially never change (e.g. `"VT"`).

## Variable setting (§7.3.7.8)
- Use `SELECT` to set variables (performance gain), reserve `SET` for `UPDATE` statements against table columns.
```sql
SELECT @MyBitVariable = 0, @MyIntVariable = 1234567, @MyCharVariable = 'XYZ';
```
- SQL Server 2012+: inline `DECLARE ... = value` is preferred.

## IF EXISTS / IF NOT EXISTS (§7.3.7.9)
Always `SELECT 1` inside the exists-check, never a real column or `*`:
```sql
IF EXISTS (SELECT 1 FROM dbo.User WHERE UserName = @UserName)
```

## Cursors and WHILE loops (§7.3.7.10)
- Reserved **only** for calling external functions that can only run iteratively (e.g. a NameSearch® dedup call).
- Never used for ordinary DML — use set-based processing (SQL Server's engine is optimized for it).
- Parsing/splitting strings or arrays: use a tally table, not a cursor/WHILE loop.

## Dynamic SQL (§7.3.7.11)
- Only for DBA/diagnostic tasks (for-all-table/for-all-database operations) under normal circumstances.
- If used, must go through `sp_executesql` with the `@parameters` attribute — never string-concatenated literals — to preserve execution plan caching and avoid index avoidance.
```sql
EXEC sp_executesql @SQL, @Parameters, @IsQualified, @Amount, @Case_cd;
```

## Query sargability (§7.3.7.12)
To get index seeks instead of scans:
1. Covering indexes on predicate columns
2. No functions wrapping indexed columns in `WHERE`
3. No implicit data type conversion
4. Avoid `NOT` and `OR`
5. Prefer `=, <, >, <=, >=`
6. `BETWEEN` and `LIKE` are fine when used correctly

## Statement terminator (§7.3.7.13)
Every SQL statement ends with `;` (ANSI-compliant, faster parsing; Microsoft has signaled this becomes mandatory in a future release).

## SQL script library (§7.3.7.15)
When no source control is in place, scripts live under `Y:\AHS ALL SHARE\AHS IT DBA\SQL_ScriptLibrary`, split into `GeneralMaintenanceScripts\[Objective]\` or `ProjectScripts\[Project]\[UseCase/Task]\`. Scripts must be `.sql`, follow naming/versioning standards, and use the Stand-Alone Script template. DADs/DDPs referencing scripts should cite the file path(s).
