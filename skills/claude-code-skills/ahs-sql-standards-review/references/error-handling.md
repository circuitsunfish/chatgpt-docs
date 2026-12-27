# SQL Error Handling Standard (§7.3.7.14, Appendix §8.1)

## Core rules
- Every raised error has **severity ≥ 16** (severities below 16 are invisible to .NET application layers).
- All SQL code goes inside **TRY/CATCH**. The `CATCH` block traps the error and writes it via `dbGlobalAdmin.dbo.RaiseError` (which logs to `dbGlobalAdmin.dbo.ErrorLog` on the respective server).
- Proactively check every line of code that *could* fail (even remotely) and raise an AHS-defined error instead of letting SQL Server throw its own.
- Empty strings and whitespace-only strings must never be persisted — throw `50001`/`50002`.
- `50003` is for other specific data-processing failure scenarios.
- **UDFs cannot use `RAISERROR`.** They must `RETURN(NULL)` on any failure/business-rule violation — always check inputs/business rules and return NULL rather than letting SQL Server error.
- Do not put a `RETURN()` statement directly after a `RAISERROR` call.
- AHS-defined error message parameters are text-based — cast non-string values (e.g. `CAST(@MyID_uid AS VARCHAR(10))`) before passing them to `RAISERROR`.

## Parameter-checking pattern (stored procedures)
Declare parameters with `= NULL` defaults so SQL Server doesn't throw its own error first, then check:
```sql
CREATE PROCEDURE dbo.GetMyData
    @MyID_uid INT = NULL
AS
-- Verify @MyID_uid is sent
IF ((@MyID_uid IS NULL) OR (@MyID_uid = 0))
    RAISERROR(50001, 16, 1, 'GetMyData', '@MyID_uid') WITH SETERROR, LOG;

-- Verify @MyID_uid is valid
IF (NOT EXISTS(SELECT 1 FROM dbo.MyData WHERE MyID_uid = @MyID_uid))
BEGIN
    DECLARE @InvalidParameter VARCHAR(10);
    SELECT @InvalidParameter = CAST(@MyID_uid AS VARCHAR(10));
    RAISERROR(50002, 16, 1, 'GetMyData', '@MyID_uid', @InvalidParameter) WITH SETERROR, LOG;
END

SELECT MyData1, MyData2, MyData3
FROM   dbo.MyData
WHERE  MyID_uid = @MyID_uid;
RETURN(0); -- Return success
GO
```

## UDF error pattern
```sql
CREATE FUNCTION CalculateAddTwo (@NumberToAdd INT)
RETURNS INT
AS
BEGIN
    -- Data rule (input must be greater than 100)
    IF NOT @NumberToAdd > 100 RETURN(NULL);
    RETURN(@NumberToAdd + 2);
END
GO
```

## AHS-defined error numbers (Appendix §8.1 / Figure 11)

| # | Object type | Params | Usage |
|---|---|---|---|
| 50001 | Stored Procedure | `[ProcName], [@Param]` | Required input parameter not supplied |
| 50002 | Stored Procedure | `[ProcName], [@Param], [Value]` | Input parameter value invalid |
| 50003 | Stored Procedure | `[ProcName], [ErrorText]` | Any other proc error (ErrorText = full sentence) |
| 50004 | SSIS Package | `[PackageName], [StepName], [ErrorText]` | T-SQL step error |
| 50005 | Job | `[JobName], [StepName], [ErrorText]` | Job step error |
| 50006 | Table Trigger | `[TriggerName], [TableName], [ErrorText]` | Table trigger error |
| 50007 | Database Trigger | `[TriggerName], [DatabaseName], [ErrorText]` | Database trigger error |
| 50008 | Server Trigger | `[TriggerName], [ServerName], [ErrorText]` | Server trigger error |
| 50009 | Stand-Alone Script | `[ScriptName], [ErrorText]` | Stand-alone script error |
| 50010 | `dbGlobalAdmin.dbo.RaiseError` | `[OutputMessage]` | Parent error generated inside the RaiseError proc itself |
| N/A | UDF | — | Always `RETURN(NULL)`; RAISERROR is unusable in UDFs |

All calls use the pattern `RAISERROR(NNNNN, 16, 1, 'param1', 'param2', ...) WITH SETERROR, LOG;` with parameters in the exact order listed above for that error number.

## Review checklist
- [ ] TRY/CATCH wraps the body
- [ ] CATCH calls `dbGlobalAdmin.dbo.RaiseError`
- [ ] Every raised error ≥ severity 16
- [ ] Required-parameter checks use 50001 with the right param order
- [ ] Parameter-validity checks use 50002 with the right param order
- [ ] Catch-all business errors use 50003 (or the object-type-specific number: 50004-50009) with a complete sentence in ErrorText
- [ ] UDFs never call RAISERROR — only `RETURN(NULL)`
- [ ] No empty-string/whitespace-only values written to any table without a 50001/50002 guard
- [ ] No bare `RETURN()` immediately following a `RAISERROR` call
