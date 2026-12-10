# L99 Studio Web

Build a Home screen for the AULA L99 in your browser. You can arrange buttons, labels, images and live values on up to three 320 × 480 pages. Each page supports 32 widgets. The editor and touchscreen preview work with the keyboard unplugged.

## Open Studio

On Windows, extract **L99-Studio-Web.zip** and double-click **index.html** to open the editor in Edge or Chrome. Keep the extracted files together. You can also open a hosted Studio URL. To run the editor from source, run these commands from the repository root and open the local link.

```sh
cd studio
python -m tools.build_web_studio --serve
```

Open the project menu at the top left and choose **New project** to start with Desk setup, Game desk, Codex Companion, Factory tools or a blank canvas. Select a widget to edit its properties. Drag it to move it, drag its handles to resize it, or enter its position and dimensions in the inspector. Delete a shortcut to remove it from your layout. **Preview** lets you tap through pages and try controls.

**Save** keeps the current project in this browser profile. Windows Studio, the hosted editor and a copy opened from disk use separate storage. To move a design between them, open the project menu at the top left, choose **Export project** in the original editor, then **Import project** in the other editor. Export a backup before moving the extracted folder or switching browsers. Each person chooses their own local files for integrations.

To open AULA’s original touchscreen menu from your design, select a button, set **On tap** to **Built-in keyboard tool**, then choose **Factory menu**. It uses one of the three screen pages. If only one Studio page opens the menu, **Back** returns there. If two pages open it, the menu offers a return button for each.

### Align widgets

Select a button or live value and check **Center text** under **Content**. A live value’s caption and data are centered across the tile. Clear the caption to center the data vertically as well.

Drag a widget toward a screen edge, the middle of the screen, or another widget’s edge or center. A guide shows where it snaps. To center a widget in the gap between two neighbors, drag until both gap markers appear. Hold **Alt** while dragging for free placement. For a precise position, enter **X** and **Y** in the inspector or nudge the selected widget with the arrow keys.

## Install a layout

