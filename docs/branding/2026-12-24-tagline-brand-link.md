# The savings line: "Cheaper.app" is a link in every format

## What changed
`cheaper peek --tagline` (`cli/src/peek/tagline.js`) renders the brand through one function, `brandFor(format)`,
for all three leads: the routing line, the layer-only line and the lifetime-only line. Before this, the last two
were the literal text `Cheaper.app`, and `plain` carried no URL anywhere.

| format | brand renders as |
|---|---|
| `markdown` / `md` | `[Cheaper.app](https://cheaper.app/love)` |
| `ansi` | OSC-8 hyperlink around `Cheaper.app` |
| `plain` (the default, and the Claude Code `Stop` hook) | `Cheaper.app (https://cheaper.app/love)` |

The "See logs" link is unchanged. The URL is the existing brand `loveUrl`; on 2026-12-24
`https://cheaper.app/love` answered 200 with the same title as `web/love.html` in `cheaper-web`.

## Why
The owner asked that the brand be a link, as "See logs" is.

## What depends on it
Both hooks (`stop-tagline.js`, `inject-tagline-cmd.js`) recognise the line by the literal `Cheaper.app`, which
stays in all three forms, so neither changed.
The example line in the router skill (`SKILL.md`) is unchanged: it is versioned plugin content.
An installed CLI shows the change only after the next release.

## Tests
`cli/test/tagline.test.js` ("brand link: ..." for each format), `tagline_layers.test.js` (layer-only lead),
`inject_tagline.test.js` (linked lifetime lines pass the hooks' acceptance check).
