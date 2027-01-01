#!/usr/bin/env python3
"""
System Tools for AI Chatbot
Defines functions that the AI can call to control the system
"""

import subprocess
import datetime
import json
import re
import socket
import os
import time
import threading
from contextlib import nullcontext
import robot_ipc

try:
    from camera_lease import camera_capture_slot
except ImportError:
    camera_capture_slot = None

try:
    import camera_hub
except ImportError:
    camera_hub = None

try:
    import system_diagnostics
except ImportError:
    system_diagnostics = None

try:
    import web_search
except ImportError:
    web_search = None

try:
    import repeat_command
except ImportError:
    repeat_command = None

try:
    import fast_vision
except ImportError:
    fast_vision = None

try:
    import world_state
except ImportError:
    world_state = None

_FAST_DETECTOR_LOCK = threading.Lock()
_FAST_DETECTOR_INSTANCE = None

# Motor control socket path
MOTOR_SOCKET = robot_ipc.MOTOR_SOCKET

# Vision-navigation reliability / speed defaults
_VISION_CAPTURE_ERROR_LIMIT = 2
_VISION_MODEL_ERROR_LIMIT = 2
_VISION_CAPTURE_FAILURE_MESSAGE = "Camera capture failed."
_VISION_QUERY_MAX_TOKENS = 8
_VISION_QUERY_TEMPERATURE = 0.0
_MOTION_POLL_INTERVAL_S = 0.05
_VISION_SETTLE_SECONDS = 0.05
_VISION_MOTION_TIMEOUT_S = 5.0

_VOLUME_UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19,
}
_VOLUME_TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
_VOLUME_FILLERS = frozenset({
    "to", "too", "at", "for", "the", "a", "an", "on", "percent",
    "percentage", "sound", "speaker", "please", "now", "volume",
})
_VOLUME_RELATIVE_TOKENS = frozenset({
    "up", "down", "higher", "lower", "louder", "quieter", "softer",
    "increase", "decrease", "raise", "more", "less", "by",
})
_COMMAND_NEGATION_RE = re.compile(
    r"^(?:(?:hey|ok|okay|hi)\s+jarvis[\s,]+|jarvis[\s,]+)?(?:please\s+)?"
    r"(?:do\s+not|don't|dont|never|please\s+do\s+not|please\s+don't)\b"
)


def parse_volume_percentage(text):
    """Parse an absolute spoken volume percentage (digits/number words) or None.

    Handles ASR-tolerant forms such as "volume to forty percent",
    "sit volume to forty percent", "set volume too fifty", "mute the volume",
    "volume max", and "volume 40".
    Relative commands ("turn volume up", "turn volume up 10 percent") return
    None so the scoped LLM tool path can handle them instead of dropping to 10%.
    """
    raw = (text or "").lower().replace("%", " percent ")
    raw = re.sub(r"[^a-z0-9\s]", " ", raw)
    tokens = re.findall(r"[a-z]+|\d+", raw)
    if not tokens:
        return None
    if any(token in _VOLUME_RELATIVE_TOKENS for token in tokens):
        return None
    if any(token in ("mute", "silence") for token in tokens):
        if "volume" in tokens or "speaker" in tokens or "sound" in tokens or "audio" in tokens or len(tokens) <= 2:
            return 0
    if "volume" not in tokens:
        return None
    if any(token in ("max", "maximum", "full") for token in tokens):
        return 100
    if any(token in ("min", "minimum") for token in tokens):
        return 0
    tail = tokens[tokens.index("volume") + 1:]
    value = 0
    seen = False
    for token in tail:
        if token in _VOLUME_FILLERS:
            continue
        if token.isdigit():
            return max(0, min(100, int(token)))
        if token in _VOLUME_UNITS:
            value += _VOLUME_UNITS[token]
            seen = True
            continue
        if token in _VOLUME_TENS:
            value += _VOLUME_TENS[token]
            seen = True
            continue
        if token == "hundred":
            value = (value or 1) * 100
            seen = True
            continue
        if seen:
            break
        return None
    if not seen:
        return None
    return max(0, min(100, value))


def run_system_diagnostics(text, config=None):
    """Run Pulse deterministic diagnostics for text (None when unavailable)."""
    if system_diagnostics is None:
        return None
    return system_diagnostics.run_command(text, config=config)


def diagnostic_miss_hint(text):
    """Return a privacy-safe miss hint for telemetry (None when unavailable)."""
    if system_diagnostics is None:
        return None
    return system_diagnostics.diagnostic_miss_hint(text)


def get_system_status(checks=None, config=None, full_test=False):
    """Structured tool-ready Pulse entry point (deterministic, no LLM)."""
    if system_diagnostics is None:
        return None
    return system_diagnostics.get_system_status(
        checks=checks, config=config, full_test=full_test
    )


