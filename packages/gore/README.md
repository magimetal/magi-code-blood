# gore

Seeded blood animations for a window, terminal or other renderer. `Wall` simulates blood running down a surface and paints it over a transparent background. `Pool` and `Canvas` paint opaque hanging drips for a narrower strip. The caller supplies the time step and displays the pixels.

## Install

This package supports Blood 0.0.26. For a standalone demo, save this as `package.blood` in an empty directory outside a workspace. Replace `FULL_COMMIT_SHA` with the full commit ID from the revision you are reading. Run `blood pkg lock`. For an existing project, copy the dependency into its manifest instead. `gore` needs no capabilities, FFI or other packages.

```blood
Package {
    name: "demo"
    entry: "demo.main"
    toolchain: "0.0.26"
    caps: []
    deps: [Dep { name: "gore", source: .Git {
        url: "https://github.com/magimetal/magi-code-blood.git"
        rev: "FULL_COMMIT_SHA"
        path: "packages/gore"
    }, caps: [] }]
}
```

## Example

Save as `main.blood` and run `blood run`. Keep the simulation and painter between frames in an app.

```blood
namespace demo

pub fn main() -> u8 {
    let wall = gore.Wall.new(7)
    wall.fit(96.0, 64.0)
    wall.step(33, 1.0)
    let _ = wall.paint(2, 20.0, 0.42)

    let pool = gore.Pool.new(7, 12)
    let canvas = gore.Canvas.new()
    pool.step(33, 1.0)
    canvas.paint(pool, 48, 16, 96.0, 64.0, 0x120406)
    if wall.rgba.len() == 48 * 32 * 4 && canvas.rgba.len() == 48 * 16 * 4 { 0 } else { 1 }
}
```

Both painters store row-major RGBA bytes in `rgba`, with dimensions `width` and `height`. `Wall.fit` takes dimensions in points. The first argument to `Wall.paint` sets the number of pixels along each side of a simulation cell. Upload a new wall image only when `Wall.paint` returns true. `Canvas.paint` takes separate pixel and point dimensions and a background color as `0xRRGGBB`.

The time step is in milliseconds. For `Wall`, a flow of 0 is idle and 1 is active. For `Pool`, heat ranges from 0 to 1. Call `Pool.gush` to make it run faster while active, or use `Pool.pace` as the flow for a wall driven by the same animation.

## Rendering limits

Use positive, finite point dimensions and bound the pixel count before allocating a frame. `Wall.paint` returns false for zero detail or a grid smaller than four cells on either axis. Each cell spans `CELL` points. Read `rgba` before the next paint, or copy it if another task must keep that frame.

For a custom renderer, read `Pool.drips` and `Pool.drops` without reordering them. `Drop.from` indexes the drips. Use `Pool.moves(heat)` to decide whether to schedule another step. The simulation constants, `Track`, `Head` and `Wall.across` remain public. The wall owns its tracks privately. Do not guess track indices: an invalid index traps.

License: [Apache-2.0](LICENSE).
