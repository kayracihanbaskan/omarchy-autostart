# Autostart for Omarchy

An Omarchy shell plugin for startup applications. It puts a bar icon that opens
a searchable panel, where you switch each startup application on or off.

![Autostart panel](preview.png)

It lists two kinds of entries:

- **XDG autostart entries** from `/etc/xdg/autostart` and `~/.config/autostart`,
  which systemd starts at login. Entries that do not apply to Hyprland
  (`OnlyShowIn`, `NotShowIn`, a missing `TryExec`) are left out.
- **Hyprland autostart lines** in `~/.config/hypr/autostart.lua`:
  `o.launch_on_start(...)`, `o.exec_on_start(...)` and `hl.exec_cmd(...)`.

## Install

```bash
omarchy plugin add https://github.com/kayracihanbaskan/omarchy-autostart.git --enable
```

The widget goes to the right side of the bar. To move it:

```bash
omarchy bar put kayra.autostart --section right
```

## Remove

```bash
omarchy plugin remove kayra.autostart
```

Removing the plugin leaves your startup settings as they are. An entry you
switched off stays off. To undo that, switch it back on before you remove the
plugin, or delete its file in `~/.config/autostart/`.

## Use

- Click the rocket icon in the bar to open the panel. The search field has the
  keyboard as soon as the panel opens.
- Type to filter by name or command.
- Use Up and Down to move. Press Enter, or click a row, to switch it.
- Escape clears the search. A second Escape closes the panel.

Changes take effect at the next login. Switching an entry off does not stop a
program that is already running.

## What it changes

- **XDG entry, off:** writes `Hidden=true` into `~/.config/autostart/<name>.desktop`.
  If there is no user copy, it copies the system file there first. This is the
  standard per-user override, and systemd's `xdg-autostart-generator` honours it.
- **XDG entry, on:** sets `Hidden=false` in that user copy. A user file that held
  only `Hidden=true` is rebuilt from the system file, so it keeps its `Exec` line.
- **Hyprland line, off:** prefixes the line with `-- off: `.
- **Hyprland line, on:** removes that prefix, so the file returns to what it was.

Lines that were already commented out, such as the examples in Omarchy's
template, are not listed.

Every file is written atomically. Just before the write, the plugin checks
that the file still holds what it read. If an editor saved the file in between,
the plugin starts again from the new content, so that edit is never lost.
Writes from several bars (one per monitor) take turns through a lock. The
plugin reads only regular files of at most 256 KiB, and the panel gives up on
any helper run that takes longer than 5 seconds. It never touches
`/usr/share/omarchy` or system files.

## Requirements and dependencies

- Omarchy with the Quickshell-based `omarchy-shell`
- `python3`, standard library only. There are no other dependencies, and the
  plugin makes no network requests.

## Development

```bash
python3 -m unittest discover -s tests
```

## Languages

English and Turkish. The panel follows the Omarchy language. To add a language,
put `i18n/<code>.json` beside `i18n/en.json`. A missing key falls back to English.

## License

MIT
