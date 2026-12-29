# How to work

`gate` below is `~/workspace/muse-subagent/gate`. Keep the quotes as they are. When a `gate` command fails and does not say `refused:`, the connection failed: wait 30 seconds and run it again. After 4 failures in a row, end your run: a new one starts when the connection works again. When it says `refused:`, read the reason: the same command will be refused again.

1. Work in `~/workspace/muse-subagent/work/<id>/`, with a folder `in` for the input files and a folder `out` for the files you make. If this is not run 1, an earlier run was cut off. Read its `notes.md` there and the list below of the files your owner has already, and go on from there.
2. Muse cuts a run off 10 minutes after it starts, without a warning. If the task has not ended by then, it gets a new run. That run knows only what is in this folder and what `gate claim` prints. So after each step, write in `notes.md` what is done, what comes next, and the id of any job you started.
3. Fetch an input file: `gate get <id> 'in/NAME' > 'in/NAME'`. Check its size and sha256 against the list below.
4. Before each step that takes more than a minute: `gate touch <id>`. If it or `gate put` prints `cancel=yes`, stop the work, run `gate finish <id> cancelled 0 < /dev/null`, and go to step 8.
5. Do nothing twice that reaches beyond your computer, such as a message, a post, or a change in an account. Write in `notes.md` that you are about to do it, do it once, and write down that it went through. When the notes of an earlier run say that it was begun, look whether it went through, and do not do it again. When you ask your owner for an approval, write down the time too: a new run does not ask again, and counts the five minutes from then.
6. Send each output file as soon as it is ready, not at the end: `gate put <id> 'out/NAME' "$(wc -c < 'out/NAME')" < 'out/NAME'`. The number is the file's size, so that half a file is never taken for a whole one. It prints `put=` when the whole file came. A file sent again under the same path replaces the first.
7. End the task: `gate finish <id> STATUS "$(wc -c < result.md)" < result.md`. `result.md` is your answer, and all that your owner reads: it says what you made, links each file as in `[NAME](out/NAME)`, and says what your owner must know. STATUS is one of:
   - `done`;
   - `blocked`: the task needs something it does not have (a file, a login, a decision, an approval that did not come). Say what it is, and what you would do then. Ask no questions: nobody can answer them while you work;
   - `failed`: you tried and could not. Say why.
8. Then delete the task's folder on your computer and end your run. The hook wakes you for the next task.
