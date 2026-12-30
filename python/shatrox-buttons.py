#!/usr/bin/env python3
"""
Shatrox Button Monitor Service
Monitors 8 GPIO buttons and triggers LLM queries with TTS responses
"""

import gpiod
from gpiod.line import Direction, Bias, Edge
from gpiod import EdgeEvent
import time
import json
import subprocess
import sys
import threading
import socket
import robot_ipc

# ---------------------------------------------------------
# Updated GPIO mapping from user
# ---------------------------------------------------------
# Button to GPIO mapping
BUTTON_MAP = {
    5:  "K1",
    6:  "K2",
    13: "K3",
    19: "K4",
    26: "K8"
}

# Button to question mapping (K1, K2, K4, K8 use special actions)
# Button to question mapping (K1, K2, K4, K8 use special actions)
BUTTON_QUESTIONS = {
    "K1": "Voice Chat (Hold to Speak)",
    "K2": None,
    "K3": "Camera Vision",
    "K4": None,  # Fun sound button
    "K8": None,
}

INPUT_PINS = list(BUTTON_MAP.keys())
CHIP_PATH = "/dev/gpiochip4"  # RPi 5 on Raspberry Pi OS uses gpiochip4
DEBOUNCE_MS = 50  # 50ms is sufficient for mechanical bounce, 200ms is too long for quick clicks
DISPLAY_LOG = robot_ipc.DISPLAY_LOG
DISPLAY_STATE_FILE = robot_ipc.STATE_FILE
AI_CHATBOT_SOCKET = robot_ipc.CHATBOT_SOCKET
MOTOR_CONTROL_SOCKET = robot_ipc.MOTOR_SOCKET

last_press_time = {}
k1_is_recording = False
k1_recording_start_time = None  # Monotonic timestamp when K1 recording started
K1_RECORDING_TIMEOUT = 15  # Seconds - force stop if stuck
K1_STOP_COOLDOWN = 1.5  # Seconds - ignore K1 press bounce right after emergency stop
k1_stop_lockout_until = 0.0
k1_lock = threading.Lock()
k8_shutdown_lock = threading.Lock()
k8_shutdown_started = False
speak_lock = threading.Lock()

# Track which buttons have active threads running
# Only track K1 (long-running LLM task)
# K2/K3/K4 are fire-and-forget TTS, K8 is shutdown
active_threads = {
    "K1": False,
}


def display_print(msg, end='\n'):
    """Print to stdout and to QML display log"""
    print(msg, end=end, flush=True)
    try:
        with open(DISPLAY_LOG, 'a') as f:
            f.write(msg + end)
            f.flush()
    except Exception as e:
        print(f"Warning: Could not write to display log: {e}", file=sys.stderr)


def write_display_state(state, text="", question="", answer="", respect_chatbot=False):
    """Atomically update QML display state file via shared robot_ipc and return timestamp."""
    try:
        return robot_ipc.update_display_state(
            state=state,
            text=text,
            question=question,
            answer=answer,
            owner="buttons",
            respect_active_owners=("chatbot",) if respect_chatbot else None,
            state_file=DISPLAY_STATE_FILE,
        )
    except Exception as e:
        print(f"Warning: Could not write display state: {e}", file=sys.stderr)
        return None


def restore_idle_if_owner(owner_ts):
    """Return display to wake_listening only if no newer state took over."""
    try:
        robot_ipc.restore_idle_if_owner(
            owner_ts,
            owner="buttons",
            idle_state="wake_listening",
            state_file=DISPLAY_STATE_FILE,
        )
    except Exception:
        pass


