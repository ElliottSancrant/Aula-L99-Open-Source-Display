# L99 Studio for Windows

## Open the editor

Extract the entire **L99-Studio-Windows-x64.zip** into a folder. Double-click **L99 Studio.exe**. The editor opens in your browser and works offline. Its local server listens only on this computer. You can design and preview with the keyboard disconnected. Keep the extracted files together.

When updating, save your project or use **Export project** to keep an unsaved draft. Choose **Quit Studio** in the project menu, then start the newly extracted **L99 Studio.exe**. Your saved design opens automatically. Use **Keyboard setup → Build image** and install the new image to apply rendering fixes to the LCD.

## Design your screen

Open the project menu and choose **Desk setup**, **Game desk**, **Codex Companion**, **Factory tools**, or **Blank canvas**. Select a widget from the library, drag it into position on the 320 × 480 screen, and edit its size, name, icon and colors in the Inspector. While dragging, guides show screen and widget alignments and equal gaps. Hold **Alt** to place a widget freely. Remove unwanted controls from Layers. The ten factory tool actions can be added back individually.

Home and two additional editable pages are available on the supported resource image, with up to 32 elements per page. Add a **Go to page** button for each route people should be able to follow, including a way back to Home. The remaining native tools retain their own screens. Use **Preview** to try navigation and interactions before building.

Use **Save** to keep the project on this PC. Use the project menu to export a JSON file to share. Images travel with the project. Local program and data-file paths stay on the owner's computer. Each owner chooses those files when connecting widgets.

To put AULA’s original touchscreen menu behind a button, set the button’s **On tap** action to **Built-in keyboard tool** and choose **Factory menu**. The menu uses one screen page, leaving room for two Studio pages. **Back** returns to the Studio page that opened it. If both Studio pages have a shortcut to the menu, it offers both destinations.

## Make a widget

Select a button or live value and check **Center text** under **Content**. A button’s label sits in the middle, with its icon to the left when there is room. A live value’s caption and data are centered across the tile. Clear its caption to center the data vertically as well.

For a live thread dashboard, choose **Codex Companion** from the project templates and select **Connect Codex feed…** in the inspector. Download the helper and extract it into a writable folder on the Windows PC where you use Codex CLI. Double-click **Enable Codex Feed at sign-in.cmd** once. The helper runs in the background at each Windows sign-in without an open console.

Choose **Codex status.json** from that folder to connect all the thread fields. If Studio already uses this file, extract helper updates into the same folder to keep your binding. Install the layout and start the Studio companion for touchscreen paging with **Next** and **Previous**. The attention count covers every thread.

To add the list to an existing layout, select its Codex status tile and choose **Touch action → Add Codex threads page**. Tap the tile on the LCD to open the list, then tap a thread’s name or status to select its Windows Terminal tab. Use the current Codex Feed helper. Studio matches a session ID shown in the tab title or a unique thread title. In Codex CLI, use **/title** to show the thread title if it isn’t visible in the tab.

For a manual foreground session, open **Start Codex Feed.cmd** and leave its window open. Open **Disable Codex Feed at sign-in.cmd** to turn off automatic startup.

| What you want | How to build it |
| --- | --- |
| Open your Discord channel | Add a Button, choose the Discord action and paste a Discord channel link. Leave the link empty for Discord Home. |
| Start a game | Choose the Steam action and enter its numeric app ID, such as 620 for Portal 2. Steam handles installation and launch. |
| Open a desktop program | Choose the desktop app action, give the connection a name and select its local Windows executable. |
| Bring an open app to the front | Set **On tap** to **Focus a running app**, name the connection and choose the executable that owns the app’s window. Install the layout and start the companion. A tap restores a minimized window. If the app is closed, the companion reports that it has no open window. |
| Control playback | Assign a media action such as play/pause, next track or mute. Windows delivers it to the active media session or audio device. |
| Count taps | Give a counter button and a counter live value the same counter name. Each accepted tap adds one. The count lasts for the companion session. |
| Show whether an app is open | Add an app-running live value and choose that program's executable. |
| Display game or application data | Add a live value linked to a local UTF‑8 text or JSON file that the application updates. For example, a file containing `{"player":{"score":1250}}` can feed the field `player.score`. The game or an exporter must supply the file. |
| Trigger a feature in your own software | Add a **Custom event** button and give it a name such as `mark-highlight`. Start the companion. A physical tap publishes the name to the local integration feed. |