def detect_command_category(
    text,
    diagnostics_enabled=True,
    diagnostics_config=None,
    web_search_enabled=False,
    web_search_config=None,
    repeat_command_enabled=False,
    repeat_command_config=None,
):
    """
    STAGE 1: Detect if user input is a command CATEGORY (loose matching).
    Returns command category name or None.
    
    This uses loose patterns - just detects the command type, not details.
    AI will parse the actual values in Stage 2.
    """
    # Repeat-after-me must win over every other category so payload words like
    # "stop moving" or "take a picture" are echoed, never executed.
    if repeat_command_enabled and repeat_command is not None:
        if repeat_command.parse_repeat_command(text, config=repeat_command_config) is not None:
            return 'REPEAT_COMMAND'

    text_lower = text.lower().strip()
    if not text_lower:
        return None

    # Shared negation guard: never execute action/motor/shutdown commands when
    # explicitly negated ("don't shut down", "do not explore", "never move").
    if _COMMAND_NEGATION_RE.match(text_lower):
        return None

    # Explicit web-search requests ("search the web for ...", "google ...",
    # "look up ...", "where did you find that") must win before action regexes
    # so "search the web for Mars exploration" or "search the web for what time
    # the store opens" never triggers MOTOR_EXPLORE or TIME_COMMAND.
    parsed_web_query = None
    if web_search_enabled and web_search is not None:
        parsed_web_query = web_search.parse_search_query(text, config=web_search_config)
        if parsed_web_query is not None and parsed_web_query.trigger in ("explicit", "source_followup"):
            return 'WEB_SEARCH'

    # Strip optional wake-word prefix for command anchoring checks
    cmd_text = re.sub(
        r"^(?:(?:hey|ok|okay|hi)\s+jarvis|jarvis)[\s,]+",
        "",
        text_lower,
    ).strip()

    # Volume control - action verb + "volume", mute/max/louder/quieter forms,
    # plus ASR-tolerant forms where "set" was dropped/misheard.
    if (
        re.search(
            r'\b(?:set|sit|said|change|adjust|make|turn|increase|decrease|raise|lower|put|mute|silence)'
            r'\s+(?:the\s+)?volume\b',
            cmd_text,
        )
        or re.search(r'^(?:please\s+)?(?:the\s+)?volume\s+(?:to|at|too|for)\b', cmd_text)
        or re.search(r'^(?:please\s+)?(?:the\s+)?volume\s+(?:up|down|higher|lower|louder|quieter|softer|max|maximum|full|min|minimum|mute)\b', cmd_text)
        or re.search(r'^(?:please\s+)?(?:max|maximum|full|min|minimum)\s+volume\b', cmd_text)
        or re.search(r'^(?:please\s+)?(?:mute|silence)(?:\s+(?:the\s+)?(?:speaker|sound|audio|volume))?[.!?]*$', cmd_text)
        or re.search(r'\b(?:make\s+it|a\s+little|a\s+bit|turn\s+(?:it|the\s+sound|the\s+speaker))\s+(?:louder|quieter|softer|up|down)\b', cmd_text)
        or re.search(r'^(?:please\s+)?(?:louder|quieter|softer)(?:\s+please)?[.!?]*$', cmd_text)
        or re.search(r'^(?:please\s+)?(?:the\s+)?volume\s+\d{1,3}\b', cmd_text)
        or re.search(
            r'^(?:please\s+)?(?:the\s+)?volume\s+(?:zero|one|two|three|four|five|six|seven|'
            r'eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|'
            r'seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|'
            r'seventy|eighty|ninety|hundred)\b',
            cmd_text,
        )
    ):
        return 'VOLUME_COMMAND'

    # Time query - anchored to current-time questions so phrases like
    # "what time does the store open" or "uptime" stay out of TIME_COMMAND.
    if re.search(
        r'^(?:please\s+)?(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?'
        r'(?:what(?:\'s|\s+is)\s+(?:the\s+)?(?:current\s+)?time|'
        r'what\s+time\s+is\s+it|'
        r'tell\s+me\s+(?:the\s+)?(?:current\s+)?time)'
        r'(?:\s+(?:right\s+now|now|please))*[.!?]*$',
        cmd_text,
    ):
        return 'TIME_COMMAND'

    # Date query - anchored to current-date/day questions so phrases like
    # "what date does the store open" or "weather today" stay out of DATE_COMMAND.
    if re.search(
        r'^(?:please\s+)?(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?'
        r'(?:what(?:\'s|\s+is)\s+(?:the\s+)?(?:current\s+|today(?:\'s)?\s+)?(?:date|day)|'
        r'what\s+(?:date|day)\s+is\s+(?:it|today)|'
        r'tell\s+me\s+(?:the\s+)?(?:current\s+|today(?:\'s)?\s+)?(?:date|day))'
        r'(?:\s+(?:today|is\s+it|right\s+now|now|please))*[.!?]*$',
        cmd_text,
    ):
        return 'DATE_COMMAND'

    # Camera/picture - explicit capture verbs or current-view visual queries
    # (avoids hijacking general chat like "what do you see in this city").
    if re.search(
        r'\b(?:take|capture|use)\s+(?:a\s+)?(?:picture|photo|image|camera)\b|'
        r'^(?:please\s+)?(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?'
        r'(?:what\s+(?:do|can)\s+you\s+see|describe\s+what\s+you\s+see|show\s+me\s+what\s+you\s+see)'
        r'(?:\s+(?:right\s+now|now|here|there|in\s+front\s+of\s+you|please))*[.!?]*$',
        cmd_text,
    ):
        return 'CAMERA_COMMAND'

    # MOTOR STOP - check BEFORE shutdown and explore to prevent "stop" or
    # "cancel exploring" from matching SHUTDOWN_COMMAND or MOTOR_EXPLORE.
    if re.search(
        r'^(?:please\s+)?(?:stop|halt|freeze)(?:\s+now)?[.!?]*$|'
        r'\bstop\s+(?:moving|motors?|driving|it|searching|looking|following|coming|exploring|exploration|navigation)\b|'
        r'\b(?:motors?|robot)\s+stop\b|'
        r'\bcancel\s+(?:search|searching|navigation|following|exploring|exploration)\b',
        cmd_text,
    ):
        return 'MOTOR_STOP'

    # Shutdown - explicit shutdown/power off commands (ignore trivia questions
    # like "how do I shut down Linux").
    if (
        not re.match(r'^(?:what|why|how|when|where|who|explain|tell\s+me\s+about)\b', cmd_text)
        and re.search(
            r'\bshut\s*down\b|\bpower\s+off\b|\bturn\s+off\s+(?:the\s+)?(?:system|robot|everything)\b',
            cmd_text,
        )
    ):
        return 'SHUTDOWN_COMMAND'

    # ==========================================================================
    # MOTOR CONTROL COMMANDS
    # ==========================================================================

    # Move forward - "go forward", "move forward", "drive forward", "forward"
    if re.search(r'\b(?:go|move|drive|walk|run)\s+forward\b|^(?:please\s+)?forward(?:\s+now)?[.!?]*$|\b(?:move|go)\s+ahead\b', cmd_text):
        return 'MOTOR_FORWARD'

    # Move backward - anchored so "what is reverse osmosis" stays regular chat
    if re.search(
        r'\b(?:go|move|drive|step)\s+back(?:ward)?s?\b|'
        r'^(?:please\s+)?(?:reverse|back\s*up)(?:\s+(?:now|please|slowly|fast|a\s+bit|a\s+little|\d+(?:\.\d+)?\s*(?:seconds?|secs?|s)?))?[.!?]*$',
        cmd_text,
    ):
        return 'MOTOR_BACKWARD'

    # Turn left - "turn left", "go left", "rotate left"
    if re.search(r'\b(?:turn|go|rotate|spin)\s+left\b|\bleft\s+turn\b', cmd_text):
        return 'MOTOR_LEFT'

    # Turn right - "turn right", "go right", "rotate right"
    if re.search(r'\b(?:turn|go|rotate|spin)\s+right\b|\bright\s+turn\b', cmd_text):
        return 'MOTOR_RIGHT'

    # Explore mode - anchored so "tell me about space exploration" stays chat.
    # Accept common ASR misrecognition "explode" for the short standalone command.
    if re.search(
        r'^(?:please\s+)?(?:explore(?:\s+(?:the\s+room|around|now|here))?|'
        r'explode(?:\s+now)?|exploration(?:\s+mode)?|roam(?:\s+around)?|'
        r'wander(?:\s+around)?|autonomous(?:\s+mode)?|auto\s*pilot(?:\s+mode)?)[.!?]*$|'
        r'^(?:please\s+)?(?:start|go|begin|enter|enable|activate|turn\s+on)\s+'
        r'(?:explor\w*|explod\w*|roam\w*|wander\w*|autonomous(?:\s+mode)?|auto\s*pilot)\b',
        cmd_text,
    ):
        return 'MOTOR_EXPLORE'

    # Distance query - ultrasonic obstacle/wall distance (avoid "how far is Mars")
    if re.search(
        r'\b(?:how\s+far(?:\s+(?:away\s+)?(?:is|are)\s+(?:the\s+)?(?:wall|obstacle|object|table|chair|door|it|that|this|anything|something|in\s+front)\b|\s+away[.!?]*$|[.!?]*$)|'
        r'what(?:\'s|\s+is)\s+(?:the\s+)?(?:obstacle\s+)?distance\b|'
        r'(?:check|measure)\s+(?:the\s+)?distance\b|'
        r'obstacle\s+distance\b|distance\s+(?:to|from)\s+(?:the\s+)?(?:obstacle|wall|object|front)\b)',
        cmd_text,
    ):
        return 'DISTANCE_QUERY'

    # Phase 3: high-precision current-info question hints (checked before
    # VISION_SEARCH so "what is the latest news" is not mistaken for an object search).
    if parsed_web_query is not None:
        return 'WEB_SEARCH'

    # ==========================================================================
    # VISION-BASED COMMANDS (uses camera + vision model)
    # ==========================================================================
    
    # Search for physical object nearby (avoid hijacking general knowledge like "where is Paris")
    # Matches:
    #   - "find my phone", "locate my keys", "where is my cup", "where's my bottle"
    #   - "look for the cat", "look around for a chair", "search for my keys", "scan for a cup"
    #   - "find the red ball", "find a cup" (excluding abstract/trivia phrases like "find the capital of...")
    #   - "where is the cat in this room" / "around here" / "nearby"
    if (
        re.search(r'(?:search\s+(?:the\s+room\s+)?for|look\s+(?:around\s+)?for|scan\s+for)\s+(?:my\s+|the\s+|a\s+|an\s+)?\w+', text_lower)
        or re.search(r'(?:find|locate|where(?:\'s|\s+is|\s+are))\s+my\s+\w+', text_lower)
        or re.search(r'where(?:\'s|\s+is|\s+are)\s+(?:the|a|an)\s+\w+(?:\s+\w+){0,2}\s+(?:here|around|nearby|in\s+(?:this|the)\s+room)\b', text_lower)
        or (
            re.search(r'(?:find|locate)\s+(?:the|a|an)\s+(?!way\b|out\b|answer\b|meaning\b|definition\b|capital\b|population\b|area\b|sum\b|root\b|square\b|value\b|number\b|recipe\b|joke\b|song\b|movie\b|time\b|date\b)\w+', text_lower)
            and not re.search(r'\bof\b', text_lower)
        )
    ):
        return 'VISION_SEARCH'
    
    # Come here / follow me - "come here", "come to me", "follow me"
    if re.search(r'come\s+(?:here|to\s+me|over)|follow\s+me', text_lower):
        return 'VISION_COME_HERE'

    # Pulse: deterministic read-only self-awareness/system diagnostics.
    # Checked last so explicit action commands keep precedence; Pulse itself
    # guards general-knowledge and negated phrases.
    if diagnostics_enabled and system_diagnostics is not None:
        threshold = (
            system_diagnostics.config_threshold(diagnostics_config)
            if diagnostics_config is not None
            else None
        )
        if system_diagnostics.parse_command(text, threshold=threshold) is not None:
            return 'SYSTEM_DIAGNOSTICS'
    
    return None


PLAYBACK_MIXER_CONTROLS = ("Speaker", "PCM", "Master")
_USB_AUDIO_CARD_RE = re.compile(
    r"card\s+(\d+):[^\n]*(?:USB Audio|USB-Audio|Calisto|Plantronics|Poly|P3200|Jabra|Speakerphone)",
    re.IGNORECASE,
)


def _detect_playback_audio_card():
    """Return ALSA card index string for USB audio / speakerphone, or None for default."""
    try:
        res = subprocess.run(["aplay", "-l"], capture_output=True, text=True, timeout=1.5)
        if res.returncode == 0 and res.stdout:
            m = _USB_AUDIO_CARD_RE.search(res.stdout)
            if m:
                return m.group(1)
    except Exception:
        pass
    return None


def set_volume(percent):
    """Set speaker volume to specified percentage (0-100) across supported ALSA mixers."""
    try:
        # Clamp to valid range
        percent = max(0, min(100, int(percent)))
        card = _detect_playback_audio_card()
        base_cmd = ['amixer', '-c', card] if card is not None else ['amixer']

        last_err = ""
        for control in PLAYBACK_MIXER_CONTROLS:
            cmd = [*base_cmd, 'set', control, f'{percent}%']
            if percent > 0:
                cmd.append('unmute')
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=2,
            )
            if result.returncode == 0:
                return f"Volume set to {percent}%"
            last_err = (result.stderr or result.stdout or "").strip()

        return f"Failed to set volume: {last_err}"
    except Exception as e:
        return f"Error setting volume: {str(e)}"


def take_picture():
    """Trigger camera capture and image description"""
    try:
        # This will be handled by the existing CAMERA_CAPTURE command
        # which already has full implementation in ai-chatbot.py
        return "camera_capture_triggered"
    except Exception as e:
        return f"Error triggering camera: {str(e)}"


def get_current_time():
    """Get current time"""
    try:
        now = datetime.datetime.now()
        time_str = now.strftime("%I:%M %p")  # e.g., "02:30 PM"
        return f"The current time is {time_str}"
    except Exception as e:
        return f"Error getting time: {str(e)}"


def get_current_date():
    """Get current date"""
    try:
        now = datetime.datetime.now()
        date_str = now.strftime("%A, %B %d, %Y")  # e.g., "Wednesday, December 10, 2025"
        return f"Today is {date_str}"
    except Exception as e:
        return f"Error getting date: {str(e)}"


def shutdown_system():
    """Shutdown the system safely"""
    try:
        # Similar to K8 button implementation
        # First speak the warning
        subprocess.run(['speak', 'System is shutting down in 3 2 1'], timeout=10)
        
        # Then actually shutdown
        subprocess.run(['shutdown', '-h', 'now'])
        
        return "Shutting down system"
    except Exception as e:
        return f"Error shutting down: {str(e)}"


# =============================================================================
# MOTOR CONTROL FUNCTIONS
# =============================================================================

