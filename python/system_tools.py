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


def set_volume(percent):
    """Set speaker volume to specified percentage (0-100)"""
    try:
        # Clamp to valid range
        percent = max(0, min(100, int(percent)))
        
        # Use 'Speaker' control (not PCM) for this hardware
        result = subprocess.run(
            ['amixer', 'set', 'Speaker', f'{percent}%'],
            capture_output=True,
            text=True,
            timeout=2
        )
        
        if result.returncode == 0:
            return f"Volume set to {percent}%"
        else:
            return f"Failed to set volume: {result.stderr}"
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
            obj = match.group(1).strip()
            # Strip trailing location/politeness fillers
            obj = re.sub(r'\s*(?:in\s+(?:this|the)\s+room|around\s+here|nearby|here|please|now|quickly|fast)+$', '', obj).strip()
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
    """Capture an upside-down-corrected JPEG frame for fast local vision navigation."""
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

    args = [camera_cmd, '-o', image_path]
    if immediate:
        args.append('--immediate')
    args.extend([
        '-t', str(timeout_ms),
        '--width', cam_w,
        '--height', cam_h,
        '-q', str(quality),
        '--thumb', 'none',
        '--rotation', '180',
        '--nopreview',
    ])
    if cancel_event is not None and cancel_event.is_set():
        return None
    # Prefer persistent Picamera2 hub when enabled (~15-30ms warm, zero FPV restart)
    hub_enabled = False
    try:
        cfg = getattr(chatbot, 'config', None)
        if cfg is not None and hasattr(cfg, 'getboolean'):
            hub_enabled = cfg.getboolean('camera', 'hub_enabled', fallback=False)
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


def vision_search_object(question, chatbot, cancel_event=None):
    """
    Search for an object by rotating 360 degrees and querying the vision model.
    Waits for each turn to settle before capturing and stops on cancellation.
    """
    cancel_ev = _register_vision_cancel_event(cancel_event)

    target_object = _extract_object_from_command(question)
    if not target_object:
        return "I'm not sure what you want me to find. Please say 'find my' followed by the object name."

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
    Approach a visible person using camera frames + vision model + settled motor steps.
    Interruptible via vision_stop() / motor_stop() or the passed cancel_event.
    """
    cancel_ev = _register_vision_cancel_event(cancel_event)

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

