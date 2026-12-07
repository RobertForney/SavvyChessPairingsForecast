# Run multiple independent sections with Python

`scripts/director_run.py` groups independent managed sections in one local run file. Each section retains its own roster, procedure, pairing numbers, draft, issued boards, results, round count and audit history. Sections can be at different rounds, use different procedures, or finish on different days. Adding a section works while another is in progress and after every existing section has completed. Completion is recalculated from the sections currently present.

The browser server still manages one section per workspace. The multi-section run file belongs to this Python command, and must not be passed as the server's `--state-file`. A section can be exported as its own managed-event backup for the existing browser workflow.

Use a maintained Python release and select the interpreter explicitly. The examples use the installed Python 3.13 launcher on this Windows workspace; with a project virtual environment, use its `python` executable instead. No additional packages are required. Python 3.9 is unsupported by the application. The latest stable release should be validated with the project's test suite when setting up a new development environment.

## Create a run and add sections

```powershell
py -3.13 scripts/director_run.py --run .local/texas-thanksgiving/run.json init --name "Texas Thanksgiving Classic 2026 - practice"
```

To retain an existing local section, add its managed-event backup or single-section server state. Its draft and issued history are preserved. Section keys are stable names chosen for this run; they are separate from the publisher's numeric section indices.

```powershell
py -3.13 scripts/director_run.py --run .local/texas-thanksgiving/run.json add --key open --backup .local/walkthroughs/wSL1pf8EQkdK/section-3/practice-state.json
```

To create U1300 from the public registration page:

```powershell
py -3.13 scripts/director_run.py --run .local/texas-thanksgiving/run.json add --key u1300 --url "https://www.chessroster.com/tournaments/wSL1pf8EQkdK/reports?section=2&reportType=registration" --rounds 7 --profile us-chess --first-color W --acknowledge-engine-limits --practice --assumption "Practice choices: seven rounds, top seed White, no acceleration; official setup unconfirmed."
```

`--rounds`, `--profile` and `--first-color` are explicit operator choices. Registration reports alone do not confirm them. Read [the US Chess engine's scope](us-chess-algorithm.md) before using `--acknowledge-engine-limits`. Omitting it prevents issuance for that procedure. Unrated registration entries remain rated zero until a reviewed pairing rating is supplied; the section label is not used to invent eligibility or assigned ratings.

For a previously captured ChessRoster HTML page, replace `--url` with `--registration-file path/to/reports.html --source-url "https://www.chessroster.com/tournaments/wSL1pf8EQkdK/reports?section=2&reportType=registration"`. The importer reads the selected section from the embedded public report, even if the capture was originally opened on a different section of that same event. Generic supported CSV/TSV roster files can also be supplied with `--registration-file`.

Registration imports reject history and standings points. Published pairings are never substituted for a fresh local draft. An imported section backup is a separate path that intentionally retains existing managed history.

## Draft and review together

```powershell
py -3.13 scripts/director_run.py --run .local/texas-thanksgiving/run.json draft --all
py -3.13 scripts/director_run.py --run .local/texas-thanksgiving/run.json status
py -3.13 scripts/director_run.py --run .local/texas-thanksgiving/run.json export --key open --output .local/texas-thanksgiving/open
py -3.13 scripts/director_run.py --run .local/texas-thanksgiving/run.json export --key u1300 --output .local/texas-thanksgiving/u1300
```

`draft --all` prepares eligible sections that have no draft, without changing existing drafts, issued rounds or completed sections. Every target is staged before one save; if a target fails its issuance checks, none of the newly staged drafts are saved. `draft --key u1300` explicitly regenerates that section's unissued draft. Exported draft CSVs show boards and byes; `status` supplies the exact draft ID to review and issue.

## Issue and enter a section's results

```powershell
py -3.13 scripts/director_run.py --run .local/texas-thanksgiving/run.json issue --key u1300 --draft-id REVIEWED_DRAFT_ID
py -3.13 scripts/director_run.py --run .local/texas-thanksgiving/run.json export --key u1300 --output .local/texas-thanksgiving/u1300
```

Issuing fixes that section's boards. The export prints the path of a new result template tied to the run, section key, event identity, round, issued snapshot and both players on every board. Fill only its `result` cells, using these codes from White's perspective:

| Code | Outcome |
| --- | --- |
| `W` | White wins |
| `D` | Draw |
| `L` | Black wins |
| `FORFEIT_WIN` | White wins by forfeit |
| `FORFEIT_LOSS` | Black wins by forfeit |
| `DOUBLE_FORFEIT` | Both forfeit |
| blank | Preserve any previously saved result; leave an unentered board pending |
| `PENDING` | Explicitly clear an entered result |

```powershell
py -3.13 scripts/director_run.py --run .local/texas-thanksgiving/run.json results --key u1300 --file PATH_PRINTED_BY_EXPORT
py -3.13 scripts/director_run.py --run .local/texas-thanksgiving/run.json close --key u1300 --round 1
```

Partial saves are allowed. Closure requires every issued board's result. Requested and allocated byes retain their stored awards. A wrong-section or stale pairing sheet is rejected. Results for real published encounters must never be entered for different locally generated opponents. Practice outcomes should be labeled synthetic in their enclosing practice event.

Open can remain at round one while U1300 advances to round two. The same `add` command can add another section after the run is complete; no previous section is reopened or recalculated. A duplicate key or duplicate managed event identity is rejected instead of replacing an existing section.

## Save and recover

Every successful mutation validates all sections, saves a revision backup beside the run file, and replaces the run file atomically. A lock prevents two command processes from overwriting each other's changes. Commands fail promptly on a held lock. After a crashed process, verify that it has stopped before removing the named stale lock. Read-only status sees the last complete file.

Keep the run file and its `.backups` directory. Section exports include ordinary managed-event backups. For recovery, select a known revision backup under a new run filename, inspect it with `status`, and continue from that filename; retain the original for review. These local files do not publish pairings or submit rating reports.

## Verify

```powershell
py -3.13 -B -m unittest discover -s tests -p "test_director_run*.py"
```

The tests exercise cross-section isolation, adding after completion, immutable issued rounds, batch failure without partial saves, stale/wrong-section result rejection, restart persistence and lock collisions.
