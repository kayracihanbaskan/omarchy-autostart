#!/usr/bin/env python3
"""List and toggle startup applications for the kayra.autostart panel.

Two sources:
  xdg   XDG autostart entries (/etc/xdg/autostart and ~/.config/autostart),
        which systemd's xdg-autostart-generator starts at login. Turning one
        off writes Hidden=true into the user copy, the standard per-user
        override; turning it back on sets Hidden=false.
  hypr  o.launch_on_start / o.exec_on_start / hl.exec_cmd lines in
        ~/.config/hypr/autostart.lua. Turning one off comments the line out
        behind a marker, so documentation examples that are already commented
        never show up as entries.

Usage:
  autostart.py list            JSON array of entries on stdout
  autostart.py set ID on|off   Enable or disable one entry
"""

import json
import os
import re
import shutil
import sys
import tempfile

HOME = os.path.expanduser("~")
CONFIG_HOME = os.environ.get("XDG_CONFIG_HOME") or os.path.join(HOME, ".config")
CONFIG_DIRS = [d for d in (os.environ.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":") if d]
USER_AUTOSTART = os.path.join(CONFIG_HOME, "autostart")
HYPR_AUTOSTART = os.path.join(CONFIG_HOME, "hypr", "autostart.lua")
DESKTOPS = {d.lower() for d in (os.environ.get("XDG_CURRENT_DESKTOP") or "Hyprland").split(":") if d}

DESKTOP_NAME = re.compile(r"^[A-Za-z0-9._@+-]+\.desktop$")
OFF_MARKER = "-- off: "
HYPR_LINE = re.compile(r"^(\s*)((?:o\.(?:launch_on_start|exec_on_start)|hl\.exec_cmd)\((.+)\))\s*$")
MAX_TEXT = 300


def clip(text):
    text = str(text or "").replace("\n", " ").strip()
    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 1] + "…"


