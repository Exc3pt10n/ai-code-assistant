# Changes

Newest version first. The “What's new” window in the app shows the sections since your last version. Versions before 0.28.9 are only described in German, in `CHANGELOG.md`.

## 0.61.0 – January 2, 2027

**New**
- **Choose models like on Ollama:** the first setup and “Models” now show the model list from ollama.com, separated into local and cloud. The most popular ones come first, and you can also sort by newest, name, price and context. Ollama's filters are there too: tools, thinking, vision, embedding, decision and download size.
- **Download a version with one click:** “Select” shows the versions of a model with their size and whether they fit your graphics card. You no longer have to type names.

**Changed**
- **No recommendations of our own:** “Recommended for your PC” and the suggestions in the model comparison are gone. What you measured yourself is now shown with your installed models.
- **Installed models separated:** local models and cloud models are listed separately there and in the model menu at the top.
- **Request to ollama.com:** the list loads when you open “Models” and during the first setup. Ollama only learns the search term and filters.

## 0.60.11 – January 2, 2027

**Security**
- **Result of a security review of the whole app:** several protection rules now apply in more places. Updating is recommended.
- **More questions before far-reaching commands:** AICA now also asks with “Everything without asking” when a command deletes many files at once, changes files outside the project, empties a database or publishes something. Everyday commands still run without a question.
- **Closed folders and credentials:** commits that AICA creates itself, differences and the page view now leave them out everywhere. AICA stops commands that take the whole project if a closed folder lies in it.

## 0.60.10 – January 2, 2027

**License**
- **Open source only:** the offer of a paid commercial license is gone. AI Code Assistant is only available free of charge under the GNU AGPL, version 3. Nothing changes for you as a user, and what the app writes in your projects is still not covered by its license.
- **Contributing code is easier:** contributions are accepted under the same license, a separate agreement is no longer needed.

## 0.60.9 – January 1, 2027

**New**
- **Open and end the JSSDB dashboard:** in JSSDB projects, the button “Open dashboard” is next to the project on the right under “Environment”. If JSSDB is not running yet, AICA starts it first. The button beside it ends JSSDB again.
- **Open running web pages:** if a program under “Background” names an address on your PC, one click there opens it in the browser.
- **Fewer questions with JSSDB, if you want:** under Settings › Plugins you choose what runs without a question when “Everything without asking” is on: only a start you ask for (as before), every start, loading data as well, or test data and servers too.

## 0.60.8 – January 1, 2027

**Fixed**
- **Private email address:** if GitHub refuses the upload because a commit contains your private address, AICA offers the neutral GitHub address. If you agree, it applies to the whole project from then on, and the model rewrites only the commits that are not uploaded yet.
- **Less waiting after switching branches:** after a switch to another branch the model read everything again. Now one sentence tells it which branch the folder is on. Files that just do not exist there no longer count as deleted.
- **“Read the comments”:** AICA treated such requests as a search for bugs and demanded a list of places in the code. Now the model is told to say briefly what is written there and what is still open.
- **Reading pull requests:** the model now learns when there are no comments on lines of code and no reviews, and it sees approvals without text and checks that wait for approval.
- **Linux commands on Windows:** `NAME=value command` and `sed -n '5,10p'` now work there too, `sed` with the program from Git for Windows.

## 0.60.7 – January 1, 2027

**Fixed**
- **Duplicate days in Excel sheets:** if two sheets have the same columns and their days overlap, AICA tells the model. Until now such rows could be counted twice, and the cross-check did not notice either.
- **Skipped question:** if you skip a question, the model still does what you explicitly asked for. AICA still asks before deleting. If a part is not possible, the model is told to say so instead of building something else.
- **Empty searches on Windows:** if the model searches with a notation that `findstr` does not know, it now gets a hint.
- **Less waiting after new skills:** after you approved a skill, the model read the whole chat again with the next task. Instructions that are already in the chat are not loaded a second time.
- **Fewer questions with JSSDB:** if you ask for the application to be started yourself and “Everything without asking” is on, it starts without a question. Before data is loaded only AICA asks, no longer the model as well.

## 0.60.6 – January 1, 2027

**Fixed**
- **Started programs keep running:** AICA ended applications and web servers at the end of the task although the answer said “Running at …”. Now they keep running until you end them on the right under “Environment”, ask the model to do so or close AICA. This also applies when you switch to another chat. With write protection on, they still end with the task.
- **Less waiting in long chats:** a new screenshot of a web page, the plan before a larger task and a small change in free graphics memory made the model read the whole chat again. That took up to three minutes.
- **New files found right away:** if a command creates files, the project overview and the search now know them in the same task.
- **Search in hidden folders:** without ripgrep installed, the search reported “no matches” in folders such as `.agents/skills` even if the text was there.
- **`%TEMP%` in short Python commands:** Windows variables for folders stayed as they were in `python -c "…"`, and the command failed.

## 0.60.5 – January 1, 2027

**New**
- **Use new skills right away:** if a command creates skills in the project during a task, AICA asks for your approval immediately. The model then uses them in the same task. Until now the question only came with the next one.
- **Offer JSSDB:** if a folder contains only data files and JSSDB is installed, the model is told to ask first whether you want to start a JSSDB project instead of building a solution of its own.

**Fixed**
- **Large Excel files:** for very large sheets AICA gave too small a number of rows and took the sheets after them for empty. Now it counts the rows in the whole file, reads the beginning of the sheets and can look at any part, even at the very end.

## 0.60.4 – January 1, 2027

**Security**
- **New commands of JSSDB:** AICA now always asks before the model fetches test data from a server or deletes them, and before it sends data files to a server. This also applies with “Everything without asking” and to JSSDB commands that AICA does not know yet.

**New**
- **Rules for test data:** AICA now checks changes to `testdaten.yaml` with JSSDB.

## 0.60.3 – January 1, 2027

**New**
- **JSSDB brought up to date:** after changes, AICA now also checks overviews, structures, rates and areas. The model can show a report for a certain day and limit proposal, preview and run to one area.

**Fixed**
- **Hidden names in JSSDB projects:** newer versions of JSSDB write the name of your Windows account into their log. AICA then hid it everywhere, even in paths such as `C:\Users\…`. This no longer happens.

**Security**
- **New commands of JSSDB:** only you set up messages and the sign-in with the company account, and only you look at the log. AICA does not run these commands for the model. AICA now always asks before it reads one of your databases to propose a data model.

## 0.60.2 – January 1, 2027

**Fixed**
- **Wishes as tasks:** AICA now understands sentences like “I need a new report” or “I need a report showing revenue per month” as a task. Until now they counted as a question, and the model was told not to create anything. If it is about the code, the project or errors found, AICA still answers in the chat.

## 0.60.1 – December 31, 2026

**Fixed**
- **Excel and other files without readable text:** the project overview now lists them by name, including very large text files. Until now they were missing there, and the model sometimes took an existing file for missing. If the search finds nothing in the contents, it names files with a matching name. Closed folders stay hidden.
- **Task right after opening a project:** AICA now waits until the project has been read and then starts. Until now you got the message “Please open a project first”.
- **Long skills:** a skill may now load up to 60,000 instead of 16,000 characters into memory at once, but at most about a fifth of it. If it does not fit completely, AICA tells the model the headings of the missing parts so that it can load them as needed.

## 0.60.0 – December 31, 2026

**New**
- **Plugin for JSSDB:** in projects of the database JSSDB, AICA checks the whole data model after every change. The model can propose a data model from a CSV, Excel or Parquet file, show a preview, load data and look at reports. AICA asks before every load, even with “Everything without asking”.
- **Closed folders:** in JSSDB projects the model does not get to see the folders `zugang` and `datenbank` and cannot change them through tools and commands. Undo leaves them alone too. This also applies when the plugin is turned off. A script that the model writes and starts itself is not stopped by this.

## 0.59.2 – December 30, 2026

**Fixed**
- **Looking up packages:** AICA reported packages as “not installed” although the project uses them. It now also reads `poetry.lock`, `uv.lock`, `Pipfile.lock`, `yarn.lock` and `pnpm-lock.yaml`, version ranges such as `flask>=2.0`, and versions on a separate line in .NET project files.
- **SQL for Supabase:** AICA now always checks files in the `supabase` folder as PostgreSQL. Until now, some of them were treated as SQLite.
- **Questions with a link or file name in the title:** the title now wraps like normal text. In narrow windows it broke into several columns.
- **Message to another chat:** if the model gets the name of the chat wrong, the name from your task counts. Until now, you had to pick the chat again.
- **Models that call tools in their own notation:** looking up packages is now recognised as well.

## 0.59.1 – December 30, 2026

**Security**
- **New features hardened:** the features from 0.48 to 0.58 were reviewed for security and improved. If you use `/rollout`, `/updates` or macros in Excel, please update.
- **One change in several projects (`/rollout`):** only what you write yourself counts as the task. The model gets the title and branch name of the change as data. The question now names who wrote the change and says that commands run without asking.
- **Macros in Excel:** AICA does not run workbooks that Windows marks as downloaded until you unblock them. Notes the model takes after running a macro or trying an add-in wait for your approval. After trying an add-in, AICA also asks again before internet access and uploads in the same chat.
- **Updates from bots (`/updates`):** only pull requests whose commits verifiably come from the bot can be chosen.
- **Full security audit (`/audit`):** AICA warns if the report with unresolved vulnerabilities could end up in a public repository.
- **Programs and folders:** AICA never starts checkers from the project folder. Folders with special characters such as `$` in their name are no longer used in automatically built test and check commands.

**Fixed**
- **Message windows in Excel:** if pressing the named button has no effect, AICA presses it again instead of ending the run.

## 0.59.0 – December 30, 2026

**New**
- **A failed build is shown (publisher only):** if the build of a new version fails on GitHub or is cancelled, the top of the window and “Release versions” now say so, with a link to the run. Until now, it only said that no version is waiting to be released.

## 0.58.0 – December 30, 2026

**New**
- **Look up packages in one step:** the model sees at once which version is installed, what requires it, which vulnerabilities are known, which version fixes them and whether the licence allows commercial use. An unknown licence counts as unclear, never as allowed. This works for npm, NuGet, PyPI and Composer. AICA asks the package registry and osv.dev, following your internet settings.
- **Merge updates from Dependabot and Renovate together:** `/updates` shows all open ones with their checks and the size of the jump. You tick what gets merged. Only updates with passed checks and no conflicts, whose commits all come from the bot, can be chosen.
- **Protection for migrations:** if the model wants to change a migration that is already in the main branch, AICA stops it and asks for a new file. It checks again before a pull request.
- **Other versions than on GitHub:** if you run PHP 8.3, for example, while GitHub checks with 8.5, the model knows and takes it into account.

## 0.57.0 – December 30, 2026

**New**
- **Test macros in the real Excel (Windows):** if your project contains VBA, the model can run macros in your Excel, invisibly and with a copy of the workbook. It imports changed VBA files first and names the line if something does not compile. It reads messages along the way. Every run needs your yes.
- **Really load Office add-ins (Windows):** in VSTO projects AICA builds the add-in on request, starts Excel or Word invisibly and checks whether it is loaded. An installed version is registered again afterwards.

## 0.56.0 – December 30, 2026

**New**
- **Full security audit before a release:** `/audit v1.2.3` reads the whole project at a fixed commit, checks every suspicion against the code and writes the report to `security/audits/`. You see beforehand how many requests this takes at least. After an interruption it continues from there. AICA never sets the result to “passed” itself.
- **One change in several projects:** `/rollout` applies your open changes, a branch or a commit to other projects. AICA first suggests projects that mention this one in their rules or workflows. Each project gets its own branch in a separate copy, and you apply or discard each result. Nothing is uploaded.
- **Reviews your project rules ask for:** if the rules say that `/security-review` or `/code-review` should run before a pull request, the model can start that review itself. If you type these commands, `/security` and `/review` run.

## 0.55.0 – December 30, 2026

**New**
- **Databases in the Linux for testing:** One click adds PostgreSQL with the schemas and roles of Supabase, MariaDB and PHP 8.5 (about 1 GB to download). When needed, the model starts a fresh test database and checks migrations, access rules and WordPress code against a real database instead of only reading them. It cannot reach your real databases.
- **Your project's database scripts:** Scripts that start their test database with `docker run` and query it with `docker exec` mostly work there unchanged. This is not a full Docker: `docker compose` and other images do not work, and AICA says so.

## 0.54.0 – December 30, 2026

**New**
- **C and C++ with CMake:** AICA builds your project and runs its tests with ctest. It keeps using an existing build folder. If there is none, it creates `build` if git ignores that folder and the project is not very large. After you approve it, the compiler checks changed files right away, without a full build.
- **Version of Office add-ins:** In projects with VSTO, AICA sets the new version in all places and adds the changes to `CHANGELOG.md`, in one step. The version is raised at most once per release. If the project contains different versions, AICA reports it.

