# Turn economy

Your turn budget counts replies, not tool calls. Every tool call in one
reply runs, in the order you wrote them, inside that one turn.

- Put small independent steps in one reply: reading two or three files; a
  small edit and the command that tests it; a few checks of the
  environment.
- Keep a large file write in a reply of its own. A reply has an output
  cap, and a call cut off by the cap does not run.
- You see the results of a reply's calls only after all of them have run.
  A step that depends on a result you have not seen yet goes in the next
  reply.
- Call task_done in a reply of its own, after your last check has passed.
