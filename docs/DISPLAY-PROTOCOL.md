# L99 Studio display protocol

L99 Studio includes a layout editor, a resource compiler and a PC companion. The compiler puts artwork and touch targets into the display's native resource image. A native page link can work with the PC companion stopped. To launch a PC application, a touch target writes a command into display RAM and the companion acts on it. To show a live value, the companion updates a text field in display RAM. These paths let a developer build a widget without streaming a whole picture on every change.

## Why the device address matters

The public red-picture capture includes two USB devices on bus 2. Device addresses are specific to this capture. Follow the descriptor for the L99 display (`EEEF:268A`) when examining another recording. [Original capture published by Salamor](https://github.com/Salamor/aula-l99-open-widgets/blob/d8058711e0018129a88805f376bfb82f4339ef89/Captures/capture_red_picture.pcapng)

| Frame | Device | Observation |
| --- | --- | --- |
| 20 | 12 | Descriptor identifies the L99 display as `EEEF:268A`. |
| 50 | 5 | Descriptor identifies a separate device as `87AD:70DB`. |
| 63 | 5 | The 80,244-byte OUT transfer starts with `12 34 56 78`. Assigning this transfer to the L99 gives the wrong image protocol. |
| 8180 | 12 | CDC control-line bitmap is zero. |
| 8186 | 12 | A 2,060-byte transfer to endpoint `0x03` starts with `5A A5 00 08 07 64`. This is the captured factory image-block format. |
| 8194 | 12 | Endpoint `0x82` returns two `5A A5` frames. The second carries `4F 4B` (“OK”). |

In Wireshark, filter with `usb.bus_id == 2 && usb.device_address == 12` to see the display exchange. Filter for frame 63 separately to check the other transfer.

## Reading and writing display RAM

Studio uses the display's CDC serial interface at 115200, 8N1 on a wired keyboard. The following format describes the **short RAM commands**. The longer factory transfer at frame 8186 uses different length framing. [Serial encoder and reader](../studio/touch_cards.py)

| Field | Encoding |
| --- | --- |
| Sync | `5A A5` |
| Length | One byte counting the body and its two CRC bytes |
| Read body | `03`, a big-endian 16-bit word address, and a big-endian 16-bit word count |
| Write body | `10`, a big-endian 16-bit word address, and the payload bytes |
| CRC | CRC-16/MODBUS over the body, initial value `FFFF`, reflected polynomial `A001`, low byte first |

A read-only check asks for the current page at word `7000`. This exchange returned Home (page 1) on the test keyboard.

```text
PC  → LCD   5A A5 07 03 70 00 00 01 BB 00
LCD → PC    5A A5 09 03 70 00 00 01 00 01 B3 30
```

The read reply echoes the opcode, address and word count before the data. The tested V1.06 controller applied RAM writes silently. Read the value back separately when the application needs confirmation.

The first custom touch experiment used the stock Memo page (20). Its eight text fields start at word addresses `0110 + 0020 × i` in hex, for indices 0 through 7. A tap on Memo already has a native action that returns to Home. The [flashcard example](../studio/touch_cards.py) uses that transition to show the next card. The stock calculator is page 22 and the inactivity clock is page 26.

## Building touch-operated pages

The Studio compiler accepts the stock resource named `UartTFT-II_Flash.bin`, 127,599,044 bytes, SHA-256 `4cb3fa5c77eea973a2b62ca61873f071692694f4c9a1832507fe2c8c9ba582b4`. Offsets in this section apply to that exact resource. The editor uses a 320 × 480 canvas. [Native compiler](../studio/studio_compiler.py) · [Base layout reader](../studio/build_layout.py) · [Installation guide](STUDIO-GUIDE.md#install-on-a-wired-l99)

| Location | Use |
| --- | --- |
| File offset `0x21DD0 + 12 × page` | Page entry. Little-endian `<IHIH` gives display-record offset and byte length, then touch-record offset and byte length. |
| File offsets `0x5C008E`, `0x622A84` | Background and icon tables respectively. |
| Touch record `0x8001` | Native navigation with an inclusive hit rectangle, idle and pressed icon slots, and a destination page. A working native Back control targets Home (page 1). |
| Touch record `0x800B` | Can set RAM words on a tap. Studio uses it to associate a hit rectangle with a host action and a layout signature. |
| RAM `0x0600–0x0603` | Studio reserves four words for the command, cookie `5354`, and two layout signature words. The companion checks these against the installed project before dispatching a PC action. |
| RAM starting at `0x0800` | Studio allocates 20 words per live value at `0x0800 + (32 × pageIndex + widgetIndex) × 20`. The native text renderer uses GB2312. |

Studio uses page 1 for Home and can allocate pages 24 and 29 for additional layouts. Installed projects reuse those numbers, so a page number alone cannot identify a layout. Commands are `0x5100 + 32 × pageIndex + widgetIndex` with zero-based indices. The companion clears the command before dispatch to avoid repeating a desktop action. The complete field layout and polling rules live in the [project model](../studio/studio_model.py) and [companion](../studio/studio_runtime.py).

Two details required physical testing. On the Keyboard tools page, the controller drew a factory icon grid over the custom artwork. The compiler isolates that grid from the custom page. For pressed feedback, the controller rendered a transparent button center black. Studio now paints each button face from its page artwork and preserves the live-text area. The corrected image was installed and tested on the L99.

## Hardware observations and open questions

| Path | Observation |
| --- | --- |
| Native controls | Physical taps navigated between pages and changed the mixer swatch. The calculator evaluated `2 + 3`. Factory lighting, keypad and touchpad worked after a cold power cycle. |
| PC actions and status | Physical taps opened Notepad and ChatGPT. Thread names, changing statuses and an unanswered input request appeared on the LCD. Touch-operated paging, pressed feedback and Back were observed. |
| Streaming | A PC decoded video and drove changing frames on the LCD. Both test titles moved. Repeated pause/resume could stall, and stalls also occurred outside video playback. |
| USB reliability | Windows and Ubuntu both observed write timeouts. In a stalled Linux trace, a bulk OUT was submitted without a completion during the capture window. Paced sessions and separate write/readback polls improved sustained dashboard operation on the test unit. The cause and a general fix remain open. |

A resource update rewrites the screen image, including photo/GIF slots. Studio builds against an owner-supplied stock image. The install guide describes entering the bootloader and keeping power connected through the updater's verification.

### Diagnosing a stalled display

First observe whether a native control such as Calculator still responds. Record the current page, the last completed serial operation, and whether the failure happened before or after a physical tap. A moving status field proves that a write reached the display. It does not establish that the companion received the next tap.

In one Ubuntu comparison the player page answered 181 reads over 90.2 seconds, then completed 80 animation frames with readback on the same connection. In a separate run the host timed out writing frame 7 after a physical pause tap. Reopening the port on a stalled connection could still yield no reply, even when Linux accepted the ten-byte request. These measurements help distinguish queuing on the host from a reply on the wire. They leave the controller's internal state unknown.

The Windows companion opens short sessions with DTR and RTS initially deasserted, spaces transactions by 180 ms, and schedules changed values and their verification on separate polls. Page and command reads take priority. The reader assembles fragmented replies within a deadline and skips acknowledgements and replies to other variables. After two unanswered reads, the companion tries a fresh session with DTR and RTS asserted. If that also fails, it returns to the default settings and backs off to at most 16 seconds between attempts.

Either timeout is logged with the port and operation. The [Windows recovery steps](STUDIO-GUIDE.md#if-the-display-stops-replying) include an optional, user-confirmed restart of a single display interface. A stalled controller may still need a physical power cycle. Keep power connected through any update and verification.

## Related hardware research

- **gregbrunk's l99-control-center** documents earlier work on the native resource structures, icon encoding, touch records and runtime variables. [Code study findings](https://github.com/gregbrunk/l99-control-center/blob/main/research/FINDINGS.md)
- **softce's aula-l99-research** documents the factory package, resource-only install workflow and recovery experience. [Factory recovery notes](https://github.com/softce/aula-l99-research/blob/main/docs/recovery.md)
