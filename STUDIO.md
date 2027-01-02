# Project Hub and Scene Workbench

## Inspect a browser game

Choose **Browser** in the lower tray of a saved grid or search **Browser inspector** with **Ctrl+K**. Select an object to see its role. Check any missing bindings, save, choose a preview renderer and press **Play in browser**. Use **Export player** to create a new file or web folder in the project's builds directory. The toolbar **Web** action uses the same session format. **F5** still plays the native scene. The [browser guide](BROWSER.md) includes three starter projects and the tools needed for export.

In a new Keeper or Vale project, select the fox. **Pose** cycles through Idle, Move, Dash, Hurt and Cheer. **Pause** freezes the current preview until resumed. All placements of that model share the preview. The animation clock leaves game time, placement, collision and undo history unchanged. Older projects with a static fox remain static. The browser shows the final character, including Star Keeper's embroidered scarf.

The **Built by ApexForge** footer opens [ApexForge](https://ame-apexforge.org/) in the system browser when you press and release the left mouse button over the link. Drag off or switch focus to cancel. Playing and launching a project work offline.

Start `./bin/parallax` in a release build. On the RTX laptop use `prime-run ./bin/parallax --hub --quality high --fps 60`. Choose **Enter Parallax** on Welcome to open the Project Hub. After the first visit, the Hub opens directly when the app can save preferences. **Welcome** in its top bar brings the start screen back. Press **N** or **O** on either screen to create or open a project. The Hub offers six finished games: **Beacon Valley** (a walk through a large land at sunset), **Fox Garden** (collect and escape), **Slime Yard** (an arena), **Sky Climb** (jumping), **Trail Run** (a runner) and **Wide Valley** (a road through a large world). One click makes a project from it and opens it. **Take the tour** beside them shows the way around. **Explore samples** in **Ctrl+K** reveals the live island preview. **Landscapes** in New project offers optional islands and their games. Harbor includes a lighthouse and a lookout. **Circuit** starts a playable five-gate flight. [Build and modify it in Blood](GAMEPLAY.md). **[Salvage](SALVAGE.md)** challenges you to bring suspended cargo home under control. [Tempest](TEMPEST.md) generates a village with a five-step repair mission. Its initial island is Rime unless you choose another.

## Appearance and onboarding

The Split Sun mark identifies Studio. Ink and Proof use the same dark header,
Signal red primary buttons and the original Blood art. Space Grotesk is used for
controls and text, Anton for large headings. Symbols and monospace text keep
the existing font. Studio falls back to the standard fonts if the optional
atlas is missing. Standalone games keep their own interface.

Press **F1** on Welcome or in the Hub for five stops around the project library. Press it again while editing for six different stops around the Workbench. The tour points to each live control and blocks background edits. Use arrows to move, number keys to jump, Home or End to skip, Enter or Space to advance and finish, and Esc to leave.

Use **Ctrl+K** to find an action by name. Welcome and the Hub also search the current library, including projects on other pages, up to the limit of 128. Type a few letters, choose a row with the mouse or arrow keys and press Enter. Ctrl+Backspace clears the query. Esc cancels. While editing, try `camera`, `site` or `guided tour`. Hover over any button for a short explanation and its key.

Press **?** for every shortcut on one page. Type part of an action or a key to find it. Click a line and press the new keys to change it. When the keys already belong to something else, the page names it and changes nothing until you press **Enter**. **Usual** brings one line back, **All usual keys** all of them. The keys are kept in `studio-keys.txt` in the writable `PARALLAX_HOME`, never in a project. A damaged file counts as no file. The keys in this guide are the usual ones.

Open **Settings** with the gear or **Ctrl+,**. Choose **Ink** (dark, default) or **Proof** (light) from **Theme**. **F12** switches instantly. Set **Show Welcome at startup**, adjust editor look sensitivity from 25% to 200%, invert vertical look or copy the project library path. The camera and palette settings leave play controls, scene files, lighting and undo history intact. **About** shows the running versions. **Updates** checks for a writable installation folder and trusted local key before enabling the signed file chooser. It makes no online checks.

To persist these settings in a Linux source build, run `mkdir -p .studio` in the SDK root and start with `PARALLAX_HOME="$PWD/.studio" ./bin/parallax --hub`. The installed launcher supplies its own home. Preferences are local to that installation. Without a writable home they last for the session. Set `PARALLAX_THEME=proof` or `PARALLAX_THEME=ink` to preview a theme temporarily. See [local releases](PORTABILITY.md) for updates.

### Connect an agent

Press **F2** on Welcome, in the Hub or while editing. You can also search for **Connect agents**. The panel shows the library. **L** copies its full path. With a project open, the panel checks its last saved revision. Only the first 16 characters appear on the card. **V** previews the full prompt. For longer messages use the wheel, **Page Up** and **Page Down**, or **Home** and **End**. **Esc** returns to the choices. If Studio is still checking a revision or saved access when you ask to copy, keep the panel in focus. Switching windows cancels a pending copy. Return and press **C** again. A cached project preview can be older than the save. Split Sun artwork is labeled separately.

1. Leave **My usual agent** selected or use the left and right arrows to name a client. **1** requests edits across the library. **2** requests proposals on saved games. A saved proposal-only setting keeps edits disabled here. You can also choose access later in chat.
2. Press **C** to copy the setup prompt. Paste it into your agent. Continue the conversation if you have already described the game. For a new idea, add it in the same paste. Copying grants no access. Escape closes the preview or panel.
3. Confirm the actual folder and access in your agent. Decide whether to trust the folder and server. Have the agent verify both IDs, the effective role and session, then inspect the saved revision. Recheck if another person has saved since you opened the panel. A draft remains local until you deliberately save.

**P** copies a separate manual proposal-only JSON entry for a compatible client. **F4** reviews proposals for a saved game. See [agent configuration and verification](tools/MCP.md#connect-from-the-editor).

## Arrange the Workbench

The name of the project opens a menu with save, reload and the review of agent edits. **Export** makes a desktop game or a web game. **View** has four camera angles, the construction grid and the wireframe. Arrow keys and **Enter** work in an open menu. The camera diagrams show typical angles. Choosing a preset marks it until the camera moves. Horizon uses a rising red arc on primary actions, a short red line on selected tools and recessed values in both Ink and Proof. The illustrations on Welcome are concept art. Open a project to see a live scene.

Text and buttons have the size that your display asks for. A larger window shows more of the scene, more objects and more shapes, and the panels keep the size you gave them. **Settings > Interface size** goes from 75% to 200%. **Ctrl+=** and **Ctrl+-** change it anywhere, also while a game plays, and **Ctrl+0** goes back to 100%. A window too small for all the panels makes everything a little smaller.

The Aperture layout floats the Outliner, Inspector and shelf over the scene. Click the chevron on each palette to fold or reopen it. Drag the divider beside the Outliner or Inspector, or above the shelf. A red guide previews the new edge. Release to resize, or press **Esc** to cancel. **F11** hides all three palettes while keeping the top bar and footer. Press F11 again to restore your layout. Folding and resizing keep the camera fixed. Folded states last for the session. **Ctrl+Shift+0** resets the three panel sizes. On Linux a writable `PARALLAX_HOME` keeps them in `studio-panels.txt`. A smaller window temporarily limits their size.

On Welcome or in the Hub, press **Tab** to highlight the primary action. While editing, **Ctrl+Tab** starts at Play. Use **Tab** and **Shift+Tab** to move between available controls, **Enter** or **Space** to activate and **Esc** to leave. The Inspector scrolls along, and **Home**, **End**, **Page Up** and **Page Down** jump on a long page. After typing a value or pressing a stepper the highlight stays, so **Enter** repeats and **Tab** goes on. **Ctrl+Tab** later returns to the control you used last. On a row of the Outliner, **Ctrl+Enter** adds the object to the selection. Outside this mode, plain Tab still cycles scene objects. Inside a menu, use the arrows and **Enter**. **Esc** returns to the keyboard control that opened it. An invalid position or object name stays open when you try to save or play. Correct it or press **Esc** to cancel the edit.

When Studio asks about unsaved edits, use **Tab**, **Shift+Tab** or the left and right arrows to move the highlight. **Enter** confirms the highlighted choice and **Esc** returns to editing. Leaving the editor starts on **Keep editing**. Reload starts on **Combine**. Switching windows resets the choice so an old highlight on **Discard** cannot clear the scene on return.

### Browse models without the mouse

**Ctrl+M** opens **Shapes** and highlights the selected object's model or the
first model. This also restores hidden panels. Change the shortcut under
**Panels → Browse models**. A previously saved binding takes precedence.

- Use **Left** and **Right** for adjacent cards, **Up** and **Down** for rows,
  **Page Up** and **Page Down** for pages, and **Home** and **End** for the
  first and last available cards. **Esc** leaves the shelf.
- Press **Enter** to add the highlighted model. At 128 placements only its menu
  remains available. The final **Add a model** card is available in a saved,
  current project with fewer than 24 model slots.
- Press **M** or **Shift+F10** on a model to open its menu. Use the arrows and
  **Enter** to choose. **Use it on** changes one unlocked selection. **Replace
  the file** changes the slot across all levels. The prompt shows the old
  model, incoming file and number of uses in the open level. Slot numbers
  start at zero and match MCP. **Enter** confirms and **Esc** cancels. Import writes immediately.
  Scene Undo covers placement and assignment. To recover an earlier model,
  choose its original file again or restore a project checkpoint.

Each import keeps the untouched original, its settings, its rights and what it
takes when it is unpacked in `<model>.glb.source.zip`. Put a text such as
`Oak-LICENSE.txt` beside `Oak.fbx`, and it is kept as the rights of that model.

If another writer saves, reload before importing. A failed replacement keeps
the old slot usable. After a successful import, a new MCP inspection returns
the changed model path. New GLB and glTF imports made over MCP retain the
source name on the shelf, with a short code when needed to tell files apart.

### Find and adjust an object

1. Press **Ctrl+F**. Type part of a model name, such as `wall`, or an exact object ID such as `#2`. Use the arrow keys and **Enter** to select and frame the result. The name of a group comes first in the list, and **Enter** selects everything in it. **Ctrl+Enter** adds an object to the selection instead of replacing it. **Ctrl+Backspace** clears the query. Search leaves the edit history intact. Shapes go by the name of their file without the code that keeps two files of one name apart: `mail-coach_3d5da302324feae1.glb` reads **Mail coach**. The end of the code follows only where two shapes share a name. The tooltip of a shape shows the whole file name, and search finds it too.
2. Click the number between the minus and plus buttons in the Inspector. **Ctrl+T** opens Position X directly. For other fields, try **Ctrl+K** and type `height`, `position Z` or `rotation`.
3. Type to replace the highlighted value. X and Z accept whole metres from −1850 to 1850. Height sets the object's size from 1 to 100 metres above the surface. Rotation accepts whole degrees from 0 to 359. **Enter** applies one edit, **Esc** cancels and **Ctrl+Z** undoes a change. Invalid values stay in the field for correction.

### Name and group a scene

Select a placement and click **Rename** or press **Shift+F2**. Names last through model changes. **Ctrl+F** searches the name, model, group and exact ID. The Outliner lists the level and says how many things the [large world](WORLD.md) adds around it. A search by model name finds those too, marked **LARGE WORLD**, and goes to the nearest one. Names may repeat. Use the ID for unambiguous agent references.

1. **Ctrl-click** in the Outliner or viewport to toggle another object. **Shift+drag** in the viewport selects everything in a box, and with **Ctrl** adds it. **Ctrl+A** selects the entire scene. The first selection is the pivot. The Inspector shows its ID.
2. **Ctrl+G** assigns the selection to a path such as `Town/Pier/Lamps`. Use one to three levels. Click a folder to select its descendants or its chevron to fold it. Grouping assigns each selected object the same path. **Ctrl+Shift+G** clears its path. The folders organize world-space placements and have no separate transform or persistent empty state.
3. Drag X or Z, use the arrow keys, or set the pivot's X or Z in the Inspector. **1** and **2** turn a multi-selection by −90° and +90° about the pivot. Every member moves in whole metres and follows the surface. Invalid terrain or bounds cancel the whole move. Undo and redo treat the operation as one edit.
4. **Esc** clears the extra selection. Select one object to change its height, rotation, name or model, duplicate it or delete it. The material controls always address the pivot's model slot.

Object names allow 24 ASCII characters. A group path allows 39 including separators. Start each segment or name with a letter or digit. Interior spaces, underscores and hyphens are allowed. Use exact case for group paths in [MCP queries](tools/MCP.md).

A group with more than eleven objects of its own starts closed. Click its arrow to open it. Point at a row for two marks at its end. The **eye** hides an object or a whole group while you work. The game always shows it. The **lock** keeps an object as it is: the mouse passes it in the viewport, and nothing moves, resizes, replaces or removes it. Both are in the right-click menu too, and **Show everything** is in Search (**Ctrl+K**). Studio remembers them until you open another level or project. They are not part of the scene, so agents are not held by a lock.

### Plants and things of a large world

Click a tree, a rock or anything else that stands in the squares of a [large world](WORLD.md). It moves, turns, grows, copies and goes like an object of the level, with the same handles, keys and Inspector, but in centimetres and tenths of a degree, and it stays on the land. **Above ground** lifts or sinks it. **Ctrl-click** and **Shift+drag** select up to 1,000 at once, and they turn around the first one. Things of the level and of the large world are selected apart. Names, groups and behavior stay with your agent.

**Game > Plants** has a brush. **Place** puts one plant where you click. **Paint** plants while you hold the mouse, and **Erase** takes away the chosen kinds, or every kind. Set the density, the brush, the size and how much sizes vary, and choose one or more kinds. **Plant more** beside a selected plant starts with its kind. One stroke is one undo step. **Esc** puts the brush down. A square of 128 m holds 512 things, and Studio says when one is full. Before you save, up to 4,000 changed things fit. Grass and flowers of a meadow grow by a rule and are not single things.

**Save** writes the level and the large world, with a snapshot in **Changes**. When an agent saves the same world while you work, both edits stay: if you moved a tree and the agent made it taller, it is moved and taller. Where both changed the same value, yours is saved. A tree that the agent removed stays removed. The recovery draft keeps unsaved plants too.

If an agent moved that tree to a square that is still loading, Studio keeps your edit in the draft and shows it when it finds the tree. Studio waits to confirm a removal until it has checked every square of the same world revision or you save. **Save** checks the affected IDs across the whole world.

## First project

1. Press **N**. The up and down arrows choose one of the finished games or the empty grid, which is where it starts. Enter a name such as `Blockout` and press **Enter**. The empty grid opens with **zero placements** and five shapes in the tray. Click **Cube** to place the first block at the origin or drag a shape onto the grid. Use **Esc** to cancel a drag. Positions snap to whole metres. Dropping outside the viewport cancels. Start the name with an ASCII letter. Use letters, digits, underscores or hyphens after that. Spaces become underscores. The field accepts up to 35 characters. **Ctrl+V** checks the entire paste. **Ctrl+Backspace** clears the field. If an existing folder name cannot fit, Rename asks for a new name. **Esc** keeps the original. Scaffolding and Build use Python 3.11+ (`PARALLAX_PYTHON` selects the executable).
2. Click an object or its row in the scene tree. The mouse takes what you see at that point: it goes through the holes of a fence or between leaves, and past the empty middle of a path. It takes the plants and things of a [large world](WORLD.md) too, see [Plants and things of a large world](#plants-and-things-of-a-large-world). A game opens with nothing selected and its whole level in view, and **Tab** picks the first object. **B** frames the selected object, or the whole level without one. **Right-click** opens a menu: its first line moves the selected object to that point, then come Paste here, Duplicate, Copy, Go to it, Rename, Group and Remove. Objects in the Outliner have the menu too. The selected object has handles: **X** and **Z** move it, the square **H** changes its size, and the knob on the ring turns it. The small arrow on the ring shows where it faces. Click a handle for one step or drag it to preview, then release to commit a single undo step. The new value stands beside the object. Moving and sizing go by 1 m, turning by 5°. Hold Shift for steps of 5 m and 45°. Several objects turn together around the pivot, by quarters. Copy, duplicate and remove work on several objects too, each as one undo step. Copies keep their behaviour, and a copied key opens the copied door. What you copied also goes into another level of the same project. Agents have the same through `project_patch`: `edit` sets `x`, `z`, `height` and `yaw`, and `transform` moves and turns several objects. **Esc** or losing focus cancels. A rejected move leaves the original placement intact. Check the final height in the inspector, which clamps it to 1–100 m. Use the inspector for both directions, rotation, sun, island clouds, brightness, roughness and metal. A change of the surface affects **every object with that model**. Go below zero to return to **As made**, the value in the model's file.
3. Try **Play**, **Pause**, resume and **Stop**. Use **Enter** to land and **J** to jump. Grid play is silent. Crates and weather are available on the islands. Play shares the immutable terrain and uses a snapshot of mutable state. Stop restores the previous camera, scene, selection, clock and edit history including unsaved work. In a starter game, **Esc** pauses. Use **Shift+F5** to stop. After your first playtest the guide moves on to selecting an object or editing its behavior. Paused play disables editing. Use **F3** for CPU and delayed GPU timing. The whole frame includes waiting for the display.
4. Choose **Save** and return to the Hub. Reopen the project from the library. **Export > Desktop game** writes the saved scene to a fresh `builds/<name>-<timestamp>/` inside the project. The status line reports the new folder relative to the project. If the destination is blocked, check the message in the Console, resolve the obstruction and try Export again. Launch `bin/<name>` there. Keep the whole export together when moving it. The native scene player needs the build platform, SDL3 and OpenGL 4.1 or later. It has its own project data, GLBs, shaders, atlas and notices.
5. The **Shapes** tray holds a picture of every model of the project. Click one to add it, or drag it to its place on a grid. Drag the edge above the tray up for more rows. The wheel and the arrows show the rest. A right-click on a picture, or its three dots, opens a menu: **Add to the scene**, **Use it on** the selected object, and **Replace the file**, which changes the model everywhere it is used, with a [file of another program](#models-from-other-programs). **Add a model** at the end of the tray takes a file as a new model.

   You can also drop files on the window, up to 24 at once. A model stands where you drop it. When it lands on an object, or something is selected, Studio asks: **Add** (Enter) keeps what is there, **Replace** gives every object with that model the new file. For a picture the question is **Use as texture**. Several models at once are always added. An OBJ, glTF or FBX file takes the pictures beside it along, so drop them together or only the model. **Ctrl+Z** brings a replaced model back, with its old file and the old lines in `parallax.json`. The tray holds 24 models. When it is full, a drop can only replace. Search (**Ctrl+K**) also has **Add a Forge station**, a two-bay station made in Blood.

The grid uses X and Z from −1850 to 1850 m, with the construction plane at Y = 1 m. New grid projects have a 1 m cube, 4 × 2 × 0.25 m wall, 3 m pillar, 2 × 1 × 3 m ramp and 4 × 1 × 4 m slab. Heights scale the whole model. Placement is floor-based. The ramp uses the same oriented box collider as other static props, so its slope is visual. Use **I** to check a footprint. The editor supports 128 placements and 24 models on a grid.

For terrain, click **Landscapes** in New project. **Tab** opens the chooser and cycles templates. Arrows choose Cape Aster, Rime Sound or Ember Cay. **F2** switches looks inside this chooser. **Shift+Tab** returns to the games and grid chooser with your typed name intact.

**Replacing a slot saves the new reference immediately.** All instances using that slot change together, including those in undo history. Undo and Discard operate on scene edits only. The source model is preserved, and importing a duplicate name creates a new file. Unsupported geometry or an invalid embedded texture leaves the active model in place. Save before switching projects. [MCP clients](tools/MCP.md) can author the same saved project using revision checks. Between edits, the workbench checks the scene and manifest every 750 ms. **Ctrl+O** reloads changes, asking before discarding unsaved edits. Reopen from the Hub if the game type, terrain or look changes.

## Make a game

A saved grid project becomes a game when you choose **Make it a game** at the bottom of the Inspector or in **Ctrl+K**. This adds `"play": "game"` to the manifest and leaves the scene alone. The Inspector then has three tabs.

- **Object** (**Ctrl+1**) holds the name, position, height and rotation, as before.
- **Behavior** (**Ctrl+2**) says what the selected object does. With several objects selected, a role or a number goes to all of them in one undo step. Pick a role such as Player, Pickup, Enemy, Door or Goal, then a motion. Only the numbers that matter for that choice are shown. **Show more** lists the rest. To link a key to a door, open **Opens** and choose the door from the list or click it in the scene.
- **Game** (**Ctrl+3**) holds the goal, player, attack, camera, world, music, rules and words on screen. The number beside the tab counts what still stops the game from working. **Check** lists each problem in words. Click one to go to the object or rule it is about. When a level cannot be won, Check follows the rules back to the first one that is broken, such as a price of 5 where only 3 coins exist. Other rules that can never happen are listed under **Worth a look**. A game with its own code gets neither, because code can do what no rule does.

In **Behavior** and **Game**, a click selects a field's contents. Click again to place the caret. **Home** and **End** reveal either end of long lines. Use **Shift** with the arrows or Home and End to select, **Ctrl+Left/Right** to move by word, and **Ctrl+A/C/X/V** to select all, copy, cut or paste. Press **Enter** to apply one edit or **Esc** to cancel. Scene text accepts printable ASCII through `}`. A tilde is reserved for spaces in saved scenes.

**Game → Rules → + Add a rule** opens **Choose an action**. Cancel or press Esc to leave the project unchanged. Selecting an action creates one rule. Change **When** to set its trigger. Say needs a free message. Studio preserves text after you remove or change a rule. At the message limit, clear an unused entry in **Words**.

**Particle burst** puts a decorative effect at the player or at a named placement on the triggering tick. Pick Sparks, Dust or Water splash and a size. Removing the placement leaves its missing ID visible until you choose another target or undo the deletion. [Limits and timing](PLAY.md#particle-burst).

Click a value to type it. **Enter** or **Tab** keeps it, **Esc** leaves it as it was. Every change is one step for **Ctrl+Z** and **Ctrl+Y**, is part of the recovery draft and is saved with **Ctrl+S**. The button of the window asks before it drops unsaved edits. When another program ends Studio (logout, `kill`), it writes the draft and leaves at once, and the next start offers it.

**F5** plays a copy in the viewport. While playing or pausing a component game, the scene fills the area between the Studio header and status bar. The palettes move out of the way of the game's HUD. **Stop** brings the edited scene back with its history and layout. Move with **WASD** or the arrows, or a gamepad. **Space** jumps, **Shift** dashes, **E** uses the attack, **R** starts over, **M** mutes and **Esc** pauses. A game only shows the keys it uses.

### Several levels

**Linked groups** in **Game > Levels** lists reusable objects, their sources and copy counts. On Linux, save a source edit and choose **Update** beside its name. Check which copies will keep local edits before applying. For these changes **Restore previous list** also restores the linked scenes. See [Reuse a door, a light and a rule](PREFABS.md) for creation through the author tool, nesting and recovery.

A saved game can have up to 12 levels. Winning one starts the next, with the health, lives and score of the player. Click the name above the Outliner to see the levels, open another one or add the first.

- **Add a level** offers a copy, a blank level or a player draft. A blank level keeps your player, a goal and what they stand on. A player draft gives you the player and their equipment. Both keep the look, camera and moves. Copy to keep rules and dialogue. When a link would lose its target, Studio asks before clearing it in the new level. Each new level gets its own file in `levels/`. Use **Check** to see what you still need to add, such as a way to lose.
- **Game > Levels** lists all of them. Click one to rename it, open it, move it earlier or later, copy it or take it out. These steps are written to `parallax.json` at once. Taking a level out asks first and leaves its files in the project folder. Save large-world edits before making a copy. Studio checks and copies the saved world, including its ground image, into a folder of its own.
- **Restore previous list** in **Game > Levels** on Linux reviews the latest list change, including one made by an agent. Cancel leaves everything alone. Restore changes names, order and membership only. The latest scenes, sounds and other settings stay in place. This works after reopening Studio. Restore again to reverse it. If the open level would leave the list, save or undo its unsaved edits first. A changed list or missing recovery record needs review.
- Opening another level with unsaved edits asks whether to save them, drop them or stay. Undo, Save and the recovery draft always belong to the open level.
- **F5** plays the open level as it is on screen, with unsaved edits, and then the levels after it as they were saved. **Ctrl+F5** plays from the first level. If another level cannot start yet, **F5** plays the open one alone and says why.
- **Check** looks at every level and at their order. A click on a problem opens its level at the right place.

**Sun and sky...** in the Inspector opens **Game > World** at **Light**. **Sun turned by**, **Sun height**, **Warmth**, **Exposure**, **Haze strength**, **Sunbeams**, **Bloom** and **Saturation** change this level, and the view shows each step at once. Every change is one step for Undo. **Reset light** goes back to the usual light. Agents write the same values with `{"op":"atmosphere"}`.

Basins, streams and their beds stand in the view the way the level starts, and follow every edit.

**Game > Systems > Add ground** puts a picture of yours on the grass, the woods, the paths or steep land. It starts with the newest model of the project, so bring the picture in first. **Slot** picks another one, and **Size** is the width of one picture in cm. See `ground` in [SYSTEMS.md](SYSTEMS.md).

**Game > Sound** holds the sound files of the game. **+ Effect**, **+ Voice** and **+ Music** open a file dialog for WAV, MP3 or OGG (MP3 and OGG need `ffmpeg`). Click a sound to rename it, set its volume, give it another file or take it out. A sound that a rule, a level or an event still uses stays, and Studio says where. **When something happens** replaces the built-in sound of an event. A piece of music becomes the music of the level in **Sound file** above. Rules choose sounds by name too. The list is written at once and has no undo; the files stay in `sounds/`.

An agent may add, rename or move levels or sounds in `parallax.json`, or change a level that is not open, while you work. Studio takes the new list and keeps your edits. Other changes to the manifest or to the open level ask for a reload.

The exported player opens on a title screen. It saves at checkpoints and when you leave, and offers **Continue** next time. A damaged save is ignored and never overwrites the game. [PLAY.md](PLAY.md) lists every role, setting, rule and file format.

## Review a moment from an agent

For a blocked door, the agent can share the exact collision tick. Studio replays the saved controls, checks the contact and link counts, highlights the door and shows the first missing key or switch. Stop review before editing the level. Replaying does not alter your selection or save a change.

On a saved, single-level grid game with data-only rules, enable **Follow** from the project menu or start Studio with `--project projects/garden --follow`. An agent can work with Studio closed and leave a recording with [project_show](tools/MCP.md). Only the latest offered moment is stored. Look for the small dot at **Agent review** beside Changes, or **Review** at narrow widths. Nothing opens or moves the editor camera until you choose **Show moment**.

The view opens paused, read-only and silent. Read the source and health delta on damage, or look for the goal status and count on a verified goal contact. Use **Before**, **After** and Enter to inspect nearby ticks. Stop or press Esc to return to your previous selection and view. A newer invitation waits until you stop. **Play clip** or **Space** plays the surrounding 0.75 seconds on each side at half speed, stopping at the recording boundaries. Press Space to pause and resume. The Inspector stays on the target while the tray shows the current tick. **Show moment**, **Show hit** or Enter returns to the target. Before and After always refer to the target. Clips are silent. **Dismiss** persists through restart. The saved inputs in `.parallax-review.json` and dismissal receipt in `.parallax-dismissed` are local to this project and stay out of exported games.

Follow protects edits, drafts and undo history. Finish the edits and explicitly reload when ready. A recording from an older file generation is unavailable even after restoring identical bytes. Ask the agent to replay the current revision. An invited hit beyond the first 63 keeps its own place in the 64-entry list.

## Inspect a replay

Open a saved, single-level grid game, save any edits, then click the project name in the top bar and choose **Inspect replay...**. Choose a UTF-8 JSON file up to 8 MiB. This inspector supports data-only games. For a streamed world, several levels or custom Blood code, use [project_replay](tools/MCP.md) with moments.

* **From an agent**, run `project_replay` with `include_plan: true` and `include_image: false`. Save its `structuredContent` object as JSON. Studio replays the recorded inputs and seed against the open game. It checks the final simulation `digest`. A mismatch disables jumps and asks for a new recording. This checks gameplay, so a cosmetic edit or a renamed object can still match. The Outliner and Inspector use names and IDs from the open game.
* **From a plan**, save the same `steps` object as for [bin/play](PLAY.md), for example `{"seed":1,"steps":[{"ticks":150,"x":44,"z":-90}]}`. A plain plan without a digest tries the inputs on the current game. It can contain up to 20,000 steps and 72,000 ticks. The default seed is 1.

Studio pauses on the first damaging hit. **Previous hit** and **Next hit** (Up and Down) move between hits. **Before** and **After** (Left and Right) show the adjacent ticks at 120 Hz. **Show hit** (Enter) returns to the impact. The displayed tick changes while the Inspector keeps the source, player position and health at impact. Two hits on one tick can have different health changes and share the same frame. A clean run opens at its last tick. If more than 64 hits are available, Studio keeps the first 63 and the last and shows the omitted count.

Sound stays off during review. **Stop review** or **Esc** returns to the original editor selection and camera. Review leaves the scene and game saves alone.

```sh
./bin/parallax --project projects/garden --plan run.json
./bin/parallax --project projects/garden --plan run.json --review-hit 2 --capture second.png --size 1280x760
```

`--review-hit` selects a listed hit starting at 1. `--seed` overrides the recorded seed. A capture reports the displayed tick and digest on stderr. If the result changed or the requested hit is unavailable, the capture shows the reason and the command exits with code 2.

## Review agent proposals

From Edit mode in a saved project open **Agents** or **F4**. The editor reads a local proposal queue via the trusted SDK and renders two offscreen views. Use **1**, **2** and **3** for Saved, Proposed and Difference. A game is shown in its own light and on its own ground. The heat map highlights pixels whose largest RGB channel change exceeds 8. A camera can miss an edit, so read all operations. **Page Up** and **Page Down** page through the list. Left and right switch proposals. **R** refreshes. **Esc** closes the panel.

**Approve** writes a recovery snapshot and reloads the saved scene. Save or undo your own changes first. A stale revision requires a fresh review. A proposal marked **rebased** was rendered on top of compatible changes to the saved project. Conflicting proposals can only be rejected. **Reject** removes a pending proposal, leaving scene bytes alone. Click a decision button or use **Tab** and **Shift+Tab** to focus it, then **Enter** or **Space**. Opening F4, refreshing, switching proposals or leaving the window clears the decision focus. **Esc** defers a decision and keeps the proposal pending.

Before approval, Studio checks the token, revision and any local drafts for the open and proposed levels under the project lock. Close review and use **Recover draft** or **Combine draft** in the project menu on the indicated level. Inspect the result. Save it, or use Undo if you choose to discard the recovered changes. Review again against the latest save. If a stale or damaged draft cannot be used, close all editors and make a backup before moving the affected `.parallax-draft` file out of the project. Games with levels have a numbered suffix for each scene. Preserve any other level’s draft. Reopen Studio and check the saved scene before returning to F4. A draft does not block Reject. After a refused approval, **R** refreshes the proposal.

Approval records and unsaved local edits have different recovery paths. For an approved change use MCP history and revert. For unsaved edits use editor Undo or a compatible F10 draft.

This panel requires Python 3, a local SDK with the host in `bin/` and POSIX directory locks. The saved preview renders independently of the viewport and editor camera. Review does not start a game from an untrusted project script. See [MCP](tools/MCP.md) for client permissions and the local demo.

## Rain

Open **Game → World**. **Rain** sits beside Haze. Type a whole percentage from 0 to 100 or use the step controls to move by tens. **Reset rain to Off** restores dry weather. The browser honours reduced motion at launch. On desktop start with `PARALLAX_REDUCED_MOTION=1` for wet surfaces without the moving rain. Rain has no effect on traction, visibility tests or damage.

## Water feedback

In a game, open **Game** with **Ctrl+3** and choose **World**. On a flat grid, choose **Water** for the ground and turn off **Touching it hurts**. **Wake strength** changes the foam behind the player. **Impact spray** changes the droplets and arc that mark damage from another object. Play to see both.

**Natural** adapts to player size. Type a percentage from 1 to 200 for a fixed strength, or 0 for **Off**. Step from Natural to adjust from the current player's strength. The reset under each override restores Natural. Edits participate in normal Undo, Redo and Save. Switching to a dry surface hides the controls and retains the overrides.

## Controls

| Task | Input |
| --- | --- |
| Open existing project | **O** or Open in Hub, then select `parallax.json`. Dropping the manifest also works. |
| Check a site | **I** toggles the [footprint and entrance report](SITE.md). Move, rotate or resize the selection to update it. **F8** gives a plan view. |
| Preview without saving | **Enter** in Hub or `--editor` opens the Harbor sandbox. |
| Fly and look | Hold **WASD**, climb or descend with **E/C**, drag the left mouse button. |
| Select and reframe | Click, **Tab** cycles, **B** focuses, **V** toggles wireframe. |
| Construction grid | **G**, or **View > Construction grid**. A game is edited in its own light, on its own ground and below its own sky. The grid replaces them with plain metres. Studio remembers the choice. |
| Camera presets | The **View** menu, or **F6** main, **F7** wide, **F8** from above and **F9** low. The main view of a long level begins at the player. |
| Place and adjust | **Insert** adds A, **Shift+Insert** adds B, **N** duplicates, **T** switches slots, **Delete** removes. |
| Copy | **Ctrl+C** copies the selection, **Ctrl+V** puts it below the mouse, or beside the original when the mouse is outside the view. **Ctrl+D** or **N** duplicates in one step. |
| Transform | Arrows move 1 m, **1/2** turn 15°, **3/4** scale height. Shift increases move and turn steps to 5 m and 45°. |
| Game tabs | **Ctrl+1** Object, **Ctrl+2** Behavior, **Ctrl+3** Game, in a project that is a game. |
| Edit history | **Ctrl+Z** undoes, **Ctrl+Y** redoes. Save with **Ctrl+S** and reload with **Ctrl+O**. |
| Play and inspect | **F5** plays, pauses or resumes. **Ctrl+F5** plays a game from its first level. In a game **Esc** pauses. In a scene preview **Esc** stops. **Shift+F5** stops either one. **Enter** lands or takes off, **J** jumps, **M** toggles sound on islands. |
| Exit | **Esc** returns from editing to Hub, then closes the Hub. Confirm before discarding a modified scene. |

## Storage and compatibility

The Hub shows your own games with a picture, the date of the last change and one name, which is the name of the folder (`Night_Mail` reads "Night Mail", and so does the top bar). The newest is first. The dots on a picture, or a right click, open a menu: open, rename, make a copy, move to the trash (Linux only, through `gio`, after a question). Rename changes the folder, so agents use the new name from then on; the title inside the game stays. A copy leaves out exports and the undo history of agents; the same from a terminal is `python3 tools/px.py copy-project PROJECT NEW_FOLDER`. The picture is taken when you open or save a game. For a game that only agents have changed since, the Hub draws one in the background, one game at a time (Linux). It is `.parallax-picture.png` in the project.

The library scans up to 128 child projects in `projects/` beside the engine's `bin/`. Set `PARALLAX_PROJECTS` to an absolute writable directory to share projects between installed versions. **Open** also works for projects elsewhere. The release kit leaves projects, saves, imports and generated builds out. Back them up separately.

`parallax.json` schema 1 requires a project name, matching engine and Blood pins, and relative `scene`, `model` and `second` paths. New projects also record `world`, `look` and optionally `play`. Missing fields default to Aster, Classic and free exploration. Additional model references use consecutive keys `asset2` through `asset23`. Model slots, transforms and material values use zero-based indices.

- The manifest is limited to 64 KiB, scenes to 64 KiB and each GLB to 128 MiB. Embedded PNG/JPEG textures have a limit of 8192 pixels per axis and 16,777,216 pixels per image. The set of RGBA8 material textures has a 768 MiB budget including mip levels. During reload the old set stays resident until the new one is ready. Mesh buffers, framebuffers, decode memory and driver overhead are separate.
- A project holds up to 128 placements of up to 24 models. Free exploration allows zero placements. Circuit requires two or more. Salvage references one depot and 1–8 pods by stable ID. Tempest binds five distinct IDs to the keeper, two supplies, workbench and beacon. Keep those placements when editing. Height is measured from terrain in metres.
- **Back up projects before migration.** The editor reads v1–v6. It saves `PARALLAX 4` for plain scenes, `PARALLAX 5` if any object has a name or group, and `PARALLAX 6` if the scene holds gameplay or more than eight models. [PLAY.md](PLAY.md) describes v6. Line two stores exposure, sun, cloud, the next positive entity ID and eight roughness/metallic pairs. Values are tenths from 0 to 10, or -1 to inherit a GLB value. Each following row stores X, Z, height, yaw, slot and a unique stable ID. IDs survive reordering and undo. V5 appends object and group tokens to each row. A dash means empty and a tilde represents a space. Older hosts cannot open v5. Clear all names and groups and save to return to v4. The sample inspector's island saves and mission checkpoints stay separate.
- The editor rejects symlinked project file references and parent traversal. Save checks the loaded manifest and scene bytes before atomic replacement. POSIX directory locks coordinate Studio, player builds and MCP. The editor expects model files to stay immutable. Use the import controls to replace a reference. Independent filesystem writers and platforms without these locks need single-writer discipline. Build checks source generation and contents again after the smoke render.

## Watch an agent from Studio

Keep the agent's MCP connection running in its harness. Open the same project
in Studio and choose **Project → Follow saved edits** or search for **Follow**
with **Ctrl+K**. To opt in at launch, run
`./bin/parallax --project /path/to/library/garden --follow`. Use the same menu
item to stop. A new session starts with following off unless requested.

On the grid, you can set the opening camera before an agent has placed a
single object. Try `bin/parallax --project YOUR_GAME --follow --frame-area 0,0,26,14,4`.
The five whole numbers are the centre X and Z (−1000 to 1000), then width,
depth and height above the grid (1 to 500), all in metres. Studio fits that
box at an elevated angle. You can then freely move the camera. Use the same
area with `--capture` instead of `--follow` for matched stills. Omit
`--shot`, `--focus-id` and replay options when using an area.

Studio checks the open scene about every 750 ms while editing. A saved move,
add, removal or compatible change of model reference appears in the viewport.
Fast saves can appear together. The view stays in place. Selection, visibility
and locks follow stable IDs in current scenes. A dry run or a private proposal
doesn't appear. Use **F4** to review proposals. Watching never approves one.

Play, gestures, dialogs and text entry defer updates. Local changes, drafts and
undo or redo history pause them. Use Combine below for compatible edits.
Once you've saved and can give up local undo history, **Ctrl+O** reloads the
disk scene. Check the footer. Resolve a recovery draft before resuming.
Studio keeps the last usable scene on a failed read. Save a corrected revision
or toggle Follow off and on after fixing a missing model. Reopen the project
from the Hub for a new environment, an incompatible level change or edits
to the contents of an existing model file at the same path. Following
doesn't rebuild code or stream a remote desktop.

### Lighting one object

Select a visible, unlocked object and choose **Behavior → Add light** or **Edit
light**. You can add a light to plain scenery. Try a cool blue such as
`#49BBFF`, 6 m reach and 100% strength. Ctrl+Z undoes the change, Ctrl+Y
reapplies it and Ctrl+S saves. **Remove light** keeps its object in place.

Reach runs from 0.1 to 50 m, strength from 0 to 1000% and flicker from Off to
100%. Cone 0 shines in all directions. A cone of 1–170° reveals tilt (−90°
to 90°, positive down) and turn (0–359°). Returning to all directions keeps
these angles. X and Z offsets (±1000%) and height (0–1000%) are relative to
the object's height, in local space. Up to 16 lights shine in a given frame.
An agent can use `project_patch` with `{"op":"lamp","id":2,"colour":"#49BBFF"}`
on an existing object. The agent's reach is in tenths of a metre.

### Inspect a saved change

With Follow on, open **Changes** beside Browser. **Frame** selects and shows
that object's current position by stable ID. Until you request it, your camera
stays in place. Use **Older** and **Newer** to page through the latest 36
entries. Switching levels or closing the project clears the list.

Save numbers count batches Studio saw while following. A single large batch
shows the first 35 changes and an overflow message. Positions use X/Z in
metres. Models use zero-based slots. A removal has no Frame button. Rules,
lighting and text changes can be summaries. Legacy scenes without stable IDs
get a scene summary. This local list doesn't record author identity, unsaved
activity or every intermediate file write. For durable recovery use project
snapshots. Studio never adds another writer's changes to your local undo stack.

## Review work done while Studio was closed

Open the saved project and choose **Changes → History**. This works with Follow off.
For example, after a headless build of Night Freight, find `#66` with **Ctrl+F**,
open History and choose **Selected only**. The light on Summit Depot was added
in the last stage. **Earlier** and **Later** move between snapshots. **Prev rows**
and **Next rows** move through one comparison. **Frame** is the only history
action that moves your camera. **Back to live** or **Esc** leaves History.

History compares saved edits from Studio and MCP with the current files on disk.
When Studio replaces a saved scene it records the previous scene. Manifest
edits such as replacing a model record the previous project settings.
The first save of a brand new scene has no earlier version to keep.
The numbers describe positions in the available list, oldest first. The list
can change. The filter follows one placement by ID, even across a rename. It
keeps the last ID when selection is empty or multiple. **Show all** includes
removed objects. A removed object cannot be framed. If your own draft is open,
the rows still describe the saved scene. Frame uses the object's current
position in your viewport.

In **Game → Rules**, each card shows a scene-local ID such as **R2**.
**Earlier** and **Later** change execution order while the ID stays with
the rule. In **Changes → History**, a line like **Rule R2   Show #2** with
**Collected #4 to #12** means a different pickup now shows object #2.
Selecting the old pickup, new pickup or affected object includes that
line in **Selected only**. **Frame** prefers the current action target.
Index changes use zero-based positions, and a health threshold fires at
or below the displayed number. Reordering or deleting rules can extend
the [scene format](PLAY.md#6-scene-format-v6). Keep a backup for older kits.

On a new save choose **Refresh** to keep the original snapshot and compare it
against the new saved scene. If Follow is off or paused, first resolve any
local edits and reload the scene. If the snapshot itself disappeared, leave
History and open it again to choose another. Browsing never restores a file.

To try an earlier scene, save or undo outstanding edits first. Choose **Show all**,
review the entire comparison, then **Use as draft**. Studio loads the earlier
layout, settings and rules in one undoable edit. Try **Ctrl+Z** and **Ctrl+Y**.
Only **Save** replaces this level on disk. If another writer saves first,
resolve the conflict before saving. The draft keeps newly allocated IDs reserved.

This action needs compatible model slots and stable IDs. It is unavailable for
levels with streamed squares, partial comparisons or manifest entries. Use
**project_revert** with the reviewed snapshot and current revision to restore a
world as a unit or an earlier binding. A worker can inspect the comparison.
An authorised writer must apply the change.

For a saved single-level data-only grid, have an agent share a recording of that revision with **project_show**. Choose the earlier scene and press **Compare play**. The engine plays both scenes with the same seed, controls and current collision models. Comparison runs in small batches. Look for the first changed rule firing and the first [tracked outcome](tools/MCP.md) at the top. **No firing** on one side means that action was absent. If the recording or scene changes, refresh before retrying. Neither run changes a save.

To change the goal when a player has enough items, open **Game → Words** and try `[A>=2?Head home|Find two jars]` for the goal. With two or more items in A, the player sees “Head home”. Spend one of two and the direction changes back. This also works for a rule's message. Keep both choices in the same text field.

To open a shop, give a zone to a thing beside the stall. In **Game → Rules**, add what the player gets, then set **When** to **Buy with A**, or to **Buy once with A** for something sold once. Write the name, a colon and what it does, such as `Potion: heals one heart`. Set the **Price** and choose the **Shop zone**. More rules with the same zone join the same screen. **The bag** instead of a zone makes an offer that opens anywhere with B. **Choose** costs nothing. Name both screens in **Words → Inventory**. Press Play, walk to the zone and press E.

To let players switch languages, open **Game → Words → Edit translation**. Give each language a name and translate a title or goal. A player can switch on the title screen before moving, on pause, and in a choice list. Leave a line blank to use the original wording. These are two sets of authored words per level, currently limited to printable ASCII. To translate buttons such as Resume, and the captions for sounds, choose **Edit the menu words** under **Menus** in the same tab. A blank word stays English. The words of the first level are used in every level.

For a streamed level, choose **Game → Rules → Add a rule → Remove scenery**.
Choose the square and the placement. Use a time or gameplay condition, then
Play to check the result. Your original square stays intact. If a colleague
moves the target, **Game → Check** points to the rule. Reopen **Scenery** to
confirm the current target before saving a recovered draft.

Streamed games can compare an earlier scene on the same world index.
Keep the matching `.pxs.world` receipt beside the scene snapshot. For a
campaign, share a recording from level one and select the changed level in
History. Both runs use today's other levels. Each carries its own progress
across the cards. **Cancel comparison** stops verification or playback and
returns to the previous rows. Studio verifies the square files in batches before playing.
Different worlds and older scenes without receipts still support structural
review. Use Compare play for streamed recordings. Follow's tick viewer
supports ordinary single-level grids.

With multiple levels, open the level you want to review. History follows its marked snapshots through changes in level order and name. MCP can also compare an unmarked legacy snapshot when you know which level it belongs to.

This preview reads shared scene snapshots of projects with stable
IDs on Linux. For a **Recorded squares** entry, compare the scene and the
squares touched by that edit with their current saved versions. A move between
squares can appear as a removal and an addition with the same ID. **Frame** is unavailable for square rows.
After editing squares, use **Compare play** with a shared recording. For a campaign,
start the recording at level one and open History on the edited level. Keep the new `.pxw.world` receipt beside its snapshot.
Both versions must have a world and the current index must still match
the edit. Reverting the whole edit uses `project_revert`. The scene-only
draft action stays disabled. Older square rows remain readable. The reader checks the
current index and up to 32 recorded squares per snapshot (4 MiB maximum).
Refresh after another writer saves. A manifest comparison reports changes
to bindings. Keep the old files and the corresponding model receipts with
the project. A snapshot cannot recover deleted source assets or custom code.
See [project_history](tools/MCP.md) to request the comparison from a harness.

## Keep your edits when another editor saves

If you moved a gem while an agent renamed it, **Ctrl+S** refuses to overwrite the agent's scene. Leave Studio open. Press **Ctrl+O** and choose **Combine** (**Enter**). The gem now has the new name at your position. Review it before saving. **Ctrl+Z** returns to the agent's scene and **Ctrl+Y** reapplies your edits. Combining starts a fresh history with your remaining changes in one step. If the saved scene already contains all your changes, Studio marks it clean.

After **Combine**, your level edits and unsaved changes in the [large world](#plants-and-things-of-a-large-world) share one draft and Undo step. The **1 MiB** draft limit includes the header, saved and edited scenes, and changes in the large world. If the combined draft is too large, keep Studio open. Undo only edits you can repeat by hand. Use **Reload** and choose **Combine** if you still have unsaved edits. If Undo left the level clean, Reload opens the saved version directly. A successful Combine clears Redo. Reapply the edits you set aside.

**Esc** cancels the question. **Discard mine** gives up your changes and reloads. A failed Combine leaves your edits, history, draft and the other editor's file alone. Read the reason in the status bar or log. For two moves of the same gem, undo your move to accept the saved one and retry Combine with any remaining edits. If undo leaves the scene clean, use **Ctrl+O** to reload.

[Combine](scene_merge.blood) works on the open scene or level with the same project settings and models (scene v4–v6). Another editor can add, remove or reorder other objects while you edit. Studio keeps the saved order and follows your selection by stable ID. Undo local additions, removals or row changes before combining. If the agent removed an object you edited, restore it on disk or undo that object's edits. Studio rejects additions that use a retired ID and gameplay references that would lose or change their target.

For **Combine** and **Ctrl+F10**, X and Z form one position because the draft stores the whole destination. In **Agents**, an explicit X-only edit can retain a peer's new Z. Inspect the proposed destination before approval. Height, rotation, model assignment, name and group are independent. Lighting and each model's material values can combine too. You can change an existing light's colour while an agent edits its reach, even on the same object. Competing colours, editing a deleted light or adding two different lights to the same object require a decision. Gameplay rules, text, settings and components still need to come from one side or match exactly.

## Recover after an interruption

Interactive project edits maintain a local `.parallax-draft` beside the manifest. In a game with levels each level has its own, with a number after the name, and Studio offers it when that level is open. Leave the file in place when reopening after a crash. The Workbench shows the saved scene first. On a clean scene the footer keeps **Local draft** visible. Click the project name or use **Ctrl+K** and choose **Recover draft** (**F10**). If the saved file changed, try **Combine draft** (**Ctrl+F10**). Studio checks the files when you ask. The indicator alone does not establish that the draft can be used. Inspect the result. Press **Ctrl+S** to save or **Ctrl+Z** to return to the saved scene. Invalid game bindings can be repaired in the editor before Play or Save.

After **F10** or **Ctrl+F10**, the Inspector selects a single added or changed placement in the open level by object ID. Studio compares the recovered level with the saved one, so row order and another writer's edits do not affect that choice. If a placement was deleted, several changed, the target is hidden or locked, or no placement changed, Studio clears the level selection. Use **Ctrl+F** to choose an object.

Press **Ctrl+Z** immediately after recovery to restore the earlier scene and level selection. **Ctrl+Y** brings back the recovered edit and its selection. Objects in the large world have a separate selection that Undo does not restore. If you added an object or rule and undid that edit before recovery, its ID stays reserved for this level. That reservation alone does not count as an unsaved edit.

The [draft](recovery.blood) holds the exact saved manifest and scene followed by a complete edited scene. With levels it leaves the list out, so that a new name or order does not spoil it. A project directory lock coordinates local writers. A stale, symlinked, oversized or incomplete draft fails closed. A new session leaves a prior draft untouched until explicit recovery. Save, undo to a clean state and confirmed discard retire the session's own matching draft. A busy project can delay the update.

If Studio has to close while another writer holds the lock for about a second, it leaves the regular draft untouched. For edits missing from that draft, Studio tries to save a separate `.parallax-emergency-<digest>` beside the manifest. The terminal message names both files. Identical edits can reuse the same emergency copy.

To recover, close all editors and make a separate copy of the project, including hidden files. Work only in that copy. Move any existing regular draft for the affected level to a safe place. Copy the emergency file to the regular draft name printed by Studio, including the numeric suffix for a game with levels. Open the copied project and the affected level. Use **F10**, or **Ctrl+F10** if the saved scene has changed. Inspect the result before saving. Keep the original project and both drafts until you have verified the recovered edits.

When the saved scene changes outside Studio, draft updates pause. A successful Combine writes a fresh draft against the new saved scene before showing unsaved edits. **F10** can restore this draft after a crash. A crash *before* combining can leave a stale draft that **F10** refuses. On the clean reopened level, use **Ctrl+F10** to check whether the unsaved edits can be combined with the current scene. Studio matches object IDs and checks each field against the scene inside the draft. The project settings and model bindings must still match. On success Studio saves the original draft in a private `.parallax-prior-…` file, updates the working draft and presents the combined edits for review. **Ctrl+Z** returns to the current saved scene. **Ctrl+S** commits the changes. Conflicting moves or revisions leave the original draft in place. Preserve a copy of the project and draft for manual resolution in that case. Two Studio sessions should use separate copies when editing the same level.

Drafts include placements, materials and lighting. They omit history, camera, running game state and asset bytes. Imports still update the manifest immediately. Keep backups of models. Players, hidden previews, the Hub, in-memory samples and captures do not write drafts. The Linux SDL regression terminates a private editor without cleanup, relaunches it and checks F10, undo and saved bytes.

## Command line

Use fresh destinations for new projects and exports.

```sh
python3 -I -B tools/px.py new projects/tideline --template harbor
./bin/parallax --project projects/tideline
./bin/parallax --play-project projects/tideline
./bin/parallax --game-report projects/garden
./bin/parallax --game-replay projects/garden --plan plan.json --frames title,600,end --out frames --size 1280x720
python3 -I -B tools/player.py projects/tideline --out bin/tideline-export
./bin/tideline-export/bin/tideline
```

Build packages the native scene host and only the declared data. It runs a hidden capture before publishing the folder. Project source files never execute when opening or exporting a scene. The separate generated Blood application in `main.blood` exercises the vendored SDK and builds independently using `blood build --release tideline.main -o tideline` from the project with the pinned compiler. To compile custom game rules, use the separate [trusted build path](GAMEPLAY.md).

Exports omit editor-only manifest extensions. A manually authored display name with spaces, punctuation or a reserved Windows device name gets a portable `scene_player` executable.

Use `make studio-test` for the workbench replay, export relocation and isolated Linux SDL flow. Use `--frames N` only for automated runs. It exits at the chosen frame without a save prompt. [Portability](PORTABILITY.md) covers local installation, signing, project upgrades and rollback. [Sample controls](GUIDE.md) covers the original exploration and rescue applications.

## Models from other programs

Drop an FBX, COLLADA (DAE), OBJ, STL, PLY, 3MF, VRM, GLB or glTF file on Studio, or a ZIP containing one, or choose **Add a model**. Python 3 has to be installed.

Keep a COLLADA model's pictures beside its `.dae` file or in subfolders. Drop the `.dae` alone or drag it and its pictures together. **Add** creates one tray entry with the pictures the model names. To make a separate board from another picture in those folders, drop that picture on its own.

For BLEND or USD, pack textures and drop the unpacked model itself. These files need Linux with bubblewrap and an offline-capable Blender with the glTF exporter. File scripts are disabled. Run `python3 -IB tools/intake.py --blender-check` from the kit to test setup without a project. You can also export GLB in Blender. Keep any external media yourself. For these formats only the primary source file is archived.

The message says what came in, what did not, and where the file had the model if that differs from the middle of its foot. The untouched files stay in `<model>.glb.source.zip` beside the converted model. An FBX or COLLADA file that holds only movements, or a BVH recording, joins the character that you replace with it. A picture dropped on a model becomes its texture, together with the normal, roughness and other maps that have the same name. [What each kind brings](tools/MCP.md#open-a-file-from-another-program) is the same list for agents and for Studio.

## Separate glTF files

With Python 3 and `bin/character` installed, drop a
`.gltf` file into Studio or choose **Add a model**. Keep its referenced files
beside it or in subfolders. Use **Replace the file** on an existing slot to
update every placement. Confirm the import to save the model binding.
Replacing a model is project-wide and immediate. Reimport the old original to
go back in Studio. Scene Undo does not undo a model binding.

The import worker accepts glTF 2.0 JSON up to 8 MiB, up to 64 buffers and
64 pictures, and up to 32 MiB of resolved data including alignment and repeated
uses. It reads local `.bin`, PNG, JPEG, WebP, buffer-view pictures and standard
base64 data URIs. Percent-encoded spaces are supported. Avoid links, parent
folders, remote URLs, hidden files and compressed geometry. Export
uncompressed glTF or use GLB for meshopt. WebP conversion needs an available
decoder such as Pillow with WebP. Other platforms can use a self-contained GLB.

The worker has no network access, a 30 second timeout and a 1 GiB address-space
limit per converter process. The Blood reader gathers the buffers, checks each
view against its own buffer, and leaves the indices of materials, nodes,
skeletons and clips intact. The ordinary GLB conversion and player checks
still apply. Read the import message for changes or a refusal.

Look in `models/` for the converted `.glb` and the untouched source set in
`<model>.glb.source.zip`. The ZIP includes referenced files only. Extract it
to a fresh folder before editing. Exports use the converted model and keep
the source archive out of the game. The [agent tool](tools/MCP.md#import-a-gltf-model-from-a-project)
uses the same reader and can pin every source file before replacing a slot.
