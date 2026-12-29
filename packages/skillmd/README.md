# skillmd

List skills in an editor, CLI or agent. Parse an unsaved buffer or scan directories in a caller-defined order. Each result contains only the name, description and source path. The library never interprets instructions, loads supporting files or runs commands.

## Install

Use Blood 0.0.26, the supported version. Save this as `package.blood` in an empty directory outside a workspace. Replace `FULL_COMMIT_SHA` with the full commit ID you reviewed and run `blood pkg lock`.

```blood
Package {
    name: "demo"
    entry: "demo.main"
    toolchain: "0.0.26"
    caps: [.Fs, .Stdio]
    deps: [Dep { name: "skillmd", source: .Git {
        url: "https://github.com/magimetal/magi-code-blood.git"
        rev: "FULL_COMMIT_SHA"
        path: "packages/skillmd"
    }, caps: [.Fs] }]
}
```

For an existing project, copy the dependency and allow `.Fs`. Only the demo needs `.Stdio` to print the list. The library uses Blood's first-party `yaml` package. It needs no FFI or transitive grants.

## Example

Save this as `main.blood` and run `blood run`. The files exist only in memory. The direct skill should appear before the grouped skill.

```blood
namespace demo

pub fn main() -> u8 fails { std.sys.IoError } {
    provide { std.sys.MemFs, std.sys.SystemStdio } {
        std.sys.Fs.make_dir_all("/skills/writing/docs")?
        std.sys.Fs.make_dir_all("/skills/review")?
        std.sys.write_text("/skills/writing/docs/SKILL.md", "---\nname: docs\ndescription: Edit prose\n---\nBody")?
        std.sys.write_text("/skills/review/SKILL.md", "---\nname: review\ndescription: Review code\n---\nBody")?

        let entries = skillmd.discover(["/skills"])
        if entries != [
            skillmd.Metadata { name: "review", description: "Review code", path: "/skills/review/SKILL.md" },
            skillmd.Metadata { name: "docs", description: "Edit prose", path: "/skills/writing/docs/SKILL.md" },
        ] { return 1 }
        for entry in entries {
            std.sys.Stdio.write_out("${entry.name}: ${entry.description} (${entry.path})\n")?
        }
        0
    }
}
```

## API

- `skillmd.parse(bytes: [u8], path: str) -> Option<Metadata>` borrows the bytes and path. It does no I/O. Supply a relative or absolute path ending in `<name>/SKILL.md`. A bad path, missing front matter or invalid metadata returns `.None`.
- `skillmd.discover(roots: [str]) -> Vec<Metadata> needs { std.sys.Fs }` borrows the root list. It skips missing, unreadable and invalid entries. An empty result does not distinguish errors from an empty directory.
- `skillmd.Metadata` owns three public `str` fields: `name`, `description` and `path`. You can discard the source buffer after parsing.

## Front matter

The first line must be `---`. The next line containing only `---` ends the header. Both delimiters, including the last hyphen, must fit in the first 16 KiB. The closing delimiter must end at EOF or be followed by LF or CRLF.

Both operations use up to two bytes of lookahead beyond 16 KiB only to verify that line ending. Those bytes never enter the YAML parser. The parser treats the end of its input as EOF. Pass the complete file or, for larger files, at least the first 16,386 bytes. The instruction body can be larger and need not be UTF-8.

Use a single UTF-8 YAML mapping. The parser validates aliases and rejects duplicate keys. Its limits are 16 levels, 512 nodes, 16 alias expansions and 16 KiB of decoded data. Extra fields must parse but do not appear in the result. Supply scalar values directly, not aliases:

- `name` must match its directory exactly. Use 1 to 64 bytes of lowercase ASCII letters and digits, with optional single interior hyphens.
- `description` may use folded YAML. The decoded value must contain at most 1,024 Unicode characters before trimming. The result must be nonempty after trimming ASCII whitespace.

## Discovery order and file access

1. Visit each root in the supplied order. Sort visible child directories by name. Ignore names starting with a dot.
2. Take direct skills first. For each directory without a valid skill, check its sorted visible children once. Do not descend further.
3. Keep the first valid definition of each name. Stop at 256 unique names. Apply any enablement policy after discovery.

The caller chooses trusted roots. Discovery opens each candidate file in nonblocking, no-follow mode. It checks the open descriptor for a regular file with no more than one link, reads the bounded prefix and closes the descriptor. These checks do not secure ancestor directories against replacement. Directory listings and the number of invalid candidates are not capped.

## License

Copyright (C) 2026 magimetal and contributors. Extracted from `packages/app/skills.blood` in [magi-code: Blood Edition](https://github.com/magimetal/magi-code-blood). Distributed under [AGPL-3.0-or-later](LICENSE).
