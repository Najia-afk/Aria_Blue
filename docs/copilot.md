# A copilot for your copilot

**You code with Claude or Copilot. They hand work to Aria, and she does it in her own world: with her memory, her team and her lab. Then she writes back.**

![The path of one question, lit up in the architecture diagram: from your editor into the chat engine, to Aria, on to her skills and the database, and down to her model gateway and the model](images/copilot-trace.png)

*One real question, as Aria's dashboard drew it from her records. It came in from the editor. She used three tools, one of them did not exist, and she thought four times. The faint boxes are not on the path her records show for it.*

## The same conversation, on both sides

| In VS Code | On Aria's own page |
|---|---|
| ![VS Code: Copilot calls the tool ask_aria and shows her answer](images/copilot-vscode.png) | ![Aria's chat page: the same question and answer, with her three tool calls, one of them marked as an error](images/copilot-chat.png) |
| Your assistant sees a question and an answer | You see how she got there, mistakes too, and can go on writing in the same chat |

## How it works

1. **You say it in your own words:** *"Let Aria build this and test it."*
2. **Your assistant hands it over** and gets a session number. It can do other things meanwhile.
3. **Aria works as she likes:** alone, in her lab, or with her own agents. On the way she leaves a short line, such as *"I am testing it with two of my agents, look again in five minutes."*
4. **At the end she gives her answer.** Your assistant reads it and puts the code in place. She never touches your files herself.
5. **You go on in the same session:** *"Tell her to add a test."* She knows what was said.

If the connection drops, she keeps working. If something was not tested, the answer says so: her server counts the runs in the lab, so "tested" does not rest on her word.

## Why not just ask the assistant?

| Your assistant | Aria |
|---|---|
| Sees your project and changes your files | Sees only what it is told, and changes none |
| Usually starts each project fresh | Remembers decisions, lessons and what you did together |
| Works while you wait | Can take a job, share it with her agents and finish it later |
| Runs code on your computer | Runs code in a closed container, away from your files and your network |

They are good at different things. That is the idea.

## Start in three steps

1. Set `ARIA_EDITOR_ACCESS=true` in `stacks/brain/.env` and recreate `aria-api`.
2. Add the MCP server `http://localhost:8088/api/editor/mcp` to your editor, with the key `ARIA_EDITOR_KEY` from the same file.
3. Say: *"Ask Aria what she is working on."*

Every detail, also for Claude Code, Continue and as a chat model in the model list: **[Aria in your code editor](operations/editor.md)**.

## Where the limits are

- **It is new.** Questions and small scripts work. Longer jobs depend on her model.
- **She thinks with free models by default.** They are sometimes slow, and there is a limit of requests a day. When it is used up, she says so, and your assistant does the job itself.
- **Your words go to her model provider**, as in every chat of hers. Set `private` for sensitive code: her copy of the chat is erased. It does not change what the provider receives.
- **She does not drive your editor.** Why, and how somebody could build it: [full agent mode](operations/editor.md#full-agent-mode-not-built-yet).
