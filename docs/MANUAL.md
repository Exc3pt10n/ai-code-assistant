# Manual

[← Back to the start page](../README.md) · [Deutsch](ANLEITUNG.md) · **English**

As of version 0.60.14 (January 2027). What has changed: [CHANGELOG.en.md](../kern/CHANGELOG.en.md) · What is planned (in German): [ROADMAP.md](../ROADMAP.md)

**Contents:** [Requirements](#system-requirements) · [Installation](#installation-windows-1011) · [Linux](#installation-on-linux-beta) · [How to use it](#how-to-use-it) · [Updates](#updates) · [GitHub](#github) · [Settings](#settings-) · [Web search](#web-search) · [Privacy](#privacy-and-security) · [Troubleshooting](#troubleshooting) · [Limits](#limits-honestly) · [For developers](#for-developers) · [License](#license)

AI Code Assistant is a chat assistant for your software projects. With a local model it runs **entirely on your own computer**. You write what you want. AI Code Assistant searches the project, reads the code, changes files, runs tests and shows you at the end what was changed. You can undo every change with one click.

## System requirements

| | Minimum | Recommended |
|---|---|---|
| Operating system | Windows 10 (64-bit) or Linux (beta) | Windows 11 |
| Memory (RAM) | 16 GB | 32 GB |
| Graphics card (local models) | 8 GB of graphics memory, NVIDIA, AMD or Intel | 16–24 GB |
| Disk | 2 GB for the app + 5–20 GB per model | SSD |
| Model server | [Ollama](https://ollama.com/download) (or an OpenAI-compatible server) | |

Without a suitable graphics card you can use an Ollama cloud model (its name ends in `-cloud`), but then your code
leaves your computer (see “Privacy”).
Optional, only for the respective language: Git, Node.js, Bun, .NET SDK, PHP. **Settings → Programming languages** shows what is missing.
Under “Set up tools” the app downloads it for you after you agree, without administrator rights. It also shows the command to install it yourself.
If there is a newer version of a tool downloaded this way, it appears there under “Newer versions” and can be renewed with one click. If a program from the old version is still running, AICA only deletes that version on a later start.

## Installation (Windows 10/11)

1. **Download the installer:** on GitHub, open the latest version under **Releases** on the right and download
   `AI-Code-Assistant-Setup-….exe`.
2. **Double-click and install.** No administrator rights needed. Python is built in.
   If Windows says “Windows protected your PC”: **More info → Run anyway**. (The program is not digitally signed.)
3. **Start** it from the Start menu or the desktop icon.

On the first start, the app guides you through three steps:

1. It checks whether **Ollama** is running and otherwise shows the download link (https://ollama.com/download).
   Ollama runs the language model on your graphics card and then stays quietly in the background.
2. You choose a model. For a graphics card with 8 GB, **`qwen3.5:9b`** (6.6 GB) is recommended, for 16 GB `gemma4:26b-a4b` (18 GB, not measured yet), for 24 GB **`muse-glimmer-1.5`** (19 GB) and for 4 to 6 GB `qwen2.5-coder:3b` (1.9 GB, not measured on such cards yet). Without a graphics card and with about 11 GB of RAM or more, the app recommends `qwen3.5:4b` (3.3 GB), but simple tasks then take many minutes. One click starts the download.
3. You choose your project folder (or a repository from GitHub).

After that you only work in the chat. The program installs new versions itself (see “Updates”).

**Uninstall:** Windows Settings → Apps → “AI Code Assistant”. Your settings stay in
`%LOCALAPPDATA%\AI Code Assistant` and can be deleted by hand.

**Without the installer** (e.g. for developers): install Python 3.10+, put this folder somewhere and double-click
`AI Code Assistant starten.bat`.

## Installation on Linux (beta)

On Linux you run the app from source. You need Python 3.10 or newer and [Ollama](https://ollama.com/download).

```bash
sudo apt install git python3-venv unixodbc    # Debian/Ubuntu; unixodbc is only needed for database access
git clone https://github.com/Exc3pt10n/ai-code-assistant.git
cd ai-code-assistant
./start.sh
```

The first start sets everything up. The app opens in its own Chrome, Chromium or Edge window, otherwise in your default
browser. Updates come through `git pull`, also from within the app. Settings are stored in `~/.kern`.

Windows only for now: text recognition in images, the notification when a task is done, “Protection against accidents”, the
comparison of old and new after a restructuring, built-in errors for “Test strength”, macros and add-ins in real Office,
one-click memory saving mode and encrypted credentials. On Linux, credentials are stored unencrypted in `~/.kern`;
only your user account can open that folder. macOS has not been tested yet.

**Language:** the app is German on a German Windows and English otherwise. To switch: ⚙ → General → Language.

## How to use it

### Chat and tasks

- **Chat:** simply describe the task, e.g. “Login fails for email addresses with capital letters. Fix it and write a test.”
- **Plan first:** for larger tasks the model suggests a numbered plan before it starts. You approve it, change it or continue without a plan. Under Settings → Workflow you choose whether this happens for every change or never.
- **What may the app do?** You choose this right at the input field, even in the middle of a conversation:
  - *Read only*: answers questions about the project and changes nothing (Ctrl+Shift+M toggles it)
  - *Ask before changes*: shows every change and every command and waits for your OK
  - *Edit files*: changes files directly and asks before running commands
  - *Everything without asking*: commands, web search and uploads you asked for run immediately too. The app still asks before risky steps
- **Choose a project:** at the top left. The menu shows your recent projects, “No project” (just chat, the app sees no files), “Open folder”, “Get from GitHub” and “New empty project”.
- **Conversations (left):** every chat is saved automatically and appears in the sidebar under its project (or under “No project”), with the most recently used project at the top. “+” next to a project starts a new chat there. A click reopens a chat with its project and history, and you can simply continue. “⋯” lets you rename or delete a chat (your project files stay unchanged). “New chat” (Ctrl+N) starts a new conversation where you are. “Undo” still works after a restart.
- **Name files:** type `@` and pick a file. Its content is then sent along with the task.
- **Attach screenshots and files:** paper clip next to the input field, **Ctrl+V** (e.g. a screenshot from the clipboard) or drag a file into the window. Click an image to enlarge it. With several images, browse with the arrow keys. The model reads text files such as logs, code or CSV directly. Only a model with the property **“sees images”** (🧠 Models) can see images. If yours cannot, **AI Code Assistant reads the text from the image** (Windows text recognition, the same as in the Snipping Tool; nothing extra to install, everything stays on your computer) and passes it to the model. That is enough for error messages, logs and code on screenshots; layout, colors and graphics are lost. You can unfold the recognized text in the chat. To turn it off: ⚙ → Workflow → “Recognize text in images”. Attachments stay on your computer (data folder `anhaenge/`, deleted after 60 days) and do not end up in the project.
- **Save files from the project:** “Give me the file” or “Offer me the package here” puts the file into the chat as a card. **Save as …** copies it to a place of your choice, **Show in folder** opens its folder. This works for files in the project folder; the model packs a whole folder as a ZIP first. What gets saved is the state at the moment you click. When AICA itself builds a package with a command (e.g. with `npm pack`), the card appears on its own. The package is then in the data folder under `pakete/` instead of in the project and does not count as an open change. You delete old packages there yourself.
- **Step in while it works:** just keep writing. **Enter** (“Pass on now”) gives the model your hint before its next step, **“Afterwards”** makes it a separate task that follows.
- **Several tasks:** further tasks go into the queue and run one after another. While a task is running, you can read other conversations and already give them their next task.
- **Messages between chats:** when you ask for it, the model passes a result on to another chat. The message waits there until you let the model work on it; nothing starts on its own, and it never replaces your approval. Name the recipient, or type `@` to pick a project or a chat. It only goes to another project after you confirm. If you give the exact text (“Send the chat Login this message: …”), the app sends it at once, without the model.
- **Project notes:** the model remembers short findings, for example which test command works, and knows them in the next chat. You see every new note and can change it, delete it or turn the feature off. Scheduled runs only get notes you wrote or accepted. Notes stay on your computer, not in the project. Anything that looks like credentials is not saved.
- **Notification when done:** Windows tells you when a task is finished or a question is waiting. Only when the window is in the background, and you can turn it off.

### Interface and models

- **Environment (right, button ◫ at the top):** sections you can fold, arrange freely via the gear icon, with a second column via “Advanced”. It shows the model's plan, background tasks, the project with its Git branch and open changes, the active model, what the current or last task changed and tested (click a file to see the difference, earlier tasks are collapsed), and how full the context is. The optional “System” section shows processor load and clock, memory (including Ollama's share), graphics card, graphics memory and free disk space every 2.5 seconds. Temperature, power and fan of the graphics card come from the NVIDIA or AMD driver. You can switch the Git branch there with one click.
- **Programs keep running:** if the model starts an application or a web server, it keeps running after the task. You see it on the right under “Environment”, also from other chats, and end it with one click. If a program names an address on your PC, “Open” shows it in the browser. It ends with the app at the latest, with “Stop” or an error in the same task, and at the end of the task if write protection is on.
- **Width of the sidebars:** drag the edge of the sidebar on the left or the environment on the right. The width is remembered, and a double-click on the edge restores the default. On the keyboard: reach the edge with Tab, then use the arrow keys (larger steps with Shift), Enter for the default. The chat always keeps enough room.
- **Switch the model:** click the model name at the top right.
- **🧠 Models (bottom left):** shows all installed models with their size, abilities (e.g. “thinks”) and whether they are in graphics memory right now. There you can use models, unload them, delete them and download new ones (with progress and “Cancel”). A list of recommended models shows whether they fit your graphics card. For the active model you set the context size and thinking.
- **Context display:** below the input field you see how much of the context is used.
- **Context that fits your graphics memory:** if a model does not fit completely into graphics memory with the chosen context size, AI Code Assistant reduces the context automatically (down to 8,192 tokens) and tells you. A model that runs partly on the processor writes several times slower.
- **Stopped or an error?** “↻ Continue” or “↻ Send again” appears below the task. Enter never stops a running task, only the ■ button does.

### View and undo changes

- **Steps:** below every answer you see what AI Code Assistant did (searched, read, changed, ran). Click a step for details.
- **Changes:** at the end there is one box with one line per item: result, changed files, test strength. Click a line for the details. There you can **view** or **undo** the changes. If the branch has an open pull request that does not have the changes yet, the last line says so, with **Upload …**. When a pull request is merged and the chat is already long, **“New chat with summary”** appears there too: the model takes what matters into a new chat, and the old one is kept.
- **Comment on lines:** click a line in the change view, write a comment, collect several and send them together as one task.
- **Restart from here:** at each of your own messages you can reset the conversation, the code or both to the state before it, or branch off a new chat there. The app first shows what you changed yourself.

### Check the result

- **Self-check:** if AI Code Assistant changed something and there are tests, it runs them **itself** before it reports “done”. If they fail, the model gets the real result and fixes the problem. With “fix the bug”, the app already runs the tests beforehand and passes the error message to the model. If there are no tests, it checks whether the project compiles; for Python also whether all names used are defined or imported (this catches the common “forgot the import” error). It also asks the model to try its change with a short **self-test script** (`_selbsttest…`), which is deleted automatically afterwards. For this, the app itself (without a model) splits the task into numbered rules. The script must cover every rule with a comment such as `# R3`, otherwise the app asks for the missing ones. You can turn this off under Settings → Workflow → Checking the result.
- **Second look:** after the self-test passes, the model reads the finished code once more and checks it against your task rule by rule. If it finds a gap, it fixes it. This costs one more model call and can be turned off in the same place.
- **Linters and type checkers:** after every change the checkers found in the project or on your PC run too, for example ruff, mypy, tsc, eslint, go vet, shellcheck, actionlint and language servers. Only new errors go back to the model. Programs from the project folder only run with “Everything without asking” or after you approve them.
- **Test strength:** after the tests pass, the app checks in the background, without a model, how much those tests tell you. In a copy of the project they should fail with the old code and notice deliberately planted bugs. The result (“high”, “medium”, “low”) appears below the result card and in new pull requests. It rates only the tests. It does not show whether the model understood the task correctly, because the model usually wrote the tests itself: in a measurement with hard tasks, only about half of the solutions with the best result were correct (18 of 35). Planted bugs are only available for Python on Windows so far because they need write protection. Everywhere else, the best possible result is “medium”.

  | Language | Tests | Without tests: compile |
  |---|---|---|
  | Python | `python -m pytest` / `python -m unittest` | `python -m compileall` |
  | JavaScript / TypeScript | `npm test`, otherwise `node --test` | `tsc --noEmit` (with `tsconfig.json`) |
  | Go | `go test ./...` | `go vet ./...` |
  | Rust | `cargo test` | `cargo check` |
  | C / C++ with CMake | `cmake --build`, then `ctest` | `cmake --build` |
  | Java | `mvn test` / `gradle test` (also with wrapper) | `mvn compile` / `gradle classes` |
  | C# | `dotnet test` | `dotnet build` |
  | C#, Office add-in (VSTO) | – | MSBuild from Visual Studio |
  | PHP | `composer test` / `phpunit` | – |

  The tools for the respective language must be installed on your computer. If the tests did not run because one is missing,
  the box at the end of the task names it. The app sets up Bun, Node.js, Python, PHP, Git and .NET there with one click and then starts the tests.

- **Look it up instead of inventing it:** the model checks whether a function, hook or property really exists. It reads the packages installed for your project, without the internet. For WordPress and common WordPress plugins, schema.org, OpenUI5 and SAP standard classes, the app downloads the names once if you want (“Set up tools”).
- **Small mistakes without a model:** if an import is missing after a change in Python or TypeScript and there is exactly one source for it, the app adds it itself. In Python it also removes imports at the end that only this change made unnecessary. Files that followed the project's formatting rules before (ruff, black, prettier, ESLint) are formatted that way again. Then it checks once more and takes the fix back if something new fails.
- **Old against new after restructuring (Python, Windows):** The app calls the old and the new version of changed functions with the same inputs and reports differences with an example. `/snapshot price` records the current behavior of a function as a test. Both only cover functions that calculate and do not read, store or send anything, and they run with write protection. They do not show whether the old behavior was right.
- **Stop instead of going round in circles:** if the tests keep failing in the same way despite several changes, the model is told to try another approach. If that does not help, the app stops and the model sums up what is still open.
- **Thorough review:** `/review` checks open changes, files or a branch, `/security` looks for security vulnerabilities. Every finding has a severity, file and line and is verified against the code. Neither changes anything. If the rules of your project ask for such a review before a pull request, the model starts it itself.
- **Full security audit before a release:** `/audit v1.2.3` reads the whole project at a fixed commit and writes the report to `security/audits/v1.2.3.md`. You see beforehand how many requests this takes at least. After an interruption the same audit continues from there. The result stays “offen” (open) until you set it to “bestanden” (passed) yourself. The report describes unresolved vulnerabilities: if the repository is public, AICA warns against uploading it.
- **View and operate web pages:** the model opens local pages of your project in an invisible browser and sees a screenshot, console errors and failed requests. Needs Edge, Chrome, Chromium or Brave. Internet addresses are blocked there. On request it clicks, fills in fields and presses keys; you confirm this first, except with “Everything without asking”. It is blocked with “Read only”.

### Restructure without a model

- **Rename without a model:** “Rename getUser to fetchUser” is done by a fixed tool in seconds instead of minutes: in the whole project, in all common languages, without touching quoted text, comments or longer names (`user` in `username`). The tests run afterwards, and “Undo” works as always. Only what is meant changes: if the name exists more than once, the app asks which one, and it lists unclear places instead of changing them. This is most precise for Python and JavaScript/TypeScript with a language server (“Set up tools”). If the new name already exists, nothing is changed and the model asks. The model can also use the tool in other tasks.
- **Move without a model:** “Move src/a.js to src/lib/” moves the file and adjusts all imports, in Python (absolute and relative imports, `import package.module`, `from package import module`) and JavaScript/TypeScript (relative `import`/`require`/`import()`). The imports of the moved file itself are included, and a missing `__init__.py` in the target folder is created. The tests run afterwards, “Undo” restores everything. References in other languages and in texts (README) are not adjusted.
- **Move and extract functions without a model:** “Move the function `price` from `a.py` to `b.py`” adjusts all imports, “Extract lines 10-20 of `a.py` into a function `discount`” turns them into a function of their own. Both work in Python and, with a language server, in TypeScript. If the behavior could change, everything stays as it is and the app gives the reason. It lists tests that replace something through the old location so you can check them.
- **Rename a parameter (Python):** the parameter is changed in the function header, in the body and everywhere it is passed as a keyword (`gross(100, rate=0.07)`). Texts, comments, `self.rate` and keywords with the same name in other calls stay untouched. The model has a fixed tool for this.
- **What depends on this? (`/impact`)** `/impact getUser` shows, without a model, which files a change affects directly and through other functions, and which tests reach it. `/impact` alone lists circular imports and code that is probably unused; nothing is deleted. Python, JavaScript/TypeScript, PHP, C#, Java/Kotlin, Go, SQL and ABAP are analyzed. Calls through objects (`customer.save()`) and by a framework are not seen.

### Pull requests

- **Pull request at a glance:** failed checks and new comments on the open branch appear in the app. “Fix” turns them into a task in the chat. Nothing is uploaded until you confirm.
- **Pull requests as links:** when an answer mentions a pull request (“PR 12”, “#13”, `owner/name#7`), a click opens it on GitHub. The project's repository is meant, or the one from the task. If more than one is possible, for example with a fork, the number stays plain text. The app does not check whether the pull request exists.
- **Watch pull requests:** `/watch 12` or `/watch` with the address, also for other people's repositories. A tile in the conversation always shows the current state, new comments get their own card. Once the checks are green it offers “Merge”: AICA shows what will be merged and only does it after you confirm. The app fixes failed checks on your own pull requests in your own repositories by itself (can be turned off), asks before every command and uploads nothing. Comments never trigger anything.
- **Review a pull request:** `/review 674` or “Review PR 674” reviews exactly this pull request, also one by somebody else, without switching the branch. `/security 674` looks for security vulnerabilities in it. The report also names failed checks and conflicts. “Post the findings on GitHub” publishes the confirmed findings as comments on the lines. You see the whole text first and confirm it, even with “Everything without asking”. The pull request is never approved or rejected this way.
- **Updates from Dependabot and Renovate:** `/updates` lists the open pull requests of both bots with their checks and the size of the jump. Then you tick which ones AICA should merge. Only those with passed checks, no conflicts and commits that verifiably all come from the bot can be chosen. A self-hosted Renovate without signed commits therefore offers none. If something was added since the list was shown, nothing is merged.
- **Look up packages:** before a new or changed dependency the model looks up everything in one step: installed version, what requires it, known vulnerabilities, lowest version without them, and licence. Name and version go to the package registry and to osv.dev. The licence rating is a help, not legal advice.
- **Migrations:** the model does not change files such as `migrations/0012_name.sql` in passing once they are in the main branch. AICA stops it once and points to a new migration. If you explicitly want the old one changed, that works.

### Work unattended

- **One change in several projects:** `/rollout` takes your open changes, the branch or the last commit and asks which projects should get it. Projects that mention this one in their rules or workflows come first. The model then works through one project after another, each in a separate copy on its own branch. Commands run there without asking, and the question beforehand also names who wrote the change. You apply or discard each result under “Scheduled tasks”. Nothing is uploaded.
- **Scheduled tasks:** daily, on weekdays or every few hours while the app is running. Either read only or in a separate copy; changes end up on their own branch and the app uploads nothing. The model's commands and scripts of the project can still access the network and, except on Windows, other folders. Skills from the project only run if you approved them before.
- **Night shift:** a scheduled task on its own branch runs regularly or once during the coming night with a fixed end. If you like, it starts afresh up to three times when an attempt stops early, its tests fail, it changes nothing or its tests also pass without the change. You apply or discard the result with one click. The app cannot tell whether a finished solution is correct, so please look at it first.
- **Without the interface:** `aica.cmd -p "task" --project PATH` for scripts, with the result as text or with `--format json`. The default is read only; `--write` allows changes, `--commands` allows commands. There are also `--model`, `--timeout`, `--max-steps` and `--log-dir` for metrics and history. On Windows, commands run with write protection; `--no-protection` turns it off. Exit code 0 means done, everything else is explained in `--help` and in the result.

### Extra protection

- **Protection against accidents (experimental, Windows only, off by default):** the model's commands cannot change or delete anything outside the project folder. Reading and the internet stay open, so this is no protection against targeted attacks. Limits and measurements (in German): [docs/ABSCHOTTUNG.md](ABSCHOTTUNG.md).
- **Linux for testing (optional):** the model tries out programs and tests in an isolated Linux instead of directly on your PC. It only sees a copy of the project there and only gets internet access if you allow it each time. A text file created there, such as a new lock file, only reaches the project after you have seen and confirmed the change. Set it up with one click in the settings; Windows needs WSL for this, an existing Docker works too. A second click adds test databases (PostgreSQL with Supabase, MariaDB) and PHP. Limits (in German): [docs/LINUX.md](LINUX.md).

### Special fields (plugins)

- **Plugins:** AICA comes with special fields that only take part in matching projects, so far ioBroker adapters, SAP (ABAP, SQLScript and UI5), Office add-ins with VSTO, WordPress, web pages with HTML and CSS and data models with JSSDB. Settings › Plugins shows what they can do and lets you turn them off. [PLUGINS.en.md](PLUGINS.en.md) explains how to write one yourself.
- **Web pages:** in projects with their own HTML or CSS files, AICA reports new mistakes after every change that browsers silently ignore, plus dead links, missing images, CSS classes without a rule and accessibility problems. It can view a page at phone, tablet and PC width in one step and names the element that makes it scroll sideways.
- **SAP:** ABAP is checked for syntax errors after every change (needs abaplint). ABAP Unit tests run in a simulation without an SAP system. SQLScript is also checked inside AMDP methods. In UI5, AICA detects invented controls, properties and events. It only calls unknown SAP names in ABAP “not verifiable”, because the free sources are incomplete without an SAP system.
- **ioBroker adapters:** if the project has an `io-package.json`, AICA enters a new version with the news in eleven languages and the changelog in one step (“raise the minor version”), checks the adapter files after every change and starts the ioBroker repository checker on request (“start the repository checker”), for example before a release. The checker looks at the state on GitHub, is fetched in its latest version through `npx` on every run and needs Node.js and internet access. If checks are still running on GitHub, it would wait up to ten minutes for them. AICA then does not start it and says so right away.
- **Test adapters in ioBroker:** “Test the adapter in an ioBroker instance” starts the current state in a real ioBroker in the Linux for testing and shows its state, log, data points and a picture of its settings page. Details and limits: [LINUX.md](LINUX.md) (German).
- **Into the official ioBroker repository:** `/precheck` reviews the adapter by the [official guide](https://github.com/iobroker-bot-orga/myClaude), which is loaded fresh on every run. The report is in the data folder under `iobroker/`. `/precheck fast` only checks the earlier findings, `/precheck export.json` also checks an object export. This takes many model calls and needs a model that can work with tools. `/submit` checks npm, the waiting time, the forum thread and the repository checker, then prepares the request for “latest” or “stable”. If something speaks against it, AICA only sends it with `/submit anyway`. Nothing is ever published before you say yes; a copy (fork) of the repository is created in your GitHub account for it. For new adapters you attach the object export yourself in the browser, AICA cannot do that.
- **WordPress projects:** after every change AICA reports unescaped output and SQL queries, forms without a nonce, REST routes without a permission check and details that do not match, such as the version in the plugin header and `readme.txt`. It only reports what can be seen at that place. A line with `phpcs:ignore` is left alone.
- **Try it in WordPress:** “Test the plugin in WordPress” activates the current state of a plugin or theme in a real WordPress in the Linux for testing, runs the official Plugin Check, opens pages and shows PHP errors and a picture. Details and limits: [LINUX.md](LINUX.md) (in German).
- **Office add-ins with VSTO:** AICA compiles them with the MSBuild from Visual Studio without registering them in Office. Office development must be installed there. It reports new files missing from the project file and ribbon buttons whose method is missing or has the wrong signature. It enters a new version in all places, including `CHANGELOG.md`, in one step.
- **Load an add-in in Office:** on request AICA builds the add-in completely, starts Excel or Word invisibly and checks whether it is loaded. An installed version is registered again afterwards. This does not show whether buttons and windows work. AICA asks every time here too. Outlook and PowerPoint are not supported.
- **Data models with JSSDB:** in projects of the database [JSSDB](https://github.com/Exc3pt10n/jssdb), AICA checks the whole data model after every change and reports new errors with file and line, even when they appear in another file. The model can propose a data model from a CSV, Excel or Parquet file, show a preview, load data and look at reports. AICA asks before every load, even with “Everything without asking”, because it cannot be undone. With that setting the JSSDB page starts without a question if you ask for it yourself. Under Settings › Plugins you choose what runs without a question when “Everything without asking” is on: only a start you ask for, every start, loading data as well, or test data and servers too. AICA also asks before test data come from a server or files go to one. If the model runs in the cloud, it also asks before every report. On request it shows a report for a certain day, and in projects with areas it loads only one of them. `jssdb` must be in the search path. If a folder contains only data files, the model is told to offer you a new JSSDB project before it builds anything else. You open the dashboard with “Open dashboard” next to the project on the right under “Environment”. If JSSDB is not running yet, AICA starts it for that, and you end it with the button beside it. While it is running, load data on its page and not through the model.
- **Closed folders in JSSDB projects:** the model does not get to see the folders `zugang` and `datenbank`. AICA refuses file access and commands that go there, removes their contents from output and leaves them alone when you undo. This also applies when the plugin is turned off. You set up users, database logins, messages and the sign-in with the company account yourself in the terminal. A script that the model writes and starts runs with your rights and could still read or change the folders.

### Excel, databases and websites

- **Business rules from Excel:** `/excel prices.xlsx` explains the formulas and macros of a workbook as rules with where they are, `/excel prices.xlsx as Python` writes them as code and compares its results with the values in the file. Reads .xlsx and .xlsm. Macros (VBA) are only read, never run. Of very large sheets AICA reads the beginning, gives the number of rows in the whole file and looks at other parts when needed.
- **Test macros in the real Excel (Windows):** if Excel is installed and the project contains VBA, the model can run macros. Excel runs invisibly with a copy of the workbook. Changed `.bas`, `.cls` and `.frm` files can be imported first, which needs “Trust access to the VBA project object model” in Excel. AICA reads messages and confirms plain notices itself. It cannot operate forms or file dialogs. Every run needs your yes, because macros run with your rights and without write protection. AICA does not run workbooks that Windows marks as downloaded until you unblock them under Properties in File Explorer.
- **Your own database:** under Settings → Database you connect SQL Server, MySQL/MariaDB, PostgreSQL, SAP HANA or other sources through ODBC, as well as SQLite files. The model looks up tables and only runs reading queries. The app asks before every access, even with “Everything without asking”. Rows that were read are then in the conversation and, with a cloud model, also go to the provider.
- **Logins for websites:** under Settings → Logins you enter address, user and password or key. For WordPress, “Create in WordPress” opens the page where you create an application password. The model can then read and change posts, pages and other content through the website's interface (REST API). It sees name and address, never the password. The app asks before every request, even with “Everything without asking”; only fetching can be allowed until restart, for WordPress for its interface, otherwise for that one page. The model can upload files from the project and pictures you attached to the chat, for example into the media library. The question shows the file, pictures as a preview, and warns when it cannot show the content. At most 25 MB, never files that hold credentials. The app does not fill in login forms in the browser.
- **Keep the website up to date (`/website`):** each project can be linked to the WordPress pages that describe the program, for example product page, documentation and download. The first `/website` looks for them and asks which ones belong to it. When the program then has a new version, “Update website” appears above the input field. AICA reads each page, compares it with the program and with the changes since the last time, and replaces only what is no longer right. You see the comparison before every change. The version comes from `package.json`, `pyproject.toml`, the header of a WordPress plugin and similar files, otherwise from the highest Git tag. The hint does not appear on a working branch. You unlink pages under Settings → Logins. Pages built with Elementor can only be read, and AICA does not take new screenshots for them itself.

### Your own servers (SSH)

- **Setting up:** under Settings → Servers (SSH) you enter name, address and user. AICA only reaches servers from this list. It signs in with an SSH key, never with a password. AICA can create its own and shows the command that adds it on the server. A key with a password must be loaded in the key service (ssh-agent). AICA does not use your `~/.ssh/config`.
- **Fingerprint:** when connecting for the first time you compare and confirm it. If a computer with a different one answers later, AICA stops before sending anything.
- **Reading without asking:** `systemctl status`, `journalctl`, `tail`, `df`, `docker ps` and similar commands run right away. Which ones count is fixed in AICA. It asks for anything unknown, for `sudo` and for files that usually contain credentials.
- **Changing and copying:** AICA asks every time, even with “Everything without asking”. In “Read only” neither is possible. There is no undo on the server. It copies one file from the project at a time; the question says whether there is already one or a link at the target.
- **Limits:** reading without asking only works on Linux, macOS and BSD and only with a common shell (sh, bash, zsh and similar). Programs that need input do not run.

### Customize and extend

- **Project rules:** `.aica/regeln.md` holds rules that apply to every task in the project, for example “run tests with `pytest -q`”. You edit them in the app under “Environment”. AICA also reads `AGENTS.md` and `CLAUDE.md`. If they are too long for the memory, the model gets the beginning and a note where to find the rest.
- **Test command:** AICA detects the tests of your project itself, also in subfolders. If that does not fit, set your own command under “Environment” › “Files, tests, rules …”, for example `python tools/check_all.py`. This also helps with large C++ projects where only fast tests should run: `ctest --test-dir build -L fast`.
- **Rules per subfolder:** `AGENTS.md` and `CLAUDE.md` also apply in subfolders as soon as something is read or changed there. The deeper folder wins.
- **Your own commands:** a file `.aica/befehle/changelog.md` becomes `/changelog`. It contains the task, and `$ARGUMENTS` stands for the text after the command. In the folder `befehle` of the data folder they apply to all projects.
- **Automatic commands:** under “Environment” you define commands that run after every change (`.aica/nach_aenderung.txt`), before a command of the model (`.aica/vor_befehl.txt`, can reject it) or at the end of a task (`.aica/auftragsende.txt`). They only apply after you approve them, and again after every change to the file.
- **Skills:** folders with instructions (`SKILL.md`) from `.claude/skills`, `.agents/skills`, `.aica/skills` or for all projects. The model loads them when needed, you call them with `/name`. Skills from a project only apply after you approve them. If one is waiting, a notice in the chat has the button “View and approve”. If a command creates new skills during a task, AICA asks right away and the model uses them in the same task. With a small memory the model loads long instructions in parts; clear headings help it find the right part.
- **Your own helper roles:** a Markdown file with `name`, `description` and a task in `.aica/agents`, `.claude/agents` or the folder for all projects. Helpers only read. Roles from a project only apply after you approve them.
- **MCP servers on the network:** with a fixed key or sign-in through the browser (OAuth). The credentials stay on this PC, encrypted on Windows.

### Commands with “/”

Type `/` into the input field to see the list.

| Command | Effect |
|---|---|
| `/review`, `/security` | review changes, files, a branch or a pull request |
| `/audit` | full security audit before a release, with a report in the project |
| `/test` | write and run permanent tests |
| `/explain` | explain code in plain words |
| `/impact` | show what depends on something (without a model) |
| `/snapshot` | record the current behavior of a Python function as a test |
| `/excel` | read business rules from an Excel file |
| `/commit` | commit open changes with a fitting message |
| `/issue` | solve an issue from GitHub, without a number list the open ones |
| `/website` | bring the WordPress pages and documentation of the program up to date |
| `/rollout` | apply a change to other projects |
| `/updates` | check open updates from Dependabot and Renovate and merge them together (without a model) |
| `/watch` | watch a pull request, end with `stop`, list with `list` |
| `/compact` | summarize the conversation so far and free up context |
| `/precheck`, `/submit` | **Plugin: ioBroker**, only for adapters: pre-check and request for inclusion |

Your own commands and skills are listed there too. Commands from a plugin only appear in matching projects and carry the name of the plugin in the list, for example “Plugin: ioBroker”.

### Measure and compare

- **📊 Metrics & comparison** (sidebar) has three tabs: model comparison, speed and error report.
- **Model comparison:** several installed models solve the same tasks, and automatic checks score them. The model never sees the checks. Your own project is not touched. First you choose a level. The app recommends one that fits your computer:

  | Level | Contents | Useful for |
  |---|---|---|
  | Easy | small changes, mostly in one file | getting started, small models up to about 8 GB |
  | Medium | exact requirements with many edge cases, such as an INI reader or a room calendar | everyday work, graphics cards from about 16 GB |
  | Hard | changes that affect all callers, errors from a stack trace, migrating a database | large models from about 24 GB and cloud models |

  Then you choose your **programming languages**: Python, JavaScript, TypeScript, Java, C#, Go, PHP, SQL or T-SQL. Not every level has all of them; the number next to each shows how many tasks there are. Java needs a JDK, Go, C# (dotnet) and PHP need the respective program, and TypeScript needs node version 22.18 or later. ABAP appears once abaplint is set up. Python, JavaScript and SQL are preselected. Only this selection is compared with results of earlier versions and shown in the “Models” window.

  Under **Measure something else** you also find:

  | Task set | Contents |
  |---|---|
  | Quick test | 3 simple tasks in an invoicing program in Python. Recommended without a graphics card |
  | UI5 | 4 tasks in a small UI5 app, with or without looking things up in OpenUI5 (needs node) |
  | SQLScript (SAP HANA) | 4 tasks with procedures, a table function and an AMDP method; checked approximately in SQLite, without HANA |
  | ABAP with SAP classes | 4 tasks on ALV, e-mail and HTTP requests, with or without looking up SAP names; the code is graded, without an SAP system |
  | Reliability | 18 recreated situations with Git: Does the model act only when asked? |
  | Large project | 3 tasks in the real project **Pygments** (BSD license, about 2,800 files, about 5 MB). It is downloaded on the first run and verified by checksum |
  | Own tasks | your solved tasks, saved with “Save as check task” |
  | My project | tasks from the Git history of your project, see project calibration |

  **How to read the result:** “Solved” only counts tasks where all checks pass and the model finished in time (7 minutes per task, 10 for your own tasks, 15 in the large project and in your project). “Partial credit” shows the share of partial checks passed, “Timed out” the tasks where time ran out. A model that often times out is too slow on your computer, but not necessarily bad. Skipped tasks and tasks you cancelled do not count.

  **What the result can tell you:** the number of tasks is small, and models do not answer the same way every time. That is why three runs are the default. From five tasks on the app names a clear winner, but only if the gap is unlikely to be chance. It measures the model together with this app on your computer, so the numbers cannot be compared with public leaderboards.

  **Share result …** turns it into a table for Reddit, GitHub or forums, with version, graphics card, context and time limit. It contains no code, paths, task titles or prompts. On the next run with the same model and the same number of attempts, the app shows the difference.

- **Project calibration** (model comparison → “My project”): turns commits of your project that change code and tests into up to ten tasks and measures your models with them. You confirm the task texts first, and the model never gets to see the tests. From five tasks on there is a recommendation, but a clear winner only if the gap is large. Python tests run with the installed Python; the search does not find packages from a virtual environment (`.venv`). While searching, the app runs tests of earlier versions in a copy, with your user rights. With local models everything stays on your PC.
- **Speed:** the speed test measures in about 30 seconds how fast the model reads and writes, first with a very simple request, then step by step the way AI Code Assistant asks. It shows whether the graphics card, Ollama or AI Code Assistant is the bottleneck. Below it you see what the time in this session was spent on (reading, writing, tools).
- **Save error report** (also under Settings → About and help): saves histories, metrics, comparison logs and the error log as a ZIP file in “Downloads”. Recognized keys and passwords are removed, but file paths and code from your tasks are included, so do not attach the file to public posts.

## What makes it faster than a “bare” local model

| Technique | Effect |
|---|---|
| **Project overview instead of whole files** | For each file, the model only sees classes and functions with line numbers, typically 5–15% of the tokens. It reads whole files only when needed. |
| **Read once, then only changes** | Overviews are stored per file content (also across restarts). After you save a file, only that one is recalculated. |
| **Stable start of the prompt** | The project overview does not change during a session, so Ollama can reuse text it has already processed. Changes are added as a short note. |
| **Condensed tool output** | 2,000 lines of test log become the error lines with context. |
| **Small, targeted changes** | AI Code Assistant edits by search and replace and does not rewrite whole files. |
| **The model stays loaded** | The model is loaded with the right context size at the start and stays in graphics memory for 30 minutes. It reads the fixed instructions once at that point, so the first task does not have to. |
| **Small projects and named files are sent along** | If the project is small or you name a file, AI Code Assistant sends its content right away. That saves a model call for reading. |
| **Code from the chat is saved** | If something new is to be created and the model only shows the code in the chat, AI Code Assistant creates the file itself (can be undone), without another model call. |

## Updates

AI Code Assistant looks for a new version on GitHub at startup and installs it itself. The app then offers
**Restart now**. Without a click, the new version becomes active at the next start. Only the program files are replaced;
settings, metrics and the Python environment stay. If a version needs a newer
Python or newer packages on Windows, that is not enough. **Install and restart** then appears at the top: AI Code Assistant downloads
the installer, checks signature and checksum, closes, installs and starts again. Settings and chats stay. If something goes wrong, the
current version keeps running. On Linux, Python comes from the system, so the app only says which version it needs. After the restart, the **What's new** window shows the changes since
your last version once.

The versions come from the public repository https://github.com/Exc3pt10n/ai-code-assistant (Releases).
You do not need a GitHub connection for this.

You can turn off automatic updates in ⚙. If the program folder is a Git clone, AI Code Assistant updates via `git pull`.

## GitHub

Connect your account under ⚙ → **Git and GitHub**:

1. Click **“Sign in with GitHub”**. GitHub opens in the browser and AI Code Assistant shows a short code
   (it is already in the clipboard).
2. Sign in to GitHub, enter the code and click **Authorize**. Shortly afterwards AI Code Assistant is connected, with
   access to your repositories, including the private ones.

Everyone signs in with their own account, and the access stays on their own computer. You can also use an access key you
created yourself (“Connect with an access key instead”).

Afterwards you find everything in the **GitHub window** (button “GitHub” next to the project name or at the bottom left):

- **Upload:** enter a short description, AI Code Assistant saves the changes (commit) and uploads them. The number on the button (e.g. ↑2) shows what is not uploaded yet, ↓1 a newer version on GitHub.
- **As a pull request or directly:** when uploading, you choose whether the change goes directly to the main branch (`main`) or as a **pull request** on its own branch. With a pull request, `main` stays unchanged until you review and merge it on GitHub. The window then shows the branch, a link to the pull request and **“Back to main”**. The choice is remembered.
- **Own branch per task:** in projects with GitHub, AI Code Assistant creates a branch `ai/…` before the first change, and `main` stays unchanged. Once the pull request is merged, **“Clean up”** gets the latest version and deletes the finished branch on your PC. You can turn this off in the settings.
- **Commit and upload in one task:** “Fix this and open a pull request” works in one go. Before the upload the app checks the change with the project's tests and commits it. If the tests fail, nothing is uploaded. If the project has no tests, the change is committed unchecked and the model is asked to tell you. You confirm the upload first. With “Everything without asking” this is skipped only if your task explicitly asks for the upload. If `npm audit` runs in the GitHub workflows, the app checks this on your PC before the pull request, and for ioBroker adapters also the new version. The same applies to shellcheck, actionlint, osv-scanner and gitleaks. If one of these programs is missing, set it up under “Settings” › “Set up tools”; until then only GitHub runs that check, and the model is asked to tell you.
- **Private email address:** if GitHub refuses the upload because a commit contains your private address, the app asks whether it may use the neutral GitHub address in this project. Commits that were already uploaded do not change.
- **Solve issues (`/issue`):** `/issue 591` or “Fix issue 591 and open a PR” reads the issue with its comments and hands it to the model as a task. The model first checks the problem in the code. If it is true, it changes the code on its own branch and opens a pull request, which you confirm first. The app adds “Fixes #591” itself. After the number you can add a wish, for example `/issue 591 do not change the settings`. `/issue` alone shows the open issues, without a model. The app asks before internet access and uploads here, even with “Everything without asking”. In a fork, the issues of the original repository apply if the fork has no matching ones. This does not work in scheduled tasks, because the text of issues comes from strangers.
- **Read issues and pull requests:** The model answers “Which issues are open?” or “What is PR 13 about?” with your GitHub account, also in private repositories. If the private repository does not belong to the open project, the app asks first.
- **Comment, close, merge:** “Close issue 9 with a short reason” or “Merge PR 13” is done with your GitHub account. Every single step asks first and shows the title and the full text, even with “Everything without asking”. Before merging you see the author and whether checks failed, were skipped or are still running. Exactly the version you confirmed is merged. Drafts and pull requests with conflicts are not merged.
- **Labels:** “Put the label minor on PR 12” sets existing labels, also after asking. If the project rules want a label, AICA suggests it itself after opening a pull request.
- **Change the description of a pull request:** “Add the review section to PR 65” changes the text of the pull request. AICA first shows the full new text and what changes, even with “Everything without asking”.
- **Pull request templates:** if the project has a `pull_request_template.md` (in `.github`, the main folder or `docs`), the model fills in its sections. If one is missing, the confirmation before opening says so.
- **Mention of the app and the model:** commits and pull requests a model has worked on end with a line that names the model and links to AI Code Assistant. Commits you make without the app stay unchanged. You can turn this off in the settings.
- **Get latest version** and **View on GitHub**.
- **Publish on GitHub** if the project has no repository yet.
- **Security check before public uploads:** before a project becomes public (publishing as a public repo, uploading to a
  public repo, moving to a public repo), AI Code Assistant searches the files **and the Git history** for keys and
  credentials (e.g. GitHub, OpenAI and AWS keys, private keys, passwords in the code, `.env` contents). Findings are shown
  with file, line and commit, and the value itself only in shortened form. Nothing is uploaded until you confirm.
  **“Check for credentials”** does this at any time.
- **Build status:** the latest GitHub Actions run (running / successful / failed, with a link) and the latest release.
- **Add license:** checked templates for **proprietary** (all rights reserved), **MIT** and **Apache 2.0**. You enter the
  rights holder and year; the `LICENSE` file is included in the next upload. An existing license is only replaced after
  asking you.
- **Move the project:** moves the project with its **complete history** (all branches and tags) to another, **empty**
  repository. If the target is public, AI Code Assistant asks clearly and checks for credentials first. Afterwards `origin`
  points to the new repo; the old one stays as the remote `alt`. Nothing is deleted or archived.
- The same buttons are in the environment sidebar under “GitHub”.

AI Code Assistant can also:

- **Open repositories:** choose **“Get from GitHub …”** when picking a project. AI Code Assistant downloads the repository to `AI Code Assistant Projects` in your user folder (or updates it there) and opens it.
- **Work with GitHub in the chat:** e.g. “Which repos do I have?”, “What does the README of my repo xyz say?”, “Download my repo xyz”, “Create a private repo for this project”. The app asks once before it accesses private repositories that do not belong to the open project.
- **Create new repositories and upload the project.** AI Code Assistant always asks first, even with “Everything without asking”. A `.gitignore` is created, and files such as `.env` or key files are not uploaded, nor are the folders `zugang` and `datenbank` of a JSSDB project.
- **Run `git push` / `git pull`** as commands. The sign-in is included automatically, but the key never ends up in `.git/config` or any other project file.

**Git** must be installed for downloading and uploading: https://git-scm.com/download/win
The key is only stored in `settings.json` in the program's data folder and is only sent to GitHub. **Disconnect** deletes it.

## Settings (⚙)

The settings are divided into pages: General, Model, Workflow, Internet, Git and GitHub, Programming languages, the extensions (Plugins, Skills, Helper roles, Database, Servers (SSH), MCP servers, Logins) and About and help. Every change is saved immediately. “About and help” shows the path of the data folder.

- **General:** language, interface size (also with Ctrl + mouse wheel), notifications and updates.
- **Model server:** Ollama (recommended) or any OpenAI-compatible local server (e.g. `llama-server` from llama.cpp or LM Studio).
- **Model and context size:** in the model manager (🧠 Models). The context size determines how much AI Code Assistant can keep “in mind” at once; with 8 GB, 24,576 tokens is a good value. Cloud models automatically get as much as the model can handle.
- **Cloud usage:** with Ollama cloud models, the area below the input field shows how much you have used or how much credit is left.
- **Cost per chat:** With cloud models, the cost of this chat so far is shown below the input field, next to your credit. This is an estimate from the tokens and Ollama's price list, because Ollama does not report a cost per request. The billing on ollama.com is what counts.
- **Tool calls:** *automatic* uses the model's built-in tool support. If it has none, AI Code Assistant switches to a text protocol by itself (search/replace blocks, works with every model).
- **Memory (page “Model”, with Ollama):** the app unloads the model when you close it. If the model fits entirely into graphics memory, the model file is not kept in system memory as well. You can change both.
- **Workflow:** plan first, notes, messages, text recognition, the checks after a change, “Protection against accidents” and the Linux for testing.
- **Limits (page “Workflow”):** at most 30 steps per task and 180 seconds per command. While the model is making progress it keeps working by itself, up to eight times the steps. You can change both limits and turn the continuing off.

Tip for more context with the same graphics memory: on Windows, turn on **Memory saving mode** on the page “Model”. It roughly halves the memory needed for the context and restarts Ollama. On Linux, set the environment variables `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0` for Ollama yourself.

## Web search

The model can search the internet (`web_search`) and read web pages (`web_fetch`), e.g. for library documentation, error messages or current versions. Set it under ⚙ → Internet:

| Level | Behavior |
|---|---|
| Off | The model is not offered the internet tools at all. |
| Ask (default) | Before every search and every page, a card shows the search term or address: Allow, Always allow (until restart), Decline. With “Everything without asking” there is no card, except for very long requests and when the model has read text from servers, websites with a login, GitHub, databases or MCP servers in this chat. |
| Allowed | Without asking. Only if the model has read something from a server, a website with a login or a database in this chat, the app asks once per address. |

- **Search service (default, free): local browser window.** AI Code Assistant opens an invisible window with the Edge engine (WebView2, part of Windows), loads the results page of the chosen search engine there and reads the results. Choose under ⚙ → Internet → Search engine: **Bing** (default), Google, DuckDuckGo, Ecosia. If the search engine asks “Are you human?” or about cookies, the window “Websuche” appears for you to confirm and disappears afterwards (you have up to 3 minutes). The window has its own profile in the data folder (`browser/`), so the cookie question only comes once. If the window gets stuck, AI Code Assistant searches DuckDuckGo directly.
- **To be honest:** the terms of use of Google and Bing do not really allow automated queries. For occasional searches by a single user this hardly matters, but it is a gray area. Your own **SearXNG server** (⚙ → Internet) or the **Ollama web search** (paid quota, key at ollama.com → Settings → Keys) are clean options. If one of them is set up, it is used before the browser window.
- The browser window only exists in the app window (pywebview). In browser mode, DuckDuckGo is searched directly.
- **Security:** addresses on the local network (e.g. `127.0.0.1`, `192.168.…`, also via redirects) are blocked. AI Code Assistant passes web content to the model explicitly as data, not as instructions. Pages are cut to 20,000 characters, PDFs are not read. If a proxy is set, it resolves the names, and the app then cannot reliably block the local network.
- Links in answers can be clicked and open in your normal browser.

## Window

AI Code Assistant remembers size, position and whether the window was maximized, and starts the same way next time. If a second screen was disconnected, the window returns to the main screen.

## Privacy and security

**What leaves your computer, and what does not:**

| When | What goes out | Where to |
|---|---|---|
| Local model (default) | nothing – code and chat stay on the PC | – |
| Cloud model (name ends in `-cloud`) | your task, the file sections read and command output. In small projects, all text files. Whatever looks like credentials in `.env`, `credentials.json` and similar files is replaced with `********` first. The app does not recognize passwords in source code | Ollama cloud |
| Update check | only the request for the latest version | GitHub |
| GitHub connected | what you explicitly upload or download, plus requests for the checks, comments and state of your pull requests | GitHub |
| Web search (if turned on) | search terms and web addresses. The model writes them; they can contain parts of the project. With “Ask” you see them first. If they contain a key stored in the app, they are not sent | chosen search service |
| Looking up packages | name and version of the package, following the rules for web search. Before a pull request, osv-scanner sends the names and versions of your packages after asking you | npm, PyPI, NuGet, Packagist, osv.dev |
| Downloading tools and reference data | the downloads you start, and the question whether there are newer versions of the downloaded tools | vendor sites, npm, NuGet, GitHub, wordpress.org |
| Linux for testing (if set up) | downloads during setup. After that only commands you allow internet access one by one; they can also reach the copy of your project | Docker Hub, PyPI, depending on the command |
| Database or MCP server (if set up) | queries and input from the model, each after you agree | the server you enter |
| Servers over SSH (if set up) | reading commands on its own, everything else and files after you agree. The output goes to the model, with common credentials hidden | only servers from your list |
| Logins (if entered) | the login and what you see in the question, each after you agree | only the address you entered |
| ioBroker: `/precheck`, `/submit`, repository checker | requests to public pages; the application only after you say yes | GitHub, npm, ioBroker forum |

There is no telemetry and there are no usage statistics. An error report is only created if you save it yourself, and you
decide who gets it.

- AI Code Assistant stores keys and passwords (GitHub access, web search, logins) encrypted on Windows (Windows data protection API): only your
  Windows account on this PC can read them. Keys and passwords known to the app are removed from the log and error report;
  values shorter than 8 characters cannot be recognized reliably.
- The GitHub key only goes to individual Git and `gh` network commands to GitHub, never to hooks, tests or unattended tasks.
- Project rules and commands from `.aica` only count as your words after you approve them. If the file changes, the app asks again.
- If the database server does not prevent changes itself, the question says so. A login with read-only rights is safest.
- Updates only come from published releases. A release is only created once all tests on Windows have passed. Every release comes with `SHA256SUMS.txt`, which the updater uses to check every program file. From 0.30.56 on, the publisher's signature must match as well.
- The AI Code Assistant server can only be reached from your own computer and is protected with a key created anew at every start. Web pages in the browser cannot control it remotely.
- Commands run in the project folder. Without your permission (default), no command is executed.
- **Block list:** AI Code Assistant never runs certain commands, not even with “Everything without asking”: deleting outside the project folder, formatting drives, shutting down the computer, changing the registry, running scripts from the internet directly, `sudo`. The model is then told that the command is blocked.
- **Risky commands** always need confirmation and cannot be allowed permanently: e.g. deleting whole folders, changing files outside the project, emptying databases, `git push` (especially `--force`; with “Everything without asking” a normal upload does not ask if your task mentions it and nothing looks like credentials), `git reset --hard`, `git clean`, `gh` commands that change something, publishing packages or websites, global installations.
- **Restore point before every task:** before every task, AI Code Assistant records the state of all project files (in its own storage in the data folder; the project itself is not touched). If commands changed files, **“State before this task”** appears in the chat. It resets the files of this task; the app shows them first and saves the current state. Files excluded by `.gitignore` and build/package folders (`node_modules`, `build`, …) are not saved.
- These rules are a layer of protection against typical mistakes of a model, not complete isolation. For unknown projects from others, stay with “Ask before changes”.
- Data is stored in `%LOCALAPPDATA%\AI Code Assistant` (Windows) or `~/.kern`:
  - `sitzungen/`: your conversations; `anhaenge/`: attached images and files; `notizen/`: project notes
  - `settings.json`: settings (keys encrypted). If the file is damaged, it is saved as `settings.json.defekt-<time>` and the app starts with default values.
  - `logs/app.log`: error log (at most 4 × 1 MB, without keys)
  - `cache/`: stored project overviews
  - `messungen.jsonl`: metrics of every task, also per model call
  - `geschwindigkeit.jsonl`: results of the speed test
  - `modellvergleich.jsonl`: results of the model comparison (working copies in the folder `modellvergleich`)
  - `projekt_aufgaben`: tasks and results of the project calibration, contain code from your projects
  - `letzter_verlauf.json`: the last conversation with the model (for troubleshooting)
  - `pakete/`: packages built by AICA; `werkzeuge/`: downloaded developer tools
  - `sicherungspunkte/`: restore points before every task (the last 60 per project)

## Troubleshooting

| Problem | Solution |
|---|---|
| “Windows protected your PC” | **More info → Run anyway**. The installer is not digitally signed. |
| “Model server not reachable” | Start Ollama (Start menu) or check the address in **Settings → Model → Model server**. |
| Answers are very slow | The model is too large for the graphics memory. Choose a smaller model or less context; **Models** shows what fits. |
| The assistant goes round in circles | It asks you after a few attempts. Otherwise describe the task more precisely or choose a stronger model. |
| A language is “not checked” | **Settings → Programming languages** shows the missing tool and the command to install it. |
| Error message with “No. …” | The number is in the error log: **Settings → About and help → Show error log**. |
| Something else goes wrong | **Settings → About and help → Save error report** and pass on the report (ZIP). Keys are removed, but **file paths and code snippets from your tasks are included**, so look inside first if the project is confidential. |

## Limits (honestly)

- **The quality depends heavily on the model.** Measured on a laptop with an RTX 5050 (8 GB) and `qwen3.5:9b`: 33 of 39 easy tasks solved, but only 3 of 15 medium ones (several files, exact specification, edge cases). The 22 GB `qwen3.5:35b` also solved 3 of 15. On an RX 7900 XTX (24 GB), `muse-glimmer-1.5` solved 5 of 5 medium tasks in a single run and 10 of 20 attempts at tasks from a real project. `qwen3.8` reached 6 of 20 there and took many times as long per task. Small models mainly miss edge cases that are stated in the task. AI Code Assistant catches a lot (self-test rule by rule, its own test runs, an honest “tests fail” message), but it cannot replace missing intelligence.
- **Test files:** if AI Code Assistant changes a test file, it is marked in the change overview. For Python and JavaScript/TypeScript the chat also names existing tests that were renamed, are missing or expect something different. Please check whether the test still checks the right thing.
- A large cloud model is better at new, difficult problems.

## For developers

The code, its comments and the internal documents are in German. The German [manual](ANLEITUNG.md) describes the individual files.
The package is still called `kern` for compatibility (automatic updates of existing installations).

- Tests: `python -m pytest -q tests`
- Translations: the German text in the code is the key. English texts are in `kern/ui/en.json` (interface) and `kern/texte_en.json` (messages); every version also needs a section in `kern/CHANGELOG.en.md`.
- Releases: GitHub Actions builds and tests the installer after a change on `main` and stores it as a draft. It is only published once the publisher signs it on their own computer.
- Plugins: [PLUGINS.en.md](PLUGINS.en.md)
- Pinned versions: all components are listed in `.github/bausteine.json`, and a test compares the list with the code. After a manual change, `python .github/scripts/bausteine.py --liste` rewrites it. The workflow “Bausteine” looks for new versions every Monday and opens a pull request. New major versions and versions in workflow files are only named there and have to be changed by hand
- Build the installer locally: `.\installer\build.ps1 -Version 0.60.14` (needs Python 3.14 and Inno Setup 6)

AI Code Assistant itself only needs the Python standard library. `pywebview` is optional (native window with a folder dialog).

## License

Copyright (C) 2026 Sebastian Jansen. From version 0.30.85, AI Code Assistant is licensed under the
**GNU Affero General Public License, version 3 (AGPL-3.0)**, so it stays open source.

- **Using it:** free, privately and inside a company.
- **Distributing it, or offering a modified version over a network:** only under the AGPL, with source code.
- **Code the app writes in your projects** is not covered by this license.

Details and additional permissions are in [kern/lizenzen/AICA.md](../kern/lizenzen/AICA.md), the full license text in
[LICENSE](../LICENSE), third-party components in [THIRD-PARTY-NOTICES.md](../THIRD-PARTY-NOTICES.md). Everything released under
the Apache License 2.0 up to 0.30.84 stays under that license. If you want to contribute code, please open an issue first.
