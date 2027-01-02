# Parallax Studio Beta 4

This Linux x86-64 build needs glibc 2.43+, SDL3, desktop OpenGL 4.1+ and Python 3.11+. Keep the extracted folder together. Open a terminal in the folder containing this guide and choose how to start.

| Start with | Run | What happens |
| --- | --- | --- |
| Your agent | `./start --message` | Copy one prompt. Studio can stay closed. |
| A terminal | `./start` | Choose a client and access. |
| Studio | `./start studio` | Open the Hub. Press **N** to make a project or **F2** to connect an agent. |

If you used the website installer, use `~/.local/bin/parallax start` in place of `./start` and `~/.local/bin/parallax studio` to open Studio. Both routes use `~/ParallaxGames` by default. Pass the same `--folder DIR` each time to work elsewhere. Keep a backup before editing an existing game in the beta.

The prebuilt tools handle data-only games and desktop export. Browser export needs Node.js 22.7+. Browser previews also need Chrome or Chromium and Playwright. Custom Blood code needs a separate Blood 0.0.26 toolchain. See [platform requirements](tools/PACK.md).

## Coming from an earlier beta

Close Studio and back up your games folder. Run the install command from the website with ` --switch` added at the end. The earlier beta stays on your computer, and its own command with ` --switch` takes you back. Then run `~/.local/bin/parallax start` once for each agent you use, with the same games folder, so that it connects to the new version. Use a copy when trying an older version. An earlier beta may not understand a game saved in Beta 4.

## One paste

Run `./start --message` in the kit. Copy the single line it prints and paste it into your agent with your game idea. If you have already described the game, continue that conversation. For a particular library, pass `--folder DIR` when printing the message. In Studio, press **F2** then **C** to copy a request for the open library. For a saved game it includes the project key and, when available, the saved revision. Unsaved edits stay in Studio.

The agent should show you the games folder and ask what it may do. The default is `~/ParallaxGames`. Copying a message grants nothing.

- **Edit games** lets the agent create and save games anywhere in that folder.
- **Propose changes** lets it read, test and suggest changes to existing saved games. Choose or save a game first. Review proposals in Studio with **F4**.
- You can decline. Decide for yourself whether to trust a folder or server in your client. If you decline, setup should stop there.

## From a terminal

Run `./start` to choose a client or `./start codex` to open Codex after setup. Use arrows or a number and Enter to confirm. Escape goes back and Q cancels. Choose access explicitly the first time. Use `./start --plain` for numbered line prompts. Narrow terminals also use line prompts. There, type a number and Enter or Q and Enter to cancel.

Other launcher names are `claude`, `gemini`, `agy`, `opencode` and `cursor`. Use `./start studio` to open the editor separately. Pass the same `--folder DIR` to each command when using a custom library.

Setup prepares just the chosen client in the games folder. It checks the engine with a temporary game, keeps its settings in `.parallax/games.json` and updates its own sections of the local agent guides. Keep your notes outside those sections. Setup leaves personal client settings alone. It can ask before using a folder that already contains files.

## Check the connection

After setup, open the client in the games folder if necessary. Ask it to call `project_list` with `{"include_access":true}`. It should check the library ID, destination ID and permission against setup and confirm a persistent session. For an existing game, also compare the last saved revision with `project_inspect`. Repeat after restarting the client. If anything differs, stop and check the folder and access before editing.

An agent without the tools in its current chat can use the temporary command printed during setup if local commands are allowed. A one-shot read confirms only that command. Model generation needs a persistent session. [Setup commands and checks for agents](tools/MCP.md#connect-a-coding-agent)

## Repair

If setup reports a problem with a client file, review that file and the list of any changes before retrying. Keep the original and any `.before-parallax-*` backups. Other clients have their own settings. Check each one separately.

After moving the kit, run setup from its new location for each client with the same games folder. It retains that client's access. Switching from proposals to edits requires a separate confirmation. Moving or copying the games folder itself changes its destination ID. Reopen the original library to continue. Keep your games and the library marker together.

If an older kit stops recognising a folder after a restart, first check the drive, the path and a known game's last saved revision. An unchanged path can lead to a different drive. If you have verified the original folder and want to reconnect just one client, run the following from the kit. Substitute that client's name, access and full games path.

```sh
./start --agent --client codex --role worker --folder "/full/path/to/games" --relink-folder
```

This example grants proposal access. Reconnect each affected client separately and check both IDs again. If you cannot identify the original, keep the files intact and restore from a known backup.