For custom software, **Open events folder** in Keyboard setup opens `%LOCALAPPDATA%\L99 Studio\integrations`. Each confirmed event tap appends one UTF‑8 JSON object to `studio-events.jsonl`, with an `event` name, unique `id`, UTC `timestamp`, project name and digest, and widget ID. A local program can follow the file, act on event names it recognizes, and write a text or JSON value back to a file linked to an LCD widget. The feed rotates at 4 MiB, retaining one previous file. A third-party program needs an integration or adapter to consume the events.

Static artwork, built-in tools and page navigation run on the panel. Studio buttons have a bright pressed outline. Launchers, media actions, counters and changing values use **Start companion** in Keyboard setup. Keep Studio running while using those widgets. Tap a Studio action or the Home background to identify the installed design to the companion. The companion polls every two seconds and updates one live field at a time. A page with several fields can take a few seconds to fill in. Live text uses the panel's built-in single-line font.

## If the display stops replying

Open **Keyboard setup** and check **PC companion**. A port such as COM3 means Windows found the display. **No display reply** means the companion sent a read twice without receiving the requested response. **Display USB write timed out** means the PC could not finish sending a request.

1. If an update is in progress, keep the keyboard powered and connected until AULA reports **100% OK**. Close the updater.
2. Leave the companion running for a few seconds. It retries automatically. Close any other application using the display.
3. If the timeout persists on Windows, select **Restart display USB…** and confirm the port. Windows may ask for administrator approval. This restarts the display interface and the companion. Session counters reset. Wait for **Connected** or a prompt to tap the installed layout.
4. If the display still does not reply, stop the companion, switch the keyboard off, unplug USB for ten seconds, then reconnect it directly to the PC and turn it on. Choose **Start companion**.

You can try these steps without reinstalling the layout. If the problem returns, include the message, the page visible on the LCD, whether Calculator still responds, and the latest display timeout line from `%LOCALAPPDATA%\L99 Studio\studio.log` in your report.

## Install on a wired L99

1. Export a copy of your project. A resource update replaces the full screen layout, including photo and GIF slots. Save any original media you want to upload again.
2. In **Keyboard setup**, choose the official **L99 reset firmware 2026.5.25.zip**, then build the screen image. Keep the ZIP available until installation. Studio checks the stock resource fingerprint and writes the result to a separate build folder. [Download the supported AULA archive](https://www.aulastar.com/uploads/soft/20240621/L99%20reset%20firmware%202026.5.25.zip)
3. Connect the L99 directly by USB and switch it on. Close other L99 companions and programs using the display. Use the install action in Studio to prepare and open AULA's resource-only updater. Studio stages a single `UartTFT-II_Flash.bin` and the matching vendor tool. If you provided a raw factory BIN instead of the ZIP, you may be asked to locate the complete AULA resource editor folder by choosing `HFD_ISP_TOOL_V1.31.exe`.
4. Hold **Fn**, press **X**, **0**, **6** in sequence, then release **Fn**. When the LCD shows **Bootloader** and the updater is ready, press **Start** in the AULA window once. Keep USB and power connected through writing and verification. Wait for **100% OK** before closing the updater or reconnecting. [AULA's screen update instructions](https://aulastar.com/faq/818.html)
5. Open the new layout. For desktop integrations, select your local connections, start the Studio companion and tap a Studio button. To return to the factory screen layout, choose **Restore factory layout** in Keyboard setup and follow the same power and verification steps. Previously saved personal photos and GIFs must be uploaded separately.

Studio saves its local project, builds, settings and diagnostic log under `%LOCALAPPDATA%\L99 Studio`. Use the project menu's **Quit Studio** to stop both the editor and its companion. Windows and your organization's normal application approvals apply to the desktop launcher and the AULA updater.