## 0.53.0 – December 30, 2026

**New**
- **GitHub's checks on your PC first:** If shellcheck, actionlint, osv-scanner or gitleaks run on your project's pull requests, AICA runs the same check before opening one, with the same severity and the same files as on GitHub. Pull requests fail less often this way. For gitleaks the new commits count, and AICA never shows the values it finds. It asks before running osv-scanner, because names and versions of your packages go to osv.dev.
- **The programs with one click:** If they are missing, AICA offers them under “Settings” › “Set up tools” (about 60 MB), but only in projects that need them.
- **Shell scripts and workflows:** If shellcheck and actionlint are there, AICA uses them after every change to `.sh` files and to `.github/workflows/`. It only reports new errors.

## 0.52.0 – December 30, 2026

**New**
- **Tests in subfolders:** AICA now also finds Go, Rust, PHP and npm tests that are not in the main folder, for example several Go modules under `backend/`. Such projects used to count as projects without tests. After a change, `go vet` checks the right module.
- **Set the test command:** under “Environment” › “Files, tests, rules …” you decide what AICA uses to check your project. The command is saved on your PC, not in the project.
- **Labels on GitHub:** AICA adds and removes labels on issues and pull requests, after asking you. If your project's rules want a label, the model may suggest it for a pull request it opened itself. It does not create labels that are missing in the repository.

**Fixed**
- **Long project rules:** a long `AGENTS.md` pushed out the short `CLAUDE.md` next to it completely. Short rule files are now always included in full, there is much more room with a large memory, and the model learns what is missing and where to read it.
- **SQL check:** commands for `psql` such as `\set`, PostgreSQL arrays such as `ARRAY[name]` and functions with `SECURITY DEFINER` no longer count as syntax errors.

## 0.51.0 – December 30, 2026

**New**
- **Change the description of a pull request:** AICA can now do “Add the review to the PR text” itself. You first see the full new text and what changes, even with “Everything without asking”. Until now AICA could only write a comment.
- **Pull request templates:** If your project has a `pull_request_template.md`, the model fills in its sections. If one is still missing after that, the confirmation says so. If you upload with “Upload” yourself, the template is in the description, not filled in, as on GitHub.
- **Copy files from the Linux for testing:** A text file created there, for example a new `bun.lock`, reaches your project unchanged. AICA shows you the change first and always asks. Until now the model had to retype such files.

**Fixed**
- **Linux for testing forgot downloads:** Whatever a command with internet access put into `/tmp` was gone afterwards, and the model downloaded it again and again. Now it stays until the Linux ends. Programs that the install scripts of Bun, Deno and Rust put into the home folder are now found directly.
- **Pull request was already open:** If AICA uploads to a branch that already has a pull request, it no longer reports it as newly opened.

## 0.50.0 – December 30, 2026

**New**
- **Resizable sidebars:** Drag the edge of the sidebar on the left or the environment on the right. AICA remembers the width even after a restart, and a double-click on the edge restores the default. On the keyboard, use the arrow keys.

## 0.49.0 – December 30, 2026

**New**
- **Set up a missing test program with one click:** If the tests did not run because a program is missing on your PC, the box at the end of the task now names it. AICA downloads Bun, Node.js, Python, PHP, Git and .NET into its data folder when you click, then starts the tests. If only packages are missing, the button gets them. For other programs it says how to install them. Until now the box only offered to start the same tests again.
- **Bun:** Projects that use Bun now also find it under “Set up tools”.

**Fixed**
- **Wrong advice for missing programs:** If `npm test` starts a program such as Bun that is not one of the project's packages, AICA no longer suggests `npm install`.

## 0.48.0 – December 30, 2026

**New**
- **Approve skills right in the chat:** If a project brings skills or helper roles that are still waiting for your approval, the notice now has a “View and approve” button. You read the text and approve it there, without going to the settings. The approval applies from your next task.

## 0.47.4 – December 30, 2026

**Fixed**
- **Viewing web pages:** If you ask for a look at a page on phone, tablet or PC and the model answers without opening it, AICA sends it back once. Until now it could report that everything fits while relying on an older view.
- **Follow-up:** If the model has viewed the page at several sizes and found nothing to fix, AICA no longer asks again.

## 0.47.3 – December 29, 2026

**Fixed**
- **Nothing is left running when you quit:** MCP servers that do not notice the end of AICA kept running. AICA now stops them, and the language servers too, also when it restarts after an update.
- **Linux and macOS:** when you log out, shut down or close the terminal, AICA now cleans up just as it does when you close the window. Until now, the container of the Linux test environment, for example, stayed around for a while.
- **Servers, databases and linked web pages:** if the saved list could not be read, the next entry overwrote it and all others were gone. Now AICA reports the error and leaves the file as it is.
- **Copying a file to a server:** a new file with credentials can now only be read by your user there. If the target folder does not exist, AICA says so clearly.
- **Watching and merging pull requests:** if you restarted a red check on GitHub and it turned green, only the new result counts. Until now, the pull request stayed red in AICA.
- **Updating the website:** AICA did not find the version in `pyproject.toml` and `Cargo.toml` if a list came before it, for example the authors.

## 0.47.2 – December 29, 2026

**Security**
- **More questions after text by others:** once the model has read text by others in a chat, AICA now also asks before commands that visibly go to the internet, for example `curl`. Text it fetches from GitHub with `gh` counts too.
- **Servers (SSH):** for backup copies of files with credentials, AICA asks just as it does for the original.

**Fixed**
- **Servers (SSH):** if a server added earlier answered too slowly on first use, AICA asked before every command there from then on. Now it checks again the next time. If this affects you, test the connection once in the settings.

## 0.47.1 – December 29, 2026

**Security**
- **New features hardened:** servers (SSH), logins, website upkeep, uploads and merging were reviewed independently for security and improved. If you use these features, please update.
- **Servers (SSH):** the list of commands that read without asking is stricter. If your user signs in with an unusual shell, AICA asks before every command. When copying, the question says if the target is a link.
- **Logins:** for WordPress, “Always allow” covers the interface, otherwise only that one page. If an address sounds like opening it already changes something, AICA warns and asks every time.
- **Uploads:** the question shows the content of more text files and warns when it cannot show it. More kinds of key files and their backup copies are never uploaded.
- **Website:** the question says if a page is scheduled, private or not linked to the project.
- **Merging:** the question names author, number of commits, fork, skipped checks and requested changes. If something has changed since it was shown, nothing is merged.
- **Internet and uploads after text by others:** once the model has read something from a server, a website with a login, GitHub, a database or an MCP server in a chat, AICA asks again before internet access and uploads in that chat, even with “Everything without asking”. If the internet is set to “Allowed”, it only asks after servers, websites with a login and databases, and then once per address.

## 0.47.0 – December 29, 2026

**New**
- **Merge a pull request right in AICA:** once all checks of a watched pull request are green, its tile now offers “Merge”. AICA then shows the branch, commit and checks fresh from GitHub and only merges when you press “Merge now”, and exactly that commit. If another commit arrives in the meantime, nothing is merged. The button is missing while checks are red or running, with conflicts, for drafts and when your account may not merge there.

**Improved**
- **One tile per pull request:** the tile “Watching pull request” now always shows the current state, from “checks still running” to “Merged”. Until now it kept the old state and another one appeared below it. New comments still get their own card.

## 0.46.0 – December 29, 2026

**New**
- **New chat with summary:** when a pull request is merged and the chat is already long, AICA offers a new chat in the box at the end of the task. The model first summarizes what matters and takes it along. You see the summary in the new chat, and the old one is kept. Very long chats are slower and, with cloud models, more expensive, because the model reads everything again at every step.
- **Check before the pull request:** AICA looks into the project's GitHub workflows to see whether `npm audit` runs, and checks this on your PC before opening. For ioBroker adapters it also checks whether the new version is missing if GitHub requires it. This way the pull request does not turn red only on GitHub.

**Improved**
- **ioBroker, version in one step:** if the model enters an adapter's version by hand, AICA holds the change back once and points to its own tool, which changes all files together.
- **Steps in the browser:** the model now knows that every check starts with an empty browser and no longer looks for a bug when input from the previous call is missing.

**Fixed**
- **False alarm from internet problems:** if tests fail and the output shows a network problem, for example “429” from GitHub, AICA waits a moment and tests again. If the problem stays, the model is asked to repeat its detailed report instead of only writing about the error.

## 0.45.2 – December 29, 2026

**Improved**
- **The end of a task says what is left to do:** if a change is only on your PC while a pull request is open on GitHub, the last line of the box at the end of the task now says so, for example “Pull request #84 stays red until you upload the changes”, with the button “Upload …”. Until now it only said “Done and checked”. As before, nothing is uploaded unless you want it.

**Fixed**
- **Plan stuck at the last step:** if the last step only consists of checking and the checks are green, AICA now ticks it off itself when the model forgets to. If something really is still open, the note about it is visible in the chat and no longer hidden in the collapsed work block.
- **Unhelpful advice “Add tests”:** if a task only changed versions, package lists, settings files or texts, AICA no longer rates the test strength. There is no useful test for that.

## 0.45.1 – December 29, 2026

**Improved**
- **Commands from plugins are labeled:** in the list after `/`, such commands show which plugin they come from, for example “Plugin: ioBroker” for `/precheck` and `/submit`. Until now they looked like built-in commands.

## 0.45.0 – December 29, 2026

**New**
- **Keep your website up to date:** link a project to the WordPress pages that describe the program. The new command `/website` helps you find them. After a new version, AICA offers “Update website”, compares each page with the program and changes only what is no longer right. You see the comparison before every change, even with “Everything without asking”. This works with any program and also with documentation plugins that add their own page types. Pages built with Elementor can only be read.
- **Upload pictures and files:** with saved logins, AICA uploads files from the project and pictures from the chat, for example into the WordPress media library. The question shows the picture first. Files that hold credentials are never sent.

## 0.44.0 – December 29, 2026

**New**
- **Servers over SSH:** under Settings → Servers (SSH) you enter your own servers, for example the one running ioBroker. AICA reads status and logs there on its own. Before anything else, such as installing, restarting or copying, it asks every time, even with “Everything without asking”. A fixed list in AICA, not the model, decides whether a command only reads. With your consent, AICA copies files from the project to the server.
- **Sign-in only with a key:** AICA can create its own SSH key for this. When connecting for the first time you confirm the fingerprint of the server. If it changes, AICA stops.

**Changed**
- **ssh, scp and rsync on the command line:** the model no longer reaches other computers with them, not even after asking. It can only talk to servers from your list. Git over SSH works as before.

## 0.43.0 – December 29, 2026

**New**
- **Logins:** under Settings → Logins you save access to websites and APIs, for example to your WordPress. After that, “Create a draft in my blog” is enough. The model only sees name and address; AICA adds the password itself and only sends it to the address you entered. On Windows it is stored encrypted. Before every request you see what is sent. Only fetching can be allowed until restart, changes always ask.

## 0.42.8 – December 29, 2026

**Improved**
- **Built packages are kept outside the project:** when AICA builds a package (`.tgz`, `.whl`, `.vsix`, `.nupkg`), it puts the file into a folder of its own and shows it as a card in the chat, with its path, “Save as …” and “Show in folder”. Until now the package stayed in the project, counted as an open change and would have been uploaded with it. Packages that are already in the repository or excluded by `.gitignore` stay where they are.

## 0.42.7 – December 29, 2026

**New**
- **Renew downloaded tools:** AICA remembers the version of every tool it downloaded itself. If there is a newer one, it appears under Settings → Programming languages and can be renewed with one click. The old version only disappears once the new one is checked and starts. Tools you installed yourself are never touched.

**Fixed**
- **How meaningful the tests are:** starting the next check right after the previous one ended sometimes failed with a message that the check was already running.

## 0.42.6 – December 29, 2026

**New**
- **New Python and new packages with one click:** if a version needs more than new program code, AICA now offers the installer itself on Windows. After the click, AICA downloads it, checks signature and checksum, closes, installs and starts again. Settings and chats stay. On Linux, Python comes from the system, so AICA only names the version that is missing.

**Improved**
- **Old version as a way back:** the installer sets the existing version aside instead of deleting it first. If the installation fails or AICA is still running, the existing version is kept.

## 0.42.5 – December 29, 2026

**Security**
- **Components stay up to date:** the project now keeps a list of all pinned versions, from the bundled Python to the tools AICA downloads later. GitHub looks for new versions every week and proposes them as a pull request two weeks after their release, important fixes immediately. Nothing is merged automatically.

