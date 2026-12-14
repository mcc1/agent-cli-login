# AGENTS.md — agent-cli-login

Keep several Claude Code / Codex CLI accounts logged in on one machine (`bin/agent-cli-login`,
Python 3 standard library only). Each account = a CLI kind (`claude` or `codex`) + its own config
dir + a shell command (alias) the user chooses. The tool writes the aliases, shows how long each
login has left, backs up the credential file before every logout/login, warns when the wrong
account landed in a dir, and keeps a `claude setup-token` token per account for headless runs.

Why: a Claude subscription login has a hard end (refresh token expiry, some weeks after login,
not renewable); after it the CLI is logged out until a person logs in again in a browser.

## Set up your own accounts

Without a config there are two accounts, `claude` and `codex` (the plain CLIs, default dirs).
Add more with your own names; `--command` is the alias you will type (default: the name):

```
agent-cli-login add work   --kind claude --dir ~/.claude-work --command claude-work --expect-plan team
agent-cli-login add side   --kind codex  --dir ~/.codex-side  --command codex-side
agent-cli-login add claude --kind claude --update --label personal --expect-plan max
agent-cli-login accounts                       # names, commands, dirs
```

`add` creates the dir (mode 700), writes `~/.config/agent-cli-login/aliases.sh`, and adds one
`source` line to `~/.zshrc` (zsh) or `~/.bashrc` once, after backing the rc up (`--rc FILE`
for another file, `--no-rc` to wire it yourself). Aliases work in interactive shells only:
scripts, services and agent tool shells keep the plain CLI. To give the plain name (`codex`)
to another dir, first move the default account to another command
(`add codex --kind codex --update --command codex-main`).

## Daily use

```
agent-cli-login status [--live]          # state, plan, hard end, days left, hashed identity
agent-cli-login check --warn-days 3      # exit 0 OK, 1 logged out, 2 ends soon (for a timer)
agent-cli-login relogin work             # back up, log out, browser login, verify the account
agent-cli-login login claude             # log in over the current login (no logged-out gap)
agent-cli-login restore work             # wrong account landed: put the backed-up file back
agent-cli-login token work               # claude setup-token -> tokens/ (mode 600)
agent-cli-login run work -- claude -p "..."    # run with the account's dir and stored token
agent-cli-login token side --access-token      # codex: hidden prompt -> codex login --with-access-token
```

Codex logins use device login (URL + code) by default; `--browser` uses the localhost callback.

## Rules for agents

- `status`, `check`, `accounts`, `backups`, `aliases --print` are read-only: run them freely.
- `login`, `relogin`, `token` need a person at a browser and a terminal; they refuse without a
  TTY. Tell the user the exact command; never try to drive a login yourself.
- `add`, `remove`, `logout`, `restore` change the user's setup: only when the user asks.
  Backups go to `~/.config/agent-cli-login/backups/` (mode 600); deleting them is the user's call.
- Never print, copy or log a token or a credential file's content; output shows identities only
  as 8-char sha256 hashes.
- `token NAME --api-key` switches Codex to metered API billing: only on the user's explicit ask.

Self-check after a change: `cd agent-cli-login && python3 -m unittest discover -s tests` -> `OK`.
