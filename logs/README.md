# Local runtime records

The planning desk creates these files on startup or when it publishes a draft.

| File | What it contains |
|---|---|
| `ai-usage.sqlite3` | One row per attempted model call. It records the scenario, run, day, prompt, attempt, model, latency, outcome and reported token counts. Administration can export the rows and price them with the configured rates. |
| `planner-state.json` | Local briefing signature and parsed inbox facts used to resume planning within the same simulator run. This can include message text. |

These files are ignored by Git. Use the published [evaluation evidence](../eval/results/) when sharing the project. Keep raw runtime files and `.env` private. Set `KENARI_USAGE_DB` and `KENARI_JOURNAL` to separate paths when running separate desks. Relative paths resolve from `factory-sim`.

If the default files are absent and a previous installation has `.kenari-usage.sqlite3` or `.kenari-state.json` in the project root, the desk copies them on its first start using the new paths. The originals remain as backups. Stop the old desk before starting the updated desk so all prior calls are included in the copy.
