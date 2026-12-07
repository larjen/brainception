# The night's task text

The scheduled task that starts the night run lives outside the bank, in the scheduler of the agent the owner has chosen. Its text is kept here, so it has one home that follows the bank. The owner pastes it into the scheduled task; an agent changes the task itself only on the owner's word.

The text names no script, no command, no limit and no report form. All of that is in the skill `maintain` and changes there; a task text that repeats it goes stale without anyone seeing it, which has happened twice.

```text
Run the bank's nightly maintenance without the owner.

1. Read AGENTS.md and the notes it names.
2. Follow the skill maintain (.claude/skills/maintain/SKILL.md) from step 0 to step 6, with the rules for running without the owner in step 4. Every command, script name, night limit and the report's form are in the skill and nowhere else.
3. If this text and the skill differ, the skill applies. Record the difference with the skill log-improvement and name it in the report under the heading for the owner.
4. Do not push, and send no messages.
```

The scheduled task may hold more than this text: what belongs to the one bank and its owner, such as the working folder, the owner's budget for the nights and fixed rules the owner has set (no network calls, no push, never clean or reset the working copy). Those parts stay in the task when the text is updated; only the steps above are replaced, and nothing the owner has set is removed without the owner's word.

When the skill changes in a way the task text must know, change the text here in the same commit, and tell the owner that the scheduled task must be given the new text. The night itself compares nothing: it follows the skill.
