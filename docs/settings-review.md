# Settings review · M15

## Where the old editor lost the user

At `c1c757f43abba02768638ecdcfc84c296e7c4bc0`, Ctrl-, opened a directory editor. Its Tab hint named Permissions and Budgets but not Execution or Context. Tab could discard a directory draft. In Permissions, “Workspace” could mean the project or the preset. A row started with the override and replaced the current effective rule with the preview. Even an unchanged row asked the reader to parse an arrow. Desktop gave every shortcut the same large button. Saving twice could commit an execution change on a terminal without repeat flags.

## Matched captures

These are automated window captures of the frozen launchers, not mockups or physical input tests. Ghostty on macOS used a 120×40 grid and a 477×456 pt narrow window. Desktop used 980×720 and 550×640 pt. The PNGs are downsampled from 2× to 1×. Both runs use the synthetic `ember` project and an unsent `plan` with the caret before the last letter. The first project rule is selected. Click an image to inspect it at full size.

| Terminal | Before | After |
| --- | --- | --- |
| Ordinary | ![Original terminal](images/settings/terminal-before.png) | ![Terminal with direct navigation](images/settings/terminal-after.png) |
| Narrow | ![Original narrow terminal](images/settings/terminal-narrow.png) | ![Compact terminal navigation](images/settings/terminal-small.png) |

| Desktop | Before | After |
| --- | --- | --- |
| Ordinary | ![Original desktop](images/settings/desktop-before.png) | ![Desktop with project selected](images/settings/desktop-after.png) |
| Narrow | ![Original narrow desktop](images/settings/desktop-narrow.png) | ![Compact desktop navigation](images/settings/desktop-small.png) |

## Walkthrough

