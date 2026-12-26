# Hokusai Lab

<p align="center">
  <b>Find the best local LLM for your PC, and work with it right away.</b>
</p>

<p align="center">
  <img src="docs/images/same-task.webp" width="100%" alt="The same three tasks by four local models. Qwen3 4B leaves out the walls of the house (49 of 100 points) and its snowman floats in pieces (13). Qwen3.5 9B, gpt-oss 20B and Qwen3.6 35B A3B solve both with 93 to 100 points. All four draw a fire monster, with 87 to 98 points.">
  <br><sub>Same task, four local models, all on one laptop. One attempt each, points from the automatic check. For the monster the models put together and colour ready-made parts.</sub>
</p>

<p align="center">
  <a href="https://github.com/Script-hpp/hokusai-bench/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/Script-hpp/hokusai-bench?style=flat-square&color=0b4a7a"></a>
  <img alt="Windows, macOS, Linux" src="https://img.shields.io/badge/Windows%20·%20macOS%20·%20Linux-0b4a7a?style=flat-square">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-0b4a7a?style=flat-square"></a>
  <img alt="No telemetry" src="https://img.shields.io/badge/telemetry-none-0b4a7a?style=flat-square">
</p>

<p align="center">
  <a href="#volta"><b>Volta</b></a> ·
  <a href="#darwin"><b>Darwin</b></a> ·
  <a href="#euler"><b>Euler</b></a> ·
  <a href="#kepler"><b>Kepler</b></a> ·
  <a href="#install"><b>Install</b></a> ·
  <a href="docs/guide.md"><b>Guide</b></a>
</p>

---

Hokusai Lab is a free, open-source desktop app for Windows, macOS and Linux. It runs AI models (GGUF files, with llama.cpp) on your own PC, without an account and without a cloud.

- **Find:** [Darwin](#darwin) races models on your PC and picks the version and settings that suit it.
- **Compare:** [Kepler](#kepler) gives every model the same tasks: speed, logic, code, tool use, SVG icons, pixel art and 3D scenes.
- **Use:** [Volta](#volta) is a coding agent for your own folders, and [Euler](#euler) builds 3D objects in Blender from one sentence.

<p align="center">
  <img src="docs/images/hero.webp" width="100%" alt="Hokusai. Volta works on a real order: on the left every tool call appears in the talk, on the right a map grows with one card for each step. A wave breaks below the window.">
</p>

## Volta

![Volta after an order. On the left the talk with the model, on the right a map in which each card is one step and each line means: this led to that](docs/images/volta.webp)

A coding agent. Give it a folder and an order, and it reads, changes, builds and tests. The **map** shows what led to what, and you can undo a single change or everything.

The picture is a real order: a small Rust program with tests, written by Qwen4 35B on a laptop without a graphics card of its own in four and a half minutes. Models of this size are good at small and medium orders and get lost in very large ones.

Volta opens the web pages it builds and checks them, uses Git, reads screenshots, looks things up on the web when you allow it, and connects to [MCP](https://modelcontextprotocol.io) servers such as Blender.

In the mode **Auto** it also runs commands by itself and asks only when one looks dangerous, for example when it deletes files. **Hooks** run your own commands at fixed moments, such as a formatter after every change.

For long orders it writes a **plan** first. You change it, then Volta works part by part and checks each one. **Skills** are short instructions for work that comes again, in the format of Claude Code.

**In the terminal:** `hokusai` starts Volta in the folder you are in.

![Volta in the terminal, with a wave made of coloured blocks](docs/images/terminal.webp)

## Darwin

![Six models race on a laptop. Each is a boat on its own wave, with its measured speed at the end](docs/images/darwin.webp)

Finds the model that suits your PC. The models race on your machine, and Darwin picks the version and the split between graphics card and memory.

## Euler

![A fire engine gains detail as a slider moves from Ripple to The Great Wave, from 7 parts to 105](docs/images/euler.webp)

Builds 3D objects for games from one sentence, and changes them with the next one. Needs [Blender](https://www.blender.org).

## Kepler

![The Vernissage: pictures that local models drew, framed on a gallery wall with the name of the model below each](docs/images/vernissage.webp)

Tests models and your PC: speed, logic, code, tool use, drawing, 3D. Code does the grading, and the pictures hang in a gallery. The 3D scenes are made of simple shapes, so the benchmark does not need Blender.

## Install

[Download the latest release](https://github.com/Script-hpp/hokusai-bench/releases/latest)

| System | File |
|---|---|
| **Windows** | `Hokusai.Bench_<version>_x64-setup.exe` or `.msi` |
| **macOS** (Apple Silicon) | `Hokusai.Bench_<version>_aarch64.dmg` |
| **Linux** | `.AppImage`, `.deb` or `.rpm` |

Then: **Install engine → Download quick set → Measure.** Plan 10 to 55 GB of disk space, depending on your PC (the button shows the size), and plug in your charger. The [guide](docs/guide.md) shows every step with pictures.

<details>
<summary><b>Your system warns you at the first start?</b></summary>

The builds are not code-signed yet.

- **Windows:** "Windows protected your PC" → *More info* → *Run anyway*.
- **macOS:** right-click the app → *Open* → *Open*.
- **Linux AppImage:** `chmod +x Hokusai*.AppImage`, then start it.

Download installers only from the release page of this repository. GitHub shows a SHA-256 checksum next to every file. Compare it with `sha256sum <file>` on Linux, `shasum -a 256 <file>` on macOS or `Get-FileHash <file>` in PowerShell.

</details>

The installer also brings the command `hokusai` for the terminal. On Windows and macOS, and with the AppImage, open the app once first. Only the terminal, without the app, with [uv](https://docs.astral.sh/uv/):

```bash
uv tool install git+https://github.com/Script-hpp/hokusai-bench
hokusai
```

## Questions

**Which local LLM is best for my PC?** That depends on your memory, your graphics card and what you want to do. Darwin measures which model runs well on your PC, and Kepler shows what each one can do.

**Do I need a graphics card?** No. Models also run on the processor or on built-in graphics, only slower. Hokusai shows which models fit your memory before you download them.

**Is this a general leaderboard?** No. The results come from your own PC, and small gaps between two models can be chance. Hokusai says so when two models are level.

## Privacy

There is no telemetry. Models, chats and results stay on your PC. Once a day Hokusai asks GitHub whether there is a new version, and installs it when you click. Volta goes online only after you allow it, and MCP servers you connect follow their own rules. On Linux its commands run in a sandbox. On Windows and macOS there is none yet, so Volta asks before each command.

## Next

- Volta calls Euler, so that one sentence becomes a small game
- A sandbox for Windows and macOS
- Signed installers

## Contribute

```bash
uv venv && uv pip install -e ".[dev]"
.venv/bin/python -m pytest -q              # no model needed
cd app && npm install && npx tauri dev     # the app
```

Results from other laptops help too, above all from Windows and small graphics cards. More: [guide](docs/guide.md), and in German [Volta](docs/volta.md), [Darwin](docs/darwin.md), [requirements](docs/PRD.md).

## License

[MIT](LICENSE). Models keep their own licenses.