1. In **Keyboard setup**, choose the install workflow and select your own copy of the supported May 2026 L99 reset ZIP. Studio reads the archive on your computer and verifies the original screen resource fingerprint. [Supported AULA archive](https://www.aulastar.com/uploads/soft/20240621/L99%20reset%20firmware%202026.5.25.zip)
2. Build and download the **Windows install kit** and extract the entire ZIP into a new folder. It contains the AULA resource editor, its verified supporting files and a single screen resource image named `UartTFT-II_Flash.bin`. If you already have an authorized resource editor, you can also export that BIN separately. For this option Studio accepts the original factory ZIP or original factory resource BIN.
3. Disconnect the browser's live session and close other L99 display companions. Plug the keyboard directly into the Windows PC in wired mode. This update replaces the screen layout and can erase saved photos and GIFs.
4. Open **HFD_ISP_TOOL_V1.31.exe** from the extracted kit. Hold **Fn**, press **X**, **0**, **6** in sequence, then release **Fn**. With the bootloader visible on the keyboard and the updater ready, press **Start** once. Keep power and USB connected until AULA finishes verification at **100% OK**. Close the updater before connecting Studio. On a managed PC, use your organization's approved updater. [AULA screen update instructions](https://aulastar.com/faq/818.html)
5. To return to the original layout, select the factory restore option, build a stock kit from the original ZIP, and follow the same updater steps. This restores the factory layout. Personal media needs its own backup.

## Connect live widgets

Open Studio directly in a desktop browser with Web Serial, such as Chrome or Edge. If USB is unavailable when opening the extracted file, use the hosted HTTPS site or the localhost preview. With the L99 in normal wired mode, open the live connection in **Keyboard setup**, click **Connect keyboard**, and select the L99 display in the browser chooser. Only one companion should use the display at a time. Tap the background of an installed Studio page so the keyboard can identify the matching project. [Chrome Web Serial guide](https://developer.chrome.com/docs/capabilities/serial/)

| What you put on the keyboard | How it runs |
| --- | --- |
| Artwork, page buttons, Calculator and other built-in tools | The installed layout works directly on the keyboard. |
| Clock and counter | The connected Studio tab writes the visible values to the matching layout. Counters last for the connection. |
| Text and JSON data | In the widget inspector, choose a local data file. On supporting browsers Studio reads updates from that file while the tab is connected. Browsers using the file-upload fallback read the selected snapshot. |
| Discord, web and Steam links | A physical tap offers a link in Studio. Click the link to open the site, channel or Steam store page. |
| Custom events | A touch appears in the tab's keyboard activity. Page integrations can subscribe to the `l99-widget-event` DOM event. |
| Bring a running Windows app forward | Set **On tap** to **Focus a running app** and choose **Export for Windows Studio…**. Import the project in Windows Studio, select that button, choose the app’s executable and start the companion. A tap restores a minimized window. |
| Local app launching, process status, system media keys and background operation | Export the project and open it in Windows Studio. Choose local connections there and start its companion. [Desktop integration guide](STUDIO-GUIDE.md) |

The browser checks the native page and project signature before writing live data. It pauses updates while the idle clock is visible. A tap can take several seconds to appear because the companion confirms the touch on a later poll. If USB times out, read the connection status before reconnecting. Keeping the active project file alongside its install kit makes it easier to match the installed version later.

## Use the Codex Companion preset

1. Open **Project → New project → Codex Companion**. Choose **Preview**, then tap **Next** or **Previous** to page through sample threads. The preset shows three names and statuses at a time. The attention count covers every page.
2. For live threads, open **Connect Codex feed…** in the inspector and download **Codex Feed for Windows**. Extract the ZIP into a writable folder on the Windows x64 PC where you use Codex CLI. Double-click **Enable Codex Feed at sign-in.cmd** once. The helper runs in the background when you sign in and keeps working without an open console.
3. Choose **Codex status.json** in the extracted folder. One selection supplies all seven fields. If Studio already reads this file, extract the updated helper into the same folder to keep the existing connection. The helper writes your thread names and statuses locally.
4. Install the preset’s layout and connect Studio to use it on the LCD. **Next** and **Previous** page through the available threads, even when there are more than three pages of results. A stopped feed is flagged after 45 seconds. Threads waiting for input or approval count as needing attention.

In an existing layout, select the Codex status widget and choose **Touch action → Add Codex threads page**. The browser companion displays the thread list and handles paging. Use Windows Studio and the current Codex Feed helper to switch to the selected thread’s Windows Terminal tab from the LCD. [Windows setup](STUDIO-GUIDE.md)

For a manual foreground session, open **Start Codex Feed.cmd** and leave its window open. To turn off automatic startup, open **Disable Codex Feed at sign-in.cmd**. Linux users with Python and Codex can run the included script. [Feed setup](../studio/packaging/CODEX-FEED.txt)

## Host the editor

To host the editor for other owners, build the site once and share its HTTPS address.

Run the build commands in this section from the `studio/` directory with Python 3.13 or later. The build uses the standard library and the desktop project's templates and editor assets.

The repository includes the browser's compiled JavaScript. After changing its module sources, run `npm ci --prefix web_studio` and then `python -m tools.build_web_studio --refresh-bundle --zip ../release/L99-Studio-Web.zip` to regenerate it. Opening the downloaded release works offline. A fresh source build downloads the pinned Python runtime for the feed helper unless the runtime is cached or the Windows Studio ZIP is already in the repository’s top-level `release/` directory.

```sh
python -m tools.build_web_studio --zip ../release/L99-Studio-Web.zip
```

Serve the contents of `../release/l99-studio-web/` or extract the website ZIP to an HTTPS static host. The site supports a subdirectory and needs no backend. Give users the site's URL. Serve JavaScript modules with a JavaScript MIME type. Browser storage and serial permission are tied to the site's origin. The build includes the optional Codex Feed helper. Each keyboard owner supplies AULA’s original resources and updater from their own archive when preparing an install kit.
