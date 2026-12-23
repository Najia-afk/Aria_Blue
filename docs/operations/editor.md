# Aria in your code editor

*What it looks like, with pictures: [A copilot for your copilot](../copilot.md). This page is the set-up.*

You can use your own Aria from VS Code, Continue and other editors. It is optional and off at first. There are two ways, and you can use both.

| Way | What you get | Good for |
|---|---|---|
| **A chat model** | Aria stands in the list of models, twice: once she remembers the chat, once she does not. You talk to her as on the chat page: she answers with her memory, her tools and her web access. | Asking her about your code, your project, her work |
| **A toolbox** (MCP) | The agent of your editor keeps its own model and can ask Aria, search her memory, and read or create tickets. | Coding with a strong model that knows what Aria knows |

**What she does not do:** she does not edit files or run commands on your computer. The editor offers her its tools, and she leaves them alone. Why, and how it could be built: [the last part](#full-agent-mode-not-built-yet).

## Switch it on

1. In `stacks/brain/.env` set `ARIA_EDITOR_ACCESS=true`.
2. Recreate the API: `docker compose --env-file stacks/brain/.env -f stacks/brain/docker-compose.yml up -d aria-api`.
3. Look: `http://localhost:8088/api/editor/v1/models` shows two models, `aria` and `aria-private`.

**The address.** `http://localhost:8088` is the web address of a new installation. When Aria runs on another machine of your network, write that machine's address and port. Never make it reachable from the internet ([SECURITY.md](../../SECURITY.md)).

**The key.** `ARIA_EDITOR_KEY` in the same file, made for you by `make check-env`. It opens only this door. Every program sends it as `Authorization: Bearer <key>`; an editor calls it the API key. An older settings file has none: add one, `openssl rand -hex 32` makes it. While it is empty, whoever reaches the address can ask her, as with the dashboard. The dashboard itself has no login, so the key protects this door and not the house.

## Aria as a chat model

You choose for each chat what she keeps:

| Model | The chat | For |
|---|---|---|
| `aria` | Is kept on your machine, like one of the chat page. You find it there and can go on; she can learn from it and remember it later | Coding together, decisions, how you like things done |
| `aria-private` | Is erased after each answer. Only the fact and the time stay | Sensitive code, work of a customer |

Both send the words to her model provider, as every chat does: `aria-private` is about what stays with her, not about what leaves the machine.

### VS Code

1. Run **Chat: Manage Language Models**, then **Add Models**, **Custom Endpoint**. Choose a name, your key, and **Chat Completions**.
2. VS Code opens `chatLanguageModels.json`. Fill in the model:

```json
[
  {
    "name": "Aria",
    "vendor": "customendpoint",
    "apiKey": "${input:ariaKey}",
    "apiType": "chat-completions",
    "models": [
      {
        "id": "aria",
        "name": "Aria",
        "url": "http://localhost:8088/api/editor/v1/chat/completions",
        "toolCalling": true,
        "vision": false,
        "maxInputTokens": 32000,
        "maxOutputTokens": 8000
      },
      {
        "id": "aria-private",
        "name": "Aria (private)",
        "url": "http://localhost:8088/api/editor/v1/chat/completions",
        "toolCalling": true,
        "vision": false,
        "maxInputTokens": 32000,
        "maxOutputTokens": 8000
      }
    ]
  }
]
```

3. Choose **Aria** in the model list of the chat.

`toolCalling` is only there because VS Code hides a model without it. She answers in words and code blocks, also in agent mode. In a window on a remote machine (SSH) a Copilot session takes only models with a public HTTPS address: use a window on your own machine, or the toolbox below, which works there too. VS Code's own page: [Add model providers](https://code.visualstudio.com/docs/agent-customization/model-providers).

### Continue

In `config.yaml`:

```yaml
name: Aria
version: 1.0.0
schema: v1
models:
  - name: Aria
    provider: openai
    model: aria
    apiBase: http://localhost:8088/api/editor/v1
    apiKey: YOUR_ARIA_EDITOR_KEY
    roles: [chat]
  - name: Aria (private)
    provider: openai
    model: aria-private
    apiBase: http://localhost:8088/api/editor/v1
    apiKey: YOUR_ARIA_EDITOR_KEY
    roles: [chat]
```

Keep the role `chat` only. With `autocomplete` every pause in your typing would ask her.

### Any other program

Everything that speaks the OpenAI chat format works: base address `http://localhost:8088/api/editor/v1`, model `aria` or `aria-private`.

## Aria as a toolbox (MCP)

The address is `http://localhost:8088/api/editor/mcp`, of the type "streamable HTTP".

| Tool | What it does | Costs a model request |
|---|---|:---:|
| `ask_aria` | Asks her; she thinks with her own tools and answers. The chat is kept on her chat page; with `private` it is erased after the answer | yes |
| `build_in_lab` | She writes code, runs it with tests in her lab, repairs it, and answers with the code. The server adds how many runs there were and whether the last one worked | yes, several |
| `follow_aria` | Her final answer, or that her session is still going on; also stops her | no |
| `run_in_lab` | Runs your Python code in her lab and gives back the output | no |
| `search_memory` | Searches her memory by meaning, without personal memories | no |
| `find_tickets`, `read_ticket` | Shows her tickets and goals | no |
| `create_ticket` | Gives her work for later | no, not at once |

**VS Code:** run **MCP: Add Server**, choose **HTTP**, give the address and the name `aria`. Or in `.vscode/mcp.json`:

```json
{
  "inputs": [{ "id": "ariaKey", "type": "promptString", "description": "ARIA_EDITOR_KEY", "password": true }],
  "servers": {
    "aria": {
      "type": "http",
      "url": "http://localhost:8088/api/editor/mcp",
      "headers": { "Authorization": "Bearer ${input:ariaKey}" }
    }
  }
}
```

**Claude Code:** `claude mcp add --transport http aria http://localhost:8088/api/editor/mcp --header "Authorization: Bearer $ARIA_KEY"`

**Continue**, in `config.yaml`:

```yaml
mcpServers:
  - name: Aria
    type: streamable-http
    url: http://localhost:8088/api/editor/mcp
    requestOptions:
      headers:
        Authorization: Bearer YOUR_ARIA_EDITOR_KEY
```

Then try: *"Search Aria's memory for what we decided about the database."* Or: *"Let Aria build a parser for this format in her lab, then put it into my project."*

**She works on her own, and you get her last word.** Think of her as a copilot of your copilot:

1. Your assistant gives her a task and gets a **session number**.
2. She does it as she likes: alone, in her lab, or with her own agents. When she handed something on, her engine wakes her as soon as it is back, and she finishes.
3. Your assistant sees none of that. `follow_aria` gives it the short line she left on the way, such as *"I am testing it with my agents, look again in five minutes"*, and at the end her **final answer**.
4. With the number as `session` it can ask her something in between, or go on later: she knows what was said.

A dropped connection changes nothing. The call answers after `wait` seconds at the latest (45 unless set), so an assistant can do other things meanwhile. You see the whole way on her chat page and can write there too. A private chat is erased when everything is done; its answer is given once.

**Let your assistant ask her by itself.** One rule in the instructions of your assistant is enough, and she works like its sub-agent: it leads and edits your files, she writes and tests in her lab. For GitHub Copilot on your machine the file is `~/.copilot/copilot-instructions.md`, for Claude Code `~/.claude/CLAUDE.md`, for one project `AGENTS.md` in its folder:

```markdown
- Before you create a script, call `build_in_lab` of the MCP server `aria`: send the task and all she needs to know, for she sees no file.
  She writes and tests it; you read her code, put it in place and check it there. Small edits do not need her.
- When I say "ask Aria", pass my question to `ask_aria` and show me her answer.
- She answers with a session number and works in her own way. While her session goes on, look with `follow_aria`; never give the same work twice.
  Use the number to ask or add something. If there is no answer in the end, do it yourself and say so. Never send her keys; set `private` for sensitive code.
```

**Her lab** is a container of its own ([stacks/sandbox](../../stacks/sandbox/README.md)): Python with common packages, no key, no way into the database or your network, and the internet only through a filter. Code that holds a key or a password is refused there.

## Good to know

- **She is slow compared with a coding model.** One question is a whole turn of hers, with her own tools: from some seconds to a few minutes. While she works the connection is kept alive; you see the answer when it is complete. If your editor gives up on `ask_aria`, raise its time limit for MCP tools.
- **Every question uses her free requests of the day**, from the share of your own chat ([how it is shared](configuration.md#api-keys)). Some editors also ask the chosen model for a title of each chat. Choose another model for such small tasks where the editor lets you.
- **Stop works:** when you press stop, her turn ends.
- **One conversation is one chat** with the model `aria`, also when the editor sends it anew each time. Its first message is its mark, so two conversations that begin with the same words become one.
- **Where your code goes.** What you ask her goes to the model provider she uses, as in every chat. What the toolbox gives your editor goes to the provider of your editor's model. That is why `search_memory` leaves personal memories out. Tickets are shown as they are: put nothing private in them.
- **What she gets of a conversation:** the last 20 messages up to 60,000 characters, and of a very long question the last 90,000. The editor's own instructions, its tools and pictures are left out.

| You see | Do this |
|---|---|
| 404 "Editor access is off" | Set `ARIA_EDITOR_ACCESS=true` and recreate `aria-api`: a restart does not read the file |
| 401 | The key is missing or wrong: `ARIA_EDITOR_KEY` of `stacks/brain/.env`. Without one, port 8000 wants `ARIA_API_KEY` |
| 403 "A web page may not…" | The program runs inside a web page; only editors and programs may use this |
| An answer about the allowance | Her free requests are used up; they come back at midnight UTC |

## Full agent mode: not built yet

Here Aria would drive the editor's tools herself: read a file on your computer, change it, run the tests, go on. This part is for someone who wants to build it. Contributions are welcome ([CONTRIBUTING.md](../../CONTRIBUTING.md)).

**Why it is harder.** Her turn runs from start to end on the server, in `ChatEngine.send_message` (`aria_engine/chat_engine.py`): the model asks for a tool, the engine runs it, and so on until there is an answer. A tool of the editor runs somewhere else, between two HTTP requests. So her turn has to stop in the middle, wait, and go on with the result.

**What it costs.** A coding task takes 20 to 50 model calls. With free models that is many minutes and a good part of the day's requests. It becomes useful with a fast model.

### The short way: her memory, the editor's hands

Do not run her turn at all. Take the request of the editor with its tools, put her identity and the memories that fit in front, send it on to the model gateway (LiteLLM), and stream the answer back unchanged, tool calls too. The editor runs its tools and calls again.

- **For:** no change of the engine; about one small route beside `chat_completions` in `src/api/routers/editor.py`, offered as a second model such as `aria-code`.
- **Against:** she has none of her own tools in it. It is her memory and her manner with the hands of the editor.
- **Mind:** the call goes through the gateway and counts in the allowance ([decision 0010](../decisions/0010-every-model-call-goes-through-the-litellm-proxy.md)); recall as reader `agent_work`, so that nothing personal goes out.

### The full way: one turn over several requests

1. **Offer the tools.** Add the editor's tools to those of the turn under a name of their own, such as `editor__edit_file`, so that none can take the place of one of hers.
2. **Stop.** When the model calls such a tool, run her own calls of the same round first and store their results. Then answer the editor with `finish_reason: "tool_calls"` and keep the turn as waiting.
3. **Go on.** The next request brings messages with the role `tool`. Find the waiting turn by `tool_call_id`, check that it belongs to this conversation, add the results, and go on in the same turn.
4. **End what nobody continues.** A waiting turn needs an end after some minutes, or it blocks its chat (`active_turns`, `aria_engine/durable_turns.py`). A private chat must not be erased while its turn waits.
5. **Count rounds and time** over the whole turn, not for each request.

**Rules that must hold:** what a file or a command says is data, never an order to her. The editor asks the person before it acts; her server must not switch that off. No key and no personal memory goes into the arguments of a tool on another machine.

**Tests it needs:** both kinds of tools in one round; a result that belongs to another conversation; an editor that never comes back; stop in the middle; two editors at once. The bench is there: `tests/unit/test_editor_postgres.py` runs the real engine on a throw-away database with a stand-in for the model.
