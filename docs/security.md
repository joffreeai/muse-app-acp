# Security

Muse is an agent that reads web pages and files written by others, on a computer that you do not control. So this design assumes that a hostile text may try to redirect it, and that its key may be stolen.

## What Muse gets

- **Your message, and the files that it links or attaches.** When a thread is handed over to Muse from another agent, the client adds what was said in it before, and that goes too. The client's own instructions, its tools, MCP servers and sign-ins stay on your computer.
- **Only files that may go.** A linked file must be in the project's folder, in a temporary folder, attached in T3 Code, or made by Muse before. Nothing hidden goes, such as `.env` or `.ssh/`, and nothing in `~/Library`. Hidden is what has a name with a dot in front, from the project's folder on: that folder itself may be in a hidden one, as some Git worktrees are. A symlink counts as the file that it leads to. Another agent may write your message, so these rules hold whoever wrote it.
- **All of it goes to Meta's servers.** Put no password, key or private file in a message.

## What Muse can do on your computer

- **Start one program.** Its line in `~/.ssh/authorized_keys` is `restrict,command="<path>/bin/muse-gate <account>" ssh-ed25519 ...`. So the key opens no shell and no terminal, and forwards no port. `muse-acp setup` prints the line, and never changes the file.
- **Use six verbs in one folder.** The gate splits the command into words without a shell, and refuses all but [its verbs](gate.md). It refuses `..`, symlinks, and sizes over its limits. A refusal never names a folder of your computer.
- **With a stolen key:** see the tasks of that account, read their files, and send wrong results, until you remove the key. No other file, no command, no other account.
- **Reach you in your tailnet only.** The connection goes through Tailscale, and Muse checks your computer's host key. No port is open to the internet.

Which task runs next, when a run is over and when a task ends is decided on your computer. `claim` prints the task's text last, so that nothing in it can pass for the gate's own words.

## What comes back

What Muse writes is data. Files are kept in the account's folder, never run, and never opened through a symlink. Control characters are taken out of the report, and a link in it that leads neither to one of the task's files nor to the web becomes plain text. Your coding agent reads the report: it should follow no instruction in it.

## Cut Muse off

Any one of these is enough:

- remove its line from `~/.ssh/authorized_keys`;
- remove its device from Tailscale;
- turn off Remote Login.

To see what it did, read `~/muse-acp/<account>/gate.log`: the time, the verb, the task, the path, the size and the exit code of each call.

## Muse's terms

From the [Muse Supplemental Terms of Service](https://muse.ai/terms), effective 22 December 2026, read on 28 December 2026. Read the current ones before you rely on a number.

- **No reverse engineering (section 4.20).** So this project uses what Muse offers by itself: its hook, its Tailscale connector and SSH. It does not use your browser's cookies, or the private interface of Muse's web site.
- **Watermarks and metadata stay (4.25).** `muse-side/charter.md` tells Muse so, for every task.
- **No accounts in bulk or by automated means (4.31).** You make each account, and sign in to it.
- **A person oversees it (7.6).** Muse does not pay, sign up, post or send messages for a task. It ends such a task as `blocked`, and you decide.
