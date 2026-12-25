# Development

Read [the architecture](architecture.md) first. Its rules decide where code belongs.

## Commands

Run these in the root of the repository. The toolchain version is pinned in `workspace.blood`.

```sh
blood test packages          # every test of our packages
blood test gore              # tests of one package
blood check                 # finish gate: types and capabilities, including untested code
blood lint                  # finish gate: lint the workspace
```

`blood lint` also reports findings in downloaded packages. Fix only those in `packages/`.

Run the narrowest relevant tests as you edit. Before you finish, run the workspace check and lint, then build and start the affected binaries. For a fresh optimized test run, use `BLOOD_NO_VERDICT_CACHE=1 blood test packages --release --guard`; rerun any deterministic fiber tests it refuses with `blood test --engine vm`. The tests need no network and no sign-in.

## Where a change belongs

| Change | Place |
| --- | --- |
| Slash command | `packages/app/command.blood`, then `engine.blood` or `scene.blood` |
| Key that both apps use | `Stage.press` in `packages/app/stage.blood` |
| Function for scripts | `packages/tools`, with its line in `TOOL_DESCRIPTION` |
| Model request or reply | `packages/codex` and `packages/app/model.blood` |
| Saved event | `packages/core/event.blood`; old session files must still load |
| Look of one app | `packages/tui` or `packages/desktop` |
| Blood | `packages/gore` |

## Capabilities

Each `package.blood` lists what its code may reach, such as files or the network. Keep these lists short. Explain a new capability or native function in the change that adds it.

## Use the blood in another program

`gore` needs no capabilities. `Wall` covers a large area:

```blood
let wall = gore.Wall.new(7)
wall.fit(980.0, 720.0)
// Each frame: 33 milliseconds at working speed.
wall.step(33, 1.0)
// 3 pixels along each side of a cell. Below 110 points the light falls to 42%.
if wall.paint(3, 110.0, 0.42) {
    // wall.rgba changed. Its size is wall.width by wall.height.
}
```

The flow is 0 at rest, 1 at work and more during a surge. The same seed gives the same blood.
