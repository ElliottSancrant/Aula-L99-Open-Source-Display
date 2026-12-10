# L99 Studio

L99 Studio lets you replace the AULA L99 touchscreen layout. You can keep the factory calculator and lighting controls, move them to another page, and use the space on Home for things you do on your PC. The Windows app is the version I use with my keyboard.

[Download L99 Studio for Windows x64](https://github.com/ElliottSancrant/Aula-L99-Open-Source-Display/releases/latest/download/L99-Studio-Windows-x64.zip)

| My Home screen | Live Codex threads | Keyboard tools |
| --- | --- | --- |
| [![Custom Home with app buttons and thread activity](docs/images/custom-home.jpg)](docs/images/custom-home.jpg) | [![Codex Companion showing a thread awaiting input and two completed threads](docs/images/codex-threads.jpg)](docs/images/codex-threads.jpg) | [![Custom tools page with shortcuts to the factory controls](docs/images/keyboard-tools.jpg)](docs/images/keyboard-tools.jpg) |

## Run it on Windows

1. Download **L99-Studio-Windows-x64.zip** from the [releases page](https://github.com/ElliottSancrant/Aula-L99-Open-Source-Display/releases/latest). Extract the whole folder and open **L99 Studio.exe**. The editor opens in your browser. The executable runs the local driver.
2. Open **Desk setup** or choose **Blank canvas** in the project menu. Add a button, type its label, and set **On tap** in the inspector. To bring a program forward, choose **Focus a running app**, then **Choose executable**. Use **Preview** to check the layout before connecting the keyboard.
3. To install the layout, connect the L99 by USB and open **Keyboard setup**. You supply the original AULA reset archive. Studio checks the resource image and builds the install kit from it. Installing replaces the screen resources, including the photo and GIF slots. Keep the keyboard powered and connected until the AULA updater shows **100% OK**. [Windows setup and restore instructions](docs/STUDIO-GUIDE.md#install-on-a-wired-l99)

Once installed, native page links and built-in keyboard tools work with Studio closed. Leave the companion running for actions that need the PC, such as opening a Discord channel, focusing an application, or updating a live value. Export a project as JSON to share the layout. Each person selects their own executables and data files.

## Widgets

The editor supports buttons, text, PNG images and live values. The supported resource image has room for up to three Studio pages with up to 32 widgets on each. You can drag widgets into place using the center and edge guides, or enter coordinates in pixels. Touch targets and pressed button artwork are compiled into the installed layout.

![Windows editor with the Keyboard tools button selected and its page destination visible](docs/images/windows-editor.png)

For a game or another app with its own telemetry, have it write a value to a text or JSON file and bind a live widget to that value. The **Codex Companion** preset is a working example with several threads, status badges, paging and an attention indicator. [Widget and integration guide](docs/STUDIO-GUIDE.md#make-a-widget)

There is also a standalone [web edition](docs/WEB-STUDIO.md). It can edit and preview layouts without the Windows app. Live hardware access uses Web Serial, and Windows application focus and launch actions use the desktop companion. Start with the Windows download if you want those actions.

## What we tested

On a wired L99 we installed custom layouts, used the native Back control, launched PC apps by touch, read live thread statuses, and operated the factory calculator, lighting, keypad and touchpad from the custom menu. Sustained serial traffic can still time out on Windows and Linux. The LCD can remain responsive to local touches when the PC can no longer write to it. Host-rendered video was an experiment and can stall during playback.

The [display protocol notes](docs/DISPLAY-PROTOCOL.md) include a ten-byte read you can try, a frame-by-frame analysis of a public USB capture, the native touch records used by the compiler, and sources for earlier hardware research. The [developer guide](docs/DEVELOPMENT.md) covers building Studio and running the tests.

L99 Studio and the keyboard photographs are by Elliott Sancrant. The original code, documentation, and photos are available under the [MIT license](LICENSE). [Third-party notices](docs/THIRD-PARTY.md)

I would like to thank [Salamor](https://github.com/Salamor) for his contribution in publishing his USB captures. I used his red-picture capture to verify which USB transfers went to the L99 display early on in this project. Thank you for lighting the spark Salamor! 
