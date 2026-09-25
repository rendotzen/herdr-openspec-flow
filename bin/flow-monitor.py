#!/usr/bin/env python3
"""flow-monitor.py — real-time ASCII flow visualizer for the OpenSpec flow.

Runs in the full-width bottom pane and renders the session event log
(JSON Lines, written by scripts/event-emitter.sh and bin/openspec-flow-ctl)
as directional arrows between ORCHESTRATOR, IMPLEMENTER, the USER GATE, and
SYSTEM.

Output is append-only on purpose: the banner is printed once and state changes
arrive as SYSTEM status lines, so the stream can never overwrite or corrupt
already-rendered events in a long-lived pane.

Usage:
  flow-monitor.py [--log PATH] [--state PATH] [--once] [--no-color]
                  [--no-header] [--width N] [--poll SECONDS]
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import time

# ------------------------------------------------------------------ rendering

RESET = "\x1b[0m"
DIM = "\x1b[2m"
BOLD = "\x1b[1m"
CYAN = "\x1b[36m"
GREEN = "\x1b[32m"
YELLOW = "\x1b[33m"
RED = "\x1b[31m"
MAGENTA = "\x1b[35m"

# Icons keyed by event label. The emitter sends semantics; presentation is ours.
ICONS = {
    "explore": "\U0001f50d",          # magnifier
    "proposal": "\U0001f4dd",         # memo
    "apply": "\U0001f680",            # rocket
    "verify": "\U0001f9ea",           # test tube
    "verified": "\u2713",             # check
    "verify-failed": "\u26a0",
    "feedback": "\u21ba",             # loop arrow
    "archive": "\U0001f4e6",          # package
    "archived": "\U0001f4e6",
    "blocked": "\u23f8",
    "stalled": "\u26d4",
    "circuit-breaker": "\u26d4",
    "transfer-failed": "\u2717",
    "gate": "\u2713",
}

MODE_NAMES = {
    "1": "Fully Autonomous",
    "2": "Step-by-Step Manual",
    "3": "Hybrid Approval Gate",
    "autonomous": "Fully Autonomous",
    "manual": "Step-by-Step Manual",
    "hybrid": "Hybrid Approval Gate",
}


class Painter:
    """Width-aware arrow renderer with optional ANSI colour."""

    def __init__(self, width: int, color: bool) -> None:
        self.width = max(48, width)
        self.color = color
        self.arrow_col = min(self.width - 14, 60)

    def _c(self, text: str, *codes: str) -> str:
        if not self.color or not codes:
            return text
        return "".join(codes) + text + RESET

    def _visible_len(self, text: str) -> int:
        """Length ignoring ANSI codes and counting the arrow glyphs as one."""
        out = 0
        i = 0
        while i < len(text):
            if text[i] == "\x1b":
                j = text.find("m", i)
                i = len(text) if j == -1 else j + 1
                continue
            out += 1
            i += 1
        return out

    def _line(self, ts: str, prefix: str, message: str, arrow_glyph: str = ">") -> str:
        """`[ts] prefix ───> message`, with the arrow column aligned.

        Inbound events pass an empty glyph so the line reads
        `<── IMPLEMENTER ─── completed ──────── ORCHESTRATOR (verifying...)`
        instead of implying an outbound flow.
        """
        stamp = self._c(f"[{ts}]", DIM)
        head = f"[{ts}] {prefix} "
        pad = max(1, self.arrow_col - self._visible_len(head))
        arrow = self._c("\u2500" * pad + arrow_glyph, CYAN)
        return f"{stamp} {prefix} {arrow} {message}"

    def out(self, ts: str, label: str, message: str, who: str = "ORCHESTRATOR") -> str:
        seg = self._c(f"\u2500\u2500 {who} \u2500\u2500\u2500 {label}", BOLD, CYAN)
        return self._line(ts, seg, message)

    def inbound(self, ts: str, label: str, message: str, who: str = "IMPLEMENTER") -> str:
        seg = self._c(f"<\u2500\u2500 {who} \u2500\u2500\u2500 {label}", BOLD, GREEN)
        return self._line(ts, seg, self._c(f"ORCHESTRATOR {message}", DIM), arrow_glyph="")

    def gate(self, ts: str, label: str, message: str) -> str:
        seg = self._c(f"\u2500\u2500 USER GATE \u2500\u2500\u2500 {label}", BOLD, YELLOW)
        return self._line(ts, seg, self._c(message, YELLOW))

    def system(self, ts: str, label: str, message: str) -> str:
        seg = self._c(f"\u2500\u2500 SYSTEM \u2500\u2500\u2500 {label}", BOLD, MAGENTA)
        return self._line(ts, seg, message)

    def banner(self, state: dict) -> str:
        inner = self.width - 4  # "| " + text + " |" keeps the right wall aligned

        def row(text: str) -> str:
            clipped = text if self._visible_len(text) <= inner else text[: max(0, inner - 1)] + "\u2026"
            fill = " " * max(0, inner - self._visible_len(clipped))
            return f"\u2502 {clipped}{fill} \u2502"

        orch = state.get("orchestrator", {})
        impl = state.get("implementer", {})
        ok = orch.get("kind") or "?"
        ik = impl.get("kind") or "?"
        preset = state.get("preset")
        mode_raw = str(state.get("mode") or "")
        mode = MODE_NAMES.get(mode_raw, mode_raw or "?")

        pair = f"{ok} (Orchestrator) \u2500\u2500> {ik} (Implementer)"
        mode_line = f"Mode: {mode}" + (f" | Preset {preset}" if preset else "") + f" | {pair}"
        change = state.get("change") or "(not proposed yet)"
        loop = state.get("loop", 0)
        maxloops = state.get("max_loops", 5)
        status = state.get("status") or "?"

        top = "\u250c\u2500\u2500 " + "HERDR OPENSPEC FLOW" + " "
        top = top + "\u2500" * max(0, self.width - self._visible_len(top) - 1) + "\u2510"
        bot = "\u2514" + "\u2500" * (self.width - 2) + "\u2518"

        return "\n".join(
            [
                self._c(top, BOLD),
                row(mode_line),
                row(f"Change: {change}"),
                row(f"Loop: {loop}/{maxloops} | Status: {status}"),
                self._c(bot, BOLD),
            ]
        )


# ------------------------------------------------------------------- helpers

def icon_for(label: str) -> str:
    return ICONS.get((label or "").strip().lower(), "")


def render_event(ev: dict, p: Painter) -> str | None:
    ts = str(ev.get("ts") or time.strftime("%H:%M:%S"))
    label = str(ev.get("label") or "")
    message = str(ev.get("message") or "")
    direction = str(ev.get("direction") or "system")
    icon = icon_for(label)
    if icon:
        label_out = f"{icon} {label}"
    else:
        label_out = label

    if direction == "out":
        return p.out(ts, label_out, message)
    if direction == "in":
        return p.inbound(ts, label_out, message)
    if direction == "gate":
        return p.gate(ts, label_out, message)
    return p.system(ts, label_out, message)


def load_state(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def term_width(fallback: int = 100) -> int:
    try:
        return os.get_terminal_size(sys.stdout.fileno()).columns
    except OSError:
        return int(os.environ.get("COLUMNS") or fallback)


# ---------------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description="OpenSpec flow ASCII monitor")
    ap.add_argument("--log", default=os.environ.get("OPENSPEC_FLOW_LOG", ".herdr/openspec-flow.log"))
    ap.add_argument("--state", default=os.environ.get("OPENSPEC_FLOW_STATE", ".herdr/openspec-flow.json"))
    ap.add_argument("--once", action="store_true", help="replay the log and exit")
    ap.add_argument("--no-color", action="store_true")
    ap.add_argument("--no-header", action="store_true")
    ap.add_argument("--width", type=int, default=0)
    ap.add_argument("--poll", type=float, default=0.5, help="poll interval in seconds")
    args = ap.parse_args()

    color = (not args.no_color) and sys.stdout.isatty()
    width = args.width or term_width()
    p = Painter(width, color)

    stop = {"flag": False}

    def _sig(_signum, _frame):
        stop["flag"] = True

    signal.signal(signal.SIGINT, _sig)
    signal.signal(signal.SIGTERM, _sig)

    if not args.no_header:
        print(p.banner(load_state(args.state)), flush=True)

    # Replay whatever already exists, then follow.
    try:
        fh = open(args.log, "r", encoding="utf-8", errors="replace")
    except OSError:
        if args.once:
            print(p.system(time.strftime("%H:%M:%S"), "waiting", f"no log at {args.log}"), flush=True)
            return 0
        fh = None

    last_state_mtime = 0.0
    if fh is not None:
        for raw in fh:
            line = raw.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                print(p.system(time.strftime("%H:%M:%S"), "raw", line), flush=True)
                continue
            rendered = render_event(ev, p)
            if rendered:
                print(rendered, flush=True)

        if args.once:
            fh.close()
            return 0
    elif args.once:
        return 0

    # Follow mode.
    while not stop["flag"]:
        if fh is None:
            try:
                fh = open(args.log, "r", encoding="utf-8", errors="replace")
            except OSError:
                time.sleep(args.poll)
                continue

        line = fh.readline()
        if line:
            line = line.strip()
            if line:
                try:
                    ev = json.loads(line)
                except ValueError:
                    print(p.system(time.strftime("%H:%M:%S"), "raw", line), flush=True)
                else:
                    rendered = render_event(ev, p)
                    if rendered:
                        print(rendered, flush=True)
            continue

        # No new data: poll for a state change and surface it as a status line.
        try:
            import stat as _stat  # noqa: PLC0415  (local, small)

            mtime = os.stat(args.state).st_mtime
            if mtime > last_state_mtime:
                first = last_state_mtime == 0.0
                last_state_mtime = mtime
                if not first:
                    st = load_state(args.state)
                    change = st.get("change") or "(none)"
                    print(
                        p.system(
                            time.strftime("%H:%M:%S"),
                            "status",
                            f"change={change} loop {st.get('loop', 0)}/{st.get('max_loops', 5)} "
                            f"status={st.get('status', '?')}",
                        ),
                        flush=True,
                    )
        except OSError:
            pass

        time.sleep(args.poll)

    if fh is not None:
        fh.close()
    print(p.system(time.strftime("%H:%M:%S"), "monitor", "stopped"), flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)