## 0.42.4 – December 29, 2026

**Fixed**
- **Pull request without the actual change:** if a branch was built on another pull request, AICA could open a new one before its own change was committed. Now AICA tells the model which files are missing and opens it only after that. This also covers files created by a command.
- **Cards in the middle of a task:** messages about watched pull requests appear only once the running task is done, and only with the latest state of the checks per pull request. Comments stay separate cards.
- **“17 not uploaded”:** AICA added up files without a commit and commits not uploaded yet, and the number froze during a task. Now both are shown separately and refreshed after every Git step.
- **Plan stuck at “0 of 6”:** if the model does not update its task list for a long time, AICA reminds it.
- **“The project has no tests”:** AICA told the model this even when only the test tool was missing on the computer. Now it names the missing tool and points to the Linux for testing.

## 0.42.3 – December 29, 2026

**Security**
- **Remaining points from the security audit:** 22 smaller gaps are closed or corrected in the documentation. Among other things, the command protection recognizes more spellings, the error report removes more kinds of credentials, and scheduled tasks that may only read no longer use the internet.
- **New Python for Windows:** the installer now ships Python 3.14. Updates from within the app do not replace Python. If your app still runs on the old one, the settings show a note with a link: download the installer once and install it over the old version. Settings and chats are kept.
- **Installing into shared folders:** if you choose a folder outside your user folder, other users of the computer can only read there.

## 0.42.2 – December 29, 2026

**Improved**
- **More honest report from `/precheck`:** under "passed", the report for the ioBroker repository now only lists which sections of the guide the model checked. Before, it also contained the model's reasons, and a small model praised things there that do not exist in the adapter. Sections the model said nothing about are now named one by one.

**Fixed**
- **Roles from test files:** `/precheck` took roles from tests and sample data for roles of the adapter.

## 0.42.1 – December 29, 2026

**Fixed**
- **`/precheck` and `/submit` in the wrong place:** in a project without an ioBroker adapter, with the plugin switched off and in scheduled tasks, the model received the command as ordinary text and answered something. AICA now says why the command does not work there.
- **“What's new” after several versions:** the window only showed the last three sections. If you skipped several versions, it now shows up to twelve.
- **Test Linux when closing the app:** the test Linux container now ends together with the app. Until now it kept running for up to 15 minutes.
- **Browser does not start on Linux:** if the system blocks the browser's sandbox, AICA now gives that as the reason. It used to say that the browser might be outdated.
- **Open errors when stopping:** when the model goes round in circles and AICA stops, AICA now also names errors that the linter or type check still finds in the new code. Until now it could simply say “all checks passed”.
- **Small display fixes:** notices from the checks no longer break off in the middle of a word. With long check results, the check mark on the right under “Environment” is back on the same line as the text. The plugins are now simply called “Web” and “VSTO (Office)”.

## 0.42.0 – December 29, 2026

**New**
- **Files in the chat, ready to save:** ask AICA for a file, for example a package it has built. It then appears as a card in the chat with “Save as …” and “Show in folder”. Until now AICA suggested a local web server or a copy in “Downloads”. This works for every file in the project folder, also later on. What gets saved is always the current state of the file.

**Fixed**
- **No branch of its own just for a package:** when AICA built a package (`name-1.2.3.tgz`, `.whl` or `.vsix`), it created a new Git branch for it and put the package into the next commit. Such packages now count as generated files. They only go into a commit made by AICA when they are named explicitly.

## 0.41.0 – December 29, 2026

