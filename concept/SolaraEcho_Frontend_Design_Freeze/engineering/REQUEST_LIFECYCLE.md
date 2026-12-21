# Request lifecycle

Manual default. Live debounce 400ms initial default. Snapshot scenario and revision at submit; unique request ID; abort superseded request where possible. Accept only latest request matching current revision. Edits mark result stale immediately. Timeout and bounded transient retries configurable; proposed 10s timeout, one retry, no validation retries; confirm against service limits. Cancel on unmount. Preserve inputs and explicit retry. Never replace backend result with local preview. Test A/B response reorder and aborted requests.