def read_desktop_entry(path):
    """Return the [Desktop Entry] keys of a .desktop file, or None."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return None
    keys = {}
    in_entry = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("["):
            in_entry = stripped == "[Desktop Entry]"
            continue
        if not in_entry or not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        keys.setdefault(key.strip(), value.strip())
    return keys


def is_true(value):
    return str(value or "").strip().lower() == "true"


def desktop_list(value):
    return {d.strip().lower() for d in str(value or "").split(";") if d.strip()}


def localized_name(keys):
    lang = (os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "").split(".")[0]
    for candidate in (lang, lang.split("_")[0]):
        if candidate and keys.get("Name[%s]" % candidate):
            return keys["Name[%s]" % candidate]
    return keys.get("Name", "")


def applies_here(keys):
    only = desktop_list(keys.get("OnlyShowIn"))
    if only and not (only & DESKTOPS):
        return False
    if desktop_list(keys.get("NotShowIn")) & DESKTOPS:
        return False
    try_exec = keys.get("TryExec")
    if try_exec and not (shutil.which(try_exec) or os.access(try_exec, os.X_OK)):
        return False
    return keys.get("Type", "Application") == "Application"


def system_sources():
    """Filename -> path in the system autostart directories, first one wins."""
    found = {}
    for directory in reversed(CONFIG_DIRS):
        base = os.path.join(directory, "autostart")
        if os.path.isdir(base):
            for name in os.listdir(base):
                if DESKTOP_NAME.match(name):
                    found[name] = os.path.join(base, name)
    return found


def user_sources():
    found = {}
    if os.path.isdir(USER_AUTOSTART):
        for name in os.listdir(USER_AUTOSTART):
            if DESKTOP_NAME.match(name):
                found[name] = os.path.join(USER_AUTOSTART, name)
    return found


def xdg_entry(name):
    """(merged keys, path to base edits on) for one entry, or (None, None).

    A user file that only says Hidden=true is an override of the system
    file, not an entry of its own: its keys go over the system file's, and
    switching it back on starts again from the system file, so the result
    still has an Exec line.
    """
    system = system_sources().get(name)
    user = user_sources().get(name)
    system_keys = read_desktop_entry(system) if system else None
    user_keys = read_desktop_entry(user) if user else None
    keys = dict(system_keys or {})
    keys.update(user_keys or {})
    if not keys:
        return None, None
    base = user if user_keys and user_keys.get("Exec") else (system or user)
    return keys, base


def xdg_names():
    return sorted(set(system_sources()) | set(user_sources()))


def list_xdg():
    entries = []
    for name in xdg_names():
        keys, _ = xdg_entry(name)
        if not keys or not applies_here(keys):
            continue
        enabled = not is_true(keys.get("Hidden")) and keys.get("X-GNOME-Autostart-enabled", "true").lower() != "false"
        entries.append({
            "id": "xdg:" + name,
            "source": "xdg",
            "name": clip(localized_name(keys) or name[: -len(".desktop")]),
            "command": clip(keys.get("Exec", "")),
            "enabled": enabled,
        })
    return entries


def hypr_lines():
    try:
        with open(HYPR_AUTOSTART, encoding="utf-8") as handle:
            return handle.read().split("\n")
    except OSError:
        return []


def parse_hypr_line(line):
    """Return (call, argument, enabled) for an autostart line, or None."""
    enabled = True
    body = line
    stripped = line.lstrip()
    if stripped.startswith(OFF_MARKER):
        enabled = False
        body = line[: len(line) - len(stripped)] + stripped[len(OFF_MARKER):]
    match = HYPR_LINE.match(body)
    if not match:
        return None
    return match.group(2), match.group(3), enabled


def hypr_display_name(argument):
    quoted = re.match(r"""^\s*(["'])(.*?)\1""", argument)
    command = quoted.group(2) if quoted else argument
    first = command.split()[0] if command.split() else command
    return os.path.basename(first) or command


def list_hypr():
    entries = []
    for line in hypr_lines():
        parsed = parse_hypr_line(line)
        if not parsed:
            continue
        call, argument, enabled = parsed
        entries.append({
            "id": "hypr:" + call,
            "source": "hypr",
            "name": clip(hypr_display_name(argument)),
            "command": clip(call),
            "enabled": enabled,
        })
    return entries


def write_atomic(path, text):
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    mode = os.stat(path).st_mode & 0o777 if os.path.exists(path) else 0o644
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".autostart-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def set_desktop_key(text, key, value):
    """Set key=value inside [Desktop Entry], keeping everything else."""
    lines = text.split("\n")
    start = None
    end = len(lines)
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("["):
            if start is not None:
                end = index
                break
            if stripped == "[Desktop Entry]":
                start = index
    if start is None:
        return "[Desktop Entry]\n%s=%s\n" % (key, value) + text
    for index in range(start + 1, end):
        if re.match(r"^\s*%s\s*=" % re.escape(key), lines[index]):
            lines[index] = "%s=%s" % (key, value)
            return "\n".join(lines)
    lines.insert(start + 1, "%s=%s" % (key, value))
    return "\n".join(lines)


def set_xdg(name, enabled):
    if not DESKTOP_NAME.match(name):
        raise ValueError("bad entry name")
    _, source = xdg_entry(name)
    if not source:
        raise ValueError("no such entry")
    with open(source, encoding="utf-8", errors="replace") as handle:
        text = handle.read()
    text = set_desktop_key(text, "Hidden", "false" if enabled else "true")
    if enabled and "X-GNOME-Autostart-enabled" in (read_desktop_entry(source) or {}):
        text = set_desktop_key(text, "X-GNOME-Autostart-enabled", "true")
    write_atomic(os.path.join(USER_AUTOSTART, name), text)


def set_hypr(call, enabled):
    lines = hypr_lines()
    for index, line in enumerate(lines):
        parsed = parse_hypr_line(line)
        if not parsed or parsed[0] != call:
            continue
        indent = line[: len(line) - len(line.lstrip())]
        lines[index] = indent + ("" if enabled else OFF_MARKER) + call
        write_atomic(HYPR_AUTOSTART, "\n".join(lines))
        return
    raise ValueError("no such entry")


def main(argv):
    if len(argv) == 2 and argv[1] == "list":
        json.dump(list_xdg() + list_hypr(), sys.stdout, ensure_ascii=False)
        return 0
    if len(argv) == 4 and argv[1] == "set" and argv[3] in ("on", "off"):
        source, _, key = argv[2].partition(":")
        enabled = argv[3] == "on"
        if source == "xdg":
            set_xdg(key, enabled)
        elif source == "hypr":
            set_hypr(key, enabled)
        else:
            raise ValueError("bad entry id")
        return 0
    sys.stderr.write(__doc__)
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except (OSError, ValueError) as error:
        sys.stderr.write("autostart: %s\n" % error)
        sys.exit(1)