Start with Ctrl-, then F2, Ctrl-L and Ctrl-E. Verify the path and **This project**. The pending Workspace preset allows project reads, file creation and edits. It still asks before running shell commands. Ctrl-S (or Command-S on desktop) opens the review. Ctrl-Y saves. The draft is still there. Reopen Permissions at This session to see the project as the source. Select This project, preview Ctrl-R and cancel with Esc. The [usage guide](usage.md#execution-controls) covers overrides, grants and the shorter slash command.

| State | Terminal | Desktop |
| --- | --- | --- |
| Global skill roots | [Directories](images/settings/terminal-newskills.png) | [Directories](images/settings/desktop-newskills.png) |
| Proposed access | [Pending](images/settings/terminal-pending.png) | [Pending](images/settings/desktop-pending.png) |
| Consequential change | [Confirm](images/settings/terminal-confirm.png) | [Confirm](images/settings/desktop-confirm.png) |
| Back at the transcript | [Saved](images/settings/terminal-saved.png) | [Saved](images/settings/desktop-saved.png) |
| Project policy | [Override](images/settings/terminal-override.png) | [Override](images/settings/desktop-override.png) |
| Same rules seen from This session | [Inherited](images/settings/terminal-inherited.png) | [Inherited](images/settings/desktop-inherited.png) |
| Removing all project permissions | [Reset preview](images/settings/terminal-reset.png) | [Reset preview](images/settings/desktop-reset.png) |
| Invalid turn duration | [Error](images/settings/terminal-error.png) | [Error](images/settings/desktop-error.png) |

The comparison with the transcript led to a darker sheet, Bone primary text, quieter source labels and a single prominent Save or Confirm action. In both apps, a marker and a crimson surface identify the current choice. Pending values occupy a separate column when they fit. Desktop uses a larger heading, hover and pressed states, and full-row selection. Terminal uses cell-aligned values and adds spacing when height permits. Narrow windows wrap the navigation and move long changes below their fields. The access warning stays with Confirm when the rules scroll.

For #17, reuse the reading order, focus marker, distinction between source and change, and separation of decision text from actions. The table and scope selector belong to Settings. The section list can grow without giving a future global preference a project scope.

## Review follow-up: what survives the session?

The active rule can hide a lasting change. Here the session asks before shell commands and runs in Isolated mode. The project denies shell commands and also uses Isolated. Global allows shell commands and uses Direct. Each preview below removes a project rule. The current session stays restricted, but the warning explains the access that returns after restart.

| Change | Terminal | Desktop |
| --- | --- | --- |
| Ctrl-R, project Permissions | [Ask now, Allow after restart](images/settings/terminal-masked.png) | [Ask now, Allow after restart](images/settings/desktop-masked.png) |
| Left, project Execution | [Isolated now, Direct after restart](images/settings/terminal-direct.png) | [Isolated now, Direct after restart](images/settings/desktop-direct.png) |

At 55×20 the last budget row keeps [the digits and caret](images/settings/terminal-budget.png) in view, then [the pending number at review](images/settings/terminal-amount.png). At 40×20 the [directory input](images/settings/terminal-paths.png) stays above the actions and the [scope controls](images/settings/terminal-scope.png) wrap. These are additional automated Ghostty captures, with grid sizes read from the PTY.

At 40×20, the [masked reset review](images/settings/terminal-review-40.png) keeps the project beside the scope. Longer paths keep an identifying suffix there. Page up to read the full quoted path. At 59×24, [Turn ms](images/settings/terminal-budget-59.png) uses a labeled Pending line because the column heading would not fit.

## Minimum desktop review

At 420×260, the review heading shows the section and scope in place of the navigation rows. The project, access warning and actions stay visible as you page through the rules. These automated captures show `/permissions full` after Ctrl-S and after one Page Down. The preview was canceled without granting access.

| Initial review | After Page Down |
| --- | --- |
| ![Full access review at 420×260](images/settings/desktop-minimum.png) | ![Next row with the warning and actions still visible](images/settings/desktop-minimum-next.png) |

## Editor warnings at short heights

Page Up or scroll up to reach the section buttons in a short editor. The scope, project and actions stay in view. In Skills, the path input stays above the warning and actions while the help scrolls.

These automated release captures start with an unsent `plan`. For Permissions, Ctrl-, then F2, Ctrl-E and F3 shows the same navigation warning as `/permissions workspace` followed by F3. For Skills, entering `bad` and pressing Ctrl-S leaves the invalid path available for correction. A generated click on Cancel returned to the draft in all four cases without writing settings.

| Window | Unsaved Workspace preset | Invalid skill directory |
| --- | --- | --- |
| 420×260 | ![Save project and Save session at minimum height](images/settings/desktop-unsaved-260.png) | ![Invalid path and all four actions at minimum height](images/settings/desktop-path-error-260.png) |
| 420×300 | ![Both save choices, Cancel and Discard](images/settings/desktop-unsaved-300.png) | ![Path correction and Clear list](images/settings/desktop-path-error-300.png) |

## Physical follow-up · #52

Use the PR head identified in the handoff. Build independently, without sharing the capture project's state. From a fresh checkout with the pinned toolchain:

```sh
blood pkg fetch
./dev build tui
./dev build desktop
bin=$PWD/dist
sample=$(mktemp -d)
mkdir -p "$sample/home/.agents/skills" "$sample/state" "$sample/ember/.agents/skills" "$sample/other/.agents/skills"
cd "$sample/ember"
env -i PATH=/usr/bin:/bin TERM=xterm-256color HOME="$sample/home" MAGI_CODE_BLOOD_HOME="$sample/state" "$bin/magi-code-blood"
env -i PATH=/usr/bin:/bin HOME="$sample/home" MAGI_CODE_BLOOD_HOME="$sample/state" "$bin/magi-code-blood-desktop"
```

Do not sign in or give these apps fixture credentials. Use a new sample to start each independent comparison. To verify persistence, reopen with the same sample, then launch in `other` and return to `ember`. For actual tool effects use the [guarded journey](development.md#settings-verification), not a shipping launcher.

Record host, terminal, keyboard, pointing device and scale. Repeat the walkthrough at both sizes. Hold Save, drag outside Confirm, change focus and resize between press and release. No save should occur until deliberate confirmation. Verify the draft by typing at the restored caret. In This session, change File edits to Ask, save, then remove just that rule with Left, save again and check inheritance. Try a long Unicode path with spaces, composition, invalid digits and correction. Keep device results and screenshots separate from generated events. At 55×20 and 40×20, repeat the narrow examples above. Press Global and release over This project without a move event if possible. Hold Confirm while resizing to 950×710 or 550×640, then release. Neither gesture should apply a change. In Skills, compose between the first two characters of a path, cancel, then commit once. With saved history, press Ctrl-P before Ctrl-, save a session budget and hold Ctrl-Y across the acknowledgment. Sharing must require a fresh Ctrl-P. On desktop, click Cancel during a permission review and immediately press Ctrl-Y. Nothing should save. Click Model steps and type 7 immediately. Check that Turn ms is untouched. Hold Model steps while paging down in a 980×450 window. Releasing over its replacement must not select it. In the terminal, hold Confirm at 75×24 and resize to 76×24 before releasing. Check that nothing was saved. Repeat affected steps after input or layout fixes.

At 550×640, enter `/permissions full` and press Ctrl-S. Hold the pointer down on Confirm, resize to 420×260, then release. The review should stay open. Page through all seven rules and click Cancel. Reopen Permissions and check the original rules. Do not confirm Full access.

Repeat both editor warnings at 420×260 and 420×300 with a physical pointer. Check that you can read both save durations, reach the section buttons by paging, cancel without changing permissions and return to the original draft and caret. In Skills, verify that a failed save keeps the path and that Discard and Clear list are both reachable.