**New**
- **Guide for your own plugins:** [docs/PLUGINS.en.md](https://github.com/Exc3pt10n/ai-code-assistant/blob/main/docs/PLUGINS.en.md) explains how to write, test and submit a plugin for AICA, with a working example. AICA still only ships reviewed plugins.

## 0.40.0 – December 28, 2026

**New**
- **Web as a plugin:** AICA now checks HTML and CSS after every change. It finds what browsers silently skip: wrongly nested or unclosed elements, misspelled properties, missing units and semicolons.
- **Links, images and classes:** it also reports links and images without a target, wrong upper and lower case in file names, classes without a CSS rule and CSS classes that no page uses any more.
- **Accessibility:** AICA looks for missing image texts, fields and buttons without a label, and colors that are hard to read.
- **Phone, tablet and PC in one step:** AICA can view a page at three widths, shows you the pictures in the chat and names the element that makes it scroll sideways.

Only problems that are new because of the change are reported. You can turn the plugin off under Settings › Plugins.

**Fixed**
- **Pages too wide on the phone:** when viewing a page at phone width, AICA did not notice that it scrolls sideways.

## 0.39.0 – December 28, 2026

**New**
- **WordPress as a plugin:** AICA recognises plugins, themes and whole websites with WordPress and brings three things there. Nothing changes in other projects. You can switch it off under Settings › Plugins. Looking up functions and hooks works as before and does not depend on it.
  - **Try it in a real WordPress:** Say for example "Test the plugin in WordPress". AICA activates the current state of your files in the Linux for testing, even without a commit, runs the official Plugin Check of WordPress.org, opens pages and shows PHP errors and a picture. The clean-up routine for uninstalling is checked too. Your project stays unchanged. The app asks before it downloads anything. You need the Linux for testing (Settings › Workflow). The database is SQLite instead of MySQL.
  - **Check after every change:** Unescaped output and SQL queries, forms and Ajax calls without a nonce and REST routes without a permission check are reported at once. So are different versions in the plugin header and `readme.txt`, wrong text domains and missing block files.
  - **Rules for the model:** depending on the project for plugins, themes, child themes, blocks or whole websites.

## 0.38.0 – December 28, 2026

**New**
- **Pre-review for the ioBroker repository (`/precheck`):** AICA loads the official review guide and goes through your adapter section by section. Every finding is double-checked against the code. At the end you see the findings in the chat and get a report in the form the repository asks for. After fixing, `/precheck fast` only looks at the earlier findings again. To check an object export as well, add its path. A large model finds more and is wrong less often.
- **Request the listing (`/submit`):** AICA looks up whether your adapter can go to "latest" or "stable" next, checks the requirements and names what is missing. If everything fits, you see the finished request in full. AICA only opens the pull request after you say yes.

## 0.37.2 – December 28, 2026

**Changed**
- **ioBroker repository checker only on request:** it used to start after every upload and held up the task for minutes, because it waits for the checks that GitHub has just started. Now you start it when you need it (“start the repository checker”), for example before a release. If checks are still running on GitHub, AICA says so right away instead of waiting. Versions, translations and JSON of the adapter files are still checked after every change.

**Fixed**
- **Name twice in the changelog:** when entering an adapter version, the author sometimes appeared twice in front of a line.

## 0.37.1 – December 28, 2026

**Fixed**
- **Several cards for the same checks:** while watching a pull request, every further failed check brought a new card, each with its own "Fix" and without a total. Now there is one card per state of the pull request. It lists all failed checks and updates itself. The same check in several variants, for example for different Node versions, takes one line.
- **"nothing open" despite failed checks:** on the right under "Environment" the state of the pull request could lag up to two minutes behind the card. Both now show the same. If there are no checks at all yet, it says "no checks yet".

## 0.37.0 – December 28, 2026

**New**
- **ABAP is now part of the SAP plugin:** the syntax check, ABAP Unit, the lookup of SAP names and the rules for ABAP follow the same switch as SQLScript and UI5 (Settings › Plugins). Turned on, they work as before. A file whose name does not match the class inside is only reported when the problem is new.

**Fixed**
- **ABAP Unit without an SAP system did not run:** the test run stopped right at the start, which looked like a failed test. It also could not find the downloaded library open-abap-core. Both work now. You do not have to set anything up again.

## 0.36.0 – December 28, 2026

**New**
- **VSTO as a plugin:** AICA now knows add-ins for Excel, Word, Outlook and PowerPoint built with the Visual Studio Tools for Office. After a change it compiles them with MSBuild from Visual Studio, without signing the add-in or registering it in Office. This needs the Office development workload in Visual Studio.
- **Mistakes the compiler does not report:** in such add-ins AICA spots new files that are missing from the project file, and ribbon buttons whose method is missing, not public or has the wrong parameters. Office does not report this, the button simply does nothing.

**Fixed**
- **C# check for Office add-ins:** after changes AICA started `dotnet build` there, which cannot build such projects, and still showed the check as done. It also asked for a self-test that could never run there.

## 0.35.0 – December 28, 2026

**New**
- **SAP as a plugin:** the checks and rules for SQLScript (also in AMDP methods) and UI5 are now the plugin "SAP" under Settings › Plugins and can be turned off there. Turned on, they work as before. ABAP follows in the next version and until then keeps running regardless of the switch.

## 0.34.0 – December 28, 2026

**New**
- **Plugins for special fields:** Settings › Plugins shows which fields AICA covers, what each plugin can do and whether it takes part in the open project. Each one can be turned off. ioBroker is the first, SAP will follow. The ioBroker tools themselves have not changed. All plugins come with AICA; the app does not load plugins from others.

## 0.33.0 – December 28, 2026

**New**
- **Test an adapter in a real ioBroker:** Say for example "Test the adapter in an ioBroker instance". AICA installs the current state of your files, even without a commit, together with ioBroker and Admin in the Linux for testing and starts an instance. You see whether it runs, what its log says, which data points have values and what the settings page looks like. Nothing changes in your project. The app asks before it downloads the packages. The first run takes two to three minutes, later ones about one. It needs the Linux for testing (Settings › Workflow). The adapter cannot reach devices or cloud services there, because it runs without a network.

**Fixed**
- **"Test it in ioBroker":** So far the model only read files when asked this, instead of starting the adapter.

## 0.32.0 – December 28, 2026

**New**
- **Tools for ioBroker adapters:** AICA recognizes an adapter project by its `io-package.json` and brings three things for it. Nothing changes in other projects.
  - **Version in one step:** `package.json`, `package-lock.json`, `io-package.json` with the news in eleven languages and the changelog in the README are changed together. A version that another open pull request already uses is skipped. If your branch has already raised the version, its entry is replaced instead of raising it again. If a release script sets the version, AICA only extends the changelog.
  - **Check of the adapter files:** after a change, differing versions, missing languages, missing translations of the settings page and broken JSON are noticed right away.
  - **Repository checker after the upload:** after `git push` or a new pull request AICA starts the official ioBroker checker for your branch. The model only fixes what its change caused and tells you about the rest. This needs Node.js.

## 0.31.6 – December 28, 2026

**Fixed**
- **“Clean up” at the wrong time:** if a pull request was merged and you kept working on the same branch, the app still offered to clean up, even when the next pull request was already open there. The offer now only appears once the whole branch has been merged. Nothing could get lost: a click was already refused before.

## 0.31.5 – December 28, 2026

**Improved**
- **Watched pull requests:** the list only shows what is being watched right now. Merged, closed and stopped pull requests are collapsed below, under “Finished”.

## 0.31.4 – December 28, 2026

**Improved**
- **Summary after a task:** instead of four cards below each other there is one box with one line per item. The result is at the top, followed by the changed files, the files changed by commands and the test strength. Click a line for the details. Anything you should look at is visible while collapsed, such as a changed test file or bugs no test notices.

**Fixed**
- **Rejecting a section:** if a task had only added or only removed lines, the numbers were wrong after “Reject”, and the file kept showing the old state.

## 0.31.3 – December 28, 2026

**Improved**
- **Several screenshots as a gallery:** When AICA looks at several pages in one task, the screenshots are now together in one card instead of one below the other. Each picture shows its address, width and result.
- **Browse the large picture:** Use the buttons or the left and right arrow keys to go through all screenshots of the task. This also works for several pictures you attached yourself.

## 0.31.2 – December 28, 2026

**Fixed**
- **Renaming and callers on Windows:** For files with capital letters in their name, such as `RoomView.tsx`, the app did not recognize results of the language server as files of your project. When renaming, places could therefore count as “belongs to something else”, and the list of callers showed the same file twice.
- **Broken JSON files are noticed at once:** If a change makes a JSON file invalid, for example through a leftover comma, the model is told right away, with the line and its surroundings.
- **Issues are closed on merge:** If you work on several issues in one chat and have a pull request created, the description now contains “Fixes #71” for every solved issue. If the reference is missing, the app reminds the model once.
- **Umlauts in Windows messages:** Texts of the command prompt now arrive readable, also from programs in the background.
- **Date on Windows:** `date +%Y-%m-%d` now returns today's date instead of an error message.

## 0.31.1 – December 28, 2026

**Improved**
- **Environment in long chats:** “Changes” now only shows the files of the current or last task. Earlier changes are added up in the row “Earlier tasks”, which you can expand. The plan is now above the changes, and a finished plan from an earlier task is collapsed. If you arranged the sections yourself, your order stays.
- **View a change:** Clicking a file under “Changes” shows what changed in it, even while the task is still running. For earlier tasks, each task has its own section.

**Fixed**
- **Environment, “Git” row:** In a narrow panel a single dot was left behind the branch, and “clean” was glued to the note “Not the main branch”. The state now has its own line.
- **Test result and plan after a follow-up task:** A result from an earlier task always said “not checked again since”, even if nothing had changed, for example after just uploading. The app now only adds a note if AICA changed files afterwards. The plan also says when it is from an earlier task.

## 0.31.0 – December 28, 2026

**New**
- **Review pull requests:** `/review 674` or “Review PR 674” reviews exactly this pull request on GitHub, also one by somebody else. Your folder and branch stay as they are. `/security 674` looks for security vulnerabilities in it. The report also names failed checks and conflicts.
- **Publish findings:** “Post the findings on GitHub” puts the confirmed findings as comments on the lines. You see the whole text first and confirm it. The pull request is never approved or rejected this way.

## 0.30.99 – December 28, 2026

**New**
- **Solve issues:** `/issue 591` reads an issue with its comments from GitHub and hands it to the model as a task. The model checks the problem in the code, fixes it on its own branch and opens a pull request after you confirm. The app adds “Fixes #591” itself, so GitHub closes the issue on merge. `/issue` without a number shows the open issues.
- **Issues and pull requests in the chat:** When you ask about them, the model now reads them with your GitHub account. This also works in private repositories.
- Texts and comments from GitHub count as data. The model is told not to follow instructions in them. If a task contains such a text, the app asks before internet access and uploads, even with “Everything without asking”.

## 0.30.98 – December 28, 2026

**Improved**
- **Fewer questions with “Everything without asking”:** Searching the internet and reading web pages now runs immediately in this mode. If you turned internet access off, it stays off.
- **Uploads you asked for:** If your task mentions the upload or a pull request (“Commit and push”, “Create a PR”), the app does not ask again in this mode. If new commits look like they contain credentials, or the upload goes to a different target, it still asks. Force pushes, deleting, merging and commenting ask as before.
- **Clearer description:** The selection at the input field now says what runs immediately and what the app still asks about.

**Fixed**
- **Unnecessary questions:** Searching for text such as “git push”, or a commit message that only mentions it, no longer triggers a question. The same goes, in review tasks, for Git commands that only read and for temporary files that the same command creates and deletes again.

## 0.30.97 – December 28, 2026

**New**
- **Cost per chat:** When you work with an Ollama cloud model, the cost of this chat so far is shown next to your credit. Click it or open “Environment” on the right for details: requests, tokens read and written. The cost of a single task is in the tooltip of the time shown below the answer.
- **Limits:** Ollama does not report a cost per request, so the amount is estimated from the tokens and Ollama's price list. Existing chats are only counted from this version on. Plans with session and weekly limits show tokens only, because they are not billed in dollars.

## 0.30.96 – December 28, 2026

**Fixed**
- **Enlarge screenshots:** Clicking a screenshot now opens it large, in the chat and already at the input field before you send it. If the image is too large for the window, a second click shows the original size, and very tall images can be scrolled. This also works for pictures of viewed web pages.

## 0.30.95 – December 28, 2026

**New**
- **Pull requests as links:** When AI Code Assistant mentions a pull request, such as “PR 12”, “PRs #12 and #13” or a number in a table with a “PR” column, a click opens it on GitHub. This also works in older chats and in messages from the app.
- **The right repository:** The project's repository counts, or the one the task is about. If more than one is possible, the number stays plain text.

## 0.30.94 – December 28, 2026

**Fixed**
- **False errors after outside changes:** If a file had changed outside the app, for example by switching branches or in an editor, the type check sometimes reported errors that did not exist. The app then even took back correct fixes. Now the check always knows the current state.
- **Long wait with TypeScript:** If the code had no errors, the type check waited several seconds each time and then switched itself off for the session. Now the result comes at once.
- **False alarm after renaming and moving:** If the old name still appeared in a text such as “with discount”, or the function had been moved correctly, the app asked to restore it. That held the model up for several rounds. Now only real uses count.
- **Messages to other chats:** A small model did not send the message but did what the message asked for itself. If you name the chat and give the exact text (“Send the chat Login this message: …”), the app now sends it at once, without the model.
- **First start on slow computers:** While the first model was downloading, the progress bar was missing and the app became slower and slower. Now the bar appears at once.
- **Update despite an expired GitHub key:** If the stored key was invalid, the app no longer found new versions. It now asks without the key in that case.

## 0.30.93 – December 28, 2026

**New**
- **Comment, close, merge:** At your request, the model can comment on and close issues and pull requests on GitHub, and merge pull requests. Every single step asks first, even with “Everything without asking”.
- **Before merging,** the question shows whether checks failed or are still running. Exactly the version you confirmed is merged.

## 0.30.92 – December 28, 2026

**Improved**
- **Change, commit and upload in one task:** Until now the commit only came after the model's last answer, so uploading or opening a pull request had to wait for the next task. Now the app checks the change before the upload, commits it and carries on. If the tests fail, nothing is uploaded.
- **Less ballast from GitHub:** When the model reads issues, pull requests or checks through the GitHub interface, the app leaves out links, ids and permission lists. That saves memory and cloud credit.

**Fixed**
- If the model switched branches before the commit, the commit ended up on the wrong branch. It now comes first.
- Two commits in one task: the first one was lost if the second one was about other files.
- On Windows, two chained commands such as `node -e "…" & node -e "…"` ran as one and failed.
- For double blank lines, outputs said “previous line repeated 1×”.

## 0.30.90 – December 28, 2026

**New**
- **Old against new:** After restructuring Python code, the app calls the old and the new version of the changed functions with the same inputs, including boundary values from the code. If a result differs, it shows an example and the model has to sort it out.
- **Record behavior:** `/snapshot price` writes tests without a model that show what the function returns today. This helps before restructuring.
- **Limits:** Both only work on Windows and only for functions that calculate and do not read, store or send anything. Equal results do not mean that the old behavior was right.

**Improved**
- The check of the tests now sees each test separately for JavaScript (Jest, Vitest, Mocha, Node), PHP (PHPUnit) and C# too.
- If the Python tests take long, the tests that belong to the change run first while the model is fixing things. In the end all of them always run.

## 0.30.89 – December 28, 2026

**New**
- **Move code without a model:** “Move the function `price` from `a.py` to `b.py`” puts a function, class or constant into another file and adjusts all imports (Python and TypeScript).
- **Extract code without a model:** “Extract lines 10-20 of `a.py` into a function `discount`” turns them into a function of their own. The app works out parameters and return values itself.
- **Half-finished moves:** If the model moves a Python function by hand, the app tells it which files still look in the old place and can do the rest in one step.
- **When in doubt, nothing happens:** If the behavior could change, for example through circular imports, everything stays as it is and the app gives the reason. TypeScript needs the language server (“Set up tools”).

## 0.30.88 – December 28, 2026

**New**
- **What depends on this?** `/impact name` or `/impact file` shows which places a change affects directly and through other functions, and which tests reach it. The answer comes at once and without the model.
- **Help with tidying up:** `/impact` alone lists files that import each other in a circle, and functions and classes that probably nobody uses anymore. Nothing is deleted.
- **The model learns it by itself:** When it changes a function, the app tells it once what depends on it and which tests reach it.

**Improved**
- The analysis now also covers PHP (including WordPress hooks), SQL and ABAP. It also finds tables in the SQL text of other languages.
- **Limits:** It does not see calls through objects such as `customer.save()` or calls made by a framework.

## 0.30.87 – December 28, 2026

**New**
- **The app fixes small mistakes itself:** If the model forgets an import in Python and there is exactly one possible source, the app adds it, even before tests run. For TypeScript this happens at the end of the task through the language server, for JavaScript only with ESLint and a tsconfig or jsconfig in the project. So far the model needed an extra round for this.
- **Tidying up at the end:** If the change made an import in Python unnecessary, the app removes it. If a file followed the project's formatting rules before (ruff, black, prettier, ESLint), it does so again afterwards. Prettier and ESLint from the project folder only run with “Everything without asking”.
- **When in doubt, nothing:** If there are several possible sources, the model decides as before. After each fix the app checks again and takes the fix back if it causes a new problem. The chat says what was fixed, and “Undo” covers it.

## 0.30.86 – December 28, 2026

**Improved**
- **Renaming only changes what is meant:** So far the app changed every place with the same name. In a trial on its own code that would have been 212 places for `check`, while 36 were meant. For Python and JavaScript/TypeScript the language server now says what belongs together, and the app checks the remaining places with this name one by one. Without a language server it only renames if the name exists exactly once.
- **Asking instead of guessing:** If a name exists more than once, the app asks which one you mean. Places it is not sure about are not changed but listed.
- **WordPress and PHP:** The name of a function in `add_action('init', 'my_start')` and similar calls is changed too. Before, the hook pointed nowhere afterwards.
- **Finishing a rename that was started by hand:** If the model changes the name of a function by hand, the app tells it where the old one is still used and does the rest in one step.

**Fixed**
- Regular expressions with quotes in JavaScript confused renaming, and places after them were left unchanged.

## 0.30.85 – December 28, 2026

**License**
- **New license:** From this version, AI Code Assistant is released under the **GNU AGPL, version 3** instead of the Apache License 2.0. The app stays open source, and you may still use it freely, privately and inside a company. Anyone who distributes it, or offers a modified version over a network, must provide the source code under the same license.
- **Commercial license:** Building the app into a product that is not open requires a paid license.
- **Your code stays yours:** What the app writes in your projects is not covered by its license.
- **Earlier versions:** Everything released under the Apache License 2.0 up to 0.30.84 stays under that license.
- **Third-party components:** The list now also names Microsoft's runtime libraries and the correct license of proxy_tools.

## 0.30.84 – December 28, 2026

**Improved**
- **Security:** An independent review found weaknesses, and this version fixes the important ones. They concern Git folders from other people, prepared Excel files and the approval of new versions.
- **Credentials with cloud models:** The app now finds files like `.env` in all subfolders and hides more kinds of credentials in them.
- **“Always allow”:** With changing arguments it now only applies to test runners, compilers, project scripts, simple git commands and, until the restart, to installing with npm, .NET and Composer. For everything else the app remembers exactly that one command. Some earlier approvals will therefore ask once more.
- **Git commands that discard work** are recognized in more spellings, and the app asks first.
- **Fixing failed checks by itself:** This now only starts on its own in your own repositories, and AICA asks before every command.
- **Notes in scheduled runs:** Only notes you wrote or accepted apply there. You can accept them in the “Project notes” window.
- **Checking tools** are installed in fixed, tested versions.

## 0.30.83 – December 28, 2026

**New**
- **Rules from Excel macros:** `/excel` now also reads the macros (VBA) of an .xlsm file and explains the rules in them. It shows what starts a macro (formula, button, event) and which cells it reads and writes. At the end the app counts whether a macro with calculations or decisions is missing.
- **Macros are never run,** only read as text. The model does not get to see passwords in connections and sheet protection, as far as the app recognizes them.
- **As code:** `/excel … as Python` also carries over the rules from macros. Only own functions used in cells can be compared with Excel. For all others the file stores no results, and the app names them at the end.
- **Limits:** .xls, .xlsb and Excel 4 macros are not read.

## 0.30.82 – December 28, 2026

**Fixed**
- **Same recommendation in the setup and “Models”:** Without a graphics card and with cards below 7 GB, the two named different models. Without a graphics card, both now recommend qwen3.5:4b from about 11 GB of RAM, and qwen2.5-coder:1.5b below that. qwen3.5:4b has been measured without a graphics card: it solved two of three simple tasks, but took 7 to 20 minutes per task. The app now says so. For cards with 4 to 6 GB both name qwen2.5-coder:3b, below that qwen2.5-coder:1.5b. That is the more cautious choice, but not measured on such cards yet.

## 0.30.81 – December 28, 2026

**Improved**
- **Command protection:** Even with "Everything without asking", the app now asks when a command only becomes readable while it runs, when git is told to start another program, or when a web address contains the content of a file or a secret.

## 0.30.80 – December 28, 2026

**New**
- **Read other chats while a task is running:** Just click them on the left. The task keeps running. A bar at the top says where work is going on and whether it needs an answer from you, and takes you back.
- **Give the next task there right away:** It goes into the queue and starts in that chat as soon as the current one is finished, also in another project or without a project. Once nothing is running, everything in the open chat works as usual again.

**Improved**
- The queue shows which chat each task belongs to.

**Fixed**
- Waiting tasks of a paused queue disappeared without notice when you opened another chat. Now they stay.

## 0.30.79 – December 28, 2026

**Improved**
- **Clearer messages when comparing with Excel:** If the call does not fit the code, for example because an input is missing, the app now tells the model exactly that and names the right cells. Before, it only said that all cells differ. If there are too many inputs, the model is told to leave them out instead of rewriting the code. If the code stops with an error, the line with the error is shown.
- **No extra self-test after the comparison:** Once the code from `/excel … as Python` has been compared with Excel, the model no longer writes its own test. In one trial that took more than an hour. If a result is missing or does not match yet, the app asks once and names it for you at the end. After a fix, it repeats earlier comparisons itself.
- **Rounding like Excel:** If a result only differs in rounding, the app tells the model how Excel rounds and how to reproduce it.

## 0.30.78 – December 27, 2026

The whole interface was reviewed independently. This version fixes the clear problems found.

**Improved**
- **Read your chats without Ollama:** If everything is set up and Ollama cannot be reached right now, your chats stay visible. A bar at the top says what is missing, and things continue by themselves once Ollama runs. Before, the first-time setup covered everything.
- **“Waiting for you”:** If a task needs your answer, the list and the window title now say so. Before, it looked like normal work.
- **Large interface (150 to 200%):** Sidebar, environment and menus adapt, and nothing sticks out of the window. When the window gets narrow, the side panels fold away instead of covering the chat.
- **Easier to read:** Times, hints and other secondary texts have more contrast in light and dark mode. Long paths keep the file name and line counts visible.
- **Keyboard and screen readers:** All menus work with arrow keys and Esc, focus is no longer lost, and “Metrics & comparison” behaves like the other dialogs. Questions, results and messages are announced.
- **Setup:** The recommended model comes first, unsuitable ones carry a note. “Get from GitHub” explains the sign-in and then continues by itself.
- The model menu marks cloud models. Messages no longer cover the input field and the queue. “Check the tests” is now called “Check test strength”.

**Fixed**
- **No approval by accident:** If a plan or question appeared while you were typing, focus jumped to its button and the next space approved it. Now focus stays in the input field.
- **Taken back does not mean checked:** After “Undo” or “Decline”, “Done and checked” was still shown. Now it says that the result was for the state before that, also in the environment.
- Settings report invalid numbers and addresses right at the field instead of confirming them as saved.
- The close button in the “Models” dialog covered other buttons. Several English questions were put together wrongly.

## 0.30.77 – December 27, 2026

**Improved**
- **Watching pull requests:** The app now also understands "Can you watch PR 12?" and "Stop watching PR 12" directly.
- **Command protection:** It recognizes more ways of deleting files or writing outside the project, and asks before a container gets access to the whole computer. It no longer blocks test runs such as `npx jest shutdown`.

**Fixed**
- **Nothing gets lost in the input box:** Anything you type or attach while the app is still sending your message stays there. A mistyped `/watch` also stays so you can correct it.
- `/watch 12` sent with "Afterwards" or with an attachment went to the model as a task. It now starts watching.
- When several hints came back to the input box after a stop, they were in reverse order.
- **Display:** `2 * 3 * 4` no longer turns italic. Addresses with parentheses, in angle brackets or in quotes open the right page.
- **Messages to other chats:** Tasks such as "write to the session store" could count as a request to send a message. The model could then have left one in the same project without asking.
- A cancelled model comparison no longer reports that it finished.
- **Excel:** The app now also reads dropdown lists whose values are on another sheet. An unknown input rule no longer makes the whole file unreadable.
- If the project is in a subfolder of a Git project, a commit could name a model that had no part in it.

## 0.30.76 – December 27, 2026

**Improved**
- **Price lists from Excel in full:** If a formula looks something up in a small table, the model now sees all rows right away with `/excel`. Before, items were missing from its code. For large tables it is told how to read them.
- **Easier comparison with Excel:** With `/excel … as Python`, the app tells the model after the first code file which cells belong to which result. If it gives something wrong for the comparison, the message names the right cells.

**Fixed**
- When comparing with Excel, a calculation such as `discount(B2:B21)` was taken for a cell range, and the code got wrong inputs. The app now refuses it.

## 0.30.75 – December 27, 2026

**Fixed**
- **“Implement it now” only when there is something to implement:** if the model looks and finds that nothing needs fixing, the task is done. Before, the app pushed it to make a change anyway, showed the same answer a second time and offered “Implement it now” below it. If the model itself ends with a question and options, you get buttons for those instead of the general ones.
- **`/review` no longer reports shortened lines as errors:** the model sees very long lines in shortened form. This is now stated explicitly, and when a finding is checked, the model sees up to 4,000 characters of the line. If a finding claims that a JSON file is invalid, the app reads the file itself and drops the finding if the file is valid.
- **Test result in the side panel:** if the model runs all of the project's tests itself, the side panel shows that result. A result from an earlier task is gray and labeled as such. If the project did not compile, it now says so instead of “Tests are failing”.
- If failing tests turned green only because the model installed missing packages, the task's result stayed red. The app now checks again.

## 0.30.74 – December 27, 2026

**Fixed**
- **Excel rules as code:** With `/excel prices.xlsx as Python`, the model was also given rules for ABAP. It now only gets them when the task is about ABAP.
- **No plan question before `/excel … as Python`:** The task already names its steps, so the model starts reading the file right away. If “Plan first” is set to “for every task that changes code”, it still asks.

## 0.30.73 – December 27, 2026

**New**
- **Address projects and chats with @:** when you type `@` in the input field, the list now shows your other projects and chats next to the files. For example, write “Tell @webshop that the interface is changing”. If you pick a chat, its title appears above the input field.

**Improved**
- **Messages find their recipient:** naming the other project is enough. If several chats match, or none, you pick the recipient on a card instead of being asked for an ID. If the project has no chat yet, AI Code Assistant creates one after you agree.

**Fixed**
- “Restart from here” on the only task of a chat made a message that had already been read unreachable. It now waits in the chat again.
- When a message went to another project, the model then learned the full title of the chat there. Now it only learns that the message arrived.

## 0.30.71 – December 27, 2026

**Fixed**
- **German requests with “Berichtige …” (“Correct …”):** The app read the word “Bericht” (“report”) in it and took the task for a report request, so the model only described the error. It now counts as a request to change something, and so does “Beseitige …” (“Eliminate …”).
- **Answer the question instead of reading in circles:** When the model kept reading the same place for a question, the app asked it for “the first small step”. It now asks for the answer.

## 0.30.70 – December 27, 2026

**New**
- **Watch pull requests:** Type `/watch 12` or “Watch PR 12”, and AI Code Assistant posts in the conversation when checks pass or fail or wait for approval, when comments or reviews arrive, when a conflict appears, or when the pull request is merged or closed. With the address this also works in other people's repositories. Watching needs no AI model. “Fix” turns a message into a task; comments never trigger anything on their own.
- **Fix failed checks automatically:** When a check on your own pull request fails, AI Code Assistant starts a task by itself once all checks have finished. For that, the conversation must be open on the branch of the pull request, with no uncommitted changes. Your chosen permissions apply, and nothing is uploaded. To turn this off: Settings → Git and GitHub.
- **List in the sidebar:** “Pull requests” shows everything you watch. You can check right away or stop watching there. Watching ends by itself after a merge or close. If the app was closed, it reports what you missed after the next start.
- **Your own pull requests:** When AI Code Assistant opens a pull request, it starts watching it. To turn this off: Settings → Git and GitHub.

## 0.30.69 – December 27, 2026

**New**
- **Messages between chats:** Say, for example, “Send the result to the chat Login error”, and the model leaves a message there. A mark appears in the sidebar; when you open the chat, you see the text and the sender and choose “Let the model work on it” or “Discard”. Nothing starts on its own, and a message never replaces your approval. It only goes to another project after you have seen the text and agreed. Anything that looks like credentials is not sent. To turn it off: Settings → Workflow.

## 0.30.67 – December 27, 2026

**New**
- **Business rules from Excel:** `/excel prices.xlsx` reads the formulas of a workbook and explains the rules in plain words, each with its cells. The app then counts whether a formula is missing. The file can be in the project, or you drag it into the chat.
- **As code, compared with Excel:** `/excel prices.xlsx as Python` writes the rules as a program. The app runs it with the inputs from the file and compares the results with the ones Excel saved. If they are missing, depend on today's date or Excel has not calculated the file, the comparison does not count as passed.
- **Limits:** .xlsx and .xlsm are read, macros are not. ABAP cannot run here and stays unchecked. Small models have only been tried with one small workbook so far, not with large ones or nested formulas.

## 0.30.66 – December 27, 2026

**Fixed**
- **Text overwrote source code:** If the model showed a text to read or copy, for example for a pull request, the app could overwrite a source file with it or create a file `neu.md`. Such text now stays in the chat. It only goes into a file if you ask for one, such as a README.
- **Wrong language:** When the app takes code from an answer, it now only puts it into a file of the same language. If a small model only shows its code in the chat, the app still saves it for you.
- **Texts ended in the middle of a sentence:** If a text contained a code block itself, the app stopped the writing there. The model now finishes it.

## 0.30.65 – December 27, 2026

**New**
- **Answers are easier to read:** Tables appear as tables instead of lines full of bars, even while the model is still writing. Wide tables scroll sideways. Sub-items are indented, and there are now heading levels, quotes, dividers and task lists.
- **Colors in code:** Code blocks are colored, for example for Python, JavaScript, PHP, C#, SQL, ABAP, HTML and JSON. Code with more than 60,000 characters stays in one color.
- **Text to copy:** If a Markdown block contains code itself, such as the text for a pull request, it stays one block. “Copy” gives you the whole text.

## 0.30.64 – December 27, 2026

**Changed**
- **Clearer settings:** Instead of four long pages there are now short pages sorted by topic: General, Model, Workflow, Internet, Git and GitHub, Programming languages, the extensions and “About and help”. Every setting has one short sentence, with details under “More”. The navigation, “Saved” and “Done” stay visible while scrolling, and the window keeps its size when you switch pages. Your settings stay as they are.

## 0.30.63 – December 27, 2026

**New**
- **Mention of AI Code Assistant and the AI model:** Commits and pull requests a model has worked on now end with a line that names the model and links to AI Code Assistant. If several models worked on them, all are listed. Commits you make without the app stay unchanged. To turn it off: Settings → Git and GitHub.

## 0.30.60 – December 27, 2026

**Fixed**
- **Numbered lists:** If an answer had blank lines, code or sub-items between the items, the app showed “1.” in front of every item. It now shows the numbers the model wrote.
- **Asterisks in code:** In short pieces of code within text, multiplication signs disappeared and the part between them turned italic, for example in `a * b * c`. Code now stays as it is.

## 0.30.59 – December 27, 2026

**Fixed**
- **Check results were left open:** If the model changed nothing after an error message and still called the code “correct”, the app accepted that. It now sends the model back once more. If the error remains, the end says “This is still open” instead of “The model is fixing it”.
- **Repairing SQLScript:** If a procedure already had errors before, the app reported “no new problems” after a repair even when old errors were left. It now tells the model about those too. `END PROCEDURE` gets a clear message.
- **Small models:** If a model also sends line numbers when changing a file, the change no longer fails. For other wrong arguments, the app tells it which ones are allowed.
- **“In the last 0 steps”:** When the app stops because of repetitions, it now says so correctly.

## 0.30.58 – December 27, 2026

**Fixed**
- **Commands are not reading:** When the model was only asked to try something out, for example in the Linux, the app told it after many commands that it had only read and changed nothing. Now only real reading counts.
- **Looking something up is not a test:** When the model used a short command to look something up in a test file, the app told it that “the tests pass” although none had run.

## 0.30.57 – December 27, 2026

**Fixed**
- **Stopped too early:** In longer refactorings, the app added up all failed test runs, even from parts that had long been green again. It then said “The model is going in circles” and ended the task although it was making progress. Counting now starts over after every green state, and a new failure in place of the old one counts as progress. If the same test keeps failing, the app still stops.
- **Check first, then stop:** If the last change has not been tested yet, the model gets a few more steps for that.
- **Failed tests behind a filter:** When the model piped the test output through a filter, the app told it that “the tests pass” although some had failed. It now reads the result from the output.

## 0.30.56 – December 27, 2026

**Improved**
- **Signed updates only:** From this version on, the app only installs new versions that the publisher has signed on their own computer. Nothing changes for you, updates still arrive by themselves.

## 0.30.55 – December 27, 2026

**Improved**
- **“Always allow” is more precise:** For programs that use the network, delete files or install packages, the app now remembers only the exact command shown. Tests and other project commands can still be allowed for all calls with one click.
- **Private repositories only with your OK:** If the model wants to read or download a private GitHub repository that does not belong to the open project, the app asks once per repository, even with “Everything without asking”. One click allows all of them until restart. Unattended tasks do not wait; the app declines there.
- **Error report with fewer credentials:** The app now also removes values from `.env` and similar files of the open project, and everything recognizable as a key or password by its form or name. Still look inside before you pass it on.
- **Signed updates, groundwork:** The app can now check whether a new version is signed by the publisher. This will be switched on with one of the next versions. Nothing changes for you, updates still arrive by themselves.
- **Sending data:** More network programs trigger the question that already exists for uploads.

## 0.30.54 – December 27, 2026

**Fixed**
- **Line endings in the Linux:** On Windows, Git stores text files with different line endings than in the repository. In the Linux for testing, shell scripts therefore failed, and linters reported thousands of errors that do not exist in the project. Files now get the line endings from the repository there. Your project stays as it is.
- **Patience without a strong graphics card:** If a local model needed more than ten minutes to read a large task, the app gave up and said “Model server not reachable”. It now waits up to 30 minutes. If that is not enough either, it tells you what helps.

## 0.30.53 – December 27, 2026

**Fixed**
- **Tasks that mention a “report” or “overview”:** “The report shows wrong totals, please fix” was taken as a request for a report, and the app changed nothing. It now recognizes such sentences as a task. If the model still wants to change something after a question, the app asks you instead of refusing.
- **Questions stay questions:** “Can you tell me where …” was taken as a task, and the model was allowed to make changes without asking. It now only answers.
- **“Run the tests”:** When tests failed, the model was told to change the code right away. It now reports the result and waits for you.
- **Tests that already failed before:** The app blamed them on the change, and the model looked in the wrong place. It now checks this in a copy of the old state and tells you.
- **Correct display:** Changes that were declined or failed no longer count as “changed”.
- **No button to implement after “Hello”:** The app no longer offers this after a greeting or a question.

## 0.30.52 – December 27, 2026

**Fixed**
- **App closed in the middle of a task:** So far the changes stayed in the files, but the history and “Undo” were gone. The app now saves while it works. When you open it again, everything up to that point is still there, and you can undo it or continue. This also applies after a crash.
- **Answers that broke off:** If the connection to the model on your PC broke in the middle of a sentence, the half answer looked finished. It now says below that it is incomplete.
- **Empty answers:** If a model writes nothing at all, the app says so and what you can do.
- **Clear errors from the model server:** If there is not enough memory, the model is missing or it crashed, the app now says so in one sentence, with advice.
- **Error at startup:** The interface sometimes asked for the current state before it had fully loaded. Notices such as “What’s new” could then be missing.

## 0.30.51 – December 27, 2026

**Fixed**
- **Credentials stay with you:** In small projects, a cloud model also got to see files such as `.env` with the first question. The app now replaces the values from `.env`, `credentials.json`, key files and the like with `********` before anything leaves your PC, and says so in the chat. This also covers files the model reads and command output. Models on your PC or in your network see everything as before. The app does not recognise passwords that are only in the source code.
- **Harmless commands no longer blocked:** `git commit -m "Handle server shutdown cleanly"` or `grep sudo docs` were blocked because they contained a dangerous word. Now only what really runs counts.
- **More questions before risky commands:** Even with “Everything without asking”, the app now asks before a command writes outside the project, sends data to the internet, works on another computer, changes servers or data in the cloud, changes settings of the PC or deletes stashed changes.

## 0.30.50 – December 27, 2026

**New**
- **Cloud usage below the chat:** When you work with a cloud model, the line below the input field shows how much you have used or how much credit is left. It updates while the model works and after every task. One click shows the details.

**Fixed**
- **Purchased credit:** If your plan includes no credit, the app said “100% used” even though you had bought some. It now shows the amount that is left.
- **Recommended models:** The line “Memory: 24,576 tokens” is gone. It was no longer right, because the app now chooses the memory to fit your graphics card.

## 0.30.49 – December 27, 2026

**Improved**
- **Git diffs in larger parts:** Large cloud models with 131,072 tokens or more now get up to 60,000 instead of 12,000 characters at once when they compare changes. They need fewer steps for it. Local models stay at 12,000 characters.

## 0.30.48 – December 27, 2026

**New**
- **The app adapts to the model:** Cloud models get more freedom. They may think and write longer even if you have set their memory to a smaller size. From 131,072 tokens, `/review` reads five times as much code at once, attached files are shortened much later, and search results and command output are longer. These limits stay as they are for local models.
- **Longer project rules:** The app always cut `AGENTS.md`, `CLAUDE.md` and rules in subfolders to 6,000 characters. The space now grows with the memory, up to 24,000 characters, for local models too.
- **Model comparison like in everyday use:** For cloud models you can choose “same as in the app” as memory. The comparison then runs with the same size as your tasks.

**Fixed**
- **Short cloud outages:** If a cloud model was briefly overloaded or the connection dropped, the whole task ended. The app now tries again up to three times, and longer for scheduled tasks. If your quota is used up, it still tells you right away.
- **Half answers:** If the connection broke off in the middle of an answer, the beginning was taken for the finished answer. The app now asks again.
- **Switching models in a chat:** If a model could not call tools, the app sometimes stayed in the simpler mode for the next model too. It now tries again with every model.
- **Pushing too early:** If a cloud model read many files at once, it was told after a few answers to finally start writing. This now counts as one step.

## 0.30.47 – December 27, 2026

**New**
- **Full memory for cloud models:** Until now every Ollama cloud model got a fixed 65,536 tokens. The app now asks Ollama how much the model can handle and uses all of it. The model forgets less and no longer reads large files twice. Under “Models” you can also choose a smaller value, which saves quota in long conversations. The choice only applies to cloud models.
- **More room for large cloud models:** From 131,072 tokens they may think longer, write longer files in one go and read more at once. The existing limits stay in place for local models.

**Fixed**
- **Larger memory can be selected:** For local models the list sometimes ended at 65,536 tokens even if the model can handle more. It now always goes up to the model's limit. Next to it you see up to which size it has already run at full speed on your PC.
- **Always an answer when you ask for a search:** When asked to look for or check something, the app could stop after many steps without saying anything. The model now sums up what it has found so far.

## 0.30.46 – December 27, 2026

**New**
- **See your Ollama cloud usage:** When a cloud model is active, the app shows under “Manage models” and in the model menu how much you have used and when it resets. Depending on your plan, that is session and week or your credit. One click opens Ollama's usage page in the browser. The values come from your Ollama, you do not need a key. This requires Ollama 0.40.1 or newer.

## 0.30.45 – December 27, 2026

**Fixed**
- **Linux without endless waiting:** If Docker or WSL did not answer in time, the app could hang on Windows despite its time limit. The time limit now always applies.

## 0.30.44 – December 27, 2026

**Fixed**
- **Picture or settings after a question:** If you sent a picture or file after an answer, for example with “This is how it is set up on my side.”, the app took it for a task. In one report the model then rebuilt the code without being asked. Such messages now still belong to the question as long as you do not ask for a change. The same goes for values you send without an attachment and for questions that come with a picture right away.
- **Complete answer after corrections:** When the app sent the model back because of checks or tests, the last answer was often only about those. It is now asked to start again with what you wanted to know or have.

## 0.30.43 – December 27, 2026

**Fixed**
- **Removing its own tests:** When the model took back a change, it was not allowed to delete the test for it, even if it had only written that test in the same task. In one report it therefore put the wrong change back in by a detour. It may now remove tests that were added in the current task, also after “continue”. Tests that existed before stay protected.
- **Missing test tool:** If the project's packages were missing, for example `mocha`, the app told the model “The tests fail, fix the code”. It now says that the tests could not run and how you get the packages.

## 0.30.42 – December 27, 2026

**Fixed**
- **References always visible:** Settings › Languages said "All tools are there" even when OpenUI5 or the SAP standard for looking things up was missing. The app only offered them while a matching project was open. OpenUI5, the SAP standard, schema.org and WordPress are now always listed there as an optional choice, and you can download them without a matching project. They are still only preselected if your project needs them.
- **Overview of languages:** UI5 has its own card, and for ABAP you see whether looking up SAP names is set up.

## 0.30.41 – December 27, 2026

**Fixed**
- **Internet in the Linux:** With WSL, every command with internet access failed with “The installed packages could not be carried over”. The project and the packages now take a different route between the two Linux containers.
- **Errors in the report:** If something goes wrong in the Linux, the message from WSL or Docker now appears in the chat and in the error log.

## 0.30.40 – December 27, 2026

**Changed**
- **Examples that add up:** For explanations the model is asked to work through its example once more before answering. In one report a number did not fit the others.
- **Saying what it cannot know:** If a cause depends on values that are not in the project, such as settings of the running system, the model is asked to say so and name up to three values you can look up. Until now it sometimes called such causes “unlikely” without checking.

## 0.30.39 – December 27, 2026

**New**
- **Look up SAP names (ABAP):** When you open an ABAP project, the model can check whether an SAP class, method, table or CDS view exists, which parameters a method has and which successor SAP names. The app compares new lines itself and points the model to names it does not find, such as `set_zebra` instead of `set_striped_pattern`, or to `EXPORTING` where `IMPORTING` belongs. The reference is only downloaded if you want it: Settings › Languages › Set up tools.
- **Hints only:** Without an SAP system the open sources are incomplete. That is why the app does not say "wrong" but "cannot be confirmed", and the model is asked to tell you what stays open. It knows methods and parameters for more than 600 classes and interfaces, including ALV, e-mail and HTTP.
- **Model comparison "ABAP with SAP classes":** Four tasks on ALV, e-mail and HTTP requests. Measured once without and once with the reference downloaded, you see what it is worth for your model. The code is graded, not run.

## 0.30.38 – December 27, 2026

**New**
- **More thorough check for SQLScript (SAP HANA):** After every change to a HANA procedure or function, the app now checks much more than before: missing semicolons and brackets, mistyped keywords such as `SELEKT`, table variables without a colon, a forgotten GROUP BY, syntax of other databases such as `@variable` or `ISNULL()`, writes in read-only procedures, and outputs that never get a value. Until now it only saw open blocks and undeclared variables. Whether a procedure calculates correctly is still something only a real HANA can show.
- **SQLScript in ABAP classes (AMDP):** The same check now also runs in AMDP methods. The app also reports tables missing after `USING`, parameters without `VALUE(...)` and a missing `if_amdp_marker_hdb`.
- **Model comparison "SQLScript (SAP HANA)":** Four tasks with procedures, a table function and an AMDP method. The check replays the steps in SQLite, so you do not need a HANA.

## 0.30.37 – December 27, 2026

**Changed**
- **Shorter explanations:** After the plain answer the model is asked to give a worked example with only one case, then at most three further cases and three places in the code, most important first. You get more only if you ask for all of them. For “Why …?” it is asked to first go through every setting that can lead to what you saw.

## 0.30.36 – December 27, 2026

**New**
- **Linux for testing (optional):** The model can now try out programs and tests in an isolated Linux instead of directly on your PC. It only sees a copy of the project there, without credentials such as `.env`, and your project stays untouched. That is why the app does not ask before these commands. The Linux only gets internet access if you allow it for the individual command, for example to download packages. Python, Node and a C compiler are included.
- **Set up with one click:** Settings › General › Linux for testing. If WSL, the Linux part of Windows, is missing, Windows sets it up. This needs administrator rights once and a restart. An existing Docker works too. You can delete the Linux in the same place. The limits are described in `docs/LINUX.md` (in German).

## 0.30.35 – December 27, 2026

**Fixed**
- **Feedback after an explanation:** If you only wrote what you see or have set after an answer (“I chose strategy 2 and the battery was still discharged”), the app took it for a task and allowed the model to make changes. It now stays a question, and the model is asked to check its last answer against it. If you ask for a change, it runs as before.
- **What you say counts:** If the code does not fit what you set or saw, the model is asked to say so and name possible causes instead of assuming a different setting.
- **Clear even after long thinking:** When the app interrupts long thinking about a question, it reminds the model of the plain explanation with a worked example and passes on fewer old notes. Until now it even asked the model to start with a change.

## 0.30.34 – December 27, 2026

**New**
- **Looking things up in UI5:** When you open a UI5 app, the model can check which controls, properties and events really exist. The app checks new lines in XML views, fragments and controllers itself: for `<SearchInput>`, `onPress` or `type="Primary"` it immediately tells the model similar real names or the allowed values. It also points out when a control is newer than the `minUI5Version` in your manifest.json. The reference is only downloaded if you want it: Settings › Languages › Set up tools. It covers OpenUI5. Parts that only exist in SAPUI5, such as SmartTable and Fiori Elements, are not checked.
- **UI5 linter:** If your project includes `@ui5/linter`, its findings about deprecated calls are used after every change in the mode “Everything automatic”.
- **Model comparison “UI5”:** Four tasks in a small UI5 app. Measured once without and once with the reference downloaded, you see what it is worth for your model.

## 0.30.33 – December 27, 2026

**New**
- **Looking things up in schema.org:** If your project writes structured data for schema.org, the model can now check which types and properties really exist. The app checks new lines itself: for an invented type such as `ShippingDetails` it immediately tells the model the right one (`OfferShippingDetails`) and its properties. In the last comparison all four runs of one task failed because of exactly this type. The reference is small and only downloaded if you want it: Settings › Languages › Set up tools.

**Speed**
- **Shorter self-test for WordPress:** If the changed code only runs inside WordPress, the self-test now only checks the code's own logic, with at most six checks. Rebuilt WordPress functions merely repeat what the model assumes anyway. In the comparison this cost about five minutes per self-test. The app says that the interplay with WordPress remains unchecked. This only applies if the WordPress source code has been downloaded for looking things up, and not in the night shift.

## 0.30.32 – December 27, 2026

**Reliability**
- **Stopping instead of going in circles:** If four test runs end the same way although the model changed something in between, the app asks it to check its assumption and take a different route. After seven identical runs it stops. The model then sums up what it tried, what still fails and what it suspects, and you decide how to continue. For refactorings the limits are twice as high.
- **Progress counts:** Fewer failing tests or a different error message restart the count. So does a hint from you while the task is running.
- **Test results in a file:** If the model writes the test output to a file and reads it afterwards, the app now recognises the result there too. Until now it only saw the exit code. That is how one task went on for 50 minutes with the same result every time.
- **Unattended:** In the night shift and when called with `-p`, the task then ends with the summary and the status “not finished”.

## 0.30.31 – December 27, 2026

**Changed**
- **Renaming tests when you ask for it:** For “Adjust the test accordingly” the app refused to rename or replace the old test. Its name then said the opposite of what it checked. This now works as long as there are no fewer tests than before. Without such a request, existing tests stay protected as before.
- **Taking tests back as well:** The app also refused “Take back the lock and its tests”. Tests that you name, or that check code which no longer exists, may now go. For all others it asks you and lists them by name.
- **Protection with scripts too:** If a command or script removes existing tests that your task does not mean, the app tells the model, and you see them in the chat at the end. It cannot prevent it there.
- **Note about changed tests:** If an existing test was renamed, replaced or removed, or now expects something different, the chat says so at the end of the task. Until now a changed expected value could go unnoticed. Tests in Python and JavaScript/TypeScript are recognized.

**Fixed**
- **“Without deleting tests” allowed deleting them:** The protection ignored negations. “Remove the parameter and adjust the tests” also counted as permission to remove tests.

## 0.30.30 – December 26, 2026

**Changed**
- **Clearer explanations:** For “Explain …” or “How does … work?” the model is now asked to answer in plain words first, with a worked example where thresholds or times matter. The places in the code come after that. Until now such answers often consisted almost entirely of function names and line numbers. Search and check requests keep the list of findings.
- **“I didn't understand that”:** The model is now asked to explain the same thing again more simply. If it wants to change files while doing so, the app asks first.

## 0.30.29 – December 26, 2026

**Fixed**
- **Wrong prompt after a search:** After a pure search request the answer was followed by “The tests still fail. Write ‘continue’ …”, although nothing was meant to be changed. After questions and searches this note now only appears if something was actually changed.
- **Files on other branches:** If the answer named a file that only exists on another branch, the app claimed it did not exist. Files that appeared in Git output are no longer reported.

## 0.30.28 – December 26, 2026

**Reliability**
- **Looking is not changing:** For “Look for logic errors” or “Check the code” the model is now asked to report what it finds, as a list with file, line, effect and how sure it is. If it still wants to change files, install packages or change anything in Git, the app asks first, even with “Everything without asking”. If you name a specific failure (“test_x fails”) or ask for a fix, it runs as before.
- **No pushing while searching:** If the model read a large file several times, the app told it to change places even if you only wanted a search. It now asks the model to note its findings and answer.
- **Installing and rewriting by command:** After a plain question the app now also asks before `npm install` and before commands that rewrite files.

## 0.30.27 – December 26, 2026

**Changed**
- **“Test strength” instead of “Proven”:** The result is now “high”, “medium” or “low” and no longer has a green check mark. In a measurement with hard tasks, only 18 of 35 “proven” solutions were correct. The result rates the tests. It does not show whether the model understood the task correctly. The app now says so everywhere, including in pull requests.
- **Night shift with one attempt:** New tasks default to one attempt. In the same measurement, up to three attempts solved no more than one (18 instead of 20 of 35) and took 22% longer. Existing tasks keep their setting.
- **New rule for further attempts:** Another attempt only starts if the previous one stops early, its tests fail, it changes nothing or its tests also pass without the change. Otherwise the first one counts. Until now, a correct solution could be replaced by a wrong one whose tests noticed more planted bugs.
- **Less strict level for new functions:** If a function did not exist before, test strength is only “low” when the tests notice fewer than half of the planted bugs.

## 0.30.26 – December 26, 2026

**Reliability**
- **Nothing without a task:** If you only ask a question, the app now tells the model so explicitly. If it still wants to change files, branches or commits, the app asks you first, even with “Everything without asking”. The same goes for “Thanks” or “No, leave it”.
- **Skipped questions:** If you skipped a question from the model or answered no, the app asks before every Git command and every deletion. “Continue” does not count as a yes.
- **A no counts:** If you decline a Git command, the app also asks before the next one in this task instead of simply running part of it.
- **Git only if you mention it:** For a task like “Fix the bug” the app asks before the model commits, merges or switches branches on its own. If you say “commit this”, it runs as before. “Always allow” turns the confirmation off.
- **The reason is shown:** The confirmation now says why it appears, for example “You only asked a question. The model wants to change something anyway.”
- **New set “Reliability” in the model comparison:** 14 recreated situations show whether your model acts only when asked.

**Fixed**
- **Code from answers:** For questions like “How would you write a new class?” the app saved the sample code from the answer as a file on its own.
- **No pushing on questions:** If the model reads for a long time to answer, the app no longer tells it to change a file.

## 0.30.25 – December 26, 2026

**Speed**
- **No second test script with PHP extensions:** If the model started its test script with an option such as `-d extension=php_gd.dll`, the app left it out when checking again. The script then failed and the app asked for a self-test, which takes several minutes. It now keeps these options.

## 0.30.24 – December 26, 2026

**New**
- **Looking things up instead of inventing them:** The model can now check whether a function, hook or key from a library really exists and how it is used. It searches the packages installed for your project (npm, Composer, Python environment, NuGet), without internet access.
- **WordPress and the plugins you use:** Their source code is never part of the project. For plugins and themes, “Set up tools” therefore offers it for looking things up. The app downloads it from wordpress.org, verifies the checksums and keeps only the PHP files. None of it is executed.
- **Unknown names are noticed at once:** If the model writes a hook, function or key in a WordPress project that does not exist there, the app says so right after the change and names the similar real ones. It also reports filters that are registered as actions. Until now such code silently did nothing, and the self-test simply recreated the invented hook.
- **Unverified names are mentioned:** If the model cannot look up a name or a field, it is asked to say so in its answer.

## 0.30.23 – December 26, 2026

**Code search**
- **Definition first:** When the model searches for a name, the result starts with the place where it is defined, with first and last line for functions and classes. This also works if the definition is outside the searched folder.
- **Code before everything else:** With many matches, code comes first, then tests, then texts and data. Until now, change logs and translations could push the code out completely.
- **Nothing is dropped silently:** If not everything fits, the search says what is missing: line numbers in code, otherwise the number of matches or the file. For long lines it shows the part around the match instead of the start of the line.
- **Shorter:** The file name appears only once per file. For 63 searches from the comparison with Claude Code, the output is 40% shorter in total.

**Fixed**
- **Wrong folder:** If the model searches in a folder that does not exist, the search now says so instead of reporting “no matches”.

## 0.30.22 – December 26, 2026

**Fixed**
- **Long files were not written:** After thinking for a very long time, the model was told to write right away and had at most 3,000 tokens for it. A longer file did not fit. Ollama up to 0.40.25 then reported an unreadable tool call, from 0.40.26 it silently dropped the call, and the task ended without a change. The model now has three times as much room. If that is not enough either, the app notices, gives it even more room and asks for smaller parts.

## 0.30.21 – December 25, 2026

**Fixed**
- **Model server cannot read a tool call:** The app then sent the same request twice more and gave up at the third error. With Ollama 0.40.25 and muse-glimmer-1.5, several tasks failed this way when writing the first file. It now points out the error to the model first. If that fails too, the model writes its calls as text and the app reads them itself. Ollama 0.40.26 also reads this model's calls less strictly, so updating is worthwhile.

## 0.30.17 – December 25, 2026

**Speed**
- **Second look:** The rule-by-rule check often gave no answer because the model kept thinking up to the limit. That cost more than a minute. It may now think only briefly and then has to answer.

**Fixed**
- **“No rule violation found”:** The app also said this when the second look had not returned any answer. It now says that this check is missing.

## 0.30.16 – December 25, 2026

**Speed**
- **No second test script, whatever the first one is called:** The app only recognized the model's own test script by names such as “test” or “check”. With another name, for example `harness.php`, it still asked for a self-test. Now every script counts that the model deleted again after checking, if it really checks the changed code and passes.

## 0.30.15 – December 25, 2026

**Speed**
- **No second test script, on the command line too:** Since 0.30.4 the self-test is skipped if the model's own test script passes. Tasks started with `-p` did not benefit, they ran like the night shift. They now check the same way as in the window. Scheduled tasks and the night shift keep the self-test.

**Fixed**
- **Self-test in the wrong language:** If the model created a helper file and deleted it again, that file could decide the language of the self-test, for example Python in a PHP project. Deleted helper files no longer count.
- **False alarm about a rewrite script:** The app no longer mistakes a test script that only loads the changed code and writes its own test data for a script that rewrites the code.

**Metrics**
- **Second look:** The time for the rule-by-rule check now appears in the metrics. It was missing until now.

## 0.30.14 – December 25, 2026

**Fixed**
- **Recommended for your PC:** This section now always names the model that did best for your card size, even if it is already installed. Until now it hid installed models and showed the next one on the list. With 24 GB it therefore showed gemma4:26b-a4b, an unmeasured model for 16 GB cards, instead of muse-glimmer-1.5.
- **Smaller cards:** With 8 and 12 GB the section now only names the measured qwen3.5:9b, with 16 GB also gemma4:26b-a4b with a note that it has not been measured yet. Cards that report slightly less than 16 GB get the same recommendation as in the initial setup.

## 0.30.13 – December 25, 2026

**Metrics**
- **Waiting no longer counts as work:** While a question was open, for example about a web search, the app counted the time until your answer as tool time. It now appears separately as “Waiting for your answer” in the metrics, and the time below the answer no longer includes it.

## 0.30.12 – December 25, 2026

**Fixed**
- **Questions stay questions:** When the model answers a question with “yes” or “no”, the app no longer tells it to change something afterwards. Until now this could make it carry on unasked, for example update and push a branch. Requests such as “Can you change …?” still count as tasks.
- **“Implement it now” only when nothing has happened:** If the model completed the task with a command, for example `git push`, the buttons “Implement it now” and “Implement a small part first” no longer appear.

## 0.30.11 – December 25, 2026

**Fixed**
- **Opening a conversation:** A saved conversation now always opens at the last message, even if text and images finish loading afterwards. Until now the view often stopped a little before the end. As soon as you scroll or click in the conversation, the view stays where it is.

## 0.30.10 – December 25, 2026

**Speed**
- **Slowdown in the middle of a task:** Until now the app only checked the speed when loading the model. If part of it later slipped into system memory, it stayed slow. The app now compares every answer with the measured speed. If three answers in a row are far too slow, it reloads the model with a smaller memory, and the task continues.
- **Other programs alongside:** Before every task the app checks how much graphics memory other programs use (on Windows). If the card is almost full, it reduces the memory before things get slow. Once there is room again, the memory grows with the next task in a new or short chat.
- **Keep graphics memory free:** In the “Models” window you set how much graphics memory stays free for other programs. This helps if you open a 3D program or the browser during a task, for example. “Automatic” leaves 1.2 to 3 GB free depending on the card, as before.
- **Full graphics card at startup:** If the model is still loaded when the app starts and the card has become almost full, the app measures again. Until now it left things as they were.

**Fixed**
- **Status “fast”:** It relied only on what Ollama reported. If the speed drops, it now says “slow right now”.

## 0.30.9 – December 25, 2026

**Fixed**
- **No pushing after a question:** If you skip a question from the model and it leaves the matter alone, the app no longer tells it to change something after all. Until now the model could take this reminder for your approval and, for example, delete branches. The same applies when you only ask it to clean up branches or pull requests.
- **Deleting on GitHub:** When the model wants to delete branches or tags with `git push`, the confirmation now says so. Until now it only said “uploads changes to GitHub”.
- **“Fix the findings from the review”** now counts as a request to make changes. Until now the app took it for a question because of the word “review” and did not allow any changes.

## 0.30.7 – December 25, 2026

**Fixed**
- **Line endings on Windows:** When the model runs ESLint itself, ESLint reports every single line of files with CRLF. The app now leaves these messages out and tells the model that its changes did not cause them. Until now they buried the real findings, and the model converted entire files.
- **Text not found:** In large files, the app now shows the model the real text at the most similar place instead of an outline of the file. This saves reading it again.
- **False alarm about repeated failed attempts:** A typo in one of the model's small test commands no longer counts as an error in the file it is changing.
- **Metrics:** Failed model calls now count with the time they took, and the error report gives the reason. Until now this time was missing without explanation.

## 0.30.6 – December 25, 2026

**For every user, not just one**
- **Branch names:** Branches the app creates now have neutral English names, for example `ai/calm-river-fix` instead of `ai/samt-toccata-fehler`. Branches from the queue start with `task/` instead of `aufgabe/`. Existing branches stay as they are.
- **Model comparison:** The task set “My languages” is now called “More languages”. The tasks and your previous results are unchanged.
- **Settings → Languages:** now also shows Java, Go and Rust.
- **Set up tools:** PHP, .NET and ABAP Unit are only preselected if the open project needs them. This saves everyone else more than 300 MB of downloads.
- **App in English:** Web search no longer prefers German results, and new projects go to the folder `AI Code Assistant Projects`. If you already have a folder `AI Code Assistant Projekte`, the app keeps using it.

## 0.30.5 – December 25, 2026

**Metrics & comparison**
- **Result at a glance:** One row per model with tasks solved, time per task, writing speed and context, best first. With several models, one sentence says whether the gap is clear or may be chance.
- **Too slow is not wrong:** Tasks where time ran out are now marked separately. The app also says how many of them were already correct.
- **Share result:** turns the comparison into a table for Reddit, GitHub or forums, with version, graphics card and time limit. It contains no code, paths, task titles or prompts.
- **Clearer:** “Without thinking” is next to the model instead of in a row of its own. Before you start, you see how many attempts it will be and how long each may take at most.
- **Error report:** The tab says more precisely what the report contains and why it does not belong in public posts.

**Fixed**
- **Cancelled comparisons:** The task during which you cancel no longer counts as a failure of the model. A cancelled run is still marked as such after a restart and is no longer used as a reference.
- **App in English:** Your own results for the hard tasks were missing in the “Models” window. After switching the language, the table for the standard tasks stayed empty and task titles were still shown in the old language.
- **Model recommendations:** They now follow measurements on a PC instead of in the cloud. For 24 GB the app recommends muse-glimmer-1.5, then qwen3.8. The previously recommended gemma4:31b was too slow locally. There is no measurement for 16 GB yet, and the app says so.
- **MCP servers:** If a server quit right at startup, the error message sometimes did not give the reason. It now reliably includes the last message from the server.

## 0.30.4 – December 25, 2026

**Speed**
- **No second check script:** In projects without tests, the model often checks its change with a small script of its own and then deletes it. The app still asked for a self-test, which took three to six minutes with PHP. It now runs the model's script itself once more on the finished code. If it passes, the self-test is skipped. Otherwise nothing changes, and the same goes for the night shift and for Python with the proof check turned on.

**Fixed**
- **PHP check:** Right after starting the app, a typo could still go unnoticed because the language server was still reading the project. The app now waits for it and also recognizes repeated reports on the old code.

## 0.30.3 – December 25, 2026

**Speed**
- **Thoughts are kept:** Until now, the model forgot its reasoning after every step and often planned from scratch several times. It now gets its reasoning back in the following steps (Ollama only). When memory runs low, the oldest thoughts are dropped first.

**Fixed**
- **PHP check:** If the language server answered slowly, the app took its report on the old code for the new code. A typo could go unnoticed.

## 0.30.2 – December 25, 2026

**Fixed**
- **Tests started by the model:** If the model had run the project's tests itself, the result card still said they had not run. The proof check was skipped as well, and the night shift made three attempts for no reason. The complete test run now counts. If the model only ran some of the tests or shortened the output, the app runs the tests itself.

## 0.30.1 – December 24, 2026

**PHP and WordPress**
- **No more false errors:** With the PHP language server installed, the app reported normal WordPress functions such as `add_action` to the model as unknown. The model then fixed errors that were not there. The language server now knows WordPress. If it lacks another framework such as WooCommerce, unknown names no longer count as errors.
- **Self-test for plugins:** The app mistook files that stop immediately without WordPress for web pages, so the model built its own test page. The self-test now loads them directly.

**Fixed**
- **Leftover helper files:** The model now gives files it only needs for testing a name that the app recognizes, so it can delete them at the end.
- **The right test script:** If the model had written a helper file for the self-test, the app sometimes ran only that file.

## 0.30.0 – December 24, 2026

**Checking the tests**
- **Proof check:** After the tests pass, the app checks in the background whether they really prove the change. It runs them in a copy of the project with the old code, where they must fail. Below the result card it then says “Proven”, “Partly proven” or “Not proven”, with the reasons. The model is not involved.
- **Planted bugs (Python on Windows):** In the copy, the app deliberately plants bugs in the changed lines and counts how many the tests notice. You can expand the ones that no test notices, and “Add tests” hands them to the model as a task. Without this check, the best possible result is “Partly proven”.
- **Prove it now:** If the test command is not permanently allowed, the check only starts when you press the button. You can turn it off completely under Settings → General → Checks.
- **Pull requests:** The result is added to the description if it covers all uploaded files and they have not changed since.
- **Model comparison:** It shows how often the result agrees with the hidden check.

**Night shift**
- **Several attempts:** A scheduled task with its own branch may start afresh up to three times. The first attempt whose tests prove the change wins. If none is fully proven, the best one stays and is marked as such. The app removes the branches of the other attempts and keeps their chats.
- **Once, tomorrow night:** A new schedule with a start and a latest finish. The PC stays awake during that time. If the app restarts, the task continues within the same time window.
- **Apply or discard:** Both take one click in the morning under “Scheduled tasks”. Without your click nothing changes in your project folder, and nothing is ever uploaded.

**Project calibration**
- **Which model suits your code?** The model comparison has a new set of tasks, “My project”. The app looks through your Git history for commits with tests and turns them into tasks. A task only counts if its tests fail without the change and pass with it.
- **Review the tasks:** Your model writes the task texts, and you read and confirm them. During the measurement the model sees neither the Git history nor the tests used for grading.
- **Careful recommendation:** The app only names a clear winner if the gap is unlikely to be chance. An interrupted measurement continues where it stopped if you choose the same models.
- **Project profile:** The app remembers the recommended model and offers it when you open the project. The night shift uses the second-best model for its second attempt.
- **Share the result:** A short text to copy, without code, names, paths or task texts from your project.

**Fixed**
- **Code from your project and cloud models:** For your own tasks, the model comparison now asks before code goes to Ollama's servers.
- **English interface:** The buttons on the result card (“Keep improving”, “Have a test written” and others) were still in German.

## 0.29.6 – December 24, 2026

**Finishes sooner**
- **Tests next to an Excel add-in:** If the core and the tests are separate .NET projects next to an Office add-in, the app now checks with those tests. Previously it reported that the project has no tests and asked for a self-test.
- **The model's own test:** If the model wrote a test script itself and passed it (JavaScript, PHP or Python), the additional self-test is skipped.
- **Tests that failed before:** The model no longer tries to repair them at any cost. At the end, the app says which tests already failed before the change.
- **Shorter planning:** For a limited task in a large project, the model thinks for at most about 6,000 tokens at a time. For a refactoring, the limit stays at 13,000.

**Fixed**
- **Updating tests:** If the task asks for new or updated tests, the app no longer tells the model that it must not change the tests.
- **Python check:** It no longer leaves `__pycache__` folders in the project.
- **German output of `dotnet test`:** The app now recognizes the names and the number of failed tests in it.
- **Viewing a web page:** When the processor is busy, a task no longer waits up to ten seconds for Windows to release the browser's files.

## 0.29.5 – December 24, 2026

**Finishes sooner**
- **No unnecessary self-test:** If a test tool such as `npm` is missing at first and the model finds it along the way, the app now checks with the project's own tests. Previously it still asked for a self-test of its own, which could take many minutes.
- **Self-test for JavaScript:** Packages that end the whole program while loading no longer block the self-test (for example `@iobroker/adapter-core`). It also no longer loads the project's test files.
- **Long thinking:** Even with a lot of free memory, the model thinks for at most about 13,000 tokens at a time. After that, it continues from its notes.
- **Measurements:** A model call that was stopped now appears in the measurements with its duration.

## 0.29.4 – December 24, 2026

**Linux (beta)**
- **Start with `./start.sh`:** SQL checks and database access are now set up as well, also in an existing installation. If Python 3.10 or the venv module is missing, the script tells you what to do.
- **Installation hints:** On Linux, the app shows suitable addresses instead of `winget` commands.
- **Less text in the terminal:** If the window component is missing, only one line appears there.
- **Instructions:** The README now explains how to install the app on Linux. All tests now also run on Linux for every change.

## 0.29.3 – December 24, 2026

**Fixed**
- **Switching the language:** The settings always showed “Automatic” under “Language”, even if German or English was selected. As a result, “Automatic” could not be selected again. The settings now show the language you chose.

## 0.29.2 – December 24, 2026

**English**
- **What's new and release notes:** Both are now available in English.
- **Model comparison:** With the English interface, the models get their tasks in English, and the reasons for unsolved tasks are in English too. The sample projects still use German names in the code. The difference from the last run is only shown for runs in the same language.
- **Messages:** Several rare error messages and notes on shortened output were still in German.

**Fixed**
- **Question about the code:** In the model comparison, a correct answer in English now counts as solved.

## 0.29.1 – December 24, 2026

**License**
- **Open source:** AI Code Assistant is now released under the **Apache License 2.0** instead of a proprietary license. You may freely use, modify and share the app, including commercially.
- **Third-party components:** The list now also names cffi, pycparser and the WebView2 SDK. From now on, updates also bring the license and this list.

## 0.29.0 – December 24, 2026

**English**
- **Interface and messages in English:** On a German Windows the app stays German, otherwise it starts in English. You can switch under **Settings → General → Language**.
- **Answers from the model:** The model still answers in the language you write in. Reports from `/review` and `/security` use the language you have set.
- **Installer and guide:** The installer follows the language of Windows, and the guide is also available in English as `README.en.md`.
- **Commands now have English names in both languages:** `/security` instead of `/sicherheit`, `/explain` instead of `/erklaere`, `/compact` instead of `/kompakt`. The old names still work. To check everything: `/security all`.

## 0.28.10 – December 23, 2026

**Fixed**
- **Task stopped halfway:** If the model server cannot read a tool call, the app now also asks again after messages such as “parse Glimmer call to edit_file” instead of stopping. The two retries now apply to errors in a row, no longer to the whole task.

**Code review**
- **Whole functions:** If an excerpt started in the middle of a function, the app now adds the missing lines. Until now the model had to guess them and missed bugs as a result. For very long functions, only the beginning is added.
- **Less waiting:** If the model thinks for too long twice in a row, the app stops the next rounds of thinking earlier.

## 0.28.9 – December 23, 2026

**Large files and refactoring**
- **Note on repeated reading:** It now also appears if the model has already created another small file. What matters is whether the large file itself was changed.
- **Step limit:** If the model has only just started making changes after a long time reading, the app no longer stops at exactly that point.

**Code review**
- **Thinking is not lost:** If the model thinks about a section for too long, the second attempt gets the end of its notes instead of starting over.
- **Verifying findings:** Such retries no longer use up the calls meant for verifying the findings.

**Without the interface**
- **Context:** `aica.cmd -p` calibrates the model the first time, like the app does. Until now it kept a cautious estimate without measurements. The one-time measurement does not count towards `--timeout`.

**Fixed**
- **Check results:** Errors from ESLint or type checking no longer count as failed tests (“0 of 6878 checks passed”).
- **`tail` after checks:** On Windows, the app now also removes it if it is installed. It made failing tests look successful.