def speak_with_display(spoken_text, display_text=None, question="", state="speaking", restore_idle=True):
    """Speak text via Piper while updating the QML robot face state."""
    shown = display_text if display_text is not None else spoken_text
    with speak_lock:
        # Shutdown always takes priority; K2/K4 avoid clobbering active AI speech
        respect_chatbot = (state != "shutdown")
        owner_ts = write_display_state(
            state,
            text=shown,
            question=question,
            answer=shown,
            respect_chatbot=respect_chatbot,
        )
        try:
            subprocess.run(["speak", spoken_text], timeout=30)
        except Exception as e:
            display_print(f"[SPEAK] TTS failed: {e}")
        finally:
            if restore_idle and owner_ts is not None:
                restore_idle_if_owner(owner_ts)


def send_ai_command(command):
    """Send command to AI chatbot socket"""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(2.0)
            sock.connect(AI_CHATBOT_SOCKET)
            sock.sendall(command.encode('utf-8'))
            return sock.recv(1024).decode('utf-8')
    except Exception as e:
        display_print(f"[AI] Error communicating with chatbot: {e}")
        return None


def send_motor_stop():
    """Send direct emergency stop to the motor controller before shutdown."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(1.5)
            sock.connect(MOTOR_CONTROL_SOCKET)
            sock.sendall(json.dumps({"action": "stop"}).encode('utf-8'))
            return sock.recv(1024).decode('utf-8')
    except Exception as e:
        display_print(f"[MOTOR] Stop before shutdown failed: {e}")
        return None



def _handle_button_press_impl(button_name, event_type):
    """Implementation of button press handling (runs in thread)"""
    global k1_is_recording, k1_recording_start_time, k1_stop_lockout_until, k8_shutdown_started

    try:
        # ----------------------------------------------
        # K1: VOICE CHAT (HOLD TO TALK)
        # ----------------------------------------------
        if button_name == "K1":
            with k1_lock:
                if event_type == EdgeEvent.Type.FALLING_EDGE:  # Press
                    if not k1_is_recording and time.monotonic() < k1_stop_lockout_until:
                        display_print("[K1] Ignoring press during post-stop cooldown")
                        return
                    # Check for stuck recording (timeout recovery)
                    if k1_is_recording and k1_recording_start_time is not None:
                        elapsed = time.monotonic() - k1_recording_start_time
                        if elapsed > K1_RECORDING_TIMEOUT:
                            display_print(f"[K1] Recording timeout ({elapsed:.1f}s) - forcing stop")
                            send_ai_command("STOP_RECORDING")
                            k1_is_recording = False
                            k1_recording_start_time = None

                    if not k1_is_recording:
                        # Start recording, unless chatbot reports emergency stop or error
                        display_print("[K1] Starting voice recording (hold to speak)...")
                        response = send_ai_command("START_RECORDING")
                        reply = str(response or "").strip()
                        if reply == "STOPPED":
                            display_print("[K1] Emergency stop triggered while moving")
                            k1_is_recording = False
                            k1_recording_start_time = None
                            k1_stop_lockout_until = time.monotonic() + K1_STOP_COOLDOWN
                        elif reply == "OK":
                            k1_is_recording = True
                            k1_recording_start_time = time.monotonic()
                        else:
                            display_print(f"[K1] Start recording did not succeed ({reply or 'no response'})")
                            k1_is_recording = False
                            k1_recording_start_time = None
                    else:
                        # TOGGLE FALLBACK: If already recording, stop it
                        # This handles cases where release event wasn't detected
                        display_print("[K1] Stopping recording (toggle fallback)...")
                        send_ai_command("STOP_RECORDING")
                        k1_is_recording = False
                        k1_recording_start_time = None

                elif event_type == EdgeEvent.Type.RISING_EDGE:  # Release
                    if k1_is_recording:
                        display_print("[K1] Stopping voice recording...")
                        send_ai_command("STOP_RECORDING")
                        k1_is_recording = False
                        k1_recording_start_time = None
            return

        # ----------------------------------------------
        # IGNORE RELEASE EVENTS FOR OTHER BUTTONS
        # ----------------------------------------------
        if event_type == EdgeEvent.Type.RISING_EDGE: # Release
            return

        # ----------------------------------------------
        # K3: CAMERA VISION (PRESS)
        # ----------------------------------------------
        if button_name == "K3":
            display_print("[K3] Camera vision - capturing image...")
            send_ai_command("CAMERA_CAPTURE")
            return

        # ----------------------------------------------
        # K8: SHUTDOWN
        # ----------------------------------------------
        if button_name == "K8":
            with k8_shutdown_lock:
                if k8_shutdown_started:
                    display_print("[K8] Shutdown already in progress")
                    return
                k8_shutdown_started = True
            display_print("[K8] System shutdown initiated...")
            send_ai_command("POWER_PREP")
            send_motor_stop()
            speak_with_display(
                "System is shutting down in 3 2 1",
                display_text="System shutting down in 3, 2, 1...",
                question="System",
                state="shutdown",
                restore_idle=False,
            )
            display_print("[K8] Shutting down now...")
            subprocess.run(["shutdown", "-h", "now"])
            return

        # ----------------------------------------------
        # K4: FUN SOUND
        # ----------------------------------------------
        if button_name == "K4":
            display_print("[K4] Playing fun sound...")
            speak_with_display(
                "zoozoo haii yaii yaii",
                display_text="Zoozoo haii yaii yaii!",
                state="happy_speaking",
            )
            return

        # ----------------------------------------------
        # K2: GREETING
        # ----------------------------------------------
        if button_name == "K2":
            display_print("[K2] Speaking greeting message...")
            speak_with_display(
                "Hi, I'm Jarvis, an AI-powered robot here to answer your questions",
            )
            return

    finally:
        # Always mark button as inactive when thread completes
        if button_name in active_threads:
            active_threads[button_name] = False


def handle_button_press(button_name, event_type):
    """Handle a button press event by launching it in a separate thread"""
    
    # Mark this button as active (before starting thread)
    if button_name in active_threads:
        active_threads[button_name] = True
    
    # Run the button handler in a daemon thread so main loop stays responsive
    thread = threading.Thread(
        target=_handle_button_press_impl,
        args=(button_name, event_type),
        daemon=True,
        name=f"Button-{button_name}"
    )
    thread.start()


def run():
    """Main service loop"""

    line_settings = gpiod.LineSettings(
        direction=Direction.INPUT,
        bias=Bias.PULL_UP,
        edge_detection=Edge.BOTH
    )

    try:
        with gpiod.request_lines(
            CHIP_PATH,
            consumer="shatrox-buttons",
            config={tuple(INPUT_PINS): line_settings}
        ) as request:

            display_print("╔═══════════════════════════════════════════════════════════╗")
            display_print("║        Shatrox Button Service Active                      ║")
            display_print(f"║        Monitoring: {', '.join(BUTTON_MAP.values())}                            ║")
            display_print("╚═══════════════════════════════════════════════════════════╝")
            display_print("")

            while True:

                if request.wait_edge_events(timeout=None):
                    events = request.read_edge_events()

                    # Debounce each button independently using monotonic time
                    for event in events:
                        gpio_pin = event.line_offset
                        button_name = BUTTON_MAP.get(gpio_pin, "Unknown")
                        if button_name == "Unknown":
                            continue
                        event_type = event.event_type  # 1=Rising(Release), 2=Falling(Press)

                        now_ms = time.monotonic() * 1000.0
                        prev_ms = last_press_time.get(button_name)

                        # Debounce check (immune to wall-clock NTP steps)
                        if prev_ms is not None and (now_ms - prev_ms) < DEBOUNCE_MS:
                            continue

                        last_press_time[button_name] = now_ms
                        handle_button_press(button_name, event_type)

    except OSError as e:
        display_print(f"GPIO Error: {e}")
        sys.exit(1)

    except KeyboardInterrupt:
        display_print("\n\n╔═══════════════════════════════════════════════════════════╗")
        display_print("║        Shatrox Button Service Stopped                     ║")
        display_print("╚═══════════════════════════════════════════════════════════╝")
        sys.exit(0)


if __name__ == "__main__":
    run()