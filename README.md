# agent-cli-login

Keep several Claude Code and Codex CLI accounts logged in on one machine.

A Claude subscription login has a hard end: some weeks after you log in, the refresh token
expires and cannot be renewed, and the CLI is logged out until you log in again in a browser.
With more than one account (personal and work, say) it is easy to miss the date, or to log the
wrong account into the wrong config dir. `agent-cli-login`:

- registers each account under a name you choose, with its own config dir and its own shell
  command (alias), and writes the aliases for you;
- shows each login's state, plan, hard end and days left (`status`), or exits non-zero when one
  is logged out or about to end (`check`, for a timer or a shell prompt);
- backs up the credential file before every logout or login, and can put it back (`restore`);
- warns when two dirs hold the same account or a dir holds an unexpected plan;
- stores a long-lived `claude setup-token` token per account and runs commands with it (`run`).

Single file, Python 3 standard library only. Linux and macOS shells (bash, zsh).

## Install

```
git clone https://github.com/mcc1/agent-cli-login.git
ln -s "$PWD/agent-cli-login/bin/agent-cli-login" ~/.local/bin/agent-cli-login
```

## Quick start

```
agent-cli-login status                         # the plain `claude` and `codex` accounts
agent-cli-login add work --kind claude --dir ~/.claude-work --command claude-work --expect-plan team
exec $SHELL                                    # pick up the new alias
agent-cli-login login work                     # browser login into ~/.claude-work
claude-work                                    # the CLI, as the work account
agent-cli-login check --warn-days 3            # exit 0 OK, 1 logged out, 2 ends soon
agent-cli-login relogin work                   # when the hard end comes
```

See [AGENTS.md](AGENTS.md) for every command and the rules for coding agents that use it.

## Notes

- Login, relogin and token steps need a person at a browser and a terminal; the tool refuses to
  run them without a TTY.
- Aliases exist in interactive shells only. Scripts, services and agent tool shells still run
  the plain CLI, so automation is never switched to another account by surprise.
- Token values are never printed. Identities appear as 8-character sha256 hashes.
- State lives in `~/.config/agent-cli-login/` (override with `AGENT_CLI_LOGIN_HOME`); backups and
  tokens are mode 600.

## Tests

```
python3 -m unittest discover -s tests
```

## License

MIT, see [LICENSE](LICENSE).
