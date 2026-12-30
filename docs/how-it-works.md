# How it works

Muse has no way in: nothing can call its computer. So a task waits in a folder on your computer, and Muse comes for it.

```
your agent         your computer                              Muse's computer
request    ──▶  muse-subagent
                  ~/muse-tasks/muse-1/inbox/<task>/
                                         ◀── the hook, each minute: gate watch
                                         ──▶ wake
                                         ◀── the agent: gate claim, get
                  …/claimed/<task>/      ◀── gate put, for each file; gate finish
result     ◀──    …/done/<task>/
```

1. **A request becomes a task.** A task is a folder: `task.md` and `in/`, with copies of the files that go along.
2. **Muse is woken.** Muse's hook, a small script on Muse's computer, asks `bin/muse-gate` for work once a minute, over SSH. No model runs for that. When a task waits, the answer wakes Muse's agent.
3. **Muse does the task** on its own computer, and sends each file as soon as it is ready.
4. **The report is the result.** The links in it lead to the files on your computer. Files that the report does not show are added below it.

`muse-subagent` has no model of its own. It is the same folder and the same rules behind two doors.

## The two doors

**MCP** (Model Context Protocol) is how an agent uses a tool. `muse-subagent mcp <account>` is a server with four tools, for Claude Code, Codex and others:

| Tool | Does |
|---|---|
| `muse_delegate` | Hands Muse a task, with files. `follows` goes on from an earlier task |
| `muse_result` | Waits for a task, and returns its report and the paths of its files |
| `muse_cancel` | Takes a task back |
| `muse_status` | Says whether Muse can take a task now, how much allowance is used, and lists the newest tasks |

A client with MCP's [tasks extension](https://modelcontextprotocol.io/extensions/tasks/overview), as Claude Code has in most sessions, gets a handle at once, and asks for the result by itself every 10 seconds. For any other client the call waits, for `--wait` seconds at most, 50 when nothing is said. Then `muse_result` waits on. When a client gives up on a call, Muse goes on. `muse_cancel` cancels a task, and so does a client that cancels the task it follows in the background.

**ACP** (Agent Client Protocol) is how an app runs an agent. `muse-subagent acp <account>` is that agent, for T3 Code and others. Each message becomes a task. Your client shows one tool call, which says how the task stands: waiting, at work, and the files so far. Cancel the message, and the task is cancelled too.

## Conversations

Muse starts each task with an empty memory. So a task that goes on from an earlier one goes to Muse with the earlier ones, their reports and their files. They stand below the request, under the heading `# What came before in this conversation`, and nothing below that heading counts as a request. What belongs together is kept in `~/muse-tasks/<account>/threads/`.

Over MCP, each `follows` starts a branch: two tasks that go on from the same one know nothing of each other.

When you close the client, Muse goes on. Over MCP, any later session can get the result with the task's id, and `muse_status` lists the newest ones. Over ACP, the conversation gets the report with your next message, or when the client asks for it. T3 Code asks by itself when it starts again.

A message in T3 Code that Muse did not get stays in the conversation too. So "try again" is enough when its allowance was used up.

## Who asks

Muse may do more for you than for another agent: use your accounts, for example ([the charter](../muse-side/charter.md)). So `gate claim` tells Muse who wrote the task, in a line above the task's text: `Asked by: your owner`, or `Asked by: another agent`.

Only T3 Code can say that you typed a message yourself. It gives each agent that it starts a small server, which returns the messages of the agent's thread, each with its writer. `muse-subagent` asks that server, for the text of a message could claim anything. The request is yours when it is, word for word, a message that you wrote, and no agent has written into the same turn. A prompt that you scheduled yourself in T3 Code counts too.

Everything else counts as written by an agent:

- all that comes over MCP, or from another ACP client;
- a message of over 20,000 characters, and one that has a file but no words;
- any case of doubt, such as when T3 Code does not answer.

## Runs

Muse stops an agent 10 minutes after it starts, without a warning. So a task can take several runs. `muse_subagent/runs.py` decides on your computer when Muse is woken, and Muse's hook only asks.

