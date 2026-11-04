# The MCP boundary (`samt mcp`, `server.py`)

The same pipeline served to a chat model over local stdio. The chat model
narrates verdicts; it never issues them — every verdict in every tool result is
the verifier's, copied into result models built on the `--json` contract.
Four rules keep the boundary the CLI's:

- **`--run-tests` is a launch flag.** It is read from the `samt mcp` command
  line — or from the project's `samt setup` answer, read once at the same
  moment — and captured when the server is built. No tool has a parameter for
  it; no chat message, client `env` block, environment variable or file in the
  project can turn command execution on. Relaunch to change it.
- **`check_claim` passes the proposer's admission gate** (`admit_claim`, the
  per-claim gate `parse_proposal` uses) before the verifier: the chat model
  is a model. That keeps command grounding
  (layer 4) and keeps `contains` from becoming a yes/no probe over any file's
  bytes — a `.env` included.
- **One project, resolved at launch.** No tool takes a project path; evidence
  paths are confined by the verifier as always.
- **`report` is an automatic action.** A chat model asking is not a person
  typing, and stdio has no terminal: `report` asks `ledger.permit` with
  `terminal=False` in every mode (protection 8), read fresh per call so a
  `samt pause` typed elsewhere lands on the next ask — Manual and Balanced
  refuse with the reason, Automatic runs under its limit.
- **The key never crosses.** It is read only by `proposer.make_client` inside
  `report`; no result model can carry it; errors reaching the client are the
  CLI's messages, and unexpected exceptions reach it as nothing but "Error
  executing tool". No tool writes; stdout is the protocol, logging is stderr.

`cli.py`, `server.py`, `watch.py` and `chat.py` are the modules allowed to
see every stage. `server.py` is the only module that imports the MCP SDK, and
`cli.py` loads it lazily, so `samt check` never does. `chat.py` reaches the
provider only through `proposer.complete`, so `proposer.py` stays the one
module that imports the LLM SDK.
