# Hikma for AI assistants (MCP)

`hikma mcp` offers the dashboard to an AI assistant as a set of tools, over the Model Context Protocol. An assistant
that works on the machine (Claude Code, OpenCode, any MCP client) can then see what is running, book the GPU before
heavy work and start one of your tools, without composing shell commands or reading their output.

It is a small program that the assistant starts and talks to on its standard input and output. It keeps no state of
the server and does nothing by itself: each tool is one request to the running dashboard, which applies the same
rules as for anybody else. A booking by someone else, too little memory or a chat model that is answering are
refused in the same way, and the refusal tells the assistant to wait or to ask you.

## Setting it up

Claude Code:

```bash
claude mcp add hikma -- hikma mcp
```

Any client that reads a list of MCP servers:

```json
{ "mcpServers": { "hikma": { "command": "hikma", "args": ["mcp"], "env": { "HIKMA_MCP_NAME": "Coding session" } } } }
```

| Variable | Meaning |
|---|---|
| `HIKMA_MCP_NAME` | the name this assistant's actions and bookings appear under (default: "AI session" and four letters) |
| `HIKMA_URL` | the dashboard to talk to; default is the one on this machine |
| `HIKMA_TOKEN` | an API token (System → Access), needed for a dashboard on another machine; its role applies |

## The tools

| Tool | What it does | Changes something |
|---|---|---|
| `status` | mode, services, loaded chat model, ComfyUI's job, memory, alerts, the booking | no |
| `now` | everything that runs, with progress, memory, energy, expected end, and what slows it down | no |
| `gpu` | who has booked the GPU, what uses it, how long ago the chat model last answered | no |
| `gpu_wait` | waits (up to 10 minutes a call) until nobody else has the GPU | no |
| `gpu_claim`, `gpu_release` | book the GPU for a while, and end the booking | yes |
| `models` | what each chat model needs and whether it fits now; notes, last use, speed | no |
| `ledger` | finished jobs and tool runs with time, peak memory and energy | no |
| `events`, `checks` | the activity log; the health checks with their fixes | no |
| `model_updates` | newer models than the ones installed: replaced files, newer versions, what is worth a look | no |
| `model_updates_check` | start that check (reading the model pages uses the GPU: only when asked) | yes |
| `side_by_side` | the last runs of two chat models on the same prompts: answers, speeds, the owner's picks | no |
| `side_by_side_run` | have two chat models answer the same prompts, one after the other (minutes of GPU: ask first) | yes |
| `tools`, `tool_log` | your tools with their forms and latest runs; what a run printed | no |
| `tool_run`, `tool_cancel` | start a tool or add it to the queue; stop one | yes |
| `tool_answer` | answer the question a running tool asks before it goes on, as the user says | yes |
| `mode`, `model` | switch chat/video/on/off; load or unload a chat model | yes |

The tools that change something carry the protocol's hints for that, so a client can ask you first. The booking an
assistant makes goes with its later actions by itself. "Anyway" (`over`) is sent only when the assistant asks for it
by name, and its description says to do so only after you agreed.

## The same from a script

```bash
hikma gpu wait --minutes 30                   # returns once nothing uses the GPU and nobody else has booked it
hikma gpu claim 45 benchmarks --as bench      # prints the booking's id
HIKMA_CLAIM=<id> hikma mode video             # the holder's own commands pass
hikma gpu release --as bench
```
