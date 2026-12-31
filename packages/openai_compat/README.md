# openai_compat

Typed streaming Chat Completions subset for Blood 0.0.27. No capabilities, native symbols or external dependencies. The caller owns endpoint and credential policy, HTTP framing, time/byte budgets and cancellation. The decoder takes complete SSE data events; raw network chunks do not belong in it. Discard speculative text on failure and never dispatch an unaccepted call. The caller validates the returned arguments against the actual tool schema before dispatch.

## Install

This package is in-tree, not published. An independent consumer can pin the exact Magi Code Blood commit and package path using this dependency (replace FULL_COMMIT_SHA with the committed revision containing the package):

```blood
Package {
    name: "consumer"
    entry: "consumer.main"
    toolchain: "0.0.27"
    deps: [Dep { name: "openai_compat", source: .Git {
        url: "https://github.com/magimetal/magi-code-blood.git"
        rev: "FULL_COMMIT_SHA"
        path: "packages/openai_compat"
    } }]
}
```

## Example

No credentials, networking or Magi imports. Feed events as a streaming SSE parser would:

```blood
namespace consumer

pub fn main() -> u8 {
    let decoder = openai_compat.Stream.new("example")
    let event = "{\"choices\":[{\"index\":0,\"delta\":{\"content\":\"hello\"},\"finish_reason\":\"stop\"}]}"
    if (try openai_compat.Stream.push(mut decoder, event)) is .Err(_) { return 1 }
    if (try openai_compat.Stream.push(mut decoder, "[DONE]")) is .Err(_) { return 1 }
    let .Ok(answer) = try openai_compat.Stream.answer(move decoder) else { return 1 }
    if answer.text == "hello" && answer.call.is_none() && answer.usage.is_none() { 0 } else { 1 }
}
```

Copyright (C) 2026 magimetal and contributors. Licensed under [AGPL-3.0-or-later](../../LICENSE).
