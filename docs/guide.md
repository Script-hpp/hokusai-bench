# Hokusai, step by step

[Back to the README](../README.md)

## 1. Start

1. [Install the app](../README.md#install) and open it.
2. **My PC** suggests a model that fits your PC, and a smaller one for a quick start. **Download and set up** gets the AI engine (llama.cpp) and the model.
3. Press **Open Volta** and give it a folder. With several models, let **Darwin** find the best one. More models are under **Models**.

A model needs between 2 and 25 GB on your disk. Plug in the charger before anything is measured.

## 2. Darwin: which model fits?

![The race of six models on one laptop](images/darwin.webp)

Say whether you want it fast, balanced or strong, then start. The models on your PC race against each other, and Darwin takes the strongest one that is fast enough for you, not simply the fastest.

It also proposes a version (quantization). For that it reads only the file headers on Hugging Face, so this part is an estimate and is marked as one. With a graphics card of its own, Darwin tries how much of the model belongs on the card.

Volta marks Darwin's choice in its list of models.

## 3. Volta: let a model work on your project

![Volta after an order, with the map on the right](images/volta.webp)

1. Open **Workspace**, choose a folder or create a new project.
2. Write what you want. Small, clear orders work best.
3. Volta asks before it changes files or runs commands. You can allow both for the session.

| You want to | Do this |
|---|---|
| add something while it works | write it, Volta reads it before the next step |
| hand it a file | type `@` and the name |
| show it a screenshot | paste it with Ctrl+V. The model needs to see pictures, the list says which do |
| know why it did something | follow the lines in the **map** upwards |
| take something back | click the card and undo it, or undo the whole order below the answer |
| let it think longer | open the wave next to the model. *Answer now* ends the thinking |
| give it more room | choose the context next to the model. The list shows how many tokens fit into your memory |
| connect Blender or another program | `/mcp`. Volta finds the MCP servers your other programs already use |
| see all commands | `/help` |

Volta opens the web pages and browser games it builds by itself, clicks through them, reads the errors and looks at the picture. For that it uses your Chrome, Edge, Brave, Chromium or Firefox without a window. The page gets no internet and none of your logins.

When a tool returns a picture, a model that can see gets it too. For the first one the model loads once more.

### In the terminal

![Volta in the terminal](images/terminal.webp)

The command comes with the app. On Windows and macOS, and with the AppImage, open the app once, then open a new terminal. `hokusai` opens Volta in the folder you are in, `hokusai --continue` goes on with the last talk. The commands are the same. Esc stops an order, Ctrl+D leaves.

## 4. Euler: 3D objects from a sentence

Install [Blender](https://www.blender.org) first. Open **Studio** and write what you need, for example "a small red fire engine". Euler looks for the closest template and the model changes it. Then go on with "make the ladder longer". The wave sets the level of detail. *Export GLB* gives you a file for a game engine.

**Build freely** lets the model write the Blender code itself. It is the default with Qwen4 35B on Linux and takes minutes. Every state becomes a draft, and the model picks the best one. You can take another draft on the right, or stop early with *Good enough*. Small models do better with templates, and Euler says so before it starts. On Linux the code runs locked in, without your files and without internet. Where that is not possible, Euler asks you first.

## 5. Kepler: test your models

Open **Benchmark**, choose what the model should be good at, how thorough the test is, and which models take part. They run one after another. You can stop at any time, finished tasks are saved.

| Suite | What the models have to do |
|---|---|
| **Speed** | Read and answer, with empty and with full context |
| **Quality** | Logic, JSON, code checked by hidden tests, long texts, images |
| **Tool use** | Single calls, chains, parallel calls, recovering from errors |
| **Pixel art** | Draw on a canvas, pixel by pixel |
| **3D scenes** | Build a snowman, a house, a rocket. Nothing may float |
| **Vector design** | Icons and logos as SVG, still legible at 32 px |

The pictures hang in the **Vernissage**, the points stand in the **Leaderboard**. Code does the grading. A second opinion from a local vision model is shown next to the points and never mixed into them.

The **PC score** under *My PC* uses the same files and settings on every PC. 100 points are about 10 tokens per second. What was not measured says so and never counts as 0.

## What Volta may do

Choose it next to the model, or press Shift+Tab in the terminal.

- **Asks first**: you see every change and every command before it happens.
- **Edits freely**: changes files right away and asks before commands.
- **Auto**: also runs commands. It checks each one first and asks when one deletes files, throws away work in Git, needs the internet, or cannot be read. On Windows and macOS commands are not locked in, so there it asks more often.

- **Plans first**: for long orders, see below.

## Long orders

Small models lose the thread when a chat grows long. For a bigger job choose *Plans first*, or write `/plan` and then the order. Volta only reads at first and hands you a plan of two to twelve parts. Each part has a title, what to do, and a command that checks it. Change, remove or add parts, then start.

Volta works on one part at a time, each with a fresh chat that holds only the goal, the plan and the results so far. It runs the check of the part itself and repairs what fails, up to three times. If a part still does not pass, it stops and you decide: go on, change the plan, or leave the part out. The plan is saved, so it also goes on after a restart. A part without a check counts as finished when the model says so.

## Skills

A skill is a short instruction for work that comes again, for example how you publish a release. It is a folder with a `SKILL.md` in the format of Claude Code:

```
---
name: release
description: How we build, test and publish a new version
---
1. Run the tests …
```

Volta sees the names and descriptions and loads the text when it fits. You start one yourself with `/release`. After a job that went well, `/learn` lets Volta write down how it was done. Skills are found in `.volta/skills` and `.claude/skills` of the project, in `~/.claude/skills`, and in your own folder, which the app shows under *Tools*. A skill gives no extra rights. Skills of a project you downloaded are text written by others, so read them first.

## Hooks

A hook is a command of your own that runs by itself at a fixed moment, for example `cargo fmt` after every change. Add one in the app under *Tools*, or in the terminal with `/hooks after-edit cargo fmt`. `/hooks` alone lists them.

A hook gets JSON on its standard input and can say no with exit code 2: before a change it stops the change, and when Volta is done it sends Volta back to work. The format is the one of Claude Code, so you can paste hooks written for it. Hooks run with your rights and without asking, so add only commands you trust.

## Updates

When there is a new version, the app shows a button at the bottom left, and the terminal says so. In the terminal, `/update` or `hokusai update` installs it. Hokusai checks the file against the SHA-256 checksum on GitHub first. To turn the daily question off, write this into `bench.toml`:

```toml
[updates]
check = false
```

## If something goes wrong

| Message | What to do |
|---|---|
| "needs about … GB of free memory" | Close other programs, take a smaller model, or a smaller context. |
| Loading takes minutes | The memory is nearly full. Close other programs and try again. |
| "not supported" in a result | The model lacks that ability, for example pictures. It does not count as 0. |
| "has not answered for a minute" | An MCP server is silent. Look into that program, or stop the call. |
| Windows or macOS blocks the app | See [Install](../README.md#install), the builds are not signed yet. |

## Command line

```bash
uv tool install .            # or: pipx install .
bench llama install          # pinned llama.cpp build (Vulkan, Metal or CPU)
bench models pull qwen3-1.7b # a reference model
bench score --quick          # PC score
bench run --suite quick      # benchmark, opens the vernissage at the end
bench darwin                 # the race, the version and the settings
hokusai ~/my-project         # Volta in your terminal
bench serve                  # an OpenAI-compatible address for your editor, only on this PC
```

<details>
<summary><b>All important commands</b></summary>

| Command | What it does |
|---|---|
| `bench detect` | Hardware, memory, llama.cpp, models found |
| `bench llama [install]` | Download and verify the pinned llama.cpp build |
| `bench models list / pull / search / verify` | Reference set, Hugging Face search, downloads, SHA-256 checks |
| `bench score` | PC score with the reference models |
| `bench run` | Benchmark: `--suite quick\|standard\|full\|A,B,…\|quick:E,F`, `--models`, `--offline` |
| `bench duel` | Two artists, same commission, played back side by side |
| `bench jury <run>` | Rate the pictures of a run with the local vision model |
| `bench report <run …>` | Build the vernissage from one or more runs |
| `bench canvas` / `bench mcp` | Live easel in the browser / the MCP workbench for your own agents |

CLI output and most docs are in German. The app is in English.

</details>
