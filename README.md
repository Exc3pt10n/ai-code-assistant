<div align="center">

<img src="kern/ui/logo.svg" width="88" alt="AI Code Assistant logo">

# AI Code Assistant

**The coding assistant that runs on your own PC.**<br>
You describe the task. The app reads the code, edits files, runs the tests and shows you every change.

[![Version](https://img.shields.io/github/v/release/Exc3pt10n/ai-code-assistant?label=version&color=4f46e5)](https://github.com/Exc3pt10n/ai-code-assistant/releases/latest)
[![Linux tests](https://github.com/Exc3pt10n/ai-code-assistant/actions/workflows/linux-tests.yml/badge.svg?branch=main)](https://github.com/Exc3pt10n/ai-code-assistant/actions/workflows/linux-tests.yml)
![Windows 10/11, Linux beta](https://img.shields.io/badge/Windows%2010%2F11-Linux%20(beta)-4f46e5)
[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-4f46e5)](LICENSE)

**English** · [Deutsch](README.de.md)

### [⬇ Download for Windows](https://github.com/Exc3pt10n/ai-code-assistant/releases/latest)

[Installation](#installation) · [Which model?](#which-model) · [Limits](#limits) · [Manual](docs/MANUAL.md) · [What's new](kern/CHANGELOG.en.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/bilder/hero-en-dark.webp">
  <img src="docs/bilder/hero-en-light.webp" width="880" alt="A task in the chat: the app has fixed a bug, shows the changed lines and reports that the tests passed.">
</picture>

*Captured in the app with a sample project. The model's replies are scripted for the screenshots.*

</div>

## Why AI Code Assistant?

- 🔒 **Your code stays with you.** With a local model, code and chat never leave your PC. There is no telemetry.
- ✅ **It checks its own work.** After a change it runs your tests or the compiler. If they fail, the model tries again.
- ↩️ **Everything can be undone.** The state is saved before every task. One click reverts the changes.
- 🎮 **It fits your graphics card.** Browse Ollama's models in the app, see what fits your card and download it. The app picks a suitable context size.

## You decide what happens

Four levels, switchable right at the input field: read only, ask before changes, edit files, or everything without asking.
Especially dangerous commands that the app recognizes are never run, and it asks before risky ones.

<div align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/bilder/ask-en-dark.webp">
  <img src="docs/bilder/ask-en-light.webp" width="680" alt="The app shows a planned change and waits for Change or Decline.">
</picture>
</div>

## Rename without a model

Renaming and moving don't need a language model. Fixed tools do it across the whole project, then the tests run.

<div align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/bilder/rename-en-dark.webp">
  <img src="docs/bilder/rename-en-light.webp" width="680" alt="A function was renamed in eight places across three files, without a model.">
</picture>
</div>

## Measure which model is any good

Let your models solve the same tasks on your PC, including tasks taken from your own project's Git history if you like.
Automatic checks that the model never sees score the results.

<div align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/bilder/compare-en-dark.webp">
  <img src="docs/bilder/compare-en-light.webp" width="480" alt="The Metrics and comparison panel with a choice of tasks and models.">
</picture>
</div>

## What else is inside

| Area | What it does |
|---|---|
| 🐙 **Git and GitHub** | A branch per task, create and watch pull requests and merge them once you agree, solve issues with `/issue`, bot updates with `/updates` |
| 🔍 **Reviews** | `/review` for changes and pull requests, `/security` for vulnerabilities, `/audit` for the whole project before a release |
| 🔗 **Impact** | `/impact getUser` shows what depends on a function, without a model |
| 🌙 **Scheduled tasks** | Regularly or overnight, on a separate branch. `/rollout` brings one change to several projects |
| 🖼️ **Images and files** | Drag screenshots, logs and code into the chat |
| 📊 **Excel** | `/excel` explains formulas and macros as rules or writes them as Python. On Windows, the app tests macros in your Excel |
| 🏢 **SAP** | ABAP Unit without an SAP system, approximated SQLScript, SAP name lookup |
| 🧰 **More special fields** | Built-in plugins for ioBroker adapters, WordPress, HTML/CSS, Office add-ins (VSTO) and JSSDB |
| 🌐 **Servers, database, website** | Look at servers over SSH and change them after asking, query your own database read-only, maintain WordPress pages with `/website` |
| 🐧 **Linux for testing** | Tries programs in an isolated container instead of on your PC, with test databases if you like (optional) |
| 🧩 **Extensible** | Skills, MCP servers, your own helper roles, `AGENTS.md` and `CLAUDE.md` |
| ⌨️ **Headless** | `aica.cmd -p "task"` for scripts |

Automatic test runs cover Python, JavaScript/TypeScript, Go, Rust, Java, C#, PHP and C/C++ with CMake. The **[manual](docs/MANUAL.md)** lists every feature.

## Installation

### Windows 10/11

1. [Open the latest version](https://github.com/Exc3pt10n/ai-code-assistant/releases/latest) and download `AI-Code-Assistant-Setup-….exe`.
2. Double-click and install. No administrator rights and no Python needed.
3. Start it. The app walks you through [Ollama](https://ollama.com/download), the model and your project folder.

> [!NOTE]
> The program is not digitally signed. If Windows says “Windows protected your PC”, continue with **More info → Run anyway**.

### Linux (beta)

You need Python 3.10 or newer and [Ollama](https://ollama.com/download).

```bash
sudo apt install git python3-venv unixodbc    # Debian/Ubuntu
git clone https://github.com/Exc3pt10n/ai-code-assistant.git
cd ai-code-assistant
./start.sh
```

Some features are [Windows only](docs/MANUAL.md#installation-on-linux-beta). macOS has not been tested yet.

## Which model?

You choose. The app shows Ollama's list, most popular first, and does not recommend a model itself. These are the ones we have measured:

| Graphics memory | Measured model | Size | Result |
|---|---|---|---|
| 24 GB | `muse-glimmer-1.5` | 19 GB | 5 of 5 hard tasks, 10 of 20 attempts on a real project |
| 8 GB | `qwen3.5:9b` | 6.6 GB | 33 of 39 small tasks, 3 of 15 hard ones |
| no graphics card | `qwen3.5:4b` | 3.3 GB | 2 of 3 simple tasks, 0 of 5 hard ones, many minutes per task |

*The developer's own measurements with few tasks, not comparable to public leaderboards. 24 GB: RX 7900 XTX, hard tasks in a single run. 8 GB: laptop with an RTX 5050.*

32 GB of RAM is recommended, 16 GB is the minimum. You can also use Ollama's cloud models, but then your code leaves your PC.

## Limits

- **Quality depends heavily on the model.** Small models mostly miss edge cases. For new, difficult problems a large cloud model is better.
- **Passing tests are not proof.** The model usually wrote them itself. Look at the changes before you accept them.
- **The safety rules are not a sandbox.** They catch typical mistakes. For projects you don't know, stay on “Ask before changes”.

## Read more

[Manual](docs/MANUAL.md) · [What has changed](kern/CHANGELOG.en.md) · [Privacy](docs/MANUAL.md#privacy-and-security) · [Report a vulnerability](SECURITY.md) · [Write a plugin](docs/PLUGINS.en.md) · [For developers](docs/MANUAL.md#for-developers)<br>
In German: [Roadmap](ROADMAP.md)

Found a bug or have an idea? Open an [issue](https://github.com/Exc3pt10n/ai-code-assistant/issues).

## License

[AGPL-3.0](LICENSE), Copyright (C) 2026 Sebastian Jansen. Free to use, privately and at work. Code the app writes in your projects is
not covered by this license.
[Details](docs/MANUAL.md#license) · [Third-party components](THIRD-PARTY-NOTICES.md)
