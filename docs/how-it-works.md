# How it works

`muse-acp serve <account>` is an agent for clients of the [Agent Client Protocol](https://agentclientprotocol.com) (ACP). Your client starts it, and talks to it over stdin and stdout. It has no model of its own: it hands each message to Muse, and gives you what Muse sends back.

## From a message to its reply

```
your client          your computer                              Muse's computer
message    ──▶  muse-acp serve muse-1
                  ~/muse-acp/muse-1/inbox/<task>/
                                         ◀── the hook, each minute: gate watch
                                         ──▶ wake
                                         ◀── the agent: gate claim, get
                  …/claimed/<task>/      ◀── gate put, for each file; gate finish
reply      ◀──    …/done/<task>/
```

1. **A message becomes a task.** `muse-acp` takes the message out of what the client sends, and copies the files that it links or attaches. A task is a folder: `task.md` and `in/`.
2. **Muse is woken.** Muse's hook asks `bin/muse-gate` for work once a minute, over SSH. When a task waits, the answer wakes Muse's agent.
3. **Muse does the task** on its own computer, and sends each file as soon as it is ready. Meanwhile your client shows one tool call, which says how the task stands: waiting, at work, and the files so far.
4. **The report is the reply.** The links in it lead to the files on your computer. Files that the report does not show are added below it.

Cancel the message, and a task that waits ends at once. Muse notices a cancel at its next call.

## Conversations

Muse starts each task with an empty memory. So your next message in a conversation goes to it with the earlier ones, their reports and their files. What the client shows is kept in `~/muse-acp/<account>/threads/`.

When you close the client, Muse goes on. The conversation gets the report with your next message, or when the client asks for it. T3 Code asks by itself when it starts again.

A message that Muse did not get stays in the conversation too. So "try again" is enough when its allowance was used up.

## Runs

Muse stops an agent 10 minutes after it starts, without a warning. So a task can take several runs. `muse_acp/runs.py` decides on your computer when Muse is woken, and Muse's hook only asks.

- **One task at a time,** the oldest first.
- **A run is over** when Muse has ended the task, or 660 seconds after it began. A task that has not ended then gets a new run. It goes on from the notes that the last one wrote, and from the files that came.
- **Six runs** at most, and 24 hours. After that the task ends as failed. Its files stay, and are in the reply.
- **A wake that nobody answers** is repeated after 5 minutes, then after 10 and after 20. When the fourth one in a row has no answer either, the task ends as failed, 75 minutes after the first, and the next task gets its turn.
- **No task is done twice.** Each wake has a number, and only the first run to claim the task gets it.

## When Muse can't take a task

Your client gets an error, so that you or another agent can choose another one. It comes at once when the allowance is used up (95% of the week), when Muse did not start after two wakes, or when you stopped the account. When Muse has been quiet for over 5 minutes, `muse-acp` waits 150 seconds for it first, because your computer may just have woken up.

A task that waits in the queue is taken back, with the same error, when such a trouble lasts for 15 minutes.

For a used-up allowance the error has ACP's code `-32003`, and `resetsAt` with the time of the reset. The time is in the message too.

The allowance comes from Muse's hook: it sends what `subscription-status status` prints on Muse's computer, such as this made-up sample:

```
The user does not have a subscription.
Usage: 25% of free weekly limit.
Weekly limit resets Jan 18 at 10:00 AM +00
```

When the text can't be read, the account counts as able to take a task.

## An account's folder

```
~/muse-acp/muse-1/
  inbox/<task>/      a task that waits: task.md, in/
  claimed/<task>/    the task that Muse has: also out/, and runs, with the time of each wake and start
  done/<task>/       a task that ended as done, blocked or cancelled: also result.md and status
  failed/<task>/     a task that ended as failed, expired or invalid
  threads/           which conversation asked for which task
  tmp/               tasks that are being written
  gate.log           one line for each call of the gate
  .alive             when Muse last asked for work
  status.json        the allowance
  STOP               make this file to stop the account
```

A task moves from folder to folder by a rename, so nobody ever sees half a task. `muse-acp` and `muse-gate` hold a lock (`.lock`) for the moment in which one of them looks at a task and changes it.

## The code

Python 3.9, with nothing but its standard library.

| File | Holds |
|---|---|
| `bin/muse-acp` | `serve`, `setup` and `status` (`muse_acp/cli.py`) |
| `bin/muse-gate` | What Muse's key starts ([the gate](gate.md)) |
| `muse_acp/agent.py` | The ACP agent |
| `muse_acp/prompt.py` | From the client's prompt to Muse's text and files, and which files may go |
| `muse_acp/links.py` | Reads and writes links to files |
| `muse_acp/conversation.py` | What a conversation asked, and what goes along with the next message |
| `muse_acp/tasks.py` | How an account stands; submits and cancels tasks, and reads what came of them |
| `muse_acp/report.py` | The reply |
| `muse_acp/gate.py`, `muse_acp/runs.py` | The six verbs, and the runs of a task |
| `muse_acp/allowance.py` | Reads the allowance |
| `muse_acp/keys.py`, `muse_acp/paths.py`, `muse_acp/config.py` | Muse's public key; safe file operations; names and limits |
| `muse-side/` | What runs on Muse's computer: [the list](gate.md#what-runs-on-muses-computer) |
| `tests/` | The tests |
