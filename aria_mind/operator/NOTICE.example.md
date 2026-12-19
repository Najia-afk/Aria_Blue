<EXAMPLE ONLY: the server never reads this file. Copy it to NOTICE.md in this folder, then replace every line.>
<The head of NOTICE.md (operator_notice_head_chars in aria_engine/config.py) closes every scheduled prompt of a non-isolated agent, as written. Keep it under 25 lines.>
<It goes to the model provider and to the agent that writes public posts: no key, token, network address or absolute path, no value written as name=value under a name that holds key, token, secret or password (one such line and the server adds nothing), and nothing that may not be public.>
<Check before the restart: python -m aria_engine.operator_notice prints what a scheduled session will receive, a line that starts with CUT when the file is longer than the head, or REFUSED with the line.>
<NOTICE.md holds the current notice only: before writing a new one, move the old file into archive/ under the date of its label. An answer arrives as the artifact named in the last line of the block.>

<What was believed and what is true: one fact per line.>
- <fact>

<What changed in this deploy: one line per changed tool, argument, result or job text.>
- <tool or job>: <old sentence> -> <new sentence>