def _send_motor_command(command_dict):
    """
    Send a JSON command to the motor controller via Unix socket.
    Returns response dict or error message.
    """
    if not os.path.exists(MOTOR_SOCKET):
        return {"status": "error", "message": "Motor controller not running"}
    
    try:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(5.0)  # 5 second timeout
        sock.connect(MOTOR_SOCKET)
        sock.sendall(json.dumps(command_dict).encode('utf-8'))
        response = sock.recv(1024).decode('utf-8')
        sock.close()
        return json.loads(response)
    except socket.timeout:
        return {"status": "error", "message": "Motor controller timeout"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def motor_forward(speed=50, duration=2):
    """Move the robot forward"""
    vision_stop()
    try:
        speed = max(0, min(100, int(speed)))
        duration = max(0, float(duration))
        
        response = _send_motor_command({
            "action": "move_forward",
            "speed": speed,
            "duration": duration
        })
        
        if response.get("status") == "ok":
            if duration > 0:
                return f"Okay, moving forward for {duration:g} seconds."
            else:
                return "Okay, moving forward."
        elif response.get("status") == "blocked":
            return "I can't move forward, there's an obstacle."
        else:
            return f"Motor error: {response.get('message', 'unknown')}"
    except Exception as e:
        return f"Error moving forward: {str(e)}"


def motor_backward(speed=50, duration=2):
    """Move the robot backward"""
    vision_stop()
    try:
        speed = max(0, min(100, int(speed)))
        duration = max(0, float(duration))
        
        response = _send_motor_command({
            "action": "move_backward",
            "speed": speed,
            "duration": duration
        })
        
        if response.get("status") == "ok":
            if duration > 0:
                return f"Okay, moving backward for {duration:g} seconds."
            else:
                return "Okay, moving backward."
        else:
            return f"Motor error: {response.get('message', 'unknown')}"
    except Exception as e:
        return f"Error moving backward: {str(e)}"


def motor_left(speed=50, angle=90):
    """Turn the robot left"""
    vision_stop()
    try:
        speed = max(0, min(100, int(speed)))
        angle = max(0, min(360, float(angle)))
        
        response = _send_motor_command({
            "action": "turn_left",
            "speed": speed,
            "angle": angle
        })
        
        if response.get("status") == "ok":
            return f"Okay, turning left {angle:g} degrees."
        else:
            return f"Motor error: {response.get('message', 'unknown')}"
    except Exception as e:
        return f"Error turning left: {str(e)}"


def motor_right(speed=50, angle=90):
    """Turn the robot right"""
    vision_stop()
    try:
        speed = max(0, min(100, int(speed)))
        angle = max(0, min(360, float(angle)))
        
        response = _send_motor_command({
            "action": "turn_right",
            "speed": speed,
            "angle": angle
        })
        
        if response.get("status") == "ok":
            return f"Okay, turning right {angle:g} degrees."
        else:
            return f"Motor error: {response.get('message', 'unknown')}"
    except Exception as e:
        return f"Error turning right: {str(e)}"


def motor_stop():
    """Stop all motor movement immediately and interrupt any vision modes"""
    # Interrupt any running vision mode (search or come-here)
    vision_stop()
    
    try:
        response = _send_motor_command({"action": "stop"})
        
        if response.get("status") == "ok":
            return "Motors stopped"
        else:
            return f"Motor error: {response.get('message', 'unknown')}"
    except Exception as e:
        return f"Error stopping motors: {str(e)}"


def motor_explore():
    """
    Start autonomous exploration mode.
    The robot will move forward continuously, automatically avoiding obstacles
    by backing up and turning when obstacles are detected.
    Say 'stop' to end exploration.
    """
    vision_stop()
    try:
        # Use the explore_start command which handles everything:
        # - Sets obstacle behavior to backup_and_turn
        # - Enables explore_mode flag for auto-resume after avoidance
        # - Starts continuous forward movement
        response = _send_motor_command({"action": "explore_start"})
        
        if response.get("status") == "ok":
            return "Exploring. Say stop or double-clap."
        elif response.get("status") == "blocked":
            return "Cannot start exploring - obstacle in the way. Please clear the path and try again."
        else:
            return f"Failed to start exploration: {response.get('message', 'unknown')}"
    except Exception as e:
        return f"Error starting exploration: {str(e)}"


def get_distance():
    """Get the distance reading from the ultrasonic sensor"""
    try:
        response = _send_motor_command({"action": "get_distance"})
        
        if response.get("status") == "ok":
            distance = response.get("distance_cm", 0)
            if distance >= 400:  # Max sensor range
                return "No obstacle detected - path is clear"
            elif distance < 20:
                return f"Warning! Obstacle very close at {distance:.1f} centimeters"
            else:
                return f"Distance to nearest obstacle is {distance:.1f} centimeters"
        else:
            return f"Sensor error: {response.get('message', 'unknown')}"
    except Exception as e:
        return f"Error reading distance: {str(e)}"


# =============================================================================
# VISION-BASED NAVIGATION FUNCTIONS
# =============================================================================

# Per-run cancel event (prevents a new run from un-cancelling an older run)
_vision_event_lock = threading.Lock()
_active_vision_cancel_event = None
_CAMERA_DIR = robot_ipc.CAMERA_DIR
_LATEST_PHOTO_LINK = robot_ipc.LATEST_PHOTO_LINK
_PHOTO_TRIGGER_FILE = robot_ipc.PHOTO_TRIGGER_FILE


def _register_vision_cancel_event(cancel_event=None):
    """Cancel any prior run and register a fresh per-run cancel event"""
    global _active_vision_cancel_event
    ev = cancel_event if cancel_event is not None else threading.Event()
    with _vision_event_lock:
        if _active_vision_cancel_event is not None and _active_vision_cancel_event is not ev:
            _active_vision_cancel_event.set()
        _active_vision_cancel_event = ev
    return ev


def vision_stop():
    """Interrupt any running vision mode (search or come-here)"""
    with _vision_event_lock:
        if _active_vision_cancel_event is not None:
            _active_vision_cancel_event.set()
    return "Vision mode interrupted."


def is_vision_interrupted(cancel_event=None):
    """Return True if the specified (or active) vision navigation loop was cancelled"""
    if cancel_event is not None:
        return cancel_event.is_set()
    with _vision_event_lock:
        return _active_vision_cancel_event is not None and _active_vision_cancel_event.is_set()


def _extract_object_from_command(question):
    """Extract the target object name from a vision search command"""
    question_lower = question.lower().strip()
    
    patterns = [
        r'(?:search\s+(?:the\s+room\s+)?for|look\s+(?:around\s+)?for|scan\s+for)\s+(?:my\s+|the\s+|a\s+|an\s+)?(.+?)(?:\?|$)',
        r'(?:find|locate|where(?:\'s|\s+is|\s+are))\s+(?:my|the|a|an)\s+(.+?)(?:\?|$)',
        r'(?:find|locate)\s+(.+?)(?:\?|$)',
    ]
    
    for pattern in patterns:
        match = re.search(pattern, question_lower)
        if match:
            obj = match.group(1).strip().rstrip(".,!?;:\"'")
            # Strip trailing location/politeness fillers
            obj = re.sub(r'\s*(?:in\s+(?:this|the)\s+room|around\s+here|nearby|here|please|now|quickly|fast)+$', '', obj).strip()
            obj = obj.rstrip(".,!?;:\"'").strip()
            if obj:
                return obj
    
    return None


def _detect_camera_cmd():
    """Detect available Raspberry Pi camera capture command"""
    for cmd in ('rpicam-still', 'libcamera-still'):
        if subprocess.run(['which', cmd], capture_output=True).returncode == 0:
            return cmd
    return None


def _stop_navigation_motors():
    """Best-effort motor stop used on all vision-navigation abort paths."""
    try:
        return _send_motor_command({"action": "stop"})
    except Exception as e:
        return {"status": "error", "message": str(e)}


def _wait_for_motion_stopped(cancel_event=None, timeout=_VISION_MOTION_TIMEOUT_S,
                             poll_interval=_MOTION_POLL_INTERVAL_S):
    """Wait until motion.json reports stopped; returns stopped/cancelled/timeout."""
    deadline = time.monotonic() + max(0.0, float(timeout))
    while True:
        if cancel_event is not None and cancel_event.is_set():
            return "cancelled"
        try:
            motion = robot_ipc.read_motion_state()
        except Exception:
            motion = {"action": "stopped"}
        if str(motion.get("action", "stopped")) == "stopped":
            return "stopped"
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return "timeout"
        delay = min(poll_interval, remaining)
        if cancel_event is not None:
            if cancel_event.wait(delay):
                return "cancelled"
        else:
            time.sleep(delay)


def _run_vision_motion(command_dict, cancel_event, timeout=_VISION_MOTION_TIMEOUT_S):
    """Send one async motor command and wait for it to settle/cancel safely."""
    response = _send_motor_command(command_dict)
    status = response.get("status")
    if status == "error":
        return {"status": "error", "response": response}
    if status == "blocked":
        return {"status": "blocked", "response": response}
    wait_result = _wait_for_motion_stopped(cancel_event=cancel_event, timeout=timeout)
    if wait_result == "cancelled":
        _stop_navigation_motors()
        return {"status": "cancelled", "response": response}
    if wait_result == "timeout":
        _stop_navigation_motors()
        return {"status": "timeout", "response": response}
    return {"status": "ok", "response": response}


def _capture_vision_frame(camera_cmd, prefix, chatbot, cancel_event=None):
    """Capture an orientation-corrected JPEG frame for fast local vision navigation."""
    os.makedirs(_CAMERA_DIR, exist_ok=True)
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    image_path = os.path.join(_CAMERA_DIR, f"{prefix}_{timestamp}.jpg")
    cam_w, cam_h = (
        chatbot.get_nav_vision_resolution()
        if hasattr(chatbot, 'get_nav_vision_resolution')
        else ('224', '168')
    )
    timeout_ms = 50
    quality = 75
    immediate = True
    try:
        if hasattr(chatbot, 'get_nav_capture_timeout_ms'):
            timeout_ms = int(chatbot.get_nav_capture_timeout_ms())
    except Exception:
        timeout_ms = 50
    try:
        if hasattr(chatbot, 'get_nav_jpeg_quality'):
            quality = int(chatbot.get_nav_jpeg_quality())
    except Exception:
        quality = 75
    try:
        if hasattr(chatbot, 'get_nav_immediate_capture'):
            immediate = bool(chatbot.get_nav_immediate_capture())
    except Exception:
        immediate = True
    timeout_ms = max(1, min(2000, timeout_ms))
    quality = max(10, min(100, quality))

    camera_cfg = getattr(chatbot, 'config', None)
    rotation_180 = False
    if camera_cfg is not None and hasattr(camera_cfg, 'getboolean'):
        try:
            rotation_180 = bool(camera_cfg.getboolean('camera', 'rotation_180', fallback=False))
        except Exception:
            rotation_180 = False

    args = [camera_cmd, '-o', image_path]
    if immediate:
        args.append('--immediate')
    args.extend([
        '-t', str(timeout_ms),
        '--width', cam_w,
        '--height', cam_h,
        '-q', str(quality),
        '--thumb', 'none',
        '--rotation', '180' if rotation_180 else '0',
        '--nopreview',
    ])
    if cancel_event is not None and cancel_event.is_set():
        return None
    # Prefer persistent Picamera2 hub when enabled (~15-30ms warm, zero FPV restart)
    hub_enabled = False
    try:
        if camera_cfg is not None and hasattr(camera_cfg, 'getboolean'):
            hub_enabled = camera_cfg.getboolean('camera', 'hub_enabled', fallback=False)
    except Exception:
        hub_enabled = False
    if camera_hub is not None and hub_enabled:
        hub_timeout = max(1.5, min(5.0, (timeout_ms / 1000.0) + 1.5))
        hub_ok, _ = camera_hub.hub_capture_to_file(
            image_path,
            width=int(cam_w),
            height=int(cam_h),
            quality=quality,
            timeout=hub_timeout,
            cancel_event=cancel_event,
        )
        if cancel_event is not None and cancel_event.is_set():
            if os.path.exists(image_path):
                try:
                    os.remove(image_path)
                except OSError:
                    pass
            return None
        if hub_ok:
            return image_path
    slot_cm = (
        camera_capture_slot(timeout=6.0, wait_for_stream=4.0, cancel_event=cancel_event)
        if camera_capture_slot is not None
        else nullcontext(True)
    )
    with slot_cm as acquired:
        if not acquired:
            if cancel_event is None or not cancel_event.is_set():
                chatbot.log("Camera capture skipped: camera is busy", "WARN")
            return None
        return _run_still_capture(args, image_path, chatbot, cancel_event)


def _run_still_capture(args, image_path, chatbot, cancel_event):
    """Run one rpicam-still capture while the camera lease is already held."""
    proc = None
    try:
        proc = subprocess.Popen(
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
        deadline = time.monotonic() + 5.0
        while proc.poll() is None:
            if cancel_event is not None and cancel_event.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=1.0)
                except Exception:
                    proc.kill()
                    proc.wait(timeout=1.0)
                if os.path.exists(image_path):
                    os.remove(image_path)
                return None
            if time.monotonic() >= deadline:
                proc.kill()
                try:
                    proc.wait(timeout=1.0)
                except Exception:
                    pass
                if os.path.exists(image_path):
                    os.remove(image_path)
                chatbot.log("Camera capture timed out", "ERROR")
                return None
            if cancel_event is not None:
                if cancel_event.wait(_MOTION_POLL_INTERVAL_S):
                    proc.terminate()
                    try:
                        proc.wait(timeout=1.0)
                    except Exception:
                        proc.kill()
                        proc.wait(timeout=1.0)
                    if os.path.exists(image_path):
                        os.remove(image_path)
                    return None
            else:
                time.sleep(_MOTION_POLL_INTERVAL_S)
        _, stderr = proc.communicate(timeout=1.0)
        if proc.returncode != 0:
            chatbot.log(
                f"Camera capture failed (exit {proc.returncode}): {(stderr or '').strip()[-160:]}",
                "ERROR",
            )
            if os.path.exists(image_path):
                os.remove(image_path)
            return None
        return image_path
    except Exception as e:
        if proc is not None:
            try:
                proc.kill()
                proc.wait(timeout=1.0)
            except Exception:
                pass
        if os.path.exists(image_path):
            try:
                os.remove(image_path)
            except Exception:
                pass
        chatbot.log(f"Camera capture failed: {e}", "ERROR")
        return None


def _capture_nav_frame_with_retry(camera_cmd, prefix, chatbot, cancel_event,
                                  limit=_VISION_CAPTURE_ERROR_LIMIT):
    """Capture one nav frame, retrying once on transient failure."""
    for attempt in range(max(1, int(limit))):
        if cancel_event is not None and cancel_event.is_set():
            return None
        image_path = _capture_vision_frame(
            camera_cmd, prefix, chatbot, cancel_event=cancel_event
        )
        if image_path:
            return image_path
        if cancel_event is not None and cancel_event.is_set():
            return None
        if attempt + 1 < limit:
            chatbot.log(f"Retrying camera capture ({attempt + 2}/{limit})", "WARN")
    return None


def _prune_camera_dir(camera_dir, keep=20, preserve_path=None):
    """Keep tmpfs camera directory bounded by deleting oldest JPEGs beyond keep."""
    try:
        preserve_real = os.path.realpath(preserve_path) if preserve_path else None
        entries = []
        for name in os.listdir(camera_dir):
            if not name.lower().endswith((".jpg", ".jpeg")):
                continue
            full = os.path.join(camera_dir, name)
            try:
                st = os.stat(full)
                entries.append((st.st_mtime, full))
            except OSError:
                continue
        entries.sort(reverse=True)
        for _, path in entries[max(1, int(keep)):]:
            if preserve_real and os.path.realpath(path) == preserve_real:
                continue
            try:
                os.unlink(path)
            except OSError:
                pass
    except OSError:
        pass


def _show_photo_overlay(image_path, chatbot):
    """Atomically update latest-photo symlink and trigger QML overlay."""
    try:
        tmp_link = f"{_LATEST_PHOTO_LINK}.tmp.{os.getpid()}"
        if os.path.lexists(tmp_link):
            os.unlink(tmp_link)
        os.symlink(image_path, tmp_link)
        os.replace(tmp_link, _LATEST_PHOTO_LINK)
        with open(_PHOTO_TRIGGER_FILE, "w") as f:
            f.write(f"{time.time()}\n")
        _prune_camera_dir(_CAMERA_DIR, keep=20, preserve_path=image_path)
    except Exception as e:
        chatbot.log(f"Failed to update photo overlay: {e}", "WARN")


def _query_vision_model(chatbot, image_path, prompt, cancel_event=None):
    """
    Query vision model via chatbot.ollama_chat (with think=False, keep_alive, and
    automatic network -> local fallback). Returns uppercase response string, or None on failure.
    """
    messages = [{'role': 'user', 'content': prompt, 'images': [image_path]}]

    if hasattr(chatbot, 'ollama_chat'):
        try:
            try:
                response = chatbot.ollama_chat(
                    messages,
                    model_type='vision',
                    temperature=_VISION_QUERY_TEMPERATURE,
                    num_predict=_VISION_QUERY_MAX_TOKENS,
                    cancel_event=cancel_event,
                )
            except TypeError:
                response = chatbot.ollama_chat(
                    messages,
                    model_type='vision',
                    temperature=_VISION_QUERY_TEMPERATURE,
                    num_predict=_VISION_QUERY_MAX_TOKENS,
                )
            return response['message']['content'].strip().upper()
        except Exception as e:
            chatbot.log(f"Vision model query failed: {e}", "ERROR")
            return None

    options = {
        'num_ctx': 2048,
        'temperature': _VISION_QUERY_TEMPERATURE,
        'num_predict': _VISION_QUERY_MAX_TOKENS,
    }
    if chatbot.use_network_ollama:
        vision_model = chatbot.config['ollama']['network_vision_model']
        try:
            response = chatbot.ollama_client.chat(
                model=vision_model,
                messages=messages,
                options=options
            )
            return response['message']['content'].strip().upper()
        except Exception as e:
            chatbot.log(f"Network vision model failed ({e}), falling back to local", "WARN")
    
    try:
        import ollama
        vision_model = chatbot.config['llm']['vision_model']
        response = ollama.chat(
            model=vision_model,
            messages=messages,
            options=options
        )
        return response['message']['content'].strip().upper()
    except Exception as e:
        chatbot.log(f"Local vision model failed: {e}", "ERROR")
        return None


def _query_nav_vision_with_retry(
    chatbot, image_path, prompt, limit=_VISION_MODEL_ERROR_LIMIT, cancel_event=None
):
    """Query the VLM for one nav frame, retrying once on backend failure."""
    for attempt in range(max(1, int(limit))):
        if cancel_event is not None and cancel_event.is_set():
            return None
        try:
            answer = _query_vision_model(chatbot, image_path, prompt, cancel_event=cancel_event)
        except TypeError:
            answer = _query_vision_model(chatbot, image_path, prompt)
        if answer is not None:
            return answer
        if cancel_event is not None and cancel_event.is_set():
            return None
        if attempt + 1 < limit:
            chatbot.log(f"Retrying vision model query ({attempt + 2}/{limit})", "WARN")
    return None


def _parse_search_response(answer):
    """
    Parse vision search answer.
    Returns (found: bool, location_phrase: str).
    Accepts exact tokens (YES_LEFT/YES_CENTER/YES_RIGHT) and free text.
    """
    if not answer or re.match(r'^\s*NO\b', answer):
        return False, ""
    normalized = re.sub(r'YES_(LEFT|RIGHT|CENTER)\b', r'YES \1', answer)
    if not re.search(r'\bYES\b', normalized):
        return False, ""

    if re.search(r'\bLEFT\b', normalized):
        return True, "to my left"
    if re.search(r'\bRIGHT\b', normalized):
        return True, "to my right"
    if re.search(r'\bCENTER\b', normalized):
        return True, "straight ahead"
    return True, "ahead"


def _parse_come_here_response(answer):
    """
    Parse person-tracking vision answer.
    Returns one of: 'CLOSE', 'LEFT', 'RIGHT', 'CENTER', 'YES', 'NO'.
    """
    if not answer or re.match(r'^\s*NO\b', answer):
        return 'NO'
    if re.search(r'\bYES_CLOSE\b', answer) or (re.search(r'\bYES\b', answer) and re.search(r'\bCLOSE\b', answer)):
        return 'CLOSE'
    if re.search(r'\bYES_LEFT\b', answer) or (re.search(r'\bYES\b', answer) and re.search(r'\bLEFT\b', answer)):
        return 'LEFT'
    if re.search(r'\bYES_RIGHT\b', answer) or (re.search(r'\bYES\b', answer) and re.search(r'\bRIGHT\b', answer)):
        return 'RIGHT'
    if re.search(r'\bYES_CENTER\b', answer) or (re.search(r'\bYES\b', answer) and re.search(r'\bCENTER\b', answer)):
        return 'CENTER'
    if re.search(r'\bYES\b', answer):
        return 'YES'
    return 'NO'


def _speak_status(chatbot, text):
    """Speak a brief status update while safely pausing wake word detection"""
    if hasattr(chatbot, 'speak_notification'):
        chatbot.speak_notification(text)
    else:
        subprocess.run(['speak', text], timeout=10)


def _get_fast_vision_settings(chatbot):
    cfg = getattr(chatbot, "config", None)
    defaults = {
        "enabled": False,
        "model_path": fast_vision.DEFAULT_MODEL_PATH if fast_vision else "/usr/share/yolo-models/yolo11n_320.onnx",
        "confidence_threshold": 0.35,
        "target_fps": 12.0,
        "max_linear": 0.55,
        "max_angular": 0.65,
        "kp_angular": 0.75,
        "stop_distance_cm": 35.0,
        "stop_box_height": 0.92,
    }
    if cfg is None or not hasattr(cfg, "getboolean"):
        return defaults
    try:
        defaults["enabled"] = cfg.getboolean("vision_nav", "fast_tracker_enabled", fallback=False)
        defaults["model_path"] = cfg.get("vision_nav", "model_path", fallback=defaults["model_path"]).strip()
        defaults["confidence_threshold"] = max(0.15, min(0.9, cfg.getfloat("vision_nav", "confidence_threshold", fallback=0.35)))
        defaults["target_fps"] = max(4.0, min(20.0, cfg.getfloat("vision_nav", "target_fps", fallback=12.0)))
        defaults["max_linear"] = max(0.15, min(0.85, cfg.getfloat("vision_nav", "max_linear", fallback=0.55)))
        defaults["max_angular"] = max(0.2, min(0.9, cfg.getfloat("vision_nav", "max_angular", fallback=0.65)))
        defaults["kp_angular"] = max(0.2, min(1.5, cfg.getfloat("vision_nav", "kp_angular", fallback=0.75)))
        defaults["stop_distance_cm"] = max(20.0, min(80.0, cfg.getfloat("vision_nav", "stop_distance_cm", fallback=35.0)))
        defaults["stop_box_height"] = max(0.4, min(0.98, cfg.getfloat("vision_nav", "stop_box_height", fallback=0.92)))
    except Exception:
        pass
    return defaults


def _get_world_state_settings(chatbot):
    cfg = getattr(chatbot, "config", None)
    defaults = {"enabled": False, "max_entries": 20, "ttl_seconds": 600.0}
    if cfg is None or not hasattr(cfg, "getboolean"):
        return defaults
    try:
        defaults["enabled"] = cfg.getboolean("world_state", "enabled", fallback=False)
        defaults["max_entries"] = max(5, min(100, cfg.getint("world_state", "max_entries", fallback=20)))
        defaults["ttl_seconds"] = max(30.0, min(3600.0, cfg.getfloat("world_state", "ttl_seconds", fallback=600.0)))
    except Exception:
        pass
    return defaults


def _get_fast_detector(settings):
    global _FAST_DETECTOR_INSTANCE
    if fast_vision is None:
        return None
    with _FAST_DETECTOR_LOCK:
        if (
            _FAST_DETECTOR_INSTANCE is None
            or _FAST_DETECTOR_INSTANCE.model_path != settings["model_path"]
        ):
            _FAST_DETECTOR_INSTANCE = fast_vision.FastDetector(
                model_path=settings["model_path"],
                conf_threshold=settings["confidence_threshold"],
            )
        else:
            _FAST_DETECTOR_INSTANCE.conf_threshold = settings["confidence_threshold"]
        return _FAST_DETECTOR_INSTANCE


def _read_ultrasonic_pair_cm():
    """Query dual ultrasonic distances from motor socket; returns (left_cm, right_cm)."""
    try:
        res = _send_motor_command({"action": "get_sensors"})
        if not isinstance(res, dict) or res.get("status") != "ok":
            return None, None
        left = res.get("left_cm")
        if left is None:
            left = res.get("distance_left_cm")
        right = res.get("right_cm")
        if right is None:
            right = res.get("distance_right_cm")
        return left, right
    except Exception:
        return None, None


def _read_min_ultrasonic_cm():
    """Query dual ultrasonic distances from motor socket; returns min valid cm or None."""
    left, right = _read_ultrasonic_pair_cm()
    vals = [float(v) for v in (left, right) if isinstance(v, (int, float)) and 2.0 <= v < 400.0]
    return min(vals) if vals else None


def answer_world_state_query(question, chatbot):
    """
    Answer deterministic spatial awareness/recall queries using live sensors,
    an optional single-frame System 1 YOLO11n scan (~80 ms, zero motor motion),
    and rolling world_state.json memory. Returns (handled: bool, answer: str | None).
    """
    if world_state is None:
        return False, None
    ws_cfg = _get_world_state_settings(chatbot)
    if not ws_cfg["enabled"]:
        return False, None

    kind = world_state.classify_spatial_query(question)
    if kind == "surroundings":
        left_cm, right_cm = _read_ultrasonic_pair_cm()
        live_dets = None
        fv_cfg = _get_fast_vision_settings(chatbot)
        can_fast, detector = _can_use_fast_tracker(chatbot, fv_cfg)
        if can_fast and detector is not None:
            try:
                rgb, meta = camera_hub.hub_capture_lores_rgb(timeout=2.0)
                if rgb and meta:
                    live_dets = detector.detect_rgb24(
                        rgb,
                        meta["width"],
                        meta["height"],
                        conf_threshold=fv_cfg["confidence_threshold"],
                    )
                    if live_dets:
                        min_d = min(
                            [float(v) for v in (left_cm, right_cm) if isinstance(v, (int, float)) and 2.0 <= v < 400.0],
                            default=None,
                        )
                        world_state.record_detections(
                            live_dets,
                            approx_distance_cm=min_d,
                            max_entries=ws_cfg["max_entries"],
                            ttl_seconds=ws_cfg["ttl_seconds"],
                        )
            except Exception as exc:
                chatbot.log(f"Live surroundings fast scan skipped: {exc}", "WARN")
            finally:
                detector.unload()
        return True, world_state.answer_surroundings(
            live_detections=live_dets,
            left_cm=left_cm,
            right_cm=right_cm,
            ttl_seconds=ws_cfg["ttl_seconds"],
        )

    if kind == "obstacle":
        left_cm, right_cm = _read_ultrasonic_pair_cm()
        return True, world_state.answer_obstacle_recall(
            left_cm=left_cm,
            right_cm=right_cm,
            ttl_seconds=ws_cfg["ttl_seconds"],
        )

    if kind == "recall_general":
        return True, world_state.answer_general_recall(ttl_seconds=ws_cfg["ttl_seconds"])

    return False, None


def _can_use_fast_tracker(chatbot, settings):
    if not settings.get("enabled"):
        return False, None
    if fast_vision is None or camera_hub is None:
        return False, None
    cfg = getattr(chatbot, "config", None)
    hub_enabled = False
    if cfg is not None and hasattr(cfg, "getboolean"):
        try:
            hub_enabled = cfg.getboolean("camera", "hub_enabled", fallback=False)
        except Exception:
            hub_enabled = False
    if not hub_enabled or not camera_hub.hub_available(timeout=0.4):
        return False, None
    detector = _get_fast_detector(settings)
    if detector is None or not detector.is_available():
        return False, None
    ok_res, reason = fast_vision.check_resource_budget()
    if not ok_res:
        chatbot.log(f"Fast vision skipped ({reason}); falling back to VLM", "WARN")
        return False, None
    return True, detector


def _is_obstacle_blocked_response(res):
    if not isinstance(res, dict):
        return False
    status = str(res.get("status") or "").lower()
    msg = str(res.get("message") or "").lower()
    return status == "blocked" or "obstacle" in msg


def _preferred_search_turn_action(target_object, coco_label, ws_cfg):
    """Turn left first if world_state recently spotted the target on the left; else right."""
    if not ws_cfg.get("enabled") or world_state is None:
        return "turn_right"
    try:
        state = world_state.load_world_state(ttl_seconds=ws_cfg["ttl_seconds"])
        wanted = {str(target_object or "").strip().lower(), str(coco_label or "").strip().lower()}
        wanted.discard("")
        for item in reversed(state.get("entries") or []):
            label = str(item.get("label") or "").strip().lower()
            if label in wanted:
                return "turn_left" if item.get("side") == "left" else "turn_right"
    except Exception:
        pass
    return "turn_right"


def _fast_vision_search_object(target_object, coco_label, chatbot, cancel_ev, settings, ws_cfg, detector):
    """System 1 zero-blur step-and-peek YOLO11n search (~5 s full 360 deg vs ~24 s VLM).

    Scans 8 settled 45-degree positions (3 sharp frames per position, 2-hit confirmation)
    so small objects like phones/cups have zero motion blur, checks last-known side
    from world_state first, stops facing the target on hit, and restores starting
    heading on miss.
    """
    turn_action = _preferred_search_turn_action(target_object, coco_label, ws_cfg)
    chatbot.log(
        f"Fast vision search (System 1) started for '{target_object}' -> COCO '{coco_label}' "
        f"(direction={turn_action})"
    )
    if cancel_ev.is_set():
        _stop_navigation_motors()
        return "Search cancelled."
    _speak_status(chatbot, f"Searching for {target_object}")

    SEARCH_POSITIONS = 8
    TURN_ANGLE = 45
    TURN_SPEED = 100
    PEEK_FRAMES = 3
    CONFIRM_HITS = 2
    SETTLE_S = 0.12

    last_ws_write = 0.0
    frames_checked = 0
    motor_blocked = False

    try:
        for position in range(SEARCH_POSITIONS):
            if cancel_ev.is_set():
                return "Search cancelled."

            ok_res, reason = fast_vision.check_resource_budget()
            if not ok_res:
                chatbot.log(f"Fast vision budget guard triggered: {reason}", "WARN")
                return None  # caller falls back to VLM

            hits = 0
            best_det = None
            for _ in range(PEEK_FRAMES):
                if cancel_ev.is_set():
                    return "Search cancelled."
                rgb, meta = camera_hub.hub_capture_lores_rgb(timeout=1.5, cancel_event=cancel_ev)
                if cancel_ev.is_set():
                    return "Search cancelled."
                if not rgb:
                    chatbot.log(f"Fast search hub grab failed: {meta}", "WARN")
                    return None

                detections = detector.detect_rgb24(
                    rgb,
                    meta["width"],
                    meta["height"],
                    conf_threshold=settings["confidence_threshold"],
                )
                # Re-check cancellation immediately after inference (~45-80 ms)
                if cancel_ev.is_set():
                    return "Search cancelled."

                frames_checked += 1
                now_post = time.monotonic()
                if (
                    ws_cfg["enabled"]
                    and world_state is not None
                    and detections
                    and (now_post - last_ws_write) >= 1.0
                ):
                    last_ws_write = now_post
                    world_state.record_detections(
                        detections,
                        max_entries=ws_cfg["max_entries"],
                        ttl_seconds=ws_cfg["ttl_seconds"],
                    )

                match = fast_vision.select_primary_target(detections, coco_label)
                if match is not None:
                    hits += 1
                    if best_det is None or match.confidence > best_det.confidence:
                        best_det = match
                    if hits >= CONFIRM_HITS:
                        if cancel_ev.is_set():
                            return "Search cancelled."
                        _stop_navigation_motors()
                        ts = time.strftime("%Y%m%d_%H%M%S")
                        snap_path = os.path.join(_CAMERA_DIR, f"search_{ts}.jpg")
                        snap_ok, _ = camera_hub.hub_capture_to_file(
                            snap_path, width=336, height=252, quality=80, timeout=2.0, cancel_event=cancel_ev
                        )
                        if cancel_ev.is_set():
                            if os.path.exists(snap_path):
                                try:
                                    os.remove(snap_path)
                                except OSError:
                                    pass
                            return "Search cancelled."
                        if snap_ok:
                            _show_photo_overlay(snap_path, chatbot)
                        if ws_cfg["enabled"] and world_state is not None:
                            world_state.record_entry(
                                kind="search",
                                label=target_object,
                                side=best_det.side,
                                confidence=best_det.confidence,
                                summary=f"Found {target_object} {best_det.location_phrase}",
                                max_entries=ws_cfg["max_entries"],
                                ttl_seconds=ws_cfg["ttl_seconds"],
                            )
                        result = f"Found it! The {target_object} is {best_det.location_phrase}."
                        chatbot.log(
                            f"{result} (fast_vision pos={position + 1}/{SEARCH_POSITIONS}, "
                            f"conf={best_det.confidence:.2f}, frames={frames_checked})"
                        )
                        return result

            if cancel_ev.is_set():
                return "Search cancelled."

            if position < SEARCH_POSITIONS - 1:
                turn_result = _run_vision_motion(
                    {"action": turn_action, "speed": TURN_SPEED, "angle": TURN_ANGLE},
                    cancel_ev,
                )
                if turn_result["status"] == "cancelled":
                    return "Search cancelled."
                if turn_result["status"] == "blocked":
                    motor_blocked = True
                    return "I stopped searching because an obstacle is in the way."
                if turn_result["status"] in ("error", "timeout"):
                    chatbot.log(f"Motor error during fast search: {turn_result}", "ERROR")
                    return "I cannot turn to keep searching because the motor controller is unavailable."
                if cancel_ev.wait(SETTLE_S):
                    return "Search cancelled."

        # Final 45-degree turn completes the 360-degree circle and restores starting heading
        if cancel_ev.is_set():
            return "Search cancelled."
        restore_result = _run_vision_motion(
            {"action": turn_action, "speed": TURN_SPEED, "angle": TURN_ANGLE},
            cancel_ev,
        )
        if restore_result["status"] == "cancelled":
            return "Search cancelled."
        if restore_result["status"] in ("error", "timeout"):
            chatbot.log("Failed to restore heading after fast vision search", "WARN")

        result = f"I couldn't find the {target_object} nearby. It might not be visible from here."
        chatbot.log(f"{result} (fast_vision frames={frames_checked})")
        return result
    finally:
        if not motor_blocked:
            _stop_navigation_motors()
        detector.unload()


def _verify_person_with_vlm(chatbot, cancel_ev):
    """
    System 2 VLM sanity check for immediate/full-frame System 1 'person' arrivals.

    Prevents YOLO11n from declaring "I'm here!" on close-up furniture (e.g., a
    couch backrest filling the frame) while keeping multi-frame room approaches
    at full 12 Hz with zero VLM overhead.

    Returns:
      - True: real person confirmed (or VLM unavailable/mocked)
      - False: VLM explicitly rejected ("NO") -> false positive furniture/wall
      - None: cancelled
    """
    if cancel_ev is not None and cancel_ev.is_set():
        return None
    if not hasattr(chatbot, "ollama_chat"):
        return True
    if camera_hub is None:
        return True
    tmp_path = None
    try:
        os.makedirs(_CAMERA_DIR, exist_ok=True)
        tmp_path = os.path.join(_CAMERA_DIR, f"nav_verify_{int(time.time() * 1000)}.jpg")
        ok, _meta = camera_hub.hub_capture_to_file(
            tmp_path,
            width=224,
            height=168,
            quality=75,
            timeout=2.5,
            cancel_event=cancel_ev,
        )
        if cancel_ev is not None and cancel_ev.is_set():
            return None
        if not ok or not os.path.isfile(tmp_path):
            return True
        ans = _query_vision_model(
            chatbot,
            tmp_path,
            "Is there a real person visible in this photo? Reply ONLY YES or NO.",
            cancel_event=cancel_ev,
        )
        if cancel_ev is not None and cancel_ev.is_set():
            return None
        if not ans:
            return True
        first_word = re.sub(r"[^A-Z]", "", ans.split()[0])
        if first_word == "NO":
            return False
        return True
    except Exception as exc:
        chatbot.log(f"VLM person verification error ({exc}); accepting System 1", "WARN")
        return True
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def _fast_vision_come_here(chatbot, cancel_ev, settings, ws_cfg, detector):
    """System 1 real-time YOLO11n visual servoing (10-15 Hz continuous Twist)."""
    chatbot.log("Fast vision come-here (System 1) started")
    if cancel_ev.is_set():
        _stop_navigation_motors()
        return "Coming to you cancelled."
    _speak_status(chatbot, "Looking for you")

    frame_period = 1.0 / settings["target_fps"]
    max_duration_s = 25.0
    flicker_grace_s = 0.6
    max_search_steps = 8
    search_turn_angle = 45
    search_turn_speed = 100
    search_settle_s = 0.20
    frames_per_peek = 3

    t_start = time.monotonic()
    last_seen_ts = None
    last_seen_side = "right"
    if ws_cfg["enabled"] and world_state is not None:
        ws_now = world_state.load_world_state()
        for entry in reversed(ws_now.get("entries", [])):
            if entry.get("label") == "person" and entry.get("side") in ("left", "right"):
                last_seen_side = entry["side"]
                break
    search_steps = 0
    peeks_remaining = 2  # Check initial heading sharply before first turn
    last_dist_ts = 0.0
    last_ws_write = 0.0
    min_dist_cm = None
    last_budget_check = t_start
    frames_run = 0
    approach_frames = 0
    motor_blocked = False

    try:
        while True:
            loop_t0 = time.monotonic()
            if cancel_ev.is_set():
                return "Coming to you cancelled."
            if (loop_t0 - t_start) >= max_duration_s:
                chatbot.log(f"Fast come-here max duration reached (frames={frames_run})")
                return "I stopped here. Let me know if you want me to come closer."

            if loop_t0 - last_budget_check >= 3.0:
                last_budget_check = loop_t0
                ok_res, reason = fast_vision.check_resource_budget()
                if not ok_res:
                    chatbot.log(f"Fast come-here budget guard: {reason}", "WARN")
                    return None  # caller falls back to VLM

            if (loop_t0 - last_dist_ts) >= 0.25:
                last_dist_ts = loop_t0
                min_dist_cm = _read_min_ultrasonic_cm()

            rgb, meta = camera_hub.hub_capture_lores_rgb(timeout=1.5, cancel_event=cancel_ev)
            if cancel_ev.is_set():
                return "Coming to you cancelled."
            if not rgb:
                chatbot.log(f"Fast come-here hub grab failed: {meta}", "WARN")
                return None

            detections = detector.detect_rgb24(
                rgb,
                meta["width"],
                meta["height"],
                conf_threshold=settings["confidence_threshold"],
            )
            # Re-check cancellation immediately after inference (~45-80 ms)
            # so stop/K1 never lets another drive_twist command slip out.
            if cancel_ev.is_set():
                return "Coming to you cancelled."

            frames_run += 1
            person = fast_vision.select_primary_target(detections, "person")

            now_post = time.monotonic()
            if (
                ws_cfg["enabled"]
                and world_state is not None
                and detections
                and (now_post - last_ws_write) >= 1.0
            ):
                last_ws_write = now_post
                world_state.record_detections(
                    detections,
                    approx_distance_cm=min_dist_cm,
                    max_entries=ws_cfg["max_entries"],
                    ttl_seconds=ws_cfg["ttl_seconds"],
                )

            if person is not None:
                last_seen_ts = loop_t0
                search_steps = 0
                peeks_remaining = frames_per_peek
                if person.side in ("left", "right"):
                    last_seen_side = person.side

                linear, angular, arrived = fast_vision.compute_approach_twist(
                    person,
                    min_distance_cm=min_dist_cm,
                    kp_angular=settings["kp_angular"],
                    max_linear=settings["max_linear"],
                    max_angular=settings["max_angular"],
                    stop_distance_cm=settings["stop_distance_cm"],
                    stop_box_height=settings["stop_box_height"],
                )
                if arrived:
                    _stop_navigation_motors()
                    # Guard against close-up furniture/couch false positives: if arrival
                    # triggers immediately (before actively approaching a tracked person)
                    # or on a full-width blob, confirm with System 2 VLM before declaring arrival.
                    if approach_frames < 3 or person.width >= 0.85:
                        vlm_ok = _verify_person_with_vlm(chatbot, cancel_ev)
                        if vlm_ok is None or cancel_ev.is_set():
                            return "Coming to you cancelled."
                        if not vlm_ok:
                            chatbot.log(
                                f"Fast come-here: VLM rejected false-positive person "
                                f"(frames={frames_run}, approach={approach_frames}, "
                                f"box_w={person.width:.2f}, box_h={person.height:.2f}, dist={min_dist_cm}); "
                                f"stepping away immediately",
                                "WARN",
                            )
                            person = None
                            last_seen_ts = None
                            peeks_remaining = 0
                            approach_frames = 0
                    if person is not None:
                        if ws_cfg["enabled"] and world_state is not None:
                            world_state.record_detections(
                                [person],
                                approx_distance_cm=min_dist_cm,
                                max_entries=ws_cfg["max_entries"],
                                ttl_seconds=ws_cfg["ttl_seconds"],
                            )
                        elapsed = max(0.001, time.monotonic() - t_start)
                        chatbot.log(
                            f"Fast come-here arrived (frames={frames_run}, rate={frames_run / elapsed:.1f}Hz, "
                            f"box_h={person.height:.2f}, dist={min_dist_cm})"
                        )
                        return "I'm here!"

                if person is not None:
                    approach_frames += 1
                    if cancel_ev.is_set():
                        return "Coming to you cancelled."
                    res = _send_motor_command({
                        "action": "drive_twist",
                        "linear": linear,
                        "angular": angular,
                        "ttl": 0.45,
                    })
                    if not isinstance(res, dict) or res.get("status") != "ok":
                        if _is_obstacle_blocked_response(res):
                            motor_blocked = True
                            chatbot.log(f"Fast come-here blocked by obstacle: {res}", "WARN")
                            return "I stopped because an obstacle is in the way."
                        chatbot.log(f"Motor error during fast come-here: {res}", "ERROR")
                        return "I cannot move right now because the motor controller is unavailable."

            if person is None:
                lost_for = (loop_t0 - last_seen_ts) if last_seen_ts is not None else (loop_t0 - t_start)
                if cancel_ev.is_set():
                    return "Coming to you cancelled."
                if last_seen_ts is not None and lost_for < flicker_grace_s:
                    _send_motor_command({"action": "drive_twist", "linear": 0.0, "angular": 0.0, "ttl": 0.3})
                elif peeks_remaining > 1:
                    # Finish sharp settled peeks at the current heading before stepping
                    peeks_remaining -= 1
                else:
                    search_steps += 1
                    turn_action = "turn_left" if last_seen_side == "left" else "turn_right"
                    if search_steps >= max_search_steps:
                        # Final 45-degree turn completes the 360-degree scan and restores starting heading
                        if last_seen_ts is None:
                            if cancel_ev.is_set():
                                return "Coming to you cancelled."
                            restore_result = _run_vision_motion(
                                {"action": turn_action, "speed": search_turn_speed, "angle": search_turn_angle},
                                cancel_ev,
                            )
                            if restore_result["status"] == "cancelled":
                                return "Coming to you cancelled."
                            if restore_result["status"] == "blocked":
                                motor_blocked = True
                            elif restore_result["status"] in ("error", "timeout"):
                                chatbot.log("Failed to restore heading after fast come-here search", "WARN")
                        chatbot.log(
                            f"Fast come-here: person not found after {search_steps} step-and-peek positions "
                            f"({lost_for:.1f}s)"
                        )
                        return "I couldn't find you. Please call me again when you're in view."
                    # Zero-blur 45-degree step-and-peek search (replaces blurry continuous spin)
                    turn_result = _run_vision_motion(
                        {"action": turn_action, "speed": search_turn_speed, "angle": search_turn_angle},
                        cancel_ev,
                    )
                    if turn_result["status"] == "cancelled":
                        return "Coming to you cancelled."
                    if turn_result["status"] == "blocked":
                        motor_blocked = True
                        chatbot.log(f"Fast come-here search blocked by obstacle: {turn_result}", "WARN")
                        return "I stopped because an obstacle is in the way."
                    if turn_result["status"] in ("error", "timeout"):
                        chatbot.log(f"Motor error during fast come-here search: {turn_result}", "ERROR")
                        return "I cannot move right now because the motor controller is unavailable."
                    if cancel_ev.wait(search_settle_s):
                        return "Coming to you cancelled."
                    approach_frames = 0
                    peeks_remaining = frames_per_peek
                    continue

            remaining = frame_period - (time.monotonic() - loop_t0)
            if remaining > 0.005 and cancel_ev.wait(remaining):
                return "Coming to you cancelled."
    finally:
        if not motor_blocked:
            _stop_navigation_motors()
        detector.unload()


def vision_search_object(question, chatbot, cancel_event=None):
    """
    Search for an object using System 1 fast YOLO11n sweep (for COCO classes when
    enabled) or System 2 VLM 360-degree search (open-vocabulary / fallback).
    """
    cancel_ev = _register_vision_cancel_event(cancel_event)

    target_object = _extract_object_from_command(question)
    if not target_object:
        return "I'm not sure what you want me to find. Please say 'find my' followed by the object name."

    ws_cfg = _get_world_state_settings(chatbot)
    fv_cfg = _get_fast_vision_settings(chatbot)
    coco_label = fast_vision.resolve_coco_label(target_object) if fast_vision is not None else None
    if coco_label is not None:
        can_fast, detector = _can_use_fast_tracker(chatbot, fv_cfg)
        if can_fast and detector is not None:
            fast_result = _fast_vision_search_object(
                target_object, coco_label, chatbot, cancel_ev, fv_cfg, ws_cfg, detector
            )
            if fast_result is not None:
                return fast_result

    camera_cmd = _detect_camera_cmd()
    if not camera_cmd:
        return "Camera not available for search."

    chatbot.log(f"Vision search started for: {target_object}")
    if cancel_ev.is_set():
        _stop_navigation_motors()
        return "Search cancelled."
    _speak_status(chatbot, f"Searching for {target_object}")

    SEARCH_POSITIONS = 8
    TURN_ANGLE = 45
    TURN_SPEED = 100

    try:
        for position in range(SEARCH_POSITIONS):
            if cancel_ev.is_set():
                _stop_navigation_motors()
                chatbot.log("Vision search interrupted by stop command")
                return "Search cancelled."

            chatbot.log(f"Searching position {position + 1}/{SEARCH_POSITIONS}")
            image_path = _capture_nav_frame_with_retry(
                camera_cmd, "search", chatbot, cancel_ev
            )
            if cancel_ev.is_set():
                if image_path and os.path.exists(image_path):
                    os.remove(image_path)
                _stop_navigation_motors()
                return "Search cancelled."
            if not image_path:
                _stop_navigation_motors()
                chatbot.log("Vision search aborted: camera capture failed", "ERROR")
                return _VISION_CAPTURE_FAILURE_MESSAGE

            prompt = (
                f"Is there a {target_object} visible in this image? "
                "Reply with exactly one token: YES_LEFT, YES_CENTER, YES_RIGHT, or NO."
            )
            try:
                answer = _query_nav_vision_with_retry(
                    chatbot, image_path, prompt, cancel_event=cancel_ev
                )
            except TypeError:
                answer = _query_nav_vision_with_retry(chatbot, image_path, prompt)
            if cancel_ev.is_set():
                if os.path.exists(image_path):
                    os.remove(image_path)
                _stop_navigation_motors()
                return "Search cancelled."

            if answer is None:
                if os.path.exists(image_path):
                    os.remove(image_path)
                _stop_navigation_motors()
                return "Vision model is unavailable right now."

            chatbot.log(f"Vision response: {answer}")
            found, location = _parse_search_response(answer)
            if found:
                _show_photo_overlay(image_path, chatbot)
                if ws_cfg["enabled"] and world_state is not None:
                    found_side = "left" if "left" in location else ("right" if "right" in location else "center")
                    world_state.record_entry(
                        kind="search",
                        label=target_object,
                        side=found_side,
                        summary=f"Found {target_object} {location}",
                        max_entries=ws_cfg["max_entries"],
                        ttl_seconds=ws_cfg["ttl_seconds"],
                    )
                result = f"Found it! The {target_object} is {location}."
                chatbot.log(result)
                return result
            if os.path.exists(image_path):
                os.remove(image_path)

            if cancel_ev.is_set():
                _stop_navigation_motors()
                return "Search cancelled."

            if position < SEARCH_POSITIONS - 1:
                turn_result = _run_vision_motion(
                    {"action": "turn_right", "speed": TURN_SPEED, "angle": TURN_ANGLE},
                    cancel_ev,
                )
                if turn_result["status"] == "cancelled":
                    return "Search cancelled."
                if turn_result["status"] in ("error", "timeout"):
                    chatbot.log(
                        "Motor error during search: "
                        f"{turn_result.get('response', {}).get('message', turn_result['status'])}",
                        "ERROR",
                    )
                    _stop_navigation_motors()
                    return "I cannot turn to keep searching because the motor controller is unavailable."
                if cancel_ev.wait(_VISION_SETTLE_SECONDS):
                    _stop_navigation_motors()
                    return "Search cancelled."

        # 8 positions with 7 turns leave the robot at 315 degrees; finish the
        # circle so a miss restores the original heading.
        if cancel_ev.is_set():
            _stop_navigation_motors()
            return "Search cancelled."
        restore_result = _run_vision_motion(
            {"action": "turn_right", "speed": TURN_SPEED, "angle": TURN_ANGLE},
            cancel_ev,
        )
        if restore_result["status"] == "cancelled":
            return "Search cancelled."
        if restore_result["status"] in ("error", "timeout"):
            chatbot.log("Failed to restore heading after vision search", "WARN")
        elif cancel_ev.wait(_VISION_SETTLE_SECONDS):
            _stop_navigation_motors()
            return "Search cancelled."

        result = f"I couldn't find the {target_object} nearby. It might not be visible from here."
        chatbot.log(result)
        return result
    except Exception:
        _stop_navigation_motors()
        raise


def vision_come_here(chatbot, cancel_event=None):
    """
    Approach a visible person using System 1 real-time YOLO11n visual servoing
    (when enabled & available) or System 2 VLM settled motor steps.
    Interruptible via vision_stop() / motor_stop() or the passed cancel_event.
    """
    cancel_ev = _register_vision_cancel_event(cancel_event)

    ws_cfg = _get_world_state_settings(chatbot)
    fv_cfg = _get_fast_vision_settings(chatbot)
    can_fast, detector = _can_use_fast_tracker(chatbot, fv_cfg)
    if can_fast and detector is not None:
        fast_result = _fast_vision_come_here(chatbot, cancel_ev, fv_cfg, ws_cfg, detector)
        if fast_result is not None:
            return fast_result

    camera_cmd = _detect_camera_cmd()
    if not camera_cmd:
        return "Camera not available."

    chatbot.log("Vision come-here mode started")
    if cancel_ev.is_set():
        _stop_navigation_motors()
        return "Coming to you cancelled."
    _speak_status(chatbot, "Looking for you")

    MAX_ATTEMPTS = 15
    TURN_SPEED = 100
    FORWARD_SPEED = 60
    SIDE_TURN_ANGLE = 20
    SEARCH_TURN_ANGLE = 45
    FORWARD_SIDE_DURATION = 1.0
    FORWARD_CENTER_DURATION = 1.5
    FORWARD_YES_DURATION = 1.0
    last_seen_side = None

    def _abort(message):
        _stop_navigation_motors()
        return message

    try:
        for attempt in range(MAX_ATTEMPTS):
            if cancel_ev.is_set():
                chatbot.log("Come-here mode interrupted")
                return _abort("Coming to you cancelled.")

            chatbot.log(f"Come-here attempt {attempt + 1}/{MAX_ATTEMPTS}")
            image_path = _capture_nav_frame_with_retry(
                camera_cmd, "comehere", chatbot, cancel_ev
            )
            if cancel_ev.is_set():
                if image_path and os.path.exists(image_path):
                    os.remove(image_path)
                return _abort("Coming to you cancelled.")
            if not image_path:
                chatbot.log("Come-here aborted: camera capture failed", "ERROR")
                return _abort(_VISION_CAPTURE_FAILURE_MESSAGE)

            prompt = (
                "Is there a person in this image? Reply with exactly one token: "
                "YES_LEFT, YES_CENTER, YES_RIGHT, YES_CLOSE, or NO. "
                "Use YES_CLOSE if the person takes up most of the frame."
            )
            try:
                answer = _query_nav_vision_with_retry(
                    chatbot, image_path, prompt, cancel_event=cancel_ev
                )
            except TypeError:
                answer = _query_nav_vision_with_retry(chatbot, image_path, prompt)
            if os.path.exists(image_path):
                os.remove(image_path)
            if cancel_ev.is_set():
                return _abort("Coming to you cancelled.")

            if answer is None:
                return _abort("Vision model is unavailable right now.")

            chatbot.log(f"Vision response: {answer}")
            position = _parse_come_here_response(answer)

            if position == 'CLOSE':
                chatbot.log("Person close - stopping")
                return _abort("I'm here!")
            if position in ('LEFT', 'RIGHT', 'CENTER', 'YES'):
                last_seen_side = position

            if position in ('LEFT', 'RIGHT', 'CENTER', 'YES'):
                if position == 'LEFT':
                    chatbot.log("Person on left - turning left and moving forward")
                    turn_result = _run_vision_motion(
                        {"action": "turn_left", "speed": TURN_SPEED, "angle": SIDE_TURN_ANGLE},
                        cancel_ev,
                    )
                elif position == 'RIGHT':
                    chatbot.log("Person on right - turning right and moving forward")
                    turn_result = _run_vision_motion(
                        {"action": "turn_right", "speed": TURN_SPEED, "angle": SIDE_TURN_ANGLE},
                        cancel_ev,
                    )
                else:
                    turn_result = None

                if turn_result is not None:
                    if turn_result["status"] == "cancelled":
                        return "Coming to you cancelled."
                    if turn_result["status"] in ("error", "timeout", "blocked"):
                        chatbot.log(
                            "Motor error during come-here turn: "
                            f"{turn_result.get('response', {}).get('message', turn_result['status'])}",
                            "ERROR",
                        )
                        return _abort("Motor controller is unavailable.")
                    if cancel_ev.wait(_VISION_SETTLE_SECONDS):
                        return _abort("Coming to you cancelled.")

                if position == 'CENTER':
                    chatbot.log("Person centered - moving forward")
                    forward_duration = FORWARD_CENTER_DURATION
                elif position == 'YES':
                    chatbot.log("Person detected - moving forward cautiously")
                    forward_duration = FORWARD_YES_DURATION
                else:
                    forward_duration = FORWARD_SIDE_DURATION

                forward_result = _run_vision_motion(
                    {
                        "action": "move_forward",
                        "speed": FORWARD_SPEED,
                        "duration": forward_duration,
                    },
                    cancel_ev,
                )
                if forward_result["status"] == "cancelled":
                    return "Coming to you cancelled."
                if forward_result["status"] == "blocked":
                    chatbot.log(f"Come-here stopped on obstacle ({position})", "ERROR")
                    if position == 'CENTER':
                        return _abort("I'm here!")
                    return _abort("There is an obstacle in my way.")
                if forward_result["status"] in ("error", "timeout"):
                    chatbot.log(
                        "Motor error during come-here move: "
                        f"{forward_result.get('response', {}).get('message', forward_result['status'])}",
                        "ERROR",
                    )
                    if forward_result["status"] == "timeout":
                        return _abort("There is an obstacle in my way.")
                    return _abort("Motor controller is unavailable.")
                if cancel_ev.wait(_VISION_SETTLE_SECONDS):
                    return _abort("Coming to you cancelled.")
            else:
                # Do not spend an extra scan turn after the final attempt.
                if attempt == MAX_ATTEMPTS - 1:
                    break
                # Search toward the last-seen side (or continue a right sweep).
                if last_seen_side == 'LEFT':
                    chatbot.log("No person detected - rotating left to search")
                    turn_action = {
                        "action": "turn_left",
                        "speed": TURN_SPEED,
                        "angle": SEARCH_TURN_ANGLE,
                    }
                else:
                    chatbot.log("No person detected - rotating right to search")
                    turn_action = {
                        "action": "turn_right",
                        "speed": TURN_SPEED,
                        "angle": SEARCH_TURN_ANGLE,
                    }
                turn_result = _run_vision_motion(turn_action, cancel_ev)
                if turn_result["status"] == "cancelled":
                    return "Coming to you cancelled."
                if turn_result["status"] in ("error", "timeout", "blocked"):
                    chatbot.log(
                        "Motor error during come-here search: "
                        f"{turn_result.get('response', {}).get('message', turn_result['status'])}",
                        "ERROR",
                    )
                    return _abort("Motor controller is unavailable.")
                if cancel_ev.wait(_VISION_SETTLE_SECONDS):
                    return _abort("Coming to you cancelled.")

        return _abort("I couldn't find you. Please make sure you're visible and try again.")
    except Exception:
        _stop_navigation_motors()
        raise


# Map of function names to actual functions
TOOL_FUNCTIONS = {
    'set_volume': set_volume,
    'take_picture': take_picture,
    'get_current_time': get_current_time,
    'get_current_date': get_current_date,
    'shutdown_system': shutdown_system,
    # Motor control functions
    'motor_forward': motor_forward,
    'motor_backward': motor_backward,
    'motor_left': motor_left,
    'motor_right': motor_right,
    'motor_stop': motor_stop,
    'motor_explore': motor_explore,
    'get_distance': get_distance,
}


# Tool definitions for Ollama (OpenAI-compatible format)
TOOL_DEFINITIONS = [
    {
        'type': 'function',
        'function': {
            'name': 'set_volume',
            'description': 'Set the speaker volume to a specific percentage between 0 and 100',
            'parameters': {
                'type': 'object',
                'properties': {
                    'percent': {
                        'type': 'integer',
                        'description': 'Volume level from 0 (mute) to 100 (maximum)',
                    },
                },
                'required': ['percent'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'take_picture',
            'description': 'Take a picture with the camera and describe what you see in the image',
            'parameters': {
                'type': 'object',
                'properties': {},
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_current_time',
            'description': 'Get the current time',
            'parameters': {
                'type': 'object',
                'properties': {},
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_current_date',
            'description': 'Get the current date (day, month, year)',
            'parameters': {
                'type': 'object',
                'properties': {},
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'shutdown_system',
            'description': 'Safely shutdown the robot system. ONLY use this when explicitly asked to shutdown or turn off.',
            'parameters': {
                'type': 'object',
                'properties': {},
            },
        },
    },
    # ==========================================================================
    # MOTOR CONTROL TOOL DEFINITIONS
    # ==========================================================================
    {
        'type': 'function',
        'function': {
            'name': 'motor_forward',
            'description': 'Move the robot forward. Use this when asked to go forward, move ahead, or drive forward.',
            'parameters': {
                'type': 'object',
                'properties': {
                    'speed': {
                        'type': 'integer',
                        'description': 'Speed percentage 0-100. Omit unless the user explicitly specifies a speed (default: 70).',
                    },
                    'duration': {
                        'type': 'number',
                        'description': 'How many seconds to move (default: 2). Use 0 for continuous movement.',
                    },
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'motor_backward',
            'description': 'Move the robot backward. Use this when asked to go back, reverse, or move backward.',
            'parameters': {
                'type': 'object',
                'properties': {
                    'speed': {
                        'type': 'integer',
                        'description': 'Speed percentage from 0 to 100 (default: 50)',
                    },
                    'duration': {
                        'type': 'number',
                        'description': 'How many seconds to move (default: 2)',
                    },
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'motor_left',
            'description': 'Turn the robot left. Use this when asked to turn left, go left, or rotate left.',
            'parameters': {
                'type': 'object',
                'properties': {
                    'speed': {
                        'type': 'integer',
                        'description': 'Speed percentage from 0 to 100 (default: 50)',
                    },
                    'angle': {
                        'type': 'number',
                        'description': 'Degrees to turn (default: 90)',
                    },
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'motor_right',
            'description': 'Turn the robot right. Use this when asked to turn right, go right, or rotate right.',
            'parameters': {
                'type': 'object',
                'properties': {
                    'speed': {
                        'type': 'integer',
                        'description': 'Speed percentage from 0 to 100 (default: 50)',
                    },
                    'angle': {
                        'type': 'number',
                        'description': 'Degrees to turn (default: 90)',
                    },
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'motor_stop',
            'description': 'Stop all motor movement immediately. Use this when asked to stop, halt, or freeze.',
            'parameters': {
                'type': 'object',
                'properties': {},
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'motor_explore',
            'description': 'Start autonomous exploration mode. The robot will move continuously, automatically avoiding obstacles by backing up and turning. It will keep exploring until told to stop.',
            'parameters': {
                'type': 'object',
                'properties': {},
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_distance',
            'description': 'Get the distance reading from the ultrasonic sensor. Use this when asked about distance to obstacles or how far something is.',
            'parameters': {
                'type': 'object',
                'properties': {},
            },
        },
    },
]


CATEGORY_TOOL_MAP = {
    'VOLUME_COMMAND': ['set_volume'],
    'TIME_COMMAND': ['get_current_time'],
    'DATE_COMMAND': ['get_current_date'],
    'CAMERA_COMMAND': ['take_picture'],
    'SHUTDOWN_COMMAND': ['shutdown_system'],
    'MOTOR_FORWARD': ['motor_forward'],
    'MOTOR_BACKWARD': ['motor_backward'],
    'MOTOR_LEFT': ['motor_left'],
    'MOTOR_RIGHT': ['motor_right'],
    'MOTOR_STOP': ['motor_stop'],
    'MOTOR_EXPLORE': ['motor_explore'],
    'DISTANCE_QUERY': ['get_distance'],
}


def get_tools_for_category(category):
    """Return only the tool schema(s) relevant to a Stage-1 command category (cuts CPU prefill tokens ~7x)"""
    allowed = CATEGORY_TOOL_MAP.get(category)
    if not allowed:
        return TOOL_DEFINITIONS
    return [t for t in TOOL_DEFINITIONS if t['function']['name'] in allowed]


def execute_tool(function_name, arguments):
    """Execute a tool function by name with given arguments"""
    if function_name not in TOOL_FUNCTIONS:
        return f"Unknown function: {function_name}"
    
    func = TOOL_FUNCTIONS[function_name]
    
    try:
        # Get function signature to know which parameters it actually accepts
        import inspect
        sig = inspect.signature(func)
        valid_param_names = set(sig.parameters.keys())
        
        # Filter arguments to only include valid parameters for this function
        if isinstance(arguments, dict):
            clean_args = {k: v for k, v in arguments.items() if k in valid_param_names}
        else:
            clean_args = {}
        
        # Call function with cleaned arguments
        if clean_args:
            result = func(**clean_args)
        else:
            result = func()
        
        return result
    except Exception as e:
        return f"Error executing {function_name}: {str(e)}"


if __name__ == "__main__":
    # Test the tools
    print("Testing system tools...")
    print("\n=== Basic System Tools ===")
    print("1. Get time:", get_current_time())
    print("2. Get date:", get_current_date())
    print("3. Set volume to 50%:", set_volume(50))
    print("4. Take picture:", take_picture())
    
    print("\n=== Motor Command Category Detection ===")
    test_phrases = [
        "go forward",
        "move backward",
        "turn left",
        "go right",
        "stop",
        "explore",
        "how far is the obstacle",
        "set volume to 70",
        "what time is it",
    ]
    for phrase in test_phrases:
        category = detect_command_category(phrase)
        print(f"  '{phrase}' -> {category}")
    
    print("\n=== Motor Control (requires motor service) ===")
    print("5. Get distance:", get_distance())
    # Uncomment to test actual motor movement:
    # print("6. Motor forward:", motor_forward(speed=30, duration=1))
    # print("7. Motor stop:", motor_stop())

