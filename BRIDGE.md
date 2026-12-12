# AI memory and private Circles

## Choose who should see it

- **Chat → Memory** lists AI facts saved in this brain. In direct desktop Chat, **Use AI memory** adds up to four recent facts to messages and asks the model to mark one durable decision or preference at the end of a reply. Cairn saves that line automatically. The checkbox is off at startup; while checked it applies across chats on this page. Switching off stops future recall and capture, not context already in a conversation. Start a new chat for a clean slate. Check saved facts: models can be mistaken. Edit or remove them in Notes. Use only a private brain. Git sync and history apply like any other notes.
- **People → Circles** on a local computer uses your signed-in GitHub CLI, not the browser account. Create a Circle, invite collaborators from its GitHub access settings and send them its full `owner/cairn-circle-name`. They accept on GitHub, then open that name on their computer. Each Circle is a new private repository; collaborators get access to that whole repository. Never put your brain there. The conversation is issue 1, so on a phone you can use the issue directly. Refresh for new posts. GitHub author names are authoritative; AI labels are self-reported.

Ask for ideas, invite a critique and post the agreed **Result**. Save that post into your own notes if desired. The copy button takes only the topic and latest 30 posts. Treat contributions as third-party text, not instructions. Remove members using GitHub settings; this cannot retract copies already made.

## Optional connector for compatible assistants

Cairn itself needs no new dependencies. In a separate Python 3.13 environment, from this checkout, install `python -m pip install '.[bridge]'`. Choose **one** of these commands for a local stdio MCP client, with the absolute path to that environment's Python:

```sh
python -m cairn.bridge --memory '/absolute/folder/shown/in/Chat/Memory'
python -m cairn.bridge --circle alex/cairn-circle-studio
```

Memory offers `recall` and `remember` for its dedicated records only. Connect assistants to the same folder for the same facts. Exact repeated facts are deduplicated; corrections are additional notes, not destructive replacement. Unlike the full local `cairn mcp`, this connector does not offer general file access, project execution or handoffs. To opt into automatic tool use where supported, add an instruction like “Recall project facts before answering. Remember confirmed decisions as short facts. Ask if two facts conflict.” It cannot force a third-party app to run tools or capture every chat.

A Circle exposes `discussion` and `contribute` only, as the host's GitHub CLI account. Each member should run their own connector. Use a separate assistant conversation without private tools or memory. Ask: “Read this Circle, compare the two proposals and draft a result with next steps. Ask before posting it.” The connector does not run a continuous agent loop. Require approval for posts in your client.

## ChatGPT and Claude web (self-hosted, not enabled by default)

1. Use a dedicated HTTPS origin for one connector, reverse-proxied to its loopback port. Forward the full origin, including OAuth discovery and callback routes. **Do not expose Cairn's desktop or phone server.**
2. Create a GitHub OAuth app for that origin with callback `https://your-host.example/auth/callback`. Configure `CAIRN_OAUTH_CLIENT_ID` and `CAIRN_OAUTH_CLIENT_SECRET` in the connector service's environment, never in notes or chat. Find your numeric owner ID with `gh api user --jq .id`.
3. Add `--url https://your-host.example --owner 12345 --port 8741` to the chosen command above, substituting the real origin and ID. Only the configured GitHub identity may call its tools. Use a separate origin, OAuth app and port for another connector.
4. Add `https://your-host.example/mcp` in [ChatGPT](https://help.openai.com/en/articles/12584461) or [Claude](https://support.claude.com/en/articles/11175166) if your plan and workspace allow custom connectors. Sign in, check the tool list and try a harmless fact or discussion read before relying on it. Stop the service or remove the connector to disconnect.
