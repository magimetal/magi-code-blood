# anthropic_messages

Anthropic Messages request blocks and a decoder for complete SSE events. This
package has no Magi imports, dependencies, host capabilities or FFI. It does not
open connections, hold credentials, frame bytes, or execute tools.

Tested with Blood 0.0.27. From a workspace that includes this directory, add
`Dep { name: "anthropic_messages" }` to the consumer's manifest. For a local path dependency, add
`Dep { name: "anthropic_messages", source: .Path { path: "../anthropic_messages" } }`
and adjust the path relative to the consumer. There is no published release.

## Offline example

Feed the decoder the `data` text of each complete SSE event, without the
`data:` prefix. The caller owns byte framing, the total stream budget, timeout
and clean EOF. Only commit the response after `message_stop` and clean EOF.
Private blocks and incremental tool data are not display text or permission to
execute a tool.

~~~blood
namespace example

pub fn main() -> u8 {
    let rows: Vec<anthropic_messages.Message> = [
        anthropic_messages.Message { role: .User, blocks: [anthropic_messages.text_block("hello")] }
    ]
    if anthropic_messages.messages_body(rows).is_empty() { return 1 }
    let s = anthropic_messages.Stream.new()
    for data in [
        r#"{"type":"message_start","message":{"id":"example","role":"assistant","content":[],"usage":{"input_tokens":1}}}"#,
        r#"{"type":"content_block_start","index":0,"content_block":{"type":"text","text":"hello"}}"#,
        r#"{"type":"content_block_stop","index":0}"#,
        r#"{"type":"message_delta","delta":{"stop_reason":"end_turn"},"usage":{"output_tokens":1}}"#,
        r#"{"type":"message_stop"}"#,
    ] { if (try s.push(data)) is .Err(_) { return 1 } }
    let .Ok(summary) = try s.summary() else { return 1 }
    if summary.id == "example" && summary.usage.output == 1 { 0 } else { 1 }
}
~~~

Copyright (C) 2026 magimetal and contributors. Licensed under [AGPL-3.0-or-later](../../LICENSE).
