# First steps

Ten minutes with Hikma on made-up data. Nothing on your computer is read or changed, and no special hardware is needed.
You need Linux or macOS, Python 3.11 or newer, and [pipx](https://pipx.pypa.io/).

## 1. Start the demo

```bash
pipx install git+https://github.com/specOper99/hikma
hikma demo
```

Open <http://127.0.0.1:8099>. You see the Overview of an invented machine with a chat model loaded and nothing drawing.

## 2. See what fills the memory

On these machines the graphics chip uses ordinary memory, so everything shares one budget. The large number on the
Overview is what is in use now, and the coloured bar under it shows who uses it. Most of Hikma is about this bar.

## 3. Change what the machine is ready for

Press **Video** under *Mode*. Hikma says beside the button what it did, and the bar changes. Press **Chat** to go back.

## 4. Make a picture

Open **Create**, choose a workflow, write what you want to see and press the button at the bottom. A line at the top
of every page now shows the job and the time it still needs. When it is done, the picture is in the **Gallery**.

If a job would not fit beside the chat model, Create says so before you start it.

## 5. Find your way

Press `/` and type a few letters of anything: a page, a model, an action. Press `?` for all the keys.
The sliders button at the top is **Customize**: colours, text size, language, and a simple view with fewer pages.

Stop the demo with Ctrl+C in the terminal.

## Next

On your own server: [set it up](setup.md), then `hikma doctor` says what is ready and what is missing.
[What each page is for](user-guide.md) is there to look things up in.
