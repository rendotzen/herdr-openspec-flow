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
  flow-monitor.py [--log PATH] [--state PATH] [--grouped] [--once] [--no-color]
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
    "2": "Stage-Gated",
    "3": "Hybrid Approval Gate",
    "autonomous": "Fully Autonomous",
    "manual": "Step-by-Step Manual",
    "stage-gated": "Stage-Gated",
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

        pair = f"{ok} (Orchestrator) \u2500\u2500> {ik} (Implementer){impl_tag(impl)}"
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

def impl_tag(impl: dict) -> str:
    # Compact suffix for the implementer column: what model it runs, or that it
    # is deferred (auto model mode starts it only once a proposal exists).
    if not isinstance(impl, dict):
        return ""
    if impl.get("model_mode") == "auto":
        if impl.get("started") is False:
            return " \u00b7 deferred"
        tier = str(impl.get("tier") or "")
        model = str(impl.get("model") or "")
        if tier:
            return f" \u00b7 {tier} {model}" if model else f" \u00b7 {tier}"
    return ""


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


# ------------------------------------------------------------------ sectioned

BOX_V = "\u2502"          # vertical
BOX_C = "\u253c"          # crossing, where a handoff arrow crosses the divider
ARROW_R = "\u25b6"        # points at the implementer
ARROW_L = "\u25c0"        # points at the orchestrator
DASH = "\u2500"


