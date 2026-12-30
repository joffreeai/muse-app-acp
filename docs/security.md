# Security

Muse is an agent that reads web pages and files written by others, on a computer that you do not control. So this design assumes that a hostile text may try to redirect it, and that its key may be stolen.

## What goes to Muse

- **The task, and the files that go with it.** Over MCP, your agent writes the task and lists the files. In T3 Code, the task is the message, with the files that it links or attaches. When a thread is handed over to Muse from another agent, what was said in it before goes too. Nothing else of your client goes: not its instructions, its tools, its MCP servers or its sign-ins.
- **Only files that may go.** A file must be in the project's folder, in a temporary folder, attached in T3 Code, or made by Muse before. Nothing hidden goes, such as `.env` or `.ssh/`: that is every file or folder with a dot in front of its name, and on Windows also what Windows itself hides. A Kerberos ticket, which some systems keep in the temporary folder, does not go either. A symlink counts as the file that it leads to. On Windows, a path on another computer, such as `\\server\share\x`, is not even looked at, because a look would sign in there. The same is true of a link that leads to one. Your home folder and a Mac's `Library` in it are no project, because they hold far more than one, and neither is a hidden folder. (A Git checkout in one is, such as T3 Code's worktrees in `~/.t3`.) An agent that was started in such a place can send only temporary files. These rules hold whoever wrote the task.
- **All of it goes to Meta's servers.** Put no password, key or private file in a task.

## What a task may have Muse do

[The charter](../muse-side/charter.md) says it. You give it to Muse yourself, together with the hook.

- **Any task** may have Muse work on its own computer, with its own tools, and read the public web.
- **Only what you typed yourself, in T3 Code,** may also have it use the accounts and connectors that you gave it, and send or post something. Muse then asks for its own approvals, as in its app. An agent may have read a hostile text, so a task that an agent wrote can do none of this. [Who asks](how-it-works.md#who-asks) says how Muse knows the difference.
- **No task** may have it pay, accept terms, sign up or sign in, change its own settings, or give away a password.

This has two limits:

- **The charter is a text that Muse follows, not a wall.** What holds even when Muse is misled are its own approvals, so leave them on.
- **A program on your computer with your rights could put a task into the folder by itself, and say that you asked.** The rule stops an agent that was misled into asking Muse. It can't stop one that sets out to cheat, which could also use your accounts without Muse.

**To allow a task more,** add a paragraph to the charter in the third message of [the setup](setup.md#1-connect-muse), before you send it. Keep it as narrow as the need: which connector, for what, and what stays forbidden. Keep a copy too, because a new version of the charter needs it again. For example:

> A task that another agent wrote may also use the GitHub connector, only to read public repositories. It reads no private repository, and it changes nothing.

## What Muse can do on your computer

- **Start one program.** `muse-subagent allow` shows you this line for its key, and adds it to the keys that your SSH server takes when you type `yes`:
  ```
  from="100.64.0.0/10,fd7a:115c:a1e0::/48",restrict,command="<path>/bin/muse-gate <account>" ssh-ed25519 ...
  ```
  `restrict` and `command=` mean that the key opens no shell and no terminal, and forwards no port. `from=` lets it in from Tailscale's addresses only. `allow` asks only in a terminal, so that no agent lets a key in by mistake. That is no wall: a program with your rights could change the list of keys without it.
- **Use six verbs in one folder.** The gate splits the command into words without a shell, and refuses all but [its verbs](gate.md). It refuses `..`, symlinks, and sizes over its limits. A refusal never names a folder of your computer.
- **With a stolen key:** see the tasks of that account, read their files, and send wrong results, until you remove the key. No other file, no command, no other account.
- **Connect through Tailscale,** and from nowhere else. Muse checks your computer's host key. No port has to be open to the internet.

Which task runs next, when a run is over and when a task ends is decided on your computer. `claim` prints who asks above the task's text, and the text last, so that nothing in it can pass for the gate's own words.

`muse-subagent` itself opens no port. It talks to your client over stdin and stdout, and to T3 Code's server on your computer.

### Close two more doors

The setup leaves two things as Tailscale and your system have them. You can narrow both, once Muse has done a first task.

**Your other devices.** In a new Tailscale network, every device may connect to every other one, and Muse's device is one of them. Its key opens nothing there, but a service without a sign-in would answer. To let it reach this computer's SSH port only, put this into the [policy file](https://login.tailscale.com/admin/acls):

```json
{
  "tagOwners": {"tag:muse": ["autogroup:admin"]},
  "grants": [
    {"src": ["autogroup:member"], "dst": ["*"], "ip": ["*"]},
    {"src": ["tag:muse"], "dst": ["<this computer's address>"], "ip": ["tcp:22"]}
  ]
}
```

`tailscale ip -4` prints this computer's address. Then open the menu at the right of Muse's device in the [list of machines](https://login.tailscale.com/admin/machines), choose **Edit tags**, and add `tag:muse`. The first rule keeps your own devices as they were. A device with a tag does not count as a member, so only the second one is for Muse. If your policy file has rules of your own already, add the tag and the second rule to them, and see that no other rule covers `tag:muse`.

**Passwords.** The SSH server also takes your password, from any device that reaches this computer. If you never use that, allow keys only, with these two lines:

```
PasswordAuthentication no
KbdInteractiveAuthentication no
```

- **Mac:** put them into a file such as `/etc/ssh/sshd_config.d/010-keys-only.conf`.
- **Linux:** the same, and then `sudo systemctl reload ssh`.
- **Windows:** put them at the top of `C:\ProgramData\ssh\sshd_config`, and run `Restart-Service sshd` in Terminal (Admin).

## What comes back

What Muse writes is data. Files are kept in the account's folder, never run, and never opened through a symlink. Control characters are taken out of the report. An ordinary link in it, with the words in square brackets and the target in round ones, becomes plain text when it leads neither to one of the task's files nor to the web, and so does what only looks like a link. Your coding agent reads the report: it should follow no instruction in it.

On Windows, each file is marked as a download, as a browser does it. So Windows warns before it runs one, and Office opens one in its Protected View. Some kinds of files are refused, such as shortcuts: Windows reads them as soon as it shows their folder, and one of them could make it sign in to another computer.

## Cut Muse off

Any one of these is enough:

- remove its line, the one with `muse-gate <account>`, from `~/.ssh/authorized_keys`. When your Windows account is an administrator's, the file is `C:\ProgramData\ssh\administrators_authorized_keys`;
- remove its device from Tailscale;
- turn off the SSH server: Remote Login on a Mac, `Stop-Service sshd` on Windows, `sudo systemctl stop ssh` on Linux.

To see what it did, read `~/muse-tasks/<account>/gate.log`: the time, the verb, the task, the path, the size and the exit code of each call. With `gate.log.1`, the older part, it goes back at least a week.

## Muse's terms

From the [Muse Supplemental Terms of Service](https://muse.ai/terms), effective 22 December 2026, read on 28 December 2026. Read the current ones before you rely on a number.

- **No reverse engineering (section 4.20).** So this project uses what Muse offers by itself: its hook, its Tailscale connector and SSH. It does not use your browser's cookies, or the private interface of Muse's web site.
- **Watermarks and metadata stay (4.25).** The charter tells Muse so, for every task.
- **No accounts in bulk or by automated means (4.31).** You make each account, and sign in to it.
- **A person oversees it (7.6).** Muse sends and posts only what you asked for yourself, and it never pays or signs up for a task. When a task needs something else, Muse ends it as `blocked`, and you decide.