- **One task at a time,** the oldest first.
- **A run is over** when Muse has ended the task, or 660 seconds after it began. A task that has not ended then gets a new run. It goes on from the notes that the last one wrote, and from the files that came.
- **Six runs** at most, and 24 hours. After that the task ends as failed. Its files stay, and are in the result.
- **A wake that nobody answers** is repeated after 5 minutes, then after 10 and after 20. When the fourth one in a row has no answer either, the task ends as failed, 75 minutes after the first, and the next task gets its turn. An open client gives up [sooner](#when-muse-cant-take-a-task).
- **No task is done twice.** Each wake has a number, and only the first run to claim the task gets it.

## When Muse can't take a task

Your agent gets an error, so that it can do the work in another way. It comes at once when the allowance is used up (95% of the week), when Muse did not start after two wakes, or when you stopped the account. When Muse has been quiet for over 5 minutes, `muse-subagent` waits 150 seconds for it first, because your computer may just have woken up.

A task that waits in the folder is taken back when such a trouble lasts for 15 minutes: it ends as failed, and your agent gets the same error. Only an open client does that. When it is closed, the task waits for Muse, 24 hours at most.

Over ACP, the error for a used-up allowance has the code `-32003`, and `resetsAt` with the time of the reset. The time is in the message too.

The allowance comes from Muse's hook: it sends what `subscription-status status` prints on Muse's computer, such as this made-up sample:

```
The user does not have a subscription.
Usage: 25% of free weekly limit.
Weekly limit resets Jan 18 at 10:00 AM +00
```

When the text can't be read, the account counts as able to take a task.

## An account's folder

```
~/muse-tasks/muse-1/
  inbox/<task>/      a task that waits: task.md, in/
  claimed/<task>/    the task that Muse has: also out/, and runs, with the time of each wake and start
  done/<task>/       a task that ended as done, blocked or cancelled: also result.md and status
  failed/<task>/     a task that ended as failed, expired or invalid
  threads/           which tasks belong together
  tmp/               tasks that are being written, and files that are on their way
  gate.log           one line for each call of the gate
  .alive             when Muse last asked for work
  status.json        the allowance
  key.pub            Muse's public key, from the setup
  STOP               make this file to stop the account
```

A task moves from folder to folder by a rename, so nobody ever sees half a task. (On Windows, no folder can be renamed while a program has a file in it open. A task that has ended then waits in `claimed/` until the file is closed.) `muse-subagent` and `muse-gate` hold a lock (`.lock`) for the moment in which one of them looks at a task and changes it.

## The code

Python 3.9, with nothing but its standard library, for a Mac, Windows and Linux.

| File | Holds |
|---|---|
| `bin/muse-subagent` | `mcp`, `acp`, `setup`, `message`, `allow` and `status` (`muse_subagent/cli.py`) |
| `bin/muse-gate` | What Muse's key starts ([the gate](gate.md)) |
| `muse_subagent/mcp.py` | The MCP server and its tools |
| `muse_subagent/acp.py` | The ACP agent |
| `muse_subagent/jsonrpc.py` | What both share of JSON-RPC |
| `muse_subagent/follow.py` | Follows a task to its end, and takes it back when Muse stays away |
| `muse_subagent/t3.py` | Asks T3 Code whether you typed a message yourself |
| `muse_subagent/prompt.py` | From a request to Muse's text and files, and which files may go |
| `muse_subagent/links.py` | Reads and writes links to files |
| `muse_subagent/conversation.py` | Which tasks belong together, and what goes along with the next one |
| `muse_subagent/tasks.py` | How an account stands; submits and cancels tasks, and reads what came of them |
| `muse_subagent/report.py` | The result, as text |
| `muse_subagent/gate.py`, `muse_subagent/runs.py` | The six verbs, and the runs of a task |
| `muse_subagent/allowance.py` | Reads the allowance |
| `muse_subagent/connect.py`, `muse_subagent/keys.py` | Lets Muse's key in when you say yes, and writes the messages for Muse; the key, and its line |
| `muse_subagent/paths.py`, `muse_subagent/config.py` | Safe file operations; names and limits |
| `muse_subagent/system.py` | All that is different on Windows, such as names, links and open files |
| `muse-side/` | What runs on Muse's computer: [the list](gate.md#what-runs-on-muses-computer) |
| `tests/` | The tests |
