# Code mode

The model has one tool, `code_mode`. It takes the body of a JavaScript function. The model gets back the `return` value and the console output.

```js
const test = () => bash('python3 test_ledger.py 2>&1');
const before = test();
edit('ledger.py', 'entries[1:]', 'entries');
const after = test();
return { before: before.code, after: after.code };
```

With separate tools, these steps need three calls, and each result goes to the model. Here they need one call, and only the two exit codes go back.

## Functions

| Function | Result |
| --- | --- |
| `read(path, { offset, limit }?)` | The text. `offset` is the first line, counted from 1. |
| `edit(path, old, new, { all }?)` | The number of changes. `old` must occur exactly once unless `all` is true. |
| `write(path, content)` | Nothing. Creates or replaces a regular file. Parent must exist. |
| `bash(command, { timeout_ms }?)` | `{ code, output, timed_out, dropped }` |

Relative paths start at the working directory. A function that fails throws an error. A command with a nonzero exit code does not throw; check `code`.

`output` holds standard output and standard error in the order written. `dropped` counts the bytes missing from its start.

Scripts have no modules, network or timers.

## Limits

| Limit | Value |
| --- | --- |
| Computing time of a script | 10 seconds, without the time in function calls |
| Memory of a script | 256 MiB |
| Text returned to the model | 64 KiB, then the middle is cut out |
| File that `read` or `edit` opens | 16 MiB of UTF-8 text |
| Time of a `bash` command | 2 minutes by default, 1 hour at most |
| Output kept from a `bash` command | At least the newest 1 MiB |

Waiting for the script child to read or write a protocol message uses the script time budget. Host function time does not. A stop request interrupts pipe waits. If a step cannot be saved, the host refuses that action and all later actions in the script, even after a JavaScript catch. This does not roll back earlier changes.

## Safety

Each script runs in its own process with an empty environment. That process cannot open files, use the network or start programs. It sends each function call to magi-code, which does the work.

**Not a sandbox.** [Permissions and budgets](usage.md#execution-controls) apply to every parent request. A script may catch an ordinary error, user denial or policy refusal. Stop, exhausted budgets, journal failures and invalidated authority prevent further work. Shell commands can bypass file controls. The separate process protects magi-code from interpreter crashes, not from commands.