class Sectioned:
    """Twin-column live view with directional handoff arrows.

    Rows stay in one merged chronological list, so a handoff arrow lands at the
    right moment in time and the cause of a retry stays visible right next to
    the event that caused it.

        | ORCHESTRATOR (agy)        | IMPLEMENTER (opencode)      |
        | [17:33:12] proposal   ... |                             |
        | [17:34:05] loop #1 ───────┼────> IMPLEMENTER  handoff    |
        |                           | [17:38:20] progress 1.1 done|
        | [17:38:44] <---- IMPL─────┼── completed                 |

    Because it redraws in place it needs a terminal; when stdout is not a TTY
    (logs, pipes, --once) it degrades to append-only tagged lines so no ANSI
    escapes leak into a file.
    """

    def __init__(self, p: "Painter") -> None:
        self.p = p
        self.rows: list[dict] = []
        self.prev_lines = 0
        self.tty = sys.stdout.isatty()

    # ---- classification -------------------------------------------------

    @staticmethod
    def _row(ev: dict) -> dict:
        d = str(ev.get("direction") or "system")
        label = str(ev.get("label") or "")
        msg = str(ev.get("message") or "")
        ts = str(ev.get("ts") or time.strftime("%H:%M:%S"))
        handoff = ev.get("handoff")
        if handoff is None:
            # Logs written before the flag existed: a "loop #N" line is a handoff.
            handoff = label.startswith("loop #")

        if d == "gate":
            return {"kind": "full", "who": "USER GATE", "ts": ts, "label": label, "message": msg}
        if d == "system":
            return {"kind": "full", "who": "SYSTEM", "ts": ts, "label": label, "message": msg}
        if handoff:
            return {"kind": "conn", "arrow": "out" if d == "out" else "in",
                    "ts": ts, "label": label, "message": msg}
        kind = "right" if d == "in" else "left"
        return {"kind": kind, "ts": ts, "label": label, "message": msg}

    def add(self, ev: dict) -> None:
        row = self._row(ev)
        self.rows.append(row)
        if not self.tty:      # append-only degradation
            if row["kind"] == "conn":
                tag = "HANDOFF \u2192" if row["arrow"] == "out" else "HANDOFF \u2190"
                print(f"[{row['ts']}] {tag}  {row['label']}: {row['message']}", flush=True)
            elif row["kind"] == "full":
                print(f"[{row['ts']}] {row['who']}: {row['message']}", flush=True)
            else:
                who = "IMPL" if row["kind"] == "right" else "ORCH"
                print(f"[{row['ts']}] [{who}] {row['label']}: {row['message']}", flush=True)

    # ---- rendering ------------------------------------------------------

    @staticmethod
    def _clip(s: str, n: int) -> str:
        s = "" if s is None else str(s)
        return s if len(s) <= n else s[: max(0, n - 1)] + "\u2026"

    def _frame(self, state: dict) -> list[str]:
        # Reserve one row and one column. Writing the very last column makes a
        # terminal wrap, and filling the last row makes it scroll; either one
        # shifts the cursor out from under the next in-place redraw and leaves
        # stale borders on screen.
        try:
            term = os.get_terminal_size(sys.stdout.fileno())
            cols, height = term.columns, term.lines
        except OSError:
            cols = int(os.environ.get("COLUMNS") or 0)
            height = int(os.environ.get("LINES") or 24)
        w = self.p.width
        if cols > 1:
            # cols-1 must win over the minimum width, otherwise the box touches
            # the last column and every redraw wraps.
            w = min(self.p.width, cols - 1)
        w = max(24, w)
        inner = max(24, w - 4)
        # Derive the two fields from the one available width so left_w + right_w
        # is always exactly w-5; per-field minimums would break the box width.
        avail = w - 5
        left_w = max(4, avail // 2)
        right_w = max(4, avail - left_w)
        visible = max(3, height - 6)

        def full(text: str) -> str:
            return BOX_V + " " + self._clip(text, inner).ljust(inner) + " " + BOX_V

        def pair(lf: str, rt: str, sep: str = BOX_V) -> str:
            # 1 + 1 + left_w + 1 + right_w + 1 + 1 == w, since left_w + right_w == w - 5
            return (BOX_V + " " + self._clip(lf, left_w).ljust(left_w) + sep
                    + self._clip(rt, right_w).ljust(right_w) + " " + BOX_V)

        out = ["\u250c" + DASH * (w - 2) + "\u2510"]
        change = state.get("change") or "(no change yet)"
        title = (f"OPENSPEC FLOW  {change}   loop {state.get('loop', 0)}/{state.get('max_loops', 5)}"
                 f"   {state.get('status') or '?'}")
        out.append(full(title))

        ok = state.get("orchestrator", {}).get("kind") or "?"
        impl_state = state.get("implementer", {})
        ik = impl_state.get("kind") or "?"
        out.append(pair(f"ORCHESTRATOR ({ok})", f"IMPLEMENTER ({ik}{impl_tag(impl_state)})"))

        rows = self.rows[-visible:]
        for r in rows:
            if r["kind"] == "full":
                out.append(full(f"[{r['ts']}] {r['who']} \u00b7 {r['message']}"))
            elif r["kind"] == "conn":
                if r["arrow"] == "out":
                    pfx = f"[{r['ts']}] {r['label']} "
                    lf = pfx + DASH * max(0, left_w - len(pfx))
                    rt = f"{DASH * 4}{ARROW_R} IMPLEMENTER  {r['message']}"
                else:
                    pfx = f"[{r['ts']}] {ARROW_L} "
                    lf = pfx + DASH * max(0, left_w - len(pfx))
                    rt = f"{DASH * 3} IMPLEMENTER  {r['label']}: {r['message']}"
                out.append(pair(lf, rt, BOX_C))
            else:
                body = f"[{r['ts']}] {r['label']:<12} {r['message']}"
                out.append(pair(body if r["kind"] == "left" else "",
                                body if r["kind"] == "right" else ""))

        # pad so the box keeps a stable height while it fills up
        for _ in range(max(0, visible - len(rows))):
            out.append(pair("", ""))

        # Footer: the newest event at full width. The columns are only half the
        # pane each, so this is where a long message stays readable.
        if self.rows:
            last = self.rows[-1]
            if last["kind"] == "conn":
                flow = ("ORCHESTRATOR \u2500\u2500\u25b6 IMPLEMENTER" if last["arrow"] == "out"
                        else "ORCHESTRATOR \u25c0\u2500\u2500 IMPLEMENTER")
                text = f"\u25b6 {flow}   {last['label']}: {last['message']}"
            elif last["kind"] == "full":
                text = f"\u25b6 {last['who']}   {last['message']}"
            else:
                who = "IMPLEMENTER" if last["kind"] == "right" else "ORCHESTRATOR"
                text = f"\u25b6 {who}   {last['label']}: {last['message']}"
        else:
            text = "\u25b6 waiting for events\u2026"
        out.append(full(text))

        out.append("\u2514" + DASH * (w - 2) + "\u2518")
        return out

    def draw(self, state: dict) -> None:
        if not self.tty:
            return                      # already appended incrementally
        frame = self._frame(state)
        if self.prev_lines:
            # No trailing newline below, so the cursor sits on the last frame
            # row: step back one fewer than the line count to reach the first.
            sys.stdout.write(f"\x1b[{self.prev_lines - 1}A")
        sys.stdout.write("\x1b[J")
        # Defensive: never emit a character in the final column, whatever the
        # frame computed, because that alone triggers a wrapping scroll.
        try:
            limit = os.get_terminal_size(sys.stdout.fileno()).columns - 1
        except OSError:
            limit = 0
        lines = [x[:limit] for x in frame] if limit > 0 else frame
        sys.stdout.write("\n".join(lines))
        sys.stdout.flush()
        self.prev_lines = len(lines)


def run_grouped(args, p: "Painter") -> int:
    """Replay the log into the twin-column view, then follow it."""
    sec = Sectioned(p)
    stop = {"flag": False}

    def _sig(_s, _f):
        stop["flag"] = True

    signal.signal(signal.SIGINT, _sig)
    signal.signal(signal.SIGTERM, _sig)

    fh = None
    try:
        fh = open(args.log, "r", encoding="utf-8", errors="replace")
    except OSError:
        fh = None

    if fh is not None:
        for raw in fh:
            line = raw.strip()
            if not line:
                continue
            try:
                sec.add(json.loads(line))
            except ValueError:
                sec.add({"direction": "system", "label": "raw", "message": line})
        sec.draw(load_state(args.state))
        if args.once:
            if not sec.tty:
                sec.draw(load_state(args.state))
            fh.close()
            return 0

    if args.once:
        if not sec.tty:
            print(p.system(time.strftime("%H:%M:%S"), "waiting", f"no log at {args.log}"), flush=True)
        else:
            sec.draw(load_state(args.state))
        return 0

    try:
        last_state = os.stat(args.state).st_mtime
    except OSError:
        last_state = 0.0
    last_size = None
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
                    sec.add(json.loads(line))
                except ValueError:
                    sec.add({"direction": "system", "label": "raw", "message": line})
                sec.draw(load_state(args.state))
            continue

        dirty = False
        try:
            mtime = os.stat(args.state).st_mtime
            if mtime > last_state and last_state != 0.0:
                dirty = True
            last_state = mtime
        except OSError:
            pass

        # Re-render on resize so the box keeps fitting the pane.
        try:
            size = os.get_terminal_size(sys.stdout.fileno())
            if last_size and size != last_size and not args.width:
                p.width = max(48, size.columns)
                dirty = True
            last_size = size
        except OSError:
            pass

        if dirty:
            sec.draw(load_state(args.state))
        time.sleep(args.poll)

    if fh is not None:
        fh.close()
    return 0


# ---------------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description="OpenSpec flow ASCII monitor")
    ap.add_argument("--log", default=os.environ.get("OPENSPEC_FLOW_LOG", ".herdr/openspec-flow.log"))
    ap.add_argument("--state", default=os.environ.get("OPENSPEC_FLOW_STATE", ".herdr/openspec-flow.json"))
    ap.add_argument("--once", action="store_true", help="replay the log and exit")
    ap.add_argument("--grouped", action="store_true",
                    help="twin-column view: orchestrator | implementer, with directional handoff arrows")
    ap.add_argument("--no-color", action="store_true")
    ap.add_argument("--no-header", action="store_true")
    ap.add_argument("--width", type=int, default=0)
    ap.add_argument("--poll", type=float, default=0.5, help="poll interval in seconds")
    args = ap.parse_args()

    color = (not args.no_color) and sys.stdout.isatty()
    width = args.width or term_width()
    p = Painter(width, color)

    if args.grouped:
        return run_grouped(args, p)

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
